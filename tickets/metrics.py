from datetime import timedelta
from zoneinfo import ZoneInfo
from django.db.models import Avg, Count, F, OuterRef, Subquery, Q, Exists
from django.db.models.functions import ExtractHour
from django.utils import timezone
from .models import Comment, Ticket, DeskEvent

ZONE=ZoneInfo("Asia/Samarkand")


def bounds(days,question):
    end=timezone.now().astimezone(ZONE)
    today=end.replace(hour=0,minute=0,second=0,microsecond=0)
    if "все время" in question or "всё время" in question:
        from datetime import datetime
        start=datetime(1970,1,1,tzinfo=ZONE)
        return start,end,start,start
    if "позавчера" in question:
        return today-timedelta(days=2),today-timedelta(days=1),today-timedelta(days=3),today-timedelta(days=2)
    if "сегодня" in question:
        return today,end,today-timedelta(days=1),end-timedelta(days=1)
    if "вчера" in question:
        return today-timedelta(days=1),today,today-timedelta(days=2),today-timedelta(days=1)
    if "месяц" in question:
        first=today.replace(day=1)
        last=(first-timedelta(days=1)).replace(day=1)
        if "прошл" in question and "сравн" not in question and "текущ" not in question:
            return last,first,(last-timedelta(days=1)).replace(day=1),last
        return first,end,last,first
    if "прошлую неделю" in " ".join(question.split()):
        monday=today-timedelta(days=today.weekday())
        week=timedelta(days=7)
        return monday-week,monday,monday-2*week,monday-week
    span=timedelta(days=7 if "недел" in question else days)
    return end-span,end,end-span*2,end-span


def metrics(days,question=""):
    start,end,before,until=bounds(days,question.lower())
    rows=Ticket.objects.filter(created_at__gte=start,created_at__lt=end)
    previous=Ticket.objects.filter(created_at__gte=before,created_at__lt=until)
    data=rows.aggregate(total=Count("pk"),rated=Count("rating"),stars=Avg("rating"),
        solved=Count("pk",filter=Q(status="resolved")))
    recorded=DeskEvent.objects.filter(kind="resolved",ticket_id__isnull=False)
    resolved=recorded.filter(created__gte=start,created__lt=end)
    legacy=Ticket.objects.filter(desk__solved_at__gte=start,desk__solved_at__lt=end).exclude(
        Exists(recorded.filter(ticket_id=OuterRef("pk")))).count()
    by_staff=list(resolved.filter(actor__role="manager").values("actor__username","actor__first_name","actor__last_name")
                  .annotate(n=Count("ticket_id",distinct=True)).order_by("-n","actor__username"))
    data.update(solved=resolved.values("ticket_id").distinct().count()+legacy,
                resolutions=by_staff,unattributed=legacy+resolved.exclude(actor__role="manager").values("ticket_id").distinct().count())
    prev=previous.count()
    first=Comment.objects.filter(ticket_id=OuterRef("pk"),author__role="manager").order_by("created_at","pk")
    people=rows.annotate(agent=Subquery(first.values("author__username")[:1]),at=Subquery(first.values("created_at")[:1])).filter(at__isnull=False).values("agent").annotate(n=Count("pk"),mean=Avg(F("at")-F("created_at"))).order_by("mean","agent")
    times=rows.annotate(hour=ExtractHour("created_at",tzinfo=ZONE)).values("hour").annotate(n=Count("pk")).order_by("-n","hour")
    return dict(data,start=start.isoformat(),end=end.isoformat(),previous=prev,
        previousStart=before.isoformat(),previousEnd=until.isoformat(),
        change=round((data["total"]-prev)*100/prev,1) if prev else None,
        categories=list(rows.values("category__name").annotate(n=Count("pk")).order_by("-n")[:10]),
        hours=list(times),staff=[dict(agent=r["agent"],n=r["n"],seconds=round(r["mean"].total_seconds())) for r in people],
        customers=rows.values("author_id").distinct().count(),
        repeats=rows.values("author_id").annotate(n=Count("pk")).filter(n__gt=1).count(),
        links=list(rows.order_by("-pk").values_list("pk",flat=True)[:8]))


READ_ROUTES={
    "customers":"сколько клиентов обратилось",
    "registered":"сколько пользователей зарегистрировалось",
    "queue":"сколько в очереди",
    "active":"сколько открытых обращений",
    "online":"сколько менеджеров онлайн",
    "knowledge":"сколько статей в базе знаний",
    "incidents":"сколько активных инцидентов",
    "automations":"сколько включено автоматизаций",
    "messages":"сколько сообщений",
}


def read_route(text):
    if "регистр" in text or "аккаунтов" in text or "новых пользовател" in text:
        return "registered"
    if any(w in text for w in ("клиент","людей","человек","пользовател")) and "повтор" not in text:
        if any(w in text for w in ("сколько","число","количество","уникальн")):
            return "customers"
    for key,markers in (
        ("queue",("в очеред","без менеджера","ждут ответа")),
        ("active",("открытых обращ","активных обращ","не решено")),
        ("online",("онлайн","в сети")),
        ("knowledge",("база знаний","базе знаний","статей","статьи")),
        ("incidents",("инцидент","массовых сбо")),
        ("automations",("автоматизац","автоправил")),
        ("messages",("сообщений","сообщения")),
    ):
        if any(w in text for w in markers):
            return key
    return None


def read_answer(key,data):
    from datetime import datetime
    from users.models import User
    from .models import Article, Incident, Rule, Presence
    if key=="customers":
        return f"За выбранный период обратилось {data['customers']} уникальных клиентов. Всего обращений: {data['total']}."
    start,end=(datetime.fromisoformat(data[k]) for k in ("start","end"))
    if key=="registered":
        n=User.objects.filter(role="user",date_joined__gte=start,date_joined__lt=end).count()
        return f"За выбранный период зарегистрировалось клиентов: {n}."
    if key=="messages":
        n=Comment.objects.filter(created_at__gte=start,created_at__lt=end).filter(Q(author__isnull=False)|Q(is_ai=True)).count()
        return f"За выбранный период отправлено сообщений: {n} (без служебных событий)."
    active=Ticket.objects.exclude(status__in=["closed","resolved"])
    if key=="queue":
        n=active.filter(status="new",desk__assignee__isnull=True,ai_enabled=False).count()
        return f"В очереди к сотрудникам сейчас: {n} обращений."
    if key=="active":
        return f"Сейчас открыто обращений: {active.count()}."
    if key=="online":
        n=Presence.objects.filter(user__role="manager",seen__gte=timezone.now()-timedelta(minutes=2)).count()
        return f"Менеджеров с активностью за последние две минуты: {n}."
    if key=="knowledge":
        return f"В базе знаний опубликовано статей: {Article.objects.filter(published=True).count()}. Черновиков: {Article.objects.filter(published=False).count()}."
    if key=="incidents":
        return f"Активных инцидентов сейчас: {Incident.objects.filter(active=True).count()}."
    if key=="automations":
        return f"Активных правил автоматизации: {Rule.objects.filter(enabled=True).count()}."
    return None


def explain(text,data):
    if text=="readonly":
        return "Я могу только отвечать по данным SupportDesk. Обращения, пользователей и настройки не меняю."
    if "почему" not in text and (key:=read_route(text)):
        return read_answer(key,data)
    if "почему" not in text and any(w in text for w in ("решил","решен","решён","закрыл","закрыт","обработал")):
        if "интеллект" in text or " ии" in " "+text:
            return "Недостаточно данных, чтобы подтвердить решения ИИ."
        if any(w in text for w in ("закрыл","закрыт","обработал")) and not any(w in text for w in ("решил","решен","решён")):
            return "Закрытие и решение — разные действия. Спросите, например: «Сколько обращений решили сегодня?»"
        import re
        words=set(re.findall(r"[\w.\-]+",text.lower()))
        rows=data["resolutions"]
        matched=[r for r in rows if words.intersection({r["actor__username"].lower(),r["actor__first_name"].lower(),r["actor__last_name"].lower()})]
        lines=["Решено обращений за период: "+str(data["solved"])+"."]
        if matched or any(w in text for w in ("менеджер","сотрудник","каждый","кто")):
            lines.extend(((" ".join(filter(None,(r["actor__first_name"],r["actor__last_name"]))) or r["actor__username"])+": "+str(r["n"])) for r in (matched or rows)[:15])
            if not rows:
                lines.append("Нет решений с зафиксированным сотрудником.")
        if data["unattributed"]:
            lines.append("Без подтверждённого сотрудника: "+str(data["unattributed"])+".")
        return "\n".join(lines)
    if "почему" in text:
        return "Недостаточно данных для вывода."
    if any(w in text for w in ("быстр","медлен","скорост","дольше")):
        if not data["staff"]:
            return "Нет ответов сотрудников."
        item=data["staff"][-1 if "медлен" in text or "дольше" in text else 0]
        return "По среднему времени первого ответа: {agent} · {seconds} с, обращений: {n}.".format(**item)
    if any(w in text for w in ("пик","час","какое время")):
        if not data["hours"]:
            return "Нет обращений за период."
        return "Пик по Самарканду: {hour}:00, обращений: {n}.".format(**data["hours"][0])
    if "повтор" in text:
        return "Клиентов с несколькими обращениями: "+str(data["repeats"])+". Это не обязательно одна и та же проблема."
    return None


def interpret(question):
    import re
    from .writing import compose,WriterUnavailable
    text=question.lower()
    if re.search(r"^\s*(удали|закрой|измени|назначь|переназначь|создай|выключи|включи|сбрось|опубликуй)\b",text):
        return "readonly"
    if read_route(text):
        return text
    if ("сколько" in text and "обращен" in text) or "время" in text or "завтра" in text or any(w in text for w in ("почему","повтор","быстр","медлен","скорост","пик","час","какое время","оцен","качеств","категор","сравн","сколько обращений","отчёт","отчет","решил","решен","решён","закрыл","закрыт","обработал","сколько сегодня","сколько вчера")):
        return text
    if re.search(r"@|https?:|[0-9]{5}|парол|токен|секрет",text):
        return "unknown"
    routes={"count":"сколько обращений","fast":"быстрее","slow":"медленнее","rating":"оценки","compare":"сравнить","hours":"пик","categories":"категории","repeat":"повтор"}
    routes.update(READ_ROUTES)
    try:
        return routes.get(compose("analyst",text).strip().lower(),"unknown")
    except WriterUnavailable:
        return "unknown"
