import re
import logging
from django.db import DatabaseError

logger = logging.getLogger(__name__)
SECRET = re.compile(r"(bearer\s+\S+|sk-[A-Za-z0-9_-]{8,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_.-]+|[A-Fa-f0-9]{32,}|(?:парол[ьяю]|password|token|api[_ -]?key|секрет\w*)\s*[:=]\s*\S+)", re.I)


def clean(text, limit=300):
    return SECRET.sub("[скрыто]", " ".join(str(text or "").split()))[:limit]


def log(agent, kind, outcome, summary, ticket=None, customer=None, sources=None):
    """Append one audit row. Logging problems must never break the customer reply."""
    from .models import AgentAction
    try:
        shown = [dict(id=s.get("id"), title=clean(s.get("title"), 120)) for s in (sources or []) if isinstance(s, dict)][:5]
        AgentAction.objects.create(agent=agent, kind=kind, outcome=outcome, summary=clean(summary), ticket=ticket,
                                   customer=customer or (ticket.author if ticket else None), sources=shown)
    except (DatabaseError, PermissionError):
        logger.warning("Could not write agent audit row")


def describe_reply(text, handed_off):
    """Classify a finished auto-reply from its observable text only."""
    from .models import Article
    from .chats import CLARIFY, GREET, HANDOFF
    if handed_off:
        return "handoff", "handoff", "В базе знаний нет точного ответа. Обращение передано менеджеру.", []
    if text.startswith(CLARIFY):
        return "clarify", "ok", "Недостаточно данных для ответа. Клиенту задан уточняющий вопрос.", []
    if text == GREET:
        return "greeting", "ok", "Отправлено приветствие.", []
    if text.startswith("Пожалуйста! Если появятся"):
        return "thanks", "ok", "Ответ на благодарность.", []
    if "\n\nИсточник: " in text:
        title = text.rsplit("\n\nИсточник: ", 1)[1].strip()
        article = Article.objects.filter(title=title).values("id", "title").first()
        return "answer", "ok", "Ответ подготовлен по статье базы знаний «" + title + "».", [article or dict(id=None, title=title)]
    if text.startswith("Коротко из инструкции «"):
        title = text[len("Коротко из инструкции «"):].split("»", 1)[0]
        article = Article.objects.filter(title=title).values("id", "title").first()
        return "answer", "ok", "Короткая выдержка из статьи «" + title + "» (без генерации ИИ).", [article or dict(id=None, title=title)]
    return "answer", "ok", "Отправлен ответ.", []
