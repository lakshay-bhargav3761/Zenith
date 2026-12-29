"""Administrator tools for the CAT paper archive: imports, corrections, publication, question review, coverage.

Access follows the other admin tools: in production only accounts listed in ADMIN_EMAILS (others get 404).
"""
from __future__ import annotations


from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, HttpUrl, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.admin import require_admin
from app.db import get_db
from app.models import PyqDocument, PyqDraftQuestion, PyqImportJob, PyqSession, User
from app.models.pyq_archive import COMPLETENESS, DOC_TYPES, PERMISSION, VERIFICATION
from app.services import pyq_archive as pa
from app.services import taxonomy

router = APIRouter(prefix="/admin/pyq", tags=["admin"])



class ImportIn(BaseModel):
    source_url: HttpUrl
    source_page_url: HttpUrl | None = None
    year: int = Field(ge=pa.FIRST_YEAR, le=pa.LAST_YEAR)
    slot_number: int | None = Field(None, ge=1, le=3)
    subject: str | None = Field(None, pattern="^(VARC|DILR|QA)$")
    doc_type: str = Field(pattern="^(" + "|".join(DOC_TYPES) + ")$")
    publisher: str = Field(min_length=2, max_length=80)
    verification: str = Field(pattern="^(verified_source|third_party_copy|memory_based|partial|reconstructed|unverified)$")
    permission: str = Field(pattern="^(" + "|".join(PERMISSION) + ")$")
    license_note: str = Field(min_length=10, max_length=2000, description="Who granted what, or why permission is unclear")
    has_answer_key: bool = False
    answer_key_kind: str = Field("none", pattern="^(none|official|third_party)$")
    has_solutions: bool = False
    title: str | None = Field(None, max_length=200)
    note: str | None = Field(None, max_length=2000)

    @model_validator(mode="after")
    def _check(self):
        if self.permission == "rehost_permitted" and len(self.license_note.strip()) < 20:
            raise ValueError("Describe the permission you hold to store this file (who granted it and how).")
        if self.answer_key_kind == "official" and self.verification != "verified_source":
            raise ValueError("An answer key can only be marked official when the document is a verified source.")
        return self


def job_out(j: PyqImportJob) -> dict:
    return {"id": j.id, "status": j.status, "attempts": j.attempts, "error": j.error, "log": j.log, "request": j.request,
            "document_id": j.document_id, "created_at": j.created_at, "updated_at": j.updated_at}


@router.post("/imports", status_code=202)
def create_import(body: ImportIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    if body.year in range(pa.FIRST_YEAR, pa.LAST_YEAR + 1) and body.slot_number:
        if not db.scalar(select(PyqSession.id).where(PyqSession.year == body.year, PyqSession.slot_number == body.slot_number)):
            raise HTTPException(422, f"CAT {body.year} had no slot {body.slot_number}.")
    url = str(body.source_url)
    if existing := db.scalar(select(PyqDocument).where(PyqDocument.source_url == url)):
        raise HTTPException(409, f"This link is already in the archive as {existing.file_name}.")
    job = PyqImportJob(requested_by=user.id, request=body.model_dump(mode="json"), log=[])
    db.add(job)
    db.commit()
    from app.worker import enqueue_pyq_import

    enqueue_pyq_import(job.id)
    return job_out(job)


@router.get("/imports")
def list_imports(status: str | None = None, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = select(PyqImportJob).order_by(PyqImportJob.created_at.desc()).limit(100)
    if status:
        stmt = stmt.where(PyqImportJob.status == status)
    return [job_out(j) for j in db.scalars(stmt)]


@router.post("/imports/{job_id}/retry", status_code=202)
def retry_import(job_id: str, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    job = db.get(PyqImportJob, job_id)
    if not job:
        raise HTTPException(404, "Import not found")
    if job.status not in ("failed",):
        raise HTTPException(409, "Only failed imports can be retried.")
    job.status = "queued"
    db.commit()
    from app.worker import enqueue_pyq_import

    enqueue_pyq_import(job.id)
    return job_out(job)


def admin_doc_out(d: PyqDocument) -> dict:
    return {c.name: getattr(d, c.name) for c in PyqDocument.__table__.columns}


@router.get("/documents")
def list_documents(year: int | None = None, published: bool | None = None, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = select(PyqDocument).order_by(PyqDocument.year.desc(), PyqDocument.slot_number, PyqDocument.publisher)
    if year:
        stmt = stmt.where(PyqDocument.year == year)
    if published is not None:
        stmt = stmt.where(PyqDocument.published.is_(published))
    return [admin_doc_out(d) for d in db.scalars(stmt)]


class DocPatch(BaseModel):
    title: str | None = Field(None, max_length=200)
    slot_number: int | None = Field(None, ge=1, le=3)
    subject: str | None = Field(None, pattern="^(VARC|DILR|QA)$")
    doc_type: str | None = Field(None, pattern="^(" + "|".join(DOC_TYPES) + ")$")
    verification: str | None = Field(None, pattern="^(" + "|".join(VERIFICATION) + ")$")
    verification_note: str | None = Field(None, max_length=4000)
    permission: str | None = Field(None, pattern="^(" + "|".join(PERMISSION) + ")$")
    license_note: str | None = Field(None, max_length=2000)
    question_count: int | None = Field(None, ge=0, le=200)
    completeness: str | None = Field(None, pattern="^(" + "|".join(COMPLETENESS) + ")$")
    completeness_checked: bool | None = None
    has_answer_key: bool | None = None
    answer_key_kind: str | None = Field(None, pattern="^(none|official|third_party)$")
    has_solutions: bool | None = None


@router.patch("/documents/{doc_id}")
def correct_document(doc_id: str, body: DocPatch, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Manual corrections. Changing permission away from 'rehost_permitted' does not delete a stored file automatically."""
    d = db.get(PyqDocument, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("answer_key_kind") == "official" and (changes.get("verification") or d.verification) != "verified_source":
        raise HTTPException(422, "An answer key can only be official for a verified source.")
    if changes.get("permission") == "rehost_permitted" and not (changes.get("license_note") or d.license_note).strip():
        raise HTTPException(422, "Record the permission in the licence note.")
    for k, v in changes.items():
        setattr(d, k, v)
    d.file_name = pa.file_name_for(d.year, d.slot_number, d.subject, d.doc_type, d.verification)
    if d.verification == "rejected":
        d.published = False
    db.commit()
    return admin_doc_out(d)


class PublishIn(BaseModel):
    published: bool


@router.post("/documents/{doc_id}/publish")
def publish_document(doc_id: str, body: PublishIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    d = db.get(PyqDocument, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    if body.published:
        if d.verification == "rejected":
            raise HTTPException(409, "A rejected document cannot be published.")
        if not d.checked_at or not d.page_count:
            raise HTTPException(409, "Inspect the document before publishing it (import it, or retry its import).")
        if not d.slot_number and d.year >= 2017:
            raise HTTPException(409, "Assign the document to a slot before publishing it.")
    d.published = body.published
    db.commit()
    return admin_doc_out(d)


def draft_out(x: PyqDraftQuestion) -> dict:
    return {c.name: getattr(x, c.name) for c in PyqDraftQuestion.__table__.columns} | {"topic": taxonomy.label(x.topic_code)}


@router.get("/documents/{doc_id}/drafts")
def list_drafts(doc_id: str, status: str | None = Query(None, pattern="^(draft|approved|rejected)$"),
                user: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = select(PyqDraftQuestion).where(PyqDraftQuestion.document_id == doc_id)
    if status:
        stmt = stmt.where(PyqDraftQuestion.status == status)
    rows = sorted(db.scalars(stmt), key=lambda x: (pa.SUBJECTS.index(x.subject), x.number))
    return [draft_out(x) for x in rows]


class DraftPatch(BaseModel):
    stem: str | None = Field(None, min_length=1)
    options: list[str] | None = None
    qtype: str | None = Field(None, pattern="^(mcq|tita)$")
    group_context: str | None = None
    topic_code: str | None = None
    correct_answer: str | None = Field(None, max_length=200)
    answer_kind: str | None = Field(None, pattern="^(none|official|third_party)$")
    solution: str | None = None
    status: str | None = Field(None, pattern="^(draft|rejected)$")
    review_note: str | None = None


@router.patch("/drafts/{draft_id}")
def edit_draft(draft_id: str, body: DraftPatch, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    x = db.get(PyqDraftQuestion, draft_id)
    if not x:
        raise HTTPException(404, "Draft not found")
    if x.status == "approved":
        raise HTTPException(409, "This question is already published; correct it in the bank instead.")
    changes = body.model_dump(exclude_unset=True)
    if "topic_code" in changes and changes["topic_code"] and not taxonomy.is_valid(changes["topic_code"]):
        raise HTTPException(422, "Unknown syllabus topic.")
    if changes.get("answer_kind") == "official":
        doc = db.get(PyqDocument, x.document_id)
        if doc.verification != "verified_source":
            raise HTTPException(422, "Answers can only be marked official for a verified source.")
    for k, v in changes.items():
        setattr(x, k, v)
    db.commit()
    return draft_out(x)


@router.post("/drafts/{draft_id}/approve")
def approve(draft_id: str, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    x = db.get(PyqDraftQuestion, draft_id)
    if not x:
        raise HTTPException(404, "Draft not found")
    if x.status != "draft":
        raise HTTPException(409, f"This draft is {x.status}.")
    try:
        q = pa.approve_draft(db, x, user.id)
    except pa.ApprovalProblem as e:
        db.rollback()
        raise HTTPException(422, str(e))
    db.commit()
    return {"question_id": q.id, "draft": draft_out(x)}


@router.post("/documents/{doc_id}/extract")
def re_extract(doc_id: str, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    d = db.get(PyqDocument, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    if not d.storage_key or d.permission != "rehost_permitted":
        raise HTTPException(409, "Questions are only extracted from documents stored with permission.")
    from app.services.storage import get_storage

    n = pa.extract_into_drafts(db, d, get_storage().get(d.storage_key))
    db.commit()
    return {"drafts": n}


@router.get("/coverage")
def coverage(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return pa.coverage(db)


@router.get("/coverage.md", response_class=PlainTextResponse)
def coverage_markdown(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    from app.services.pyq_catalogue import report_markdown

    return report_markdown(db)



