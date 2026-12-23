from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as PasswordError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Policy, Operator, Ticket, DeskCase

User = get_user_model()


def policy():
    current = Policy.objects.filter(pk=1).first()
    if current:
        return current
    legacy = list(User.objects.filter(role='manager',operator__isnull=True).values_list('pk',flat=True)[:2])
    return Policy.objects.get_or_create(pk=1, defaults={'chief_id':legacy[0] if len(legacy)==1 else None})[0]


def chief(user):
    return user.is_authenticated and user.role=='manager' and user.pk==policy().chief_id


class ChiefOnly(BasePermission):
    def has_permission(self,request,view):
        return chief(request.user)


class CustomerOrChief(BasePermission):
    def has_permission(self,request,view):
        return request.user.is_authenticated and (request.user.role=='user' or chief(request.user))


def visible(user,queue=False):
    if chief(user):
        return Ticket.objects.all()
    condition=Q(desk__assignee=user)
    if queue:
        condition |= Q(desk__assignee__isnull=True,ai_enabled=False,status='new')
    return Ticket.objects.filter(condition)


def require_owner(user,ticket):
    if not chief(user) and not DeskCase.objects.filter(ticket=ticket,assignee=user).exists():
        raise PermissionDenied('Сначала возьмите обращение в работу.')


def set_auto_replies(config, enabled):
    config.enabled=enabled
    config.save(update_fields=["enabled"])
    if not enabled:
        Ticket.objects.filter(ai_enabled=True).update(ai_enabled=False)


class TeamSettings(APIView):
    permission_classes=[ChiefOnly]

    @transaction.atomic
    def post(self,request):
        config=Policy.objects.select_for_update().get(pk=1)
        if 'prompt' in request.data:
            config.prompt=serializers.CharField(max_length=2000,allow_blank=True).run_validation(request.data['prompt'])
            config.save(update_fields=['prompt'])
            return Response({'prompt':config.prompt})
        if 'enabled' in request.data:
            enabled=serializers.BooleanField().run_validation(request.data['enabled'])
            set_auto_replies(config,enabled)
            return Response({'enabled':config.enabled})
        email=serializers.EmailField(max_length=150).run_validation(request.data.get('email')).lower()
        password=serializers.CharField(min_length=10,max_length=128,trim_whitespace=False).run_validation(request.data.get('password'))
        if User.objects.filter(Q(username__iexact=email)|Q(email__iexact=email)).exists():
            raise ValidationError({'detail':'Этот адрес уже занят.'})
        try:
            validate_password(password,User(username=email,email=email))
        except PasswordError as exc:
            raise ValidationError({'detail':' '.join(exc.messages)})
        try:
            user=User.objects.create_user(username=email,email=email,password=password,role='manager')
        except IntegrityError:
            raise ValidationError({'detail':'Этот адрес уже занят.'})
        Operator.objects.create(user=user)
        return Response({'id':user.pk,'email':user.email},status=201)


class Claim(APIView):
    permission_classes=[IsAuthenticated]

    @transaction.atomic
    def post(self,request,pk):
        if request.user.role!='manager':
            raise PermissionDenied()
        ticket=get_object_or_404(Ticket.objects.select_for_update(),pk=pk)
        case,_=DeskCase.objects.get_or_create(ticket=ticket)
        if ticket.ai_enabled or ticket.status!='new' or case.assignee_id:
            return Response({'detail':'Обращение уже занято или недоступно.'},status=409)
        case.assignee=request.user
        case.save(update_fields=['assignee'])
        ticket.status='in_progress'
        ticket.save(update_fields=['status','updated_at'])
        ticket.comments.create(text='Менеджер взял обращение в работу.')
        return Response({'id':ticket.pk})
