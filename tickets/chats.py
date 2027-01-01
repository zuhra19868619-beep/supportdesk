"""Chat-first interface over existing tickets; no parallel conversation store."""
import logging
import re
import base64
import binascii
import threading

from django.db import transaction, close_old_connections
from django.db.models import OuterRef, Subquery, F, Q, Case, When, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from .ai_service import generate_ai_response, NO_ANSWER
from .models import Category, Ticket, Comment, DeskCase, Attachment, TeamEntry
from .desk import heartbeat, agent_details
from .team import visible, chief, policy, require_owner

logger = logging.getLogger(__name__)
FINAL = ('closed', 'resolved')
slots = threading.BoundedSemaphore(6)


class MessageLimit(UserRateThrottle):
    rate = '30/min'
    scope = 'chat-send'


class NewMessage(serializers.Serializer):
    text = serializers.CharField(max_length=3000)
    direct = serializers.BooleanField(default=False)
    key = serializers.RegexField(r'^[A-Za-z0-9_-]{8,40}$', required=False, allow_blank=True, default='')


def label(user):
    return 'Гость' if not user.has_usable_password() else user.username


def summary(ticket):
    return dict(id=ticket.pk, rating=ticket.rating, rating_requested=ticket.rating_requested, title=ticket.title, status=ticket.status,
                ai=ticket.ai_enabled, owner=label(ticket.author),
                at=getattr(ticket, 'activity', ticket.updated_at),
                last=getattr(ticket, 'last', None) or ticket.description,
                waiting=getattr(ticket, 'waiting', False))


def message(item, staff=False, uid=None):
    role = ('ai' if item.is_ai else 'system' if item.author_id is None
            else 'manager' if item.author.role == 'manager' else 'user')
    filename = getattr(item, 'filename', None)
    from .sentiment import quick
    internal=dict(tone=item.tone if item.tone is not None else quick(item.text),toneAI=item.tone_ai) if staff and role=="user" else {}
    if filename and filename.startswith("voice."):
        internal["voice"]=getattr(item,"voice_meta",None) or {}
    return dict(**internal,id=item.pk, reactions=list(item.reactions.values()), mine=item.reactions.get(str(uid), '') if uid else '', role=role, text=item.text, at=item.created_at, file=filename,
                read=bool(item.read_by_user_at if role == 'manager' else item.read_by_manager_at),
                sender=item.author.username if staff and role=='manager' else None)


HANDOFF = ('Спасибо за вопрос! Чтобы уточнить детали, я передал вопрос менеджеру. '
           'Он увидит нашу переписку и ответит здесь. Повторять ничего не нужно.')
GREET = 'Здравствуйте! Рады видеть вас в SupportDesk. Чем могу помочь?'
REQUEST = 'Клиент просит подключиться · Обращение #'


def greeting(text):
    return bool(re.fullmatch(r'(privet+|privetstvuyu|zdravstvuyte|salom|приветик|приве+т+|привет(ствую)?|здравствуй(те)?|доброе утро|добрый (день|вечер)|салом|assalomu alaykum|hello|hi)[\s!.,?👋]*',text.strip(),re.I))


@transaction.atomic
def finish_reply(ticket_id, question_id, result):
    ticket = Ticket.objects.select_for_update().filter(pk=ticket_id, ai_enabled=True).first()
    if not ticket or ticket.status in FINAL:
        return
    question = ticket.comments.order_by('-pk').first()
    if not question or question.pk != question_id or question.author_id != ticket.author_id:
        return
    blocked = []
    if result and result.strip() and result.strip() != NO_ANSWER:
        from .suite import check_reply, source_of, live_config
        config = live_config()
        if config is None or config['self_check']:
            blocked = check_reply(result, source_of(result))
            if blocked:
                result = NO_ANSWER
    if not result or not result.strip() or result.strip() == NO_ANSWER:
        ticket.ai_enabled = False
        ticket.status = 'new'
        question.read_by_manager_at = None
        question.save(update_fields=['read_by_manager_at'])
        TeamEntry.objects.create(ticket=ticket, task=True, text=(
            'ИИ не нашёл ответ · Обращение #' + str(ticket.pk) + ': ' + question.text
        )[:2000])
        result = HANDOFF
        handed_off = True
    else:
        handed_off = False
    ticket.comments.create(text=result, is_ai=True)
    ticket.save(update_fields=['updated_at', 'ai_enabled', 'status'])
    from .agent_log import describe_reply, log
    kind, outcome, summary, sources = describe_reply(result, handed_off)
    if blocked:
        kind, outcome, summary = "answer", "blocked", "Ответ не отправлен: " + "; ".join(blocked) + ". Обращение передано менеджеру."
    from .models import DigitalAgent
    name = DigitalAgent.objects.filter(is_live=True).values_list('name', flat=True).first()
    log(name or "auto-reply", kind, outcome, summary, ticket=ticket, sources=sources)


CLARIFY = 'Подскажите, пожалуйста, '
def dialogue(ticket_id, question_id, text):
    if greeting(text):
        return GREET
    if re.search(r'\b(оператор|менеджер|позовите менеджера|соедини(?:те)? с (?:человеком|менеджером|оператором))\b',text,re.I):
        return NO_ANSWER
    if text.lower().strip(' .!') in ('спасибо','благодарю','thanks'):
        return 'Пожалуйста! Если появятся ещё вопросы, напишите здесь.'
    prior=list(Comment.objects.filter(ticket_id=ticket_id,pk__lt=question_id).order_by('-pk').values_list('is_ai','text')[:2])
    clarifying=bool(prior and prior[0][0] and prior[0][1].startswith(CLARIFY))
    query=prior[1][1][:500]+' — '+text if clarifying and len(prior)>1 else text
    from .suite import hint, live_config
    config = live_config()
    who = Ticket.objects.filter(pk=ticket_id).select_related('author').first()
    note = hint(who.author) if who and (config is None or config['memory']) else ''
    answer=generate_ai_response([{'role':'user','content':query}], **({'hint':note} if note else {}))
    if clarifying or (answer and answer.strip() not in ('',NO_ANSWER)):
        return answer
    for pattern, detail in [
        ('парол|войти|вход|аккаунт','на каком шаге не получается войти и что написано на экране? Пароль и коды присылать не нужно.'),
        ('оплат|платёж|карт','платёж отклонён или деньги уже списаны? Не указывайте реквизиты карты.'),
        ('достав|заказ','вы хотите уточнить срок, изменить адрес или проверить статус заказа?')]:
        if re.search(pattern,text,re.I):
            return CLARIFY+detail
    return CLARIFY+'что вы хотите сделать и что происходит сейчас? Так я смогу точнее помочь.'


def reply(ticket_id, question_id, text):
    try:
        close_old_connections()
        try:
            result = dialogue(ticket_id,question_id,text)
        except Exception:
            logger.exception('Could not generate chat response')
            result = NO_ANSWER
        finish_reply(ticket_id, question_id, result)
    finally:
        close_old_connections()
        slots.release()


def schedule(item):
    if slots.acquire(blocking=False):
        try:
            threading.Thread(target=reply, args=(item.ticket_id, item.pk, item.text), daemon=True).start()
            return
        except RuntimeError:
            slots.release()
    finish_reply(item.ticket_id, item.pk, NO_ANSWER)


def replay(ticket, user, key):
    dup = ticket.comments.filter(author=user, client_key=key).first() if key else None
    if not dup:
        return None
    file = Attachment.objects.filter(comment=dup).first()
    if file:
        dup.filename = file.filename
        dup.voice_meta = file.voice_meta
    return message(dup, user.role == 'manager', user.pk)


def post(ticket, user, text, upload=None, key=''):
    again = replay(ticket, user, key)
    if again:
        return again
    if user.role == 'manager':
        ticket.ai_enabled = False
        ticket.status = 'in_progress'
        case, _ = DeskCase.objects.get_or_create(ticket=ticket)
        if not case.assignee_id:
            case.assignee = user
            case.save(update_fields=['assignee'])
    from .sentiment import quick, schedule_tone
    item = ticket.comments.create(author=user,text=text,client_key=key,tone=quick(text) if user.role=="user" else None)
    if isinstance(upload,dict) and upload.get('name') in ('voice.webm','voice.mp4','voice.ogg'):
        body=audio_bytes(upload.get('data'),upload['name'])
        meta=dict(
            bars=serializers.ListField(child=serializers.IntegerField(min_value=0,max_value=100),
                max_length=32).run_validation(upload.get("bars",[])),
            seconds=serializers.IntegerField(min_value=0,max_value=46).run_validation(upload.get("seconds",0)))
        Attachment.objects.create(comment=item,filename=upload["name"],content=body,voice_meta=meta)
        item.voice_meta=meta
        item.filename=upload['name']
    elif upload:
        if user.role != 'manager':
            raise PermissionDenied()
        if not isinstance(upload, dict):
            raise ValidationError({'detail':'Некорректное вложение'})
        name = serializers.RegexField(r'^[\w. ()-]{1,160}\.(?:pdf|png|jpg|jpeg|txt)$').run_validation(upload.get('name'))
        try:
            body = base64.b64decode(upload.get('data'), validate=True)
        except (binascii.Error, ValueError, TypeError):
            raise ValidationError({'detail':'Ошибка чтения файла'})
        if not body or len(body)>1500000:
            raise ValidationError({'detail':'Размер вложения — до 1,5 МБ.'})
        Attachment.objects.create(comment=item,filename=name,content=body)
        item.filename = name
    ticket.save(update_fields=['updated_at', 'ai_enabled', 'status'])
    from .intents import handle
    handled = user.role=="user" and handle(ticket,item)
    if ticket.ai_enabled and not handled and not (getattr(item,'voice_meta',None) and text=='Голосовое сообщение'):
        transaction.on_commit(lambda: schedule(item))
    if user.role=="user" and not handled and len(text)>=35:
        transaction.on_commit(lambda: schedule_tone(item))
    return message(item,user.role=='manager',user.pk)


from .extras import Extras, audio_bytes, queue_article


class ChatViewSet(Extras,viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]

    def get_throttles(self):
        return [MessageLimit()] if self.request.method == 'POST' else []

    def get_queryset(self):
        chats = Ticket.objects.all()
        if self.request.user.role != 'manager':
            chats = chats.filter(author=self.request.user)
        else:
            chats = visible(self.request.user)
        return chats

    def list(self, request):
        heartbeat(request.user)
        latest = Comment.objects.filter(ticket_id=OuterRef('pk')).order_by('-pk')
        chats = self.get_queryset().select_related('author').annotate(
            last=Subquery(latest.values('text')[:1]),
            last_author=Subquery(latest.values('author_id')[:1]),
            activity=Coalesce(Subquery(latest.values('created_at')[:1]), 'updated_at'),
            waiting=Case(When(Q(ai_enabled=False) & ~Q(status__in=FINAL) &
                              (Q(status='new') | Q(last_author=F('author_id'))),
                              then=Value(True)), default=Value(False)),
        )
        if request.user.role == 'manager':
            mode = request.query_params.get('mode')
            if mode == 'queue':
                chats = chats.filter(ai_enabled=False).exclude(status__in=FINAL)
            elif mode == 'ai':
                chats = chats.filter(ai_enabled=True).exclude(status__in=FINAL)
            elif mode == 'done':
                chats = chats.filter(status__in=FINAL)
        q = request.query_params.get('q', '').strip()[:120]
        if q:
            condition = Q(title__icontains=q) | Q(description__icontains=q)
            if q.isascii() and q.isdigit() and len(q) < 18:
                condition |= Q(pk=int(q))
            chats = chats.filter(condition)
        order = ['-waiting'] if request.user.role == 'manager' else []
        page = self.paginate_queryset(chats.order_by(*order, '-activity', '-pk'))
        return self.get_paginated_response([summary(t) for t in page])

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def react(self, request, pk=None):
        ticket = self.get_object()
        if request.user.role=='manager':
            require_owner(request.user,ticket)
        mid=serializers.IntegerField(min_value=1).run_validation(request.data.get('message'))
        emoji=serializers.ChoiceField(choices=['👍','❤️','🙏','👎']).run_validation(request.data.get('emoji'))
        item=get_object_or_404(ticket.comments.select_for_update(),pk=mid)
        if not item.author_id and not item.is_ai:
            raise PermissionDenied()
        key=str(request.user.pk)
        if item.reactions.get(key)==emoji:
            del item.reactions[key]
        else:
            item.reactions[key]=emoji
        item.save(update_fields=['reactions'])
        return Response({'reactions':list(item.reactions.values()),'mine':item.reactions.get(key,'')})

    def retrieve(self, request, pk=None):
        ticket = self.get_object()
        rows = ticket.comments.select_related('author').annotate(filename=F('attachment__filename'),voice_meta=F('attachment__voice_meta'))
        before = request.query_params.get('before')
        if before:
            rows = rows.filter(pk__lt=serializers.IntegerField(min_value=1).run_validation(before))
        batch = list(rows.order_by('-pk')[:61])
        if request.user.role == 'manager' and batch:
            ticket.comments.filter(pk__in=[c.pk for c in batch[:60]], author=ticket.author,
                                   read_by_manager_at__isnull=True).update(read_by_manager_at=timezone.now())
        elif batch:
            ticket.comments.filter(pk__in=[c.pk for c in batch[:60]],author__role='manager',
                                   read_by_user_at__isnull=True).update(read_by_user_at=timezone.now())
        private = agent_details(ticket) if request.user.role == 'manager' else {}
        return Response(dict(**summary(ticket), **private, description=ticket.description,
                             messages=[message(c,request.user.role=='manager',request.user.pk) for c in reversed(batch[:60])], more=len(batch) > 60))

    @action(detail=True, methods=['get'])
    def download(self, request, pk=None):
        ticket = self.get_object()
        cid = serializers.IntegerField(min_value=1).run_validation(request.query_params.get('comment'))
        file = get_object_or_404(Attachment, comment__ticket=ticket, comment_id=cid)
        return Response({'name':file.filename,'data':base64.b64encode(file.content).decode('ascii')},
                        headers={'Cache-Control':'no-store'})

    @transaction.atomic
    def create(self, request):
        form = NewMessage(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        user = request.user
        if user.role != 'user':
            raise PermissionDenied()
        old = Comment.objects.filter(author=user, client_key=data['key'], ticket__author=user).select_related('ticket').first() if data['key'] else None
        if old:
            return Response(dict(**summary(old.ticket), messages=[replay(old.ticket, user, data['key'])], more=False), status=201)
        category = Category.objects.order_by('pk').first() or Category.objects.create(name='Поддержка')
        text = data['text']
        ticket = Ticket.objects.create(author=user, category=category, title=' '.join(text.split())[:90],
                                       description=text, ai_enabled=not data['direct'] and policy().enabled)
        item = post(ticket, user, text, request.data.get('file'), data['key'])
        return Response(dict(**summary(ticket), messages=[item], more=False), status=201)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def send(self, request, pk=None):
        ticket = get_object_or_404(Ticket.objects.select_for_update(), pk=pk)
        if request.user.role=='manager':
            require_owner(request.user,ticket)
        elif ticket.author_id!=request.user.pk:
            from django.http import Http404
            raise Http404
        if ticket.status in FINAL:
            raise ValidationError({'detail': 'Чат завершён. Начните новый чат.'})
        form = NewMessage(data=request.data)
        form.is_valid(raise_exception=True)
        return Response(post(ticket, request.user, form.validated_data['text'], request.data.get('file'), form.validated_data['key']), status=201)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def route(self, request, pk=None):
        ticket = get_object_or_404(Ticket.objects.select_for_update(), pk=pk)
        if request.user.role=='manager':
            require_owner(request.user,ticket)
        elif ticket.author_id!=request.user.pk:
            from django.http import Http404
            raise Http404
        mode = request.data.get('mode')
        manager = request.user.role == 'manager'
        if manager and not chief(request.user):
            raise PermissionDenied()
        if mode=='ai' and not policy().enabled:
            raise ValidationError({'detail':'Автоответы отключены в профиле.'})
        if not manager and mode != 'manager':
            raise PermissionDenied()
        if mode == 'manager':
            if not ticket.ai_enabled and ticket.status not in FINAL and not manager:
                return Response(summary(ticket))
            if not manager:
                DeskCase.objects.filter(ticket=ticket).update(assignee=None,solved_at=None)
                task=REQUEST+str(ticket.pk)
                if not ticket.team_entries.filter(task=True,done=False,text=task).exists():
                    ticket.team_entries.create(task=True,text=task)
                latest=ticket.comments.filter(author=ticket.author).order_by('-pk').first()
                if latest:
                    ticket.comments.filter(pk=latest.pk).update(read_by_manager_at=None)
            ticket.ai_enabled = False
            ticket.status = 'in_progress' if manager else 'new'
            note = 'Менеджер подключился к чату' if manager else 'Обращение передано менеджеру. Он ответит в этом чате.'
        elif mode == 'ai':
            DeskCase.objects.filter(ticket=ticket).update(assignee=None,solved_at=None)
            ticket.ai_enabled = True
            ticket.status = 'new'
            note = 'К чату подключён ИИ-помощник'
        elif mode in FINAL:
            if mode == "resolved" and ticket.status != "resolved":
                from .models import DeskEvent
                DeskEvent.objects.create(ticket=ticket,actor=request.user,kind="resolved")
            ticket.status = mode
            ticket.ai_enabled = False
            note = 'Обращение решено' if mode == 'resolved' else 'Чат закрыт'
        else:
            raise ValidationError({'detail': 'Неизвестное действие'})
        ticket.save(update_fields=['ai_enabled', 'status', 'updated_at'])
        ticket.comments.create(text=note)
        if ticket.status in FINAL:
            transaction.on_commit(lambda: queue_article(ticket.pk))
        return Response(summary(ticket))
