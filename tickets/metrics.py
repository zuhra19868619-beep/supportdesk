from datetime import timedelta
from zoneinfo import ZoneInfo
from django.db.models import Avg, Count, F, OuterRef, Subquery, Q
from django.db.models.functions import ExtractHour
from django.utils import timezone
from .models import Comment, Ticket

ZONE=ZoneInfo("Asia/Samarkand")


def bounds(days,question):
    end=timezone.now().astimezone(ZONE)
    today=end.replace(hour=0,minute=0,second=0,microsecond=0)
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
    span=timedelta(days=7 if "недел" in question else days)
    return end-span,end,end-span*2,end-span


def metrics(days,question=""):
    start,end,before,until=bounds(days,question.lower())
    rows=Ticket.objects.filter(created_at__gte=start,created_at__lt=end)
    previous=Ticket.objects.filter(created_at__gte=before,created_at__lt=until)
    data=rows.aggregate(total=Count("pk"),rated=Count("rating"),stars=Avg("rating"),
        solved=Count("pk",filter=Q(status="resolved")))
    prev=previous.count()
    first=Comment.objects.filter(ticket_id=OuterRef("pk"),author__role="manager").order_by("created_at","pk")
    people=rows.annotate(agent=Subquery(first.values("author__username")[:1]),at=Subquery(first.values("created_at")[:1])).filter(at__isnull=False).values("agent").annotate(n=Count("pk"),mean=Avg(F("at")-F("created_at"))).order_by("mean","agent")
    times=rows.annotate(hour=ExtractHour("created_at",tzinfo=ZONE)).values("hour").annotate(n=Count("pk")).order_by("-n","hour")
    return dict(data,start=start.isoformat(),end=end.isoformat(),previous=prev,
        previousStart=before.isoformat(),previousEnd=until.isoformat(),
        change=round((data["total"]-prev)*100/prev,1) if prev else None,
        categories=list(rows.values("category__name").annotate(n=Count("pk")).order_by("-n")[:10]),
        hours=list(times),staff=[dict(agent=r["agent"],n=r["n"],seconds=round(r["mean"].total_seconds())) for r in people],
        repeats=rows.values("author_id").annotate(n=Count("pk")).filter(n__gt=1).count(),
        links=list(rows.order_by("-pk").values_list("pk",flat=True)[:8]))


def explain(text,data):
    if not data["total"] or "почему" in text:
        return "Недостаточно данных для вывода."
    if any(w in text for w in ("быстр","медлен","скорост","дольше")):
        if not data["staff"]:
            return "Нет ответов сотрудников."
        item=data["staff"][-1 if "медлен" in text or "дольше" in text else 0]
        return "По среднему времени первого ответа: {agent} · {seconds} с, обращений: {n}.".format(**item)
    if any(w in text for w in ("пик","час","какое время")):
        return "Пик по Самарканду: {hour}:00, обращений: {n}.".format(**data["hours"][0])
    if "повтор" in text:
        return "Клиентов с несколькими обращениями: "+str(data["repeats"])+". Это не обязательно одна и та же проблема."
    return None


def interpret(question):
    import re
    from .writing import compose,WriterUnavailable
    text=question.lower()
    if any(w in text for w in ("почему","повтор","быстр","медлен","скорост","пик","час","какое время","оцен","качеств","категор","сравн","сколько обращений","отчёт","отчет","решил","решено")):
        return text
    if re.search(r"@|https?:|[0-9]{5}|парол|токен|секрет",text):
        return "unknown"
    routes={"count":"сколько обращений","fast":"быстрее","slow":"медленнее","rating":"оценки","compare":"сравнить","hours":"пик","categories":"категории","repeat":"повтор"}
    try:
        return routes.get(compose("analyst",text).strip().lower(),"unknown")
    except WriterUnavailable:
        return "unknown"
