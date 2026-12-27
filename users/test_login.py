from datetime import timedelta
from unittest.mock import patch

import requests
from django.db.models import F
from django.test import override_settings
from rest_framework.test import APITestCase

from tickets.models import Operator, Policy
from .models import SecurityEvent, StaffOTP, StaffSecurity, User
from .staff_security import SUPER_MANAGER_OTP_EMAIL
from .testing import mail_env, otp_login, sent_code, start_otp

VERIFY = "/api/token/otp/verify/"
RESEND = "/api/token/otp/resend/"


def other(code):
    return "000000" if code != "000000" else "111111"


class StaffOtpTests(APITestCase):
    def setUp(self):
        self.owner_login = dict(username="lead", password="test-only-password")
        self.owner = User.objects.create_user(role="manager", **self.owner_login)
        Policy.objects.create(pk=1, chief=self.owner)
        self.staff_login = dict(username="anna", password="test-only-password-2")
        self.staff = User.objects.create_user(role="manager", email="anna@example.org", **self.staff_login)
        Operator.objects.create(user=self.staff)
        StaffSecurity.objects.create(user=self.staff, email="anna@example.org")

    def kinds(self):
        return list(SecurityEvent.objects.order_by("pk").values_list("kind", flat=True))

    def test_owner_code_goes_to_pinned_address_and_is_single_use(self):
        started, send = start_otp(self.client, **self.owner_login)
        self.assertEqual(started.status_code, 200)
        self.assertEqual(started["Cache-Control"], "no-store")
        self.assertEqual(started.data["challenge"], "email_otp")
        self.assertEqual(started.data["expires_in"], 300)
        self.assertEqual(started.data["resend_in"], 60)
        self.assertNotIn("access", started.data)
        address, code = sent_code(send)
        self.assertEqual(address, SUPER_MANAGER_OTP_EMAIL)
        self.assertNotIn(code, str(started.data))
        self.assertEqual(started.data["masked_email"], "Z•••@gmail.com")
        ok = self.client.post(VERIFY, {"attempt": started.data["attempt"], "code": code})
        self.assertEqual(ok.status_code, 200)
        self.assertIn("access", ok.data)
        again = self.client.post(VERIFY, {"attempt": started.data["attempt"], "code": code})
        self.assertEqual(again.status_code, 401)
        self.assertTrue(again.data["restart"])
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + ok.data["access"])
        me = self.client.get("/api/me/").data
        self.assertTrue(me["chief"])
        self.assertIsNone(me["email"])
        self.assertIn("staff_login_ok", self.kinds())

    def test_employee_code_goes_to_assigned_address_and_login_by_email(self):
        started, send = start_otp(self.client, "ANNA@example.org", self.staff_login["password"])
        self.assertEqual(started.status_code, 200)
        self.assertEqual(sent_code(send)[0], "anna@example.org")
        self.assertEqual(started.data["masked_email"], "a•••@example.org")
        self.assertIsNone(StaffSecurity.objects.get(user=self.staff).verified_at)
        StaffSecurity.objects.update(sent_at=F("sent_at") - timedelta(seconds=61))
        otp_login(self.client, **self.staff_login)
        self.assertIsNotNone(StaffSecurity.objects.get(user=self.staff).verified_at)

    def test_wrong_password_sends_nothing(self):
        response, send = start_otp(self.client, "lead", "wrong-password")
        self.assertEqual(response.status_code, 401)
        send.assert_not_called()
        self.assertEqual(self.kinds(), ["password_failed"])

    def test_employee_without_address_is_blocked(self):
        StaffSecurity.objects.filter(user=self.staff).update(email=None)
        response, send = start_otp(self.client, **self.staff_login)
        self.assertEqual(response.status_code, 403)
        send.assert_not_called()
        self.assertIn("email_required", self.kinds())

    def test_wrong_code_counts_down_then_locks_attempt(self):
        started, send = start_otp(self.client, **self.staff_login)
        code = sent_code(send)[1]
        wrong = {"attempt": started.data["attempt"], "code": other(code)}
        first = self.client.post(VERIFY, wrong)
        self.assertEqual(first.status_code, 400)
        self.assertIn("4", first.data["detail"])
        self.assertFalse(first.data["restart"])
        for _ in range(3):
            self.assertEqual(self.client.post(VERIFY, wrong).status_code, 400)
        last = self.client.post(VERIFY, wrong)
        self.assertEqual(last.status_code, 429)
        self.assertTrue(last.data["restart"])
        self.assertEqual(self.client.post(VERIFY, dict(wrong, code=code)).status_code, 401)
        self.assertIn("attempts_exhausted", self.kinds())

    def test_malformed_input_rejected(self):
        started, _ = start_otp(self.client, **self.staff_login)
        for code in ("12345", "1234567", "12a456", " 12345"):
            self.assertEqual(self.client.post(VERIFY, {"attempt": started.data["attempt"], "code": code}).status_code, 400)
        self.assertEqual(self.client.post(VERIFY, {"attempt": "not-a-uuid", "code": "123456"}).status_code, 400)
        unknown = self.client.post(VERIFY, {"attempt": "00000000-0000-4000-8000-000000000000", "code": "123456"})
        self.assertEqual(unknown.status_code, 401)

    def test_expired_code_and_resend_cooldown(self):
        started, send = start_otp(self.client, **self.staff_login)
        old_code = sent_code(send)[1]
        attempt = started.data["attempt"]
        with mail_env(), patch("users.otp.send_code") as resend:
            early = self.client.post(RESEND, {"attempt": attempt})
            self.assertEqual(early.status_code, 429)
            self.assertGreater(early.data["retry_after"], 0)
            self.assertIn("Retry-After", early)
            resend.assert_not_called()
            StaffOTP.objects.update(sent=F("sent") - timedelta(seconds=301))
            StaffSecurity.objects.update(sent_at=F("sent_at") - timedelta(seconds=301))
            expired = self.client.post(VERIFY, {"attempt": attempt, "code": old_code})
            self.assertEqual(expired.status_code, 400)
            self.assertFalse(expired.data["restart"])
            fresh = self.client.post(RESEND, {"attempt": attempt})
            self.assertEqual(fresh.status_code, 200)
            new_code = sent_code(resend)[1]
        self.assertEqual(fresh.data["attempt"], attempt)
        self.assertNotEqual(new_code, old_code)
        self.assertEqual(self.client.post(VERIFY, {"attempt": attempt, "code": old_code}).status_code, 400)
        self.assertEqual(self.client.post(VERIFY, {"attempt": attempt, "code": new_code}).status_code, 200)
        self.assertIn("code_expired", self.kinds())

    def test_login_during_cooldown_is_russian_and_sets_retry_after(self):
        start_otp(self.client, **self.staff_login)
        again, send = start_otp(self.client, **self.staff_login)
        self.assertEqual(again.status_code, 429)
        self.assertNotIn("Expected", again.data["detail"])
        self.assertTrue(again["Retry-After"].isdigit())
        send.assert_not_called()

    def test_new_login_replaces_previous_attempt(self):
        first, send = start_otp(self.client, **self.staff_login)
        code = sent_code(send)[1]
        StaffSecurity.objects.update(sent_at=F("sent_at") - timedelta(seconds=61))
        second, _ = start_otp(self.client, **self.staff_login)
        self.assertNotEqual(first.data["attempt"], second.data["attempt"])
        self.assertEqual(self.client.post(VERIFY, {"attempt": first.data["attempt"], "code": code}).status_code, 401)

    def test_delivery_failure_reports_503_and_kills_attempt(self):
        with mail_env(), patch("users.otp.send_code", side_effect=requests.RequestException("down")):
            response = self.client.post("/api/token/", self.staff_login)
        self.assertEqual(response.status_code, 503)
        self.assertTrue(StaffOTP.objects.get().used)
        self.assertIn("delivery_failed", self.kinds())

    def test_mail_not_configured(self):
        with patch("users.otp.send_code") as send:
            response = self.client.post("/api/token/", self.staff_login)
        self.assertEqual(response.status_code, 503)
        send.assert_not_called()

    def test_sessions_revoked_by_email_change_and_password_change(self):
        pair = otp_login(self.client, **self.staff_login)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + pair["access"])
        self.assertEqual(self.client.get("/api/me/").status_code, 200)
        self.client.force_authenticate(self.owner)
        changed = self.client.patch(f"/api/staff/security/{self.staff.pk}/", {"email": "anna.new@example.org"}, format="json")
        self.assertEqual(changed.status_code, 200)
        self.assertFalse(changed.data["email_verified"])
        self.client.force_authenticate(None)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + pair["access"])
        self.assertEqual(self.client.get("/api/me/").status_code, 401)
        self.client.credentials()
        self.assertEqual(self.client.post("/api/token/refresh/", {"refresh": pair["refresh"]}).status_code, 401)
        StaffSecurity.objects.update(sent_at=None)
        pair = otp_login(self.client, **self.staff_login)
        self.staff.set_password("another-test-only-pass")
        self.staff.save()
        self.assertEqual(self.client.post("/api/token/refresh/", {"refresh": pair["refresh"]}).status_code, 401)

    def test_plain_staff_tokens_rejected(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        legacy = RefreshToken.for_user(self.staff)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + str(legacy.access_token))
        self.assertEqual(self.client.get("/api/me/").status_code, 401)
        self.client.credentials()
        self.assertEqual(self.client.post("/api/token/refresh/", {"refresh": str(legacy)}).status_code, 401)

    def test_customer_login_unchanged(self):
        User.objects.create_user(username="client", password="client-test-pass")
        with patch("users.otp.send_code") as send:
            response = self.client.post("/api/token/", {"username": "client", "password": "client-test-pass"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        send.assert_not_called()

    def test_password_rate_limit(self):
        for _ in range(10):
            self.client.post("/api/token/", {"username": "lead", "password": "bad"})
        self.assertEqual(self.client.post("/api/token/", {"username": "lead", "password": "bad"}).status_code, 429)
        self.assertIn("password_limited", self.kinds())


class MailPayloadTests(APITestCase):
    def test_recipient_is_lowercase_for_resend(self):
        from types import SimpleNamespace
        from django.utils import timezone
        from .otp_mail import send_code
        request = SimpleNamespace(META={})
        user = SimpleNamespace(get_full_name=lambda: "Lead", username="lead")
        with mail_env(), patch("users.otp_mail.requests.post") as post:
            post.return_value.status_code = 200
            send_code(request, user, SUPER_MANAGER_OTP_EMAIL, "123456", timezone.now())
        self.assertEqual(post.call_args.kwargs["json"]["to"], [SUPER_MANAGER_OTP_EMAIL.lower()])


class StaffAdministrationTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="lead", role="manager")
        Policy.objects.create(pk=1, chief=self.owner)
        self.client.force_authenticate(self.owner)

    def create(self, **extra):
        data = dict(name="Анна", username="anna", email="Anna@Example.org", password="Test-only-1234-xx")
        data.update(extra)
        return self.client.post("/api/team/settings/", data, format="json")

    def test_create_employee_with_address(self):
        response = self.create()
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("password", response.data)
        user = User.objects.get(username="anna")
        self.assertEqual(user.staff_security.email, "anna@example.org")
        self.assertTrue(Operator.objects.filter(user=user).exists())
        event = SecurityEvent.objects.get(kind="staff_created")
        self.assertEqual((event.user_id, event.actor_id), (user.pk, self.owner.pk))

    def test_duplicate_and_owner_addresses_rejected(self):
        self.assertEqual(self.create().status_code, 201)
        self.assertEqual(self.create(username="anna2").status_code, 400)
        self.assertEqual(self.create(username="other", email="ANNA@example.org").status_code, 400)
        for alias in ("zuhra19868619@gmail.com", "Zuhra.1986.8619+crm@googlemail.com"):
            self.assertEqual(self.create(username="x" + str(len(alias)), email=alias).status_code, 400)

    def test_weak_password_rejected(self):
        self.assertEqual(self.create(password="1234567890").status_code, 400)
        self.assertFalse(User.objects.filter(username="anna").exists())

    def test_directory_and_journal_owner_only(self):
        self.create()
        anna = User.objects.get(username="anna")
        listing = self.client.get("/api/staff/security/").data
        self.assertEqual([row["username"] for row in listing["results"]], ["anna"])
        self.assertEqual(self.client.get("/api/staff/security-events/").status_code, 200)
        owner_patch = self.client.patch(f"/api/staff/security/{self.owner.pk}/", {"email": "evil@example.org"}, format="json")
        self.assertEqual(owner_patch.status_code, 403)
        self.assertTrue(SecurityEvent.objects.filter(kind="owner_email_change_rejected").exists())
        self.client.force_authenticate(anna)
        self.assertEqual(self.client.get("/api/staff/security/").status_code, 403)
        self.assertEqual(self.client.get("/api/staff/security-events/").status_code, 403)
        self.assertEqual(self.client.patch(f"/api/staff/security/{anna.pk}/", {"email": "me@example.org"}, format="json").status_code, 403)
        self.assertEqual(self.create(username="sneaky", email="sneaky@example.org").status_code, 403)

    def test_change_email_rejects_taken_address(self):
        self.create()
        self.create(username="boris", email="boris@example.org")
        anna = User.objects.get(username="anna")
        taken = self.client.patch(f"/api/staff/security/{anna.pk}/", {"email": "BORIS@example.org"}, format="json")
        self.assertEqual(taken.status_code, 400)
        self.assertEqual(StaffSecurity.objects.get(user=anna).email, "anna@example.org")


@override_settings(STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class AdminSiteTests(APITestCase):
    def test_managers_cannot_use_django_admin(self):
        User.objects.create_user(username="lead", password="test-only-password", role="manager", is_staff=True, is_superuser=True)
        response = self.client.post("/admin/login/", {"username": "lead", "password": "test-only-password"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
