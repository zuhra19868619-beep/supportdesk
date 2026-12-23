from datetime import timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Avg, Count, Exists, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce, TruncDate
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from .ai_service import generate_ai_response, NO_ANSWER
from .writing import compose
from .knowledge import ManagerOnly
from .team import visible, require_owner, chief, policy, ChiefOnly
from rest_framework.exceptions import PermissionDenied
from .models import Ticket, Comment, Category, DeskCase, ReplyTemplate, TeamEntry, Presence

User = get_user_model()
TZ = ZoneInfo('Asia/Samarkand')
FINAL = ('closed', 'resolved')
ACTIVE = ~Q(status__in=FINAL)


def heartbeat(user):
    now = timezone.now()
    if not Presence.objects.filter(user=user, seen__gt=now-timedelta(seconds=35)).exists():
        Presence.objects.update_or_create(user=user, defaults={'seen': now})


def online(user):
    p = getattr(user, 'presence', None)
    return bool(p and p.seen > timezone.now()-timedelta(seconds=75))


def agent_details(ticket):
    desk = getattr(ticket, 'desk', None)
    return dict(email=ticket.author.email, category=ticket.category_id,
                assigned=desk.assignee_id if desk else None, tags=desk.tags if desk else [],
                created=ticket.created_at, updated=ticket.updated_at, online=online(ticket.author),
                entries=list(ticket.team_entries.order_by('-pk').values(
                    'id', 'text', 'author__username', 'task', 'done', 'created')))


def staff():
    return User.objects.filter(role='manager', is_active=True)


def stats():
    today = timezone.localtime(timezone.now(), TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=6)
    opened = Ticket.objects.filter(created_at__gte=start)
    solved = Ticket.objects.filter(status='resolved').annotate(finished=Coalesce('desk__solved_at', 'updated_at'))
    first = Comment.objects.filter(ticket_id=OuterRef('pk'), author__role='manager', is_ai=False).order_by('created_at')
    times = Ticket.objects.annotate(delay=Subquery(first.values('created_at')[:1])-F('created_at'))
    counts = Ticket.objects.aggregate(**{s: Count('pk', filter=Q(status=s)) for s, _ in Ticket.STATUS_CHOICES})
    days = [(start+timedelta(days=i)).date() for i in range(7)]

    def series(rows, field, avg=False):
        metric = Avg('delay') if avg else Count('pk')
        values = rows.annotate(day=TruncDate(field, tzinfo=TZ)).values('day').annotate(n=metric)
        lookup = {v['day']: round(v['n'].total_seconds()) if avg else v['n']
                  for v in values if v['n'] is not None}
        return [lookup.get(day, None if avg else 0) for day in days]

    mean = times.aggregate(n=Avg('delay'))['n']
    return dict(counts=counts, days=days, average=round(mean.total_seconds()) if mean is not None else None,
                new=series(opened, 'created_at'),
                in_progress=series(opened.filter(status='in_progress'), 'created_at'),
                resolved=series(solved.filter(finished__gte=start), 'finished'),
                response=series(times.filter(created_at__gte=start), 'created_at', True))


class DraftLimit(UserRateThrottle):
    rate = '12/min'
    scope = 'drafts'


class DeskViewSet(viewsets.GenericViewSet):
    permission_classes = [ManagerOnly]
    queryset = Ticket.objects.all()

    def get_queryset(self):
        return visible(self.request.user)

    def list(self, request):
        heartbeat(request.user)
        params = request.query_params
        latest = Comment.objects.filter(ticket_id=OuterRef('pk')).order_by('-pk')
        unread = Comment.objects.filter(ticket_id=OuterRef('pk'), read_by_manager_at=None,
                                        author_id=OuterRef('author_id'))
        available=visible(request.user,queue=True)
        base = available.annotate(unread=Exists(unread))
        if params.get('mine') == '1':
            base = base.filter(desk__assignee=request.user)
        if params.get('unread') == '1':
            base = base.filter(unread=True)
        if params.get('category'):
            base = base.filter(category_id=serializers.IntegerField().run_validation(params['category']))
        if params.get('agent'):
            base = base.filter(desk__assignee_id=serializers.IntegerField().run_validation(params['agent']))
        q = params.get('q', '').strip()[:120]
        if q:
            condition = (Q(title__icontains=q) | Q(description__icontains=q) |
                         Q(author__username__icontains=q) | Q(author__email__icontains=q) |
                         Q(desk__tags__icontains=q) | Q(Exists(latest.filter(text__icontains=q))))
            number = q.lstrip('#')
            if number.isascii() and number.isdigit() and len(number)<18:
                condition |= Q(pk=int(number))
            base = base.filter(condition)
        counts = dict(base.values('status').annotate(n=Count('pk')).values_list('status','n'))
        status = params.get('status')
        if status:
            base = base.filter(status=status)
        from .sentiment import quick
        customer=latest.filter(author_id=OuterRef("author_id"))
        base=base.annotate(client_text=Subquery(customer.values("text")[:1]),client_tone=Subquery(customer.values("tone")[:1]),client_ai=Subquery(customer.values("tone_ai")[:1]))
        rows = base.select_related('author','category','desk').annotate(
            last=Subquery(latest.values('text')[:1]),
            at=Coalesce(Subquery(latest.values('created_at')[:1]), 'updated_at'))
        order = 'at' if params.get('old') == '1' else '-at'
        page = self.paginate_queryset(rows.order_by(order, '-pk'))
        result = self.get_paginated_response([
            dict(id=t.pk,tone=t.client_tone if t.client_tone is not None else quick(t.client_text or t.description),toneAI=t.client_ai, assigned=getattr(getattr(t,'desk',None),'assignee_id',None), status=t.status, category=t.category.name, at=t.at,
                 name=t.author.get_full_name() or t.author.username, ai=t.ai_enabled,
                 last=(t.last or t.description)[:160], unread=t.unread) for t in page])
        result.data.update(counts=counts, unread=available.annotate(flag=Exists(unread)).filter(flag=True).count(),
                           mine=Ticket.objects.filter(desk__assignee=request.user).count())
        return result

    @action(detail=False)
    def overview(self, request):
        leader=chief(request.user)
        agents=staff() if leader else staff().filter(pk=request.user.pk)
        team = agents.select_related('presence').annotate(
            load=Count('cases', filter=~Q(cases__ticket__status__in=FINAL)))
        categories = Category.objects.annotate(total=Count('ticket')).order_by('name')
        return Response(dict(
            prompt=policy().prompt if leader else None, enabled=policy().enabled, stats=stats() if leader else None, team=[dict(id=u.pk, name=u.get_full_name() or u.username,
                                     online=online(u), load=u.load) for u in team],
            categories=list(categories.values('id','name','total')),
            templates=list(ReplyTemplate.objects.order_by('title').values()),
            tasks=list(TeamEntry.objects.filter(ticket__in=visible(request.user),task=True,done=False).order_by('-pk').values(
                'id','ticket_id','text','author__username'))))

    @action(detail=True, methods=['post'], throttle_classes=[DraftLimit])
    def draft(self, request, pk=None):
        ticket = self.get_object()
        questions = ticket.comments.filter(author=ticket.author)
        cid = request.data.get('comment')
        if cid is not None:
            last = get_object_or_404(questions, pk=serializers.IntegerField(min_value=1).run_validation(cid))
        else:
            last = questions.order_by('-pk').first()
        question = last.text if last else ticket.description
        if request.data.get('mode') in ('task','note'):
            return Response({'text': compose(request.data['mode'], question)})
        text = generate_ai_response([{'role':'user','content':question}])
        grounded = bool(text and text.strip() and text.strip() != NO_ANSWER)
        if not grounded:
            text = ('Спасибо за вопрос! Мне нужно уточнить детали, чтобы дать вам точный ответ. '
                    'Вернусь с информацией в этом чате.')
        return Response({'text':text, 'grounded':grounded})

    @action(detail=False, methods=['post'], throttle_classes=[DraftLimit])
    def write(self, request):
        mode=request.data.get("mode")
        if mode is not None:
            from .retrieval import retrieve
            mode=serializers.ChoiceField(choices=["grammar","short","detail","simple","polite","formal","verify","en","ru","uz","rewrite"]).run_validation(mode)
            ticket=get_object_or_404(Ticket,pk=serializers.IntegerField(min_value=1).run_validation(request.data.get("ticket")))
            require_owner(request.user,ticket)
            draft=serializers.CharField(min_length=3,max_length=3000).run_validation(request.data.get("text"))
            if mode=="verify":
                q=ticket.comments.filter(author=ticket.author).order_by("-pk").values_list("text",flat=True).first() or ticket.description
                passages=retrieve(q)[:2]
                if not passages:
                    return Response({"text":"Нет подходящих опубликованных статей. Проверьте ответ вручную."})
                draft=dict(question=q[:600],draft=draft,articles=[p["text"][:900] for p in passages])
            return Response({"text":compose(mode,draft)})
        kind = serializers.ChoiceField(choices=['article','template','rewrite','sample','example']).run_validation(request.data.get('kind'))
        if kind in ("article","example") and not chief(request.user):
            raise PermissionDenied()
        text = serializers.CharField(min_length=3, max_length=6000).run_validation(request.data.get('text'))
        return Response({'text':compose(kind, text)})

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def change(self, request, pk=None):
        ticket = get_object_or_404(Ticket.objects.select_for_update(), pk=pk)
        require_owner(request.user,ticket)
        if request.data.get('field')=='assigned' and not chief(request.user):
            raise PermissionDenied()
        case, _ = DeskCase.objects.get_or_create(ticket=ticket)
        data = request.data
        field = data.get('field')
        value = data.get('value')
        def integer(v):
            return serializers.IntegerField(min_value=1).run_validation(v)
        if field == 'assigned':
            case.assignee = get_object_or_404(staff(), pk=integer(value)) if value else None
            if case.assignee and ticket.status not in FINAL:
                ticket.status = 'in_progress'
                ticket.ai_enabled = False
        elif field == 'category':
            ticket.category = get_object_or_404(Category, pk=integer(value))
        elif field == 'status':
            if value == "resolved" and ticket.status != "resolved":
                from .models import DeskEvent
                DeskEvent.objects.create(ticket=ticket,actor=request.user,kind="resolved")
            ticket.status = serializers.ChoiceField(choices=Ticket.STATUS_CHOICES).run_validation(value)
            if ticket.status != 'new':
                ticket.ai_enabled = False
            if value == 'in_progress' and not case.assignee_id:
                case.assignee = request.user
            case.solved_at = timezone.now() if value == 'resolved' else None
        elif field in ('tag','untag'):
            tag = serializers.CharField(max_length=35).run_validation(value)
            tags = [t for t in case.tags if t != tag]
            case.tags = tags + [tag] if field=='tag' else tags
            if len(case.tags)>20:
                raise ValidationError({'detail':'Допустимо до 20 тегов.'})
        elif field in ('note','task'):
            text = serializers.CharField(max_length=2000).run_validation(value)
            TeamEntry.objects.create(ticket=ticket, author=request.user, text=text, task=field=='task')
        elif field == 'complete':
            task = get_object_or_404(ticket.team_entries, pk=integer(value), task=True)
            task.done = serializers.BooleanField().run_validation(data.get('done'))
            task.save(update_fields=['done'])
        else:
            raise ValidationError({'detail':'Неизвестное действие'})
        case.save()
        ticket.save(update_fields=['updated_at','category','status','ai_enabled'])
        if field=='status' and ticket.status in FINAL:
            from .extras import queue_article
            transaction.on_commit(lambda: queue_article(ticket.pk))
        return Response({'ok':True})


class TemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReplyTemplate
        fields = ['id','title','body']


class Templates(viewsets.ModelViewSet):
    permission_classes = [ChiefOnly]
    queryset = ReplyTemplate.objects.all()
    serializer_class = TemplateSerializer


class CategoryEdit(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id','name']

    def validate_name(self, value):
        same = Category.objects.filter(name__iexact=value)
        if self.instance:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError('Категория уже существует.')
        return value


class Categories(viewsets.ModelViewSet):
    permission_classes = [ChiefOnly]
    queryset = Category.objects.all()
    serializer_class = CategoryEdit

    @transaction.atomic
    def perform_destroy(self, instance):
        category = get_object_or_404(Category.objects.select_for_update(), pk=instance.pk)
        if category.ticket_set.exists():
            raise ValidationError({'detail':'Сначала перенесите обращения в другую категорию.'})
        category.delete()
