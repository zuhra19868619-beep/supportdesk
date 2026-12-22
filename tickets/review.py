import json
import re
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from .models import QualityReview,Policy
from .writing import compose, WriterUnavailable

LABELS=dict(polite="Вежливость",grammar="Грамотность",clarity="Понятность",coverage="Полнота",conflict="Работа с конфликтом")


def score(result,weights):
    pairs=[(result[k]["score"],weights.get(k,1)) for k in LABELS if k in result]
    total=sum(w for _,w in pairs)
    return round(sum(x*w for x,w in pairs)/total) if total else None


def assess(t):
    rows=t.comments.filter(author__isnull=False).order_by("-pk").values_list("author__role","text")[:18]
    evidence=[]
    source=[]
    for role,text in reversed(list(rows)):
        text=re.sub(r"[^ ]+@[^ ]+|https?://[^ ]+|[0-9]{4,}|(?:пароль|код|токен)[: ]+[^ ]+","[скрыто]",text[:300],flags=re.I)
        if role=="manager":
            evidence.append(text)
        source.append(("Сотрудник: " if role=="manager" else "Клиент: ")+text)
    if not evidence:
        return {}
    obj=json.loads(compose("quality",chr(10).join(source)))
    if not isinstance(obj,dict):
        raise ValueError()
    result={}
    for key in LABELS:
        item=obj.get(key)
        if not isinstance(item,dict):
            continue
        value=item.get("score")
        quote=item.get("quote")
        if type(value) is int and 0<=value<=100 and isinstance(quote,str) and len(quote.strip())>=5 and any(quote in s for s in evidence):
            result[key]=dict(score=value,quote=quote,reason=str(item.get("reason") or "")[:300])
    if result:
        result["advice"]=str(obj.get("advice") or "")[:500]
    return result


def process():
    if "quality" in (Policy.objects.filter(pk=1).values_list("disabled_features",flat=True).first() or []):
        return False
    with transaction.atomic():
        job=QualityReview.objects.select_for_update().filter(status="pending",due__lte=timezone.now(),ticket__status__in=["resolved","closed"]).order_by("due").first()
        if not job:
            return False
        job.attempts+=1
        job.due=timezone.now()+timedelta(minutes=5)
        job.save(update_fields=["attempts","due"])
    try:
        result=assess(job.ticket)
        status="ready"
    except (WriterUnavailable,ValueError,TypeError):
        status="failed" if job.attempts>=3 else "pending"
        result={}
    QualityReview.objects.filter(pk=job.pk,attempts=job.attempts).update(status=status,result=result)
    return True
