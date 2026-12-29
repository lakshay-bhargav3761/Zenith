"""Email verification and delivery. The provider is mocked here; real delivery is checked with
`python -m app.services.mailer --send-test <address>` against a configured provider (see docs/EMAIL.md)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from datetime import timedelta

import pytest

from app.core.config import settings
from app.db import SessionLocal, utcnow
from app.models import AuthToken, EmailDelivery, User
from app.services import mailer
from tests.conftest import last_token

PW = "StrongPass123"
_n = [0]


def register(client_factory, email=None):
    _n[0] += 1
    c = client_factory()
    email = email or f"verify{_n[0]}@example.com"
    r = c.post("/api/v1/auth/register", json={"full_name": "Ravi Kumar", "email": email, "password": PW, "confirm_password": PW})
    assert r.status_code == 201, r.text
    return c, email, r.json()


def age_last_delivery(email, seconds=120):
    with SessionLocal() as db:
        u = db.query(User).filter_by(email=email).one()
        for d in db.query(EmailDelivery).filter_by(user_id=u.id):
            d.created_at = d.created_at - timedelta(seconds=seconds)
        db.commit()


@pytest.fixture
def fake_resend(monkeypatch):
    """Route the 'resend' provider to a controllable fake."""
    calls = []
    behaviour = {"mode": "ok"}

    def fake(to, subject, text, html, key):
        calls.append({"to": to, "key": key, "text": text})
        mode = behaviour["mode"]
        if mode == "ok":
            return f"msg-{uuid.uuid4()}"
        if mode == "auth":
            raise mailer.PermanentError("auth", "Resend rejected the API key or sender (403): invalid key")
        if mode == "flaky" and len(calls) < 3:
            raise mailer.TemporaryError("http_503", "Resend 503: unavailable")
        if mode == "flaky":
            return "msg-after-retry"
        raise mailer.TemporaryError("network", "Could not reach Resend (ConnectError).")

    monkeypatch.setitem(mailer._PROVIDERS, "resend", fake)
    monkeypatch.setattr(settings, "email_provider", "resend")
    monkeypatch.setattr(settings, "resend_api_key", "re_test_dummy")
    monkeypatch.setattr(settings, "email_from", "Zenith <no-reply@mail.example.com>")
    monkeypatch.setattr(mailer.time, "sleep", lambda s: None)
    return calls, behaviour


def test_registration_creates_pending_account_and_records_accepted_delivery(client_factory, fake_resend):
    calls, _ = fake_resend
    c, email, body = register(client_factory)
    assert body["user"]["email_verified"] is False
    v = body["verification"]
    assert v["last_delivery"]["status"] == "accepted" and v["provider"] == "resend" and v["cooldown_seconds"] > 0
    assert len(calls) == 1 and calls[0]["to"] == email and "/verify-email?token=" in calls[0]["text"]
    with SessionLocal() as db:
        u = db.query(User).filter_by(email=email).one()
        d = db.query(EmailDelivery).filter_by(user_id=u.id).one()
        assert d.provider_message_id.startswith("msg-") and d.attempts == 1
        tok = db.query(AuthToken).filter_by(user_id=u.id, purpose="verify_email").one()
        raw = calls[0]["text"].split("token=")[1].split()[0]
        assert raw not in tok.token_hash and len(raw) >= 40  # only a hash is stored; token is long and random
        assert timedelta(minutes=55) < tok.expires_at - utcnow() <= timedelta(minutes=settings.email_verify_ttl_minutes)


def test_provider_failure_keeps_recoverable_account(client_factory, fake_resend):
    calls, behaviour = fake_resend
    behaviour["mode"] = "auth"
    c, email, body = register(client_factory)
    assert body["verification"]["last_delivery"]["status"] == "failed"
    with SessionLocal() as db:
        u = db.query(User).filter_by(email=email).one()
        assert u.email_verified_at is None
        assert db.query(AuthToken).filter_by(user_id=u.id, purpose="verify_email").count() == 0  # no usable link for an unsent email
    # Failed sends only impose a short wait, then a resend works once the provider is fixed.
    age_last_delivery(email, 15)
    behaviour["mode"] = "ok"
    r = c.post("/api/v1/auth/resend-verification")
    assert r.status_code == 200 and r.json()["code"] == "accepted"
    raw = calls[-1]["text"].split("token=")[1].split()[0]
    assert c.post("/api/v1/auth/verify-email", json={"token": raw}).status_code == 200
    assert c.get("/api/v1/auth/me").json()["user"]["email_verified"] is True


def test_temporary_failures_are_retried_with_same_idempotency_key(client_factory, fake_resend):
    calls, behaviour = fake_resend
    behaviour["mode"] = "flaky"
    _, _, body = register(client_factory)
    assert body["verification"]["last_delivery"]["status"] == "accepted"
    assert len(calls) == 3 and len({c["key"] for c in calls}) == 1


def test_outage_reports_failure_not_success(client_factory, fake_resend):
    _, behaviour = fake_resend
    c, email, _ = register(client_factory)
    age_last_delivery(email)
    behaviour["mode"] = "down"
    r = c.post("/api/v1/auth/resend-verification")
    assert r.status_code == 503 and r.json()["code"] == "send_failed"
    assert r.json()["last_delivery"]["status"] == "failed"


def test_resend_cooldown_hourly_limit_and_old_link_kept_until_replacement_sent(client_factory, fake_resend):
    calls, behaviour = fake_resend
    c, email, _ = register(client_factory)
    first = calls[-1]["text"].split("token=")[1].split()[0]

    r = c.post("/api/v1/auth/resend-verification")
    assert r.status_code == 429 and r.json()["code"] == "cooldown" and 0 < r.json()["cooldown_seconds"] <= 60
    assert r.headers["Retry-After"]

    # A failed resend must not invalidate the earlier, still-valid link.
    age_last_delivery(email)
    behaviour["mode"] = "auth"
    assert c.post("/api/v1/auth/resend-verification").status_code in (502, 503)
    age_last_delivery(email)
    behaviour["mode"] = "ok"
    assert c.post("/api/v1/auth/resend-verification").status_code == 200
    second = calls[-1]["text"].split("token=")[1].split()[0]

    old = c.post("/api/v1/auth/verify-email", json={"token": first})
    assert old.status_code == 400 and old.json()["code"] == "superseded"

    for _ in range(settings.verification_resend_hourly_limit):
        age_last_delivery(email)
        c.post("/api/v1/auth/resend-verification")
    age_last_delivery(email)
    r = c.post("/api/v1/auth/resend-verification")
    assert r.status_code == 429 and r.json()["code"] == "hourly_limit"
    assert second  # (the newest link remains usable; checked in other tests)


def test_token_rules_invalid_expired_reused_and_already_verified(client_factory):
    c, email, _ = register(client_factory)
    bad = c.post("/api/v1/auth/verify-email", json={"token": "not-a-real-token-value"})
    assert bad.status_code == 400 and bad.json()["code"] == "invalid"

    raw = last_token(email)
    with SessionLocal() as db:
        tok = db.query(AuthToken).filter_by(purpose="verify_email").order_by(AuthToken.created_at.desc()).first()
        tok.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    r = c.post("/api/v1/auth/verify-email", json={"token": raw})
    assert r.status_code == 400 and r.json()["code"] == "expired"

    age_last_delivery(email)
    assert c.post("/api/v1/auth/resend-verification").status_code == 200
    fresh = last_token(email)
    assert c.post("/api/v1/auth/verify-email", json={"token": fresh}).status_code == 200
    again = c.post("/api/v1/auth/verify-email", json={"token": fresh})
    assert again.status_code == 400 and again.json()["code"] == "used"

    r = c.post("/api/v1/auth/resend-verification")
    assert r.status_code == 200 and r.json()["code"] == "already_verified" and r.json()["verified"] is True
    # A verified account can no longer be re-registered or use the pending-email route.
    assert client_factory().post("/api/v1/auth/register", json={"full_name": "X Y", "email": email, "password": PW, "confirm_password": PW}).status_code == 409


def test_token_cannot_verify_another_address(client_factory):
    c, email, _ = register(client_factory)
    raw = last_token(email)
    age_last_delivery(email)
    r = c.post("/api/v1/auth/change-pending-email", json={"new_email": f"fixed-{email}", "password": PW})
    assert r.status_code == 200 and r.json()["user"]["email"] == f"fixed-{email}"
    # The link sent to the old (mistyped) address no longer works.
    old = c.post("/api/v1/auth/verify-email", json={"token": raw})
    assert old.status_code == 400 and old.json()["code"] == "mismatch"
    assert c.post("/api/v1/auth/verify-email", json={"token": last_token(f"fixed-{email}")}).status_code == 200

    # A token bound to one address is refused if the account's address changed by other means.
    c2, email2, _ = register(client_factory)
    raw2 = last_token(email2)
    with SessionLocal() as db:
        db.query(User).filter_by(email=email2).one().email = f"other-{email2}"
        db.commit()
    r = c2.post("/api/v1/auth/verify-email", json={"token": raw2})
    assert r.status_code == 400 and r.json()["code"] == "mismatch"


def test_change_pending_email_requires_password(client_factory):
    c, email, _ = register(client_factory)
    assert c.post("/api/v1/auth/change-pending-email", json={"new_email": "x1@example.com", "password": "wrong-password"}).status_code == 400


def test_not_configured_in_production_is_reported(client_factory, monkeypatch):
    c, email, _ = register(client_factory)
    age_last_delivery(email)
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "email_provider", "auto")
    monkeypatch.setattr(settings, "resend_api_key", "")
    monkeypatch.setattr(settings, "smtp_host", "")
    r = c.post("/api/v1/auth/resend-verification")
    assert r.status_code == 503 and r.json()["code"] == "not_configured"
    assert r.json()["last_delivery"]["status"] == "not_configured"


def test_config_problems_flag_missing_sender(monkeypatch):
    monkeypatch.setattr(settings, "email_provider", "resend")
    monkeypatch.setattr(settings, "resend_api_key", "")
    monkeypatch.setattr(settings, "email_from", "")
    monkeypatch.setattr(settings, "smtp_from", "")
    probs = mailer.config_problems()
    assert any("RESEND_API_KEY" in p for p in probs) and any("EMAIL_FROM" in p for p in probs)
    res = mailer.send_email("a@example.com", "s", "t")
    assert res.status == "not_configured" and not res.ok


def _sign(secret: str, body: bytes, ts: int | None = None):
    ts = ts or int(time.time())
    key = base64.b64decode(secret.removeprefix("whsec_"))
    sig = base64.b64encode(hmac.new(key, f"msg_1.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return {"svix-id": "msg_1", "svix-timestamp": str(ts), "svix-signature": f"v1,{sig}"}


def test_webhook_updates_status_and_rejects_forgeries(client_factory, fake_resend, monkeypatch):
    secret = "whsec_" + base64.b64encode(b"k" * 32).decode()
    monkeypatch.setattr(settings, "resend_webhook_secret", secret)
    c, email, _ = register(client_factory)
    with SessionLocal() as db:
        u = db.query(User).filter_by(email=email).one()
        mid = db.query(EmailDelivery).filter_by(user_id=u.id).one().provider_message_id
    raw = client_factory()
    raw.headers.pop("X-Zenith-Client")
    body = json.dumps({"type": "email.bounced", "data": {"email_id": mid, "bounce": {"message": "Mailbox does not exist"}}}).encode()
    assert raw.post("/api/v1/webhooks/resend", content=body, headers={"svix-id": "msg_1", "svix-timestamp": str(int(time.time())),
                                                                   "svix-signature": "v1,forged"}).status_code == 401
    assert raw.post("/api/v1/webhooks/resend", content=body, headers=_sign(secret, body, int(time.time()) - 3600)).status_code == 401
    ok = raw.post("/api/v1/webhooks/resend", content=body, headers=_sign(secret, body))
    assert ok.status_code == 200 and ok.json() == {"ok": True}, ok.text
    st = c.get("/api/v1/auth/verification-status").json()
    assert st["last_delivery"]["status"] == "bounced" and "does not exist" in st["last_delivery"]["error"]
    # An out-of-order "delivered" after a bounce does not hide the bounce.
    late = json.dumps({"type": "email.delivered", "data": {"email_id": mid}}).encode()
    raw.post("/api/v1/webhooks/resend", content=late, headers=_sign(secret, late))
    assert c.get("/api/v1/auth/verification-status").json()["last_delivery"]["status"] == "bounced"


def test_admin_diagnostics_masks_recipients(client_factory, fake_resend, monkeypatch):
    calls, behaviour = fake_resend
    behaviour["mode"] = "auth"
    c, email, _ = register(client_factory)
    d = c.get("/api/v1/admin/email").json()
    assert d["provider"] == "resend" and d["from_domain"] == "mail.example.com"
    assert any(f["code"] == "auth" for f in d["recent_failures"])
    assert all(email not in json.dumps(f) for f in d["recent_failures"])
    assert "re_test_dummy" not in json.dumps(d)
    monkeypatch.setattr(settings, "environment", "production")
    assert c.get("/api/v1/admin/email").status_code == 404  # not listed in ADMIN_EMAILS


def test_resend_http_responses_are_classified(monkeypatch):
    import httpx

    monkeypatch.setattr(settings, "resend_api_key", "re_test_dummy")
    monkeypatch.setattr(settings, "email_from", "Zenith <no-reply@mail.example.com>")
    seen = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        seen.update(url=url, json=json, headers=headers)
        return fake_post.response

    monkeypatch.setattr(httpx, "post", fake_post)
    req = httpx.Request("POST", "https://api.resend.com/emails")
    fake_post.response = httpx.Response(200, json={"id": "4ef9a417"}, request=req)
    assert mailer._send_resend("a@example.com", "s", "t", "<p>h</p>", "key-1") == "4ef9a417"
    assert seen["headers"]["Authorization"] == "Bearer re_test_dummy" and seen["headers"]["Idempotency-Key"] == "key-1"
    assert seen["json"]["from"] == "Zenith <no-reply@mail.example.com>" and seen["json"]["to"] == ["a@example.com"]

    cases = [(403, {"name": "validation_error", "message": "The mail.example.com domain is not verified."}, mailer.PermanentError, "auth"),
             (422, {"name": "validation_error", "message": "Invalid `to` field."}, mailer.PermanentError, "validation_error"),
             (429, {"name": "rate_limit_exceeded", "message": "Too many requests"}, mailer.TemporaryError, "rate_limit_exceeded"),
             (500, {"name": "internal_server_error", "message": "oops"}, mailer.TemporaryError, "internal_server_error")]
    for code, body, exc, name in cases:
        fake_post.response = httpx.Response(code, json=body, request=req)
        with pytest.raises(exc) as e:
            mailer._send_resend("a@example.com", "s", "t", None, "k")
        assert e.value.code == name and body["message"] in e.value.message


def test_smtp_errors_are_classified(monkeypatch):
    import smtplib

    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_user", "user")
    monkeypatch.setattr(settings, "email_from", "Zenith <no-reply@mail.example.com>")
    behaviour = {}

    class FakeSMTP:
        def __init__(self, *a, **k):
            if behaviour.get("connect"):
                raise behaviour["connect"]
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def ehlo(self): pass
        def starttls(self, context=None): pass
        def login(self, u, p):
            if behaviour.get("login"):
                raise behaviour["login"]
        def send_message(self, msg):
            behaviour["msg"] = msg
            if behaviour.get("send"):
                raise behaviour["send"]
            return {}

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    mid = mailer._send_smtp("a@example.com", "Subject", "text", "<p>html</p>", "abcdef0123456789xyz")
    assert mid.endswith("@mail.example.com>") and behaviour["msg"]["From"] == "Zenith <no-reply@mail.example.com>"

    behaviour.clear(); behaviour["login"] = smtplib.SMTPAuthenticationError(535, b"bad credentials")
    with pytest.raises(mailer.PermanentError) as e:
        mailer._send_smtp("a@example.com", "s", "t", None, "k" * 20)
    assert e.value.code == "auth"

    behaviour.clear(); behaviour["send"] = smtplib.SMTPRecipientsRefused({"a@example.com": (550, b"No such user")})
    with pytest.raises(mailer.PermanentError) as e:
        mailer._send_smtp("a@example.com", "s", "t", None, "k" * 20)
    assert e.value.code == "recipient_refused" and "No such user" in e.value.message

    behaviour.clear(); behaviour["send"] = smtplib.SMTPDataError(451, b"try later")
    with pytest.raises(mailer.TemporaryError):
        mailer._send_smtp("a@example.com", "s", "t", None, "k" * 20)

    behaviour.clear(); behaviour["connect"] = ConnectionRefusedError()
    with pytest.raises(mailer.TemporaryError) as e:
        mailer._send_smtp("a@example.com", "s", "t", None, "k" * 20)
    assert e.value.code == "network"
