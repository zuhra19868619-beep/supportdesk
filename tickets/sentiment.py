import re
import logging
import threading
from django.db import close_old_connections
from .models import Comment
from .writing import compose

LABELS=["Мало данных","Позитивный","Нейтральный","Недовольство","Раздражение","Сильное недовольство","Конфликт"]
MARKERS=[
    (6,"подам в суд|жалобу на вас|обращусь в суд|sue you|судга"),
    (5,"ненавижу|возмутительно|ужасн|отвратительн|безобразие|disgusting|sharmanda"),
    (4,"сколько можно|надоело|достали|опять|again|yana|!!!"),
    (3,"не доволен|недовол|плохо|не помог|unhappy|yomon|не устраивает"),
    (1,"спасибо|благодар|отлично|супер|доволен|thank|rahmat")]
slots=threading.BoundedSemaphore(1)


def quick(text):
    for level,pattern in MARKERS:
        if re.search(pattern,text,re.I):
            return level
    return 2 if len(text.strip())>=12 else 0


def refine(pk):
    try:
        close_old_connections()
        item=Comment.objects.get(pk=pk)
        rows=Comment.objects.filter(ticket_id=item.ticket_id,author_id=item.author_id).order_by("-pk")
        if rows.first().pk!=pk:
            return
        context=list(rows.values_list("text",flat=True)[:3])
        cleaned=[re.sub(r"[^ ]+@[^ ]+|https?://[^ ]+|[0-9]{4,}","[скрыто]",s[:350]) for s in reversed(context)]
        if re.search("пароль|токен|password|секрет",str(cleaned),re.I):
            return
        value=compose("tone",cleaned).strip()
        if value in "0123456" and len(value)==1:
            Comment.objects.filter(pk=pk).update(tone=int(value),tone_ai=True)
    except Exception:
        logging.getLogger(__name__).info("Tone fallback")
    finally:
        close_old_connections()
        slots.release()


def schedule_tone(item):
    if len(item.text)<35 or not slots.acquire(False):
        return
    try:
        threading.Thread(target=refine,args=(item.pk,),daemon=True).start()
    except RuntimeError:
        slots.release()
