import math
import os
import ipaddress
import re
import secrets
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils.crypto import salted_hmac
from django.utils import timezone
from rest_framework.exceptions import Throttled as BaseThrottled

from .models import LoginLimit, SecurityEvent

SUPER_MANAGER_OTP_EMAIL = "Zuhra.1986.8619@gmail.com"
TTL = 300
COOLDOWN = 60
MAX_ATTEMPTS = 5
MAX_FLOW_AGE = timedelta(minutes=20)


class Throttled(BaseThrottled):
    """429 with a Russian-only message; wait still drives the Retry-After header."""
    def __init__(self,wait=None,detail=None,code=None):
        super().__init__(None,detail,code)
        self.wait=math.ceil(wait) if wait is not None else None


def client_ip(request):
    remote=request.META.get("REMOTE_ADDR","")
    try:
        hops=int(os.getenv("SUPPORTDESK_OTP_PROXY_HOPS","0"))
        if 0<hops<=5:
            chain=request.META.get("HTTP_X_FORWARDED_FOR","").split(",")
            if len(chain)>=hops:
                remote=chain[-hops].strip()
        return str(ipaddress.ip_address(remote))
    except ValueError:
        return None


def client_label(request):
    ua=request.META.get("HTTP_USER_AGENT","")[:512].lower()
    browser=next((name for marker,name in (("edg/","Edge"),("opr/","Opera"),("fxios","Firefox"),("firefox","Firefox"),("crios","Chrome"),("chrome","Chrome"),("safari","Safari")) if marker in ua),"Браузер не определён")
    os_name=next((name for marker,name in (("iphone","iPhone"),("ipad","iPad"),("android","Android"),("windows","Windows"),("macintosh","macOS"),("linux","Linux")) if marker in ua),"Устройство не определено")
    return os_name+" · "+browser


def audit(request,kind,user=None,actor=None):
    SecurityEvent.objects.create(kind=kind,user=user,actor=actor,ip=client_ip(request),client=client_label(request))


def rate(namespace,identity,seconds,cap,now):
    bucket=int(now.timestamp())//seconds
    key=salted_hmac("supportdesk.rate",f"{namespace}|{identity}|{bucket}",algorithm="sha256").hexdigest()
    with transaction.atomic():
        item,_=LoginLimit.objects.get_or_create(key=key,defaults={"expires":now+timedelta(seconds=seconds)})
        allowed=bool(LoginLimit.objects.filter(pk=item.pk,count__lt=cap).update(count=F("count")+1))
    if allowed and secrets.randbelow(120)==0:
        expired=LoginLimit.objects.filter(expires__lt=now).values_list("pk",flat=True)[:500]
        LoginLimit.objects.filter(pk__in=list(expired)).delete()
    return allowed


def enforce_rate(request,kind,account,now,user=None):
    ip_cap,account_cap,window={"password":(40,10,300),"send":(24,5,900),"verify":(80,20,300)}[kind]
    ip=client_ip(request) or "unknown"
    if not rate(kind+".ip",ip,window,ip_cap,now) or not rate(kind+".account",account,window,account_cap,now):
        audit(request,kind+"_limited",user)
        raise Throttled(wait=window,detail="Слишком много попыток. Попробуйте позже.")


def masked_email(address):
    local,domain=address.rsplit("@",1)
    return local[:1]+"•••@"+domain


def owner_email(address):
    # Gmail treats dots and plus aliases of the local part as the same mailbox.
    def canonical(value):
        local,domain=value.strip().casefold().rsplit("@",1)
        if domain in {"gmail.com","googlemail.com"}:
            local=local.split("+",1)[0].replace(".","")
            domain="gmail.com"
        return local+"@"+domain
    return canonical(address)==canonical(SUPER_MANAGER_OTP_EMAIL)


def secret_ok():
    return len(os.getenv("SUPPORTDESK_OTP_SECRET",""))>=32


def seal(tag,value):
    return salted_hmac("supportdesk.staff."+tag,value,secret=os.environ["SUPPORTDESK_OTP_SECRET"],algorithm="sha256").hexdigest()


def stamp(user,security,address):
    return seal("auth",f"{user.pk}|{security.epoch}|{address.casefold()}|{user.get_session_auth_hash()}")
