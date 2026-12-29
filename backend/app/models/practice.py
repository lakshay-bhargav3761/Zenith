from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, new_id, utcnow


class TaxonomyVersion(Base):
    __tablename__ = "taxonomy_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    version: Mapped[str] = mapped_column(String(20), unique=True)
    exam_year: Mapped[int] = mapped_column(Integer)
    source_note: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Topic(Base):
    """A subtopic node of the CAT taxonomy. code = SUBJECT.CHAPTER.SUBTOPIC."""

    __tablename__ = "topics"
    __table_args__ = (UniqueConstraint("version_id", "code"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    version_id: Mapped[str] = mapped_column(ForeignKey("taxonomy_versions.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(60), index=True)
    subject: Mapped[str] = mapped_column(String(10), index=True)
    chapter_code: Mapped[str] = mapped_column(String(40))
    chapter: Mapped[str] = mapped_column(String(80))
    subtopic: Mapped[str] = mapped_column(String(120))
    provenance: Mapped[str] = mapped_column(String(20))  # official | inferred
    keywords: Mapped[list] = mapped_column(JSON, default=list)


class PracticeSession(Base):
    __tablename__ = "practice_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(10))
    topic_codes: Mapped[list] = mapped_column(JSON, default=list)
    difficulty: Mapped[str] = mapped_column(String(10))
    mode: Mapped[str] = mapped_column(String(10))  # custom | adaptive | revision | retry | similar
    requested_count: Mapped[int] = mapped_column(Integer)
    timer_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(15), default="ready")  # ready | in_progress | completed
    generator: Mapped[str] = mapped_column(String(80))  # e.g. llm:claude-opus-5-5 | template:qa-v1
    source_resource_ids: Mapped[list] = mapped_column(JSON, default=list)
    retrieval: Mapped[dict] = mapped_column(JSON, default=dict)  # chunks used + scores
    generation_report: Mapped[dict] = mapped_column(JSON, default=dict)  # rejected/flagged counts
    parent_session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    elapsed_seconds: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Focus Mode: set while this is the student's active session (navigation is locked to it), cleared on submit or exit.
    # Sessions left unfinished before Focus Mode existed have no value and never lock the workspace.
    focus_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)  # question the student was on
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PracticeGroup(Base):
    """Shared context for a DILR set or an RC passage."""

    __tablename__ = "practice_groups"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("practice_sessions.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # dilr_set | rc_passage
    title: Mapped[str] = mapped_column(String(200))
    context: Mapped[str] = mapped_column(Text)  # markdown, may contain tables
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    order: Mapped[int] = mapped_column(Integer, default=0)


class PracticeQuestion(Base):
    __tablename__ = "practice_questions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("practice_sessions.id", ondelete="CASCADE"), index=True)
    group_id: Mapped[str | None] = mapped_column(ForeignKey("practice_groups.id", ondelete="CASCADE"), nullable=True)
    order: Mapped[int] = mapped_column(Integer)
    subject: Mapped[str] = mapped_column(String(10))
    topic_code: Mapped[str] = mapped_column(String(60), index=True)
    difficulty: Mapped[str] = mapped_column(String(10))
    qtype: Mapped[str] = mapped_column(String(10))  # mcq | tita
    stem: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON, default=list)
    correct_answer: Mapped[str] = mapped_column(String(200))
    explanation: Mapped[str] = mapped_column(Text)
    formulas: Mapped[list] = mapped_column(JSON, default=list)
    source_refs: Mapped[list] = mapped_column(JSON, default=list)
    validation: Mapped[dict] = mapped_column(JSON, default=dict)
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    # Concept, tested skill, template id, difficulty rubric result and duplicate checks (see services/concepts.py).
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PracticeResponse(Base):
    """In-progress answer state for a practice question (draft until the session is submitted)."""

    __tablename__ = "practice_responses"
    __table_args__ = (UniqueConstraint("session_id", "question_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("practice_sessions.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("practice_questions.id", ondelete="CASCADE"))
    answer: Mapped[str | None] = mapped_column(String(200), nullable=True)
    marked_for_review: Mapped[bool] = mapped_column(Boolean, default=False)
    visited: Mapped[bool] = mapped_column(Boolean, default=False)
    time_seconds: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class QuestionAttempt(Base):
    """Final, evaluated attempt. Source of truth for performance, weak areas and analytics."""

    __tablename__ = "question_attempts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(10))  # practice | pyq
    practice_session_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    practice_question_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    pyq_question_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    subject: Mapped[str] = mapped_column(String(10), index=True)
    topic_code: Mapped[str] = mapped_column(String(60), index=True)
    difficulty: Mapped[str] = mapped_column(String(10))
    selected_answer: Mapped[str | None] = mapped_column(String(200), nullable=True)
    correct_answer: Mapped[str] = mapped_column(String(200))
    outcome: Mapped[str] = mapped_column(String(12))  # correct | incorrect | unattempted
    time_seconds: Mapped[int] = mapped_column(Integer, default=0)
    attempted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True)


class Bookmark(Base):
    __tablename__ = "bookmarks"
    __table_args__ = (UniqueConstraint("user_id", "question_kind", "question_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    question_kind: Mapped[str] = mapped_column(String(10))  # practice | pyq
    question_id: Mapped[str] = mapped_column(String(36))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PyqYear(Base):
    __tablename__ = "pyq_years"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    year: Mapped[int] = mapped_column(Integer, unique=True)
    source_note: Mapped[str] = mapped_column(Text, default="")


class PyqSlot(Base):
    __tablename__ = "pyq_slots"
    __table_args__ = (UniqueConstraint("year_id", "slot_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    year_id: Mapped[str] = mapped_column(ForeignKey("pyq_years.id", ondelete="CASCADE"), index=True)
    slot_number: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(40))
    verification: Mapped[str] = mapped_column(String(20))  # verified | reconstructed
    is_complete: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(Text)
    license_note: Mapped[str] = mapped_column(Text, default="")


class PyqGroup(Base):
    __tablename__ = "pyq_groups"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    slot_id: Mapped[str] = mapped_column(ForeignKey("pyq_slots.id", ondelete="CASCADE"), index=True)
    subject: Mapped[str] = mapped_column(String(10))
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    context: Mapped[str] = mapped_column(Text)
    order: Mapped[int] = mapped_column(Integer)


class PyqQuestion(Base):
    __tablename__ = "pyq_questions"
    __table_args__ = (UniqueConstraint("slot_id", "subject", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    slot_id: Mapped[str] = mapped_column(ForeignKey("pyq_slots.id", ondelete="CASCADE"), index=True)
    group_id: Mapped[str | None] = mapped_column(ForeignKey("pyq_groups.id", ondelete="CASCADE"), nullable=True)
    subject: Mapped[str] = mapped_column(String(10), index=True)
    number: Mapped[int] = mapped_column(Integer)  # original order within the section
    topic_code: Mapped[str] = mapped_column(String(60), index=True)
    difficulty: Mapped[str] = mapped_column(String(10), default="medium")
    qtype: Mapped[str] = mapped_column(String(10))
    stem: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON, default=list)
    correct_answer: Mapped[str] = mapped_column(String(200))
    solution: Mapped[str] = mapped_column(Text, default="")
    is_reconstructed: Mapped[bool] = mapped_column(Boolean, default=False)
    answer_key_source: Mapped[str] = mapped_column(String(200), default="")


class PyqResponse(Base):
    """Mark-for-review / draft state for a PYQ question, per user."""

    __tablename__ = "pyq_responses"
    __table_args__ = (UniqueConstraint("user_id", "question_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("pyq_questions.id", ondelete="CASCADE"))
    marked_for_review: Mapped[bool] = mapped_column(Boolean, default=False)
    last_score: Mapped[float | None] = mapped_column(Float, nullable=True)
