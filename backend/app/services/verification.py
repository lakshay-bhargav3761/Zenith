"""Email verification: single-use tokens, honest delivery tracking and resend throttling.

Tokens are 256-bit random values (`new_token`); only their SHA-256 hash is stored. Each verification token is bound
to the user *and* to the address it was sent to, so it can never verify a different email. A new token only
replaces the previous one after the provider has accepted the new email; if sending fails, the earlier link keeps
working and the failed token is discarded.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_token, new_token
from app.db import utcnow
from app.models import AuthToken, EmailDelivery, User
from app.services import mailer

PURPOSE = "verify_email"

STATUS_MESSAGES = {
    "accepted": "The email provider accepted your verification email. It usually arrives within a minute.",
    "delivered": "Your verification email was delivered to your inbox provider.",
    "delayed": "Delivery is delayed by the receiving mail server. It may still arrive.",
    "bounced": "Your verification email bounced. Check the address, or change it below.",
    "complained": "The verification email was marked as spam.",
    "failed": "We could not send the verification email. Try again in a moment.",
    "not_configured": "Email delivery is not configured on this server, so no email was sent.",
    "logged": "Development mode: email delivery is not configured, so the link was printed in the API server log instead of being emailed.",
}


def record_delivery(db: Session, user_id: str | None, purpose: str, to: str, res: mailer.DeliveryResult) -> EmailDelivery:
    row = EmailDelivery(user_id=user_id, purpose=purpose, recipient=to, provider=res.provider, status=res.status,
                        provider_message_id=res.message_id, error_code=res.error_code,
                        error_message=(res.error_message or None) and res.error_message[:500], attempts=res.attempts)
    db.add(row)
    return row


def deliver(db: Session, user_id: str | None, purpose: str, to: str, subject: str, text: str, html: str | None = None) -> EmailDelivery:
    res = mailer.send_email(to, subject, text, html, purpose=purpose)
    return record_delivery(db, user_id, purpose, to, res)


def last_delivery(db: Session, user: User) -> EmailDelivery | None:
    return db.scalar(select(EmailDelivery).where(EmailDelivery.user_id == user.id, EmailDelivery.purpose == PURPOSE)
                     .order_by(EmailDelivery.created_at.desc()).limit(1))


def cooldown_remaining(db: Session, user: User) -> int:
    last = last_delivery(db, user)
    if not last:
        return 0
    # A failed attempt only needs a short pause before retrying; a sent email gets the full cooldown.
    wait = settings.verification_resend_cooldown_seconds if last.status in mailer.ACCEPTED else 10
    left = wait - (utcnow() - last.created_at).total_seconds()
    return max(0, int(left + 0.999))


def hourly_count(db: Session, user: User) -> int:
    since = utcnow() - timedelta(hours=1)
    return db.scalar(select(func.count()).select_from(EmailDelivery).where(
        EmailDelivery.user_id == user.id, EmailDelivery.purpose == PURPOSE, EmailDelivery.created_at >= since)) or 0


def send_verification(db: Session, user: User) -> EmailDelivery:
    """Issue a token, send it, and keep the previous link valid unless the new email was accepted.

    Commits twice: once before the network call (so no database lock is held while the provider is contacted)
    and once with the outcome.
    """
    raw = new_token()
    ttl = settings.email_verify_ttl_minutes
    tok = AuthToken(user_id=user.id, purpose=PURPOSE, token_hash=hash_token(raw), payload={"email": user.email},
                    expires_at=utcnow() + timedelta(minutes=ttl))
    db.add(tok)
    db.commit()

    link = f"{settings.frontend_url}/verify-email?token={raw}"
    expires = f"{ttl} minutes" if ttl < 120 else f"{ttl // 60} hours"
    text = (f"Hi {user.full_name},\n\nConfirm your email address to start preparing with Zenith:\n{link}\n\n"
            f"This link expires in {expires} and can be used once. If you did not create a Zenith account, ignore this email.")
    html = mailer.branded_html("Confirm your email", f"Hi {user.full_name}, confirm your email address to start preparing with Zenith.",
                               "Verify email", link, f"This link expires in {expires} and can be used once. "
                               "If you did not create a Zenith account, you can ignore this email.")
    row = deliver(db, user.id, PURPOSE, user.email, "Verify your Zenith email", text, html)

    if row.status in mailer.ACCEPTED:
        now = utcnow()
        for old in db.scalars(select(AuthToken).where(AuthToken.user_id == user.id, AuthToken.purpose == PURPOSE,
                                                      AuthToken.used_at.is_(None), AuthToken.id != tok.id)):
            old.used_at = now
            old.payload = {**(old.payload or {}), "superseded": True}
    else:
        db.delete(tok)  # never leave a usable token for an email that was not sent
    db.commit()
    return row


@dataclass
class TokenProblem(Exception):
    code: str
    message: str


def consume_verification(db: Session, raw: str) -> User:
    tok = db.scalar(select(AuthToken).where(AuthToken.token_hash == hash_token(raw or ""), AuthToken.purpose == PURPOSE))
    if not tok:
        raise TokenProblem("invalid", "This verification link is not valid. Check that you opened the full link, or request a new one.")
    user = db.get(User, tok.user_id)
    if tok.used_at:
        if (tok.payload or {}).get("email_changed"):
            raise TokenProblem("mismatch", "This link was sent to an address you have since changed. Use the link sent to your current address.")
        if (tok.payload or {}).get("superseded"):
            raise TokenProblem("superseded", "This link was replaced by a newer one. Use the most recent email, or request a new link.")
        raise TokenProblem("used", "This link has already been used.")
    if tok.expires_at < utcnow():
        raise TokenProblem("expired", "This verification link has expired. Request a new one.")
    bound = (tok.payload or {}).get("email")
    if not user or not user.is_active or (bound and bound != user.email):
        tok.used_at = utcnow()
        db.commit()
        raise TokenProblem("mismatch", "This link was sent to a different email address. Request a new link for your current address.")
    tok.used_at = utcnow()
    if not user.email_verified_at:
        user.email_verified_at = utcnow()
    # Any other outstanding verification links for this account are now pointless.
    for other in db.scalars(select(AuthToken).where(AuthToken.user_id == user.id, AuthToken.purpose == PURPOSE, AuthToken.used_at.is_(None))):
        other.used_at = utcnow()
    return user


def status_payload(db: Session, user: User) -> dict:
    last = last_delivery(db, user)
    return {
        "email": user.email,
        "verified": bool(user.email_verified_at),
        "provider": mailer.provider_name(),
        "provider_configured": not mailer.config_problems() and mailer.provider_name() != "none",
        "development_console": mailer.provider_name() == "console",
        "cooldown_seconds": cooldown_remaining(db, user),
        "link_ttl_minutes": settings.email_verify_ttl_minutes,
        "last_delivery": delivery_public(last),
    }


def delivery_public(row: EmailDelivery | None) -> dict | None:
    if not row:
        return None
    return {"status": row.status, "at": row.created_at, "updated_at": row.updated_at, "to": row.recipient,
            "message": STATUS_MESSAGES.get(row.status, row.status),
            # Provider error text helps the user act (e.g. "recipient refused") and never contains secrets.
            "error": row.error_message if row.status in {"failed", "bounced"} else None}
