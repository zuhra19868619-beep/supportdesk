import math
import os
import secrets
from datetime import timedelta

import requests
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import APIException, AuthenticationFailed, PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .models import StaffOTP, StaffSecurity, User
from .otp_mail import send_code
from .staff_security import (SUPER_MANAGER_OTP_EMAIL, TTL, COOLDOWN, MAX_ATTEMPTS, MAX_FLOW_AGE, Throttled,
                             audit, enforce_rate, masked_email, seal, secret_ok, stamp)


class MailUnavailable(APIException):
    status_code=503
    default_detail="Не удалось отправить письмо. Попробуйте позже или обратитесь к администратору."


def recipient(user,security):
    from tickets.team import chief
    address=SUPER_MANAGER_OTP_EMAIL if chief(user) else security.email
    if not address:
        return None
    try:
        validate_email(address)
    except ValidationError:
        return None
    return address


def tokens(user,security=None,address=None):
    refresh=RefreshToken.for_user(user)
    refresh["role"]=user.role
    refresh["username"]=user.username
    if user.role=="manager":
        refresh["staff_auth"]=stamp(user,security,address)
    return dict(refresh=str(refresh),access=str(refresh.access_token),role=user.role,username=user.username)


def check_staff(user,token):
    if user.role!="manager":
        if token.get("role")=="manager" or token.get("staff_auth"):
            raise AuthenticationFailed("Войдите снова.")
        return
    security=StaffSecurity.objects.filter(user=user).first()
    address=recipient(user,security) if security else None
    supplied=token.get("staff_auth")
    if not (secret_ok() and address and security.verified_at and isinstance(supplied,str) and
            secrets.compare_digest(supplied,stamp(user,security,address))):
        raise AuthenticationFailed("Подтвердите вход по почте.")


def ready_to_send():
    if not (secret_ok() and os.getenv("RESEND_API_KEY") and os.getenv("RESEND_FROM")):
        raise MailUnavailable()


def mark_inactive(row):
    row.used=True
    row.digest=""
    row.save(update_fields=["used","digest"])


def blocked_wait(security,now):
    if not security.sent_at:
        return 0
    return max(0,math.ceil((security.sent_at+timedelta(seconds=COOLDOWN)-now).total_seconds()))


def issue(request,user,security,address,now,row):
    code=f"{secrets.randbelow(1_000_000):06d}"
    while row.digest and secrets.compare_digest(row.digest,seal("code",f"{row.pk}|{row.binding}|{code}")):
        code=f"{secrets.randbelow(1_000_000):06d}"
    row.digest=seal("code",f"{row.pk}|{row.binding}|{code}")
    row.sent=now
    row.used=False
    row.attempts=0
    row.save()
    security.sent_at=now
    security.save(update_fields=["sent_at"])
    try:
        send_code(request,user,address,code,now)
    except (requests.RequestException,KeyError,ValueError):
        mark_inactive(row)
        audit(request,"delivery_failed",user)
        return None
    audit(request,"code_sent",user)
    return dict(challenge="email_otp",attempt=str(row.pk),masked_email=masked_email(address),
                expires_in=TTL,resend_in=COOLDOWN)


def start(request,user):
    parsed_hash=user.password
    enforce_rate(request,"send",user.pk,timezone.now(),user)
    with transaction.atomic():
        user=User.objects.select_for_update().get(pk=user.pk)
        if not user.is_active or user.role!="manager" or user.password!=parsed_hash:
            raise AuthenticationFailed("Войдите снова.")
        security,_=StaffSecurity.objects.select_for_update().get_or_create(user=user)
        address=recipient(user,security)
        if not address:
            audit(request,"email_required",user)
            problem="no_email"
        else:
            ready_to_send()
            now=timezone.now()
            wait=blocked_wait(security,now)
            if wait:
                audit(request,"resend_limited",user)
                problem="cooldown"
            else:
                StaffOTP.objects.filter(user=user).delete()
                row=StaffOTP(user=user,epoch=security.epoch,binding=stamp(user,security,address),created=now)
                result=issue(request,user,security,address,now,row)
                problem=None
    if problem=="no_email":
        raise PermissionDenied("Суперменеджер ещё не назначил адрес для входа.")
    if problem=="cooldown":
        raise Throttled(wait=wait,detail=f"Код уже отправлен. Новый можно запросить через {wait} с.")
    if result is None:
        raise MailUnavailable()
    return result


class ChallengeInput(serializers.Serializer):
    attempt=serializers.UUIDField()


class CodeInput(ChallengeInput):
    code=serializers.RegexField(r"^[0-9]{6}$",trim_whitespace=False)


def handle(request,resend=False):
    form=(ChallengeInput if resend else CodeInput)(data=request.data)
    form.is_valid(raise_exception=True)
    attempt=form.validated_data["attempt"]
    uid=StaffOTP.objects.filter(pk=attempt).values_list("user_id",flat=True).first()
    now=timezone.now()
    enforce_rate(request,"send" if resend else "verify",uid if uid is not None else "unknown",now)
    status,message=401,"Попытка входа недействительна. Введите логин и пароль снова."
    result=None
    restart=True
    with transaction.atomic():
        user=User.objects.select_for_update().filter(pk=uid,is_active=True,role="manager").first() if uid else None
        security=StaffSecurity.objects.select_for_update().filter(user=user).first() if user else None
        row=StaffOTP.objects.select_for_update().filter(pk=attempt,user=user).first() if security else None
        address=recipient(user,security) if security else None
        now=timezone.now()
        if not (row and not row.used and address and secret_ok() and row.epoch==security.epoch and
                now-row.created<MAX_FLOW_AGE and secrets.compare_digest(row.binding,stamp(user,security,address))):
            audit(request,"invalid_challenge",user)
        elif resend:
            ready_to_send()
            wait=blocked_wait(security,now)
            if wait:
                audit(request,"resend_limited",user)
                return Response({"detail":"Повторная отправка ещё недоступна.","retry_after":wait},status=429,headers={"Retry-After":str(wait)})
            result=issue(request,user,security,address,now,row)
            if not result:
                status,message=503,MailUnavailable.default_detail
        elif now-row.sent>=timedelta(seconds=TTL):
            restart=False
            status,message=400,"Срок действия кода истёк. Запросите новый."
            audit(request,"code_expired",user)
        elif not secrets.compare_digest(row.digest,seal("code",f"{row.pk}|{row.binding}|{form.validated_data['code']}")):
            row.attempts+=1
            row.save(update_fields=["attempts"])
            restart=False
            status,message=400,"Неверный код. Осталось попыток: "+str(MAX_ATTEMPTS-row.attempts)+"."
            audit(request,"code_failed",user)
            if row.attempts>=MAX_ATTEMPTS:
                mark_inactive(row)
                restart=True
                status,message=429,"Пять неверных попыток. Начните вход заново."
                audit(request,"attempts_exhausted",user)
        else:
            mark_inactive(row)
            if not security.verified_at:
                security.verified_at=now
                security.save(update_fields=["verified_at"])
            audit(request,"staff_login_ok",user)
            result=tokens(user,security,address)
    if result is not None:
        return Response(result)
    return Response({"detail":message,"restart":restart},status=status)


class VerifyCode(APIView):
    permission_classes=[AllowAny]
    authentication_classes=[]

    def finalize_response(self,request,response,*args,**kwargs):
        response=super().finalize_response(request,response,*args,**kwargs)
        response['Cache-Control']='no-store'
        return response

    def post(self,request):
        return handle(request)


class ResendCode(VerifyCode):
    def post(self,request):
        return handle(request,resend=True)
