from unittest.mock import patch
from django.core.cache import cache
from rest_framework.test import APITestCase
from .models import Category, Ticket, Comment, TeamEntry, Attachment
from users.models import User


class DeskTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.agent = User.objects.create_user(username='support',role='manager')
        from .models import Policy
        Policy.objects.create(pk=1,chief=self.agent)
        self.other = User.objects.create_user(username='staff',role='manager')
        self.client_user = User.objects.create_user(username='lola',email='lola@example.org',password='demo-pass')
        self.cat = Category.objects.create(name='Доставка')
        self.ticket = Ticket.objects.create(title='Курьер', description='Где заказ?', category=self.cat, author=self.client_user)
        Comment.objects.create(ticket=self.ticket,author=self.client_user,text='Где заказ?')
        self.desk = f'/api/desk/{self.ticket.pk}/'
        self.chat = f'/api/chats/{self.ticket.pk}/'
        self.client.force_authenticate(self.agent)

    def change(self,field,value,**kw):
        response = self.client.post(self.desk+'change/',dict(field=field,value=value,**kw),format='json')
        self.assertEqual(response.status_code,200,response.content)

    def test_access_and_private_data(self):
        self.change('note','Командная заметка')
        self.change('task','Перезвонить')
        self.change('tag','Оплата')
        task = TeamEntry.objects.get(task=True)
        self.change('complete',task.pk,done=True)
        data = self.client.get(self.chat).data
        self.assertEqual(len(data['entries']),2)
        self.assertTrue(data['entries'][0]['done'])
        self.assertEqual(data['tags'],['Оплата'])
        self.client.force_authenticate(self.client_user)
        for path in ['desk/','desk/overview/','reply-templates/','manage-categories/']:
            self.assertEqual(self.client.get('/api/'+path).status_code,403)
        for name in ['draft/','change/']:
            self.assertEqual(self.client.post(self.desk+name,{}).status_code,403)
        customer=self.client.get(self.chat)
        for field in ('entries','tags','email','assigned'):
            self.assertNotIn(field,customer.data)
        self.assertNotIn('Командная заметка',customer.content.decode())

    def test_assignment_filters_and_metrics(self):
        self.assertEqual(self.client.get('/api/desk/').data['unread'],1)
        self.client.get(self.chat)
        self.change('assigned',self.agent.pk)
        self.assertEqual(self.client.get('/api/desk/?mine=1&q=lola').data['count'],1)
        self.assertEqual(self.client.get('/api/desk/?q=заказ').data['unread'],0)
        self.assertEqual(self.client.post(self.chat+'send/',{'text':'Ответ'}).status_code,201)
        self.change('assigned',self.other.pk)
        self.change('status','resolved')
        data=self.client.get('/api/desk/overview/').data
        self.assertEqual(data['stats']['counts']['resolved'],1)
        self.assertEqual(sum(data['stats']['resolved']),1)
        self.assertIsNotNone(data['stats']['average'])
        self.assertEqual(self.client.get('/api/desk/?mine=1').data['count'],0)
        self.assertEqual(self.client.get('/api/desk/?status=resolved').data['count'],1)
        self.assertEqual(self.client.post(self.desk+'change/',{'field':'assigned','value':self.client_user.pk}).status_code,404)

    def test_categories_templates(self):
        url='/api/manage-categories/'
        self.assertEqual(self.client.delete(url+str(self.cat.pk)+'/').status_code,400)
        c=self.client.post(url,{'name':'Помощь'}).data
        self.change('category',c['id'])
        self.assertEqual(self.client.delete(url+str(self.cat.pk)+'/').status_code,204)
        self.assertTrue(Ticket.objects.exists())
        self.assertEqual(self.client.post('/api/reply-templates/',{'title':'Здравствуйте','body':'Добрый день'}).status_code,201)

    @patch('tickets.desk.generate_ai_response',return_value='Черновик')
    def test_draft_and_files(self, mock):
        self.assertEqual(self.client.post(self.desk+'draft/').data['text'],'Черновик')
        self.assertEqual(self.ticket.comments.count(),1)
        data=self.client.post(self.chat+'send/',{'text':'Файл','file':{'name':'ok.txt','data':'SGk='}},format='json').data
        path=self.chat+'download/?comment='+str(data['id'])
        self.client.force_authenticate(self.client_user)
        self.assertEqual(self.client.get(path).data['data'],'SGk=')
        self.assertEqual(self.client.get(self.chat).data['messages'][-1]['file'],'ok.txt')
        self.client.force_authenticate(User.objects.create_user(username='outsider'))
        self.assertEqual(self.client.get(path).status_code,404)
        self.assertEqual(Attachment.objects.count(),1)
