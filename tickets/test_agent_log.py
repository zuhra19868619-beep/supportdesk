from rest_framework.test import APITestCase
from users.models import User
from .agent_log import clean, log
from .chats import finish_reply, CLARIFY
from .ai_service import NO_ANSWER
from .models import AgentAction, Article, Category, Comment, Operator, Policy, Ticket


class AgentLog(APITestCase):
    def setUp(self):
        self.head = User.objects.create_user(username="head", role="manager")
        self.analyst = User.objects.create_user(username="analyst", role="manager")
        Operator.objects.create(user=self.analyst, analytics=True)
        Policy.objects.create(pk=1, chief=self.head)
        self.ann = User.objects.create_user(username="ann")
        self.bob = User.objects.create_user(username="bob")
        self.cat = Category.objects.create(name="Test")
        self.article = Article.objects.create(title="Возврат", body="Срок возврата 14 дней.", published=True)

    def ask(self, user, text="вопрос"):
        t = Ticket.objects.create(author=user, category=self.cat, title="t", ai_enabled=True)
        q = Comment.objects.create(ticket=t, author=user, text=text)
        return t, q

    def test_reply_kinds_are_logged_with_sources(self):
        t, q = self.ask(self.ann)
        finish_reply(t.pk, q.pk, "Возврат возможен в течение 14 дней.\n\nИсточник: Возврат")
        row = AgentAction.objects.get()
        self.assertEqual((row.kind, row.outcome, row.customer, row.ticket_id), ("answer", "ok", self.ann, t.pk))
        self.assertEqual(row.sources, [{"id": self.article.pk, "title": "Возврат"}])
        self.assertIn("Возврат", row.summary)
        t2, q2 = self.ask(self.bob)
        finish_reply(t2.pk, q2.pk, NO_ANSWER)
        t3, q3 = self.ask(self.bob)
        finish_reply(t3.pk, q3.pk, CLARIFY + "что случилось?")
        self.assertEqual(list(AgentAction.objects.order_by("pk").values_list("kind", "outcome", "customer__username")),
                         [("answer", "ok", "ann"), ("handoff", "handoff", "bob"), ("clarify", "ok", "bob")])

    def test_duplicate_finish_is_not_logged_twice(self):
        t, q = self.ask(self.ann)
        finish_reply(t.pk, q.pk, "Ответ\n\nИсточник: Возврат")
        finish_reply(t.pk, q.pk, "Ответ\n\nИсточник: Возврат")
        self.assertEqual(AgentAction.objects.count(), 1)

    def test_secrets_never_stored(self):
        self.assertNotIn("hunter2", clean("пароль: hunter2 и Bearer abc.def.ghi"))
        self.assertNotIn("abcdef0123456789abcdef0123456789", clean("ключ abcdef0123456789abcdef0123456789"))
        log("auto-reply", "answer", "ok", "token=SECRETVALUE1234 sk-LIVEKEY1234567890", customer=self.ann,
            sources=[{"id": 1, "title": "api_key=ZZZ"}])
        row = AgentAction.objects.get()
        self.assertNotIn("SECRETVALUE", row.summary + str(row.sources))
        self.assertNotIn("LIVEKEY", row.summary)

    def test_append_only(self):
        log("auto-reply", "answer", "ok", "x", customer=self.ann)
        row = AgentAction.objects.get()
        row.summary = "changed"
        with self.assertRaises(PermissionError):
            row.save()
        with self.assertRaises(PermissionError):
            row.delete()
        with self.assertRaises(PermissionError):
            AgentAction.objects.all().update(summary="y")
        with self.assertRaises(PermissionError):
            AgentAction.objects.all().delete()
        self.assertEqual(AgentAction.objects.get().summary, "x")

    def test_api_access_filters_and_readonly(self):
        for name, user in (("ann", self.ann), ("bob", self.bob), ("ann", self.ann)):
            log("auto-reply", "answer", "ok", "r " + name, customer=user)
        log("copilot", "draft", "blocked", "blocked draft", customer=self.bob)
        url = "/api/control/?view=agent_log"
        for user in (self.analyst, self.ann):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_authenticate(None)
        self.assertIn(self.client.get(url).status_code, (401, 403))
        self.client.force_authenticate(self.head)
        data = self.client.get(url).data
        self.assertEqual(len(data["items"]), 4)
        self.assertEqual(self.client.get(url + "&customer=ann").data["items"][0]["customer"], "ann")
        self.assertEqual(len(self.client.get(url + "&customer=ann").data["items"]), 2)
        self.assertEqual(len(self.client.get(url + "&agent=copilot").data["items"]), 1)
        self.assertEqual(len(self.client.get(url + "&outcome=blocked").data["items"]), 1)
        self.assertEqual(self.client.get(url + "&outcome=zzz").status_code, 400)
        self.assertEqual(len(self.client.get(url + "&from=2999-01-01").data["items"]), 0)
        self.assertEqual(self.client.post("/api/control/", {"op": "agent_log", "id": 1}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(url).status_code, 405)
        self.assertEqual(AgentAction.objects.count(), 4)

    def test_pagination_cursor(self):
        for i in range(55):
            log("auto-reply", "answer", "ok", "n%d" % i, customer=self.ann)
        self.client.force_authenticate(self.head)
        first = self.client.get("/api/control/?view=agent_log").data
        self.assertEqual((len(first["items"]), bool(first["next"])), (50, True))
        second = self.client.get("/api/control/?view=agent_log&before=%d" % first["next"]).data
        self.assertEqual(len(second["items"]), 5)
        self.assertIsNone(second["next"])
