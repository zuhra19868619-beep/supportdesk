import time
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.test import override_settings
from rest_framework.test import APITestCase

from tickets.models import Operator, Policy
from .models import CustomerIdentity, SecurityEvent, StaffSecurity, User
from .staff_security import SUPER_MANAGER_OTP_EMAIL

CLIENT = "123456-test.apps.googleusercontent.com"
NONCE_URL = "/api/signin/google/nonce/"
LOGIN_URL = "/api/signin/google/"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeJwks:
    def get_signing_key_from_jwt(self, token):
        return SimpleNamespace(key=KEY.public_key())


def make_token(nonce, key=KEY, algorithm="RS256", **overrides):
    now = int(time.time())
    claims = dict(
        iss="https://accounts.google.com", aud=CLIENT, azp=CLIENT, sub="1001", email="Nova@Gmail.com",
        email_verified=True, nonce=nonce, iat=now, exp=now + 600,
    )
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": "test"})


class GoogleSignInTests(APITestCase):
    def setUp(self):
        patcher = patch.dict("os.environ", {"GOOGLE_CLIENT_ID": CLIENT})
        patcher.start()
        self.addCleanup(patcher.stop)
        jwks = patch("users.google_auth.jwks_client", return_value=FakeJwks())
        jwks.start()
        self.addCleanup(jwks.stop)

    def nonce(self):
        response = self.client.get(NONCE_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        return response.data["nonce"]

    def sign_in(self, **overrides):
        nonce = overrides.pop("nonce", None) or self.nonce()
        key = overrides.pop("key", KEY)
        algorithm = overrides.pop("algorithm", "RS256")
        token = overrides.pop("credential", None) or make_token(nonce, key=key, algorithm=algorithm, **overrides)
        return self.client.post(LOGIN_URL, {"credential": token}, format="json")

    def kinds(self):
        return list(SecurityEvent.objects.order_by("pk").values_list("kind", flat=True))

    def assert_refused(self, response, status=400):
        self.assertEqual(response.status_code, status, response.content)
        self.assertNotIn("access", response.data)
        self.assertNotIn("refresh", response.data)

    # --- success paths ---------------------------------------------------
    def test_registration_creates_plain_customer_and_returns_working_jwt(self):
        response = self.sign_in()
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertTrue(response.data["created"])
        user = User.objects.get(email="nova@gmail.com")
        self.assertEqual((user.role, user.is_staff, user.is_superuser, user.is_active), ("user", False, False, True))
        self.assertEqual(CustomerIdentity.objects.get(user=user).subject, "1001")
        me = self.client.get("/api/me/", HTTP_AUTHORIZATION="Bearer " + response.data["access"])
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data["role"], "user")
        self.assertFalse(me.data["chief"])
        self.assertEqual(self.kinds(), ["google_register_ok"])

    def test_repeat_login_reuses_account_and_refresh_works(self):
        first = self.sign_in()
        second = self.sign_in()
        self.assertEqual(second.status_code, 200)
        self.assertFalse(second.data["created"])
        self.assertEqual(User.objects.count(), 1)
        refreshed = self.client.post("/api/token/refresh/", {"refresh": second.data["refresh"]}, format="json")
        self.assertEqual(refreshed.status_code, 200, refreshed.content)
        self.assertEqual(self.kinds(), ["google_register_ok", "google_login_ok"])

    def test_returning_user_is_matched_by_subject_even_if_google_email_changed(self):
        self.sign_in()
        response = self.sign_in(email="renamed@gmail.com")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(User.objects.get().email, "nova@gmail.com")

    def test_options_exposes_only_public_client_id(self):
        data = self.client.get("/api/signin/options/").json()
        self.assertTrue(data["google"])
        self.assertEqual(data["google_client_id"], CLIENT)
        with patch.dict("os.environ", {"GOOGLE_CLIENT_ID": ""}):
            data = self.client.get("/api/signin/options/").json()
        self.assertFalse(data["google"])
        self.assertEqual(data["google_client_id"], "")

    # --- token verification ---------------------------------------------
    def test_forged_signature_is_rejected(self):
        self.assert_refused(self.sign_in(key=OTHER_KEY))
        self.assertEqual(User.objects.count(), 0)

    def test_expired_token_is_rejected(self):
        past = int(time.time()) - 3600
        self.assert_refused(self.sign_in(iat=past - 600, exp=past))

    def test_wrong_issuer_audience_and_authorized_party_are_rejected(self):
        self.assert_refused(self.sign_in(iss="https://evil.example"))
        self.assert_refused(self.sign_in(aud="someone-else.apps.googleusercontent.com"))
        self.assert_refused(self.sign_in(azp="someone-else.apps.googleusercontent.com"))
        self.assertEqual(User.objects.count(), 0)

    def test_both_google_issuer_spellings_are_accepted(self):
        self.assertEqual(self.sign_in(iss="accounts.google.com").status_code, 201)

    def test_unsigned_and_hmac_confusion_tokens_are_rejected(self):
        nonce = self.nonce()
        now = int(time.time())
        claims = dict(iss="https://accounts.google.com", aud=CLIENT, sub="9", email="x@gmail.com",
                      email_verified=True, nonce=nonce, iat=now, exp=now + 600)
        self.assert_refused(self.sign_in(nonce=nonce, credential=jwt.encode(claims, None, algorithm="none")))
        self.assert_refused(self.sign_in(nonce=nonce, credential=jwt.encode(claims, "secret" * 8, algorithm="HS256")))
        self.assertEqual(User.objects.count(), 0)

    def test_unverified_email_is_rejected(self):
        for flag in (False, None, "false"):
            self.assert_refused(self.sign_in(email_verified=flag), 403)
        self.assertEqual(User.objects.count(), 0)

    def test_missing_required_claims_are_rejected(self):
        for claim in ("exp", "iat", "sub", "aud", "iss"):
            self.assert_refused(self.sign_in(**{claim: None}))
        self.assert_refused(self.sign_in(email=None), 403)

    def test_garbage_and_oversized_credentials_are_rejected(self):
        for credential in ("", "not-a-jwt", "a.b.c", "x" * 5000, None, 5, ["x"]):
            response = self.client.post(LOGIN_URL, {"credential": credential}, format="json")
            self.assert_refused(response)
        self.assert_refused(self.client.post(LOGIN_URL, ["x"], format="json"))
        self.assert_refused(self.client.post(LOGIN_URL, {}, format="json"))

    # --- nonce / replay ---------------------------------------------------
    def test_nonce_is_single_use(self):
        nonce = self.nonce()
        token = make_token(nonce)
        self.assertEqual(self.client.post(LOGIN_URL, {"credential": token}, format="json").status_code, 201)
        replay = self.client.post(LOGIN_URL, {"credential": token}, format="json")
        self.assert_refused(replay)
        self.assertEqual(replay.data["code"], "google_nonce")

    def test_wrong_missing_or_foreign_session_nonce_is_rejected(self):
        self.nonce()
        for nonce in ("guessed", None):
            response = self.sign_in(nonce="unused" if nonce else None, **({} if nonce else {"credential": make_token(None)}))
            self.assert_refused(response)
        stolen = make_token(self.nonce())
        attacker = self.client_class()  # another browser, no session
        self.assert_refused(attacker.post(LOGIN_URL, {"credential": stolen}, format="json"))
        self.assertEqual(User.objects.count(), 0)

    def test_failed_attempt_does_not_burn_a_valid_nonce(self):
        nonce = self.nonce()
        self.assert_refused(self.sign_in(nonce=nonce, key=OTHER_KEY))
        self.assertEqual(self.sign_in(nonce=nonce).status_code, 201)

    # --- account takeover ------------------------------------------------
    def test_google_never_links_to_existing_password_account_with_same_email(self):
        victim = User.objects.create_user(username="victim", password="correct-horse-1", email="nova@gmail.com", role="user")
        response = self.sign_in()
        self.assert_refused(response, 409)
        self.assertEqual(response.data["code"], "email_exists")
        self.assertFalse(CustomerIdentity.objects.exists())
        self.assertEqual(User.objects.count(), 1)
        victim.refresh_from_db()
        self.assertTrue(victim.check_password("correct-horse-1"))
        self.assertIn("google_email_exists", self.kinds())

    def test_email_match_is_case_insensitive_and_covers_usernames(self):
        User.objects.create_user(username="NOVA@gmail.com", password="correct-horse-1", role="user")
        self.assert_refused(self.sign_in(), 409)

    def test_staff_addresses_cannot_be_claimed_through_google(self):
        manager = User.objects.create_user(username="anna", password="correct-horse-1", role="manager")
        StaffSecurity.objects.create(user=manager, email="anna@gmail.com")
        self.assert_refused(self.sign_in(email="Anna@Gmail.com", sub="2"), 409)
        self.assert_refused(self.sign_in(email=SUPER_MANAGER_OTP_EMAIL.upper(), sub="3"), 409)
        self.assertEqual(User.objects.count(), 1)

    def test_identity_linked_to_staff_or_inactive_account_cannot_sign_in(self):
        manager = User.objects.create_user(username="boss", password="correct-horse-1", role="manager")
        CustomerIdentity.objects.create(user=manager, provider="google", subject="77")
        denied = self.sign_in(sub="77")
        self.assert_refused(denied, 403)
        self.assertEqual(denied.data["code"], "google_denied")
        customer = User.objects.create_user(username="gone", password="correct-horse-1", role="user", is_active=False)
        CustomerIdentity.objects.create(user=customer, provider="google", subject="78")
        self.assert_refused(self.sign_in(sub="78"), 403)

    def test_same_google_subject_cannot_be_registered_twice(self):
        self.sign_in()
        self.sign_in(email="other@gmail.com")
        self.assertEqual(CustomerIdentity.objects.filter(subject="1001").count(), 1)

    # --- privileges / existing auth -------------------------------------
    def test_new_google_user_has_no_staff_or_admin_access(self):
        access = self.sign_in().data["access"]
        header = {"HTTP_AUTHORIZATION": "Bearer " + access}
        self.assertEqual(self.client.get("/api/staff/security/", **header).status_code, 403)
        self.assertEqual(self.client.get("/api/staff/security-events/", **header).status_code, 403)

    def test_password_login_for_customers_and_manager_otp_are_unchanged(self):
        User.objects.create_user(username="plain", password="correct-horse-1", email="plain@example.org", role="user")
        plain = self.client.post("/api/token/", {"username": "plain", "password": "correct-horse-1"}, format="json")
        self.assertEqual(plain.status_code, 200)
        self.assertIn("access", plain.data)
        owner = User.objects.create_user(username="lead", password="correct-horse-2", role="manager")
        Policy.objects.create(pk=1, chief=owner)
        manager = self.client.post("/api/token/", {"username": "lead", "password": "correct-horse-2"}, format="json")
        self.assertNotIn("access", manager.data)
        self.assertNotIn("refresh", manager.data)

    def test_registration_endpoint_still_creates_plain_customers(self):
        response = self.client.post("/api/register/", {"username": "fresh", "email": "fresh@example.org", "password": "correct-horse-3"}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(User.objects.get(username="fresh").role, "user")

    def test_old_redirect_flow_for_google_is_gone(self):
        self.assertEqual(self.client.get("/api/signin/google/start/").status_code, 404)
        self.assertEqual(self.client.get("/api/signin/google/callback/?code=x&state=y").status_code, 404)

    # --- configuration / abuse ------------------------------------------
    def test_not_configured_returns_503_and_no_tokens(self):
        with patch.dict("os.environ", {"GOOGLE_CLIENT_ID": ""}):
            self.assertEqual(self.client.get(NONCE_URL).status_code, 503)
            response = self.client.post(LOGIN_URL, {"credential": "x"}, format="json")
        self.assert_refused(response, 503)

    def test_google_outage_is_reported_without_creating_accounts(self):
        class Down:
            def get_signing_key_from_jwt(self, token):
                raise jwt.PyJWKClientConnectionError("offline")
        with patch("users.google_auth.jwks_client", return_value=Down()):
            response = self.sign_in()
        self.assert_refused(response, 503)
        self.assertEqual(User.objects.count(), 0)

    def test_login_attempts_are_rate_limited_and_logged(self):
        statuses = [self.client.post(LOGIN_URL, {"credential": "bad"}, format="json").status_code for _ in range(32)]
        self.assertEqual(statuses[:30], [400] * 30)
        self.assertEqual(statuses[30:], [429, 429])
        self.assertIn("google_limited", self.kinds())

    def test_wrong_methods_are_rejected(self):
        self.assertEqual(self.client.get(LOGIN_URL).status_code, 405)
        self.assertEqual(self.client.post(NONCE_URL).status_code, 405)

    def test_responses_and_journal_never_contain_the_credential(self):
        nonce = self.nonce()
        token = make_token(nonce, key=OTHER_KEY)
        response = self.client.post(LOGIN_URL, {"credential": token}, format="json")
        self.assertNotIn(token, response.content.decode())
        for event in SecurityEvent.objects.all():
            self.assertNotIn(token, repr(vars(event)))
