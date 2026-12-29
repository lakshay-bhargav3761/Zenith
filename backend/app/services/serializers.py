from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import PracticeSession, Resource, User


def storage_used(db: Session, user_id: str) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(Resource.size_bytes), 0)).where(Resource.user_id == user_id)) or 0)


def active_session_id(db: Session, user_id: str) -> str | None:
    """The practice session the student is currently attempting in Focus Mode, if any."""
    return db.scalar(select(PracticeSession.id).where(
        PracticeSession.user_id == user_id, PracticeSession.status == "in_progress", PracticeSession.focus_at.is_not(None)
    ).order_by(PracticeSession.focus_at.desc()).limit(1))


def me_payload(db: Session, user: User) -> dict:
    p, pref = user.profile, user.preference
    return {
        "user": {
            "id": user.id, "email": user.email, "full_name": user.full_name,
            "email_verified": bool(user.email_verified_at) or not settings.require_email_verification,
            "avatar_url": f"/api/v1/profile/avatar?v={user.updated_at.timestamp():.0f}" if user.avatar_key else None,
            "created_at": user.created_at,
        },
        "profile": {
            "target_exam": p.target_exam, "target_year": p.target_year, "target_percentile": p.target_percentile,
            "preferred_subjects": p.preferred_subjects or [], "daily_study_minutes": p.daily_study_minutes,
            "daily_question_target": p.daily_question_target, "study_preferences": p.study_preferences or {},
            "onboarding_completed": p.onboarding_completed, "bio": p.bio,
        },
        "preferences": {
            "theme": pref.theme, "reduced_motion": pref.reduced_motion,
            "practice_default_difficulty": pref.practice_default_difficulty,
            "revision_default_count": pref.revision_default_count or 10,
            "practice_default_count": pref.practice_default_count, "practice_timer_enabled": pref.practice_timer_enabled,
            "revision_reminders": pref.revision_reminders, "reminder_time": pref.reminder_time,
            "email_notifications": pref.email_notifications, "processing_notifications": pref.processing_notifications,
            "allow_llm_resource_context": pref.allow_llm_resource_context,
        },
        "active_practice_id": active_session_id(db, user.id),
        "storage": {"used_bytes": storage_used(db, user.id), "quota_bytes": user.storage_quota_bytes},
    }
