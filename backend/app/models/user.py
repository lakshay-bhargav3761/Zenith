from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, new_id, utcnow


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(200))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    avatar_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    storage_quota_bytes: Mapped[int] = mapped_column(Integer, default=5 * 1024**3)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    profile: Mapped["Profile"] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")
    preference: Mapped["Preference"] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")


class Profile(Base):
    __tablename__ = "profiles"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    target_exam: Mapped[str] = mapped_column(String(40), default="CAT")
    target_year: Mapped[int] = mapped_column(Integer, default=2027)
    target_percentile: Mapped[float | None] = mapped_column(nullable=True)
    preferred_subjects: Mapped[list] = mapped_column(JSON, default=list)
    daily_study_minutes: Mapped[int] = mapped_column(Integer, default=120)
    daily_question_target: Mapped[int] = mapped_column(Integer, default=30)
    study_preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, default=False)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 30-day study streak reward: when it was first earned (permanent) and when the student was told about it (once).
    streak_reward_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    streak_reward_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    user: Mapped[User] = relationship(back_populates="profile")


class Preference(Base):
    __tablename__ = "preferences"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    theme: Mapped[str] = mapped_column(String(10), default="dark")  # dark | light | system
    reduced_motion: Mapped[bool] = mapped_column(Boolean, default=False)
    practice_default_difficulty: Mapped[str] = mapped_column(String(10), default="mixed")
    practice_default_count: Mapped[int] = mapped_column(Integer, default=10)
    revision_default_count: Mapped[int | None] = mapped_column(Integer, nullable=True)  # empty = 10
    practice_timer_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    revision_reminders: Mapped[bool] = mapped_column(Boolean, default=True)
    reminder_time: Mapped[str] = mapped_column(String(5), default="08:00")
    email_notifications: Mapped[bool] = mapped_column(Boolean, default=True)
    processing_notifications: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_llm_resource_context: Mapped[bool] = mapped_column(Boolean, default=True)
    user: Mapped[User] = relationship(back_populates="preference")


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_agent: Mapped[str | None] = mapped_column(String(400), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuthToken(Base):
    """Single-use tokens for email verification, password reset and email change."""

    __tablename__ = "auth_tokens"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(30))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ExamConfig(Base):
    """Configurable exam metadata; update when the official notification is released."""

    __tablename__ = "exam_configs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    exam: Mapped[str] = mapped_column(String(20))
    year: Mapped[int] = mapped_column(Integer)
    exam_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_official: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(Text, default="")


class EmailDelivery(Base):
    """One outgoing email and what the provider said about it. Never stores message bodies or tokens.

    status: accepted (provider took it) | failed (provider rejected or unreachable) | not_configured
    (no provider) | logged (development console only) | delivered | bounced | complained | delayed
    (the last four come from provider webhooks).
    """

    __tablename__ = "email_deliveries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True)
    purpose: Mapped[str] = mapped_column(String(30), index=True)
    recipient: Mapped[str] = mapped_column(String(320))
    provider: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), index=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(200), index=True, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
