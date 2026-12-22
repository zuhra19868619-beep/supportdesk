from datetime import timedelta
from django.db.models import Count,Q
from django.utils import timezone
from rest_framework import serializers
from .metrics import ZONE
from .models import Operator,Category,DeskCase

STATES=["В сети","Доступен","Занят","На перерыве","Не беспокоить","Не в сети"]
MODES={"load":"По нагрузке","rotate":"По очереди","skill":"Специализация","smart":"С учётом истории и нагрузки"}


class Preferences(serializers.Serializer):
    state=serializers.ChoiceField(choices=STATES)
    limit=serializers.IntegerField(min_value=1,max_value=100)
    start=serializers.IntegerField(min_value=0,max_value=23)
    end=serializers.IntegerField(min_value=1,max_value=24)
    days=serializers.ListField(child=serializers.IntegerField(min_value=0,max_value=6),min_length=1,max_length=7)
    languages=serializers.ListField(child=serializers.ChoiceField(choices=["ru","en","uz"]),max_length=3)
    skills=serializers.DictField(child=serializers.IntegerField(min_value=0,max_value=5))

    def validate(self,data):
        if data["start"]==data["end"]:
            raise serializers.ValidationError("Проверьте часы смены")
        valid=set(map(str,Category.objects.values_list("pk",flat=True)))
        if not set(data["skills"]).issubset(valid):
            raise serializers.ValidationError("Неизвестная категория")
        return data


def on_shift(pref,now):
    start,end=pref.get("start",0),pref.get("end",24)
    day=now.weekday()
    if start>end and now.hour<end:
        day=(day-1)%7
    inside=start<=now.hour<end if start<end else now.hour>=start or now.hour<end
    return inside and day in pref.get("days",range(7))


def roster(config):
    now=timezone.now().astimezone(ZONE)
    agents=Operator.objects.filter(user__role="manager",user__is_active=True).select_related("user","user__presence").annotate(
        load=Count("user__cases",filter=Q(user__cases__ticket__status__in=["new","in_progress"])))
    for op in agents:
        p=op.preferences
        online=getattr(getattr(op.user,"presence",None),"seen",None)
        state=p.get("state",STATES[0]) if online and online>=now-timedelta(seconds=45) else STATES[-1]
        limit=p.get("limit",config.capacity)
        working=on_shift(p,now)
        yield dict(id=op.pk,uid=op.user_id,name=op.user.username,pref=p,load=op.load,limit=limit,state=state,
                   available=working and state in STATES[:2] and op.load<limit,working=working,
                   last=op.last_pick.timestamp() if op.last_pick else 0)


def choose(config,t):
    import re
    lang=None
    if re.search("[а-я]",t.description,re.I):
        lang="ru"
    elif re.search("salom|yordam|iltimos|rahmat|qanday",t.description,re.I):
        lang="uz"
    elif re.search("please|hello|cannot|help",t.description,re.I):
        lang="en"
    prior=set(DeskCase.objects.filter(ticket__author=t.author,assignee__isnull=False).values_list("assignee_id",flat=True).distinct())
    candidates=[]
    for row in roster(config):
        pref=row["pref"]
        languages=pref.get("languages")
        if not row["available"] or (lang and languages and lang not in languages):
            continue
        skill=pref.get("skills",{}).get(str(t.category_id),0)
        if config.strategy=="skill" and not skill:
            continue
        ratio=row["load"]/row["limit"]
        rank={"load":ratio,"rotate":row["last"],"skill":-skill,
              "smart":ratio*5-skill-int(row["uid"] in prior)}[config.strategy]
        candidates.append((rank,ratio,row["id"],row))
    return min(candidates)[-1] if candidates else None
