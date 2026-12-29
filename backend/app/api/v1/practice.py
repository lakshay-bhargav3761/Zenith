from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import current_user
from app.db import get_db, utcnow
from app.models import Bookmark, PracticeGroup, PracticeQuestion, PracticeResponse, PracticeSession, QuestionAttempt, RevisionHistory, RevisionTask, User
from app.services import revision, taxonomy, varc_engine
from app.services.activity import lock_user, log_study, record
from app.services.generation import AlreadyMade, GenerationError, GenRequest, generate
from app.services.performance import record_attempt
from app.services.revision import schedule_for_topic
from app.services.serializers import active_session_id
from app.services.validation import answer_format, answers_match, clarify_sign, clean_sequence, sign_slip

router = APIRouter(prefix="/practice", tags=["practice"])


class GenerateIn(BaseModel):
    subject: str = Field(pattern="^(QA|DILR|VARC)$")
    chapter_code: str | None = None
    topic_codes: list[str] = Field(default_factory=list, max_length=20)
    difficulty: str = Field("mixed", pattern="^(easy|medium|hard|mixed)$")
    count: int = Field(10, ge=1, le=30)
    mode: str = Field("custom", pattern="^(custom|adaptive)$")
    timer_minutes: int | None = Field(None, ge=1, le=180)
    resource_ids: list[str] = Field(default_factory=list, max_length=20)
    prefer_weak_topics: bool = False
    # VARC only
    rc_passages: int | None = Field(None, ge=0, le=10)
    questions_per_passage: int | None = Field(None, ge=1, le=5)
    area: str | None = Field(None, max_length=20)
    source: str = Field("auto", pattern="^(auto|library|ai)$")


class ResponseIn(BaseModel):
    answer: str | None = Field(None, max_length=200)
    marked_for_review: bool | None = None
    time_seconds: int = Field(0, ge=0, le=3600)
    clear: bool = False


class ProgressIn(BaseModel):
    elapsed_seconds: int = Field(ge=0, le=6 * 3600)
    position: int | None = Field(None, ge=0, le=100)


def _owned(db: Session, sid: str, user: User) -> PracticeSession:
    s = db.get(PracticeSession, sid)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Practice session not found")
    return s


def session_summary(s: PracticeSession, n_questions: int | None = None) -> dict:
    return {"id": s.id, "title": s.title, "subject": s.subject, "topic_codes": s.topic_codes,
            "topics": [taxonomy.label(t) for t in s.topic_codes[:6]], "difficulty": s.difficulty, "mode": s.mode,
            "status": s.status, "generator": s.generator, "timer_seconds": s.timer_seconds, "elapsed_seconds": s.elapsed_seconds,
            "question_count": n_questions, "summary": s.summary, "created_at": s.created_at, "completed_at": s.completed_at,
            "parent_session_id": s.parent_session_id}


def _run(db: Session, user: User, req: GenRequest) -> dict:
    try:
        s = generate(db, user, req)
    except GenerationError as e:
        db.rollback()
        raise HTTPException(e.status, str(e))
    return get_session_payload(db, s, user)


@router.post("/generate", status_code=201)
def generate_practice(body: GenerateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _run(db, user, GenRequest(**body.model_dump()))


@router.get("/varc/options")
def varc_options(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What VARC sets can be made of, so the form can only ask for what exists."""
    from app.services.llm import get_provider

    return {**varc_engine.options(db), "ai": get_provider() is not None}


@router.get("/sessions")
def list_sessions(subject: str | None = None, status: str | None = None, page: int = Query(1, ge=1),
                  page_size: int = Query(20, ge=1, le=100), user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(PracticeSession).where(PracticeSession.user_id == user.id)
    if subject:
        stmt = stmt.where(PracticeSession.subject == subject)
    if status:
        stmt = stmt.where(PracticeSession.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = list(db.scalars(stmt.order_by(PracticeSession.created_at.desc()).offset((page - 1) * page_size).limit(page_size)))
    counts = dict(db.execute(select(PracticeQuestion.session_id, func.count()).where(
        PracticeQuestion.session_id.in_([r.id for r in rows])).group_by(PracticeQuestion.session_id)).all())
    return {"items": [session_summary(r, counts.get(r.id, 0)) for r in rows], "total": total, "page": page, "page_size": page_size}


def _format(q: PracticeQuestion) -> dict:
    """VARC orders and sentence numbers are not quantities: their format is stored with the question. The rest is read off the question."""
    kept = (q.meta or {}).get("answer_format") or {}
    return kept if kept.get("type") in {"sequence", "sentence"} else answer_format({"qtype": q.qtype, "stem": q.stem})


def get_session_payload(db: Session, s: PracticeSession, user: User) -> dict:
    completed = s.status == "completed"
    groups = {g.id: g for g in db.scalars(select(PracticeGroup).where(PracticeGroup.session_id == s.id))}
    qs = list(db.scalars(select(PracticeQuestion).where(PracticeQuestion.session_id == s.id).order_by(PracticeQuestion.order)))
    resp = {r.question_id: r for r in db.scalars(select(PracticeResponse).where(PracticeResponse.session_id == s.id))}
    bms = set(db.scalars(select(Bookmark.question_id).where(Bookmark.user_id == user.id, Bookmark.question_kind == "practice",
                                                            Bookmark.question_id.in_([q.id for q in qs]))))
    attempts = {a.practice_question_id: a for a in db.scalars(select(QuestionAttempt).where(QuestionAttempt.practice_session_id == s.id))}
    out_q = []
    for q in qs:
        r = resp.get(q.id)
        item = {"id": q.id, "order": q.order, "group_id": q.group_id, "subject": q.subject, "topic_code": q.topic_code,
                "topic": taxonomy.label(q.topic_code), "chapter": taxonomy.get(q.topic_code).chapter,
                "subtopic": taxonomy.get(q.topic_code).subtopic, "difficulty": q.difficulty, "qtype": q.qtype, "stem": clarify_sign(q.stem),
                "options": q.options, "answer_format": _format(q),
                "response": {"answer": r.answer if r else None, "marked_for_review": r.marked_for_review if r else False,
                             "visited": r.visited if r else False, "time_seconds": r.time_seconds if r else 0},
                "bookmarked": q.id in bms}
        if completed:  # solutions are revealed only after the session is submitted
            a = attempts.get(q.id)
            item |= {"correct_answer": q.correct_answer, "explanation": q.explanation, "formulas": q.formulas,
                     "source_refs": q.source_refs, "validation": q.validation, "outcome": a.outcome if a else "unattempted",
                     "sign_slip": bool(a and a.outcome == "incorrect" and sign_slip(a.selected_answer, q.correct_answer, q.qtype))}
        out_q.append(item)
    rev_id = (s.generation_report or {}).get("revision_id")
    rev = db.get(RevisionTask, rev_id) if rev_id else None
    link = None
    if rev and rev.user_id == user.id:
        done = db.scalar(select(RevisionHistory).where(RevisionHistory.task_id == rev.id))
        link = {"id": rev.id, "status": rev.status, "subtopic": taxonomy.get(rev.topic_code).subtopic,
                "completed_here": rev.status == "completed" and rev.session_id == s.id and rev.result is not None,
                "rating": done.self_rating if done else None, "next_due_date": done.next_due_date if done else None}
    return {**session_summary(s, len(qs)), "revision": link, "retrieval": s.retrieval, "generation_report": s.generation_report, "position": s.position,
            "groups": [{"id": g.id, "kind": g.kind, "title": g.title, "context": g.context, "data": g.data or {}} for g in sorted(groups.values(), key=lambda g: g.order)],
            "questions": out_q}


@router.get("/sessions/{sid}")
def get_session(sid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Reopens exactly what was generated and saved; never regenerates."""
    return get_session_payload(db, _owned(db, sid, user), user)


@router.post("/sessions/{sid}/start")
def start_session(sid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Starts (or resumes) a session in Focus Mode. Only one session can be active at a time."""
    s = _owned(db, sid, user)
    if s.status == "completed":
        raise HTTPException(409, "This session has been submitted")
    active = active_session_id(db, user.id)
    if active and active != s.id:
        raise HTTPException(409, "Another practice session is still active. Submit it before starting a new one.")
    if s.status == "ready":
        s.status, s.started_at = "in_progress", utcnow()
    s.focus_at = s.focus_at or utcnow()
    db.commit()
    return session_summary(s)


@router.post("/sessions/{sid}/exit")
def exit_session(sid: str, body: ProgressIn | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Leaves Focus Mode without submitting. Nothing is scored; the answers and time are kept and can be resumed."""
    s = _owned(db, sid, user)
    if s.status != "completed" and body:
        s.elapsed_seconds = max(s.elapsed_seconds, body.elapsed_seconds)
        s.position = s.position if body.position is None else body.position
    s.focus_at = None
    db.commit()
    return session_summary(s)


@router.put("/sessions/{sid}/questions/{qid}/response")
def save_response(sid: str, qid: str, body: ResponseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _owned(db, sid, user)
    if s.status == "completed":
        raise HTTPException(409, "This session has been submitted")
    q = db.get(PracticeQuestion, qid)
    if not q or q.session_id != s.id:
        raise HTTPException(404, "Question not found")
    if body.answer is not None and q.qtype == "mcq" and body.answer.upper() not in {"A", "B", "C", "D"}:
        raise HTTPException(422, "Choose one of the options")
    r = db.scalar(select(PracticeResponse).where(PracticeResponse.session_id == s.id, PracticeResponse.question_id == q.id))
    if not r:
        r = PracticeResponse(session_id=s.id, question_id=q.id, time_seconds=0)
        db.add(r)
    if body.clear:
        r.answer = None
    elif body.answer is not None:
        fmt = _format(q)
        r.answer = (body.answer.strip().upper() if q.qtype == "mcq" else clean_sequence(body.answer, 4) if fmt["type"] == "sequence"
                    else body.answer.strip())
    if body.marked_for_review is not None:
        r.marked_for_review = body.marked_for_review
    r.visited = True
    r.time_seconds = (r.time_seconds or 0) + body.time_seconds
    if s.status == "ready":
        s.status, s.started_at = "in_progress", utcnow()
    db.commit()
    return {"answer": r.answer, "marked_for_review": r.marked_for_review, "time_seconds": r.time_seconds, "visited": True}


@router.post("/sessions/{sid}/progress")
def save_progress(sid: str, body: ProgressIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _owned(db, sid, user)
    if s.status != "completed":
        s.elapsed_seconds = max(s.elapsed_seconds, body.elapsed_seconds)
        if body.position is not None:
            s.position = body.position
        db.commit()
    return {"elapsed_seconds": s.elapsed_seconds}


@router.post("/sessions/{sid}/submit")
def submit_session(sid: str, body: ProgressIn | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _owned(db, sid, user)
    lock_user(db, user.id)  # two submits at the same moment (double click, time running out) are handled one by one
    db.refresh(s)
    if s.status == "completed":
        db.rollback()
        return get_session_payload(db, _owned(db, sid, user), user)  # idempotent
    if body:
        s.elapsed_seconds = max(s.elapsed_seconds, body.elapsed_seconds)
    qs = list(db.scalars(select(PracticeQuestion).where(PracticeQuestion.session_id == s.id).order_by(PracticeQuestion.order)))
    resp = {r.question_id: r for r in db.scalars(select(PracticeResponse).where(PracticeResponse.session_id == s.id))}
    by_topic: dict[str, dict] = defaultdict(lambda: {"correct": 0, "incorrect": 0, "unattempted": 0, "time": 0})
    by_diff: dict[str, dict] = defaultdict(lambda: {"correct": 0, "total": 0})
    totals = {"correct": 0, "incorrect": 0, "unattempted": 0}
    total_time = 0
    for q in qs:
        r = resp.get(q.id)
        ans = r.answer if r else None
        ok = answers_match(ans, q.correct_answer, q.qtype)
        t = r.time_seconds if r else 0
        att, _ = record_attempt(db, user_id=user.id, source="practice", key=f"practice:{q.id}", subject=q.subject, topic_code=q.topic_code,
                                difficulty=q.difficulty, qtype=q.qtype, selected=ans, correct_answer=q.correct_answer, is_correct=ok,
                                time_seconds=t, practice_session_id=s.id, practice_question_id=q.id)
        totals[att.outcome] += 1
        by_topic[q.topic_code][att.outcome] += 1
        by_topic[q.topic_code]["time"] += t
        if att.outcome != "unattempted":
            by_diff[q.difficulty]["total"] += 1
            by_diff[q.difficulty]["correct"] += int(ok)
        total_time += t
    attempted = totals["correct"] + totals["incorrect"]
    s.summary = {
        **totals, "total": len(qs), "accuracy": round(totals["correct"] / attempted, 4) if attempted else None,
        "time_seconds": max(s.elapsed_seconds, total_time), "avg_time_seconds": round(total_time / attempted, 1) if attempted else None,
        "topics": [{"topic_code": k, "topic": taxonomy.label(k), **v,
                    "accuracy": round(v["correct"] / (v["correct"] + v["incorrect"]), 4) if v["correct"] + v["incorrect"] else None}
                   for k, v in by_topic.items()],
        "difficulty": {k: {**v, "accuracy": round(v["correct"] / v["total"], 4) if v["total"] else None} for k, v in by_diff.items()},
    }
    s.status, s.completed_at, s.focus_at = "completed", utcnow(), None
    log_study(db, user.id, s.summary["time_seconds"], "practice", f"practice:{s.id}")
    record(db, user.id, "practice_completed", f"Completed {s.title}: {totals['correct']}/{len(qs)} correct", f"practice-done:{s.id}",
           subject=s.subject, ref_type="practice_session", ref_id=s.id, payload=s.summary)
    done = revision.complete_from_session(db, user, s)
    # Topics with mistakes are scheduled for spaced revision automatically. A completed revision has just set its own next date.
    for code, v in by_topic.items():
        if done and done[1] and code == done[0].topic_code:
            continue
        if v["incorrect"]:
            schedule_for_topic(db, user.id, code, origin="practice", question_refs=[q.id for q in qs if q.topic_code == code])
    db.commit()
    from app.services.weakness import refresh_user

    refresh_user(db, user.id, [k for k in by_topic])
    db.commit()
    return get_session_payload(db, s, user)


def _copy_set(db: Session, qs: list[PracticeQuestion], new: PracticeSession) -> PracticeSession:
    """Adds `new` with exact copies of the given questions, including the DILR sets or passages they belong to."""
    db.add(new)
    db.flush()
    gmap: dict[str, str] = {}
    for g in db.scalars(select(PracticeGroup).where(PracticeGroup.id.in_({q.group_id for q in qs if q.group_id}))):
        ng = PracticeGroup(session_id=new.id, kind=g.kind, title=g.title, context=g.context, data=g.data, order=g.order)
        db.add(ng)
        db.flush()
        gmap[g.id] = ng.id
    for i, q in enumerate(qs):
        db.add(PracticeQuestion(session_id=new.id, group_id=gmap.get(q.group_id), order=i, subject=q.subject, topic_code=q.topic_code,
                                difficulty=q.difficulty, qtype=q.qtype, stem=q.stem, options=q.options, correct_answer=q.correct_answer,
                                explanation=q.explanation, formulas=q.formulas, source_refs=q.source_refs, validation=q.validation,
                                fingerprint=q.fingerprint, meta=q.meta or {}))
    return new


@router.post("/sessions/{sid}/retry-incorrect", status_code=201)
def retry_incorrect(sid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Creates a new session containing exact copies of the incorrect / unattempted questions."""
    s = _owned(db, sid, user)
    if s.status != "completed":
        raise HTTPException(409, "Submit the session first")
    wrong = {a.practice_question_id for a in db.scalars(select(QuestionAttempt).where(
        QuestionAttempt.practice_session_id == s.id, QuestionAttempt.outcome != "correct"))}
    qs = [q for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.session_id == s.id).order_by(PracticeQuestion.order)) if q.id in wrong]
    if not qs:
        raise HTTPException(409, "No incorrect or unattempted questions to retry")
    new = _copy_set(db, qs, PracticeSession(
        user_id=user.id, title=f"Retry · {s.title}"[:200], subject=s.subject, topic_codes=sorted({q.topic_code for q in qs}),
        difficulty=s.difficulty, mode="retry", requested_count=len(qs), timer_seconds=None, status="ready", generator=s.generator,
        source_resource_ids=s.source_resource_ids, retrieval=s.retrieval, generation_report={"copied_from": s.id}, parent_session_id=s.id))
    record(db, user.id, "practice_retry", f"Retry session created from {s.title}", f"retry:{new.id}", subject=s.subject,
           ref_type="practice_session", ref_id=new.id)
    db.commit()
    return get_session_payload(db, new, user)


@router.post("/revisions/{rid}/start", status_code=201)
def start_revision(rid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The practice set for one scheduled revision, with exactly the number of questions, difficulty and time limit saved on it:
    the student's own earlier mistakes first, then new questions on the topic. Opening it again returns the same unfinished set."""
    r = db.get(RevisionTask, rid)
    if not r or r.user_id != user.id:
        raise HTTPException(404, "Revision not found")
    lock_user(db, user.id)
    db.refresh(r)
    if r.status == "completed":
        raise HTTPException(409, "This revision is already completed")
    s = revision.open_session(db, r)
    if s:
        if revision.matches(db, r, s):
            return get_session_payload(db, s, user)
        try:
            revision.discard_untouched(db, r)
        except revision.RevisionLocked:
            return get_session_payload(db, s, user)
        db.commit()
    want, topic, before = revision.settings_of(db, r), taxonomy.get(r.topic_code), r.session_id
    seeds = [{"topic_code": q.topic_code, "difficulty": q.difficulty, "qtype": q.qtype, "stem": q.stem, "options": q.options,
              "correct_answer": q.correct_answer, "explanation": q.explanation, "formulas": q.formulas, "source_refs": q.source_refs,
              "validation": q.validation, "fingerprint": q.fingerprint, "meta": q.meta or {}}
             for q in revision.still_wrong(db, user.id, r.topic_code)] if topic.subject in {"QA", "VARC"} else []
    db.rollback()  # writing new questions can take a while, so nothing stays locked meanwhile
    try:
        s = generate(db, user, GenRequest(subject=topic.subject, topic_codes=[topic.code], difficulty=want["difficulty"], count=want["question_count"],
                                          mode="revision", timer_minutes=want["time_limit_minutes"], title=f"Revision · {topic.subtopic}"[:200],
                                          exact=True, seeds=seeds, revision_id=rid, parent_session_id=before))
    except AlreadyMade as e:
        db.rollback()
        s = _owned(db, e.session_id, user)
    except GenerationError as e:
        db.rollback()
        raise HTTPException(e.status, str(e))
    return get_session_payload(db, s, user)


class SimilarIn(BaseModel):
    question_id: str | None = None
    count: int = Field(5, ge=1, le=20)


@router.post("/sessions/{sid}/similar", status_code=201)
def generate_similar(sid: str, body: SimilarIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _owned(db, sid, user)
    topics = s.topic_codes
    difficulty = s.difficulty
    if body.question_id:
        q = db.get(PracticeQuestion, body.question_id)
        if not q or q.session_id != s.id:
            raise HTTPException(404, "Question not found")
        topics, difficulty = [q.topic_code], q.difficulty
    return _run(db, user, GenRequest(subject=s.subject, topic_codes=topics, difficulty=difficulty, count=body.count, mode="custom",
                                     resource_ids=s.source_resource_ids, parent_session_id=s.id, title=f"Similar · {s.title}"[:200]))


class BookmarkIn(BaseModel):
    kind: str = Field(pattern="^(practice|pyq)$")
    question_id: str
    bookmarked: bool
    note: str | None = Field(None, max_length=1000)


@router.post("/bookmarks", tags=["bookmarks"])
def set_bookmark(body: BookmarkIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.models import PyqQuestion

    if body.kind == "practice":
        q = db.get(PracticeQuestion, body.question_id)
        if not q or db.get(PracticeSession, q.session_id).user_id != user.id:
            raise HTTPException(404, "Question not found")
        subject, topic, title = q.subject, q.topic_code, q.stem[:80]
    else:
        q = db.get(PyqQuestion, body.question_id)
        if not q:
            raise HTTPException(404, "Question not found")
        subject, topic, title = q.subject, q.topic_code, q.stem[:80]
    bm = db.scalar(select(Bookmark).where(Bookmark.user_id == user.id, Bookmark.question_kind == body.kind, Bookmark.question_id == body.question_id))
    if body.bookmarked and not bm:
        db.add(Bookmark(user_id=user.id, question_kind=body.kind, question_id=body.question_id, note=body.note))
        record(db, user.id, "bookmark_added", f"Bookmarked: {title}", f"bm:{body.kind}:{body.question_id}:{utcnow().timestamp():.0f}",
               subject=subject, topic_code=topic, ref_type=f"{body.kind}_question", ref_id=body.question_id)
    elif not body.bookmarked and bm:
        db.delete(bm)
    db.commit()
    return {"bookmarked": body.bookmarked}


@router.get("/bookmarks", tags=["bookmarks"])
def list_bookmarks(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.models import PyqQuestion

    out = []
    for b in db.scalars(select(Bookmark).where(Bookmark.user_id == user.id).order_by(Bookmark.created_at.desc())):
        q = db.get(PracticeQuestion if b.question_kind == "practice" else PyqQuestion, b.question_id)
        if q:
            out.append({"kind": b.question_kind, "question_id": q.id, "stem": q.stem[:200], "subject": q.subject,
                        "topic": taxonomy.label(q.topic_code), "session_id": getattr(q, "session_id", None),
                        "slot_id": getattr(q, "slot_id", None), "created_at": b.created_at})
    return out
