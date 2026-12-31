import contextlib
import logging
import contextvars
import hashlib
import json
import re
import threading
import time
import requests
from django.core.cache import cache
from django.db import DatabaseError, IntegrityError, transaction
from .models import ModelCall, Policy

FEATURES=("tone","analyst","quality","brief","solution","voice","translate","rewrite","article","template","note","task","example","sample")
logger=logging.getLogger(__name__)
slots=threading.BoundedSemaphore(4)
background=threading.BoundedSemaphore(2)

# production | test. The AI Testing Lab wraps its calls in usage_scope("test") so they never mix with real spend.
_scope=contextvars.ContextVar("usage_scope",default="production")


@contextlib.contextmanager
def usage_scope(name):
    token=_scope.set(name)
    try:
        yield
    finally:
        _scope.reset(token)


OPERATIONS={"answer":"Автоответ","quality":"Контроль качества","tone":"Контроль качества","analyst":"Аналитика",
            "voice":"Расшифровка голоса"}


def operation(feature,environment="production"):
    if environment=="test":
        return "Тестовая песочница"
    return OPERATIONS.get(feature,"AI Copilot")


def describe(url):
    """Provider and model name derived from the request URL only (never from credentials)."""
    if "api.cloudflare.com" in url:
        found=re.search(r"/ai/run/(@[\w.-]+/[\w.-]+/[\w.:-]+|@[\w.-]+/[\w.:-]+)",url)
        return "cloudflare-workers-ai",found.group(1) if found else ""
    return "unknown",""


def _count(value):
    return value if isinstance(value,int) and not isinstance(value,bool) and value>=0 else None


def read_usage(data):
    """Return (input, output, total) exactly as the provider reported them; None when absent."""
    payload=data.get("result") if isinstance(data,dict) else None
    usage=(payload.get("usage") if isinstance(payload,dict) else None) or (data.get("usage") if isinstance(data,dict) else None)
    if not isinstance(usage,dict):
        return None,None,None
    given=_count(usage.get("prompt_tokens",usage.get("input_tokens")))
    made=_count(usage.get("completion_tokens",usage.get("output_tokens")))
    total=_count(usage.get("total_tokens"))
    if total is None and given is not None and made is not None:
        total=given+made
    return given,made,total


def record(**fields):
    """Write one ledger row. A repeated provider request id is ignored, so a replay is never counted twice."""
    try:
        with transaction.atomic():
            ModelCall.objects.create(**fields)
    except IntegrityError:
        pass
    except Exception:  # the ledger must never break a customer-facing call
        logger.warning("Could not write usage ledger row")


def invoke(feature,url,**options):
    if feature in ("grammar","short","detail","simple","formal","polite","verify"):
        feature="rewrite"
    if feature in ("en","uz","ru"):
        feature="translate"
    if feature in (Policy.objects.filter(pk=1).values_list("disabled_features",flat=True).first() or []):
        raise requests.RequestException("Disabled")
    start=time.monotonic()
    low=feature!="answer"
    ok=hit=acquired=secondary=False
    tokens=given=made=None
    status,code,request_id="error",None,""
    provider,model=describe(url)
    try:
        key=None
        if feature in ("brief","translate","analyst"):
            key="sd:"+hashlib.sha256(json.dumps(options["json"],sort_keys=True).encode()).hexdigest()
            previous=cache.get(key)
            if previous is not None:
                ok=hit=True
                status="cached"
                return previous
        if low:
            secondary=background.acquire(False)
            if not secondary:
                raise requests.RequestException("Busy")
        acquired=slots.acquire(timeout=1 if not low else 0)
        if not acquired:
            raise requests.RequestException("Busy")
        try:
            result=requests.post(url,**options)
            code=result.status_code if isinstance(result.status_code,int) else None
            ray=result.headers.get("cf-ray") if hasattr(result.headers,"get") else None
            request_id=ray[:80] if isinstance(ray,str) else ""
            result.raise_for_status()
        except requests.HTTPError as error:
            status="limit" if code==429 else "error"
            raise error
        data=result.json()
        payload=data.get("result") or {}
        given,made,tokens=read_usage(data)
        ok=bool(payload) and data.get("success",True)
        status="ok" if ok else "error"
        if key and ok:
            clean=requests.Response()
            clean.status_code=200
            clean._content=result.content
            if isinstance(result.content,bytes):
                cache.set(key,clean,180)
        return result
    finally:
        if acquired:
            slots.release()
        if secondary:
            background.release()
        environment=_scope.get()
        record(feature=feature,elapsed=int((time.monotonic()-start)*1000),ok=ok,cached=hit,tokens=tokens,
               provider=provider if not hit else "",model=model if not hit else "",request_id="" if hit else request_id,
               input_tokens=given,output_tokens=made,status=status,http_status=code,environment=environment)
