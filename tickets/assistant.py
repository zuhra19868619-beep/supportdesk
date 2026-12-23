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


SECTION_NAMES = {
    "knowledge": ("база знаний", "базу знаний", "базе знаний", "знания", "knowledge"),
    "all": ("обращения", "все обращения", "список обращений"),
    "mine": ("мои обращения",),
    "templates": ("шаблоны", "шаблоны ответов"),
    "tasks": ("задачи", "список задач"),
    "team": ("команда", "команду", "менеджеры", "менеджеров"),
    "categories": ("категории", "категории обращений"),
    "stats": ("аналитика", "аналитику", "статистика", "статистику"),
    "aiSettings": ("настройки ии", "настройки агента"),
    "monitor": ("мониторинг",),
    "incidents": ("инциденты",),
    "quality": ("контроль качества", "качество"),
    "rules": ("автоматизации", "автоматизацию"),
    "versions": ("версии и черновики", "черновики"),
    "audit": ("журнал действий", "аудит"),
    "usage": ("использование ии", "расход ии"),
    "workforce": ("смены", "смены и распределение"),
    "grants": ("права аналитики",),
    "reviews": ("проверки диалогов",),
    "demo": ("демо", "демо-режим"),
}
SECTION = re.compile(r"(?:открой(?:те)?|покажи(?:те)?|перейди(?:те)?)(?:\s+меня)?(?:\s+(?:в|к|на))?(?:\s+раздел)?\s+(.+)", re.I)
CYR = dict(zip("абвгдезийклмнопрстуфхыэё", "abvgdeziyklmnoprstufhyee"))
CYR.update({"ж":"zh","ц":"ts","ч":"ch","ш":"sh","щ":"shch","ю":"yu","я":"ya","ь":"","ъ":""})
LAT = {value:key for key,value in CYR.items() if value}
LAT.update({"e":"е","y":"й","i":"и","kh":"х","ey":"ей","ei":"ей","iy":"ий","ij":"ий","yo":"ё","shch":"щ"})
LAT_RX=re.compile("|".join(sorted(map(re.escape,LAT),key=len,reverse=True)))


def name_variants(name):
    low=name.lower()
    yield name
    yield "".join(CYR.get(ch,ch) for ch in low)
    yield LAT_RX.sub(lambda m: LAT[m[0]],low)


def quick_request(question):
    text=question.strip(" ?!.")
    return (HELLO.fullmatch(text) or THANKS.fullmatch(text) or FOLLOWUP.fullmatch(text)
            or TOGGLE.fullmatch(text) or NAV.fullmatch(text) or SECTION.fullmatch(text))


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
    if (section:=SECTION.fullmatch(text)):
        name=section[1].casefold().strip()
        place=next((key for key,names in SECTION_NAMES.items() if name in names),None)
        if place:
            if place not in {"all","mine","templates","tasks"} and not chief(user):
                return dict(answer="У вашей роли нет доступа к этому разделу.")
            return dict(answer="Открываю: "+SECTION_NAMES[place][0]+".",effect=dict(type="open_section",section=place))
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
            pattern="|".join(re.escape(v) for v in sorted(set(name_variants(value))) if v)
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
