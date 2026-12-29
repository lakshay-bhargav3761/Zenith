"""Idempotent activity / audit / study-time recording shared by every module."""
from __future__ import annotations

from datetime import date

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import local_today
from app.models import ActivityEvent, AuditLog, StudyLog, User


def record(db: Session, user_id: str, type_: str, title: str, key: str, *, subject: str | None = None,
           topic_code: str | None = None, ref_type: str | None = None, ref_id: str | None = None,
           payload: dict | None = None) -> ActivityEvent:
    """Insert an activity event once per idempotency key (retries never duplicate it)."""
    idem = f"{user_id}:{key}"
    existing = db.scalar(select(ActivityEvent).where(ActivityEvent.idempotency_key == idem))
    if existing:
        return existing
    ev = ActivityEvent(user_id=user_id, type=type_, title=title[:300], subject=subject, topic_code=topic_code,
                       ref_type=ref_type, ref_id=ref_id, payload=payload or {}, idempotency_key=idem)
    try:
        with db.begin_nested():
            db.add(ev)
    except IntegrityError:
        return db.scalar(select(ActivityEvent).where(ActivityEvent.idempotency_key == idem))
    return ev


def log_study(db: Session, user_id: str, seconds: int, source: str, ref: str, day: date | None = None) -> None:
    if seconds <= 0:
        return
    ref_id = f"{user_id}:{ref}"
    if db.scalar(select(StudyLog.id).where(StudyLog.ref_id == ref_id)):
        return
    with db.begin_nested():
        db.add(StudyLog(user_id=user_id, day=day or local_today(), seconds=min(seconds, 6 * 3600), source=source, ref_id=ref_id))


def undo_study(db: Session, user_id: str, ref: str, key: str) -> None:
    """Take back the study time and history entry of something the student marked as not done after all."""
    db.execute(delete(StudyLog).where(StudyLog.ref_id == f"{user_id}:{ref}"))
    db.execute(delete(ActivityEvent).where(ActivityEvent.idempotency_key == f"{user_id}:{key}"))


def lock_user(db: Session, user_id: str) -> None:
    """Make check-then-create steps of one student run one after another, so a double click or a retry cannot create a
    duplicate. Writing the row takes the lock on PostgreSQL (row) and SQLite (database); it is freed at commit."""
    db.execute(update(User).where(User.id == user_id).values(is_active=User.is_active, updated_at=User.updated_at)
               .execution_options(synchronize_session=False))


def audit(db: Session, action: str, user_id: str | None = None, ip: str | None = None, **detail) -> None:
    db.add(AuditLog(user_id=user_id, action=action, ip_address=ip, detail=detail))
