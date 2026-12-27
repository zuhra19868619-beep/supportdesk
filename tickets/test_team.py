from rest_framework.test import APITestCase
from users.models import User
from users.testing import otp_login
from .models import Category, Ticket, Policy


class Roles(APITestCase):
    def setUp(self):
        self.head=User.objects.create_user(username='head',role='manager')
        Policy.objects.create(pk=1,chief=self.head)
        self.client.force_authenticate(self.head)
        self.url='/api/team/settings/'
        self.data={'name':'Оператор','username':'operator','email':'operator@example.org','password':'Test-only-1234-xx'}
        r=self.client.post(self.url,self.data)
        self.assertEqual(r.status_code,201,r.content)
        self.op=User.objects.get(pk=r.data['id'])
        self.user=User.objects.create_user(username='client')
        self.ticket=Ticket.objects.create(author=self.user,category=Category.objects.create(name='Test'),title='Help')
        self.claim=f'/api/claim/{self.ticket.pk}/'
        self.chat=f'/api/chats/{self.ticket.pk}/'

    def test_role(self):
        self.client.force_authenticate(None)
        pair=otp_login(self.client,self.data['email'].upper(),self.data['password'])
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+pair['access'])
        self.assertFalse(self.client.get('/api/me/').data['chief'])
        self.assertEqual(self.client.post(self.url,self.data).status_code,403)
        self.assertEqual(self.client.post(self.url,{'enabled':False}).status_code,403)
        self.assertEqual(self.client.get('/api/knowledge/').status_code,403)
        self.assertEqual(self.client.get('/api/tickets/').status_code,403)
        self.assertEqual(self.client.get('/api/desk/').data['count'],1)
        self.assertEqual(self.client.post(self.chat+'send/',{'text':'test'}).status_code,403)
        self.assertEqual(self.client.post(self.claim).status_code,200)
        self.assertEqual(self.client.post(self.chat+'send/',{'text':'test'}).status_code,201)
        self.assertEqual(self.client.post(self.chat+'route/',{'mode':'ai'}).status_code,403)
        self.client.force_authenticate(self.head)
        self.assertEqual(self.client.post(self.claim).status_code,409)
        self.assertEqual(self.client.post(self.url,{'enabled':False},format='json').status_code,200)
        self.assertFalse(Policy.objects.get(pk=1).enabled)

    def test_assigned(self):
        self.client.post(f'/api/desk/{self.ticket.pk}/change/',{'field':'assigned','value':self.head.pk})
        self.client.force_authenticate(self.op)
        self.assertEqual(self.client.get('/api/desk/').data['count'],0)
        self.assertEqual(self.client.get(self.chat).status_code,404)
        self.assertEqual(self.client.post(self.claim).status_code,409)
        self.assertEqual(self.client.post(f'/api/desk/{self.ticket.pk}/change/',{'field':'assigned','value':self.op.pk}).status_code,403)

    def test_prompt_permissions(self):
        self.assertEqual(self.client.post(self.url,{'prompt':'brief'}).status_code,200)
        self.client.force_authenticate(self.op)
        self.assertEqual(self.client.post(self.url,{'prompt':'other'}).status_code,403)
        self.assertEqual(Policy.objects.get().prompt,'brief')

    def test_react(self):
        msg=self.ticket.comments.create(author=self.user,text='Hi')
        data={'message':msg.pk,'emoji':'👍'}
        self.client.force_authenticate(self.user)
        for expected in [['👍'],[]]:
            self.assertEqual(self.client.post(self.chat+'react/',data).data['reactions'],expected)
        self.client.force_authenticate(User.objects.create_user(username='other'))
        self.assertEqual(self.client.post(self.chat+'react/',data).status_code,404)

    def test_dialogue(self):
        from unittest.mock import patch
        from .chats import dialogue,GREET,NO_ANSWER,CLARIFY
        self.assertEqual(dialogue(self.ticket.pk,1,'Privet'),GREET)
        q=self.ticket.comments.create(author=self.user,text='Оплата')
        with patch('tickets.chats.generate_ai_response',return_value=NO_ANSWER) as model:
            reply=dialogue(self.ticket.pk,q.pk,q.text)
            self.assertTrue(reply.startswith(CLARIFY))
            self.ticket.comments.create(is_ai=True,text=reply)
            q=self.ticket.comments.create(author=self.user,text='Деньги списаны')
            self.assertEqual(dialogue(self.ticket.pk,q.pk,q.text),NO_ANSWER)
            self.assertIn('Оплата',model.call_args.args[0][0]['content'])

    def test_customer_rating(self):
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post(self.chat+'rate/',{'stars':5}).status_code,403)
        self.ticket.status='closed'
        self.ticket.save()
        self.assertEqual(self.client.post(self.chat+'rate/',{'stars':6}).status_code,400)
        self.assertEqual(self.client.post(self.chat+'rate/',{'stars':5}).data['rating'],5)

    def test_draft_and_summary(self):
        from unittest.mock import patch
        from .extras import make_article
        self.ticket.status='resolved'
        self.ticket.save()
        self.ticket.comments.create(author=self.head,text='Откройте профиль, выберите настройки.')
        with patch('tickets.extras.compose',return_value='Откройте профиль, выберите настройки.'):
            self.assertTrue(make_article(self.ticket.pk))
            self.assertFalse(make_article(self.ticket.pk))
            self.ticket.refresh_from_db()
            self.assertFalse(self.ticket.solution_draft.published)
            self.assertEqual(self.client.post(self.chat+'insight/',{'mode':'brief'}).status_code,200)
            self.client.force_authenticate(self.user)
            self.assertEqual(self.client.post(self.chat+'insight/',{'mode':'brief'}).status_code,403)

    def test_audio_translation(self):
        import base64
        from unittest.mock import patch
        self.client.force_authenticate(self.user)
        voice={"name":"voice.webm","data":base64.b64encode(bytes.fromhex("1a45dfa3")+b"test").decode(),"seconds":3,"bars":[12,44,20]}
        with patch("tickets.extras.requests.post") as provider,patch.dict("os.environ",CLOUDFLARE_API_TOKEN="test",CLOUDFLARE_ACCOUNT_ID="test"):
            provider.return_value.json.return_value={"result":{"text":"Привет"}}
            self.ticket.ai_enabled=True
            self.ticket.save(update_fields=["ai_enabled"])
            with self.captureOnCommitCallbacks(execute=True),patch("tickets.chats.schedule") as schedule:
                res=self.client.post(self.chat+"send/",{"text":"Голосовое сообщение","file":voice},format="json")
                schedule.assert_not_called()
            self.assertEqual(res.status_code,201,res.data)
            self.assertEqual(res.data["voice"],{"bars":[12,44,20],"seconds":3})
            mid=res.data["id"]
            self.assertEqual(self.client.get(self.chat).data["messages"][-1]["voice"],res.data["voice"])
            provider.assert_not_called()
            for _ in range(2):
                self.assertEqual(self.client.post(self.chat+"transcribe/",{"message":mid}).data["text"],"Привет")
            provider.assert_called_once()
            from users.models import User
            stranger=User.objects.create_user(username="stranger")
            self.client.force_authenticate(stranger)
            self.assertEqual(self.client.post(self.chat+"transcribe/",{"message":mid}).status_code,404)
        self.client.force_authenticate(self.user)
        with patch('tickets.extras.compose',return_value='Hello'):
            self.assertEqual(self.client.post(self.chat+'insight/',{'message':res.data['id'],'mode':'en'}).data['text'],'Hello')

    def test_invite_and_rating(self):
        self.ticket.ai_enabled=True
        self.ticket.save()
        self.client.force_authenticate(self.user)
        for text in ["Перенаправьте меня на менеджера","Хочу поговорить с оператором","Хочу оценить службу поддержки"]:
            self.assertEqual(self.client.post(self.chat+"send/",{"text":text}).status_code,201)
        self.ticket.refresh_from_db()
        self.assertFalse(self.ticket.ai_enabled)
        self.assertEqual(self.ticket.team_entries.count(),1)
        self.assertTrue(self.client.get(self.chat).data["rating_requested"])
        self.assertEqual(self.client.post(self.chat+"rate/",{"stars":4}).data["rating"],4)

    def test_both_see_reactions(self):
        msg=self.ticket.comments.create(author=self.user,text="Здравствуйте")
        for user,emoji in [(self.user,"👍"),(self.head,"❤️")]:
            self.client.force_authenticate(user)
            self.assertEqual(self.client.post(self.chat+"react/",{"message":msg.pk,"emoji":emoji}).status_code,200)
        for user in [self.head,self.user]:
            self.client.force_authenticate(user)
            self.assertCountEqual(self.client.get(self.chat).data["messages"][0]["reactions"],["👍","❤️"])

    def test_control(self):
        url="/api/control/"
        self.ticket.ai_enabled=False
        self.ticket.save()
        self.ticket.comments.create(author=self.user,text="Вопрос")
        self.ticket.comments.create(is_ai=True,text="Ответ ИИ")
        self.assertTrue(self.client.get(url+"?view=monitor").data["rows"][0]["first"])
        self.assertEqual(self.client.post(url,{"op":"priority","id":self.ticket.pk,"value":4}).status_code,200)
        self.assertEqual(self.client.get(url+"?view=audit").data[0]["kind"],"priority")
        self.assertEqual(self.client.get(url+"?view=usage").status_code,200)
        response=self.client.post(url,{"op":"ask","value":"Сколько обращений?"})
        self.assertEqual(response.data["entries"][0]["stats"]["total"],1)
        for actor in [self.op,self.user]:
            self.client.force_authenticate(actor)
            self.assertEqual(self.client.get(url+"?view=monitor").status_code,403)
            self.assertEqual(self.client.post(url,{"op":"targets","value":[1]*5},format="json").status_code,403)

    def test_spike(self):
        from .incidents import scan,Incident
        for n in range(5):
            Ticket.objects.create(author=User.objects.create_user(username="visitor"+str(n)),category=self.ticket.category,description="Не могу войти")
        scan()
        scan()
        self.assertEqual(Incident.objects.get().cases.count(),5)
        self.assertEqual(self.client.get("/api/control/?view=incidents").data["rows"][0]["users"],5)

    def test_reports_and_revisions(self):
        from .models import Article
        url="/api/control/?view="
        self.ticket.comments.create(is_ai=True,text="ИИ")
        self.assertEqual(self.client.get(url+"quality").data,[])
        self.ticket.comments.create(author=self.head,text="Человек")
        self.assertEqual(self.client.get(url+"quality").data[0]["total"],1)
        article=Article.objects.create(title="Проверка",body="Первая версия инструкции",published=True)
        self.assertEqual(self.client.patch(f"/api/knowledge/{article.pk}/",{"body":"Новая версия инструкции"}).status_code,200)
        version=self.client.get(url+"versions").data["versions"][0]
        self.client.post("/api/control/",{"op":"restore","id":version["id"]})
        self.assertTrue(Article.objects.filter(body="Первая версия инструкции",published=False).exists())
        path=url+"customer&id="+str(self.ticket.pk)
        self.assertEqual(self.client.get(path).data["total"],1)
        self.client.force_authenticate(self.op)
        self.assertEqual(self.client.get(path).status_code,403)

    def test_rules(self):
        from .routing import run_rules,Rule
        from .models import Presence
        from django.utils import timezone
        from datetime import timedelta
        Ticket.objects.filter(pk=self.ticket.pk).update(ai_enabled=False,created_at=timezone.now()-timedelta(minutes=10))
        url="/api/control/"
        args=dict(op="preview",value=dict(minutes=5,priority=0,raise_to=3))
        self.assertEqual(self.client.post(url,args,format="json").data["count"],1)
        self.assertFalse(Rule.objects.exists())
        self.client.post(url,dict(args,op="rule"),format="json")
        self.client.post(url,dict(op="enable",value=True,id=Rule.objects.get().pk))
        run_rules()
        run_rules()
        self.assertEqual(self.ticket.team_entries.count(),1)
        Presence.objects.create(user=self.op,seen=timezone.now())
        self.client.post(url,dict(op="assign_mode",value=True,id=5))
        run_rules()
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.desk.assignee,self.op)

    def test_followups_and_analytics(self):
        from django.utils import timezone
        from datetime import timedelta
        from .models import Comment
        self.ticket.ai_enabled=False
        self.ticket.save()
        for actor,minutes in [(self.head,20),(self.user,12),(self.user,1)]:
            c=self.ticket.comments.create(author=actor,text="Вопрос")
            Comment.objects.filter(pk=c.pk).update(created_at=timezone.now()-timedelta(minutes=minutes))
        url="/api/control/"
        row=self.client.get(url+"?view=monitor").data["rows"][0]
        self.assertTrue(720<=row["age"]<730)
        for q in ["Сколько обращений сегодня?","В какое время пик?","Кто быстрее?"]:
            data=self.client.post(url,{"op":"ask","value":q}).data["entries"][-1]
            self.assertEqual(data["stats"]["total"],1)
            self.assertEqual(data["stats"]["hours"][0]["n"],1)
            self.assertIn("agent",data["stats"]["staff"][0])

    def test_broadcast_guard(self):
        from .models import Incident
        i=Incident.objects.create(topic="Вход",category=self.ticket.category)
        i.cases.add(self.ticket)
        url="/api/control/"
        body=dict(ids=[self.ticket.pk],text="Сервис восстановлен",key="d97ba09b-acbc-4959-a1d2-e3bac18d7071")
        def send():
            return self.client.post(url,dict(op="incident_message",id=i.pk,value=body),format="json").status_code
        self.assertEqual(send(),400)
        body.update(confirm=True,ids=[99999999])
        self.assertEqual(send(),400)
        body.update(ids=[self.ticket.pk])
        self.assertEqual(send(),200)
        self.assertEqual(send(),200)
        self.assertEqual(self.ticket.comments.count(),1)
        self.client.force_authenticate(self.op)
        self.assertEqual(send(),403)

    def test_quality_review(self):
        from unittest.mock import patch
        from django.utils import timezone
        from .review import QualityReview,process
        import json
        self.ticket.status="closed"
        self.ticket.save()
        self.ticket.comments.create(author=self.head,text="Спасибо за вопрос")
        job=QualityReview.objects.create(ticket=self.ticket,due=timezone.now())
        raw=dict(polite=dict(score=80,quote="Спасибо за вопрос"),clarity=dict(score=90,quote="Несуществующая фраза"))
        with patch("tickets.review.compose",return_value=json.dumps(raw)):
            self.assertTrue(process())
            self.assertFalse(process())
        job.refresh_from_db()
        self.assertNotIn("clarity",job.result)
        self.assertEqual(self.client.get("/api/control/?view=reviews").data["items"][0]["score"],80)
        payload=dict(op="review",id=self.ticket.pk,value=dict(score=70,comment="Проверено"))
        self.client.force_authenticate(self.op)
        self.assertEqual(self.client.post("/api/control/",payload,format="json").status_code,403)
        self.client.force_authenticate(self.head)
        self.assertEqual(self.client.post("/api/control/",payload,format="json").status_code,200)
        job.refresh_from_db()
        self.assertEqual(job.override,70)
        self.assertEqual(job.result["polite"]["score"],80)

    def test_analyst_grant(self):
        from unittest.mock import patch
        from .models import Operator
        url="/api/control/"
        payload=dict(op="grant",id=Operator.objects.get(user=self.op).pk,value=True)
        own=self.client.post(url,dict(op="ask",value="Отчёт")).data["id"]
        self.assertEqual(self.client.post(url,payload).status_code,200)
        self.client.force_authenticate(User.objects.get(pk=self.op.pk))
        self.assertEqual(self.client.get(url+"?view=reports").data["stats"]["links"],[])
        self.assertEqual(self.client.get(url+"?view=thread&id="+str(own)).status_code,404)
        self.assertEqual(self.client.get(url+"?view=reviews").status_code,403)
        self.assertEqual(self.client.post(url,payload).status_code,403)
        with patch("tickets.writing.compose",return_value="count") as model:
            item=self.client.post(url,dict(op="ask",value="Каков объём очереди за неделю?")).data["entries"][0]
            self.assertIn("Поступило: 1",item["answer"])
            self.assertEqual(item["stats"]["links"],[])
            model.assert_called_once()
        with patch("tickets.writing.compose",return_value="999 обращений"):
            result=self.client.post(url,dict(op="ask",value="Как дела?")).data["entries"][0]
            self.assertNotIn("999",result["answer"])
        self.client.force_authenticate(self.head)
        self.client.post(url,dict(payload,value=False),format="json")
        self.client.force_authenticate(User.objects.get(pk=self.op.pk))
        self.assertEqual(self.client.get(url+"?view=reports").status_code,403)

    def test_workforce_schedule_and_permissions(self):
        from .workforce import on_shift,Operator
        from .models import Presence
        from .routing import assign
        from datetime import datetime
        from django.utils import timezone
        profile=dict(days=[0],start=20,end=4,state="На перерыве",limit=2,skills={},languages=["ru"])
        self.assertTrue(on_shift(profile,datetime(2026,12,22,2)))
        self.assertFalse(on_shift(profile,datetime(2026,12,22,10)))
        url="/api/control/"
        op=Operator.objects.get(user=self.op)
        data=dict(op="workforce",id=op.pk,value=profile)
        self.assertEqual(self.client.post(url,data,format="json").status_code,200)
        self.client.post(url,dict(op="strategy",value="smart"))
        Presence.objects.create(user=self.op,seen=timezone.now())
        Ticket.objects.filter(pk=self.ticket.pk).update(ai_enabled=False)
        assign(self.ticket.pk)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status,"new")
        self.assertFalse(self.client.get(url+"?view=monitor").data["staff"][0]["available"])
        self.client.force_authenticate(self.op)
        self.assertEqual(self.client.post(url,data,format="json").status_code,403)

    def test_edit_preview(self):
        from unittest.mock import patch
        url="/api/desk/write/"
        data=dict(ticket=self.ticket.pk,mode="polite",text="Напишите ещё раз")
        with patch("tickets.desk.compose",return_value="Уточните, пожалуйста.") as ai:
            self.client.force_authenticate(self.op)
            self.assertEqual(self.client.post(url,data).status_code,403)
            ai.assert_not_called()
            self.client.force_authenticate(self.head)
            self.assertEqual(self.client.post(url,data).status_code,200)
            self.assertEqual(self.ticket.comments.count(),0)

    def test_rating_while_ai_active(self):
        from .intents import requests
        self.assertEqual(requests("Хочу оценить менеджера"),(False,True))
        self.assertEqual(requests("Помогите оценить стоимость"),(False,False))
        self.ticket.ai_enabled=True
        self.ticket.save()
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post(self.chat+"send/",{"text":"Хочу оценить вас"}).status_code,201)
        self.ticket.refresh_from_db()
        self.assertTrue(self.ticket.rating_requested and self.ticket.ai_enabled)
        self.assertFalse(self.ticket.team_entries.exists())
        self.assertEqual(self.client.post(self.chat+"rate/",{"stars":5}).data["rating"],5)

    def test_tone_private(self):
        self.client.force_authenticate(self.user)
        self.client.post(self.chat+"send/",{"text":"Я очень недоволен"})
        self.assertFalse(any("tone" in m or "toneAI" in m for m in self.client.get(self.chat).data["messages"]))
        self.client.force_authenticate(self.head)
        self.ticket.comments.create(author=self.head,text="Спасибо")
        self.assertEqual(self.client.get("/api/desk/").data["results"][0]["tone"],3)

    def test_tone_refinement(self):
        from unittest.mock import patch
        from .sentiment import slots,refine
        item=self.ticket.comments.create(author=self.user,text="Меня не устраивает доставка заказа 12345, user@example.org",tone=3)
        with patch("tickets.sentiment.compose",return_value="4") as ai, patch("tickets.sentiment.close_old_connections"):
            self.assertTrue(slots.acquire(False))
            refine(item.pk)
            self.assertNotIn("12345",str(ai.call_args))
            self.assertNotIn("user@example.org",str(ai.call_args))
        item.refresh_from_db()
        self.assertEqual(item.tone,4)
        self.assertTrue(item.tone_ai)

    def test_release_schema(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/ready/").json(),dict(ready=True,schema_current=True))

    def test_clock(self):
        from .draft_clock import tick, INTERVAL
        from .models import DraftSchedule, Article
        from django.utils import timezone
        from unittest.mock import patch
        self.ticket.status="resolved"
        self.ticket.save()
        self.ticket.comments.create(author=self.head,text="Выберите настройки профиля и нажмите сохранить.")
        url="/api/control/"
        data=dict(op="draft_clock",value=True)
        self.client.force_authenticate(self.op)
        self.assertEqual(self.client.post(url,data,format="json").status_code,403)
        self.client.force_authenticate(self.head)
        self.assertEqual(self.client.post(url,data,format="json").status_code,200)
        self.assertTrue(self.client.get(url+"?view=versions").data["schedule"]["enabled"])
        with patch("tickets.extras.compose",return_value="Выберите настройки профиля и нажмите сохранить.") as ai:
            tick()
            ai.assert_not_called()
            DraftSchedule.objects.update(due=timezone.now()-INTERVAL)
            tick()
            tick()
            ai.assert_called_once()
            self.assertFalse(Article.objects.get().published)
            self.assertEqual(self.client.post(url,dict(op="draft_clock",value=False),format="json").status_code,200)
            tick()
            ai.assert_called_once()

    def test_clock_cancel(self):
        from .draft_clock import tick
        from .models import DraftSchedule, Article
        from django.utils import timezone
        from unittest.mock import patch
        self.ticket.status="resolved"
        self.ticket.save()
        self.ticket.comments.create(author=self.head,text="Откройте настройки и выберите язык.")
        DraftSchedule.objects.create(pk=1,due=timezone.now(),enabled=True)
        def cancel(*args):
            DraftSchedule.objects.update(enabled=False)
            return "Откройте настройки и выберите язык."
        with patch("tickets.extras.compose",side_effect=cancel) as ai:
            tick()
            ai.assert_called_once()
            self.assertFalse(Article.objects.exists())

    def test_analyst_resolved_today_counts_older_tickets_once(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import DeskEvent
        self.client.force_authenticate(self.head)
        Ticket.objects.filter(pk=self.ticket.pk).update(created_at=timezone.now()-timedelta(days=3))
        for url,data in (
            (self.chat+"route/",dict(mode="resolved")),
            (f"/api/desk/{self.ticket.pk}/change/",dict(field="status",value="resolved")),
        ):
            self.assertEqual(self.client.post(url,data).status_code,200)
        self.assertEqual(DeskEvent.objects.filter(kind="resolved").count(),1)
        result=self.client.post("/api/control/",dict(op="ask",value="Сколько обращений решил каждый менеджер сегодня?"),format="json")
        self.assertEqual(result.status_code,200)
        entry=result.data["entries"][-1]
        self.assertEqual(entry["stats"]["total"],0)
        self.assertEqual(entry["stats"]["solved"],1)
        self.assertIn("head: 1",entry["answer"])

    def test_assistant_unique_and_readonly(self):
        from .models import Ticket
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get("/api/control/?view=assistant").status_code,403)
        self.client.force_authenticate(self.head)
        Ticket.objects.create(author=self.user,category=self.ticket.category,title="Second")
        def ask(value,id=None):
            response=self.client.post("/api/control/",dict(op="ask",id=id,value=value),format="json")
            self.assertEqual(response.status_code,200)
            return response.data
        chat=ask("Сколько людей обратилось сегодня?")
        self.assertIn("1 уникальных",chat["entries"][-1]["answer"])
        self.assertIn("Всего обращений: 2",chat["entries"][-1]["answer"])
        chat=ask("А вчера?",chat["id"])
        self.assertIn("0 уникальных",chat["entries"][-1]["answer"])
        chat=ask("Закрой обращение",chat["id"])
        self.assertIn("Сначала откройте доступное обращение",chat["entries"][-1]["answer"])
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status,"new")
        self.assertEqual(self.client.get("/api/control/?view=assistant").data["id"],chat["id"])

    def test_assistant_commands_and_periods(self):
        from .models import Operator, DeskCase, DeskEvent
        from .team import policy
        self.client.force_authenticate(self.head)
        self.user.first_name="Фарух"
        self.user.save(update_fields=["first_name"])
        DeskCase.objects.update_or_create(ticket=self.ticket,defaults={"assignee":self.head})
        url="/api/control/"
        def ask(text,id=None):
            result=self.client.post(url,dict(op="ask",value=text,id=id),format="json")
            self.assertEqual(result.status_code,200)
            return result.data
        row=ask("Сколько сегодня обращений")
        self.assertIn("Поступило: 1",row["entries"][-1]["answer"])
        self.assertIn("Привет!",ask("пРИвет",row["id"])["entries"][-1]["answer"])
        self.assertIn("Поступило: 0",ask("а вчера",row["id"])["entries"][-1]["answer"])
        self.assertIn("Поступило: 1",ask("А сколько за все время",row["id"])["entries"][-1]["answer"])
        self.assertIn("Будущих данных",ask("А завтра?",row["id"])["entries"][-1]["answer"])
        self.assertEqual(ask("Перекинь меня в чат с Фарухом")["effect"],dict(type="open_ticket",id=self.ticket.pk))
        self.assertFalse(ask("выключи агента")["effect"]["enabled"])
        self.assertFalse(policy().enabled)
        self.assertTrue(ask("включи агента")["effect"]["enabled"])
        self.assertTrue(DeskEvent.objects.filter(kind="ai_auto_replies",detail="enabled",actor=self.head).exists())
        Operator.objects.filter(user=self.op).update(analytics=True)
        self.client.force_authenticate(User.objects.get(pk=self.op.pk))
        self.assertIsNone(ask(f"Открой чат #{self.ticket.pk}")["effect"])
        self.assertIn("только главный",ask("Выключи автоответы")["entries"][-1]["answer"])
        self.assertTrue(policy().enabled)

    def test_assistant_transliterates_and_navigates(self):
        from .models import Operator, DeskCase
        self.user.first_name="Sergey"
        self.user.save(update_fields=["first_name"])
        self.client.force_authenticate(self.head)
        for name in ("Сергей","Сергеем","Sergey"):
            row=self.client.post("/api/control/",dict(op="ask",value=f"Открой чат с {name}")).data
            self.assertEqual(row["effect"],dict(type="open_ticket",id=self.ticket.pk))
        row=self.client.post("/api/control/",dict(op="ask",value="Открой базу знаний")).data
        self.assertEqual(row["effect"],dict(type="open_section",section="knowledge"))
        self.user.first_name="Сергей"
        self.user.save(update_fields=["first_name"])
        row=self.client.post("/api/control/",dict(op="ask",value="Открой чат с Sergey")).data
        self.assertEqual(row["effect"],dict(type="open_ticket",id=self.ticket.pk))
        DeskCase.objects.update_or_create(ticket=self.ticket,defaults={"assignee":self.head})
        Operator.objects.filter(user=self.op).update(analytics=True)
        self.client.force_authenticate(self.op)
        for command in ("Открой базу знаний","Открой чат с Сергей"):
            row=self.client.post("/api/control/",dict(op="ask",value=command)).data
            self.assertIsNone(row["effect"])

    def test_copilot_flexible_names_open_and_prepare_send(self):
        from .models import DeskCase, Operator
        from users.models import User
        self.user.first_name="Sergey"
        self.user.save(update_fields=["first_name"])
        self.client.force_authenticate(self.head)
        def ask(text,ticket=None):
            r=self.client.post("/api/control/",dict(op="ask",value=text,ticket=ticket),format="json")
            self.assertEqual(r.status_code,200,r.data)
            return r.data
        for text in ("Откройчат сергей","открой чат с Сергея","Открой чат с Сергеем"):
            self.assertEqual(ask(text)["effect"],dict(type="open_ticket",id=self.ticket.pk))
        self.assertIn("Отлично",ask("Как дела?")["entries"][-1]["answer"])
        prefix="Открой чат с Сергеем"
        self.assertEqual(ask(prefix+", напиши ему и отправь")["effect"]["type"],"open_ticket")
        combined=ask(prefix+", напиши ему «Проверю заказ!» и отправь")["effect"]
        self.assertEqual(combined["type"],"prepare_send")
        self.assertEqual(combined["text"],"Проверю заказ!")
        self.assertEqual(combined["targets"][0]["id"],self.ticket.pk)
        self.assertFalse(combined["pick"])
        direct=ask("Напиши Сергею: Готово!",ticket=None)["effect"]
        self.assertEqual(direct["text"],"Готово!")
        self.assertEqual(ask("Напиши ему: Добрый день!",ticket=self.ticket.pk)["effect"]["text"],"Добрый день!")
        self.assertFalse(self.ticket.comments.exists())
        duplicate=User.objects.create_user(username="sergey2",first_name="Sergey")
        other=Ticket.objects.create(author=duplicate,category=self.ticket.category,title="Other order")
        effect=ask(prefix+", напиши ему «Проверю».")["effect"]
        self.assertTrue(effect["pick"])
        self.assertEqual({t["id"] for t in effect["targets"]},{self.ticket.pk,other.pk})
        DeskCase.objects.update_or_create(ticket=self.ticket,defaults={"assignee":self.head})
        Operator.objects.filter(user=self.op).update(analytics=True)
        self.client.force_authenticate(User.objects.get(pk=self.op.pk))
        self.assertIsNone(ask("Напиши ему: Не пройдёт",ticket=self.ticket.pk)["effect"])
        self.assertEqual(self.client.post(f"/api/chats/{self.ticket.pk}/send/",{"text":"Нельзя"}).status_code,403)
        self.assertFalse(self.ticket.comments.exists())

    def test_copilot_motion_and_prompt_draft_use_safe_effects(self):
        from .models import DeskCase, Operator
        from .team import policy
        self.client.force_authenticate(self.head)
        config=policy()
        config.prompt="Старый стиль"
        config.save(update_fields=["prompt"])
        def ask(text,ticket=None):
            reply=self.client.post("/api/control/",dict(op="ask",value=text,ticket=ticket),format="json")
            self.assertEqual(reply.status_code,200,reply.data)
            return reply.data
        for text,mode in (("Спрыгни с окна и побегай","roam"),("Побегай по интерфейсу","roam"),("Вернись на место","dock")):
            self.assertEqual(ask(text)["effect"],dict(type="mascot_motion",mode=mode))
        self.assertEqual(ask("Открой настройку искусственного интеллекта")["effect"],dict(type="open_section",section="aiSettings"))
        result=ask("Открой настройку искусственного интеллекта напиши туда короткий пронт и подтверди")
        self.assertEqual(result["effect"]["type"],"prepare_prompt")
        self.assertIn("базу знаний",result["effect"]["text"])
        exact=ask("Открой настройки ИИ и напиши туда промпт: «Отвечай коротко!»")
        self.assertEqual(exact["effect"]["text"],"Отвечай коротко!")
        config.refresh_from_db()
        self.assertEqual(config.prompt,"Старый стиль")
        self.assertEqual(ask("Открой новую статью")["effect"]["section"],"newArticle")
        self.assertIsNone(ask("Открой карточку клиента")["effect"])
        self.assertEqual(ask("Открой карточку клиента",self.ticket.pk)["effect"]["section"],"chatInfo")
        self.assertEqual(ask("Что умеешь?")["entries"][-1]["answer"].count("Могу открывать"),1)
        DeskCase.objects.update_or_create(ticket=self.ticket,defaults={"assignee":self.head})
        Operator.objects.filter(user=self.op).update(analytics=True)
        self.client.force_authenticate(User.objects.get(pk=self.op.pk))
        self.assertEqual(ask("Открой мой профиль")["effect"]["section"],"profile")
        self.assertIsNone(ask("Открой карточку клиента",self.ticket.pk)["effect"])
        self.assertIsNone(ask("Напиши короткий промпт")["effect"])
        self.assertEqual(self.client.post("/api/team/settings/",{"prompt":"Новый"},format="json").status_code,403)

    def test_copilot_knowledge_and_ticket_workflows(self):
        from unittest.mock import patch
        from .models import Article, DeskCase, Operator
        self.client.force_authenticate(self.head)
        def ask(text,ticket=None):
            response=self.client.post("/api/control/",dict(op="ask",value=text,ticket=ticket),format="json")
            self.assertEqual(response.status_code,200,response.data)
            return response.data["effect"]
        with patch("tickets.writing.compose") as ai:
            for question in ("Открой базу знаний сгенерирует пример","Открой базу знаний и сгенерируй пример","Сгенерируй пример"):
                self.assertEqual(ask(question),dict(type="open_section",section="knowledgeExample",value=""))
            self.assertEqual(ask("Сгенерируй пример статьи по теме доставки"),dict(type="open_section",section="knowledgeExample",value="доставки"))
            self.assertEqual(ask("Найди статью про доставку"),dict(type="open_section",section="knowledgeSearch",value="доставку"))
            self.assertEqual(ask("Составь статью по тезисам: Срок указан в личном кабинете."),dict(type="open_section",section="knowledgeDraft",value="Срок указан в личном кабинете."))
            ai.assert_not_called()
        self.assertFalse(Article.objects.exists())
        plan=ask(f"Открой чат #{self.ticket.pk} и добавь заметку: Проверить заказ.")
        self.assertEqual(plan["type"],"prepare_change")
        self.assertEqual(plan["field"],"note")
        self.assertEqual(plan["value"],"Проверить заказ.")
        self.assertEqual(plan["targets"][0]["id"],self.ticket.pk)
        self.assertFalse(self.ticket.team_entries.exists())
        self.assertEqual(ask("Создай задачу: Уточнить срок",self.ticket.pk)["field"],"task")
        self.assertEqual(ask("Поставь тег: Доставка",self.ticket.pk)["field"],"tag")
        self.assertEqual(ask("Отметь обращение решённым",self.ticket.pk)["value"],"resolved")
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status,"new")
        self.assertFalse(self.ticket.team_entries.exists())
        DeskCase.objects.update_or_create(ticket=self.ticket,defaults={"assignee":self.head})
        Operator.objects.filter(user=self.op).update(analytics=True)
        self.client.force_authenticate(User.objects.get(pk=self.op.pk))
        self.assertIsNone(ask("Открой базу знаний сгенерирует пример"))
        self.assertIsNone(ask("Закрой обращение",self.ticket.pk))
        self.assertEqual(self.client.post("/api/desk/write/",dict(kind="example",text="Доставка"),format="json").status_code,403)


class WeekReports(APITestCase):
    def setUp(self):
        from datetime import datetime
        from unittest.mock import patch
        from .metrics import ZONE
        self.at = lambda day, hour=0: datetime(2026, 12, day, hour, tzinfo=ZONE)
        self.enterContext(patch("django.utils.timezone.now", return_value=self.at(23, 12)))

    def ticket(self, day):
        from .models import Category, Ticket
        author, _ = User.objects.get_or_create(username="customer")
        category, _ = Category.objects.get_or_create(name="Test")
        ticket = Ticket.objects.create(author=author, category=category, title="Test")
        Ticket.objects.filter(pk=ticket.pk).update(created_at=self.at(day))

    def test_previous_week(self):
        from .metrics import bounds
        at = self.at
        self.assertEqual(bounds(30, "за прошлую неделю"), (at(14), at(21), at(7), at(14)))

    def test_rolling_week(self):
        from .metrics import bounds
        at = self.at
        self.assertEqual(bounds(30, "за неделю"), (at(16, 12), at(23, 12), at(9, 12), at(16, 12)))

    def test_start_included(self):
        from .metrics import metrics
        self.ticket(14)
        data = metrics(7, "за прошлую неделю")
        self.assertEqual((data["total"], data["previous"]), (1, 0))

    def test_end_excluded(self):
        from .metrics import metrics
        self.ticket(21)
        self.assertEqual(metrics(7, "за прошлую неделю")["total"], 0)

    def test_followup(self):
        from unittest.mock import patch
        from .models import Policy
        manager = User.objects.create_user(username="manager", role="manager")
        Policy.objects.create(pk=1, chief=manager)
        self.client.force_authenticate(manager)
        for day in (14, 15, 22):
            self.ticket(day)

        def ask(value, **kwargs):
            with patch("tickets.metrics.interpret", return_value=None):
                response = self.client.post("/api/control/", dict(op="ask", value=value, **kwargs), format="json")
            self.assertEqual(response.status_code, 200, response.content)
            return response.data

        thread = ask("Сколько сегодня обращений?")
        self.assertEqual(thread["entries"][-1]["stats"]["total"], 0)
        for question, expected in (("А за прошлую неделю?", 2), ("А за неделю?", 1)):
            with self.subTest(question=question):
                result = ask(question, id=thread["id"])
                self.assertEqual(result["id"], thread["id"])
                entry = result["entries"][-1]
                self.assertEqual(entry["stats"]["total"], expected)
                self.assertIn(f"Поступило: {expected}.", entry["answer"])
