"""Document processing pipeline: extract → OCR → clean/structure → chunk → classify → embed → index.

Idempotent: each run is keyed by (resource_id, processing_version); re-running replaces pages,
chunks and vectors for the resource rather than appending to them.
"""
from __future__ import annotations

import io
import logging
import re
import statistics
import traceback
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db import SessionLocal, new_id, utcnow
from app.models import DocumentChunk, DocumentPage, ProcessingJob, Resource
from app.services import taxonomy
from app.services.activity import record
from app.services.storage import get_storage

log = logging.getLogger("zenith.processing")

LOW_CONF = 0.70
LOW_LINE_CONF = 0.75
MIN_DIGITAL_CHARS = 40


@dataclass
class Page:
    number: int
    text: str = ""
    method: str = "digital"
    confidence: float | None = None
    status: str = "ok"
    headings: list[str] = field(default_factory=list)
    content_type: str | None = None
    lines: list | None = None
    error: str | None = None
    notes: list[str] = field(default_factory=list)
    blocks: list | None = None
    ocr_meta: dict | None = None


def _set_stage(db: Session, res: Resource, job: ProcessingJob, stage: str, msg: str = "") -> None:
    res.status = stage
    job.stage = stage
    job.log = [*job.log, {"at": utcnow().isoformat(), "stage": stage, "msg": msg}]
    db.commit()


# ---------- extraction ----------

def extract_pdf(path, pages_out: list[Page], need_ocr: list[int]) -> int:
    import fitz  # PyMuPDF

    doc = fitz.open(path)
    for i, page in enumerate(doc):
        text = page.get_text("text") or ""
        headings: list[str] = []
        try:
            sizes, spans = [], []
            for b in page.get_text("dict")["blocks"]:
                for line in b.get("lines", []):
                    for s in line.get("spans", []):
                        if s["text"].strip():
                            sizes.append(s["size"])
                            spans.append((s["size"], s["text"].strip(), bool(s["flags"] & 16)))
            if sizes:
                med = statistics.median(sizes)
                headings = [t for sz, t, bold in spans if (sz >= med * 1.25 or (bold and sz >= med * 1.1)) and 3 <= len(t) <= 120][:6]
        except Exception:
            pass
        p = Page(i + 1, text, "digital", None, "ok", headings)
        if len(text.strip()) < MIN_DIGITAL_CHARS and (page.get_images() or not text.strip()):
            need_ocr.append(i)
        pages_out.append(p)
    n = len(doc)
    doc.close()
    return n


class PermanentFailure(Exception):
    """A problem with the file itself; retrying cannot help, so the job is not retried."""


# Bumped when OCR, structuring or classification improve: resources read by OCR with an older revision are re-read
# automatically at startup (pages the student corrected are never overwritten).
OCR_PIPELINE_REVISION = 3

DROP_LINE_CONF = 0.5  # below this a line is almost always misread; it is flagged and kept out of the indexed text


def _ocr_into(p: Page, img, *, allow_ai: bool, hint: bool) -> None:
    """Run the image pipeline for one page.

    Readable lines are indexed; lines the engine could not read reliably are flagged (and kept out of the index when
    they are very likely garbage) instead of failing the page. A page only needs review when most of it is unreadable.
    """
    from app.services import image_ocr

    r = image_ocr.recognise(img, handwriting_hint=hint, allow_ai=allow_ai)
    p.method, p.confidence, p.content_type, p.notes = r.method, r.confidence, r.content_type, r.notes
    p.lines = [{"text": ln.text, "conf": None if ln.conf is None else round(ln.conf, 3), "kind": ln.kind,
                "flag": ln.conf is not None and ln.conf < LOW_LINE_CONF} for ln in r.lines]
    p.ocr_meta = {"engine": r.engine, "notes": r.notes, "content_type": r.content_type, "lines": len(r.lines)}
    if not r.available:
        p.status, p.error = "failed", " ".join(r.notes) or "OCR is not available on this server."
        return
    if not r.text.strip():
        p.status, p.error = "failed", " ".join(r.notes[1:]) or "No text could be found on this page, even after lighting, rotation and contrast correction."
        return
    kept = [ln for ln in r.lines if ln.conf is None or ln.conf >= DROP_LINE_CONF]
    dropped = [ln for ln in r.lines if ln.conf is not None and ln.conf < DROP_LINE_CONF]
    flagged = [ln for ln in r.lines if ln.conf is not None and ln.conf < LOW_LINE_CONF]
    if dropped and any(ln.box for ln in kept):
        p.text = image_ocr.layout_text(kept, r.content_type)
    else:
        p.text = r.text
    total = sum(len(ln.text) for ln in r.lines) or 1
    readable = sum(len(ln.text) for ln in kept) / total
    p.ocr_meta |= {"flagged_lines": len(flagged), "dropped_lines": len(dropped), "readable_share": round(readable, 3)}
    if len(p.text.strip()) < 20:
        p.status, p.error = "failed", "Only a few characters could be read on this page."
    elif readable >= 0.6 and (r.confidence or 0) >= 0.6:
        p.status = "ok"  # flagged lines (if any) are listed for optional checking but do not hold the page back
    else:
        p.status = "low_confidence"


def _page_image(page):
    """The page as a PIL image: the embedded photo itself when the page is one full-page image, else a 200 dpi render."""
    import fitz
    from PIL import Image, ImageOps

    imgs = page.get_images(full=True)
    if len(imgs) == 1:
        xref = imgs[0][0]
        rects = page.get_image_rects(xref)
        if rects and rects[0].get_area() >= 0.5 * page.rect.get_area():
            try:
                data = page.parent.extract_image(xref)["image"]
                im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
                if min(im.size) >= 300:
                    return im.convert("RGB")
            except Exception:
                pass
    pix = page.get_pixmap(dpi=200)
    return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


def ocr_pdf_pages(path, pages: list[Page], idxs: list[int], *, allow_ai: bool, hint: bool) -> None:
    import fitz
    from PIL import Image

    doc = fitz.open(path)
    try:
        for i in idxs:
            p = pages[i]
            try:
                _ocr_into(p, _page_image(doc[i]), allow_ai=allow_ai, hint=hint)
            except Exception as ex:  # one bad page must not fail the whole document
                log.warning("OCR failed on page %s: %s", p.number, ex)
                p.status, p.method, p.error = "failed", "none", f"This page could not be processed ({type(ex).__name__})."
    finally:
        doc.close()


def extract_docx(data: bytes) -> list[Page]:
    import docx

    d = docx.Document(io.BytesIO(data))
    pages, buf, heads, n = [], [], [], 1
    for para in d.paragraphs:
        t = para.text.strip()
        if not t:
            continue
        if para.style is not None and para.style.name.lower().startswith(("heading", "title")):
            heads.append(t)
            buf.append(f"\n{t}\n")
        else:
            buf.append(t)
        if sum(len(x) for x in buf) > 3000:  # logical "pages" of ~3000 chars to keep references usable
            pages.append(Page(n, "\n".join(buf), "text", None, "ok", heads))
            buf, heads, n = [], [], n + 1
    for table in d.tables:
        rows = [" | ".join(c.text.strip() for c in row.cells) for row in table.rows]
        buf.append("\n".join(rows))
    if buf:
        pages.append(Page(n, "\n".join(buf), "text", None, "ok", heads))
    return pages


def extract_txt(data: bytes) -> list[Page]:
    text = data.decode("utf-8", errors="replace")
    parts = re.split(r"\f", text) if "\f" in text else [text[i:i + 3000] for i in range(0, max(len(text), 1), 3000)]
    return [Page(i + 1, t, "text") for i, t in enumerate(parts) if t.strip()]


# ---------- cleaning & chunking ----------

def clean_pages(pages: list[Page]) -> None:
    # Remove running headers/footers: short lines that repeat on more than half the pages.
    if len(pages) >= 4:
        counts = Counter()
        for p in pages:
            lines = {ln.strip() for ln in p.text.splitlines() if 0 < len(ln.strip()) < 80}
            counts.update(re.sub(r"\d+", "#", ln) for ln in lines)
        repeated = {ln for ln, c in counts.items() if c > len(pages) * 0.5}
        for p in pages:
            p.text = "\n".join(ln for ln in p.text.splitlines() if re.sub(r"\d+", "#", ln.strip()) not in repeated)
    for p in pages:
        t = p.text.replace("­", "")
        t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)  # de-hyphenate line breaks
        t = re.sub(r"[ \t]+", " ", t)
        t = re.sub(r"\n{3,}", "\n\n", t)
        p.text = t.strip()


HEADING_RE = re.compile(r"^(chapter|unit|section|exercise|lesson|topic)\b.{0,80}$|^\d+(\.\d+)*\s+[A-Z][^\n]{2,80}$", re.I)


def chunk_pages(pages: list[Page], target: int = 1100, overlap: int = 150) -> list[dict]:
    """Structure-aware chunking with page references.

    Each page is segmented into headings, questions (with their options and worked solutions), formulas and
    paragraphs. Units are packed into chunks of about `target` characters and a question is never split, so a
    retrieved passage always contains whole questions.
    """
    from app.services import structure

    chunks: list[dict] = []
    cur: list[tuple[str, str]] = []  # (kind, text)
    cur_start = cur_end = None
    heading = None

    def size():
        return sum(len(x[1]) + 2 for x in cur)

    def flush(keep_tail: bool = True):
        nonlocal cur, cur_start
        body = "\n\n".join(x[1] for x in cur).strip()
        if body and len(body) > 60:
            kinds = [x[0] for x in cur]
            chunks.append({"text": body, "page_start": cur_start, "page_end": cur_end, "heading": heading,
                           "structure": {"questions": kinds.count("question"), "formulas": kinds.count("formula"),
                                         "worked": kinds.count("worked"), "kinds": sorted(set(kinds))}})
        # Overlap only between prose paragraphs; questions are whole units and are not repeated.
        tail = cur[-1] if keep_tail and cur and cur[-1][0] == "paragraph" and len(cur[-1][1]) <= overlap * 2 else None
        cur = [tail] if tail else []
        cur_start = cur_end if tail else None

    for p in pages:
        if p.status == "failed" or not p.text:
            continue
        blocks = structure.segment(p.text)
        p.blocks = [b.as_dict() for b in blocks]
        heads = set(p.headings)
        for b in blocks:
            if b.kind == "heading" or b.text in heads or HEADING_RE.match(b.text.splitlines()[0]):
                # A new heading starts a new section once the current one holds real content (a question, or a
                # paragraph), so short pages on different topics are not merged and classified as one.
                if size() > 300 or (size() > 60 and any(k in {"question", "worked"} for k, _ in cur)):
                    flush(keep_tail=False)
                heading = b.text.splitlines()[0][:300]
                if b.kind == "heading":
                    continue
            if cur_start is None:
                cur_start = p.number
            if size() + len(b.text) > target and size() > 200:
                flush()
                if cur_start is None:
                    cur_start = p.number
            cur_end = p.number
            if len(b.text) > target * 2 and b.kind != "question":
                for part in re.split(r"(?<=[.!?])\s+", b.text):
                    if size() + len(part) > target and size() > 200:
                        flush()
                        cur_start = cur_start or p.number
                    cur.append((b.kind, part))
            else:
                cur.append((b.kind, b.text))
    flush(keep_tail=False)
    return chunks


def _scope(chunks: list[dict]) -> tuple[str, dict]:
    if not chunks:
        return "unknown", {}
    classified = [c for c in chunks if c["topic_code"] and c["in_scope"]]
    out_scope = [c for c in chunks if not c["in_scope"]]
    dist: dict = {}
    for c in classified:
        t = taxonomy.get(c["topic_code"])
        d = dist.setdefault(t.subject, {"count": 0, "chapters": {}})
        d["count"] += 1
        ch = d["chapters"].setdefault(t.chapter_code, {"name": t.chapter, "count": 0, "subtopics": {}})
        ch["count"] += 1
        ch["subtopics"][t.code] = ch["subtopics"].get(t.code, 0) + 1
    share = len(classified) / len(chunks)
    if len(out_scope) / len(chunks) > 0.5 or (share < 0.15 and out_scope):
        scope = "outside_scope"
    elif share >= 0.5:
        scope = "cat"
    elif share > 0:
        scope = "mixed"
    else:
        scope = "unknown"
    return scope, {"subjects": dist, "classified_chunks": len(classified), "total_chunks": len(chunks), "outside_scope_chunks": len(out_scope)}


# ---------- orchestration ----------

def process_resource(resource_id: str, version: int | None = None) -> None:
    db = SessionLocal()
    try:
        res = db.get(Resource, resource_id)
        if not res:
            return
        version = version if version is not None else res.processing_version
        if version != res.processing_version:
            return  # superseded by a newer reprocess request
        key = f"{resource_id}:v{version}"
        job = db.scalar(select(ProcessingJob).where(ProcessingJob.idempotency_key == key))
        if job and job.status == "succeeded":
            return  # already processed; duplicate delivery
        if not job:
            job = ProcessingJob(resource_id=resource_id, idempotency_key=key, attempts=0, log=[], status="queued", stage="queued")
            db.add(job)
        job.status, job.attempts, job.started_at, job.error = "running", job.attempts + 1, utcnow(), None
        db.commit()
        try:
            _run(db, res, job)
            job.status, job.finished_at = "succeeded", utcnow()
            db.commit()
        except Exception as e:  # recorded for the user; Celery retries temporary errors
            permanent = isinstance(e, PermanentFailure)
            db.rollback()
            res = db.get(Resource, resource_id)
            job = db.scalar(select(ProcessingJob).where(ProcessingJob.idempotency_key == key))
            res.status = "failed"
            res.error = str(e) if permanent else f"Processing stopped unexpectedly ({type(e).__name__}). Use Retry processing to try again."
            res.status_detail = res.error
            job.status, job.error, job.finished_at = "failed", traceback.format_exc()[-4000:], utcnow()
            job.log = [*job.log, {"at": utcnow().isoformat(), "stage": "failed", "msg": res.error}]
            record(db, res.user_id, "processing_failed", f"Processing failed: {res.display_name}", f"proc-fail:{key}:{job.attempts}",
                   ref_type="resource", ref_id=res.id, payload={"error": res.error})
            db.commit()
            if permanent:
                log.info("processing failed permanently for %s: %s", resource_id, e)
                return
            log.exception("processing failed for %s", resource_id)
            raise
    finally:
        db.close()


def _allow_ai(db: Session, user_id: str) -> bool:
    from app.core.config import settings
    from app.models import Preference

    if not (settings.ocr_use_ai_vision and settings.llm_send_user_content):
        return False
    pref = db.get(Preference, user_id)
    return bool(pref is None or pref.allow_llm_resource_context)


def _run(db: Session, res: Resource, job: ProcessingJob) -> None:
    storage = get_storage()
    pages: list[Page] = []
    need_ocr: list[int] = []
    hint = any(w in res.display_name.lower() for w in ("handwrit", "notes", "whatsapp", "img", "scan"))
    allow_ai = _allow_ai(db, res.user_id)
    if res.kind == "image":
        from app.services import image_ocr

        _set_stage(db, res, job, "preprocessing", "Checking the image, correcting orientation and enhancing contrast")
        try:
            img = image_ocr.load(storage.get(res.storage_key))
        except image_ocr.ImageProblem as e:
            raise PermanentFailure(str(e)) from e
        res.page_count = 1
        pages = [Page(1, "", "ocr")]
        _set_stage(db, res, job, "ocr_processing", f"Reading the image ({img.size[0]}×{img.size[1]})")
        _ocr_into(pages[0], img, allow_ai=allow_ai, hint=hint)
        _set_stage(db, res, job, "extracting", "Finding headings, questions, options, formulas and worked examples")
    else:
        _set_stage(db, res, job, "extracting")
        if res.kind == "pdf":
            try:
                res.page_count = extract_pdf(storage.local_path(res.storage_key), pages, need_ocr)
            except Exception as e:
                raise PermanentFailure("The PDF could not be opened. It may be damaged or password-protected.") from e
        elif res.kind == "docx":
            pages = extract_docx(storage.get(res.storage_key))
            res.page_count = len(pages)
        elif res.kind == "txt":
            pages = extract_txt(storage.get(res.storage_key))
            res.page_count = len(pages)
        db.commit()
        if need_ocr:
            _set_stage(db, res, job, "ocr_processing", f"{len(need_ocr)} scanned page(s) need OCR")
            ocr_pdf_pages(storage.local_path(res.storage_key), pages, need_ocr, allow_ai=allow_ai, hint=hint)
    ocr_pages = [p for p in pages if p.method not in {"digital", "text"}]
    if ocr_pages:
        bad = [p for p in ocr_pages if p.status == "failed"]
        res.ocr_status = "done" if not bad else ("unavailable" if all("installed" in (p.error or "") for p in bad) and len(bad) == len(ocr_pages) else "partial")
    else:
        res.ocr_status = "not_required"
    if need_ocr:
        _set_stage(db, res, job, "extracting", "Finding headings, questions, options, formulas and worked examples")
    clean_pages(pages)
    _index(db, res, job, pages, write_pages=True)


def _concept_summary(chunks: list[dict]) -> list[dict]:
    """Concepts covered by the resource, with the pages they appear on (strongest evidence first)."""
    agg: dict[str, dict] = {}
    for c in chunks:
        if not c["in_scope"]:
            continue
        for f in c.get("concepts") or []:
            a = agg.setdefault(f["id"], {"id": f["id"], "name": f["name"], "topic": f["topic"], "topic_name": taxonomy.label(f["topic"]),
                                         "sections": 0, "pages": set(), "score": 0.0})
            a["sections"] += 1
            a["score"] += f["score"]
            a["pages"].update(range(c["page_start"], c["page_end"] + 1))
    out = sorted(agg.values(), key=lambda a: -a["score"])
    return [{**a, "pages": sorted(a["pages"])} for a in out][:25]


def _index(db: Session, res: Resource, job: ProcessingJob | None, pages: list[Page], write_pages: bool) -> None:
    def stage(name: str, msg: str = "") -> None:
        if job is not None:
            _set_stage(db, res, job, name, msg)
        else:
            res.status = name
            db.commit()

    res.failed_pages = [p.number for p in pages if p.status == "failed"]
    res.low_confidence_pages = [p.number for p in pages if p.status == "low_confidence"]
    from app.services import structure

    raw_chunks = chunk_pages(pages)  # also fills page.blocks
    if write_pages:
        db.execute(delete(DocumentPage).where(DocumentPage.resource_id == res.id))
        for p in pages:
            db.add(DocumentPage(resource_id=res.id, page_number=p.number, method=p.method, text=p.text, confidence=p.confidence,
                                status=p.status, content_type=p.content_type, lines=p.lines, error=p.error, blocks=p.blocks,
                                ocr_meta=p.ocr_meta))
    else:
        for p in pages:
            row = db.scalar(select(DocumentPage).where(DocumentPage.resource_id == res.id, DocumentPage.page_number == p.number))
            if row is not None:
                row.blocks = p.blocks
    stage("structuring", f"{len(raw_chunks)} sections; classifying by CAT syllabus and concept")
    for c in raw_chunks:
        code, conf, in_scope, found = structure.classify_block(((c["heading"] or "") + "\n") * 2 + c["text"])
        c.update(topic_code=code if conf >= 0.2 else None, topic_confidence=conf, in_scope=in_scope,
                 subject=taxonomy.get(code).subject if code and conf >= 0.2 else None, concepts=found)
    # Propagate a confident heading-level topic to nearby unclassified chunks of the same section.
    last = None
    for c in raw_chunks:
        if c["topic_code"]:
            last = (c["heading"], c["topic_code"], c["subject"])
        elif last and c["heading"] == last[0] and c["in_scope"]:
            c["topic_code"], c["subject"], c["topic_confidence"] = last[1], last[2], 0.2
    res.scope, res.classification = _scope(raw_chunks)
    res.classification = {**(res.classification or {}), "pipeline": OCR_PIPELINE_REVISION, "concepts": _concept_summary(raw_chunks),
                          "structure": {"questions": sum(c["structure"]["questions"] for c in raw_chunks),
                                        "formulas": sum(c["structure"]["formulas"] for c in raw_chunks),
                                        "worked": sum(c["structure"]["worked"] for c in raw_chunks),
                                        "headings": [h for p in pages for h in ((b["text"] for b in (p.blocks or []) if b["kind"] == "heading"))][:30]},
                          "ocr": {"flagged_lines": sum((p.ocr_meta or {}).get("flagged_lines", 0) for p in pages),
                                  "engines": sorted({(p.ocr_meta or {}).get("engine") for p in pages if p.ocr_meta} - {None})}}

    try:
        from app.services.vectors import delete_resource_vectors

        delete_resource_vectors(res.id)
    except Exception:
        pass
    db.execute(delete(DocumentChunk).where(DocumentChunk.resource_id == res.id))
    rows = []
    for i, c in enumerate(raw_chunks):
        row = DocumentChunk(id=new_id(), resource_id=res.id, user_id=res.user_id, ordinal=i, page_start=c["page_start"],
                            page_end=c["page_end"], heading=c["heading"], text=c["text"], subject=c["subject"],
                            topic_code=c["topic_code"], topic_confidence=c["topic_confidence"], in_scope=c["in_scope"],
                            concepts=c.get("concepts") or None, structure=c.get("structure"))
        db.add(row)
        rows.append(row)
    db.commit()

    stage("embedding", f"{len(rows)} chunks")
    from app.services.embeddings import get_embedder
    from app.services.vectors import index_chunks

    emb_name = get_embedder().name
    stage("indexing")
    index_chunks([{"id": r.id, "user_id": r.user_id, "resource_id": r.resource_id, "text": r.text, "subject": r.subject,
                   "topic_code": r.topic_code, "in_scope": r.in_scope, "page_start": r.page_start, "page_end": r.page_end,
                   "heading": r.heading} for r in rows])
    for r in rows:
        r.embedding_model, r.indexed = emb_name, True

    failed, low = res.failed_pages, res.low_confidence_pages
    readable = [p for p in pages if p.status != "failed" and p.text.strip()]
    detail: list[str] = []
    if not readable:
        reasons = sorted({p.error for p in pages if p.error}) or ["No readable text was found."]
        res.status, res.error = "failed", " ".join(reasons)
        detail.append(res.error)
    else:
        res.error = None
        if failed:
            detail.append(f"{'Page' if len(failed) == 1 else 'Pages'} {', '.join(map(str, failed[:20]))} could not be read: "
                          + (sorted({p.error for p in pages if p.status == 'failed' and p.error}) or ["unknown reason"])[0])
        if low:
            kinds = {p.content_type for p in pages if p.status == "low_confidence"}
            what = "handwriting" if kinds & {"handwriting", "mixed"} else "text"
            detail.append(f"{'Page' if len(low) == 1 else 'Pages'} {', '.join(map(str, low[:20]))}: the {what} was read with low confidence. "
                          f"Compare the extracted text with the original and correct it.")
        if not rows:
            detail.append("Very little text was extracted, so nothing was added to your practice material yet.")
        res.status = "needs_review" if detail else "completed"
    res.status_detail = " ".join(detail) or None
    res.processed_at = utcnow()
    if job is not None:
        record(db, res.user_id, "resource_processed", f"Processed {res.display_name}", f"proc:{res.id}:v{res.processing_version}",
               ref_type="resource", ref_id=res.id,
               payload={"status": res.status, "chunks": len(rows), "scope": res.scope, "failed_pages": failed, "low_confidence_pages": low})
        _set_stage(db, res, job, res.status, res.status_detail or "done")
    else:
        db.commit()


def reindex_from_pages(db: Session, res: Resource) -> None:
    """Rebuild chunks and the search index from stored (possibly corrected) pages, without running OCR again."""
    rows = list(db.scalars(select(DocumentPage).where(DocumentPage.resource_id == res.id).order_by(DocumentPage.page_number)))
    pages = [Page(r.page_number, r.text or "", r.method, r.confidence,
                  "ok" if r.status == "corrected" else r.status, [], r.content_type, r.lines, r.error) for r in rows]
    res.status = "structuring"
    db.commit()
    _index(db, res, None, pages, write_pages=False)
