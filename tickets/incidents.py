import re
from collections import defaultdict
from datetime import timedelta
from django.utils import timezone
from django.db import transaction
from .models import Ticket, Incident, DeskEvent
from .team import policy

STATES=["Обнаружен","Требует подтверждения","Подтверждён","В работе","Мониторинг","Решён","Ложное срабатывание"]
TOPICS={"Вход":"не могу войти|не входит|войти не могу|не приходит код|login failed|cannot log in","Оплата":"не проходит оплат|оплата не|списали дважды|payment failed","Доступность":"не открывается|не работает сайт|сайт недоступен|service unavailable","Доставка":"не доставили|задержка достав|нет посылки"}

def scan():
    threshold=policy().threshold
    now=timezone.now()
    recent=now-timedelta(minutes=15)
    groups=defaultdict(list)
    baseline=defaultdict(set)
    for pk,cat,uid,stamp,text in Ticket.objects.filter(created_at__gte=now-timedelta(minutes=75)).values_list("pk","category_id","author_id","created_at","description").iterator():
        topic=next((k for k,v in TOPICS.items() if re.search(v,text[:800],re.I)),None)
        if topic:
            if stamp>=recent:
                groups[cat,topic].append((pk,uid))
            else:
                baseline[cat,topic].add(uid)
    for key,rows in groups.items():
        n=len({uid for pk,uid in rows})
        if n<threshold or n<=len(baseline[key])/2:
            continue
        cat,topic=key
        with transaction.atomic():
            if Incident.objects.filter(category_id=cat,topic=topic,active=False,cases__pk__in=[p for p,u in rows]).exists():
                continue
            obj,created=Incident.objects.select_for_update().get_or_create(active=True,topic=topic,category_id=cat)
            excluded=set(obj.excluded.values_list("pk",flat=True))
            keep=[(pk,uid) for pk,uid in rows if pk not in excluded]
            n=len({uid for pk,uid in keep})
            if n<threshold:
                continue
            obj.cases.add(*(pk for pk,uid in keep))
            severity="Критический" if n>=threshold*3 else "Высокий" if n>=threshold*2 else "Средний"
            if created or obj.severity!=severity:
                obj.severity=severity
                obj.save(update_fields=["severity"])
                DeskEvent.objects.create(kind="incident",detail=f"#{obj.pk} {topic} · {severity}")
