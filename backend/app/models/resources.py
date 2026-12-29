from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, new_id, utcnow

RESOURCE_STATUSES = [
    "uploaded", "queued", "preprocessing", "extracting", "ocr_processing", "structuring",
    "embedding", "indexing", "completed", "failed", "needs_review",
]


class ResourceFolder(Base):
    __tablename__ = "resource_folders"
    __table_args__ = (UniqueConstraint("user_id", "parent_id", "name"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("resource_folders.id", ondelete="CASCADE"), nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class UploadSession(Base):
    """Resumable chunked upload. Bytes are reserved against the quota at init time."""

    __tablename__ = "upload_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    folder_id: Mapped[str | None] = mapped_column(ForeignKey("resource_folders.id", ondelete="SET NULL"), nullable=True)
    filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    chunk_size: Mapped[int] = mapped_column(Integer)
    total_parts: Mapped[int] = mapped_column(Integer)
    received_parts: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | completed | aborted
    resource_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class Resource(Base):
    __tablename__ = "resources"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    folder_id: Mapped[str | None] = mapped_column(ForeignKey("resource_folders.id", ondelete="SET NULL"), nullable=True)
    filename: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))  # pdf | docx | txt | image
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    checksum_sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(400))
    status: Mapped[str] = mapped_column(String(20), default="uploaded", index=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ocr_status: Mapped[str] = mapped_column(String(20), default="not_required")  # not_required|done|partial|unavailable
    failed_pages: Mapped[list] = mapped_column(JSON, default=list)
    low_confidence_pages: Mapped[list] = mapped_column(JSON, default=list)
    scope: Mapped[str] = mapped_column(String(20), default="unknown")  # cat | mixed | outside_scope | unknown
    classification: Mapped[dict] = mapped_column(JSON, default=dict)  # subject/chapter/subtopic distribution
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Plain-language explanation of a Needs Review or Failed result (what was found, what to check).
    status_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    processing_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class DocumentPage(Base):
    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("resource_id", "page_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    resource_id: Mapped[str] = mapped_column(ForeignKey("resources.id", ondelete="CASCADE"), index=True)
    page_number: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(20))  # digital | ocr | handwriting | math_ocr | ai_vision | text | corrected | none
    text: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | low_confidence | failed | corrected
    content_type: Mapped[str | None] = mapped_column(String(20), nullable=True)  # printed | handwriting | math | table | mixed | empty
    lines: Mapped[list | None] = mapped_column(JSON, nullable=True)  # [{text, conf, kind}] for highlighting low-confidence lines
    original_text: Mapped[str | None] = mapped_column(Text, nullable=True)  # OCR output kept when the student corrects a page
    blocks: Mapped[list | None] = mapped_column(JSON, nullable=True)  # [{kind, text, number?, options?}] from structure.segment
    ocr_meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # engine, preprocessing steps, notes, flagged lines
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    resource_id: Mapped[str] = mapped_column(ForeignKey("resources.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    page_start: Mapped[int] = mapped_column(Integer)
    page_end: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(String(300), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    topic_code: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    topic_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    in_scope: Mapped[bool] = mapped_column(default=True)
    # CAT concepts detected in this passage: [{id, name, topic, score, evidence}]; used to ground practice questions.
    concepts: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Structure of the passage: {"questions": n, "formulas": n, "kinds": [...]} for display and retrieval.
    structure: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    indexed: Mapped[bool] = mapped_column(default=False)


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    resource_id: Mapped[str] = mapped_column(ForeignKey("resources.id", ondelete="CASCADE"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|succeeded|failed
    stage: Mapped[str] = mapped_column(String(30), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    log: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
