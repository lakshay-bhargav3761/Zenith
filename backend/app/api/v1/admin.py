"""Email diagnostics. Development: any signed-in user. Production: only accounts listed in ADMIN_EMAILS.

Shows provider configuration problems and recent delivery outcomes, with recipients masked and no credentials.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import current_user_any
from app.db import get_db, utcnow
from app.models import EmailDelivery, User
from app.services import mailer, varc_bank
from app.services.verification import record_delivery

router = APIRouter(prefix="/admin", tags=["admin"])


def require_admin(user: User = Depends(current_user_any)) -> User:
    allowed = {e.lower() for e in settings.admin_emails}
    if settings.is_production and user.email.lower() not in allowed:
        raise HTTPException(404, "Not found")
    return user


@router.get("/email")
def email_diagnostics(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    since = utcnow() - timedelta(hours=24)
    counts = dict(db.execute(select(EmailDelivery.status, func.count()).where(EmailDelivery.created_at >= since)
                             .group_by(EmailDelivery.status)).all())
    failures = db.scalars(select(EmailDelivery).where(EmailDelivery.status.in_(["failed", "bounced", "complained", "not_configured"]))
                          .order_by(EmailDelivery.created_at.desc()).limit(20))
    sender = mailer.sender()
    return {
        "provider": mailer.provider_name(),
        "from_domain": sender.rpartition("@")[2].rstrip(">") if "@" in sender else None,
        "problems": mailer.config_problems(),
        "webhook_configured": bool(settings.resend_webhook_secret),
        "verify_link_base": f"{settings.frontend_url}/verify-email",
        "last_24h": counts,
        "recent_failures": [{"at": r.created_at, "purpose": r.purpose, "to": mailer.mask(r.recipient), "provider": r.provider,
                             "status": r.status, "code": r.error_code, "error": r.error_message, "attempts": r.attempts}
                            for r in failures],
    }


class TestIn(BaseModel):
    to: EmailStr


@router.post("/email/test")
def email_test(body: TestIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    res = mailer.send_email(body.to, "Zenith email test", "This is a test email from your Zenith server. Delivery works.",
                            mailer.branded_html("Email delivery works", "This is a test message from your Zenith server."), purpose="test")
    row = record_delivery(db, user.id, "test", body.to, res)
    db.commit()
    return {"status": row.status, "provider": row.provider, "message_id": row.provider_message_id, "attempts": row.attempts,
            "error": row.error_message}


@router.get("/varc")
def search_varc(q: str = "", area: str | None = None, difficulty: str | None = None, topic_code: str | None = None,
                user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return varc_bank.search(db, q, area=area, level=difficulty, topic_code=topic_code)


class VarcImportIn(BaseModel):
    text: str = Field(min_length=20, max_length=2_000_000)  # the format is described in app/services/varc_text.py
    source: str = Field(min_length=3, max_length=200)
    licence: str = Field(min_length=3, max_length=200)
    dry_run: bool = True


@router.post("/varc/import")
def import_varc(body: VarcImportIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Adds passages and questions to the library. Every entry has to pass the checks, or nothing is stored."""
    try:
        return varc_bank.import_text(db, body.text, body.source, body.licence, body.dry_run)
    except varc_bank.ImportRejected as e:
        db.rollback()
        problems = "; ".join(f"{k}: {', '.join(v)}" for k, v in list(e.problems.items())[:10])
        raise HTTPException(422, f"{e} {problems}".strip()) from e
