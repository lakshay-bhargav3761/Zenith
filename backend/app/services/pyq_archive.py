"""CAT previous-year paper archive: PDF validation, import pipeline, question extraction and coverage.

Rules this module enforces:
* A file is stored in Zenith's private storage only when its document is marked ``rehost_permitted``. Other files are
  downloaded to memory, checked (opens, page count, hash, contents), and discarded; the archive links to the source.
* Questions are extracted only from documents Zenith may reproduce. Extracted questions are drafts: they reach the
  practice bank only after an administrator approves each one with a valid syllabus topic and a sourced answer.
* Nothing is generated. Text that cannot be read (images, failed OCR) is flagged for manual review, never filled in.
"""
from __future__ import annotations

import hashlib
import ipaddress
import logging
import re
import socket
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlparse

import fitz  # PyMuPDF
import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import utcnow
from app.models import (
    PyqDocument, PyqDraftQuestion, PyqGroup, PyqImportJob, PyqQuestion, PyqQuestionSource, PyqSession, PyqSlot, PyqYear,
)
from app.services import taxonomy

log = logging.getLogger("zenith.pyq")

FIRST_YEAR, LAST_YEAR = 2015, 2026
SUBJECTS = ("VARC", "DILR", "QA")
# Official section sizes (VARC, DILR, QA) by year, used to judge completeness.
PATTERN: dict[int, tuple[int, int, int]] = {
    **{y: (34, 32, 34) for y in range(2015, 2020)},
    2020: (26, 24, 26),
    **{y: (24, 20, 22) for y in range(2021, 2024)},
    **{y: (24, 22, 22) for y in range(2024, 2027)},
}
MAX_PDF_BYTES = 60 * 1024 * 1024
PARTIAL_LABELS = {"memory_based": "MEMORY_BASED", "reconstructed": "RECONSTRUCTED", "partial": "PARTIAL"}


def expected_count(year: int, subject: str | None) -> int | None:
    p = PATTERN.get(year)
    if not p:
        return None
    return dict(zip(SUBJECTS, p))[subject] if subject else sum(p)


def file_name_for(year: int, slot: int | None, subject: str | None, doc_type: str, verification: str) -> str:
    parts = ["CAT", str(year)]
    if slot:
        parts += ["SLOT", str(slot)]
    if subject:
        parts.append(subject)
    if doc_type in ("paper_with_solutions", "section_with_solutions"):
        parts.append("WITH_SOLUTIONS")
    elif doc_type == "answer_key":
        parts.append("ANSWER_KEY")
    if verification in PARTIAL_LABELS:
        parts.append(PARTIAL_LABELS[verification])
    return "_".join(parts) + ".pdf"


# ---------------------------------------------------------------------------------------------------------------------
# Downloading

class ImportProblem(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _check_public_url(url: str) -> None:
    """Admin-entered URLs must point at public hosts (no internal network access through the importer)."""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ImportProblem("bad_url", "Enter an http(s) link to a PDF file.")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except socket.gaierror:
        raise ImportProblem("dns", f"The host {u.hostname} could not be found.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ImportProblem("blocked_host", "Links to private or local network addresses are not allowed.")


def download_pdf(url: str, *, client: httpx.Client | None = None) -> bytes:
    _check_public_url(url)
    own = client is None
    client = client or httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": "Zenith PYQ importer"})
    try:
        with client.stream("GET", url) as r:
            if r.status_code in (401, 403):
                raise ImportProblem("access_denied", f"The source refused access (HTTP {r.status_code}). Zenith does not bypass sign-ins or paywalls.")
            if r.status_code != 200:
                raise ImportProblem("http", f"The source returned HTTP {r.status_code}.")
            for hop in r.history:
                _check_public_url(str(hop.headers.get("location") or hop.url))
            chunks, size = [], 0
            for chunk in r.iter_bytes():
                size += len(chunk)
                if size > MAX_PDF_BYTES:
                    raise ImportProblem("too_large", "The file is larger than 60 MB.")
                chunks.append(chunk)
    except httpx.HTTPError as e:
        raise ImportProblem("network", f"Download failed: {type(e).__name__}.")
    finally:
        if own:
            client.close()
    data = b"".join(chunks)
    if not data.startswith(b"%PDF"):
        raise ImportProblem("not_pdf", "The link did not return a PDF file (it may be a web page or a sign-up form).")
    return data


# ---------------------------------------------------------------------------------------------------------------------
# Parsing (IIM question-paper layout: "Section : X", "Question Type : MCQ|SA", "Question ID : n", "Q.n", "Options 1. ...")

HEADER_RE = re.compile(r"^(CAT \d{4}\s*[-|].*Question Paper|\d+\s*/\s*\d+)$")
SECTION_RE = re.compile(r"^Section\s*:\s*(.+)$")
QTYPE_RE = re.compile(r"^Question Type\s*:\s*(MCQ|SA|TITA)\b", re.I)
QID_RE = re.compile(r"^Question ID\s*:\s*(\d+)")
QNUM_RE = re.compile(r"^Q\.\s*(\d{1,3})\s*$")
OPTION_RE = re.compile(r"(?:^|\n)\s*(?:Options\s+)?([1-4])\.\s*")


def _subject_of(label: str) -> str | None:
    s = label.lower()
    if "verbal" in s or "varc" in s or "reading" in s:
        return "VARC"
    if "dilr" in s or "data interp" in s or "logical" in s or "lrdi" in s:
        return "DILR"
    if "quant" in s or s.strip().startswith("qa"):
        return "QA"
    return None


@dataclass
class Draft:
    subject: str
    number: int
    page: int
    qtype: str = "mcq"
    qid: str | None = None
    lines: list[str] = field(default_factory=list)
    context: str | None = None


def _page_lines(doc: fitz.Document) -> tuple[list[tuple[int, str]], int]:
    out, empty = [], 0
    for i, page in enumerate(doc, start=1):
        text = page.get_text()
        if len(text.strip()) < 40:
            empty += 1
        for line in text.splitlines():
            line = line.rstrip()
            if line and not HEADER_RE.match(line.strip()):
                out.append((i, line))
    return out, empty


def parse_iim_layout(doc: fitz.Document) -> list[Draft]:
    """Split a paper in the IIM layout into questions, keeping shared passages and DILR data with their questions."""
    lines, _ = _page_lines(doc)
    drafts: list[Draft] = []
    section: str | None = None
    qtype, qid = "mcq", None
    comp: list[str] | None = None
    context: str | None = None
    cur: Draft | None = None
    last: dict[str, int] = {}
    for page, line in lines:
        s = line.strip()
        if m := SECTION_RE.match(s):
            new = _subject_of(m.group(1)) or section
            if new != section:
                context, cur = None, None
            section, comp = new, None
            continue
        if m := QTYPE_RE.match(s):
            qtype, cur = ("tita" if m.group(1).upper() in ("SA", "TITA") else "mcq"), None
            continue
        if m := QID_RE.match(s):
            # Each question block carries its own ID; a shared passage only applies if a Comprehension block follows.
            qid, cur, context = m.group(1), None, None
            continue
        if s.startswith("Comprehension:"):
            comp, cur = [s.removeprefix("Comprehension:").strip()], None
            continue
        m = QNUM_RE.match(s)
        if m and section and int(m.group(1)) == last.get(section, 0) + 1:
            # Question numbers run 1, 2, 3 ... within a section; anything else (e.g. "Q.1" as a quarter label) is text.
            if comp is not None:
                context, comp = "\n".join(x for x in comp if x).strip() or None, None
            last[section] = int(m.group(1))
            cur = Draft(section, int(m.group(1)), page, qtype, qid, [], context)
            drafts.append(cur)
            qtype, qid = "mcq", None
            continue
        if comp is not None:
            comp.append(line)
        elif cur is not None:
            cur.lines.append(line)
    return drafts


def _split_options(body: str) -> tuple[str, list[str]]:
    i = body.find("Options 1.")
    if i == -1:
        m = re.search(r"(?m)^\s*1\.\s*", body)
        if not m or not re.search(r"(?m)^\s*4\.\s*", body[m.start():]):
            return body.strip(), []
        i = m.start()
    stem, rest = body[:i].strip(), body[i:]
    parts = OPTION_RE.split(rest)
    opts = {int(parts[k]): parts[k + 1].strip() for k in range(1, len(parts) - 1, 2)}
    return stem, [opts.get(n, "") for n in (1, 2, 3, 4)]


def _common_prefix(a: str, b: str) -> str:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    cut = a.rfind("\n", 0, n)
    return a[:cut].strip() if cut > 0 else ""


@dataclass
class Extracted:
    subject: str
    number: int
    qtype: str
    stem: str
    options: list[str]
    page: int
    qid: str | None
    group_key: str | None
    group_kind: str | None
    group_context: str | None
    confidence: float
    needs_review: bool
    note: str


def structure(drafts: list[Draft]) -> list[Extracted]:
    """Turn raw drafts into question records; detect shared passages/sets; flag anything unreadable."""
    out: list[Extracted] = []
    bodies = ["\n".join(d.lines) for d in drafts]
    group_of: dict[int, tuple[str, str]] = {}
    gid = 0
    # Shared context written out once ("Comprehension:") ...
    ctx_ids: dict[tuple[str, str], str] = {}
    canonical: dict[str, str] = {}
    for i, d in enumerate(drafts):
        if d.context:
            # The same passage may be repeated before each of its questions with small page-break differences:
            # match on the normalised opening and keep the longest copy.
            key = (d.subject, re.sub(r"\s+", " ", d.context)[:240])
            if key not in ctx_ids:
                gid += 1
                ctx_ids[key] = f"G{gid}"
            g = ctx_ids[key]
            if len(d.context) > len(canonical.get(g, "")):
                canonical[g] = d.context
            group_of[i] = (g, "")
    group_of = {i: (g, canonical[g]) for i, (g, _) in group_of.items()}
    # ... or repeated in front of every question of a set (consecutive questions sharing a long opening).
    i = 0
    while i < len(drafts):
        if i in group_of:
            i += 1
            continue
        j, prefix = i + 1, None
        while j < len(drafts) and drafts[j].subject == drafts[i].subject and j not in group_of:
            p = _common_prefix(bodies[i], bodies[j])
            if len(p) < 200:
                break
            prefix = p if prefix is None or len(p) < len(prefix) else prefix
            j += 1
        if prefix and j - i >= 2:
            gid += 1
            for k in range(i, j):
                group_of[k] = (f"G{gid}", prefix)
                bodies[k] = bodies[k][len(prefix):].strip() if bodies[k].startswith(prefix) else bodies[k]
            i = j
        else:
            i += 1
    for i, d in enumerate(drafts):
        body = bodies[i]
        # Decide the type from the question itself: "Question Type" lines precede the question in some layouts and
        # follow it in others, so they are only a fallback.
        if re.search(r"Type in the answer", body):
            qtype, stem, options = "tita", re.split(r"Type in the answer\s*:?", body)[0].strip(), []
        else:
            stem, options = _split_options(body)
            qtype = "mcq" if options else d.qtype
            if qtype == "tita":
                options = []
        stem = re.sub(r"[ \t]+", " ", stem).strip()
        problems = []
        if len(stem) < 15:
            problems.append("question text is not in the PDF's text layer (probably an image)")
        if qtype == "mcq" and (len(options) != 4 or any(not o for o in options)):
            problems.append("some options are images or could not be read")
        g = group_of.get(i)
        kind = None if not g else ("rc_passage" if d.subject == "VARC" else "dilr_set" if d.subject == "DILR" else "shared_data")
        out.append(Extracted(d.subject, d.number, qtype, stem, options, d.page, d.qid, g[0] if g else None, kind,
                             g[1] if g else None, 0.4 if problems else 0.95, bool(problems), "; ".join(problems)))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Inspection

def inspect_pdf(data: bytes, year: int, subject: str | None) -> dict:
    """Open and check a PDF. Raises ImportProblem when it is unusable."""
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        raise ImportProblem("corrupt", "The file is not a readable PDF.")
    if doc.is_encrypted and not doc.authenticate(""):
        raise ImportProblem("encrypted", "The PDF is password protected.")
    if doc.page_count == 0:
        raise ImportProblem("empty", "The PDF has no pages.")
    _, empty = _page_lines(doc)
    text = "\n".join(p.get_text() for p in doc)
    found_years = sorted({int(y) for y in re.findall(r"CAT[\s\-]?(20[12]\d)", text)})
    drafts = parse_iim_layout(doc)
    counts: dict[str, int] = {}
    for d in drafts:
        counts[d.subject] = counts.get(d.subject, 0) + 1
    expected = expected_count(year, subject)
    total = sum(counts.values()) if drafts else None
    if total and expected:
        completeness = "complete" if total == expected else "partial"
    else:
        completeness = "unknown"
    return {
        "page_count": doc.page_count,
        "pdf_title": ((doc.metadata or {}).get("title") or "")[:300],
        "text_layer": "none" if empty == doc.page_count else "partial" if empty else "full",
        "years_in_text": found_years,
        "year_matches": not found_years or year in found_years,
        "section_counts": counts,
        "question_count": total,
        "expected_questions": expected,
        "completeness": completeness,
        "layout": "iim" if drafts else "other",
        "memory_based_wording": bool(re.search(r"memory[\s\-]*based|as recalled", text, re.I)),
    }


# ---------------------------------------------------------------------------------------------------------------------
# Import jobs

def _log(job: PyqImportJob, msg: str) -> None:
    job.log = [*(job.log or []), {"at": utcnow().isoformat(timespec="seconds"), "msg": msg}]


def run_import(db: Session, job_id: str, *, fetch=download_pdf, storage=None) -> PyqImportJob:
    """Download, validate, de-duplicate, describe and (when permitted) store and extract one document."""
    job = db.get(PyqImportJob, job_id)
    req = job.request
    job.status, job.attempts, job.error = "running", job.attempts + 1, None
    _log(job, f"Attempt {job.attempts}: downloading {req['source_url']}")
    db.commit()
    try:
        data = fetch(req["source_url"])
        digest = hashlib.sha256(data).hexdigest()
        _log(job, f"Downloaded {len(data):,} bytes, SHA-256 {digest[:12]}…")
        dup = db.scalar(select(PyqDocument).where((PyqDocument.sha256 == digest) | (PyqDocument.source_url == req["source_url"])))
        if dup and dup.id != job.document_id:
            job.status, job.document_id = "duplicate", dup.id
            _log(job, f"Already in the archive as {dup.file_name} (CAT {dup.year}, {dup.publisher}). Nothing imported.")
            db.commit()
            return job
        info = inspect_pdf(data, req["year"], req.get("subject"))
        _log(job, f"PDF opens: {info['page_count']} pages, text layer {info['text_layer']}, layout {info['layout']}")
        if not info["year_matches"]:
            raise ImportProblem("year_mismatch", f"The PDF names CAT {', '.join(map(str, info['years_in_text']))}, not CAT {req['year']}.")
        verification = req["verification"]
        if info["memory_based_wording"] and verification in ("verified_source", "third_party_copy"):
            verification = "memory_based"
            _log(job, "The PDF describes itself as memory-based; status set to Memory-Based.")
        doc = db.get(PyqDocument, job.document_id) if job.document_id else None
        if not doc:
            doc = PyqDocument(source_url=req["source_url"])
            db.add(doc)
        doc.year, doc.slot_number, doc.subject = req["year"], req.get("slot_number"), req.get("subject")
        doc.doc_type, doc.publisher, doc.source_page_url = req["doc_type"], req["publisher"], req.get("source_page_url") or ""
        doc.verification, doc.permission, doc.license_note = verification, req["permission"], req.get("license_note") or ""
        doc.verification_note = req.get("note") or ""
        doc.title = req.get("title") or f"CAT {req['year']}" + (f" Slot {req['slot_number']}" if req.get("slot_number") else "") + (f" {req['subject']}" if req.get("subject") else "")
        doc.file_name = file_name_for(doc.year, doc.slot_number, doc.subject, doc.doc_type, verification)
        doc.sha256, doc.size_bytes, doc.downloaded_at, doc.checked_at = digest, len(data), utcnow(), utcnow()
        for k in ("page_count", "pdf_title", "text_layer", "section_counts", "question_count", "expected_questions", "completeness"):
            setattr(doc, k, info[k])
        doc.completeness_checked = info["completeness"] != "unknown"
        doc.has_answer_key = bool(req.get("has_answer_key"))
        doc.answer_key_kind = req.get("answer_key_kind") or ("third_party" if doc.has_answer_key else "none")
        doc.has_solutions = bool(req.get("has_solutions"))
        doc.published = False  # publication is a separate, explicit approval
        db.flush()
        job.document_id = doc.id
        if doc.permission == "rehost_permitted":
            from app.services.storage import get_storage

            key = f"pyq/{doc.year}/{doc.id[:8]}_{doc.file_name}"
            (storage or get_storage()).put(key, data)
            doc.storage_key = key
            _log(job, f"Stored privately as {doc.file_name}.")
            n = extract_into_drafts(db, doc, data)
            _log(job, f"Extracted {n} draft questions for review." if n else "No questions could be extracted automatically; add them by hand.")
        else:
            doc.storage_key = None
            _log(job, "Rehosting is not permitted for this document: the file was checked and discarded; the archive links to the source.")
        job.status = "done"
        _log(job, f"Saved as {doc.file_name}; waiting for publication approval.")
    except ImportProblem as e:
        job.status, job.error = "failed", e.code
        _log(job, f"Failed: {e}")
    except Exception as e:  # unexpected: keep the job retryable
        log.exception("pyq import failed")
        job.status, job.error = "failed", "internal"
        _log(job, f"Failed: {type(e).__name__}")
    db.commit()
    return job


def ocr_page_text(page: fitz.Page) -> tuple[str, float]:
    from PIL import Image

    from app.services.ocr import ocr_image

    pix = page.get_pixmap(dpi=200)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    res = ocr_image(img)
    return res.text, (res.confidence or 0.0)


def extract_into_drafts(db: Session, doc: PyqDocument, data: bytes) -> int:
    """Create review drafts from a permitted document. Existing drafts of the document are replaced unless approved."""
    if doc.permission != "rehost_permitted":
        raise ImportProblem("not_permitted", "Questions are only extracted from documents Zenith may reproduce.")
    pdf = fitz.open(stream=data, filetype="pdf")
    items = structure(parse_iim_layout(pdf))
    if not items:
        return 0
    approved = {(d.subject, d.number) for d in db.scalars(select(PyqDraftQuestion).where(
        PyqDraftQuestion.document_id == doc.id, PyqDraftQuestion.status == "approved"))}
    for d in db.scalars(select(PyqDraftQuestion).where(PyqDraftQuestion.document_id == doc.id, PyqDraftQuestion.status != "approved")):
        db.delete(d)
    db.flush()
    n = 0
    for x in items:
        if (x.subject, x.number) in approved:
            continue
        code, conf, _ = taxonomy.classify_text(f"{x.group_context or ''}\n{x.stem}", x.subject)
        db.add(PyqDraftQuestion(document_id=doc.id, subject=x.subject, number=x.number, qtype=x.qtype, stem=x.stem, options=x.options,
                                group_key=x.group_key, group_kind=x.group_kind, group_context=x.group_context, page_number=x.page,
                                source_question_id=x.qid, topic_code=code, topic_confidence=conf, extraction="text",
                                confidence=x.confidence, needs_review=True, review_note=x.note))
        n += 1
    return n


class ApprovalProblem(Exception):
    pass


def approve_draft(db: Session, draft: PyqDraftQuestion, user_id: str | None) -> PyqQuestion:
    """Publish one reviewed draft into the practice bank, with provenance."""
    doc = db.get(PyqDocument, draft.document_id)
    if doc.permission != "rehost_permitted":
        raise ApprovalProblem("This document may not be reproduced in Zenith.")
    if not doc.slot_number:
        raise ApprovalProblem("Set the document's slot before approving questions.")
    t = taxonomy.get(draft.topic_code or "")
    if not t or t.subject != draft.subject:
        raise ApprovalProblem(f"{draft.subject} Q{draft.number}: choose a {draft.subject} topic from the syllabus.")
    if len(draft.stem.strip()) < 15:
        raise ApprovalProblem(f"{draft.subject} Q{draft.number}: the question text is missing.")
    if draft.qtype == "mcq" and (len(draft.options) != 4 or any(not str(o).strip() for o in draft.options)):
        raise ApprovalProblem(f"{draft.subject} Q{draft.number}: an MCQ needs all four options.")
    ans = (draft.correct_answer or "").strip()
    if not ans or draft.answer_kind not in ("official", "third_party"):
        raise ApprovalProblem(f"{draft.subject} Q{draft.number}: add the answer and say where it comes from (official or third-party key).")
    if draft.qtype == "mcq" and ans.upper() not in {"A", "B", "C", "D"}:
        raise ApprovalProblem(f"{draft.subject} Q{draft.number}: MCQ answers are A, B, C or D.")
    year = db.scalar(select(PyqYear).where(PyqYear.year == doc.year)) or PyqYear(year=doc.year, source_note="")
    db.add(year)
    db.flush()
    slot = db.scalar(select(PyqSlot).where(PyqSlot.year_id == year.id, PyqSlot.slot_number == doc.slot_number))
    if not slot:
        slot = PyqSlot(year_id=year.id, slot_number=doc.slot_number, label=f"Slot {doc.slot_number}", verification=doc.verification,
                       is_complete=False, source=f"{doc.publisher}: {doc.source_url}", license_note=doc.license_note)
        db.add(slot)
        db.flush()
    if db.scalar(select(PyqQuestion.id).where(PyqQuestion.slot_id == slot.id, PyqQuestion.subject == draft.subject,
                                              PyqQuestion.number == draft.number)):
        raise ApprovalProblem(f"{draft.subject} Q{draft.number} of this slot is already in the bank.")
    group_id = None
    if draft.group_key and draft.group_context:
        title = {"rc_passage": "Reading comprehension passage", "dilr_set": "DILR set"}.get(draft.group_kind or "", "Shared data")
        g = db.scalar(select(PyqGroup).where(PyqGroup.slot_id == slot.id, PyqGroup.subject == draft.subject, PyqGroup.context == draft.group_context))
        if not g:
            order = db.scalar(select(func.count()).select_from(PyqGroup).where(PyqGroup.slot_id == slot.id)) or 0
            g = PyqGroup(slot_id=slot.id, subject=draft.subject, kind=draft.group_kind or "shared_data", title=title,
                         context=draft.group_context, order=order)
            db.add(g)
            db.flush()
        group_id = g.id
    q = PyqQuestion(slot_id=slot.id, group_id=group_id, subject=draft.subject, number=draft.number, topic_code=t.code,
                    qtype=draft.qtype, stem=draft.stem, options=list(draft.options),
                    correct_answer=ans.upper() if draft.qtype == "mcq" else ans, solution=draft.solution or "",
                    is_reconstructed=doc.verification in ("memory_based", "reconstructed", "partial"),
                    answer_key_source=("Official answer key" if draft.answer_kind == "official" else "Third-party answer key") + f" ({doc.publisher})")
    db.add(q)
    db.flush()
    db.add(PyqQuestionSource(question_id=q.id, document_id=doc.id, page_number=draft.page_number,
                             source_question_id=draft.source_question_id, answer_kind=draft.answer_kind, approved_by=user_id))
    draft.status, draft.question_id, draft.needs_review = "approved", q.id, False
    return q


# ---------------------------------------------------------------------------------------------------------------------
# Coverage

AVAILABLE = ("verified_source", "third_party_copy")


def slot_status(docs: list[PyqDocument]) -> str:
    """unavailable | available (stored in Zenith) | link_only (complete paper, external link) | memory_based | reconstructed | partial"""
    live = [d for d in docs if d.published and d.verification != "rejected"]
    if not live:
        return "unavailable"
    if any(d.subject is None and d.completeness == "complete" and d.verification in AVAILABLE for d in live):
        return "available" if any(d.permission == "rehost_permitted" for d in live) else "link_only"
    for v in ("memory_based", "reconstructed"):
        if any(d.verification == v for d in live):
            return v
    return "partial"


def subject_state(live: list[PyqDocument], sub: str) -> str:
    """complete | partial | missing for one section of a slot."""
    if any(d.subject is None and d.completeness == "complete" for d in live):
        return "complete"
    sec = [d for d in live if d.subject == sub or (d.subject is None and d.section_counts.get(sub))]
    if not sec:
        return "missing"
    return "complete" if any(d.completeness == "complete" for d in sec) else "partial"


def coverage(db: Session) -> list[dict]:
    sessions = list(db.scalars(select(PyqSession).order_by(PyqSession.year, PyqSession.slot_number)))
    docs = list(db.scalars(select(PyqDocument).order_by(PyqDocument.year, PyqDocument.slot_number, PyqDocument.subject)))
    qcount = dict(db.execute(select(PyqYear.year, func.count(PyqQuestion.id)).join(PyqSlot, PyqSlot.year_id == PyqYear.id)
                             .join(PyqQuestion, PyqQuestion.slot_id == PyqSlot.id).group_by(PyqYear.year)).all())
    out = []
    for year in range(FIRST_YEAR, LAST_YEAR + 1):
        ys = [s for s in sessions if s.year == year]
        ydocs = [d for d in docs if d.year == year]
        slots = []
        for s in ys:
            sd = [d for d in ydocs if d.slot_number == s.slot_number]
            live = [d for d in sd if d.published and d.verification != "rejected"]
            subjects = {sub: subject_state(live, sub) for sub in SUBJECTS}
            missing = [f"{sub} section ({state})" for sub, state in subjects.items() if state != "complete"]
            if not any(d.has_answer_key for d in live):
                missing.append("answer key")
            if not any(d.permission == "rehost_permitted" for d in live):
                missing.append("permission to store the PDF or its questions in Zenith")
            slots.append({
                "slot": s.slot_number, "exam_date": s.exam_date.isoformat() if s.exam_date else None, "time": s.time_window,
                "status": slot_status(sd),
                "documents": [{"file_name": d.file_name, "publisher": d.publisher, "type": d.doc_type, "subject": d.subject,
                               "verification": d.verification, "permission": d.permission, "pages": d.page_count,
                               "questions": d.question_count, "expected": d.expected_questions, "completeness": d.completeness,
                               "answer_key": d.has_answer_key, "solutions": d.has_solutions, "published": d.published,
                               "source_url": d.source_url} for d in sd],
                "subjects": subjects, "missing": missing,
            })
        rejected = [d for d in ydocs if d.verification == "rejected" or (d.slot_number is None and not d.published)]
        out.append({"year": year, "slots": slots, "imported_questions": qcount.get(year, 0),
                    "unassigned_or_rejected": [{"file_name": d.file_name, "publisher": d.publisher, "note": d.verification_note,
                                                "source_url": d.source_url} for d in rejected]})
    return out


def parse_date(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None
