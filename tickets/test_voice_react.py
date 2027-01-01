import base64
from rest_framework.test import APITestCase
from users.models import User
from .models import Category, Ticket, Comment, Attachment

VOICE = {'name': 'voice.webm', 'data': base64.b64encode(bytes.fromhex('1a45dfa3') + b'test').decode(), 'seconds': 3, 'bars': [12, 44, 20]}


class VoiceRetry(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='client')
        self.ticket = Ticket.objects.create(author=self.user, category=Category.objects.create(name='T'), title='Help')
        self.client.force_authenticate(self.user)
        self.send = f'/api/chats/{self.ticket.pk}/send/'

    def body(self, key):
        return {'text': 'Голосовое сообщение', 'file': VOICE, 'key': key}

    def test_retry_with_same_key_does_not_duplicate(self):
        first = self.client.post(self.send, self.body('abcdef1234567890'), format='json')
        again = self.client.post(self.send, self.body('abcdef1234567890'), format='json')
        self.assertEqual((first.status_code, again.status_code), (201, 201))
        self.assertEqual(first.data['id'], again.data['id'])
        self.assertEqual(again.data['voice'], {'bars': [12, 44, 20], 'seconds': 3})
        self.assertEqual(self.ticket.comments.count(), 1)
        self.assertEqual(Attachment.objects.count(), 1)

    def test_new_key_is_a_new_message_and_no_key_never_dedupes(self):
        self.client.post(self.send, self.body('abcdef1234567890'), format='json')
        self.client.post(self.send, self.body('zzzzzz1234567890'), format='json')
        self.client.post(self.send, {'text': 'hi'}, format='json')
        self.client.post(self.send, {'text': 'hi'}, format='json')
        self.assertEqual(self.ticket.comments.count(), 4)

    def test_key_is_scoped_to_the_author(self):
        other = User.objects.create_user(username='other')
        self.client.post(self.send, self.body('abcdef1234567890'), format='json')
        self.client.force_authenticate(other)
        self.assertEqual(self.client.post(self.send, self.body('abcdef1234567890'), format='json').status_code, 404)
        self.assertEqual(self.ticket.comments.count(), 1)

    def test_bad_key_rejected(self):
        self.assertEqual(self.client.post(self.send, {'text': 'x', 'key': 'a b!'}, format='json').status_code, 400)

    def test_new_chat_retry_returns_same_chat(self):
        one = self.client.post('/api/chats/', self.body('newchat1234567890'), format='json')
        two = self.client.post('/api/chats/', self.body('newchat1234567890'), format='json')
        self.assertEqual((one.status_code, two.status_code), (201, 201))
        self.assertEqual(one.data['id'], two.data['id'])
        self.assertEqual(Ticket.objects.filter(author=self.user).count(), 2)


class ReactionsBothRoles(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='client')
        self.manager = User.objects.create_user(username='boss', role='manager')
        self.ticket = Ticket.objects.create(author=self.user, category=Category.objects.create(name='T'), title='Help')
        self.msg = self.ticket.comments.create(author=self.user, text='Hi')
        self.url = f'/api/chats/{self.ticket.pk}/react/'

    def test_select_switch_and_remove_with_mine(self):
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post(self.url, {'message': self.msg.pk, 'emoji': '👍'}).data, {'reactions': ['👍'], 'mine': '👍'})
        self.assertEqual(self.client.post(self.url, {'message': self.msg.pk, 'emoji': '❤️'}).data, {'reactions': ['❤️'], 'mine': '❤️'})
        self.assertEqual(self.client.post(self.url, {'message': self.msg.pk, 'emoji': '❤️'}).data, {'reactions': [], 'mine': ''})

    def test_each_side_sees_own_choice(self):
        self.client.force_authenticate(self.user)
        self.client.post(self.url, {'message': self.msg.pk, 'emoji': '👍'})
        chat = self.client.get(f'/api/chats/{self.ticket.pk}/').data['messages'][-1]
        self.assertEqual((chat['reactions'], chat['mine']), (['👍'], '👍'))
        from .models import DeskCase
        DeskCase.objects.create(ticket=self.ticket, assignee=self.manager)
        self.client.force_authenticate(self.manager)
        seen = self.client.get(f'/api/chats/{self.ticket.pk}/').data['messages'][-1]
        self.assertEqual((seen['reactions'], seen['mine']), (['👍'], ''))
        self.assertEqual(self.client.post(self.url, {'message': self.msg.pk, 'emoji': '🙏'}).data['mine'], '🙏')
        self.assertEqual(sorted(self.client.get(f'/api/chats/{self.ticket.pk}/').data['messages'][-1]['reactions']), ['👍', '🙏'])

    def test_unknown_emoji_rejected(self):
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post(self.url, {'message': self.msg.pk, 'emoji': '💩'}).status_code, 400)
