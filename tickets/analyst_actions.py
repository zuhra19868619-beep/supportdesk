"""Write-capable analyst tools. Separate from the read layer, OFF by default, and there is no delete tool.

The analyst can always prepare a draft (it stores nothing). Sending needs: the server flag
ANALYST_WRITE_TOOLS, the owner, a recipient id and the exact text the owner confirmed, and an
idempotency key. Every send is written to the event log and the append-only agent journal.
The chat itself never calls send_message: the owner confirms in the UI through the normal send endpoint.
"""
from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied, ValidationError

from .analyst_tools import redact
from .models import DeskEvent, Ticket
from .team import chief

READ_TOOLS = ("find_people", "list_tickets", "get_ticket", "ticket_messages", "ticket_events", "response_metrics",
              "customer_card", "kb_search", "metrics", "agent_log", "quality", "ai_usage")
WRITE_TOOLS = ("send_message",)  # no delete, no edit, no status change


def write_enabled():
    return bool(getattr(settings, "ANALYST_WRITE_TOOLS", False))


def draft_reply(user, ticket_id, text):
    """A draft is text only: nothing is stored or sent."""
    from .analyst_tools import Reader
    reader = Reader(user)
    ticket = reader._ticket(int(ticket_id))
    return dict(tool="draft_reply", ticket=ticket.pk, recipient=ticket.author_id, text=redact(text, 1500), sent=False)


@transaction.atomic
def send_message(user, ticket_id, text, *, recipient_id, confirmed_text, idempotency_key):
    if not write_enabled():
        raise PermissionDenied("Отправка через аналитика выключена.")
    if not chief(user):
        raise PermissionDenied("Отправлять может только владелец.")
    key = str(idempotency_key or "")[:64]
    if len(key) < 8:
        raise ValidationError("Нужен ключ идемпотентности.")
    ticket = get_object_or_404(Ticket.objects.select_for_update(), pk=int(ticket_id))
    if ticket.author_id != recipient_id or text != confirmed_text or not text.strip():
        raise ValidationError("Получатель и текст должны совпадать с подтверждёнными.")
    if ticket.status in ("resolved", "closed"):
        raise ValidationError("Диалог закрыт.")
    done = DeskEvent.objects.filter(kind="analyst_send", detail=key).first()
    if done:
        return dict(tool="send_message", ticket=ticket.pk, sent=False, duplicate=True)
    from .chats import post
    from .agent_log import log
    post(ticket, user, text)
    DeskEvent.objects.create(actor=user, ticket=ticket, kind="analyst_send", detail=key)
    log("analyst", "send", "ok", "Отправлено сообщение владельцем по подтверждённому тексту", ticket=ticket)
    return dict(tool="send_message", ticket=ticket.pk, sent=True, duplicate=False)
