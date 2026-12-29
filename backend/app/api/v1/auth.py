from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import current_session, current_user_any
from app.core.ratelimit import auth_limiter, client_ip
from app.core.security import hash_password, hash_token, new_token, password_problems, verify_password
from app.db import get_db, utcnow
from app.models import AuthToken, Preference, Profile, User, UserSession
from app.services.activity import audit
from app.services import mailer, verification
from app.services.serializers import me_payload

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str
    confirm_password: str

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Enter your full name")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str
    remember: bool = True


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class EmailIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str
    password: str
    confirm_password: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str
    confirm_password: str


class ChangeEmailIn(BaseModel):
    new_email: EmailStr
    password: str


def _check_new_password(pw: str, confirm: str) -> None:
    if pw != confirm:
        raise HTTPException(422, "Passwords do not match")
    problems = password_problems(pw)
    if problems:
        raise HTTPException(422, "Password needs " + ", ".join(problems))


def _issue_token(db: Session, user: User, purpose: str, ttl: timedelta, payload: dict | None = None) -> str:
    # Invalidate earlier unused tokens of the same purpose.
    for t in db.scalars(select(AuthToken).where(AuthToken.user_id == user.id, AuthToken.purpose == purpose, AuthToken.used_at.is_(None))):
        t.used_at = utcnow()
    raw = new_token()
    db.add(AuthToken(user_id=user.id, purpose=purpose, token_hash=hash_token(raw), payload=payload or {}, expires_at=utcnow() + ttl))
    return raw


def _consume_token(db: Session, raw: str, purpose: str) -> AuthToken:
    tok = db.scalar(select(AuthToken).where(AuthToken.token_hash == hash_token(raw), AuthToken.purpose == purpose))
    if not tok or tok.used_at or tok.expires_at < utcnow():
        raise HTTPException(400, "This link is invalid or has expired. Please request a new one.")
    tok.used_at = utcnow()
    return tok


def _start_session(db: Session, user: User, request: Request, response: Response, remember: bool = True) -> None:
    raw = new_token()
    ttl = timedelta(days=settings.session_ttl_days if remember else 1)
    db.add(UserSession(user_id=user.id, token_hash=hash_token(raw), user_agent=(request.headers.get("user-agent") or "")[:400],
                       ip_address=client_ip(request), expires_at=utcnow() + ttl))
    response.set_cookie(settings.session_cookie_name, raw, max_age=int(ttl.total_seconds()) if remember else None,
                        httponly=True, secure=settings.cookie_secure, samesite="lax", path="/")


@router.post("/register", status_code=201, dependencies=[Depends(auth_limiter)])
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    _check_new_password(body.password, body.confirm_password)
    email = body.email.lower()
    existing = db.scalar(select(User).where(User.email == email))
    if existing:
        # Registering again with an unverified address and the same password is treated as "send me the link
        # again", so a failed first email never forces a second account. Anything else is refused.
        if (existing.email_verified_at or not settings.require_email_verification
                or not existing.is_active or not verify_password(body.password, existing.password_hash)):
            raise HTTPException(409, "An account with this email already exists. Try logging in instead.")
        _start_session(db, existing, request, response)
        audit(db, "register_repeat", existing.id, client_ip(request))
        db.commit()
        delivery = None
        if verification.cooldown_remaining(db, existing) == 0:
            delivery = verification.send_verification(db, existing)
        response.status_code = 200
        return {**me_payload(db, existing), "verification": verification.status_payload(db, existing),
                "resent": delivery is not None}

    user = User(email=email, full_name=body.full_name, password_hash=hash_password(body.password),
                storage_quota_bytes=settings.default_storage_quota_bytes)
    user.profile = Profile(target_exam="CAT", target_year=settings.cat_exam_year)
    user.preference = Preference()
    db.add(user)
    db.flush()
    if not settings.require_email_verification:
        user.email_verified_at = utcnow()
    _start_session(db, user, request, response)
    audit(db, "register", user.id, client_ip(request))
    db.commit()  # the account exists even if the email below fails; the user can resend from /verify-email
    if settings.require_email_verification:
        verification.send_verification(db, user)
    return {**me_payload(db, user), "verification": verification.status_payload(db, user)}


@router.post("/login", dependencies=[Depends(auth_limiter)])
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash) or not user.is_active:
        audit(db, "login_failed", user.id if user else None, client_ip(request), email=body.email.lower())
        db.commit()
        raise HTTPException(401, "Incorrect email or password")
    _start_session(db, user, request, response, body.remember)
    audit(db, "login", user.id, client_ip(request))
    db.commit()
    return me_payload(db, user)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    raw = request.cookies.get(settings.session_cookie_name)
    if raw:
        sess = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(raw)))
        if sess and not sess.revoked_at:
            sess.revoked_at = utcnow()
            audit(db, "logout", sess.user_id, client_ip(request))
            db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user_any), db: Session = Depends(get_db)):
    return me_payload(db, user)


@router.post("/verify-email", dependencies=[Depends(auth_limiter)])
def verify_email(body: TokenIn, request: Request, db: Session = Depends(get_db)):
    try:
        user = verification.consume_verification(db, body.token)
    except verification.TokenProblem as e:
        audit(db, "email_verify_failed", None, client_ip(request), reason=e.code)
        db.commit()
        return JSONResponse({"detail": e.message, "code": e.code}, status_code=400)
    audit(db, "email_verified", user.id, client_ip(request))
    db.commit()
    return {"ok": True, "email": user.email}


@router.get("/verification-status")
def verification_status(user: User = Depends(current_user_any), db: Session = Depends(get_db)):
    return verification.status_payload(db, user)


@router.post("/resend-verification", dependencies=[Depends(auth_limiter)])
def resend_verification(request: Request, user: User = Depends(current_user_any), db: Session = Depends(get_db)):
    if user.email_verified_at:
        return {**verification.status_payload(db, user), "code": "already_verified"}
    wait = verification.cooldown_remaining(db, user)
    if wait:
        return JSONResponse({"detail": f"Please wait {wait} seconds before requesting another email.", "code": "cooldown",
                             "cooldown_seconds": wait}, status_code=429, headers={"Retry-After": str(wait)})
    if verification.hourly_count(db, user) >= settings.verification_resend_hourly_limit:
        return JSONResponse({"detail": "Too many verification emails in the last hour. Please try again later.",
                             "code": "hourly_limit", "cooldown_seconds": 600}, status_code=429, headers={"Retry-After": "600"})
    row = verification.send_verification(db, user)
    audit(db, "verification_resent", user.id, client_ip(request), status=row.status)
    db.commit()
    payload = verification.status_payload(db, user)
    if row.status in mailer.ACCEPTED:
        return {**payload, "code": row.status}
    code = "not_configured" if row.status == "not_configured" else "send_failed"
    return JSONResponse({**jsonable(payload), "detail": verification.STATUS_MESSAGES[row.status], "code": code},
                        status_code=503 if row.status == "not_configured" or row.error_code in {"network", "auth"} else 502)


class PendingEmailIn(BaseModel):
    new_email: EmailStr
    password: str


@router.post("/change-pending-email", dependencies=[Depends(auth_limiter)])
def change_pending_email(body: PendingEmailIn, request: Request, user: User = Depends(current_user_any), db: Session = Depends(get_db)):
    """Fix a mistyped address before verification. Verified accounts use /change-email (confirmation to the new address)."""
    if user.email_verified_at:
        raise HTTPException(400, "Your email is already verified. Change it from Settings instead.")
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(400, "Password is incorrect")
    new = body.new_email.lower()
    if new == user.email:
        raise HTTPException(400, "That is already your email address.")
    if db.scalar(select(User).where(User.email == new)):
        raise HTTPException(409, "That email is already in use")
    old = user.email
    user.email = new
    for tok in db.scalars(select(AuthToken).where(AuthToken.user_id == user.id, AuthToken.purpose == "verify_email", AuthToken.used_at.is_(None))):
        tok.used_at = utcnow()  # links sent to the old address must not verify the new one
        tok.payload = {**(tok.payload or {}), "email_changed": True}
    audit(db, "pending_email_changed", user.id, client_ip(request), old=old, new=new)
    db.commit()
    verification.send_verification(db, user)
    return {**me_payload(db, user), "verification": verification.status_payload(db, user)}


@router.post("/forgot-password", dependencies=[Depends(auth_limiter)])
def forgot_password(body: EmailIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user and user.is_active:
        raw = _issue_token(db, user, "reset_password", timedelta(minutes=settings.password_reset_ttl_minutes))
        db.commit()
        link = f"{settings.frontend_url}/reset-password?token={raw}"
        mins = settings.password_reset_ttl_minutes
        verification.deliver(db, user.id, "reset_password", user.email, "Reset your Zenith password",
                             f"Hi {user.full_name},\n\nReset your password using this link:\n{link}\n\n"
                             f"It expires in {mins} minutes. If you did not request this, ignore this email.",
                             mailer.branded_html("Reset your password", f"Hi {user.full_name}, use the button below to choose a new password.",
                                                 "Reset password", link, f"This link expires in {mins} minutes. If you did not request it, ignore this email."))
        audit(db, "password_reset_requested", user.id, client_ip(request))
        db.commit()
    # Same response whether or not the account exists (no account enumeration).
    return {"ok": True}


@router.post("/reset-password", dependencies=[Depends(auth_limiter)])
def reset_password(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    _check_new_password(body.password, body.confirm_password)
    tok = _consume_token(db, body.token, "reset_password")
    user = db.get(User, tok.user_id)
    user.password_hash = hash_password(body.password)
    if not user.email_verified_at:
        user.email_verified_at = utcnow()  # proved control of the mailbox
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))):
        s.revoked_at = utcnow()
    audit(db, "password_reset", user.id, client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/change-password")
def change_password(body: ChangePasswordIn, request: Request, sess: UserSession = Depends(current_session),
                    user: User = Depends(current_user_any), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    _check_new_password(body.new_password, body.confirm_password)
    user.password_hash = hash_password(body.new_password)
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None), UserSession.id != sess.id)):
        s.revoked_at = utcnow()
    audit(db, "password_changed", user.id, client_ip(request))
    db.commit()
    return {"ok": True, "message": "Password updated. Other sessions were signed out."}


@router.post("/change-email")
def change_email(body: ChangeEmailIn, user: User = Depends(current_user_any), db: Session = Depends(get_db)):
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(400, "Password is incorrect")
    new = body.new_email.lower()
    if db.scalar(select(User).where(User.email == new)):
        raise HTTPException(409, "That email is already in use")
    raw = _issue_token(db, user, "change_email", timedelta(hours=24), {"new_email": new})
    db.commit()
    link = f"{settings.frontend_url}/verify-email?token={raw}&kind=change"
    row = verification.deliver(db, user.id, "change_email", new, "Confirm your new Zenith email",
                               f"Confirm this address for your Zenith account:\n{link}\n\nThe link expires in 24 hours.",
                               mailer.branded_html("Confirm your new email", "Confirm this address for your Zenith account.",
                                                   "Confirm email", link, "The link expires in 24 hours."))
    db.commit()
    if row.status not in mailer.ACCEPTED:
        raise HTTPException(503, verification.STATUS_MESSAGES[row.status])
    if row.status == "logged":
        return {"ok": True, "message": "Development mode: the confirmation link was printed in the API server log."}
    return {"ok": True, "message": f"Confirmation email accepted for delivery to {new}. Your email changes once you open the link."}


@router.post("/confirm-email-change")
def confirm_email_change(body: TokenIn, db: Session = Depends(get_db)):
    tok = _consume_token(db, body.token, "change_email")
    user = db.get(User, tok.user_id)
    new = tok.payload.get("new_email")
    if db.scalar(select(User).where(User.email == new, User.id != user.id)):
        raise HTTPException(409, "That email is already in use")
    old = user.email
    user.email = new
    user.email_verified_at = utcnow()
    audit(db, "email_changed", user.id, old=old, new=new)
    db.commit()
    return {"ok": True, "email": new}


@router.get("/sessions")
def list_sessions(sess: UserSession = Depends(current_session), db: Session = Depends(get_db)):
    rows = db.scalars(select(UserSession).where(UserSession.user_id == sess.user_id, UserSession.revoked_at.is_(None),
                                                UserSession.expires_at > utcnow()).order_by(UserSession.last_seen_at.desc()))
    return [{"id": s.id, "user_agent": s.user_agent, "ip_address": s.ip_address, "created_at": s.created_at,
             "last_seen_at": s.last_seen_at, "current": s.id == sess.id} for s in rows]


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: str, sess: UserSession = Depends(current_session), db: Session = Depends(get_db)):
    target = db.get(UserSession, session_id)
    if not target or target.user_id != sess.user_id:
        raise HTTPException(404, "Session not found")
    target.revoked_at = utcnow()
    db.commit()
    return {"ok": True}


@router.post("/sessions/revoke-others")
def revoke_others(sess: UserSession = Depends(current_session), db: Session = Depends(get_db)):
    n = 0
    for s in db.scalars(select(UserSession).where(UserSession.user_id == sess.user_id, UserSession.revoked_at.is_(None), UserSession.id != sess.id)):
        s.revoked_at = utcnow()
        n += 1
    db.commit()
    return {"ok": True, "revoked": n}


def jsonable(d: dict) -> dict:
    from fastapi.encoders import jsonable_encoder

    return jsonable_encoder(d)
