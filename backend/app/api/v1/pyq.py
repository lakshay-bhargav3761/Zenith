from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import current_user
from app.db import get_db, new_id
from app.models import (
    Bookmark, PyqDocument, PyqGroup, PyqPaperStatus, PyqQuestion, PyqQuestionSource, PyqResponse, PyqSession, PyqSlot, PyqYear, QuestionAttempt, User,
)
from app.services import taxonomy
from app.services.pyq_archive import FIRST_YEAR, LAST_YEAR, SUBJECTS, slot_status, subject_state
from app.services.activity import log_study, record
from app.services.performance import record_attempt
from app.services.revision import schedule_for_topic
from app.services.validation import answers_match

router = APIRouter(prefix="/pyq", tags=["pyq"])


@router.get("/years")
def years(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Only imported years and slots are listed; nothing is inferred for missing slots."""
    out = []
    for y in db.scalars(select(PyqYear).order_by(PyqYear.year.desc())):
        slots = []
        for s in db.scalars(select(PyqSlot).where(PyqSlot.year_id == y.id).order_by(PyqSlot.slot_number)):
            counts = dict(db.execute(select(PyqQuestion.subject, func.count()).where(PyqQuestion.slot_id == s.id).group_by(PyqQuestion.subject)).all())
            attempted = db.scalar(select(func.count(func.distinct(QuestionAttempt.pyq_question_id))).where(
                QuestionAttempt.user_id == user.id, QuestionAttempt.pyq_question_id.in_(select(PyqQuestion.id).where(PyqQuestion.slot_id == s.id))))
            slots.append({"id": s.id, "slot_number": s.slot_number, "label": s.label, "verification": s.verification,
                          "is_complete": s.is_complete, "source": s.source, "license_note": s.license_note,
                          "subjects": {k: counts.get(k, 0) for k in ("VARC", "DILR", "QA") if counts.get(k)},
                          "attempted": attempted, "total": sum(counts.values())})
        if slots:
            out.append({"year": y.year, "source_note": y.source_note, "slots": slots})
    return out


def doc_out(d: PyqDocument, practice_count: int) -> dict:
    stored = bool(d.storage_key)
    file_url = None
    if stored:
        from app.services.storage import get_storage

        file_url = get_storage().signed_url(d.storage_key, d.file_name, inline=True)
    return {
        "id": d.id, "title": d.title, "file_name": d.file_name, "subject": d.subject, "doc_type": d.doc_type, "publisher": d.publisher,
        "verification": d.verification, "verification_note": d.verification_note, "permission": d.permission,
        "license_note": d.license_note, "page_count": d.page_count, "question_count": d.question_count,
        "expected_questions": d.expected_questions, "section_counts": d.section_counts or {}, "completeness": d.completeness,
        "completeness_checked": d.completeness_checked, "has_answer_key": d.has_answer_key, "answer_key_kind": d.answer_key_kind,
        "has_solutions": d.has_solutions, "checked_at": d.checked_at, "source_page_url": d.source_page_url,
        "stored": stored, "practice_questions": practice_count,
        # Only actions the document actually supports are offered.
        "actions": {
            "open": file_url or d.source_url,
            "open_external": not stored,
            "download": get_storage_download(d) if stored else None,
            "solutions": (file_url or d.source_url) if d.has_solutions else None,
            "practice": practice_count > 0,
        },
    }


def get_storage_download(d: PyqDocument) -> str:
    from app.services.storage import get_storage

    return get_storage().signed_url(d.storage_key, d.file_name, inline=False)


@router.get("/archive")
def archive(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every CAT year 2015–2026 with the slots that actually took place and the published documents for each.

    Years and slots with nothing available are listed too, marked unavailable, so gaps are visible rather than hidden."""
    sessions = list(db.scalars(select(PyqSession).order_by(PyqSession.year.desc(), PyqSession.slot_number)))
    docs = list(db.scalars(select(PyqDocument).where(PyqDocument.published.is_(True), PyqDocument.verification != "rejected")))
    practice = dict(db.execute(select(PyqQuestionSource.document_id, func.count()).group_by(PyqQuestionSource.document_id)).all())
    slot_ids = {(y, n): sid for sid, y, n in db.execute(select(PyqSlot.id, PyqYear.year, PyqSlot.slot_number)
                                                        .join(PyqYear, PyqYear.id == PyqSlot.year_id))}
    qcounts = dict(db.execute(select(PyqQuestion.slot_id, func.count()).group_by(PyqQuestion.slot_id)).all())
    order = {"full_paper": 0, "paper_with_solutions": 1, "section_paper": 2, "section_with_solutions": 3, "answer_key": 4}
    own = {(p.year, p.slot_number): p.status for p in db.scalars(select(PyqPaperStatus).where(PyqPaperStatus.user_id == user.id))}
    solved = dict(db.execute(select(PyqQuestion.slot_id, func.count(func.distinct(QuestionAttempt.pyq_question_id)))
                             .join(QuestionAttempt, QuestionAttempt.pyq_question_id == PyqQuestion.id)
                             .where(QuestionAttempt.user_id == user.id, QuestionAttempt.outcome != "unattempted").group_by(PyqQuestion.slot_id)).all())

    def progress(year: int, slot: int, sid: str | None) -> dict:
        """Papers in Zenith are measured from recorded answers. Papers solved elsewhere use what the student marked."""
        total = qcounts.get(sid, 0) if sid else 0
        if total:
            n = solved.get(sid, 0)
            return {"status": "completed" if n >= total else "in_progress" if n else "not_attempted", "tracked": True, "attempted": n}
        return {"status": own.get((year, slot), "not_attempted"), "tracked": False, "attempted": 0}

    years = []
    for year in range(LAST_YEAR, FIRST_YEAR - 1, -1):
        slots = []
        for s in (x for x in sessions if x.year == year):
            sd = sorted((d for d in docs if d.year == year and d.slot_number == s.slot_number),
                        key=lambda d: (d.subject is not None, order.get(d.doc_type, 9), SUBJECTS.index(d.subject) if d.subject else -1, d.publisher))
            sid = slot_ids.get((year, s.slot_number))
            slots.append({"slot_number": s.slot_number, "exam_date": s.exam_date, "time_window": s.time_window, "date_source": s.date_source,
                          "status": slot_status(sd), "subjects": {sub: subject_state(sd, sub) for sub in SUBJECTS},
                          "practice_slot_id": sid, "practice_questions": qcounts.get(sid, 0) if sid else 0,
                          "progress": progress(year, s.slot_number, sid),
                          "documents": [doc_out(d, practice.get(d.id, 0)) for d in sd]})
        years.append({"year": year, "slots": slots,
                      "status": "unavailable" if not slots or all(x["status"] == "unavailable" for x in slots) else
                      "available" if all(x["status"] in ("available", "link_only") for x in slots) else "partial"})
    return {"years": years, "practice_available": bool(qcounts)}


class PaperStatusIn(BaseModel):
    status: str = Field(pattern="^(not_attempted|in_progress|completed)$")


@router.put("/papers/{year}/{slot_number}/status")
def set_paper_status(year: int, slot_number: int, body: PaperStatusIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not db.scalar(select(PyqSession.id).where(PyqSession.year == year, PyqSession.slot_number == slot_number)):
        raise HTTPException(404, "No such paper")
    row = db.get(PyqPaperStatus, (user.id, year, slot_number))
    if body.status == "not_attempted":
        if row:
            db.delete(row)
    elif row:
        row.status = body.status
    else:
        db.add(PyqPaperStatus(user_id=user.id, year=year, slot_number=slot_number, status=body.status))
    db.commit()
    return {"status": body.status}


def q_out(q: PyqQuestion, attempts: list[QuestionAttempt], bookmarked: bool, marked: bool, reveal: bool) -> dict:
    last = attempts[0] if attempts else None
    item = {"id": q.id, "slot_id": q.slot_id, "number": q.number, "subject": q.subject, "group_id": q.group_id, "topic_code": q.topic_code,
            "topic": taxonomy.label(q.topic_code), "difficulty": q.difficulty, "qtype": q.qtype, "stem": q.stem, "options": q.options,
            "is_reconstructed": q.is_reconstructed, "bookmarked": bookmarked, "marked_for_review": marked,
            "attempts": [{"selected": a.selected_answer, "outcome": a.outcome, "time_seconds": a.time_seconds, "attempted_at": a.attempted_at} for a in attempts[:10]],
            "status": last.outcome if last else "unattempted"}
    if reveal:
        item |= {"correct_answer": q.correct_answer, "solution": q.solution, "answer_key_source": q.answer_key_source}
    return item


@router.get("/questions")
def questions(slot_id: str | None = None, year: int | None = None, subject: str | None = None, topic: str | None = None,
              difficulty: str | None = None, status: str | None = Query(None, pattern="^(attempted|unattempted|bookmarked|incorrect)$"),
              q: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=200),
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(PyqQuestion).join(PyqSlot, PyqSlot.id == PyqQuestion.slot_id).join(PyqYear, PyqYear.id == PyqSlot.year_id)
    if slot_id:
        stmt = stmt.where(PyqQuestion.slot_id == slot_id)
    if year:
        stmt = stmt.where(PyqYear.year == year)
    if subject:
        stmt = stmt.where(PyqQuestion.subject == subject)
    if topic:
        stmt = stmt.where(PyqQuestion.topic_code.like(topic + "%"))
    if difficulty:
        stmt = stmt.where(PyqQuestion.difficulty == difficulty)
    if q:
        stmt = stmt.where(func.lower(PyqQuestion.stem).like(f"%{q.lower()}%"))
    attempted_ids = select(QuestionAttempt.pyq_question_id).where(QuestionAttempt.user_id == user.id, QuestionAttempt.source == "pyq")
    if status == "attempted":
        stmt = stmt.where(PyqQuestion.id.in_(attempted_ids))
    elif status == "unattempted":
        stmt = stmt.where(PyqQuestion.id.notin_(attempted_ids))
    elif status == "incorrect":
        stmt = stmt.where(PyqQuestion.id.in_(attempted_ids.where(QuestionAttempt.outcome == "incorrect")))
    elif status == "bookmarked":
        stmt = stmt.where(PyqQuestion.id.in_(select(Bookmark.question_id).where(Bookmark.user_id == user.id, Bookmark.question_kind == "pyq")))
    # Papers keep their original order everywhere: year, slot, then VARC → DILR → QA, then question number.
    section_order = case({"VARC": 0, "DILR": 1, "QA": 2}, value=PyqQuestion.subject, else_=3)
    rows = list(db.scalars(stmt.order_by(PyqYear.year.desc(), PyqSlot.slot_number, section_order, PyqQuestion.number)))
    total = len(rows)
    rows = rows[(page - 1) * page_size: page * page_size]
    ids = [r.id for r in rows]
    atts: dict[str, list] = {}
    for a in db.scalars(select(QuestionAttempt).where(QuestionAttempt.user_id == user.id, QuestionAttempt.pyq_question_id.in_(ids))
                        .order_by(QuestionAttempt.attempted_at.desc())):
        atts.setdefault(a.pyq_question_id, []).append(a)
    bms = set(db.scalars(select(Bookmark.question_id).where(Bookmark.user_id == user.id, Bookmark.question_kind == "pyq", Bookmark.question_id.in_(ids))))
    marks = set(db.scalars(select(PyqResponse.question_id).where(PyqResponse.user_id == user.id, PyqResponse.marked_for_review.is_(True),
                                                                 PyqResponse.question_id.in_(ids))))
    groups = {g.id: g for g in db.scalars(select(PyqGroup).where(PyqGroup.id.in_({r.group_id for r in rows if r.group_id})))}
    return {"items": [q_out(r, atts.get(r.id, []), r.id in bms, r.id in marks, reveal=bool(atts.get(r.id))) for r in rows],
            "groups": [{"id": g.id, "kind": g.kind, "title": g.title, "context": g.context, "subject": g.subject} for g in groups.values()],
            "total": total, "page": page}


class AttemptIn(BaseModel):
    answer: str | None = Field(None, max_length=200)
    time_seconds: int = Field(0, ge=0, le=3600)
    client_attempt_id: str = Field(default_factory=new_id, min_length=8, max_length=64)


@router.post("/questions/{qid}/attempt")
def attempt(qid: str, body: AttemptIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.get(PyqQuestion, qid)
    if not q:
        raise HTTPException(404, "Question not found")
    ans = (body.answer or "").strip()
    if not ans:
        raise HTTPException(422, "Enter or choose an answer before submitting")
    if q.qtype == "mcq":
        ans = ans.upper()
        if ans not in {"A", "B", "C", "D"}:
            raise HTTPException(422, "Choose one of the options")
    ok = answers_match(ans, q.correct_answer, q.qtype)
    att, created = record_attempt(db, user_id=user.id, source="pyq", key=f"pyq:{q.id}:{body.client_attempt_id}", subject=q.subject,
                                  topic_code=q.topic_code, difficulty=q.difficulty, qtype=q.qtype, selected=ans, correct_answer=q.correct_answer,
                                  is_correct=ok, time_seconds=body.time_seconds, pyq_question_id=q.id)
    if created:
        slot = db.get(PyqSlot, q.slot_id)
        y = db.get(PyqYear, slot.year_id)
        log_study(db, user.id, body.time_seconds, "pyq", f"pyq:{att.id}")
        record(db, user.id, "pyq_attempt", f"CAT {y.year} {slot.label} · {q.subject} Q{q.number}: {att.outcome}", f"pyq-att:{att.id}",
               subject=q.subject, topic_code=q.topic_code, ref_type="pyq_question", ref_id=q.id,
               payload={"year": y.year, "slot": slot.label, "slot_id": slot.id, "outcome": att.outcome, "selected": ans, "time_seconds": body.time_seconds})
        if not ok:
            schedule_for_topic(db, user.id, q.topic_code, origin="pyq", question_refs=[q.id])
        db.commit()
        from app.services.weakness import refresh_user

        refresh_user(db, user.id, [q.topic_code])
        db.commit()
    atts = list(db.scalars(select(QuestionAttempt).where(QuestionAttempt.user_id == user.id, QuestionAttempt.pyq_question_id == q.id)
                           .order_by(QuestionAttempt.attempted_at.desc())))
    bm = db.scalar(select(Bookmark.id).where(Bookmark.user_id == user.id, Bookmark.question_kind == "pyq", Bookmark.question_id == q.id)) is not None
    mk = db.scalar(select(PyqResponse.marked_for_review).where(PyqResponse.user_id == user.id, PyqResponse.question_id == q.id)) or False
    return {"is_correct": ok, "outcome": att.outcome, "question": q_out(q, atts, bm, mk, reveal=True)}


class MarkIn(BaseModel):
    marked_for_review: bool


@router.put("/questions/{qid}/mark")
def mark(qid: str, body: MarkIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not db.get(PyqQuestion, qid):
        raise HTTPException(404, "Question not found")
    r = db.scalar(select(PyqResponse).where(PyqResponse.user_id == user.id, PyqResponse.question_id == qid))
    if not r:
        r = PyqResponse(user_id=user.id, question_id=qid)
        db.add(r)
    r.marked_for_review = body.marked_for_review
    db.commit()
    return {"marked_for_review": r.marked_for_review}


_ = or_
