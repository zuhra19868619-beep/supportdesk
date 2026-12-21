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
