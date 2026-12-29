from __future__ import annotations

from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_token
from app.db import get_db, utcnow
from app.models import User, UserSession


def _session_from_request(request: Request, db: Session) -> UserSession | None:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:]
    if not token:
        return None
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    if not sess or sess.revoked_at or sess.expires_at < utcnow():
        return None
    return sess


def current_session(request: Request, db: Session = Depends(get_db)) -> UserSession:
    sess = _session_from_request(request, db)
    if not sess:
        raise HTTPException(401, "Not authenticated")
    now = utcnow()
    if now - sess.last_seen_at > timedelta(minutes=5):
        sess.last_seen_at = now
        db.commit()
    return sess


def current_user_any(sess: UserSession = Depends(current_session), db: Session = Depends(get_db)) -> User:
    """Authenticated user, regardless of verification / onboarding state."""
    user = db.get(User, sess.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "Not authenticated")
    return user


def current_user_verified(user: User = Depends(current_user_any)) -> User:
    if settings.require_email_verification and not user.email_verified_at:
        raise HTTPException(403, "Email not verified")
    return user


def current_user(user: User = Depends(current_user_verified)) -> User:
    """Verified user who has completed onboarding: required for all application APIs."""
    if not user.profile or not user.profile.onboarding_completed:
        raise HTTPException(403, "Onboarding not completed")
    return user
