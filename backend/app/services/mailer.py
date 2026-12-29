"""Outgoing email with real delivery reporting.

Providers
- resend:  Resend HTTP API (https://resend.com/docs/api-reference/emails/send-email). Returns a message id;
           delivered / bounced / complained events arrive later through the webhook in api/v1/webhooks.py.
- smtp:    any SMTP server (587 STARTTLS or 465 implicit TLS). "accepted" means the server took the message.
- console: development only. Prints the message to the API log and reports status "logged" (never "accepted").

`send_email` never raises for provider problems: it returns a `DeliveryResult` so callers can tell the user the
truth. Temporary failures (timeouts, 5xx, 429) are retried with backoff; permanent ones (bad credentials,
unverified sender domain, rejected recipient) are not. Logs contain the provider, status, message id and a masked
recipient, never message bodies, links or credentials.
"""
from __future__ import annotations

import logging
import smtplib
import socket
import ssl
import time
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr

from app.core.config import settings

log = logging.getLogger("zenith.mail")
OUTBOX: list[dict] = []  # last messages, kept in development and test only (used by tests and the console provider)

ACCEPTED = {"accepted", "logged"}


@dataclass
class DeliveryResult:
    status: str  # accepted | logged | failed | not_configured
    provider: str
    message_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    attempts: int = 0
    retryable: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status in ACCEPTED


class TemporaryError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class PermanentError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def mask(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}" if domain else "***"


def sender() -> str:
    return settings.email_from or settings.smtp_from


def provider_name() -> str:
    p = settings.email_provider.lower()
    if p != "auto":
        return p
    if settings.resend_api_key:
        return "resend"
    if settings.smtp_host:
        return "smtp"
    return "none" if settings.is_production else "console"


def config_problems() -> list[str]:
    """Human-readable configuration problems for the active provider (no secrets)."""
    p = provider_name()
    problems = []
    if p == "none":
        problems.append("No email provider is configured. Set RESEND_API_KEY (recommended) or SMTP_HOST.")
    if p == "console" and settings.is_production:
        problems.append("EMAIL_PROVIDER=console is not allowed in production.")
    if p in {"resend", "smtp"}:
        addr = parseaddr(sender())[1]
        if not addr or "@" not in addr:
            problems.append("EMAIL_FROM is missing or invalid (e.g. 'Zenith <no-reply@mail.yourdomain.com>').")
        elif addr.endswith(("@localhost", ".local")):
            problems.append(f"EMAIL_FROM uses a non-public domain ({addr.split('@')[1]}); providers will reject it.")
    if p == "resend" and not settings.resend_api_key:
        problems.append("EMAIL_PROVIDER=resend but RESEND_API_KEY is empty.")
    if p == "smtp" and not settings.smtp_host:
        problems.append("EMAIL_PROVIDER=smtp but SMTP_HOST is empty.")
    if p not in {"resend", "smtp", "console", "none"}:
        problems.append(f"Unknown EMAIL_PROVIDER '{settings.email_provider}'.")
    return problems


# --------------------------------------------------------------------------- providers

def _send_resend(to: str, subject: str, text: str, html: str | None, idempotency_key: str) -> str:
    import httpx

    payload = {"from": sender(), "to": [to], "subject": subject, "text": text}
    if html:
        payload["html"] = html
    if settings.email_reply_to:
        payload["reply_to"] = settings.email_reply_to
    try:
        r = httpx.post("https://api.resend.com/emails", json=payload, timeout=settings.email_timeout_seconds,
                       headers={"Authorization": f"Bearer {settings.resend_api_key}", "Idempotency-Key": idempotency_key})
    except (httpx.TimeoutException, httpx.NetworkError) as e:
        raise TemporaryError("network", f"Could not reach Resend ({type(e).__name__}).") from e
    if r.status_code in (200, 201, 202):
        mid = (r.json() or {}).get("id")
        if not mid:
            raise TemporaryError("no_id", "Resend accepted the request but returned no message id.")
        return mid
    try:
        body = r.json()
    except ValueError:
        body = {}
    name = str(body.get("name") or f"http_{r.status_code}")
    msg = str(body.get("message") or r.text[:200] or "No details")
    if r.status_code == 429 or r.status_code >= 500:
        raise TemporaryError(name, f"Resend {r.status_code}: {msg}")
    if r.status_code in (401, 403):
        raise PermanentError("auth", f"Resend rejected the API key or sender ({r.status_code}): {msg}")
    raise PermanentError(name, f"Resend {r.status_code}: {msg}")


def _send_smtp(to: str, subject: str, text: str, html: str | None, idempotency_key: str) -> str:
    msg = EmailMessage()
    msg["From"] = sender()
    msg["To"] = to
    msg["Subject"] = subject
    if settings.email_reply_to:
        msg["Reply-To"] = settings.email_reply_to
    domain = parseaddr(sender())[1].partition("@")[2] or None
    msg["Message-ID"] = make_msgid(idstring=idempotency_key[:16], domain=domain)
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    ctx = ssl.create_default_context()
    try:
        if settings.smtp_port == 465:
            server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=settings.email_timeout_seconds, context=ctx)
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=settings.email_timeout_seconds)
        with server as s:
            if settings.smtp_port != 465:
                s.ehlo()
                s.starttls(context=ctx)
                s.ehlo()
            if settings.smtp_user:
                s.login(settings.smtp_user, settings.smtp_password)
            refused = s.send_message(msg)
            if refused:
                raise PermanentError("recipient_refused", f"Server refused the recipient: {list(refused.values())[0]}")
    except smtplib.SMTPAuthenticationError as e:
        raise PermanentError("auth", f"SMTP login failed ({e.smtp_code}). Check SMTP_USER / SMTP_PASSWORD.") from e
    except smtplib.SMTPRecipientsRefused as e:
        code, detail = next(iter(e.recipients.values()))
        raise PermanentError("recipient_refused", f"Server refused the recipient ({code}): {detail.decode(errors='ignore')[:150]}") from e
    except smtplib.SMTPSenderRefused as e:
        raise PermanentError("sender_refused", f"Server refused the sender {e.sender} ({e.smtp_code}). Is EMAIL_FROM allowed?") from e
    except smtplib.SMTPResponseException as e:
        detail = (e.smtp_error or b"").decode(errors="ignore")[:150]
        if 400 <= e.smtp_code < 500:
            raise TemporaryError(f"smtp_{e.smtp_code}", f"Temporary SMTP error {e.smtp_code}: {detail}") from e
        raise PermanentError(f"smtp_{e.smtp_code}", f"SMTP error {e.smtp_code}: {detail}") from e
    except (socket.timeout, TimeoutError, ConnectionError, OSError, smtplib.SMTPServerDisconnected) as e:
        raise TemporaryError("network", f"Could not reach the SMTP server ({type(e).__name__}).") from e
    return msg["Message-ID"]


def _send_console(to: str, subject: str, text: str, html: str | None, idempotency_key: str) -> str:
    # Development only: the message (including links) is printed so a developer can open it.
    log.warning("[dev-mail] To: %s | %s\n%s", to, subject, text)
    return f"console-{idempotency_key[:12]}"


_PROVIDERS = {"resend": _send_resend, "smtp": _send_smtp, "console": _send_console}


def send_email(to: str, subject: str, text: str, html: str | None = None, *, purpose: str = "general") -> DeliveryResult:
    p = provider_name()
    if not settings.is_production:
        OUTBOX.append({"to": to, "subject": subject, "body": text, "purpose": purpose})
        del OUTBOX[:-100]
    problems = config_problems()
    if p not in _PROVIDERS or (p == "console" and settings.is_production) or (p != "console" and problems):
        res = DeliveryResult("not_configured", p, error_code="not_configured", error_message="; ".join(problems) or "No provider")
        log.error("email.not_sent purpose=%s to=%s provider=%s reason=%s", purpose, mask(to), p, res.error_message)
        return res

    key = str(uuid.uuid4())  # same key on every retry, so the provider never sends a duplicate
    attempts = max(1, settings.email_max_attempts)
    for n in range(1, attempts + 1):
        try:
            mid = _PROVIDERS[p](to, subject, text, html, key)
            status = "logged" if p == "console" else "accepted"
            log.info("email.%s purpose=%s to=%s provider=%s message_id=%s attempt=%d", status, purpose, mask(to), p, mid, n)
            return DeliveryResult(status, p, message_id=mid, attempts=n)
        except PermanentError as e:
            log.error("email.failed purpose=%s to=%s provider=%s code=%s attempt=%d error=%s", purpose, mask(to), p, e.code, n, e.message)
            return DeliveryResult("failed", p, error_code=e.code, error_message=e.message, attempts=n)
        except TemporaryError as e:
            log.warning("email.retry purpose=%s to=%s provider=%s code=%s attempt=%d/%d error=%s",
                        purpose, mask(to), p, e.code, n, attempts, e.message)
            if n == attempts:
                return DeliveryResult("failed", p, error_code=e.code, error_message=e.message, attempts=n, retryable=True)
            time.sleep(min(4.0, 0.5 * 2 ** (n - 1)))
        except Exception as e:  # pragma: no cover - unexpected provider bug
            log.exception("email.failed purpose=%s to=%s provider=%s unexpected", purpose, mask(to), p)
            return DeliveryResult("failed", p, error_code="unexpected", error_message=type(e).__name__, attempts=n)
    raise AssertionError("unreachable")


# --------------------------------------------------------------------------- templates

def branded_html(heading: str, intro: str, button_label: str | None = None, button_url: str | None = None, footer: str = "") -> str:
    from html import escape

    button = ""
    if button_label and button_url:
        button = (f'<p style="margin:28px 0"><a href="{escape(button_url, quote=True)}" style="background:#D4AF70;color:#090A0C;'
                  f'text-decoration:none;font-weight:600;padding:12px 22px;border-radius:10px;display:inline-block">{escape(button_label)}</a></p>'
                  f'<p style="font-size:12px;color:#7a7a7a;word-break:break-all">If the button does not work, open this link:<br>'
                  f'<a href="{escape(button_url, quote=True)}" style="color:#A98A55">{escape(button_url)}</a></p>')
    return (f'<!doctype html><html><body style="margin:0;background:#f4f1ea;font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:32px 16px">'
            f'<table role="presentation" width="100%" style="max-width:520px;background:#111317;border-radius:16px;padding:32px;color:#F5F2EB">'
            f'<tr><td><p style="margin:0 0 20px;letter-spacing:.2em;font-size:13px;color:#D4AF70">ZENITH</p>'
            f'<h1 style="margin:0 0 12px;font-size:22px;font-weight:600">{escape(heading)}</h1>'
            f'<p style="margin:0;font-size:15px;line-height:1.6;color:#d8d4cb">{escape(intro)}</p>{button}'
            f'<p style="margin:24px 0 0;font-size:12px;color:#8b8b8b">{escape(footer)}</p></td></tr></table></td></tr></table></body></html>')


# --------------------------------------------------------------------------- CLI

if __name__ == "__main__":  # python -m app.services.mailer --check | --send-test you@example.com
    import sys

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    print(f"provider: {provider_name()}")
    print(f"from:     {sender() or '(not set)'}")
    for prob in config_problems():
        print(f"problem:  {prob}")
    if "--send-test" in sys.argv:
        to = sys.argv[sys.argv.index("--send-test") + 1]
        r = send_email(to, "Zenith email test", "This is a test email from your Zenith server. Delivery works.",
                       branded_html("Email delivery works", "This is a test message from your Zenith server."), purpose="test")
        print(f"result:   status={r.status} message_id={r.message_id} attempts={r.attempts} error={r.error_message}")
        sys.exit(0 if r.ok else 1)
