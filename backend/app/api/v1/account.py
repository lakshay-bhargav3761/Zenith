"""Onboarding, profile, preferences, exam configuration, taxonomy, data export and account deletion."""
from __future__ import annotations

import io
import json
from datetime import datetime, time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import current_user, current_user_any, current_user_verified
from app.core.ratelimit import client_ip
from app.core.security import verify_password
from app.db import get_db
from app.models import (
    ActivityEvent, DailyTask, ExamConfig, PracticeSession, QuestionAttempt, Resource, RevisionTask, User,
)
from app.services import taxonomy
from app.services.activity import audit
from app.services.serializers import me_payload
from app.services.storage import get_storage

router = APIRouter(tags=["account"])

SUBJECT_ENUM = "^(QA|DILR|VARC)$"


class OnboardingIn(BaseModel):
    target_exam: str = Field("CAT", pattern="^CAT$")
    target_year: int = Field(2027, ge=2026, le=2032)
    target_percentile: float | None = Field(None, ge=50, le=100)
    preferred_subjects: list[str] = Field(default_factory=list)
    daily_study_minutes: int = Field(120, ge=15, le=720)
    daily_question_target: int = Field(30, ge=0, le=500)
    study_preferences: dict = Field(default_factory=dict)


class ProfileIn(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=120)
    target_year: int | None = Field(None, ge=2026, le=2032)
    target_percentile: float | None = Field(None, ge=50, le=100)
    clear_target_percentile: bool = False
    preferred_subjects: list[str] | None = None
    daily_study_minutes: int | None = Field(None, ge=15, le=720)
    daily_question_target: int | None = Field(None, ge=0, le=500)
    study_preferences: dict | None = None
    bio: str | None = Field(None, max_length=600)


class PreferencesIn(BaseModel):
    theme: str | None = Field(None, pattern="^(dark|light|system)$")
    reduced_motion: bool | None = None
    practice_default_difficulty: str | None = Field(None, pattern="^(easy|medium|hard|mixed)$")
    practice_default_count: int | None = Field(None, ge=1, le=30)
    revision_default_count: int | None = Field(None, ge=5, le=30)
    practice_timer_enabled: bool | None = None
    revision_reminders: bool | None = None
    reminder_time: str | None = Field(None, pattern=r"^\d{2}:\d{2}$")
    email_notifications: bool | None = None
    processing_notifications: bool | None = None
    allow_llm_resource_context: bool | None = None


class DeleteAccountIn(BaseModel):
    password: str
    confirm: str = Field(pattern="^DELETE$")


def _clean_subjects(subjects: list[str]) -> list[str]:
    bad = [s for s in subjects if s not in taxonomy.SUBJECTS]
    if bad:
        raise HTTPException(422, f"Unknown subjects: {', '.join(bad)}")
    return list(dict.fromkeys(subjects))


@router.post("/onboarding")
def complete_onboarding(body: OnboardingIn, user: User = Depends(current_user_verified), db: Session = Depends(get_db)):
    p = user.profile
    p.target_exam, p.target_year, p.target_percentile = body.target_exam, body.target_year, body.target_percentile
    p.preferred_subjects = _clean_subjects(body.preferred_subjects)
    p.daily_study_minutes, p.daily_question_target = body.daily_study_minutes, body.daily_question_target
    p.study_preferences = {k: v for k, v in body.study_preferences.items() if k in {"study_time", "focus", "pace", "experience"}}
    p.onboarding_completed = True
    db.commit()
    return me_payload(db, user)


@router.get("/profile")
def get_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return me_payload(db, user)


@router.patch("/profile")
def update_profile(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = user.profile
    if body.full_name is not None:
        user.full_name = " ".join(body.full_name.split())
    for f in ("target_year", "daily_study_minutes", "daily_question_target", "bio"):
        v = getattr(body, f)
        if v is not None:
            setattr(p, f, v)
    if body.target_percentile is not None:
        p.target_percentile = body.target_percentile
    if body.clear_target_percentile:
        p.target_percentile = None
    if body.preferred_subjects is not None:
        p.preferred_subjects = _clean_subjects(body.preferred_subjects)
    if body.study_preferences is not None:
        p.study_preferences = {**(p.study_preferences or {}), **body.study_preferences}
    user.updated_at = datetime.utcnow()
    db.commit()
    return me_payload(db, user)


@router.post("/profile/avatar")
async def upload_avatar(file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    data = await file.read(2 * 1024**2 + 1)
    if len(data) > 2 * 1024**2:
        raise HTTPException(413, "Avatar must be 2 MB or smaller")
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(data))
        img.verify()
        img = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:
        raise HTTPException(422, "Please upload a PNG, JPEG or WebP image")
    img.thumbnail((256, 256))
    out = io.BytesIO()
    img.save(out, "WEBP", quality=88)
    key = f"avatars/{user.id}.webp"
    get_storage().put(key, out.getvalue())
    user.avatar_key = key
    user.updated_at = datetime.utcnow()
    db.commit()
    return me_payload(db, user)


@router.delete("/profile/avatar")
def delete_avatar(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.avatar_key:
        get_storage().delete(user.avatar_key)
        user.avatar_key = None
        db.commit()
    return me_payload(db, user)


@router.get("/profile/avatar")
def get_avatar(user: User = Depends(current_user_any)):
    if not user.avatar_key:
        raise HTTPException(404, "No avatar")
    return Response(get_storage().get(user.avatar_key), media_type="image/webp", headers={"Cache-Control": "private, max-age=3600"})


@router.patch("/settings/preferences")
def update_preferences(body: PreferencesIn, user: User = Depends(current_user_any), db: Session = Depends(get_db)):
    # Allowed before onboarding so the theme toggle works everywhere.
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(user.preference, k, v)
    db.commit()
    return me_payload(db, user)


@router.get("/exam-config")
def exam_config(db: Session = Depends(get_db)):
    row = db.scalar(select(ExamConfig).where(ExamConfig.exam == "CAT", ExamConfig.year == settings.cat_exam_year))
    at_time = settings.cat_exam_time
    if row:
        d, official, note = row.exam_date.date() if row.exam_date else None, row.is_official, row.note
        if row.exam_date and row.exam_date.time() != time.min:
            at_time = row.exam_date.time()  # stored as local exam time
    else:
        d, official = settings.cat_exam_date, settings.cat_exam_date_is_official
        note = "" if official else "Estimated date. CAT is usually held in late November; the official date is announced in the CAT notification."
    tz = ZoneInfo(settings.app_timezone)
    return {"exam": "CAT", "year": settings.cat_exam_year, "exam_date": d, "is_official": official, "note": note,
            # Absolute instant of the exam start, and the server clock so a wrong device clock does not skew the countdown.
            "exam_at": datetime.combine(d, at_time, tzinfo=tz).isoformat() if d else None,
            "server_now": datetime.now(tz).isoformat()}


@router.get("/taxonomy")
def get_taxonomy():
    return taxonomy.tree()


@router.get("/account/export")
def export_data(user: User = Depends(current_user), db: Session = Depends(get_db)):
    def rows(model, *order):
        out = []
        for r in db.scalars(select(model).where(model.user_id == user.id).order_by(*order)):
            out.append({c.name: getattr(r, c.name) for c in model.__table__.columns if c.name not in {"password_hash", "token_hash"}})
        return out

    payload = {
        "exported_at": datetime.utcnow().isoformat(),
        "account": me_payload(db, user),
        "resources": rows(Resource, Resource.created_at),
        "practice_sessions": rows(PracticeSession, PracticeSession.created_at),
        "attempts": rows(QuestionAttempt, QuestionAttempt.attempted_at),
        "daily_tasks": rows(DailyTask, DailyTask.due_date),
        "revisions": rows(RevisionTask, RevisionTask.due_date),
        "activity": rows(ActivityEvent, ActivityEvent.created_at),
    }
    data = json.dumps(payload, default=str, indent=2).encode()
    audit(db, "data_export", user.id)
    db.commit()
    return StreamingResponse(io.BytesIO(data), media_type="application/json",
                             headers={"Content-Disposition": 'attachment; filename="zenith-data-export.json"'})


@router.delete("/account")
def delete_account(body: DeleteAccountIn, request: Request, response: Response, user: User = Depends(current_user_any),
                   db: Session = Depends(get_db)):
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(400, "Password is incorrect")
    storage = get_storage()
    for r in db.scalars(select(Resource).where(Resource.user_id == user.id)):
        storage.delete(r.storage_key)
    if user.avatar_key:
        storage.delete(user.avatar_key)
    try:
        from app.services.vectors import delete_user_vectors

        delete_user_vectors(user.id)
    except Exception:
        pass
    audit(db, "account_deleted", user.id, client_ip(request))
    db.execute(delete(User).where(User.id == user.id))
    db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return {"ok": True}
