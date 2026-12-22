from rest_framework.test import APITestCase
from users.models import User
from .models import Category, Ticket, Policy


class Roles(APITestCase):
    def setUp(self):
        self.head=User.objects.create_user(username='head',role='manager')
        self.client.force_authenticate(self.head)
        self.url='/api/team/settings/'
        self.data={'email':'operator@example.org','password':'Test-only-1234-xx'}
        r=self.client.post(self.url,self.data)
        self.assertEqual(r.status_code,201,r.content)
        self.op=User.objects.get(pk=r.data['id'])
        self.user=User.objects.create_user(username='client')
        self.ticket=Ticket.objects.create(author=self.user,category=Category.objects.create(name='Test'),title='Help')
        self.claim=f'/api/claim/{self.ticket.pk}/'
        self.chat=f'/api/chats/{self.ticket.pk}/'

    def test_role(self):
        self.client.force_authenticate(None)
        r=self.client.post('/api/token/',{'username':self.data['email'].upper(),'password':self.data['password']})
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+r.data['access'])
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
        voice={'name':'voice.webm','data':base64.b64encode(bytes.fromhex('1a45dfa3')+b'test').decode()}
        with patch('tickets.extras.requests.post') as request,patch.dict('os.environ',CLOUDFLARE_API_TOKEN='test',CLOUDFLARE_ACCOUNT_ID='test'):
            request.return_value.json.return_value={'result':{'text':'Привет'}}
            self.assertEqual(self.client.post('/api/chats/transcribe/',voice).data['text'],'Привет')
        res=self.client.post(self.chat+'send/',{'text':'Привет','file':voice},format='json')
        self.assertEqual(res.data['file'],'voice.webm')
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
