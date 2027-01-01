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
    "aiSettings": ("настройки ИИ", "настройку ИИ", "настройки агента", "настройки искусственного интеллекта", "настройку искусственного интеллекта"),
    "profile": ("профиль", "мой профиль", "мой аккаунт"),
    "search": ("поиск", "поиск по обращениям"),
    "newArticle": ("новая статья", "новую статью", "создание статьи"),
    "create": ("форму создания менеджера", "создание менеджера", "приглашение сотрудника"),
    "chatInfo": ("карточку обращения", "карточка клиента", "карточку клиента", "информацию об обращении", "сведения о чате"),
    "chatActions": ("действия чата", "действия обращения", "меню чата"),
    "assign": ("назначение менеджера", "переназначение", "форму назначения менеджера"),
    "task": ("новую задачу", "форму новой задачи", "создание задачи"),
    "tag": ("добавление тега", "форму добавления тега"),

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


SEND = re.compile(r"(?:напиши(?:те)?|отправь(?:те)?)(?:\s+(?:ему|ей|сообщение|ответ))*(?:\s*:\s*|\s+)?(.*)", re.I)
NAMED_SEND = re.compile(r"(?:напиши(?:те)?|отправь(?:те)?)(?:\s+сообщение)?\s+(.{2,80}?)\s*:\s*(.*)",re.I)
IN_CONTEXT = re.compile(r'(?:напиши(?:те)?|отправь(?:те)?)\s+(?:ему|ей|сообщение|ответ)(?:\s|:|$)|(?:напиши(?:те)?|отправь(?:те)?)\s*[:«"]',re.I)
COMPOUND = re.compile(r"(.+?)(?:\s*[,;]\s*|\s+и\s+|\s+)(напиши\S*|отправь\S*)(.*)", re.I)
NAME_END = re.compile(r"(?:ами|ями|ом|ем|ым|им|ой|ою|ев|еву|я|ю|а|у|е|и)$",re.I)


def command_text(question):
    text=question.strip()
    return re.sub(r"^(открой|покажи)(?=чат|диалог|обращение)",r"\1 ",text,flags=re.I)


def send_text(parts):
    part=(parts if isinstance(parts,str) else parts[1]).strip()
    if not part:
        return ""
    if match:=re.fullmatch(r'(?:«([^»]+)»|"([^"]+)")(?:\s*(?:[,;]\s*)?(?:и\s+)?отправь(?:те)?)?[.! ]*',part,re.I):
        return (match[1] or match[2]).strip()
    return re.sub(r"\s*(?:[,;]\s*)?и\s+отправь(?:те)?[.! ]*$","",part,flags=re.I).strip()


def find_tickets(user,name):
    scope=visible(user).select_related("author").order_by("-updated_at","-pk")
    number=name.lstrip("#№ ")
    if re.fullmatch("[0-9]{1,17}",number):
        return list(scope.filter(pk=int(number))[:1])
    if not 2<=len(name)<=80:
        return []
    fields=("author__username","author__first_name","author__last_name")
    variants=set(name_variants(name))
    stem=NAME_END.sub("",name,1)
    if stem!=name and len(stem)>=4:
        # A matched stem must end in a known name ending, not any longer string.
        variants.update(name_variants(stem))
    exact="|".join(re.escape(v) for v in sorted(variants) if v)
    suffix=r"(?:y|i|j|ye|yi|ya|a|yu|u|й|я|ю|ем|ом|у|а)?"
    pattern=r"(^|[^a-zа-яё0-9])("+exact+")"+suffix+r"($|[^a-zа-яё0-9])"
    query=Q()
    for field in fields:
        query |= Q(**{field+"__iregex":pattern})
    rows=list(scope.filter(query)[:6])
    if rows:
        return rows
    return list(scope.filter(title__icontains=name)[:6])


def target_for(ticket):
    return dict(id=ticket.pk,label=f"#{ticket.pk} · {ticket.author.get_full_name() or ticket.author.username} — {ticket.title}",closed=ticket.status in ("resolved","closed"))


def prepare_message(rows,body):
    if not rows:
        return dict(answer="Не нашёл доступное обращение. Укажите номер чата или сначала откройте его.")
    if not body:
        reply=dict(answer='Какой текст отправить? Напишите, например: «Напиши ему: Проверю заказ и вернусь с ответом».')
        if len(rows)==1:
            reply["effect"]=dict(type="open_ticket",id=rows[0].pk)
        else:
            reply["targets"]=[target_for(t) for t in rows[:5]]
        return reply
    targets=[target_for(t) for t in rows[:5] if t.status not in ("closed","resolved")]
    if not targets:
        return dict(answer="В закрытый диалог нельзя отправить сообщение. Откройте активное обращение.")
    return dict(answer="Проверьте получателя и текст перед отправкой." if len(rows)==1 else "Нашёл несколько чатов. Выберите получателя и проверьте текст.",
                effect=dict(type="prepare_send",targets=targets,text=body,pick=len(rows)>1))


WANDER = re.compile(r"(?:спрыгни(?:\s+с\s+(?:окна|чата|панели))?(?:\s+и\s+(?:побегай|погуляй))?|(?:побегай|погуляй)(?:\s+по\s+(?:экрану|интерфейсу))?|прогуляйся(?:\s+по\s+экрану)?)",re.I)
COME_BACK = re.compile(r"(?:вернись|возвращайся)(?:\s+(?:на\s+место|назад|обратно|домой|в\s+угол|на\s+панель))?|на\s+место",re.I)
HELP = re.compile(r"(?:что (?:ты )?умеешь|покажи команды|какие команды|помощь)",re.I)
PROMPT_SETTING = r"настройк(?:у|и|ах)\s+(?:ии|искусственного интеллекта|агента)"
PROMPT_OPEN = r"(?:(?:открой|покажи)\s+"+PROMPT_SETTING+r"\s*[,;]?\s*(?:и\s+)?)?"
PROMPT_WRITE = re.compile(PROMPT_OPEN+r"(?:напиши|подготовь|установи|заполни)(?:\s+туда)?\s+(?:(?:короткий|краткий)\s+)?(?:промпт|пронт|инструкцию)\s*:\s*(.+)",re.I)
PROMPT_EXAMPLE = re.compile(PROMPT_OPEN+r"(?:напиши|подготовь|заполни|вставь)(?:\s+туда)?\s+(?:короткий|краткий)\s+(?:промпт|пронт|инструкцию)(?:\s+(?:и\s+)?(?:подтверди|сохрани))?",re.I)
SHORT_PROMPT = "Отвечай на языке клиента, коротко и вежливо. Используй только базу знаний, не выдумывай детали. Если ответа нет, предложи помощь менеджера."
STAFF_SECTIONS = {"all","mine","templates","tasks","profile","search","chatInfo","chatActions","task"}
CHAT_SECTIONS = {"chatInfo","chatActions","assign","task","tag"}


def prompt_draft(text):
    if match:=PROMPT_WRITE.fullmatch(text):
        return send_text(match[1]).strip()
    if PROMPT_EXAMPLE.fullmatch(text.rstrip(".?!")):
        return SHORT_PROMPT
    return None


KNOWLEDGE_OPEN = r"(?:(?:открой|покажи|перейди(?:\s+в)?)\s+(?:базу|база)\s+знаний\s*[,;.]\s*|(?:открой|покажи|перейди(?:\s+в)?)\s+базу\s+знаний\s+(?:и\s+)?)?"
KB_EXAMPLE = re.compile(KNOWLEDGE_OPEN+r"(?:сгенерируй(?:те)?|сгенерирует|сгенерировать|сделай|создай|подготовь|напиши)\s+(?:учебный\s+)?пример(?:\s+статьи)?(?:\s*(?::|\s+(?:на тему|по теме|про|об?))\s*(.{3,150}))?[.!? ]*",re.I)
KB_DRAFT = re.compile(KNOWLEDGE_OPEN+r"(?:составь|напиши|сгенерируй|подготовь)\s+статью\s+по\s+(?:тезисам|фактам)\s*:\s*(.{3,290})",re.I)
KB_FIND = re.compile(KNOWLEDGE_OPEN+r"(?:найди|поищи)\s+(?:в базе знаний\s+)?(?:статью|статьи)(?:\s+(?:про|об?|на тему))?[\s:]+(.{2,150})",re.I)
TICKET_EXTRAS = (
    ("note","Внутренняя заметка", re.compile(r"(?:добавь|напиши|оставь)\s+(?:внутреннюю\s+)?заметку\s*:\s*(.+)",re.I)),
    ("task","Новая задача", re.compile(r"(?:добавь|создай|поставь)\s+задачу\s*:\s*(.+)",re.I)),
    ("tag","Добавить тег", re.compile(r"(?:добавь|поставь)\s+тег\s*:\s*(.{1,35})",re.I)),
)
RESOLVE = re.compile(r"(?:отметь(?:\s+(?:чат|обращение))?\s+реш[её]нным|закрой\s+(?:чат|обращение))",re.I)
REOPEN = re.compile(r"(?:переоткрой|возобнови|снова\s+открой)\s+(?:чат|обращение)",re.I)
OPEN_AND = re.compile(r"(.+?)(?:\s*[,;]\s*|\s+и\s+|\s+)((?:добавь|напиши|оставь|создай|поставь|отметь|закрой|переоткрой|возобнови)\s+.+)",re.I)


def knowledge_action(text):
    if match:=KB_EXAMPLE.fullmatch(text):
        return dict(section="knowledgeExample",value=send_text(match[1] or ""))
    if match:=KB_DRAFT.fullmatch(text):
        return dict(section="knowledgeDraft",value=send_text(match[1]))
    if match:=KB_FIND.fullmatch(text):
        return dict(section="knowledgeSearch",value=send_text(match[1]))
    return None


def ticket_operation(text):
    plain=text.rstrip(" .?!")
    if RESOLVE.fullmatch(plain):
        status="closed" if plain.lower().startswith("закрой") else "resolved"
        return dict(field="status",value=status,label="Закрыть обращение" if status=="closed" else "Отметить решённым")
    if REOPEN.fullmatch(plain):
        return dict(field="status",value="in_progress",label="Вернуть в работу")
    for field,label,pattern in TICKET_EXTRAS:
        if match:=pattern.fullmatch(text):
            value=send_text(match[1])
            if value:
                return dict(field=field,label=label,value=value)
    return None


def prepare_change(rows,operation):
    if not rows:
        return dict(answer="Сначала откройте доступное обращение или укажите его номер.")
    targets=[target_for(t) for t in rows[:5]]
    return dict(
        answer="Проверьте действие перед применением. Пока обращение не изменено." if len(rows)==1 else "Нашёл несколько обращений. Выберите то, к которому применить действие.",
        effect=dict(type="prepare_change",targets=targets,pick=len(rows)>1,**operation),
    )


def quick_request(question):
    text=command_text(question)
    plain=text.rstrip(".?!").strip()
    return (WANDER.fullmatch(plain) or COME_BACK.fullmatch(plain) or HELP.fullmatch(plain)
            or knowledge_action(text) is not None or ticket_operation(text) is not None
            or prompt_draft(text) is not None or HELLO.fullmatch(text) or THANKS.fullmatch(text) or FOLLOWUP.fullmatch(text)
            or TOGGLE.fullmatch(text) or NAV.fullmatch(text) or SECTION.fullmatch(text) or SEND.fullmatch(text) or re.fullmatch(r"(?:(?:ну|а)\s+)?как дела[?! .]*",text,re.I))


def chat_command(user, question, current_ticket=None):
    # Only the actual message can authorize a command. Classifier output cannot.
    text=command_text(question)
    plain=text.rstrip(".?!").strip()
    if WANDER.fullmatch(plain):
        return dict(answer="Вжух! Побегаю по экрану 🐾 Скажи «Вернись на место», и я запрыгну обратно.",
                    effect=dict(type="mascot_motion",mode="roam"))
    if COME_BACK.fullmatch(plain):
        return dict(answer="Возвращаюсь на бортик 👋",effect=dict(type="mascot_motion",mode="dock"))
    if HELP.fullmatch(plain):
        examples="«Открой мой профиль», «Открой карточку клиента», «Открой задачи», «Побегай по экрану»."
        if chief(user):
            examples+=" «Открой базу знаний и сгенерируй пример», «Найди статью про доставку», «Открой настройки ИИ и напиши короткий промпт»."
        return dict(answer="Могу открывать доступные разделы, искать диалоги, отвечать по данным и готовить действия для подтверждения. Например: "+examples)
    if action:=knowledge_action(text):
        if not chief(user):
            return dict(answer="У вашей роли нет доступа к редактированию базы знаний.")
        messages={
            "knowledgeExample":"Открываю базу знаний и готовлю учебный пример. Он не будет опубликован автоматически.",
            "knowledgeDraft":"Передаю тезисы редактору базы знаний. Результат можно проверить до сохранения.",
            "knowledgeSearch":"Открываю поиск по базе знаний.",
        }
        return dict(answer=messages[action["section"]],effect=dict(type="open_section",**action))
    if (draft:=prompt_draft(text)) is not None:
        if not chief(user):
            return dict(answer="Менять инструкцию ИИ может только главный менеджер.")
        if not draft:
            return dict(answer="Укажите текст инструкции после двоеточия.")
        return dict(answer="Заполнил черновик инструкции. Проверьте его и нажмите «Сохранить» в настройках ИИ. Пока ничего не изменилось.",
                    effect=dict(type="prepare_prompt",text=draft))
    if HELLO.fullmatch(text):
        return dict(answer="Привет! 👋 Очередь за тебя не разгребу, но посчитаю, подскажу и открою нужный чат.")
    if re.fullmatch(r"(?:(?:ну|а)\s+)?как дела[?! .]*",text,re.I):
        return dict(answer="Отлично! 🐾 Ловлю обращения и держу под рукой нужные чаты. Чем помочь?")
    if THANKS.fullmatch(text):
        return dict(answer="Всегда пожалуйста 😊")
    if match:=TOGGLE.fullmatch(plain):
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
    if (request:=OPEN_AND.fullmatch(text)) and (nav:=NAV.fullmatch(request[1])):
        if operation:=ticket_operation(request[2]):
            return prepare_change(find_tickets(user," ".join(nav[1].split())),operation)
    if operation:=ticket_operation(text):
        return prepare_change(find_tickets(user,str(current_ticket)) if current_ticket else [],operation)
    if (combined:=COMPOUND.fullmatch(text)) and (nav:=NAV.fullmatch(combined[1])):
        body=SEND.fullmatch(combined[2]+combined[3])
        if body:
            return prepare_message(find_tickets(user," ".join(nav[1].split())),send_text(body))
    if named:=NAMED_SEND.fullmatch(text):
        if named[1].casefold() not in {"ему","ей","сообщение","ответ"}:
            rows=find_tickets(user," ".join(named[1].split()))
            return prepare_message(rows,send_text(named[2]))
    if body:=SEND.fullmatch(text):
        if not IN_CONTEXT.match(text):
            return dict(answer="Укажите адресата и текст: «Напиши Сергею: Здравствуйте!»")
        rows=find_tickets(user,str(current_ticket)) if current_ticket else []
        return prepare_message(rows,send_text(body))
    if (section:=SECTION.fullmatch(plain)):
        name=section[1].casefold().strip()
        place=next((key for key,names in SECTION_NAMES.items() if any(name==alias.casefold() for alias in names)),None)
        if place:
            if place not in STAFF_SECTIONS and not chief(user):
                return dict(answer="У вашей роли нет доступа к этому разделу.")
            if place in CHAT_SECTIONS and (not current_ticket or not visible(user).filter(pk=current_ticket).exists()):
                return dict(answer="Сначала откройте доступное обращение по имени клиента или номеру.")
            return dict(answer="Открываю: "+SECTION_NAMES[place][0]+".",effect=dict(type="open_section",section=place))
    if not (match:=NAV.fullmatch(plain)):
        from .analyst import wants_analysis
        if SECTION.fullmatch(plain) and not wants_analysis(plain):
            return dict(answer="Не распознал раздел или действие. Напишите «Что умеешь?», чтобы увидеть команды для вашей роли.")
        return None
    name=" ".join(match[1].split())
    rows=find_tickets(user,name)
    if not rows:
        return dict(answer="Не нашёл доступный чат. Попробуйте указать имя клиента или номер обращения, например «Открой чат #21».")
    targets=[dict(id=t.pk,label=f"#{t.pk} · {t.author.get_full_name() or t.author.username} — {t.title}") for t in rows[:5]]
    if len(rows)==1:
        return dict(answer=f"Открываю {targets[0]['label']}.", targets=targets,
                    effect=dict(type="open_ticket",id=rows[0].pk))
    return dict(answer="Нашёл несколько чатов. Выберите нужный или напишите номер обращения.",targets=targets)
