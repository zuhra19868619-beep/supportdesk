"""Google Identity Services sign-in (OpenID Connect ID token verification).

Flow: the browser asks GET /api/signin/google/nonce/, hands the nonce to Google Identity
Services, and posts the returned ID token ("credential") to POST /api/signin/google/.
Everything that matters is decided here on the server: signature (Google JWKS), exp/iat,
issuer, audience, nonce (single use, bound to the browser session) and verified e-mail.
Only customer accounts (role "user") can ever be signed in or created through Google.
"""
import os
import secrets

import jwt
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import Throttled
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import CustomerIdentity, StaffSecurity, User
from .otp import tokens
from .staff_security import SUPER_MANAGER_OTP_EMAIL, audit, client_ip, rate

PROVIDER = "google"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
MAX_TOKEN_LENGTH = 4096
NONCE_LIMIT = 5
NONCE_KEY = "google_nonces"
GENERIC = "Не удалось подтвердить вход через Google."

_jwks = None


class Refused(Exception):
    def __init__(self, event, detail, status=400, code="google_failed"):
        self.event, self.detail, self.status, self.code = event, detail, status, code


def client_id():
    return (os.getenv("GOOGLE_CLIENT_ID") or "").strip()


def jwks_client():
    global _jwks
    if _jwks is None:
        _jwks = jwt.PyJWKClient(JWKS_URL, cache_keys=True, lifespan=3600, timeout=10)
    return _jwks


def verified_claims(credential, nonces):
    """Return validated claims or raise Refused. `nonces` is the session list (mutated)."""
    audience = client_id()
    if not isinstance(credential, str) or not credential or len(credential) > MAX_TOKEN_LENGTH:
        raise Refused("google_failed", GENERIC)
    try:
        if jwt.get_unverified_header(credential).get("alg") != "RS256":
            raise Refused("google_failed", GENERIC)
        key = jwks_client().get_signing_key_from_jwt(credential)
        claims = jwt.decode(
            credential, key.key, algorithms=["RS256"], audience=audience, leeway=10,
            options={"require": ["exp", "iat", "iss", "aud", "sub"], "strict_aud": True},
        )
    except jwt.ExpiredSignatureError:
        raise Refused("google_failed", "Время входа истекло. Попробуйте ещё раз.")
    except jwt.PyJWKClientConnectionError:
        raise Refused("google_unavailable", "Google временно недоступен. Повторите позже.", 503, "google_unavailable")
    except (jwt.PyJWTError, ValueError, KeyError):
        raise Refused("google_failed", GENERIC)
    if claims["iss"] not in ISSUERS or claims.get("azp", audience) != audience:
        raise Refused("google_failed", GENERIC)
    if not isinstance(claims["sub"], str) or not claims["sub"] or len(claims["sub"]) > 255:
        raise Refused("google_failed", GENERIC)
    nonce = claims.get("nonce")
    matched = next((n for n in nonces if isinstance(nonce, str) and secrets.compare_digest(n, nonce)), None)
    if not matched:
        raise Refused("google_nonce", "Сессия входа устарела. Нажмите кнопку Google ещё раз.", 400, "google_nonce")
    nonces.remove(matched)
    if claims.get("email_verified") not in (True, "true") or not isinstance(claims.get("email"), str) or not claims["email"]:
        raise Refused("google_unverified", "Адрес электронной почты в аккаунте Google не подтверждён.", 403, "google_unverified")
    return claims


def email_taken(email):
    return (
        email == SUPER_MANAGER_OTP_EMAIL.lower()
        or User.objects.filter(email__iexact=email).exists()
        or User.objects.filter(username__iexact=email).exists()
        or StaffSecurity.objects.filter(email__iexact=email).exists()
    )


def account_for(claims):
    """Existing Google link, or a brand-new customer. Never links to a pre-existing account."""
    subject = claims["sub"]
    link = CustomerIdentity.objects.select_related("user").filter(provider=PROVIDER, subject=subject).first()
    if link:
        return link.user, False
    email = claims["email"].strip().lower()
    if len(email) > 254 or "@" not in email:
        raise Refused("google_failed", GENERIC)
    if email_taken(email):
        raise Refused(
            "google_email_exists",
            "Эта почта уже зарегистрирована. Войдите с паролем: аккаунты не объединяются автоматически.",
            409, "email_exists",
        )
    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username="Клиент_" + secrets.token_hex(8), password=secrets.token_urlsafe(48),
                email=email, role="user",
            )
            CustomerIdentity.objects.create(user=user, provider=PROVIDER, subject=subject)
    except IntegrityError:
        link = CustomerIdentity.objects.select_related("user").filter(provider=PROVIDER, subject=subject).first()
        if not link:
            raise Refused("google_failed", "Не удалось завершить регистрацию. Попробуйте ещё раз.")
        return link.user, False
    return user, True


class GoogleNonce(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        headers = {"Cache-Control": "no-store"}
        if not client_id():
            return Response({"detail": "Вход через Google не настроен."}, status=503, headers=headers)
        if not rate("google.nonce", client_ip(request) or "unknown", 300, 60, timezone.now()):
            raise Throttled(wait=300, detail="Слишком много попыток. Попробуйте позже.")
        nonces = list(request.session.get(NONCE_KEY, []))[-(NONCE_LIMIT - 1):]
        nonce = secrets.token_urlsafe(24)
        request.session[NONCE_KEY] = nonces + [nonce]
        return Response({"nonce": nonce}, headers=headers)


class GoogleLogin(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        headers = {"Cache-Control": "no-store"}
        if not client_id():
            return Response({"detail": "Вход через Google не настроен."}, status=503, headers=headers)
        if not rate("google.ip", client_ip(request) or "unknown", 300, 30, timezone.now()):
            audit(request, "google_limited")
            raise Throttled(wait=300, detail="Слишком много попыток. Попробуйте позже.")
        nonces = list(request.session.get(NONCE_KEY, []))
        user = None
        try:
            body = request.data if isinstance(request.data, dict) else {}
            claims = verified_claims(body.get("credential"), nonces)
            user, created = account_for(claims)
            if not user.is_active or user.role != "user" or user.is_staff or user.is_superuser:
                user = None
                raise Refused("google_denied", "Вход через Google для этого аккаунта недоступен.", 403, "google_denied")
        except Refused as refusal:
            request.session[NONCE_KEY] = nonces
            audit(request, refusal.event, user)
            return Response({"detail": refusal.detail, "code": refusal.code}, status=refusal.status, headers=headers)
        request.session[NONCE_KEY] = nonces
        audit(request, "google_register_ok" if created else "google_login_ok", user)
        return Response({**tokens(user), "created": created}, status=201 if created else 200, headers=headers)
