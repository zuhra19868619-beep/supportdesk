import uuid

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as PasswordError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from tickets.models import Operator
from tickets.team import ChiefOnly, policy
from .models import SecurityEvent, StaffOTP, StaffSecurity, User
from .staff_security import owner_email, audit


def valid_address(raw,user=None):
    value=serializers.EmailField(max_length=254).run_validation(raw).casefold()
    users=User.objects.filter(Q(username__iexact=value)|Q(email__iexact=value))
    staff=StaffSecurity.objects.filter(email=value)
    if user:
        users=users.exclude(pk=user.pk)
        staff=staff.exclude(user=user)
    if owner_email(value) or users.exists() or staff.exists():
        raise ValidationError({"email":"Этот адрес уже занят."})
    return value


class NewEmployee(serializers.Serializer):
    name=serializers.CharField(max_length=150)
    username=serializers.RegexField(r"^[\w.@+-]+$",max_length=150)
    email=serializers.EmailField(max_length=254)
    password=serializers.CharField(min_length=10,max_length=128,trim_whitespace=False,write_only=True)


def create_employee(request):
    form=NewEmployee(data=request.data)
    form.is_valid(raise_exception=True)
    info=form.validated_data
    email=valid_address(info["email"])
    username=info["username"]
    if User.objects.filter(Q(username__iexact=username)|Q(email__iexact=username)).exists() or StaffSecurity.objects.filter(email=username.casefold()).exists():
        raise ValidationError({"username":"Логин уже занят."})
    user=User(username=username,email=email,first_name=info["name"],role="manager")
    try:
        validate_password(info["password"],user)
    except PasswordError as exc:
        raise ValidationError({"password":" ".join(exc.messages)}) from None
    user.set_password(info["password"])
    try:
        with transaction.atomic():
            user.save()
            Operator.objects.create(user=user)
            StaffSecurity.objects.create(user=user,email=email)
            audit(request,"staff_created",user,request.user)
    except IntegrityError:
        raise ValidationError("Логин или адрес уже занят.") from None
    return Response({"id":user.pk,"username":username,"email":email,"email_verified":False},status=201)


class StaffDirectory(APIView):
    permission_classes=[ChiefOnly]

    def get(self,request):
        users=User.objects.filter(role="manager").exclude(pk=request.user.pk).select_related("staff_security").order_by("pk")
        paginator=LimitOffsetPagination()
        paginator.default_limit=25
        paginator.max_limit=100
        values=paginator.paginate_queryset(users,request,view=self)
        result=[]
        for user in values:
            row=getattr(user,"staff_security",None)
            result.append(dict(id=user.pk,name=user.get_full_name() or user.username,username=user.username,
                email=row.email if row else None,email_verified=bool(row and row.verified_at),active=user.is_active))
        return paginator.get_paginated_response(result)

    @transaction.atomic
    def patch(self,request,pk=None):
        if pk==policy().chief_id:
            audit(request,"owner_email_change_rejected",request.user,request.user)
            return Response({"detail":"Адрес владельца задаётся только в исходном коде."},status=403)
        user=get_object_or_404(User.objects.select_for_update(),pk=pk,role="manager")
        security,_=StaffSecurity.objects.select_for_update().get_or_create(user=user)
        address=valid_address(request.data.get("email"),user)
        if security.email!=address:
            try:
                with transaction.atomic():
                    security.email=address
                    security.verified_at=None
                    security.epoch=uuid.uuid4()
                    security.sent_at=None
                    security.save()
                    user.email=address
                    user.save(update_fields=["email"])
                    StaffOTP.objects.filter(user=user).delete()
            except IntegrityError:
                raise ValidationError({"email":"Этот адрес уже занят."}) from None
            audit(request,"staff_email_changed",user,request.user)
        return Response(dict(id=user.pk,email=security.email,email_verified=bool(security.verified_at)))


class SecurityJournal(APIView):
    permission_classes=[ChiefOnly]

    def get(self,request):
        paginator=LimitOffsetPagination()
        paginator.default_limit=40
        paginator.max_limit=100
        items=paginator.paginate_queryset(SecurityEvent.objects.order_by("-pk").values("created","kind","user_id","actor_id","ip","client"),request,view=self)
        return paginator.get_paginated_response(items)
