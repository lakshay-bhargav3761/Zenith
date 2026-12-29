"""CAT previous-year paper archive: exam sessions, source documents, import jobs and extraction drafts.

Documents are kept apart from question records. A document describes one PDF (where it came from, what it contains,
how far it has been checked and whether Zenith may store it). Questions reach the practice bank only after an
administrator approves extracted drafts from a document Zenith is permitted to reproduce.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, new_id, utcnow

# How trustworthy the document's content is.
VERIFICATION = ("verified_source", "third_party_copy", "memory_based", "partial", "reconstructed", "unverified", "rejected")
# Whether Zenith may keep and serve the file (and therefore its questions).
PERMISSION = ("rehost_permitted", "link_only", "permission_pending", "not_permitted")
DOC_TYPES = ("full_paper", "section_paper", "paper_with_solutions", "section_with_solutions", "answer_key")
COMPLETENESS = ("complete", "partial", "unknown")


class PyqSession(Base):
    """One CAT examination slot that actually took place (independent of whether any paper is available)."""

    __tablename__ = "pyq_sessions"
    __table_args__ = (UniqueConstraint("year", "slot_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    year: Mapped[int] = mapped_column(Integer, index=True)
    slot_number: Mapped[int] = mapped_column(Integer)
    exam_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    time_window: Mapped[str | None] = mapped_column(String(40), nullable=True)
    date_source: Mapped[str] = mapped_column(Text, default="")
    note: Mapped[str] = mapped_column(Text, default="")


class PyqDocument(Base):
    __tablename__ = "pyq_documents"
    __table_args__ = (UniqueConstraint("source_url"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    year: Mapped[int] = mapped_column(Integer, index=True)
    slot_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    subject: Mapped[str | None] = mapped_column(String(10), nullable=True)  # None = whole paper
    doc_type: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(200))
    file_name: Mapped[str] = mapped_column(String(160))  # e.g. CAT_2024_SLOT_1.pdf
    publisher: Mapped[str] = mapped_column(String(80))
    source_url: Mapped[str] = mapped_column(Text)
    source_page_url: Mapped[str] = mapped_column(Text, default="")
    verification: Mapped[str] = mapped_column(String(20))
    verification_note: Mapped[str] = mapped_column(Text, default="")
    permission: Mapped[str] = mapped_column(String(20), default="permission_pending")
    license_note: Mapped[str] = mapped_column(Text, default="")
    storage_key: Mapped[str | None] = mapped_column(String(300), nullable=True)  # only when rehosting is permitted
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pdf_title: Mapped[str] = mapped_column(String(300), default="")
    text_layer: Mapped[str] = mapped_column(String(10), default="unknown")  # full | partial | none | unknown
    question_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expected_questions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section_counts: Mapped[dict] = mapped_column(JSON, default=dict)
    completeness: Mapped[str] = mapped_column(String(10), default="unknown")
    completeness_checked: Mapped[bool] = mapped_column(Boolean, default=False)
    has_answer_key: Mapped[bool] = mapped_column(Boolean, default=False)
    answer_key_kind: Mapped[str] = mapped_column(String(20), default="none")  # none | official | third_party
    has_solutions: Mapped[bool] = mapped_column(Boolean, default=False)
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    downloaded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class PyqImportJob(Base):
    __tablename__ = "pyq_import_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    requested_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("pyq_documents.id", ondelete="SET NULL"), nullable=True)
    request: Mapped[dict] = mapped_column(JSON, default=dict)  # what the administrator entered
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|done|duplicate|failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    log: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class PyqDraftQuestion(Base):
    """A question extracted from a document, waiting for review. Never shown to students until approved."""

    __tablename__ = "pyq_draft_questions"
    __table_args__ = (UniqueConstraint("document_id", "subject", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(ForeignKey("pyq_documents.id", ondelete="CASCADE"), index=True)
    subject: Mapped[str] = mapped_column(String(10))
    number: Mapped[int] = mapped_column(Integer)  # original order within the section
    qtype: Mapped[str] = mapped_column(String(10))  # mcq | tita
    stem: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON, default=list)
    group_key: Mapped[str | None] = mapped_column(String(40), nullable=True)  # shared passage / DILR set
    group_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)
    group_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_number: Mapped[int] = mapped_column(Integer)
    source_question_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    topic_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    topic_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    correct_answer: Mapped[str | None] = mapped_column(String(200), nullable=True)
    answer_kind: Mapped[str] = mapped_column(String(20), default="none")  # none | official | third_party
    solution: Mapped[str] = mapped_column(Text, default="")
    extraction: Mapped[str] = mapped_column(String(10), default="text")  # text | ocr
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=True)
    review_note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | approved | rejected
    question_id: Mapped[str | None] = mapped_column(ForeignKey("pyq_questions.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class PyqQuestionSource(Base):
    """Provenance of a published PYQ question: which document and page it came from and how its answer is known."""

    __tablename__ = "pyq_question_sources"
    question_id: Mapped[str] = mapped_column(ForeignKey("pyq_questions.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("pyq_documents.id", ondelete="RESTRICT"), index=True)
    page_number: Mapped[int] = mapped_column(Integer)
    source_question_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    answer_kind: Mapped[str] = mapped_column(String(20), default="none")
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PyqPaperStatus(Base):
    """A student's own status for a paper solved outside Zenith (papers that open at their publisher's website)."""

    __tablename__ = "pyq_paper_status"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    slot_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(20))  # in_progress | completed (no row = not attempted)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
