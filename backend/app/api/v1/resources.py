from __future__ import annotations

import hashlib
import io
import logging
import math
import os
import zipfile
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import current_user
from app.core.security import check_signature
from app.db import get_db, utcnow
from app.models import DocumentChunk, DocumentPage, ProcessingJob, Resource, ResourceFolder, UploadSession, User
from app.services.activity import record
from app.services.serializers import storage_used
from app.services.storage import LocalStorage, get_storage
from app.worker import enqueue_processing

log = logging.getLogger("zenith.resources")
router = APIRouter(tags=["resources"])

ALLOWED = {
    ".pdf": ("pdf", {"application/pdf"}),
    ".docx": ("docx", {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),
    ".txt": ("txt", {"text/plain"}),
    ".png": ("image", {"image/png"}),
    ".jpg": ("image", {"image/jpeg"}),
    ".jpeg": ("image", {"image/jpeg"}),
    ".webp": ("image", {"image/webp"}),
}
EXT_FOR_MIME = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "text/plain": ".txt",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx"}
PROCESSING_STATES = ("uploaded", "queued", "preprocessing", "extracting", "ocr_processing", "structuring", "embedding", "indexing")


def detect(head: bytes, path_or_bytes=None) -> tuple[str, str] | None:
    """(kind, mime) from the file's actual content, or None if it is not a supported type."""
    if head.startswith(b"%PDF-"):
        return "pdf", "application/pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image", "image/jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image", "image/webp"
    if head.startswith(b"PK\x03\x04"):
        ok = path_or_bytes is not None and sniff("docx", head, path_or_bytes)
        return ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document") if ok else None
    if sniff("txt", head, None):
        return "txt", "text/plain"
    return None


def _ext(name: str) -> str:
    return os.path.splitext(name.lower())[1]


def sniff(kind: str, head: bytes, path_or_bytes) -> bool:
    """Validate actual file content (magic bytes), not just the extension."""
    if kind == "pdf":
        return head.startswith(b"%PDF-")
    if kind == "image":
        return head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff") or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")
    if kind == "docx":
        if not head.startswith(b"PK\x03\x04"):
            return False
        try:
            src = io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, bytes) else path_or_bytes
            with zipfile.ZipFile(src) as z:
                return "word/document.xml" in z.namelist()
        except Exception:
            return False
    if kind == "txt":
        if b"\x00" in head:
            return False
        try:
            head.decode("utf-8")
            return True
        except UnicodeDecodeError:
            try:  # tolerate a multibyte character cut at the 4 KB boundary
                head[:-3].decode("utf-8")
                return True
            except UnicodeDecodeError:
                return False
    return False


def _reserved_bytes(db: Session, user_id: str) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(UploadSession.size_bytes), 0)).where(
        UploadSession.user_id == user_id, UploadSession.status == "active", UploadSession.expires_at > utcnow())) or 0)


def _owned(db: Session, model, obj_id: str, user: User):
    obj = db.get(model, obj_id)
    if not obj or obj.user_id != user.id:
        raise HTTPException(404, "Not found")
    return obj


def resource_out(r: Resource, folder_name: str | None = None) -> dict:
    return {
        "id": r.id, "display_name": r.display_name, "filename": r.filename, "kind": r.kind, "mime_type": r.mime_type,
        "size_bytes": r.size_bytes, "folder_id": r.folder_id, "folder_name": folder_name, "status": r.status,
        "page_count": r.page_count, "ocr_status": r.ocr_status, "failed_pages": r.failed_pages,
        "low_confidence_pages": r.low_confidence_pages, "scope": r.scope, "classification": r.classification,
        "error": r.error, "status_detail": r.status_detail, "created_at": r.created_at, "processed_at": r.processed_at,
        "updated_at": r.updated_at, "checksum_sha256": r.checksum_sha256,
    }


def _stuck(r: Resource) -> bool:
    """A processing state with no progress for 20 minutes: offer Retry instead of an endless spinner."""
    return r.status in PROCESSING_STATES and r.updated_at is not None and r.updated_at < utcnow() - timedelta(minutes=20)


# ---------------- folders ----------------

class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: str | None = None


@router.get("/resources/folders")
def list_folders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Resource.folder_id, func.count()).where(Resource.user_id == user.id).group_by(Resource.folder_id)).all())
    return [{"id": f.id, "name": f.name, "parent_id": f.parent_id, "count": counts.get(f.id, 0), "created_at": f.created_at}
            for f in db.scalars(select(ResourceFolder).where(ResourceFolder.user_id == user.id).order_by(ResourceFolder.name))]


@router.post("/resources/folders", status_code=201)
def create_folder(body: FolderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.parent_id:
        _owned(db, ResourceFolder, body.parent_id, user)
    parent_cond = ResourceFolder.parent_id.is_(None) if body.parent_id is None else ResourceFolder.parent_id == body.parent_id
    if db.scalar(select(ResourceFolder).where(ResourceFolder.user_id == user.id, ResourceFolder.name == body.name.strip(), parent_cond)):
        raise HTTPException(409, "A folder with this name already exists")
    f = ResourceFolder(user_id=user.id, name=body.name.strip(), parent_id=body.parent_id)
    db.add(f)
    db.commit()
    return {"id": f.id, "name": f.name, "parent_id": f.parent_id, "count": 0, "created_at": f.created_at}


@router.patch("/resources/folders/{folder_id}")
def rename_folder(folder_id: str, body: FolderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = _owned(db, ResourceFolder, folder_id, user)
    f.name = body.name.strip()
    db.commit()
    return {"id": f.id, "name": f.name}


@router.delete("/resources/folders/{folder_id}")
def delete_folder(folder_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = _owned(db, ResourceFolder, folder_id, user)
    for r in db.scalars(select(Resource).where(Resource.folder_id == f.id)):
        r.folder_id = None  # files are kept and moved to the library root
    db.delete(f)
    db.commit()
    return {"ok": True}


# ---------------- resumable upload ----------------

class UploadInitIn(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0)
    mime_type: str = ""
    folder_id: str | None = None


@router.post("/resources/uploads", status_code=201)
def init_upload(body: UploadInitIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ext = _ext(body.filename)
    if ext not in ALLOWED:
        raise HTTPException(415, "Unsupported file type. Upload PDF, Word (DOCX), text, PNG, JPEG or WebP files.")
    if body.size_bytes > settings.max_upload_file_bytes:
        raise HTTPException(413, f"Files can be at most {settings.max_upload_file_bytes // 1024**2} MB each.")
    used = storage_used(db, user.id) + _reserved_bytes(db, user.id)
    if used + body.size_bytes > user.storage_quota_bytes:
        free = max(user.storage_quota_bytes - used, 0)
        raise HTTPException(413, f"Not enough storage. {free / 1024**2:.1f} MB free of your {user.storage_quota_bytes / 1024**3:.0f} GB quota.")
    if body.folder_id:
        _owned(db, ResourceFolder, body.folder_id, user)
    chunk = settings.upload_chunk_bytes
    up = UploadSession(user_id=user.id, folder_id=body.folder_id, filename=os.path.basename(body.filename)[:255],
                       mime_type=body.mime_type or "application/octet-stream", size_bytes=body.size_bytes, chunk_size=chunk,
                       total_parts=max(1, math.ceil(body.size_bytes / chunk)), received_parts=[],
                       expires_at=utcnow() + timedelta(hours=24))
    db.add(up)
    db.commit()
    return {"upload_id": up.id, "chunk_size": chunk, "total_parts": up.total_parts, "received_parts": []}


@router.get("/resources/uploads")
def unfinished_uploads(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Uploads that started but have not completed, so the page can offer to resume or discard them."""
    rows = db.scalars(select(UploadSession).where(UploadSession.user_id == user.id, UploadSession.status == "active",
                                                  UploadSession.expires_at > utcnow()).order_by(UploadSession.created_at.desc()))
    return [{"upload_id": u.id, "filename": u.filename, "size_bytes": u.size_bytes, "folder_id": u.folder_id,
             "progress": round(len(u.received_parts) / u.total_parts, 3), "expires_at": u.expires_at} for u in rows]


@router.get("/resources/uploads/{upload_id}")
def upload_status(upload_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    up = _owned(db, UploadSession, upload_id, user)
    return {"upload_id": up.id, "status": up.status, "chunk_size": up.chunk_size, "total_parts": up.total_parts,
            "received_parts": sorted(up.received_parts), "resource_id": up.resource_id}


@router.put("/resources/uploads/{upload_id}/parts/{part}")
async def upload_part(upload_id: str, part: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    up = _owned(db, UploadSession, upload_id, user)
    if up.status != "active" or up.expires_at < utcnow():
        raise HTTPException(409, "Upload is no longer active")
    if not 0 <= part < up.total_parts:
        raise HTTPException(400, "Invalid part number")
    data = await request.body()
    expected = up.chunk_size if part < up.total_parts - 1 else up.size_bytes - up.chunk_size * (up.total_parts - 1)
    if len(data) != expected:
        raise HTTPException(400, f"Part {part} must be {expected} bytes, got {len(data)}")
    if part == 0:
        kind = ALLOWED[_ext(up.filename)][0]
        # An image whose name says .png but whose content is JPEG (common with phone exports) is accepted under its real
        # type at completion; any other mismatch is rejected here, before the rest of the file is sent.
        if kind != "docx" and not sniff(kind, data[:4096], data):
            raise HTTPException(415, "File content does not match its type")
    get_storage().write_part(up.id, part, data)
    if part not in up.received_parts:
        up.received_parts = sorted([*up.received_parts, part])
    db.commit()
    return {"received_parts": up.received_parts}


@router.post("/resources/uploads/{upload_id}/complete", status_code=201)
def complete_upload(upload_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    up = _owned(db, UploadSession, upload_id, user)
    if up.status == "completed" and up.resource_id:
        return resource_out(db.get(Resource, up.resource_id))  # idempotent retry
    missing = sorted(set(range(up.total_parts)) - set(up.received_parts))
    if missing:
        raise HTTPException(409, f"Missing parts: {missing[:20]}")
    storage = get_storage()
    res = Resource(user_id=user.id, folder_id=up.folder_id, filename=up.filename, display_name=os.path.splitext(up.filename)[0][:255],
                   mime_type="application/octet-stream", kind=ALLOWED[_ext(up.filename)][0], size_bytes=up.size_bytes,
                   checksum_sha256="", storage_key="", status="uploaded")
    db.add(res)
    db.flush()
    tmp_key = f"users/{user.id}/resources/{res.id}.part"
    storage.assemble(up.id, up.total_parts, tmp_key)
    path = storage.local_path(tmp_key)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        head = f.read(4096)
        h.update(head)
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    found = detect(head, str(path))
    if found is not None and found[0] != ALLOWED[_ext(up.filename)][0]:
        found = None  # only image formats may differ from the extension (PNG/JPEG/WebP are all "image")
    if found is None:
        storage.delete(tmp_key)
        db.rollback()
        up = db.get(UploadSession, upload_id)
        up.status = "aborted"
        db.commit()
        raise HTTPException(415, "File content does not match its type")
    checksum = h.hexdigest()
    # The same file already in the library (double click, re-upload): keep one copy and count its size once.
    existing = db.scalar(select(Resource).where(Resource.user_id == user.id, Resource.checksum_sha256 == checksum, Resource.id != res.id))
    if existing:
        storage.delete(tmp_key)
        db.rollback()
        up = db.get(UploadSession, upload_id)
        up.status, up.resource_id = "completed", existing.id
        db.commit()
        return {**resource_out(existing), "duplicate": True}
    res.kind, res.mime_type = found
    res.storage_key = f"users/{user.id}/resources/{res.id}{EXT_FOR_MIME[res.mime_type]}"
    storage.move(tmp_key, res.storage_key)
    res.checksum_sha256 = checksum
    res.status = "queued"
    up.status, up.resource_id = "completed", res.id
    record(db, user.id, "resource_uploaded", f"Uploaded {res.display_name}", f"upload:{res.id}", ref_type="resource", ref_id=res.id,
           payload={"size_bytes": res.size_bytes, "kind": res.kind})
    db.commit()
    enqueue_processing(res.id, res.processing_version)
    return resource_out(res)


@router.delete("/resources/uploads/{upload_id}")
def abort_upload(upload_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    up = _owned(db, UploadSession, upload_id, user)
    if up.status == "active":
        up.status = "aborted"
        get_storage().abort(up.id)
        db.commit()
    return {"ok": True}


# ---------------- library ----------------

@router.get("/resources")
def list_resources(q: str | None = None, folder_id: str | None = None, status: str | None = None, kind: str | None = None,
                   subject: str | None = None, sort: str = Query("newest", pattern="^(newest|oldest|name|size)$"),
                   page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(Resource).where(Resource.user_id == user.id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Resource.display_name).like(like), func.lower(Resource.filename).like(like)))
    if folder_id == "root":
        stmt = stmt.where(Resource.folder_id.is_(None))
    elif folder_id:
        stmt = stmt.where(Resource.folder_id == folder_id)
    if status == "ready":  # everything with indexed text: completed, or partly read and flagged for review
        stmt = stmt.where(Resource.status.in_(["completed", "needs_review"]))
    elif status:
        stmt = stmt.where(Resource.status == status)
    if kind:
        stmt = stmt.where(Resource.kind == kind)
    order = {"newest": Resource.created_at.desc(), "oldest": Resource.created_at.asc(), "name": func.lower(Resource.display_name),
             "size": Resource.size_bytes.desc()}[sort]
    rows = list(db.scalars(stmt.order_by(order)))
    if subject:
        rows = [r for r in rows if subject in ((r.classification or {}).get("subjects") or {})]
    total = len(rows)
    rows = rows[(page - 1) * page_size: page * page_size]
    folders = {f.id: f.name for f in db.scalars(select(ResourceFolder).where(ResourceFolder.user_id == user.id))}
    # Library-wide counts let the page tell "nothing uploaded" apart from "nothing matches these filters".
    library_total = db.scalar(select(func.count()).select_from(Resource).where(Resource.user_id == user.id)) or 0
    processing_total = db.scalar(select(func.count()).select_from(Resource).where(
        Resource.user_id == user.id, Resource.status.in_(PROCESSING_STATES))) or 0
    return {"items": [resource_out(r, folders.get(r.folder_id)) for r in rows], "total": total, "page": page, "page_size": page_size,
            "library_total": library_total, "processing_total": processing_total}


@router.get("/resources/storage")
def storage_info(user: User = Depends(current_user), db: Session = Depends(get_db)):
    used = storage_used(db, user.id)
    by_kind = dict(db.execute(select(Resource.kind, func.sum(Resource.size_bytes)).where(Resource.user_id == user.id).group_by(Resource.kind)).all())
    return {"used_bytes": used, "reserved_bytes": _reserved_bytes(db, user.id), "quota_bytes": user.storage_quota_bytes,
            "max_file_bytes": settings.max_upload_file_bytes, "by_kind": {k: int(v or 0) for k, v in by_kind.items()},
            "file_count": db.scalar(select(func.count()).select_from(Resource).where(Resource.user_id == user.id))}


@router.get("/resources/{resource_id}")
def get_resource(resource_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _owned(db, Resource, resource_id, user)
    pages = db.execute(select(DocumentPage.page_number, DocumentPage.method, DocumentPage.status, DocumentPage.confidence,
                              func.length(DocumentPage.text), DocumentPage.content_type, DocumentPage.error)
                       .where(DocumentPage.resource_id == r.id).order_by(DocumentPage.page_number)).all()
    chunk_rows = db.execute(select(DocumentChunk.heading, DocumentChunk.page_start).where(DocumentChunk.resource_id == r.id,
                                                                                          DocumentChunk.heading.is_not(None)).order_by(DocumentChunk.ordinal)).all()
    seen, chapters = set(), []
    for h, p in chunk_rows:
        if h not in seen:
            seen.add(h)
            chapters.append({"heading": h, "page": p})
    jobs = db.scalars(select(ProcessingJob).where(ProcessingJob.resource_id == r.id).order_by(ProcessingJob.created_at.desc()).limit(5))
    return {**resource_out(r),
            "pages": [{"page": n, "method": m, "status": s, "confidence": c, "chars": ln, "content_type": ct, "error": er}
                      for n, m, s, c, ln, ct, er in pages],
            "stuck": _stuck(r),
            "chapters": chapters[:200],
            "jobs": [{"id": j.id, "status": j.status, "stage": j.stage, "attempts": j.attempts, "log": j.log,
                      "created_at": j.created_at, "finished_at": j.finished_at} for j in jobs]}


@router.get("/resources/{resource_id}/pages/{page_number}")
def get_page_text(resource_id: str, page_number: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _owned(db, Resource, resource_id, user)
    p = db.scalar(select(DocumentPage).where(DocumentPage.resource_id == r.id, DocumentPage.page_number == page_number))
    if not p:
        raise HTTPException(404, "Page not found")
    return {"page": p.page_number, "method": p.method, "status": p.status, "confidence": p.confidence, "text": p.text,
            "content_type": p.content_type, "lines": p.lines or [], "original_text": p.original_text, "error": p.error,
            "blocks": p.blocks or [], "ocr_meta": p.ocr_meta or {}}


class PageTextIn(BaseModel):
    text: str = Field(max_length=200_000)


@router.put("/resources/{resource_id}/pages/{page_number}")
def correct_page(resource_id: str, page_number: int, body: PageTextIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Save the student's corrected text for a page and rebuild the search index from it (no OCR re-run)."""
    r = _owned(db, Resource, resource_id, user)
    if r.status in PROCESSING_STATES:
        raise HTTPException(409, "This file is still being processed")
    p = db.scalar(select(DocumentPage).where(DocumentPage.resource_id == r.id, DocumentPage.page_number == page_number))
    if not p:
        raise HTTPException(404, "Page not found")
    if p.original_text is None:
        p.original_text = p.text
    p.text, p.status, p.error = body.text.strip(), "corrected", None
    if not p.text:
        p.status = "failed"
    db.commit()
    from app.services.processing import reindex_from_pages

    reindex_from_pages(db, r)
    record(db, user.id, "resource_corrected", f"Corrected page {page_number} of {r.display_name}", f"correct:{r.id}:{page_number}:{utcnow().timestamp()}",
           ref_type="resource", ref_id=r.id)
    db.commit()
    return get_resource(resource_id, user, db)


@router.get("/resources/{resource_id}/pages/{page_number}/image")
def page_image(resource_id: str, page_number: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The original page as an image, for side-by-side review of extracted text."""
    r = _owned(db, Resource, resource_id, user)
    storage = get_storage()
    if r.kind == "image":
        if page_number != 1:
            raise HTTPException(404, "Page not found")
        return Response(storage.get(r.storage_key), media_type=r.mime_type, headers={"Cache-Control": "private, max-age=300"})
    if r.kind != "pdf":
        raise HTTPException(404, "This file type has no page images")
    import fitz

    doc = fitz.open(storage.local_path(r.storage_key))
    try:
        if not 1 <= page_number <= len(doc):
            raise HTTPException(404, "Page not found")
        png = doc[page_number - 1].get_pixmap(dpi=110).tobytes("png")
    finally:
        doc.close()
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@router.get("/resources/{resource_id}/chunks")
def get_chunks(resource_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _owned(db, Resource, resource_id, user)
    from app.services.taxonomy import label

    return [{"id": c.id, "ordinal": c.ordinal, "pages": [c.page_start, c.page_end], "heading": c.heading, "subject": c.subject,
             "topic_code": c.topic_code, "topic": label(c.topic_code) if c.topic_code else None, "confidence": c.topic_confidence,
             "in_scope": c.in_scope, "preview": c.text[:280],
             "concepts": [{"id": f["id"], "name": f["name"]} for f in (c.concepts or [])], "structure": c.structure or {}}
            for c in db.scalars(select(DocumentChunk).where(DocumentChunk.resource_id == r.id).order_by(DocumentChunk.ordinal))]


class ResourcePatch(BaseModel):
    display_name: str | None = Field(None, min_length=1, max_length=255)
    folder_id: str | None = None
    move_to_root: bool = False


@router.patch("/resources/{resource_id}")
def update_resource(resource_id: str, body: ResourcePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _owned(db, Resource, resource_id, user)
    if body.display_name:
        r.display_name = body.display_name.strip()
    if body.folder_id:
        _owned(db, ResourceFolder, body.folder_id, user)
        r.folder_id = body.folder_id
    if body.move_to_root:
        r.folder_id = None
    db.commit()
    return resource_out(r)


@router.post("/resources/{resource_id}/reprocess")
def reprocess(resource_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _owned(db, Resource, resource_id, user)
    if r.status not in {"completed", "failed", "needs_review"} and not _stuck(r):
        raise HTTPException(409, "This file is already being processed")
    r.processing_version += 1
    r.status, r.error, r.status_detail = "queued", None, None
    db.commit()
    enqueue_processing(r.id, r.processing_version)
    return resource_out(r)


@router.get("/resources/{resource_id}/url")
def resource_url(resource_id: str, disposition: str = Query("attachment", pattern="^(attachment|inline)$"),
                 user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _owned(db, Resource, resource_id, user)
    return {"url": get_storage().signed_url(r.storage_key, r.filename, inline=disposition == "inline"),
            "expires_in": settings.signed_url_ttl_seconds}


@router.delete("/resources/{resource_id}")
def delete_resource(resource_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _owned(db, Resource, resource_id, user)
    rid, key = r.id, r.storage_key
    record(db, user.id, "resource_deleted", f"Deleted {r.display_name}", f"delete:{r.id}", ref_type="resource", ref_id=r.id)
    db.delete(r)
    db.commit()  # first, so a failed delete never leaves a listed file without its content
    try:
        from app.services.vectors import delete_resource_vectors

        delete_resource_vectors(rid)
    except Exception:
        log.warning("Search index entries of deleted file %s could not be removed", rid, exc_info=True)
    try:
        get_storage().delete(key)
    except Exception:
        log.warning("Stored content of deleted file %s could not be removed", rid, exc_info=True)
    return {"ok": True}


class CombineIn(BaseModel):
    resource_ids: list[str] = Field(min_length=2, max_length=60)  # in page order
    name: str = Field(min_length=1, max_length=200)
    folder_id: str | None = None
    remove_originals: bool = False


def _remove(db: Session, r: Resource) -> None:
    try:
        from app.services.vectors import delete_resource_vectors

        delete_resource_vectors(r.id)
    except Exception:
        pass
    get_storage().delete(r.storage_key)
    db.delete(r)


@router.post("/resources/combine", status_code=201)
def combine_images(body: CombineIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Combine photos of consecutive pages into one document (page n = the n-th image), processed as one resource.

    The pages keep the given order, so extracted text, sections and practice-question references say "page 3" of the
    combined notes. The separate images are kept unless remove_originals is set.
    """
    import fitz
    from PIL import Image, ImageOps

    if len(set(body.resource_ids)) != len(body.resource_ids):
        raise HTTPException(422, "Each image can appear only once")
    rows = {r.id: r for r in db.scalars(select(Resource).where(Resource.user_id == user.id, Resource.id.in_(body.resource_ids)))}
    if len(rows) != len(body.resource_ids):
        raise HTTPException(404, "One or more files were not found")
    if any(r.kind != "image" for r in rows.values()):
        raise HTTPException(422, "Only images can be combined into a document")
    if body.folder_id and not db.scalar(select(ResourceFolder).where(ResourceFolder.id == body.folder_id, ResourceFolder.user_id == user.id)):
        raise HTTPException(404, "Folder not found")
    storage = get_storage()
    doc = fitz.open()
    for rid in body.resource_ids:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(storage.get(rows[rid].storage_key)))).convert("RGB")
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=92)
        w, h = im.size
        page = doc.new_page(width=w * 72 / 150, height=h * 72 / 150)  # 150 dpi page size; the photo is embedded unchanged
        page.insert_image(page.rect, stream=buf.getvalue())
    data = doc.tobytes(deflate=True)
    doc.close()
    freed = sum(r.size_bytes for r in rows.values()) if body.remove_originals else 0
    used = storage_used(db, user.id) + _reserved_bytes(db, user.id) - freed
    if used + len(data) > user.storage_quota_bytes:
        raise HTTPException(413, "Not enough storage for the combined document. Tick \"remove the separate images\" or free some space.")
    res = Resource(user_id=user.id, folder_id=body.folder_id, filename=f"{body.name.strip()[:180]}.pdf", display_name=body.name.strip()[:255],
                   mime_type="application/pdf", kind="pdf", size_bytes=len(data), checksum_sha256=hashlib.sha256(data).hexdigest(),
                   storage_key="", status="queued", page_count=len(body.resource_ids))
    db.add(res)
    db.flush()
    res.storage_key = f"users/{user.id}/resources/{res.id}.pdf"
    storage.put(res.storage_key, data)
    names = [rows[rid].display_name for rid in body.resource_ids]
    if body.remove_originals:
        for r in rows.values():
            _remove(db, r)
    record(db, user.id, "resource_uploaded", f"Combined {len(names)} images into {res.display_name}", f"combine:{res.id}",
           ref_type="resource", ref_id=res.id, payload={"pages": names, "removed_originals": body.remove_originals})
    db.commit()
    enqueue_processing(res.id, res.processing_version)
    return resource_out(res)


@router.get("/files/signed", include_in_schema=False)
def signed_file(key: str, name: str, exp: int, sig: str, inline: int = 0):
    """Serves local-storage files for short-lived signed URLs (S3 deployments use presigned URLs instead)."""
    storage = get_storage()
    if not isinstance(storage, LocalStorage) or not check_signature(key, exp, sig):
        raise HTTPException(403, "Link expired or invalid")
    path = storage.local_path(key)
    if not path.exists():
        raise HTTPException(404, "File not found")
    media = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".txt": "text/plain; charset=utf-8"}.get(_ext(key), "application/octet-stream")
    resp = FileResponse(path, media_type=media, filename=name, content_disposition_type="inline" if inline else "attachment")
    resp.headers["Cache-Control"] = "private, no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp
