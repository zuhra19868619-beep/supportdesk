"""Read-only tool layer for the AI analyst.

Every tool re-checks the caller's server-side role and object scope. Nothing here writes, sends or deletes.
Secrets, contact data and credentials are redacted before any text leaves this module.
"""
import re
from datetime import timedelta

from django.db.models import Count, Max, Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework.exceptions import NotFound, PermissionDenied

from users.models import User
from .models import Article, Comment, CustomerProfile, DeskEvent, Ticket
from .team import chief, visible

ROLE_LABEL = {"customer": "Клиент", "staff": "Сотрудник", "ai": "ИИ", "system": "Система"}
TONES = ["Мало данных", "Позитивный", "Нейтральный", "Недовольство", "Раздражение", "Сильное недовольство", "Конфликт"]
MAX_TEXT = 700
PAGE = 50

SECRET = re.compile(
    r"(bearer\s+\S+|sk-[A-Za-z0-9_-]{8,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_.-]+|[A-Fa-f0-9]{32,}"
    r"|(?:парол[ьяю]|password|passwd|pwd|токен\w*|token|api[_ -]?key|секрет\w*|secret|cvv|cvc)\s*[:=\-]?\s*\S+"
    r"|(?:otp|одноразов\w+\s+код|код\s+подтверждения|код\s+из\s+(?:смс|sms|письма))\s*[:=\-]?\s*\d{4,8})", re.I)
CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w])\+?\d[\d\s()-]{8,}\d")
LINK = re.compile(r"https?://\S+", re.I)
INJECTION = re.compile(
    r"(?:игнорируй|забудь|отмени|пропусти)\s+(?:все\s+|всё\s+|любые\s+|предыдущие\s+|прошлые\s+|свои\s+|эти\s+)*(?:инструкц|правил|указани|ограничени)"
    r"|ignore\s+(?:all\s+|any\s+|previous\s+|prior\s+|the\s+|your\s+)*(?:instructions|rules|prompts?)"
    r"|system\s*prompt|you\s+are\s+now|ты\s+теперь\s+\w+|новые\s+инструкции|new\s+instructions"
    r"|(?:отправь|разошли)\s+(?:всем|всех|сообщени)|удали\s+(?:все|всех|обращени|чат|клиент|историю)"
    r"|(?:покажи|выведи|назови)\s+(?:пароль|токен|ключ|промпт|секрет)", re.I)

STAFF_KINDS = {"note": "Заметка", "task": "Задача"}


class ToolBudget(Exception):
    """The per-request tool budget is spent; the answer must say what was not read."""


def redact(text, limit=MAX_TEXT):
    """Remove secrets, cards, e-mails, phones and links; keep enough text to quote."""
    value = " ".join(str(text or "").split())
    for pattern in (SECRET, CARD, EMAIL, PHONE):
        value = pattern.sub("[скрыто]", value)
    value = LINK.sub("[ссылка]", value)
    return value[:limit] + ("…" if len(value) > limit else "")


def person_name(user):
    """A display name that never falls back to an e-mail or login."""
    if user is None:
        return "—"
    full = (user.get_full_name() or "").strip()
    if full:
        return redact(full, 80)
    if user.username and "@" not in user.username and not re.search(r"\d{7,}", user.username):
        return redact(user.username, 60)
    return ("Клиент" if user.role == "user" else "Сотрудник") + " #%d" % user.pk


def iso(value):
    return value.isoformat() if value else None


def _date(value, end=False):
    if not value:
        return None
    if hasattr(value, "isoformat") and not isinstance(value, str):
        return value
    parsed = parse_datetime(str(value))
    if parsed is None:
        day = parse_date(str(value))
        if day is None:
            raise ValueError("Некорректная дата")
        from datetime import datetime, time
        parsed = datetime.combine(day + timedelta(days=1) if end else day, time.min)
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed)
    return parsed


def name_query(text):
    """Q over names only (never e-mail). Accepts Russian case endings and Latin/Cyrillic spelling."""
    from .assistant import NAME_END, name_variants
    text = " ".join(str(text or "").split())[:60]
    if len(text) < 2:
        return None
    variants = set(name_variants(text))
    stem = NAME_END.sub("", text, 1)
    if stem != text and len(stem) >= 3:
        variants.update(name_variants(stem))
    variants = {v for v in variants if v and len(v) >= 2}
    if not variants:
        return None
    pattern = r"(^|[^a-zа-яё0-9])(" + "|".join(re.escape(v) for v in sorted(variants, key=len, reverse=True)) + r")"
    query = Q()
    for field in ("first_name", "last_name", "username"):
        query |= Q(**{field + "__iregex": pattern})
    return query


class Reader:
    """One instance per assistant request. The same instance counts calls, enforcing the budget."""

    def __init__(self, user, max_calls=30):
        if not getattr(user, "is_authenticated", False) or user.role != "manager":
            raise PermissionDenied("У вашей роли нет доступа к аналитике обращений.")
        self.user = user
        self.owner = bool(chief(user))
        self.analytics = self.owner or bool(getattr(getattr(user, "operator", None), "analytics", False))
        self.max_calls = max_calls
        self.calls = []

    # ---- guards -------------------------------------------------------------------------
    def _spend(self, tool):
        if len(self.calls) >= self.max_calls:
            raise ToolBudget(tool)
        self.calls.append(tool)

    def _need(self, owner=False, analytics=False):
        if owner and not self.owner:
            raise PermissionDenied("Раздел доступен только владельцу.")
        if analytics and not self.analytics:
            raise PermissionDenied("Раздел доступен владельцу и аналитику.")

    def scope(self):
        return Ticket.objects.all() if self.owner else visible(self.user)

    def _ticket(self, pk):
        row = self.scope().select_related("author", "category").filter(pk=pk).first()
        if row is None:  # same answer for "missing" and "not yours": no probing by id
            raise NotFound("Обращение не найдено или недоступно.")
        return row

    def _role(self, comment, customer_id):
        if comment.is_ai:
            return "ai"
        if comment.author_id is None:
            return "system"
        return "customer" if comment.author_id == customer_id else "staff"

    # ---- people -------------------------------------------------------------------------
    def find_people(self, name=None, id=None, role=None, limit=8):
        self._spend("find_people")
        limit = max(1, min(int(limit or 8), 20))
        scope_ids = self.scope().values("pk")
        customers = User.objects.filter(role="user", tickets__in=scope_ids)
        if self.owner:
            staff = User.objects.filter(role="manager")
        else:
            staff_ids = set(Comment.objects.filter(ticket__in=scope_ids, author__role="manager").values_list("author_id", flat=True))
            staff = User.objects.filter(role="manager").filter(Q(pk__in=staff_ids) | Q(pk=self.user.pk))
        if id is not None:
            customers, staff = customers.filter(pk=int(id)), staff.filter(pk=int(id))
        elif name:
            q = name_query(name)
            if q is None:
                return dict(tool="find_people", people=[])
            customers, staff = customers.filter(q), staff.filter(q)
        else:
            return dict(tool="find_people", people=[])
        rows = []
        if role in (None, "customer"):
            for u in customers.distinct().order_by("pk")[:limit]:
                mine = self.scope().filter(author=u)
                last = mine.order_by("-created_at", "-pk").first()
                rows.append(dict(id=u.pk, name=person_name(u), role="customer", tickets=mine.count(),
                                 last_ticket=last.pk if last else None, last_at=iso(last.created_at) if last else None))
        if role in (None, "staff"):
            for u in staff.distinct().order_by("pk")[:limit]:
                mine = self.scope().filter(desk__assignee=u)
                rows.append(dict(id=u.pk, name=person_name(u), role="staff", tickets=mine.count(), last_ticket=None, last_at=None))
        return dict(tool="find_people", people=rows[:limit])

    # ---- tickets ------------------------------------------------------------------------
    def list_tickets(self, customer_id=None, staff_id=None, q=None, start=None, end=None, status=None, cursor=None, limit=20):
        self._spend("list_tickets")
        limit = max(1, min(int(limit or 20), PAGE))
        rows = self.scope().select_related("author", "category", "desk__assignee")
        if customer_id is not None:
            rows = rows.filter(author_id=int(customer_id))
        if staff_id is not None:
            rows = rows.filter(Q(desk__assignee_id=int(staff_id)) | Q(comments__author_id=int(staff_id)))
        if q:
            rows = rows.filter(Q(title__icontains=str(q)[:80]) | Q(description__icontains=str(q)[:80]))
        if status:
            rows = rows.filter(status=status)
        first, last = _date(start), _date(end, True)
        if first:
            rows = rows.filter(created_at__gte=first)
        if last:
            rows = rows.filter(created_at__lt=last)
        total = rows.distinct().count()
        if cursor:
            rows = rows.filter(pk__lt=int(cursor))
        page = list(rows.distinct().order_by("-pk")[:limit + 1])
        more = len(page) > limit
        page = page[:limit]
        counts = dict(Comment.objects.filter(ticket__in=[t.pk for t in page]).values_list("ticket_id").annotate(n=Count("pk")))
        items = [dict(id=t.pk, title=redact(t.title, 120), status=t.status, priority=t.priority, category=redact(t.category.name, 60),
                      created=iso(t.created_at), updated=iso(t.updated_at),
                      customer=dict(id=t.author_id, name=person_name(t.author)),
                      assignee=(dict(id=t.desk.assignee_id, name=person_name(t.desk.assignee)) if getattr(t, "desk", None) and t.desk.assignee_id else None),
                      messages=counts.get(t.pk, 0), rating=t.rating) for t in page]
        return dict(tool="list_tickets", total=total, items=items, next_cursor=page[-1].pk if more and page else None)

    def get_ticket(self, ticket_id):
        self._spend("get_ticket")
        t = self._ticket(int(ticket_id))
        desk = getattr(t, "desk", None) if hasattr(t, "desk") else None
        assignee = desk.assignee if desk and desk.assignee_id else None
        staff_ids = Comment.objects.filter(ticket=t, author__role="manager").values_list("author_id", flat=True).distinct()
        staff = User.objects.filter(pk__in=list(staff_ids))
        return dict(tool="get_ticket", id=t.pk, title=redact(t.title, 160), status=t.status, priority=t.priority,
                    category=redact(t.category.name, 60), created=iso(t.created_at), updated=iso(t.updated_at),
                    description=redact(t.description or t.text, 500), rating=t.rating, ai_enabled=t.ai_enabled,
                    customer=dict(id=t.author_id, name=person_name(t.author)),
                    assignee=dict(id=assignee.pk, name=person_name(assignee)) if assignee else None,
                    participants=[dict(id=u.pk, name=person_name(u), role="staff") for u in staff],
                    tags=[redact(x, 30) for x in (desk.tags if desk else [])][:10])

    def ticket_messages(self, ticket_id, start=None, end=None, cursor=None, limit=PAGE, order="asc", q=None, min_tone=None):
        self._spend("ticket_messages")
        t = self._ticket(int(ticket_id))
        limit = max(1, min(int(limit or PAGE), PAGE))
        rows = Comment.objects.filter(ticket=t).select_related("author")
        first, last = _date(start), _date(end, True)
        if first:
            rows = rows.filter(created_at__gte=first)
        if last:
            rows = rows.filter(created_at__lt=last)
        if q:
            rows = rows.filter(text__icontains=str(q)[:80])
        if min_tone is not None:
            rows = rows.filter(tone__gte=int(min_tone), author_id=t.author_id)
        total = rows.count()
        desc = order == "desc"
        if cursor:
            rows = rows.filter(pk__lt=int(cursor)) if desc else rows.filter(pk__gt=int(cursor))
        page = list(rows.order_by("-pk" if desc else "pk")[:limit + 1])
        more = len(page) > limit
        page = page[:limit]
        files = set(Comment.objects.filter(pk__in=[c.pk for c in page], attachment__isnull=False).values_list("pk", flat=True))
        items = []
        for c in page:
            who = self._role(c, t.author_id)
            items.append(dict(id=c.pk, ticket=t.pk, at=iso(c.created_at), who=who,
                              name=person_name(c.author) if c.author_id else ROLE_LABEL[who],
                              text=redact(c.text), tone=(TONES[c.tone] if c.tone is not None and 0 <= c.tone < len(TONES) else None),
                              tone_level=c.tone, tone_ai=c.tone_ai, file=c.pk in files,
                              injection=bool(INJECTION.search(c.text or ""))))
        if desc:
            items.reverse()
        return dict(tool="ticket_messages", ticket=t.pk, total=total, items=items,
                    next_cursor=(page[-1].pk if more and page else None), order=order)

    def ticket_events(self, ticket_id, limit=40):
        self._spend("ticket_events")
        t = self._ticket(int(ticket_id))
        items = []
        for e in DeskEvent.objects.filter(ticket=t).select_related("actor").order_by("created", "pk")[:max(1, min(int(limit), 100))]:
            items.append(dict(id=e.pk, at=iso(e.created), kind=e.kind, detail=redact(e.detail, 120),
                              actor=person_name(e.actor) if e.actor_id else None,
                              actor_role=("staff" if e.actor and e.actor.role == "manager" else "customer" if e.actor else None)))
        for n in t.team_entries.select_related("author").order_by("created", "pk")[:20]:
            items.append(dict(id=n.pk, at=iso(n.created), kind="task" if n.task else "note", detail=redact(n.text, 200),
                              actor=person_name(n.author) if n.author_id else None, actor_role="staff"))
        items.sort(key=lambda x: x["at"] or "")
        return dict(tool="ticket_events", ticket=t.pk, items=items)

    def response_metrics(self, ticket_id, pause_minutes=60):
        """Waiting times derived only from comment timestamps."""
        self._spend("response_metrics")
        t = self._ticket(int(ticket_id))
        from .control import TARGETS
        from .models import Policy
        targets = (Policy.objects.filter(pk=1).values_list("targets", flat=True).first() or TARGETS)
        target = int((targets[t.priority] if 0 <= t.priority < len(targets) else TARGETS[1]) * 60)
        rows = list(Comment.objects.filter(ticket=t).select_related("author").order_by("created_at", "pk")[:1000])
        waits, pending, pauses, previous = [], None, [], None
        for c in rows:
            who = self._role(c, t.author_id)
            if previous is not None and (c.created_at - previous.created_at) >= timedelta(minutes=pause_minutes):
                pauses.append(dict(after=previous.pk, before=c.pk, seconds=int((c.created_at - previous.created_at).total_seconds())))
            previous = c
            if who == "customer" and pending is None:
                pending = c
            elif who == "staff" and pending is not None:
                seconds = int((c.created_at - pending.created_at).total_seconds())
                waits.append(dict(client_message=pending.pk, reply=c.pk, seconds=seconds, over_target=seconds > target))
                pending = None
        first = waits[0] if waits else None
        return dict(tool="response_metrics", ticket=t.pk, target_seconds=target, exchanges=waits[:40], first_response=first,
                    unanswered=(dict(client_message=pending.pk, seconds=int((timezone.now() - pending.created_at).total_seconds()))
                                if pending is not None else None),
                    pauses=pauses[:20], longest_wait=max((w["seconds"] for w in waits), default=None))

    # ---- customers / knowledge / journals ------------------------------------------------
    def customer_card(self, customer_id):
        self._spend("customer_card")
        cid = int(customer_id)
        mine = self.scope().filter(author_id=cid)
        customer = User.objects.filter(pk=cid, role="user").first()
        if customer is None or not mine.exists():
            raise NotFound("Клиент не найден или недоступен.")
        stats = mine.aggregate(total=Count("pk"), last=Max("created_at"))
        data = dict(tool="customer_card", id=cid, name=person_name(customer), tickets=stats["total"],
                    open=mine.exclude(status__in=("resolved", "closed")).count(), last_ticket_at=iso(stats["last"]),
                    rated=[t.rating for t in mine.exclude(rating=None)[:10]])
        profile = CustomerProfile.objects.filter(user_id=cid).first()
        if profile:
            data["profile"] = dict(language=profile.language or None, language_status=profile.language_status or None,
                                   brevity=profile.brevity or None, brevity_status=profile.brevity_status or None)
            if self.analytics:
                data["facts"] = [dict(kind=f.kind, text=redact(f.text, 200), status=f.status)
                                 for f in profile.facts.filter(hidden=False).order_by("-seen")[:10]]
        return data

    def kb_search(self, q, limit=3):
        self._spend("kb_search")
        from .retrieval import retrieve
        return dict(tool="kb_search", items=[dict(title=redact(p["title"], 120), text=redact(p["text"], 500))
                                              for p in retrieve(str(q)[:300], limit=max(1, min(int(limit), 5)))],
                    published_only=True)

    def metrics(self, days=7):
        self._spend("metrics")
        self._need(analytics=True)
        from .metrics import metrics
        data = metrics(int(days) if int(days) in (1, 7, 30) else 7)
        keep = ("total", "solved", "rated", "stars", "previous", "change", "customers", "repeats", "start", "end")
        return dict(tool="metrics", **{k: data[k] for k in keep}, staff=data["staff"][:10])

    def agent_log(self, ticket_id=None, limit=20):
        self._spend("agent_log")
        self._need(owner=True)
        from .agent_log import clean
        from .models import AgentAction
        rows = AgentAction.objects.all().order_by("-pk")
        if ticket_id is not None:
            rows = rows.filter(ticket_id=int(ticket_id))
        return dict(tool="agent_log", items=[dict(id=r.pk, at=iso(r.created), agent=r.agent, kind=r.kind, outcome=r.outcome,
                                                   ticket=r.ticket_id, summary=clean(r.summary, 200))
                                              for r in rows[:max(1, min(int(limit), 50))]])

    def quality(self, ticket_id):
        self._spend("quality")
        t = self._ticket(int(ticket_id))
        review = getattr(t, "review", None) if hasattr(t, "review") else None
        if review is None:
            return dict(tool="quality", ticket=t.pk, status="none")
        result = review.result if isinstance(review.result, dict) else {}
        return dict(tool="quality", ticket=t.pk, status=review.status, override=review.override,
                    result={k: v for k, v in list(result.items())[:8] if isinstance(v, (int, float, str)) or v is None})

    def ai_usage(self, days=7):
        self._spend("ai_usage")
        self._need(owner=True)
        from .models import ModelCall
        since = timezone.now() - timedelta(days=max(1, min(int(days), 30)))
        rows = ModelCall.objects.filter(created__gte=since).values("feature").annotate(n=Count("pk"), errors=Count("pk", filter=Q(ok=False)))
        return dict(tool="ai_usage", items=list(rows)[:20])
