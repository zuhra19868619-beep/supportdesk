from unittest.mock import patch
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase

from users.models import User
from .models import Category, Ticket, Article, TeamEntry, Policy
from .chats import finish_reply, schedule, HANDOFF
from .ai_service import NO_ANSWER


class AssistTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.person = User.objects.create_user(username='client')
        self.agent = User.objects.create_user(username='manager', role='manager')
        Policy.objects.create(pk=1, chief=self.agent)
        self.ticket = Ticket.objects.create(author=self.person, title='Тариф', description='Цена',
                                            ai_enabled=True,category=Category.objects.create(name='FAQ'))
        self.q = self.ticket.comments.create(author=self.person, text='Сколько это стоит?',
                                            read_by_manager_at=timezone.now())
        self.client.force_authenticate(self.agent)
        self.endpoint = f'/api/desk/{self.ticket.pk}/draft/'

    def test_once(self):
        for _ in range(2):
            finish_reply(self.ticket.pk,self.q.pk,NO_ANSWER)
        self.ticket.refresh_from_db()
        self.assertFalse(self.ticket.ai_enabled)
        self.assertEqual(self.ticket.status,'new')
        self.assertEqual(self.ticket.comments.get(is_ai=True).text,HANDOFF)
        self.assertIn(self.q.text,TeamEntry.objects.get(task=True,done=False).text)
        self.assertEqual(self.client.get('/api/desk/?unread=1').data['count'],1)
        self.client.force_authenticate(self.person)
        with patch('tickets.chats.schedule') as send, self.captureOnCommitCallbacks(execute=True):
            self.client.post(f'/api/chats/{self.ticket.pk}/send/',{'text':'Здравствуйте'})
        send.assert_not_called()

    def test_stale(self):
        nxt=self.ticket.comments.create(author=self.person,text='Ещё вопрос')
        finish_reply(self.ticket.pk,self.q.pk,NO_ANSWER)
        self.ticket.ai_enabled=False
        self.ticket.save()
        finish_reply(self.ticket.pk,nxt.pk,NO_ANSWER)
        self.assertFalse(TeamEntry.objects.exists())
        self.assertFalse(self.ticket.comments.filter(is_ai=True).exists())

    @patch('tickets.chats.slots.acquire',return_value=False)
    def test_no_capacity(self, _acquire):
        schedule(self.q)
        self.assertTrue(TeamEntry.objects.filter(task=True).exists())

    @patch('tickets.desk.generate_ai_response',return_value=NO_ANSWER)
    def test_no_handoff_from_manual_draft(self, generate):
        self.ticket.comments.create(author=self.person,text='И ещё')
        data=self.client.post(self.endpoint,{'comment':self.q.pk}).data
        self.assertFalse(data['grounded'])
        self.assertEqual(generate.call_args.args[0][0]['content'],self.q.text)
        self.assertFalse(TeamEntry.objects.exists())
        self.assertFalse(self.ticket.comments.filter(is_ai=True).exists())
        self.assertEqual(self.client.post(self.endpoint,{'comment':99999}).status_code,404)

    @patch.dict('os.environ',CLOUDFLARE_ACCOUNT_ID='test',CLOUDFLARE_API_TOKEN='test')
    @patch('tickets.writing.requests.post')
    def test_writer_permissions(self, call):
        call.return_value.json.return_value={'result':{'choices':[{'message':{'content':'Готовый текст'}}]}}
        for kind in ('article','template','rewrite'):
            response=self.client.post('/api/desk/write/',{'kind':kind,'text':'Мои тезисы'})
            self.assertEqual(response.data['text'],'Готовый текст')
        for mode in ('task','note'):
            self.assertEqual(self.client.post(self.endpoint,{'mode':mode}).data['text'],'Готовый текст')
        self.assertFalse(Article.objects.exists())
        self.assertFalse(TeamEntry.objects.exists())
        self.client.force_authenticate(self.person)
        self.assertEqual(self.client.post('/api/desk/write/',{'kind':'article','text':'Текст'}).status_code,403)
        self.assertEqual(call.call_count,5)
