import re

from django.db.models import Q
from .models import DeskEvent, Policy
from .team import chief, policy, set_auto_replies, visible


PERIOD = r"(?:позавчера|сегодня|вчера|послезавтра|завтра|(?:за\s+)?(?:вс[её]\s+время|(?:прошлую\s+)?неделю|(?:прошлый\s+)?месяц))"
FOLLOWUP = re.compile(r"(?:(?:а|и)\s+)?(?:сколько\s+)?" + PERIOD + r"[?. !]*", re.I)
HELLO = re.compile(r"(?:привет(?:ик)?|прив|здравствуй(?:те)?|доброе утро|добрый день|добрый вечер|салам|salom|hi|hello)(?:[,!. ]+как дела)?[!?., ]*", re.I)
THANKS = re.compile(r"(?:спасибо(?: большое)?|благодарю|круто|отлично)[!?., ]*", re.I)
TOGGLE = re.compile(r"(включи|выключи|отключи)\s+(?:агента(?:\s+(?:ответов|ии))?|(?:(?:ии|автоматические)\s+)?(?:автоответы|ответы(?:\s+ии)?))", re.I)
NAV = re.compile(r"(?:открой|перейди|переведи|перекинь|перенаправь|покажи)(?:\s+меня)?(?:\s+[вк])?\s+(?:чат|диалог|обращение)(?:\s+(?:с|со))?\s+(.+)", re.I)


def quick_request(question):
    text=question.strip(" ?!.")
    return (HELLO.fullmatch(text) or THANKS.fullmatch(text) or FOLLOWUP.fullmatch(text)
            or TOGGLE.fullmatch(text) or NAV.fullmatch(text))


def chat_command(user, question):
    # Only the actual message can authorize a command. Classifier output cannot.
    text=question.strip(" ?!.")
    if HELLO.fullmatch(text):
        return dict(answer="Привет! 👋 Очередь за тебя не разгребу, но посчитаю, подскажу и открою нужный чат.")
    if THANKS.fullmatch(text):
        return dict(answer="Всегда пожалуйста 😊")
    if match:=TOGGLE.fullmatch(text):
        if not chief(user):
            return dict(answer="Автоответы может переключать только главный менеджер.")
        policy()
        config=Policy.objects.select_for_update().get(pk=1)
        enabled=match[1].lower()=="включи"
        set_auto_replies(config,enabled)
        DeskEvent.objects.create(actor=user,kind="ai_auto_replies",detail="enabled" if enabled else "disabled")
        return dict(answer=("Автоответы включены для новых чатов. Уже переданные менеджерам не изменились."
                            if enabled else "Автоответы отключены. Я по-прежнему доступен в этом окне."),
                    effect=dict(type="auto_replies",enabled=enabled))
    if not (match:=NAV.fullmatch(text)):
        return None
    name=" ".join(match[1].split())
    scope=visible(user).select_related("author").order_by("-updated_at","-pk")
    number=name.lstrip("#№ ")
    if re.fullmatch("[0-9]{1,17}",number):
        rows=list(scope.filter(pk=int(number))[:1])
    elif 2<=len(name)<=80:
        fields=("author__username","author__first_name","author__last_name","title")
        def matches(value):
            pattern=re.escape(value)
            query=Q()
            for field in fields:
                query |= Q(**{field+"__iregex":pattern})
            return query
        rows=list(scope.filter(matches(name))[:6])
        if not rows:
            word=name.split()[-1]
            stem=re.sub(r"(?:ом|ем|ым|им|ой|ою|ами|ями|а|у|е)$","",word,flags=re.I)
            if stem!=word and len(stem)>=4:
                rows=list(scope.filter(matches(stem))[:6])
    else:
        rows=[]
    if not rows:
        return dict(answer="Не нашёл доступный чат. Попробуйте указать имя клиента или номер обращения, например «Открой чат #21».")
    targets=[dict(id=t.pk,label=f"#{t.pk} · {t.author.get_full_name() or t.author.username} — {t.title}") for t in rows[:5]]
    if len(rows)==1:
        return dict(answer=f"Открываю {targets[0]['label']}.", targets=targets,
                    effect=dict(type="open_ticket",id=rows[0].pk))
    return dict(answer="Нашёл несколько чатов. Выберите нужный или напишите номер обращения.",targets=targets)
