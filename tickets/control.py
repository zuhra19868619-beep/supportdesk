from datetime import timedelta
from django.utils import timezone
from django.db import transaction
from django.db.models import Count, Avg, Sum, Q, Min, Max, F
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from .team import ChiefOnly, policy
from .models import Ticket, DeskEvent, ModelCall, Policy, ReportThread
from .meter import FEATURES
from .metrics import metrics as report, explain

TARGETS=[240,60,30,15,5]
END=("resolved","closed")


def queue(settings):
    now=timezone.now()
    rows=Ticket.objects.exclude(status__in=END).filter(ai_enabled=False).annotate(
        first=Min("comments__created_at",filter=Q(comments__author__role="manager")),
        human=Max("comments__created_at",filter=Q(comments__author__role="manager")),
        client=Max("comments__created_at",filter=Q(comments__author_id=F("author_id"))))
    waiting=rows.filter(Q(human=None)|Q(client__gt=F("human")))
    data=[]
    from .models import Comment
    batch=list(waiting.select_related("desk__assignee").order_by("-priority","created_at")[:100])
    condition=Q(pk__in=[])
    for item in batch:
        if item.human:
            condition |= Q(ticket_id=item.pk,author_id=item.author_id,created_at__gt=item.human)
    starts=dict(Comment.objects.filter(condition).values("ticket_id").annotate(at=Min("created_at")).values_list("ticket_id","at"))
    for t in batch:
        started=starts.get(t.pk,t.created_at)
        target=(settings.targets or TARGETS)[t.priority]*60
        age=int((now-started).total_seconds())
        owner=getattr(getattr(t,"desk",None),"assignee",None)
        data.append(dict(id=t.pk,priority=t.priority,owner=owner.username if owner else "Очередь",
                         age=age,left=target-age,target=target,first=t.first is None))
    return {"rows":data,"waiting":waiting.count(),"ai":Ticket.objects.exclude(status__in=END).filter(ai_enabled=True).count()}


class ReportAccess(ChiefOnly):
    def has_permission(self,request,view):
        if super().has_permission(request,view):
            return True
        user=request.user
        if not user.is_authenticated or user.role!="manager" or not getattr(getattr(user,"operator",None),"analytics",False):
            return False
        if request.method=="GET":
            return request.query_params.get("view") in ("reports","thread","assistant")
        return request.method=="POST" and isinstance(request.data,dict) and request.data.get("op") in ("ask","remove","rename")


class Control(APIView):
    permission_classes=[ReportAccess]

    def get(self,request):
        days=serializers.ChoiceField(choices=[1,7,30]).run_validation(request.query_params.get("days",7))
        view=request.query_params.get("view")
        config=policy()
        if view in ("workforce","monitor"):
            from .workforce import roster,MODES,STATES,Category
            staff=list(roster(config))
            if view=="workforce":
                return Response(dict(staff=staff,states=STATES,modes=MODES,strategy=config.strategy,auto=config.auto_assign,
                    categories=list(Category.objects.values("id","name"))))
            from .models import Incident
            active=Ticket.objects.exclude(status__in=END)
            links={}
            for tid,uid in active.filter(desk__assignee__isnull=False).values_list("pk","desk__assignee_id").order_by("-priority","pk")[:500]:
                links.setdefault(uid,[]).append(tid)
            for item in staff:
                item["links"]=links.get(item["uid"],[])
            return Response(dict(**queue(config),targets=config.targets or TARGETS,staff=staff,active=active.count(),
                critical=Incident.objects.filter(active=True,severity="Критический").count()))
        if view=="grants":
            from .models import Operator
            return Response(list(Operator.objects.filter(user__is_active=True,user__role="manager").values("pk","user__username","analytics")))
        if view=="rules":
            from .models import Rule
            return Response(dict(auto=config.auto_assign,capacity=config.capacity,items=list(Rule.objects.order_by("-pk").values("id","minutes","priority","raise_to","enabled")[:100])))
        if view=="versions":
            from .models import Revision,Article
            from .models import DraftSchedule
            schedule=DraftSchedule.objects.filter(pk=1).values("enabled","due","status").first()
            return Response(dict(schedule=schedule,versions=list(Revision.objects.order_by("-pk").values("id","title","saved","actor__username")[:50]),
                drafts=list(Article.objects.filter(published=False).order_by("-updated_at").values("title","id")[:50])))
        if view=="customer":
            pk=serializers.IntegerField(min_value=1).run_validation(request.query_params.get("id"))
            ticket=get_object_or_404(Ticket.objects.select_related("author"),pk=pk)
            rows=Ticket.objects.filter(author=ticket.author)
            return Response(dict(joined=ticket.author.date_joined,total=rows.count(),open=rows.exclude(status__in=END).count(),
                resolved=rows.filter(status="resolved").count(),rating=rows.aggregate(value=Avg("rating"))["value"],
                history=list(rows.order_by("-pk").values("id","title","status","category__name","created_at")[:25])))
        if view=="reviews":
            from .review import LABELS,score,QualityReview
            items=QualityReview.objects.order_by("-pk").values("ticket_id","status","result","override","comment")[:40]
            return Response(dict(labels=LABELS,weights=config.weights,items=[dict(i,score=score(i["result"],config.weights)) for i in items]))
        if view=="quality":
            from django.db.models import OuterRef,Subquery
            from .models import Comment
            first=Comment.objects.filter(ticket_id=OuterRef("pk"),author__role="manager").order_by("pk")
            rows=Ticket.objects.filter(created_at__gte=timezone.now()-timedelta(days=days)).annotate(
                responder=Subquery(first.values("author__username")[:1]),at=Subquery(first.values("created_at")[:1]))
            results=rows.filter(at__isnull=False).values("responder").annotate(
                total=Count("id"),wait=Avg(F("at")-F("created_at")),stars=Avg("rating"),rated=Count("rating"))
            return Response([dict(r,wait=round(r["wait"].total_seconds())) for r in results])
        if view=="incident_detail":
            from .models import Incident
            from .team import User
            pk=serializers.IntegerField(min_value=1).run_validation(request.query_params.get("id"))
            obj=get_object_or_404(Incident,pk=pk)
            return Response(dict(owner=obj.owner_id,
                staff=list(User.objects.filter(role="manager",is_active=True).values("id","username")),
                cases=list(obj.cases.order_by("-created_at").values("id","title","status")[:100]),
                events=list(DeskEvent.objects.filter(detail__startswith=f"#{pk} ",kind__startswith="incident").order_by("-pk").values("created","detail","actor__username")[:30])))
        if view=="incidents":
            from .incidents import Incident,STATES
            items=Incident.objects.annotate(users=Count("cases__author",distinct=True),tickets=Count("cases"),first=Min("cases__created_at"),last=Max("cases__created_at")).order_by("-active","-opened")
            return Response(dict(threshold=config.threshold,states=STATES,rows=list(items.values("pk","topic","users","tickets","severity","state","first","last")[:50])))

        if view=="agent_log":
            from .models import AgentAction
            q=request.query_params
            rows=AgentAction.objects.select_related("customer","ticket").order_by("-pk")
            if q.get("from"):
                rows=rows.filter(created__date__gte=serializers.DateField().run_validation(q["from"]))
            if q.get("to"):
                rows=rows.filter(created__date__lte=serializers.DateField().run_validation(q["to"]))
            if q.get("customer"):
                rows=rows.filter(customer__username__icontains=serializers.CharField(max_length=80).run_validation(q["customer"]))
            if q.get("agent"):
                rows=rows.filter(agent=serializers.CharField(max_length=40).run_validation(q["agent"]))
            if q.get("kind"):
                rows=rows.filter(kind=serializers.CharField(max_length=24).run_validation(q["kind"]))
            if q.get("outcome"):
                rows=rows.filter(outcome=serializers.ChoiceField(choices=["ok","handoff","blocked","error"]).run_validation(q["outcome"]))
            if q.get("before"):
                rows=rows.filter(pk__lt=serializers.IntegerField(min_value=1).run_validation(q["before"]))
            page=list(rows[:51])
            more=len(page)>50
            items=[dict(id=r.pk,created=r.created,agent=r.agent,ticket=r.ticket_id,customer=r.customer.username if r.customer else None,
                        kind=r.kind,outcome=r.outcome,summary=r.summary,sources=r.sources) for r in page[:50]]
            return Response(dict(items=items,next=items[-1]["id"] if more else None,
                agents=list(AgentAction.objects.order_by("agent").values_list("agent",flat=True).distinct()),
                kinds=list(AgentAction.objects.order_by("kind").values_list("kind",flat=True).distinct())))
        if view=="audit":
            return Response(list(DeskEvent.objects.order_by("-pk").values("actor__username","kind","detail","ticket_id","created")[:100]))
        if view=="tokens":
            from .usage import build,period
            env=serializers.ChoiceField(choices=["production","test"]).run_validation(request.query_params.get("env","production"))
            first=serializers.DateField(required=False).run_validation(request.query_params.get("from")) if request.query_params.get("from") else None
            last=serializers.DateField(required=False).run_validation(request.query_params.get("to")) if request.query_params.get("to") else None
            if bool(first)!=bool(last) or (first and (last<first or (last-first).days>365)):
                raise serializers.ValidationError("Укажите период: не более 366 дней")
            start,end=period(first,last,days)
            return Response(build(start,end,env))
        if view=="usage":
            rows=ModelCall.objects.filter(created__gte=timezone.now()-timedelta(days=days)).values("feature").annotate(
                total=Count("pk"),errors=Count("pk",filter=Q(ok=False)),tokens=Sum("tokens"),
                hits=Count("pk",filter=Q(cached=True)),ms=Avg("elapsed"))
            return Response(dict(rows=list(rows),features=FEATURES,disabled=config.disabled_features))
        if view=="assistant":
            row=ReportThread.objects.filter(owner=request.user).order_by("-updated").first()
            return Response(dict(id=row.pk,entries=row.entries) if row else dict(id=None,entries=[]))
        if view=="reports":
            stats=report(days)
            if not ChiefOnly().has_permission(request,self):
                stats["links"]=[]
            return Response(dict(stats=stats,threads=list(ReportThread.objects.filter(owner=request.user).order_by("-updated").values("id","name")[:50])))
        if view=="thread":
            pk=serializers.IntegerField(min_value=1).run_validation(request.query_params.get("id"))
            return Response(get_object_or_404(ReportThread,owner=request.user,pk=pk).entries)
        raise serializers.ValidationError("Раздел не найден")

    def post(self,request):
        intent=None
        if isinstance(request.data,dict) and request.data.get("op")=="ask":
            from .metrics import interpret
            question=serializers.CharField(max_length=300).run_validation(request.data.get("value"))
            if request.data.get("id") is not None:
                pk=serializers.IntegerField(min_value=1).run_validation(request.data["id"])
                get_object_or_404(ReportThread,owner=request.user,pk=pk)
            from .assistant import quick_request
            from .analyst import wants_analysis
            if not quick_request(question) and not wants_analysis(question):
                intent=interpret(question)
            self.check_permissions(request)
        return self.update_control(request,intent)

    @transaction.atomic
    def update_control(self,request,intent):
        d=request.data
        op=d.get("op")
        if op in ("ask","rename","remove"):
            row=None
            if d.get("id") is not None:
                pk=serializers.IntegerField(min_value=1).run_validation(d["id"])
                row=get_object_or_404(ReportThread.objects.select_for_update(),pk=pk,owner=request.user)
            if op=="remove" and row:
                row.delete()
                return Response({"ok":True})
            q=serializers.CharField(max_length=300).run_validation(d.get("value"))
            if op=="rename" and row:
                row.name=q[:100]
            elif op=="ask":
                days=serializers.ChoiceField(choices=[1,7,30]).run_validation(d.get("days",7))
                if row is None:
                    row=ReportThread(owner=request.user,name=q[:80])
                import re
                from .assistant import chat_command, FOLLOWUP, PERIOD
                current=serializers.IntegerField(min_value=1,max_value=10**17-1,allow_null=True).run_validation(d.get("ticket"))
                reply=chat_command(request.user,q,current)
                if reply is None:
                    from .analyst import analyze
                    reply=analyze(request.user,q,current)
                if reply is not None:
                    effect=reply.pop("effect",None)
                    row.entries=(row.entries+[dict(question=q,**reply)])[-100:]
                    row.save()
                    return Response(dict(id=row.pk,entries=row.entries,effect=effect))
                query=q
                text=intent or q.lower()
                if FOLLOWUP.fullmatch(q):
                    old=next((x.get("context") for x in reversed(row.entries) if x.get("stats") and x.get("context")),None)
                    period=re.search(PERIOD,q,re.I).group(0).lower()
                    base=re.sub(PERIOD,"",old,flags=re.I).strip(" ?.") if old else "сколько обращений"
                    query=(base or "сколько обращений")[:260]+" "+period
                    text=query.lower()
                data=report(days,query)
                if not ChiefOnly().has_permission(request,self):
                    data["links"]=[]
                answer=explain(text,data)
                if any(word in query.lower() for word in ("завтра","послезавтра")):
                    answer="Будущих данных ещё нет. Я могу показать реальные показатели за сегодня, вчера или другой прошедший период."
                elif answer is not None:
                    pass
                elif "почему" in text:
                    answer="Недостаточно данных для вывода."
                elif "оцен" in text or "качеств" in text:
                    answer="Средняя оценка: "+str(round(data["stars"],2))+" из 5." if data["rated"] else "Нет оценок."
                elif "категор" in text or "част" in text:
                    answer="Частые категории: "+", ".join(str(r["category__name"])+": "+str(r["n"]) for r in data["categories"])
                elif "сравн" in text:
                    answer="Обращений за предыдущий период: "+str(data["previous"])+". Изменение: "+(str(data["change"])+"%" if data["change"] is not None else "нет базы сравнения")
                elif ("решил" in text or "решено" in text) and ("ии" in text or "интеллект" in text):
                    answer="Недостаточно данных для подтверждения решения именно ИИ."
                elif ("сколько" in text and ("обращен" in text or re.search(PERIOD,text,re.I))) or "отчёт" in text or "отчет" in text:
                    answer="Поступило: "+str(data["total"])+". Решено за период: "+str(data["solved"])
                else:
                    answer="Недостаточно данных. Поддерживаются количество, оценки, категории и сравнение."
                row.entries=(row.entries+[dict(question=q,answer=answer,stats=data,context=query)])[-100:]
            else:
                raise serializers.ValidationError("Нужен диалог")
            row.save()
            return Response({"id":row.pk,"entries":row.entries})
        config=Policy.objects.select_for_update().get(pk=1)
        ticket=None
        detail=""
        if op=="draft_clock":
            from .models import DraftSchedule
            from .draft_clock import INTERVAL
            from django.utils.timezone import now
            enabled=serializers.BooleanField().run_validation(d.get("value"))
            job,_=DraftSchedule.objects.select_for_update().get_or_create(pk=1)
            if job.enabled!=enabled:
                job.enabled=enabled
                job.due=now()+INTERVAL if enabled else None
                job.status="Ожидает проверки" if enabled else "Выключено"
                job.save()
            detail=str(enabled)
        elif op=="workforce":
            from .workforce import Operator,Preferences
            row=get_object_or_404(Operator.objects.select_for_update(),pk=serializers.IntegerField(min_value=1).run_validation(d.get("id")))
            form=Preferences(data=d.get("value"))
            form.is_valid(raise_exception=True)
            row.preferences=form.validated_data
            row.save(update_fields=["preferences"])
            detail="operator #"+str(row.pk)
        elif op=="strategy":
            from .workforce import MODES
            strategy=serializers.ChoiceField(choices=["manual",*MODES]).run_validation(d.get("value"))
            config.auto_assign=strategy!="manual"
            if config.auto_assign:
                config.strategy=strategy
            config.save(update_fields=["strategy","auto_assign"])
            detail=strategy
        elif op=="grant":
            from .models import Operator
            row=get_object_or_404(Operator.objects.select_for_update(),pk=serializers.IntegerField(min_value=1).run_validation(d.get("id")))
            row.analytics=serializers.BooleanField().run_validation(d.get("value"))
            row.save(update_fields=["analytics"])
            detail=f"operator #{row.pk} analytics={row.analytics}"
        elif op=="weights":
            from .review import LABELS
            params=serializers.DictField(child=serializers.IntegerField(min_value=0,max_value=100)).run_validation(d.get("value"))
            if set(params)!=set(LABELS) or not sum(params.values()):
                raise serializers.ValidationError("Укажите положительный вес хотя бы одного критерия")
            config.weights=params
            config.save(update_fields=["weights"])
            detail=str(params)
        elif op=="review":
            from .review import QualityReview
            pk=serializers.IntegerField(min_value=1).run_validation(d.get("id"))
            row=get_object_or_404(QualityReview.objects.select_for_update(),ticket_id=pk,status="ready")
            params=serializers.DictField().run_validation(d.get("value"))
            row.override=serializers.IntegerField(min_value=0,max_value=100).run_validation(params.get("score"))
            row.comment=serializers.CharField(max_length=1000).run_validation(params.get("comment"))
            row.reviewer=request.user
            row.save(update_fields=["override","comment","reviewer"])
            ticket=row.ticket
            detail=str(row.override)
        elif op=="assign_mode":
            config.auto_assign=serializers.BooleanField().run_validation(d.get("value"))
            config.capacity=serializers.IntegerField(min_value=1,max_value=100).run_validation(d.get("id"))
            config.save(update_fields=["auto_assign","capacity"])
            detail=str(config.auto_assign)
        elif op in ("rule","preview","enable"):
            from .routing import Rule,candidates
            if op=="enable":
                obj=get_object_or_404(Rule,pk=serializers.IntegerField(min_value=1).run_validation(d.get("id")))
                obj.enabled=serializers.BooleanField().run_validation(d.get("value"))
            else:
                params=serializers.DictField().run_validation(d.get("value"))
                level=serializers.IntegerField(min_value=0,max_value=4)
                obj=Rule(minutes=serializers.IntegerField(min_value=1,max_value=43200).run_validation(params.get("minutes")),priority=level.run_validation(params.get("priority")),raise_to=level.run_validation(params.get("raise_to")))
                if op=="preview":
                    return Response({"count":candidates(obj).count()})
            obj.save()
            detail=str(obj.pk)
        elif op=="restore":
            from .models import Revision,Article
            pk=serializers.IntegerField(min_value=1).run_validation(d.get("id"))
            version=get_object_or_404(Revision,pk=pk)
            Article.objects.create(title=version.title,body=version.body,published=False)
            detail=str(pk)
        elif op=="threshold":
            config.threshold=serializers.IntegerField(min_value=2,max_value=500).run_validation(d.get("value"))
            config.save(update_fields=["threshold"])
            detail=str(config.threshold)
        elif op in ("incident_owner","incident_link","incident_unlink","incident_message"):
            from .models import Incident
            from .team import User
            pk=serializers.IntegerField(min_value=1).run_validation(d.get("id"))
            obj=get_object_or_404(Incident.objects.select_for_update(),pk=pk)
            if op=="incident_message":
                payload=serializers.DictField().run_validation(d.get("value"))
                if payload.get("confirm") is not True:
                    raise serializers.ValidationError("Необходимо подтверждение")
                text=serializers.CharField(max_length=2000).run_validation(payload.get("text"))
                ids=serializers.ListField(child=serializers.IntegerField(min_value=1),min_length=1,max_length=50).run_validation(payload.get("ids"))
                key=serializers.UUIDField().run_validation(payload.get("key"))
                detail=f"#{pk} отправка {key}"
                if DeskEvent.objects.filter(kind=op,detail=detail).exists():
                    return Response({"ok":True})
                selected=list(obj.cases.select_for_update().filter(pk__in=ids).order_by("pk"))
                if len(selected)!=len(ids):
                    raise serializers.ValidationError("Проверьте состав инцидента")
                for case in selected:
                    case.comments.create(text=text,author=request.user)
                    case.save(update_fields=["updated_at"])
            else:
                value=serializers.IntegerField(min_value=1).run_validation(d.get("value"))
                if op=="incident_owner":
                    obj.owner=get_object_or_404(User,pk=value,role="manager",is_active=True)
                    obj.save(update_fields=["owner"])
                else:
                    case=get_object_or_404(Ticket,pk=value)
                    if op=="incident_link":
                        obj.excluded.remove(case)
                        obj.cases.add(case)
                    else:
                        obj.cases.remove(case)
                        obj.excluded.add(case)
                detail=f"#{pk} {op} {value}"
        elif op=="incident":
            from .incidents import Incident,STATES
            pk=serializers.IntegerField(min_value=1).run_validation(d.get("id"))
            obj=get_object_or_404(Incident.objects.select_for_update(),pk=pk)
            obj.state=serializers.ChoiceField(choices=STATES).run_validation(d.get("value"))
            obj.active=obj.state not in STATES[-2:]
            if obj.active and Incident.objects.filter(active=True,category=obj.category,topic=obj.topic).exclude(pk=pk).exists():
                raise serializers.ValidationError("Уже есть активный инцидент")
            obj.save()
            detail=f"#{pk} {obj.state}"
        elif op=="targets":
            config.targets=serializers.ListField(child=serializers.IntegerField(min_value=1,max_value=43200),min_length=5,max_length=5).run_validation(d.get("value"))
            detail=str(config.targets)
            config.save(update_fields=["targets"])
        elif op=="features":
            config.disabled_features=serializers.ListField(child=serializers.ChoiceField(choices=FEATURES),max_length=len(FEATURES)).run_validation(d.get("value"))
            detail=",".join(config.disabled_features)
            config.save(update_fields=["disabled_features"])
        elif op=="priority":
            pk=serializers.IntegerField(min_value=1).run_validation(d.get("id"))
            ticket=get_object_or_404(Ticket.objects.select_for_update(),pk=pk)
            ticket.priority=serializers.IntegerField(min_value=0,max_value=4).run_validation(d.get("value"))
            ticket.save(update_fields=["priority"])
            detail=str(ticket.priority)
        else:
            raise serializers.ValidationError("Неизвестное действие")
        DeskEvent.objects.create(actor=request.user,kind=op,ticket=ticket,detail=detail)
        return Response({"ok":True})
