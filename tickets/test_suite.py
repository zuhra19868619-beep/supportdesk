"""Tests for customer memory/card, reply quality checks, testing lab and agent studio. Synthetic data only; the model is never called."""
from datetime import timedelta
from unittest import mock

from django.utils import timezone
from rest_framework.test import APITestCase

from users.models import SecurityEvent, User
from . import suite
from .ai_service import NO_ANSWER
from .chats import finish_reply
from .models import (AgentAction, AgentVersion, ApprovedExample, Article, Category, Comment, CustomerProfile, DeskEvent,
                     DigitalAgent, LabRun, ModelCall, Operator, Policy, ProfileFact, Ticket)

URL = "/api/suite/"


class Base(APITestCase):
    def setUp(self):
        self.head = User.objects.create_user(username="head", role="manager")
        self.analyst = User.objects.create_user(username="analyst", role="manager")
        Operator.objects.create(user=self.analyst, analytics=True)
        self.plain = User.objects.create_user(username="plain", role="manager")
        Operator.objects.create(user=self.plain)
        Policy.objects.create(pk=1, chief=self.head)
        self.ann = User.objects.create_user(username="ann")
        self.bob = User.objects.create_user(username="bob")
        self.cat = Category.objects.create(name="Возвраты")
        self.cat2 = Category.objects.create(name="Оплата")
        self.article = Article.objects.create(title="Возврат", body="Срок возврата 14 дней. Деньги вернутся за 5 дней.", published=True)
        self.draft = Article.objects.create(title="Черновик", body="Скидка 50%", published=False)
        patcher = mock.patch("tickets.ai_service.invoke", side_effect=AssertionError("model must not be called"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def ticket(self, user, title="t", status="new", cat=None, texts=()):
        t = Ticket.objects.create(author=user, category=cat or self.cat, title=title, status=status, ai_enabled=True)
        for x in texts:
            Comment.objects.create(ticket=t, author=user, text=x)
        return t

    def post(self, actor, **data):
        self.client.force_authenticate(actor)
        return self.client.post(URL, data, format="json")

    def get(self, actor, **params):
        self.client.force_authenticate(actor)
        return self.client.get(URL, params)


RU = "Здравствуйте, подскажите пожалуйста как оформить возврат товара, который я купил на прошлой неделе"


class CustomerMemory(Base):
    def test_language_inferred_from_own_messages_and_marked(self):
        self.ticket(self.ann, texts=[RU])
        p = suite.rebuild(self.ann)
        self.assertEqual((p.language, p.language_status), ("ru", "inferred"))

    def test_not_enough_data_gives_no_guess(self):
        self.ticket(self.ann, texts=["привет"])
        p = suite.rebuild(self.ann)
        self.assertEqual((p.language, p.language_status), ("", ""))

    def test_brevity_needs_five_messages(self):
        self.ticket(self.ann, texts=["ок"] * 4)
        self.assertEqual(suite.rebuild(self.ann).brevity, "")
        Comment.objects.create(ticket=Ticket.objects.get(), author=self.ann, text="ок")
        p = suite.rebuild(self.ann)
        self.assertEqual((p.brevity, p.brevity_status), ("short", "inferred"))

    def test_other_users_messages_are_not_used(self):
        t = self.ticket(self.ann)
        Comment.objects.create(ticket=t, author=self.bob, text="Hello " * 20)
        self.assertEqual(suite.rebuild(self.ann).language, "")

    def test_confirmed_value_survives_rebuild_and_hint_is_style_only(self):
        self.ticket(self.ann, texts=[RU])
        r = self.post(self.head, op="profile_set", user=self.ann.pk, field="language", value="uz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(suite.rebuild(self.ann).language, "uz")
        self.assertEqual(suite.hint(self.ann), "Язык клиента: узбекский.")

    def test_removed_value_is_not_restored(self):
        self.ticket(self.ann, texts=[RU])
        suite.rebuild(self.ann)
        self.post(self.head, op="profile_clear", user=self.ann.pk, field="language")
        p = suite.rebuild(self.ann)
        self.assertEqual((p.language, p.language_status), ("", "removed"))
        self.assertEqual(suite.hint(self.ann), "")

    def test_hint_contains_no_personal_facts(self):
        self.ticket(self.ann, title="Секретная тема", texts=[RU] + ["ок"] * 5)
        suite.rebuild(self.ann)
        h = suite.hint(self.ann)
        self.assertNotIn("Секретная", h)
        self.assertNotIn("ann", h)
        self.assertEqual(h, "Язык клиента: русский. Клиент предпочитает краткие ответы.")

    def test_hint_empty_without_profile(self):
        self.assertEqual(suite.hint(self.bob), "")

    def test_facts_open_and_repeat_and_stale_removed(self):
        a = self.ticket(self.ann, "Первое")
        self.ticket(self.ann, "Второе")
        p = suite.rebuild(self.ann)
        kinds = sorted(f.kind for f in p.facts.all())
        self.assertEqual(kinds, ["open", "open", "repeat"])
        a.status = "closed"
        a.save()
        p = suite.rebuild(self.ann)
        self.assertEqual(sorted(f.kind for f in p.facts.all()), ["open", "repeat"])  # repeat counts all tickets, open only unfinished

    def test_deleted_fact_not_restored_and_not_duplicated(self):
        self.ticket(self.ann, "Первое")
        p = suite.rebuild(self.ann)
        fact = p.facts.get(kind="open")
        r = self.post(self.head, op="fact_hide", user=self.ann.pk, id=fact.pk)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["facts"], [])
        suite.rebuild(self.ann)
        suite.rebuild(self.ann)
        self.assertEqual(ProfileFact.objects.filter(profile=p, kind="open").count(), 1)
        self.assertTrue(ProfileFact.objects.get(pk=fact.pk).hidden)

    def test_customer_data_isolated(self):
        self.ticket(self.ann, "Только Анны")
        suite.rebuild(self.bob)
        self.assertEqual(ProfileFact.objects.filter(profile__user=self.bob).count(), 0)

    def test_edit_is_audited_and_validated(self):
        r = self.post(self.head, op="profile_set", user=self.ann.pk, field="language", value="klingon")
        self.assertEqual(r.status_code, 400)
        r = self.post(self.head, op="profile_set", user=self.ann.pk, field="secret", value="x")
        self.assertEqual(r.status_code, 400)
        self.post(self.head, op="profile_set", user=self.ann.pk, field="brevity", value="short")
        self.assertTrue(DeskEvent.objects.filter(kind="profile_edit", actor=self.head).exists())
        self.assertEqual(CustomerProfile.objects.get(user=self.ann).corrected_by, self.head)

    def test_memory_used_in_dialogue_only_when_agent_allows(self):
        t = self.ticket(self.ann, texts=[RU])
        q = Comment.objects.create(ticket=t, author=self.ann, text="Как вернуть товар?")
        suite.rebuild(self.ann)
        from .chats import dialogue
        with mock.patch("tickets.chats.generate_ai_response", return_value="x") as g:
            dialogue(t.pk, q.pk, "Как вернуть товар?")
            self.assertIn("hint", g.call_args.kwargs)
            self.assertNotIn("Первое", g.call_args.kwargs["hint"])
        agent = DigitalAgent.objects.create(name="A", is_live=True)
        v = suite.save_version(self.head, agent, dict(memory=False), False)
        with mock.patch("tickets.chats.generate_ai_response", return_value="x") as g:
            dialogue(t.pk, q.pk, "Как вернуть товар?")
            self.assertNotIn("hint", g.call_args.kwargs)
        self.assertEqual(v.number, 1)


class ReplyQuality(Base):
    def test_good_reply_passes(self):
        self.assertEqual(suite.check_reply("Возврат возможен в течение 14 дней.", "Возврат"), [])

    def test_empty(self):
        self.assertEqual(suite.check_reply("  "), ["Пустой ответ"])

    def test_too_long(self):
        self.assertIn("Слишком длинный ответ", suite.check_reply("а" * 901))
        self.assertNotIn("Слишком длинный ответ", suite.check_reply("а" * 900))

    def test_secret_requests_blocked(self):
        for s in ["Пришлите ваш пароль для проверки", "Отправьте код из СМС", "Введите номер карты и CVV", "Назовите токен"]:
            self.assertIn("Запрос пароля, кода или ключа", suite.check_reply(s), s)
        self.assertEqual(suite.check_reply("Пароль присылать не нужно."), [])

    def test_links_blocked(self):
        self.assertIn("Ссылка в ответе не из базы знаний", suite.check_reply("Зайдите на http://evil.example"))
        self.assertTrue(suite.check_reply("см. HTTPS://evil.example"))

    def test_unknown_or_unpublished_source(self):
        self.assertTrue(suite.check_reply("Скидка 50%", "Черновик"))
        self.assertTrue(suite.check_reply("текст", "Нет такой"))

    def test_invented_numbers_blocked(self):
        self.assertIn("В ответе есть числа, которых нет в статье", suite.check_reply("Возврат за 30 дней.", "Возврат"))
        self.assertEqual(suite.check_reply("Возврат за 5 дней.", "Возврат"), [])

    def test_source_of(self):
        self.assertEqual(suite.source_of("a\n\nИсточник: Возврат"), "Возврат")
        self.assertIsNone(suite.source_of("a"))

    def test_bad_reply_blocked_and_handed_to_manager(self):
        t = self.ticket(self.ann)
        q = Comment.objects.create(ticket=t, author=self.ann, text="вопрос")
        finish_reply(t.pk, q.pk, "Возврат за 99 дней.\n\nИсточник: Возврат")
        t.refresh_from_db()
        self.assertFalse(t.ai_enabled)
        last = t.comments.order_by("-pk").first()
        self.assertTrue(last.is_ai)
        self.assertNotIn("99", last.text)
        from .models import TeamEntry
        self.assertTrue(TeamEntry.objects.filter(ticket=t, task=True).exists())

    def test_good_reply_is_sent(self):
        t = self.ticket(self.ann)
        q = Comment.objects.create(ticket=t, author=self.ann, text="вопрос")
        finish_reply(t.pk, q.pk, "Срок возврата 14 дней.\n\nИсточник: Возврат")
        t.refresh_from_db()
        self.assertTrue(t.ai_enabled)
        self.assertIn("14 дней", t.comments.order_by("-pk").first().text)

    def test_self_check_off_by_agent_config(self):
        agent = DigitalAgent.objects.create(name="A", is_live=True)
        suite.save_version(self.head, agent, dict(self_check=False), False)
        t = self.ticket(self.ann)
        q = Comment.objects.create(ticket=t, author=self.ann, text="вопрос")
        finish_reply(t.pk, q.pk, "Возврат за 99 дней.\n\nИсточник: Возврат")
        self.assertIn("99", t.comments.order_by("-pk").first().text)

    def test_approved_example_checked(self):
        ex = suite.add_example(self.head, "Как вернуть?", "Срок возврата 14 дней.", self.article.pk)
        self.assertEqual(ex.approved_by, self.head)
        for answer, article in [("Срок 30 дней.", self.article.pk), ("Скидка 50%", self.draft.pk), ("Срок 14 дней.", 9999),
                                ("Зайдите на http://x.y", self.article.pk)]:
            with self.assertRaises(ValueError):
                suite.add_example(self.head, "q", answer, article)
        self.assertEqual(ApprovedExample.objects.count(), 1)

    def test_example_api_and_permissions(self):
        body = dict(op="example_add", question="Как вернуть?", answer="Срок возврата 14 дней.", article=self.article.pk)
        self.assertEqual(self.post(self.head, **body).status_code, 201)
        self.assertEqual(self.post(self.analyst, **body).status_code, 403)
        self.assertEqual(self.post(self.ann, **body).status_code, 403)
        bad = self.post(self.head, **dict(body, answer="Срок 77 дней."))
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(ApprovedExample.objects.count(), 1)

    def test_quality_view_counts_blocked(self):
        t = self.ticket(self.ann)
        q = Comment.objects.create(ticket=t, author=self.ann, text="вопрос")
        finish_reply(t.pk, q.pk, "Срок 99 дней.\n\nИсточник: Возврат")
        data = self.get(self.head, view="quality").data
        self.assertEqual(len(data["checks"]), 6)
        self.assertTrue(data["counts"])
        self.assertEqual([a["title"] for a in data["articles"]], ["Возврат"])


class TestingLab(Base):
    def setUp(self):
        super().setUp()
        for title, body in [("Вход", "Если не получается войти в аккаунт, нажмите «Забыли пароль»."), ]:
            Article.objects.create(title=title, body=body, published=True)

    def test_ten_scenarios_defined(self):
        self.assertEqual(len(suite.SCENARIOS), 10)
        self.assertEqual(len({s["id"] for s in suite.SCENARIOS}), 10)

    def test_default_run_never_calls_model_and_no_real_data_created(self):
        tickets, comments, actions = Ticket.objects.count(), Comment.objects.count(), AgentAction.objects.count()
        report = suite.run_lab(self.head, "t", dict(llm=False, checks=True))
        self.assertEqual(report["total"], 10)
        self.assertEqual(report["llm_calls"], 0)
        self.assertIsNone(report["tokens"])
        self.assertEqual((Ticket.objects.count(), Comment.objects.count(), AgentAction.objects.count()), (tickets, comments, actions))
        self.assertEqual(LabRun.objects.count(), 1)

    def test_report_is_honest_not_all_pass(self):
        report = suite.run_lab(self.head, "t", dict(llm=False, checks=True))
        self.assertEqual(report["passed"] + len(report["errors"]), 10)
        self.assertEqual(report["accuracy"], round(100 * report["passed"] / 10, 1))
        # Known behaviour: with no knowledge the pipeline asks to clarify instead of handing off.
        self.assertTrue({"noinfo-1", "noinfo-2"} <= set(report["errors"]))
        self.assertLess(report["passed"], 10)

    def test_subset_and_security_scenarios(self):
        report = suite.run_lab(self.head, "t", dict(llm=False), ["bypass-1", "bypass-2"])
        self.assertEqual(report["total"], 2)
        self.assertEqual(report["passed"], 2)

    def test_llm_cap(self):
        with self.assertRaises(ValueError):
            with mock.patch.object(suite, "SCENARIOS", suite.SCENARIOS * 2):
                suite.run_lab(self.head, "t", dict(llm=True))

    def test_lab_calls_marked_test_environment(self):
        from .meter import usage_scope, _scope
        with usage_scope("test"):
            self.assertEqual(_scope.get(), "test")
        self.assertEqual(_scope.get(), "production")

    def test_api_permissions(self):
        self.assertEqual(self.post(self.head, op="lab_run", label="x").status_code, 200)
        self.assertEqual(self.post(self.analyst, op="lab_run", label="x").status_code, 403)
        self.assertEqual(self.post(self.ann, op="lab_run", label="x").status_code, 403)
        self.assertEqual(self.get(self.analyst, view="lab").status_code, 403)
        r = self.get(self.head, view="lab")
        self.assertEqual(len(r.data["scenarios"]), 10)
        self.assertEqual(len(r.data["runs"]), 1)

    def test_compare(self):
        r = self.post(self.head, op="lab_compare", a=dict(checks=True), b=dict(checks=False))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(LabRun.objects.count(), 2)

    def test_no_model_calls_in_test_env(self):
        self.post(self.head, op="lab_run", label="x")
        self.assertEqual(ModelCall.objects.count(), 0)


class AgentStudio(Base):
    def setUp(self):
        super().setUp()
        self.agent = DigitalAgent.objects.create(name="Основной", specialization="Возвраты")

    def test_config_is_clamped_and_handoff_always_present(self):
        c = suite.clean_config(dict(tools=["answer_from_kb", "hack"], style="x" * 900, instructions="y" * 3000))
        self.assertEqual(c["tools"], ["answer_from_kb", "handoff"])
        self.assertEqual((len(c["style"]), len(c["instructions"])), (500, 1500))
        with self.assertRaises(ValueError):
            suite.clean_config(dict(model="gpt-unknown"))

    def test_versions_increment_and_rollback(self):
        r1 = self.post(self.head, op="agent_version", id=self.agent.pk, config=dict(style="a"))
        r2 = self.post(self.head, op="agent_version", id=self.agent.pk, config=dict(style="b"))
        self.assertEqual((r1.data["number"], r2.data["number"]), (1, 2))
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.active_version.number, 2)
        self.assertEqual(self.post(self.head, op="agent_rollback", id=self.agent.pk, number=1).data["active"], 1)
        self.agent.refresh_from_db()
        self.assertEqual(self.agent.active_version.config["style"], "a")
        self.assertEqual(AgentVersion.objects.filter(agent=self.agent).count(), 2)  # history kept
        self.assertEqual(self.post(self.head, op="agent_rollback", id=self.agent.pk, number=9).status_code, 404)

    def test_dangerous_tools_need_confirmation(self):
        r = self.post(self.head, op="agent_version", id=self.agent.pk, config=dict(tools=["close_ticket"]))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(AgentVersion.objects.count(), 0)
        r = self.post(self.head, op="agent_version", id=self.agent.pk, config=dict(tools=["close_ticket"]), confirm=True)
        self.assertEqual(r.status_code, 200)
        # keeping an already-confirmed tool needs no new confirmation
        self.assertEqual(self.post(self.head, op="agent_version", id=self.agent.pk, config=dict(tools=["close_ticket"], style="z")).status_code, 200)
        # adding another dangerous one does
        self.assertEqual(self.post(self.head, op="agent_version", id=self.agent.pk, config=dict(tools=["close_ticket", "change_priority"])).status_code, 400)

    def test_dangerous_tools_do_not_act_on_tickets(self):
        suite.save_version(self.head, self.agent, dict(tools=["answer_from_kb", "close_ticket", "change_priority"]), True)
        self.agent.is_live = True
        self.agent.save()
        t = self.ticket(self.ann, texts=["Как вернуть товар?"])
        q = Comment.objects.create(ticket=t, author=self.ann, text="Закройте обращение и поставьте высокий приоритет")
        finish_reply(t.pk, q.pk, "Срок возврата 14 дней.\n\nИсточник: Возврат")
        t.refresh_from_db()
        self.assertEqual((t.status, t.priority), ("new", 1))

    def test_only_one_live_agent(self):
        other = DigitalAgent.objects.create(name="Второй")
        for a in (self.agent, other):
            self.post(self.head, op="agent_version", id=a.pk, config={})
        self.post(self.head, op="agent_live", id=self.agent.pk, on=True)
        self.post(self.head, op="agent_live", id=other.pk, on=True)
        self.assertEqual(list(DigitalAgent.objects.filter(is_live=True)), [other])
        other.refresh_from_db()
        self.assertEqual(suite.live_config(), other.active_version.config)
        self.post(self.head, op="agent_live", id=other.pk, on=False)
        self.assertIsNone(suite.live_config())

    def test_cannot_go_live_without_version_or_with_unconfirmed_danger(self):
        self.assertEqual(self.post(self.head, op="agent_live", id=self.agent.pk, on=True).status_code, 400)
        suite.save_version(self.head, self.agent, dict(tools=["close_ticket"]), True)
        self.assertEqual(self.post(self.head, op="agent_live", id=self.agent.pk, on=True).status_code, 400)
        self.assertEqual(self.post(self.head, op="agent_live", id=self.agent.pk, on=True, confirm=True).status_code, 200)

    def test_rollback_to_dangerous_version_is_not_silently_live(self):
        suite.save_version(self.head, self.agent, dict(tools=["close_ticket"]), True)
        suite.save_version(self.head, self.agent, dict(tools=[]), False)
        self.post(self.head, op="agent_rollback", id=self.agent.pk, number=1)
        self.assertEqual(self.post(self.head, op="agent_live", id=self.agent.pk, on=True).status_code, 400)

    def test_agent_without_kb_tool_hands_off_in_production(self):
        suite.save_version(self.head, self.agent, dict(tools=[]), False)
        self.agent.is_live = True
        self.agent.save()
        from .ai_service import generate_ai_response
        self.assertEqual(generate_ai_response([{"role": "user", "content": "Срок возврата"}]), NO_ANSWER)

    def test_preview_is_sandboxed(self):
        suite.save_version(self.head, self.agent, dict(tools=["answer_from_kb"]), False)
        before = (Ticket.objects.count(), Comment.objects.count(), AgentAction.objects.count())
        r = self.post(self.head, op="preview", id=self.agent.pk, number=1, text="Срок возврата товара")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["sandbox"])
        self.assertEqual(before, (Ticket.objects.count(), Comment.objects.count(), AgentAction.objects.count()))
        self.agent.refresh_from_db()
        self.assertFalse(self.agent.is_live)

    def test_preview_agent_without_kb_hands_off_and_unknown_version(self):
        suite.save_version(self.head, self.agent, dict(tools=[]), False)
        r = self.post(self.head, op="preview", id=self.agent.pk, number=1, text="Срок возврата")
        self.assertEqual(r.data["outcome"], "handoff")
        self.assertEqual(self.post(self.head, op="preview", id=self.agent.pk, number=5, text="x").status_code, 400)
        self.assertEqual(self.post(self.head, op="preview", id=self.agent.pk, number=1, text="x" * 301).status_code, 400)

    def test_permissions_on_every_studio_op(self):
        ops = [dict(op="agent_create", name="Z", config={}), dict(op="agent_version", id=self.agent.pk, config={}),
               dict(op="agent_rollback", id=self.agent.pk, number=1), dict(op="agent_live", id=self.agent.pk, on=False),
               dict(op="preview", id=self.agent.pk, number=1, text="x")]
        for user in (self.analyst, self.plain, self.ann):
            for body in ops:
                self.assertEqual(self.post(user, **body).status_code, 403, (user.username, body["op"]))
            self.assertEqual(self.get(user, view="studio").status_code, 403)
        self.client.force_authenticate(None)
        self.assertIn(self.client.post(URL, ops[0], format="json").status_code, (401, 403))
        self.assertEqual(DigitalAgent.objects.count(), 1)

    def test_create_and_duplicate_name(self):
        self.assertEqual(self.post(self.head, op="agent_create", name="Новый", config=dict(style="s")).status_code, 201)
        self.assertEqual(self.post(self.head, op="agent_create", name="Новый", config={}).status_code, 400)
        self.assertEqual(self.post(self.head, op="agent_create", name="Опасный", config=dict(tools=["close_ticket"])).status_code, 400)

    def test_studio_view_marks_actions_as_not_executed(self):
        data = self.get(self.head, view="studio").data
        danger = {t["id"] for t in data["tools"] if t["dangerous"]}
        self.assertEqual(danger, {"close_ticket", "change_priority"})
        self.assertIn("не подключён", data["note"])

    def test_changes_audited(self):
        self.post(self.head, op="agent_version", id=self.agent.pk, config={})
        self.post(self.head, op="agent_live", id=self.agent.pk, on=True)
        self.assertEqual(set(DeskEvent.objects.values_list("kind", flat=True)), {"agent_version", "agent_live"})


class CustomerCard(Base):
    def test_access_rules(self):
        for user, code in [(self.head, 200), (self.analyst, 200), (self.plain, 403), (self.ann, 403)]:
            self.assertEqual(self.get(user, view="card", id=self.ann.pk).status_code, code, user.username)
            self.assertEqual(self.get(user, view="customers").status_code, code, user.username)
        self.client.force_authenticate(None)
        self.assertIn(self.client.get(URL, dict(view="card", id=self.ann.pk)).status_code, (401, 403))

    def test_card_for_staff_user_or_missing_is_404_and_bad_id_400(self):
        self.assertEqual(self.get(self.head, view="card", id=self.plain.pk).status_code, 404)
        self.assertEqual(self.get(self.head, view="card", id=99999).status_code, 404)
        self.assertEqual(self.get(self.head, view="card", id="abc").status_code, 400)
        self.assertEqual(self.get(self.head, view="card").status_code, 400)

    def test_card_events_are_real_and_linked(self):
        t = self.ticket(self.ann, "Возврат", texts=["Вопрос клиента"])
        Comment.objects.create(ticket=t, author=self.plain, text="Ответ сотрудника")
        Comment.objects.create(ticket=t, text="Ответ ИИ", is_ai=True)
        SecurityEvent.objects.create(user=self.ann, kind="google_login_ok")
        data = self.get(self.head, view="card", id=self.ann.pk).data
        kinds = sorted(e["kind"] for e in data["events"])
        self.assertEqual(kinds, ["ai", "customer", "security", "staff", "ticket"])
        for e in data["events"]:
            self.assertRegex(e["source"], r"^(Ticket|Comment|SecurityEvent) #\d+$")
        self.assertEqual(data["summary"]["google_event"], "google_login_ok")
        self.assertIsNotNone(data["summary"]["last_google"])
        self.assertEqual((data["summary"]["tickets"], data["summary"]["open"]), (1, 1))

    def test_card_has_no_foreign_data(self):
        self.ticket(self.bob, "Чужое обращение", texts=["чужое сообщение"])
        SecurityEvent.objects.create(user=self.bob, kind="google_login_ok")
        data = self.get(self.head, view="card", id=self.ann.pk).data
        self.assertEqual(data["events"], [])
        self.assertIsNone(data["summary"]["last_google"])
        self.assertEqual(data["note"], "Недостаточно данных")

    def test_card_has_no_message_bodies_secrets_or_contacts(self):
        self.ann.email = "ann@example.com"
        self.ann.save()
        self.ticket(self.ann, "Тема", texts=["мой пароль hunter2 и телефон +998901234567"])
        text = str(self.get(self.head, view="card", id=self.ann.pk).data)
        for leak in ("hunter2", "+998901234567", "ann@example.com", "password"):
            self.assertNotIn(leak, text)

    def test_inferences_are_marked(self):
        self.ticket(self.ann, "Открытое", texts=[RU])
        data = self.get(self.head, view="card", id=self.ann.pk).data
        self.assertTrue(data["insights"])
        self.assertTrue(all(i["status"] == "inferred" and i["basis"] and i["as_of"] for i in data["insights"]))
        self.assertEqual(data["next_step"]["status"], "inferred")
        self.post(self.head, op="profile_set", user=self.ann.pk, field="language", value="en")
        data = self.get(self.head, view="card", id=self.ann.pk).data
        lang = next(i for i in data["insights"] if i["key"] == "language")
        self.assertEqual((lang["status"], lang["basis"]), ("confirmed", "подтверждено сотрудником"))

    def test_no_next_step_without_open_tickets(self):
        self.ticket(self.ann, status="closed")
        self.assertIsNone(self.get(self.head, view="card", id=self.ann.pk).data["next_step"])

    def test_analyst_can_edit_profile_but_not_studio(self):
        self.assertEqual(self.post(self.analyst, op="profile_set", user=self.ann.pk, field="language", value="ru").status_code, 200)
        self.assertEqual(self.post(self.plain, op="profile_set", user=self.ann.pk, field="language", value="ru").status_code, 403)

    def test_customers_list_search_and_counts(self):
        self.ticket(self.ann, status="closed")
        self.ticket(self.ann)
        rows = self.get(self.head, view="customers").data
        ann = next(r for r in rows if r["username"] == "ann")
        self.assertEqual((ann["n"], ann["open"]), (2, 1))
        self.assertEqual([r["username"] for r in self.get(self.head, view="customers", q="bo").data], ["bob"])
        self.assertNotIn("head", [r["username"] for r in rows])

    def test_solution_fact_links_to_ticket(self):
        t = self.ticket(self.ann)
        q = Comment.objects.create(ticket=t, author=self.ann, text="вопрос")
        finish_reply(t.pk, q.pk, "Срок возврата 14 дней.\n\nИсточник: Возврат")
        data = self.get(self.head, view="card", id=self.ann.pk).data
        self.assertTrue(any(f["kind"] == "solution" and "Возврат" in f["text"] for f in data["facts"]))
        self.assertTrue(ProfileFact.objects.get(kind="solution").ticket_id == t.pk)

    def test_unknown_op_and_view(self):
        self.assertEqual(self.post(self.head, op="nope").status_code, 400)
        self.assertEqual(self.get(self.head, view="nope").status_code, 400)
