from unittest.mock import patch
from rest_framework.test import APITestCase
from django.core.cache import cache
from users.models import User
from rest_framework_simplejwt.tokens import RefreshToken
from .models import Ticket, Comment, Policy


class ChatTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.agent = User.objects.create_user(username='agent',role='manager')
        Policy.objects.create(pk=1,chief=self.agent)
        self.url='/api/chats/'
        self.register('customer')

    def register(self, name):
        result = self.client.post('/api/register/', {
            'username': name, 'email': name+'@example.org', 'password': 'only-for-tests',
            'role': 'manager', 'manager_code': '13579024',
        }, format='json')
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.data['role'], 'user')
        self.assertNotIn('password', result.data)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+result.data['access'])
        self.assertEqual(self.client.get('/api/me/').data['role'], 'user')

    def test_registration_required(self):
        self.client.credentials()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.post(self.url, {'text':'hello'}).status_code, 401)
        self.assertFalse(Ticket.objects.exists())
        self.assertEqual(User.objects.count(), 2)

    def test_old_guest_cannot_chat(self):
        visitor = User.objects.create_user(username='guest_demo', password=None)
        token = RefreshToken.for_user(visitor)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+str(token.access_token))
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.client.post(self.url, {'text':'hello'}).status_code, 401)
        self.assertEqual(self.client.get('/api/tickets/').status_code, 401)


    def start(self, direct=False):
        with patch('tickets.chats.schedule') as queue, self.captureOnCommitCallbacks(execute=True):
            response=self.client.post(self.url, {'text':'Когда доставка?', 'direct':direct}, format='json')
            self.assertEqual(response.status_code,201,response.content)
        self.assertEqual(queue.call_count, int(not direct))
        self.assertNotIn('access', response.data)
        return self.url + str(response.data['id']) + '/'

    def test_isolation(self):
        first=self.start()
        self.start(True)
        self.assertEqual(self.client.get(self.url).data['count'],2)
        self.client.credentials()
        self.register('other')
        self.start()
        self.assertEqual(self.client.get(first).status_code,404)
        self.assertEqual(self.client.post(first+'send/',{'text':'hello'}).status_code,404)
        self.assertEqual(self.client.post(first+'route/',{'mode':'manager'}).status_code,404)
        self.assertEqual(self.client.get('/api/knowledge/').status_code,403)

    def test_handoff(self):
        url=self.start()
        self.assertEqual(self.client.post(url+'route/',{'mode':'closed'}).status_code,403)
        self.assertFalse(self.client.post(url+'route/',{'mode':'manager'}).data['ai'])
        self.client.force_authenticate(self.agent)
        data=self.client.get(self.url+'?mode=queue').data
        self.assertTrue(data['results'][0]['waiting'])
        self.assertEqual(self.client.get(url).data['messages'][0]['text'],'Когда доставка?')
        self.client.post(url+'send/',{'text':'завтра'})
        self.assertFalse(self.client.get(self.url).data['results'][0]['waiting'])
        self.assertEqual(self.client.get(url).data['messages'][-1]['role'],'manager')
        self.client.post(url+'route/',{'mode':'resolved'})
        self.assertEqual(self.client.post(url+'send/',{'text':'test'}).status_code,400)
        self.assertEqual(self.client.get(self.url+'?mode=queue').data['count'],0)

    def test_history(self):
        url=self.start(True)
        ticket=Ticket.objects.get()
        Comment.objects.bulk_create([Comment(ticket=ticket,author=self.agent,text=str(i)) for i in range(70)])
        page=self.client.get(url).data
        self.assertTrue(page['more'])
        self.assertEqual(page['messages'][-1]['text'],'69')
        self.assertEqual(len(self.client.get(url+'?before='+str(page['messages'][0]['id'])).data['messages']),11)

    def test_direct(self):
        self.assertEqual(self.client.post(self.url,{'text':' '}).status_code,400)
        url=self.start(True)
        self.assertFalse(self.client.get(url).data['ai'])
        with patch('tickets.chats.schedule') as queue, self.captureOnCommitCallbacks(execute=True):
            self.client.post(url+'send/',{'text':'Ещё вопрос'})
        queue.assert_not_called()
        self.client.force_authenticate(self.agent)
        self.assertEqual(self.client.get(self.url+'?mode=queue').data['count'],1)

    def test_reopen_in_place(self):
        url=self.start()
        ticket=Ticket.objects.get()
        ticket.status='closed'
        ticket.ai_enabled=False
        ticket.save()
        for _ in range(2):
            self.assertEqual(self.client.post(url+'route/',{'mode':'manager'}).status_code,200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status,'new')
        self.assertEqual(ticket.team_entries.filter(task=True).count(),1)
        self.assertEqual(Ticket.objects.count(),1)
        self.assertEqual(ticket.comments.filter(text__startswith='Обращение передано').count(),1)
