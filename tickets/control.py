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
    for t in waiting.select_related("desk__assignee").order_by("-priority","created_at")[:100]:
        started=t.client if t.human else t.created_at
        target=(settings.targets or TARGETS)[t.priority]*60
        age=int((now-started).total_seconds())
        owner=getattr(getattr(t,"desk",None),"assignee",None)
        data.append(dict(id=t.pk,priority=t.priority,owner=owner.username if owner else "Очередь",
                         age=age,left=target-age,target=target,first=t.first is None))
    return {"rows":data,"waiting":waiting.count(),"ai":Ticket.objects.exclude(status__in=END).filter(ai_enabled=True).count()}


def report(days):
    end=timezone.now()
    start=end-timedelta(days=days)
    current=Ticket.objects.filter(created_at__gte=start,created_at__lt=end)
    prev=Ticket.objects.filter(created_at__gte=start-timedelta(days=days),created_at__lt=start).count()
    totals=current.aggregate(total=Count("pk"),stars=Avg("rating"),rated=Count("rating"),
        solved=Count("pk",filter=Q(status="resolved")))
    totals.update(start=start.isoformat(),end=end.isoformat(),previous=prev,
        change=round((totals["total"]-prev)*100/prev,1) if prev else None,
        categories=list(current.values("category__name").annotate(n=Count("pk")).order_by("-n")[:10]))
    return totals


class Control(APIView):
    permission_classes=[ChiefOnly]

    def get(self,request):
        days=serializers.ChoiceField(choices=[1,7,30]).run_validation(request.query_params.get("days",7))
        view=request.query_params.get("view")
        config=policy()
        if view=="rules":
            from .models import Rule
            return Response(dict(auto=config.auto_assign,capacity=config.capacity,items=list(Rule.objects.order_by("-pk").values("id","minutes","priority","raise_to","enabled")[:100])))
        if view=="versions":
            from .models import Revision,Article
            return Response(dict(versions=list(Revision.objects.order_by("-pk").values("id","title","saved","actor__username")[:50]),
                drafts=list(Article.objects.filter(published=False).order_by("-updated_at").values("title","id")[:50])))
        if view=="customer":
            pk=serializers.IntegerField(min_value=1).run_validation(request.query_params.get("id"))
            ticket=get_object_or_404(Ticket.objects.select_related("author"),pk=pk)
            rows=Ticket.objects.filter(author=ticket.author)
            return Response(dict(joined=ticket.author.date_joined,total=rows.count(),open=rows.exclude(status__in=END).count(),
                resolved=rows.filter(status="resolved").count(),rating=rows.aggregate(value=Avg("rating"))["value"],
                history=list(rows.order_by("-pk").values("id","title","status","category__name","created_at")[:25])))
        if view=="quality":
            from django.db.models import OuterRef,Subquery
            from .models import Comment
            first=Comment.objects.filter(ticket_id=OuterRef("pk"),author__role="manager").order_by("pk")
            rows=Ticket.objects.filter(created_at__gte=timezone.now()-timedelta(days=days)).annotate(
                responder=Subquery(first.values("author__username")[:1]),at=Subquery(first.values("created_at")[:1]))
            results=rows.filter(at__isnull=False).values("responder").annotate(
                total=Count("id"),wait=Avg(F("at")-F("created_at")),stars=Avg("rating"),rated=Count("rating"))
            return Response([dict(r,wait=round(r["wait"].total_seconds())) for r in results])
        if view=="incidents":
            from .incidents import Incident,STATES
            items=Incident.objects.annotate(users=Count("cases__author",distinct=True),tickets=Count("cases"),first=Min("cases__created_at"),last=Max("cases__created_at")).order_by("-active","-opened")
            return Response(dict(threshold=config.threshold,states=STATES,rows=list(items.values("pk","topic","users","tickets","severity","state","first","last")[:50])))
        if view=="monitor":
            return Response(dict(**queue(config),targets=config.targets or TARGETS))
        if view=="audit":
            return Response(list(DeskEvent.objects.order_by("-pk").values("actor__username","kind","detail","ticket_id","created")[:100]))
        if view=="usage":
            rows=ModelCall.objects.filter(created__gte=timezone.now()-timedelta(days=days)).values("feature").annotate(
                total=Count("pk"),errors=Count("pk",filter=Q(ok=False)),tokens=Sum("tokens"),
                hits=Count("pk",filter=Q(cached=True)),ms=Avg("elapsed"))
            return Response(dict(rows=list(rows),features=FEATURES,disabled=config.disabled_features))
        if view=="reports":
            return Response(dict(stats=report(days),threads=list(ReportThread.objects.filter(owner=request.user).order_by("-updated").values("id","name")[:50])))
        if view=="thread":
            pk=serializers.IntegerField(min_value=1).run_validation(request.query_params.get("id"))
            return Response(get_object_or_404(ReportThread,owner=request.user,pk=pk).entries)
        raise serializers.ValidationError("Раздел не найден")

    @transaction.atomic
    def post(self,request):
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
                data=report(days)
                text=q.lower()
                if "почему" in text or not data["total"]:
                    answer="Недостаточно данных для вывода."
                elif "оцен" in text or "качеств" in text:
                    answer="Средняя оценка: "+str(round(data["stars"],2))+" из 5." if data["rated"] else "Нет оценок."
                elif "категор" in text or "част" in text:
                    answer="Частые категории: "+", ".join(str(r["category__name"])+": "+str(r["n"]) for r in data["categories"])
                elif "сравн" in text:
                    answer="Обращений за предыдущий период: "+str(data["previous"])+". Изменение: "+(str(data["change"])+"%" if data["change"] is not None else "нет базы сравнения")
                elif "сколько обращений" in text or "отчёт" in text:
                    answer="Поступило: "+str(data["total"])+". Сейчас в статусе «Решено»: "+str(data["solved"])
                else:
                    answer="Недостаточно данных. Поддерживаются количество, оценки, категории и сравнение."
                row.entries=(row.entries+[dict(question=q,answer=answer,stats=data)])[-100:]
            else:
                raise serializers.ValidationError("Нужен диалог")
            row.save()
            return Response({"id":row.pk,"entries":row.entries})
        config=Policy.objects.select_for_update().get(pk=1)
        ticket=None
        detail=""
        if op=="assign_mode":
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
