from django.contrib.auth import get_user_model
from django.db import transaction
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
    return Policy.objects.get_or_create(pk=1)[0]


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
        from users.staff_admin import create_employee
        return create_employee(request)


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
