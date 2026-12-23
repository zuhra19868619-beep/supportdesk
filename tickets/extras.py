import base64
from datetime import timedelta
from django.utils import timezone
from django.db.models import Q
import binascii
import os
import re

import requests
from .meter import invoke
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from .models import Ticket, Article
from .team import require_owner, chief
from .writing import compose, WriterUnavailable

END = ('closed','resolved')


def transcript(ticket, solution=False):
    rows = ticket.comments.filter(author__isnull=False) if solution else ticket.comments
    lines = []
    for msg in rows.select_related('author').order_by('-pk')[:24]:
        role = 'ИИ' if msg.is_ai else 'Сотрудник' if msg.author_id != ticket.author_id else 'Клиент'
        if msg.author_id or msg.is_ai:
            lines.append(role+': '+msg.text[:550])
    return re.sub(r'\S+@\S+|https?://\S+|\d{4,}', '[скрыто]', '\n'.join(reversed(lines))[-6000:])


def make_article(pk, lease=None):
    t = Ticket.objects.get(pk=pk)
    if t.solution_draft_id or t.status not in END or not t.comments.filter(author__role='manager').exists():
        return False
    source = transcript(t, True)
    from .draft_clock import sanitized
    cleaned = sanitized(t, source)
    if not cleaned:
        return False
    result = compose('solution',cleaned)
    if result.upper().startswith('SKIP') or len(result)<20:
        return False
    with transaction.atomic():
        if lease is not None:
            from .models import DraftSchedule
            if not DraftSchedule.objects.select_for_update().filter(pk=1,enabled=True,due=lease).exists():
                return False
        if Article.objects.filter(body=result).exists():
            return False
        current = Ticket.objects.select_for_update().get(pk=pk)
        if current.status not in END or current.solution_draft_id or source != transcript(current, True):
            return False
        current.solution_draft = Article.objects.create(title=f'Решение #{pk} · на проверку',body=result,published=False)
        current.save(update_fields=['solution_draft'])
    return True


def queue_article(pk):
    from .models import QualityReview
    from django.utils import timezone
    QualityReview.objects.get_or_create(ticket_id=pk,defaults={"due":timezone.now()})


def audio_bytes(data, name):
    signatures={'voice.webm':b'\x1aE\xdf\xa3','voice.mp4':b'ftyp','voice.ogg':b'OggS'}
    try:
        raw=base64.b64decode(data,validate=True)
    except (TypeError,ValueError,binascii.Error):
        raise ValidationError({'detail':'Неверное аудио.'})
    if not isinstance(name,str) or name not in signatures or len(raw)>1500000 or not (raw[4:] if name=='voice.mp4' else raw).startswith(signatures[name]):
        raise ValidationError({'detail':'Запишите аудио до 1,5 МБ.'})
    return raw


class Extras:
    @action(detail=True, methods=['post'])
    @transaction.atomic
    def rate(self,request,pk=None):
        t=get_object_or_404(Ticket.objects.select_for_update(),pk=pk,author=request.user)
        if request.user.role!='user' or (t.status not in END and not t.rating_requested):
            raise PermissionDenied()
        t.rating=serializers.IntegerField(min_value=1,max_value=5).run_validation(request.data.get('stars'))
        t.save(update_fields=['rating'])
        return Response({'rating':t.rating})

    @action(detail=True,methods=['post'])
    def insight(self,request,pk=None):
        t=self.get_object()
        mode=request.data.get('mode')
        if request.user.role=='manager':
            require_owner(request.user,t)
        if mode in ('ru','uz','en'):
            mid=serializers.IntegerField(min_value=1).run_validation(request.data.get('message'))
            msg=get_object_or_404(t.comments,pk=mid)
            return Response({'text':compose(mode,msg.text)})
        if mode=='brief' and request.user.role=='manager':
            return Response({'text':compose('brief',transcript(t))})
        if mode=='solution' and chief(request.user) and t.status in END:
            ok=make_article(t.pk)
            return Response({'text':'Черновик сохранён в базе знаний.' if ok else 'Проверьте базу знаний: черновик уже существует или недостаточно данных.'})
        raise PermissionDenied()

    @action(detail=True, methods=["post"])
    def transcribe(self,request,pk=None):
        from .models import Attachment
        ticket=self.get_object()
        cid=serializers.IntegerField(min_value=1).run_validation(request.data.get("message"))
        clips=Attachment.objects.filter(comment__ticket=ticket,comment_id=cid,
            filename__in=("voice.webm","voice.mp4","voice.ogg"))
        clip=get_object_or_404(clips.only("pk","voice_text"))
        if clip.voice_text:
            return Response({"text":clip.voice_text})
        started=timezone.now()
        if not clips.filter(voice_text="").filter(Q(voice_started=None)|Q(voice_started__lt=started-timedelta(seconds=60))).update(voice_started=started):
            clip.refresh_from_db(fields=["voice_text"])
            if clip.voice_text:
                return Response({"text":clip.voice_text})
            return Response({"detail":"Расшифровка уже выполняется. Попробуйте чуть позже."},status=409)
        try:
            data=base64.b64encode(clips.values_list("content",flat=True).get()).decode("ascii")
        except Attachment.DoesNotExist:
            return Response({"detail":"Голосовое сообщение удалено."},status=404)
        try:
            account=os.environ['CLOUDFLARE_ACCOUNT_ID']
            r=invoke("voice",f'https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/openai/whisper-large-v3-turbo',
                headers={'Authorization':'Bearer '+os.environ['CLOUDFLARE_API_TOKEN']}, json={'audio':data},timeout=25)
            r.raise_for_status()
            value=r.json()['result']['text'].strip()
            if not value:
                raise ValueError()
            clips.filter(voice_started=started).update(voice_text=value[:3000],voice_started=None)
            return Response({'text':value[:3000]})
        except (ValueError,KeyError,TypeError,AttributeError,requests.RequestException):
            raise ValidationError({'detail':'Не удалось распознать речь. Попробуйте позже.'})
        finally:
            clips.filter(voice_started=started).update(voice_started=None)
