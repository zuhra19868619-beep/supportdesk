import os
from unittest.mock import patch
from rest_framework.test import APITestCase
from .models import User


class LoginTests(APITestCase):
    @patch.dict(os.environ, CHIEF_OTP_ENABLED='1', CHIEF_OTP_EMAIL='lead@example.org', RESEND_FROM='test@example.org', RESEND_API_KEY='test')
    @patch('users.identity.requests.post')
    def test_chief_code_used_once(self, send):
        data=dict(username='lead',password='test-only-password')
        User.objects.create_user(role='manager',**data)
        url='/api/token/'
        self.assertEqual(self.client.post(url,data).data['challenge'],'mail')
        message=send.call_args.kwargs['json']
        self.assertEqual(message['to'],['lead@example.org'])
        data['manager_code']=message['text'].split(': ')[1][:8]
        self.assertIn('access',self.client.post(url,data).data)
        self.assertEqual(self.client.post(url,data).status_code,401)
