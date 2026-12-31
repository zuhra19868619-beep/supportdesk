import json
from datetime import timedelta
from unittest.mock import patch
import requests
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase
from users.models import User
from .meter import invoke, usage_scope, read_usage
from .models import ModelCall, Policy, Operator
from .usage import estimate, FREE_NEURONS_DAY

URL = "https://api.cloudflare.com/client/v4/accounts/ACC/ai/run/@cf/google/gemma-4-26b-a4b-it"
MODEL = "@cf/google/gemma-4-26b-a4b-it"


def reply(body, status=200, ray="ray-1"):
    r = requests.Response()
    r.status_code = status
    r.headers["cf-ray"] = ray
    r._content = json.dumps(body).encode()
    return r


def good(i=1000, o=200, **extra):
    return {"success": True, "result": {"usage": {"prompt_tokens": i, "completion_tokens": o, "total_tokens": i + o}, "response": "x"}, **extra}


class Ledger(APITestCase):
    def setUp(self):
        cache.clear()
        Policy.objects.create(pk=1)

    def test_records_provider_usage_without_texts(self):
        with patch("tickets.meter.requests.post", return_value=reply(good())):
            invoke("answer", URL, json={"messages": [{"role": "user", "content": "SECRET-TEXT"}]}, headers={"Authorization": "Bearer SECRET-TOKEN"})
        row = ModelCall.objects.get()
        self.assertEqual((row.provider, row.model, row.request_id), ("cloudflare-workers-ai", MODEL, "ray-1"))
        self.assertEqual((row.input_tokens, row.output_tokens, row.tokens), (1000, 200, 1200))
        self.assertEqual((row.status, row.http_status, row.environment), ("ok", 200, "production"))
        dump = json.dumps(list(ModelCall.objects.values()), default=str)
        self.assertNotIn("SECRET", dump)

    def test_missing_usage_is_null_not_zero(self):
        with patch("tickets.meter.requests.post", return_value=reply({"success": True, "result": {"response": "x"}})):
            invoke("answer", URL, json={})
        row = ModelCall.objects.get()
        self.assertIsNone(row.tokens)
        self.assertIsNone(row.input_tokens)
        self.assertEqual(read_usage({"result": {"usage": {"total_tokens": True}}}), (None, None, None))

    def test_limit_and_error_statuses(self):
        with patch("tickets.meter.requests.post", return_value=reply({"success": False}, 429, "ray-429")):
            with self.assertRaises(requests.HTTPError):
                invoke("answer", URL, json={})
        with patch("tickets.meter.requests.post", return_value=reply({"success": False}, 500, "ray-500")):
            with self.assertRaises(requests.HTTPError):
                invoke("answer", URL, json={})
        with patch("tickets.meter.requests.post", side_effect=requests.ConnectTimeout()):
            with self.assertRaises(requests.ConnectTimeout):
                invoke("answer", URL, json={})
        self.assertEqual(list(ModelCall.objects.order_by("pk").values_list("status", "http_status", "ok")),
                         [("limit", 429, False), ("error", 500, False), ("error", None, False)])

    def test_replayed_request_id_is_counted_once(self):
        with patch("tickets.meter.requests.post", return_value=reply(good(), ray="same")):
            invoke("answer", URL, json={})
            invoke("answer", URL, json={})
        self.assertEqual(ModelCall.objects.count(), 1)

    def test_test_scope_is_separate(self):
        with patch("tickets.meter.requests.post", side_effect=[reply(good(), ray="a"), reply(good(50, 5), ray="b")]):
            invoke("answer", URL, json={})
            with usage_scope("test"):
                invoke("answer", URL, json={})
        self.assertEqual(list(ModelCall.objects.order_by("pk").values_list("environment", flat=True)), ["production", "test"])
        self.assertEqual(invoke.__module__, "tickets.meter")

    def test_cache_hit_is_not_provider_spend(self):
        with patch("tickets.meter.requests.post", return_value=reply(good(), ray="c")) as send:
            invoke("brief", URL, json={"q": 1})
            invoke("brief", URL, json={"q": 1})
        self.assertEqual(send.call_count, 1)
        self.assertEqual(ModelCall.objects.filter(cached=True).values_list("status", "provider", "tokens").get(), ("cached", "", None))

    def test_estimate_math(self):
        neurons, usd = estimate(MODEL, 1_000_000, 1_000_000)
        self.assertAlmostEqual(neurons, 9091 + 27273)
        self.assertAlmostEqual(usd, 0.4)
        self.assertIsNone(estimate("@cf/unknown/model", 1, 1))
        self.assertIsNone(estimate(MODEL, None, 5))


class Report(APITestCase):
    def setUp(self):
        cache.clear()
        self.head = User.objects.create_user(username="head", role="manager")
        self.analyst = User.objects.create_user(username="analyst", role="manager")
        Operator.objects.create(user=self.analyst, analytics=True)
        self.other = User.objects.create_user(username="other", role="manager")
        Operator.objects.create(user=self.other)
        self.client_user = User.objects.create_user(username="client")
        Policy.objects.create(pk=1, chief=self.head)
        now = timezone.now()
        make = lambda **k: ModelCall.objects.create(feature=k.pop("feature", "answer"), elapsed=100, ok=k.pop("ok", True), **k)
        make(provider="p", model=MODEL, request_id="1", input_tokens=1000, output_tokens=500, tokens=1500)
        make(provider="p", model=MODEL, request_id="2", input_tokens=2000, output_tokens=0, tokens=2000, feature="brief")
        make(provider="p", model=MODEL, request_id="3", ok=False, status="limit", http_status=429)
        make(provider="p", model=MODEL, request_id="4", input_tokens=999, output_tokens=1, tokens=1000, environment="test")
        old = make(provider="p", model=MODEL, request_id="5", input_tokens=10, output_tokens=10, tokens=20)
        ModelCall.objects.filter(pk=old.pk).update(created=now - timedelta(days=20))

    def get(self, user, query=""):
        self.client.force_authenticate(user)
        return self.client.get("/api/control/?view=tokens" + query)

    def test_access(self):
        self.assertEqual(self.get(self.head).status_code, 200)
        for user in (self.analyst, self.other, self.client_user):
            self.assertEqual(self.get(user).status_code, 403)
        self.client.force_authenticate(None)
        self.assertIn(self.client.get("/api/control/?view=tokens").status_code, (401, 403))

    def test_aggregates_and_unknown_values(self):
        data = self.get(self.head).data
        today = data["windows"]["today"]
        self.assertEqual((today["requests"], today["errors"], today["limit_errors"]), (3, 1, 1))
        self.assertEqual((today["input"], today["output"], today["total"]), (3000, 500, 3500))
        self.assertEqual(today["unknown_token_calls"], 1)
        self.assertEqual(data["windows"]["month"]["requests"], 4)
        expected = estimate(MODEL, 3000, 500)[0]
        self.assertAlmostEqual(today["neurons_est"], round(expected, 2), places=2)
        self.assertEqual(data["windows"]["today"]["unpriced_calls"], 1)
        self.assertTrue(data["quota"]["incomplete"])
        self.assertFalse(data["quota"]["provider_reports_balance"])
        self.assertAlmostEqual(data["quota"]["estimated_remaining_today"], FREE_NEURONS_DAY - round(expected, 2), places=2)
        self.assertEqual(data["test"]["requests"], 1)
        self.assertEqual(data["period"]["environment"], "production")
        self.assertNotIn("test", {c["environment"] for c in data["calls"]})
        self.assertEqual(len(data["daily"]), 1)

    def test_test_environment_and_no_data(self):
        data = self.get(self.head, "&env=test").data
        self.assertEqual([c["request_id"] for c in data["calls"]], ["4"])
        ModelCall.objects.all().delete()
        empty = self.get(self.head).data
        self.assertIsNone(empty["windows"]["today"]["total"])
        self.assertIsNone(empty["windows"]["today"]["neurons_est"])
        self.assertIsNone(empty["quota"]["estimated_remaining_today"])
        self.assertEqual(empty["calls"], [])

    def test_custom_period_validation(self):
        day = timezone.now().date().isoformat()
        self.assertEqual(self.get(self.head, f"&from={day}&to={day}").status_code, 200)
        self.assertEqual(self.get(self.head, f"&from={day}").status_code, 400)
        self.assertEqual(self.get(self.head, "&from=2020-01-01&to=2026-01-01").status_code, 400)
        self.assertEqual(self.get(self.head, "&env=bad").status_code, 400)

    def test_audit_not_writable_through_api(self):
        self.client.force_authenticate(self.head)
        self.assertEqual(self.client.post("/api/control/", {"op": "tokens"}, format="json").status_code, 400)
        self.assertEqual(self.client.delete("/api/control/?view=tokens").status_code, 405)
