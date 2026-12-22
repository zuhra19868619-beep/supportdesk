import hashlib
import json
import threading
import time
import requests
from django.core.cache import cache
from django.db import DatabaseError
from .models import ModelCall, Policy

FEATURES=("tone","analyst","quality","brief","solution","voice","translate","rewrite","article","template","note","task","example","sample")
slots=threading.BoundedSemaphore(4)
background=threading.BoundedSemaphore(2)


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
    tokens=None
    try:
        key=None
        if feature in ("brief","translate","analyst"):
            key="sd:"+hashlib.sha256(json.dumps(options["json"],sort_keys=True).encode()).hexdigest()
            previous=cache.get(key)
            if previous is not None:
                ok=hit=True
                return previous
        if low:
            secondary=background.acquire(False)
            if not secondary:
                raise requests.RequestException("Busy")
        acquired=slots.acquire(timeout=1 if not low else 0)
        if not acquired:
            raise requests.RequestException("Busy")
        result=requests.post(url,**options)
        result.raise_for_status()
        data=result.json()
        payload=data.get("result") or {}
        if isinstance(payload,dict):
            usage=payload.get("usage") or data.get("usage") or {}
            if isinstance(usage,dict) and isinstance(usage.get("total_tokens"),int):
                tokens=usage["total_tokens"]
        ok=bool(payload) and data.get("success",True)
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
        try:
            ModelCall.objects.create(feature=feature,elapsed=int((time.monotonic()-start)*1000),ok=ok,cached=hit,tokens=tokens)
        except DatabaseError:
            pass
