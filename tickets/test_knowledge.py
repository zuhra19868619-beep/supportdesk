import json
from unittest.mock import patch

from django.core.cache import cache
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from users.models import StaffSecurity, User
from users.testing import otp_login, sent_code, start_otp
from tickets.ai_service import NO_ANSWER, generate_ai_response
from tickets.models import Article, Policy
from tickets.retrieval import retrieve


class KnowledgeTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.login = {'username': 'operator', 'password': 'only-for-tests'}
        self.manager = User.objects.create_user(**self.login, role='manager')
        Policy.objects.create(pk=1, chief=self.manager)

    def post(self, url, data, status=200):
        response = self.client.post('/api/' + url + '/', data, format='json')
        self.assertEqual(response.status_code, status, response.content)
        return response.data

    def authorize(self, tokens):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + tokens['access'])

    def setup_code(self):
        return otp_login(self.client, self.login['username'], self.login['password'])

    def test_manager_login(self):
        started, _ = start_otp(self.client, **self.login)
        self.assertEqual(started.data['challenge'], 'email_otp')
        self.assertNotIn('access', started.data)
        StaffSecurity.objects.update(sent_at=None)
        pair = self.setup_code()
        self.authorize(self.post('token/refresh', {'refresh': pair['refresh']}))
        self.assertEqual(self.client.get('/api/me/').data['role'], 'manager')
        # Rotating the security epoch revokes every issued staff session.
        StaffSecurity.objects.filter(user=self.manager).update(epoch='00000000-0000-4000-8000-000000000000')
        self.assertEqual(self.client.get('/api/knowledge/').status_code, 401)

    def test_attempt_limit(self):
        started, send = start_otp(self.client, **self.login)
        _, code = sent_code(send)
        wrong = {'attempt': started.data['attempt'], 'code': '000000' if code != '000000' else '111111'}
        for _ in range(4):
            self.assertFalse(self.post('token/otp/verify', wrong, 400)['restart'])
        self.assertTrue(self.post('token/otp/verify', wrong, 429)['restart'])
        # The correct code no longer works once attempts are exhausted.
        self.post('token/otp/verify', dict(wrong, code=code), 401)

    def test_legacy_session(self):
        old = RefreshToken.for_user(self.manager)
        self.authorize({'access': str(old.access_token)})
        self.assertEqual(self.client.get('/api/tickets/').status_code, 401)

    def test_user_registration_and_permissions(self):
        self.assertEqual(self.client.get('/api/knowledge/').status_code, 401)
        data = dict(username='customer', password='test-user-password', email='customer@example.org')
        self.post('register', dict(data, role='manager'), 201)
        self.authorize(self.post('token', dict(data, manager_code='19023842')))
        self.assertEqual(self.client.get('/api/me/').data['role'], 'user')
        self.assertEqual(self.client.get('/api/knowledge/').status_code, 403)
        self.post('knowledge', {'title': 'test', 'body': 'no'}, 403)
        self.post('knowledge/preview', {'question': 'test'}, 403)

    def test_publication(self):
        self.authorize(self.setup_code())
        article = self.post('knowledge', {'title': 'Доставка', 'body': 'Курьер работает с 9 до 18.'}, 201)
        url = '/api/knowledge/%s/' % article['id']
        question = {'question': 'Сколько стоит доставка?'}
        self.assertEqual(self.post('knowledge/preview', question), [])
        self.assertEqual(self.client.patch(url, {'published': True}, format='json').status_code, 200)
        self.assertEqual(self.post('knowledge/preview', question)[0]['title'], 'Доставка')
        self.assertEqual(self.client.get('/api/knowledge/?search=Курьер').data['count'], 1)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.post('knowledge/preview', question), [])

    @patch.dict('os.environ', CLOUDFLARE_ACCOUNT_ID='test', CLOUDFLARE_API_TOKEN='test')
    @patch('tickets.ai_service.requests.post')
    def test_rag(self, call):
        question = [{'role': 'user', 'content': 'Как вернуть товар?'}]
        Article.objects.create(title='Вернуть товар', body='DRAFT')
        self.assertEqual(generate_ai_response(question), NO_ANSWER)
        call.assert_not_called()
        Article.objects.create(title='Как вернуть товар', body='Срок возврата 14 дней.', published=True)
        self.assertFalse(retrieve('Когда приедет курьер?'))
        def answer(payload):
            call.return_value.json.return_value = {'result': {'choices': [
                {'message': {'content': json.dumps(payload)}}
            ]}}
            return generate_ai_response(question)
        output = answer({'source': 0, 'quote': '14 дней', 'answer': 'Верните товар за 14 дней.'})
        self.assertIn('Источник: Как вернуть товар', output)
        self.assertNotIn('DRAFT', str(call.call_args))
        self.assertEqual(answer({'source': 0, 'quote': '90 дней', 'answer': '90 дней'}), NO_ANSWER)
        self.assertEqual(answer({"source":0,"quote":"14 дней","answer":"Верните товар за 90 дней."}), NO_ANSWER)
        self.assertEqual(answer({}), NO_ANSWER)
        call.return_value.json.side_effect = ValueError()
        self.assertIn('Срок возврата 14 дней.', generate_ai_response(question))

    @patch.dict('os.environ', CLOUDFLARE_API_TOKEN='')
    @patch('tickets.chats.close_old_connections')
    @patch('tickets.chats.threading.Thread')
    def test_ticket_flow(self, thread, _close):
        from tickets.models import Ticket, Category
        customer = User.objects.create_user(username='client')
        self.client.force_authenticate(customer)
        ticket = Ticket.objects.create(author=customer, category=Category.objects.create(name='FAQ'),
                                       title='Доставка', description='Срок', ai_enabled=True)
        Article.objects.create(title='Срок доставки', body='Доставка за два дня.', published=True)
        endpoint = f'tickets/{ticket.pk}/comments'
        with self.captureOnCommitCallbacks(execute=True):
            self.post(endpoint, {'text': 'Какой срок доставки?'}, 201)
        kwargs = thread.call_args.kwargs
        kwargs['target'](*kwargs['args'])
        self.assertIn('два дня', ticket.comments.get(is_ai=True).text)
        ticket.ai_enabled = False
        ticket.save()
        thread.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            self.post(endpoint, {'text': 'Срок доставки?'}, 201)
        thread.assert_not_called()
