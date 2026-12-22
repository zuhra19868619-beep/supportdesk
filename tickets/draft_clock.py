import logging
import re
import threading
from datetime import timedelta
from django.db import connections, close_old_connections
from django.db.models import Q, F, Exists, OuterRef
from django.utils import timezone
from .models import DraftSchedule, Ticket, Comment, Policy

INTERVAL = timedelta(minutes=5)


def sanitized(ticket, source):
    if re.search(r"пароль|секрет|токен|password|api.key|паспорт|код из смс|адрес:", source, re.I):
        return ""
    for value in [ticket.author.username, *ticket.author.get_full_name().split()]:
        if len(value) >= 3:
            source = re.sub(re.escape(value), "[скрыто]", source, flags=re.I)
    return re.sub(r"@\w+|[+]?\d(?:[\s()-]*\d){6,}", "[скрыто]", source)


def tick():
    from .extras import make_article
    now = timezone.now()
    lease = now + INTERVAL
    job = DraftSchedule.objects.filter(pk=1, enabled=True)
    if not job.filter(due__lte=now).exists():
        return
    if not job.filter(due__lte=now).update(due=lease, status="Проверка обращений"):
        return
    current = job.filter(due=lease)
    try:
        if "solution" in (Policy.objects.filter(pk=1).values_list("disabled_features",flat=True).first() or []):
            current.update(status="Генерация решений отключена в настройках ИИ")
            return
        replies = Comment.objects.filter(ticket_id=OuterRef("pk"),author__role="manager").exclude(text="")
        ticket = (Ticket.objects.filter(Exists(replies),solution_draft=None,status__in=["closed","resolved"])
                  .filter(Q(status="resolved") | Q(rating__gte=4))
                  .exclude(rating__lte=2)
                  .filter(Q(draft_checked=None) | Q(draft_checked__lt=F("updated_at")))
                  .order_by("-updated_at").only("pk","updated_at").first())
        if not ticket:
            current.update(status="Нет новых подходящих решений")
            return
        made = make_article(ticket.pk, lease=lease)
        if current.exists():
            Ticket.objects.filter(pk=ticket.pk,updated_at=ticket.updated_at).update(draft_checked=now)
            current.update(status="Черновик создан" if made else "Пропущено: нет нового безопасного решения")
    except Exception:
        current.update(status="Ошибка обработки · повтор в следующем цикле")
        raise


def loop():
    import time
    while True:
        try:
            close_old_connections()
            tick()
        except Exception:
            logging.getLogger(__name__).warning("Draft scheduler unavailable")
        finally:
            connections.close_all()
        time.sleep(15)


def start(sender, **kwargs):
    from django.core.signals import request_started
    if request_started.disconnect(dispatch_uid="supportdesk.drafts"):
        threading.Thread(target=loop, name="draft-clock", daemon=True).start()
