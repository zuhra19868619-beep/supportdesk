import re

def requests(text):
    s=" ".join(re.findall("[а-яёa-z]+",text.lower()))
    rate=bool(re.search("(оценить( вас| поддержку| службу| работу| обслуживание| менеджер| оператор| сервис| помощь| качество| консультаци|$)|поставить оценку|оставить оценку|оставить отзыв|дать оценку|rate support)",s)) and "не хочу" not in s
    staff=bool(re.search("(менеджер|оператор|живым человеком|живого человека|специалист|human agent|operator)",s))
    ask=bool(re.search("(соедин|перевед|перенаправ|перекин|связ|вызов|позов|приглас|подключ|хочу|поговор|нуж|дайте|обратит|переключ|передай|передать|connect|talk)",s))
    negative=bool(re.search("(не надо|не нужно|не хочу|не вызыва|не зови|не подключ|не перевод|не нужен|не перенаправ|без менеджера)",s))
    explicit=bool(re.search("соедин|перевед|перенаправ|позов|вызов|подключ",s))
    return staff and (not rate or explicit) and not negative and (ask or s in ("менеджер","оператор","operator","human agent")),rate


def handle(ticket,item):
    invite,rate=requests(item.text)
    if not (invite or rate):
        return False
    parts=[]
    if invite:
        if ticket.ai_enabled:
            ticket.ai_enabled=False
            ticket.status="new"
            ticket.save(update_fields=["status","ai_enabled","updated_at"])
        if ticket.status=="new":
            label="Клиент просит подключиться · Обращение #"+str(ticket.pk)
            ticket.team_entries.get_or_create(task=True,done=False,text=label)
            parts.append("Менеджер приглашён. Он увидит переписку и ответит здесь.")
        else:
            parts.append("Менеджер уже работает с вашим обращением.")
    if rate:
        ticket.rating_requested=True
        ticket.save(update_fields=["rating_requested"])
        parts.append("Оцените поддержку от 1 до 5 звёзд под перепиской.")
    ticket.comments.create(text=" ".join(parts))
    return True
