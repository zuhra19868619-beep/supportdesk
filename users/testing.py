import os
from unittest.mock import patch

# Test-only mail settings: delivery itself is always mocked, nothing reaches Resend.
MAIL_ENV = dict(RESEND_API_KEY="test-only", RESEND_FROM="SupportDesk <test@example.org>")


def mail_env():
    return patch.dict(os.environ, MAIL_ENV)


def start_otp(client, username, password):
    """Submit the password step; returns (response, mocked send_code)."""
    with mail_env(), patch("users.otp.send_code") as send:
        response = client.post("/api/token/", {"username": username, "password": password}, format="json")
    return response, send


def sent_code(send):
    request, user, address, code, when = send.call_args.args
    return address, code


def otp_login(client, username, password):
    response, send = start_otp(client, username, password)
    assert response.status_code == 200, response.content
    _, code = sent_code(send)
    verified = client.post("/api/token/otp/verify/", {"attempt": response.data["attempt"], "code": code}, format="json")
    assert verified.status_code == 200, verified.content
    return verified.data
