"""Daily plan and revision planner."""
from __future__ import annotations

from datetime import date, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session, object_session

from app.core.deps import current_user
from app.db import get_db, local_today, utcnow
from app.models import DailyPlan, DailyTask, PracticeSession, RevisionHistory, RevisionTask, StudyLog, TopicMastery, User
from app.services import planning, revision, taxonomy, weakness
from app.services.activity import lock_user, log_study, record, undo_study
from app.services.generation import revision_options
from app.services.performance import refresh_status

router = APIRouter(tags=["planning"])


def _plan(db: Session, user: User, d: date) -> DailyPlan:
    lock_user(db, user.id)
    p = db.scalar(select(DailyPlan).where(DailyPlan.user_id == user.id, DailyPlan.plan_date == d))
    if not p:
        p = DailyPlan(user_id=user.id, plan_date=d)
        db.add(p)
        db.flush()
    return p


def task_out(t: DailyTask) -> dict:
    tn = taxonomy.get(t.topic_code) if t.topic_code else None
    return {"id": t.id, "title": t.title, "subject": t.subject, "topic_code": t.topic_code, "chapter": tn.chapter if tn else None,
            "subtopic": tn.subtopic if tn else None, "planned_minutes": t.planned_minutes, "question_target": t.question_target,
            "priority": t.priority, "due_date": t.due_date, "notes": t.notes, "status": t.status, "origin": t.origin,
            "recommendation_reason": t.recommendation_reason, "completed_at": t.completed_at, "created_at": t.created_at}


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    subject: str | None = Field(None, pattern="^(QA|DILR|VARC)$")
    topic_code: str | None = None
    planned_minutes: int = Field(30, ge=5, le=600)
    question_target: int = Field(0, ge=0, le=500)
    priority: str = Field("medium", pattern="^(low|medium|high)$")
    due_date: date
    notes: str | None = Field(None, max_length=2000)
    id: UUID | None = None  # chosen by the client, so sending the same request twice creates one task

    @field_validator("topic_code")
    @classmethod
    def _topic(cls, v):
        if v and not taxonomy.is_valid(v):
            raise ValueError("Unknown CAT topic")
        return v or None


class TaskPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    subject: str | None = Field(None, pattern="^(QA|DILR|VARC)$")
    topic_code: str | None = None
    planned_minutes: int | None = Field(None, ge=5, le=600)
    question_target: int | None = Field(None, ge=0, le=500)
    priority: str | None = Field(None, pattern="^(low|medium|high)$")
    due_date: date | None = None
    notes: str | None = Field(None, max_length=2000)
    status: str | None = Field(None, pattern="^(pending|in_progress|completed|skipped)$")

    @model_validator(mode="after")
    def _required(self):
        for k in self.model_fields_set & {"title", "planned_minutes", "question_target", "priority", "due_date", "status"}:
            if getattr(self, k) is None:
                raise ValueError(f"{k} cannot be empty")
        return self


def _owned_task(db: Session, tid: str, user: User) -> DailyTask:
    t = db.get(DailyTask, tid)
    if not t or t.user_id != user.id:
        raise HTTPException(404, "Task not found")
    return t


@router.get("/daily-plan")
def get_plan(day: date | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = day or local_today()
    tasks = list(db.scalars(select(DailyTask).where(DailyTask.user_id == user.id, DailyTask.due_date == d).order_by(DailyTask.created_at)))
    done = [t for t in tasks if t.status == "completed"]
    return {"date": d, "tasks": [task_out(t) for t in tasks],
            "progress": {"total": len(tasks), "completed": len(done), "percent": round(len(done) / len(tasks) * 100) if tasks else 0,
                         "planned_minutes": sum(t.planned_minutes for t in tasks), "completed_minutes": sum(t.planned_minutes for t in done)},
            "targets": {"daily_minutes": user.profile.daily_study_minutes, "daily_questions": user.profile.daily_question_target}}


@router.get("/daily-plan/calendar")
def plan_calendar(start: date, end: date, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if (end - start).days > 62:
        raise HTTPException(422, "Range too large")
    out: dict = {}
    for t in db.scalars(select(DailyTask).where(DailyTask.user_id == user.id, DailyTask.due_date >= start, DailyTask.due_date <= end)):
        d = out.setdefault(str(t.due_date), {"total": 0, "completed": 0, "tasks": []})
        d["total"] += 1
        d["completed"] += int(t.status == "completed")
        d["tasks"].append({"id": t.id, "title": t.title, "status": t.status, "subject": t.subject})
    return out


@router.get("/daily-plan/history")
def plan_history(page: int = Query(1, ge=1), user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(DailyTask).where(DailyTask.user_id == user.id, DailyTask.due_date < local_today())
                           .order_by(DailyTask.due_date.desc()).offset((page - 1) * 100).limit(100)))
    days: dict = {}
    for t in rows:
        d = days.setdefault(str(t.due_date), {"date": t.due_date, "tasks": []})
        d["tasks"].append(task_out(t))
    return list(days.values())


@router.post("/daily-plan/tasks", status_code=201)
def create_task(body: TaskIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.topic_code and body.subject and taxonomy.get(body.topic_code).subject != body.subject:
        raise HTTPException(422, "Topic does not belong to the chosen subject")
    p = _plan(db, user, body.due_date)
    data = body.model_dump(exclude={"id"})
    if body.id:
        data["id"] = str(body.id)
        same = db.get(DailyTask, data["id"])
        if same:
            if same.user_id != user.id:
                raise HTTPException(409, "This task could not be created. Please try again.")
            return task_out(same)
    t = DailyTask(user_id=user.id, plan_id=p.id, **data)
    if t.topic_code and not t.subject:
        t.subject = taxonomy.get(t.topic_code).subject
    db.add(t)
    db.commit()
    return task_out(t)


@router.patch("/daily-plan/tasks/{tid}")
def update_task(tid: str, body: TaskPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = _owned_task(db, tid, user)
    data = body.model_dump(exclude_unset=True)
    if "topic_code" in data and data["topic_code"] and not taxonomy.is_valid(data["topic_code"]):
        raise HTTPException(422, "Unknown CAT topic")
    code, subj = data.get("topic_code", t.topic_code), data.get("subject", t.subject)
    if code and subj and taxonomy.get(code).subject != subj:
        raise HTTPException(422, "Topic does not belong to the chosen subject")
    lock_user(db, user.id)
    db.refresh(t)
    if "due_date" in data and data["due_date"] != t.due_date:
        t.plan_id = _plan(db, user, data["due_date"]).id
    was, had_minutes = t.status, t.planned_minutes
    for k, v in data.items():
        setattr(t, k, v)
    if t.status == "completed" and was != "completed":
        t.completed_at = utcnow()
        log_study(db, user.id, t.planned_minutes * 60, "task", f"task:{t.id}")  # counted on the day it was done
        record(db, user.id, "task_completed", f"Completed task: {t.title}", f"task-done:{t.id}", subject=t.subject, topic_code=t.topic_code,
               ref_type="daily_task", ref_id=t.id)
        if t.topic_code:
            refresh_status(db, user.id, t.topic_code)
    elif t.status != "completed":
        t.completed_at = None
        if was == "completed":  # ticked by mistake: its minutes and history entry are taken back
            undo_study(db, user.id, f"task:{t.id}", f"task-done:{t.id}")
    elif t.planned_minutes != had_minutes:  # the length of a completed task was corrected
        db.execute(update(StudyLog).where(StudyLog.ref_id == f"{user.id}:task:{t.id}").values(seconds=t.planned_minutes * 60))
    db.commit()
    return task_out(t)


@router.delete("/daily-plan/tasks/{tid}")
def delete_task(tid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(_owned_task(db, tid, user))
    db.commit()
    return {"ok": True}


@router.post("/daily-plan/recommendations")
def recommendations(day: date | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"date": day or local_today(), "suggestions": planning.recommend(db, user, day or local_today())}


class ApproveIn(BaseModel):
    date: date
    suggestions: list[dict] = Field(max_length=20)


@router.post("/daily-plan/recommendations/approve", status_code=201)
def approve(body: ApproveIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _plan(db, user, body.date)
    created = []
    # Approving the same suggestions twice (a repeated click, a second tab) must not add them twice.
    have = set(db.execute(select(DailyTask.title, DailyTask.topic_code).where(
        DailyTask.user_id == user.id, DailyTask.due_date == body.date, DailyTask.origin == "ai")).tuples())
    for s in body.suggestions:
        code = s.get("topic_code")
        if (str(s.get("title", "Study"))[:200], code) in have:
            continue
        if code and not taxonomy.is_valid(code):
            continue
        src = s.get("source_task_id")
        if src:  # carry-over: move the unfinished task instead of duplicating it
            old = db.get(DailyTask, src)
            if old and old.user_id == user.id and old.status != "completed":
                old.due_date, old.plan_id = body.date, p.id
                created.append(old)
                continue
        t = DailyTask(user_id=user.id, plan_id=p.id, title=str(s.get("title", "Study"))[:200], subject=s.get("subject") if s.get("subject") in taxonomy.SUBJECTS else None,
                      topic_code=code, planned_minutes=max(5, min(int(s.get("planned_minutes", 30)), 600)),
                      question_target=max(0, min(int(s.get("question_target", 0)), 500)),
                      priority=s.get("priority") if s.get("priority") in {"low", "medium", "high"} else "medium", due_date=body.date,
                      origin="ai", recommendation_reason=str(s.get("reason", ""))[:1000])
        db.add(t)
        created.append(t)
    db.commit()
    return [task_out(t) for t in created]


# ---------------- revision planner ----------------

def rev_out(r: RevisionTask) -> dict:
    t = taxonomy.get(r.topic_code)
    db = object_session(r)
    made = db.get(PracticeSession, r.session_id) if r.session_id else None
    return {"id": r.id, "title": r.title, "topic_code": r.topic_code, "subject": t.subject if t else None, "chapter": t.chapter if t else None,
            "subtopic": t.subtopic if t else None, "due_date": r.due_date, "stage": r.stage, "interval_days": r.interval_days,
            "status": r.status, "origin": r.origin, "notes": r.notes, "question_refs": r.question_refs, "series_id": r.series_id,
            "completed_at": r.completed_at, "overdue_days": max(0, (local_today() - r.due_date).days) if r.status == "pending" else 0,
            **revision.settings_of(db, r), "result": r.result,
            "session_id": made.id if made else None, "in_progress": bool(made and made.status == "in_progress" and r.status == "pending")}


class RevisionSettings(BaseModel):
    question_count: int | None = None
    difficulty: str | None = Field(None, pattern="^(easy|medium|hard|mixed)$")
    time_limit_minutes: int | None = Field(None, ge=5, le=180)
    priority: str | None = Field(None, pattern="^(low|medium|high)$")

    @field_validator("question_count")
    @classmethod
    def _count(cls, v):
        if v is not None and v not in revision.COUNTS:
            raise ValueError("Choose 5, 10, 15, 20, 25 or 30 questions")
        return v

    def settings(self) -> dict:
        return {k: v for k, v in self.model_dump(exclude_unset=True).items() if k in revision.SETTINGS}


class RevisionIn(RevisionSettings):
    topic_code: str
    title: str | None = Field(None, max_length=200)
    due_date: date | None = None
    notes: str | None = Field(None, max_length=2000)


class WeakIn(RevisionSettings):
    topic_codes: list[str] | None = Field(None, max_length=100)  # none = every weak topic
    due_date: date | None = None


def _check_level(db: Session, codes: list[str], difficulty: str | None, count: int | None) -> None:
    """Refuse a difficulty or a number of questions the topic cannot have now, not on the day of the revision."""
    for code in codes:
        o = revision_options(code, difficulty or "mixed", db)
        if difficulty and not o["available"] and o["levels"]:
            raise HTTPException(422, o["reason"])
        if count and o["max"] is not None and count > o["max"]:
            level = f" {difficulty.capitalize()}" if difficulty and difficulty != "mixed" else ""
            raise HTTPException(422, f"Zenith's library has {o['max']} different{level} questions on {taxonomy.get(code).subtopic}. "
                                     f"Choose {o['max'] // 5 * 5} or fewer.")


def _apply(db: Session, r: RevisionTask, changes: dict) -> None:
    try:
        revision.apply_settings(db, r, changes)
    except revision.RevisionLocked as e:
        db.rollback()
        raise HTTPException(409, str(e))


def _topic_changed(db: Session, user: User, code: str) -> None:
    """A moved or removed revision can make its topic overdue, or not overdue any more."""
    db.flush()
    if db.scalar(select(TopicMastery.id).where(TopicMastery.user_id == user.id, TopicMastery.topic_code == code)):
        refresh_status(db, user.id, code)
        weakness.refresh_user(db, user.id, [code])


class RevisionPatch(RevisionSettings):
    title: str | None = Field(None, min_length=1, max_length=200)
    due_date: date | None = None
    notes: str | None = Field(None, max_length=2000)


class RevisionComplete(BaseModel):
    rating: int = Field(ge=1, le=4)
    notes: str | None = Field(None, max_length=2000)


def _owned_rev(db: Session, rid: str, user: User) -> RevisionTask:
    r = db.get(RevisionTask, rid)
    if not r or r.user_id != user.id:
        raise HTTPException(404, "Revision not found")
    return r


@router.get("/revisions")
def list_revisions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    today = local_today()
    rows = list(db.scalars(select(RevisionTask).where(RevisionTask.user_id == user.id).order_by(RevisionTask.due_date)))
    pending = [r for r in rows if r.status == "pending"]
    return {"due_today": [rev_out(r) for r in pending if r.due_date == today],
            "overdue": [rev_out(r) for r in pending if r.due_date < today],
            "upcoming": [rev_out(r) for r in pending if r.due_date > today],
            "completed": [rev_out(r) for r in sorted((r for r in rows if r.status == "completed"), key=lambda r: r.completed_at, reverse=True)[:100]],
            "ladder_days": revision.LADDER}


@router.get("/revisions/calendar")
def revisions_calendar(start: date, end: date, user: User = Depends(current_user), db: Session = Depends(get_db)):
    out: dict = {}
    for r in db.scalars(select(RevisionTask).where(RevisionTask.user_id == user.id, RevisionTask.due_date >= start, RevisionTask.due_date <= end)):
        out.setdefault(str(r.due_date), []).append(rev_out(r))
    return out


@router.post("/revisions", status_code=201)
def create_revision(body: RevisionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not taxonomy.is_valid(body.topic_code):
        raise HTTPException(422, "Unknown CAT topic")
    _check_level(db, [body.topic_code], body.difficulty, body.question_count)
    try:
        r = revision.schedule_for_topic(db, user.id, body.topic_code, origin="manual", title=body.title, settings=body.settings())
    except revision.RevisionLocked as e:
        db.rollback()
        raise HTTPException(409, str(e))
    if body.due_date:
        r.due_date = body.due_date
    if body.notes:
        r.notes = body.notes
    _topic_changed(db, user, r.topic_code)
    db.commit()
    return rev_out(r)


@router.post("/revisions/from-recommendations", status_code=201)
def revisions_from_weak(body: WeakIn | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.models import WeaknessPrediction

    body = body or WeakIn()
    lock_user(db, user.id)
    open_topics = set(db.scalars(select(RevisionTask.topic_code).where(RevisionTask.user_id == user.id, RevisionTask.status == "pending")))
    out = []
    for w in db.scalars(select(WeaknessPrediction).where(WeaknessPrediction.user_id == user.id, WeaknessPrediction.is_weak.is_(True))):
        if w.topic_code in open_topics or (body.topic_codes is not None and w.topic_code not in body.topic_codes):
            continue
        _check_level(db, [w.topic_code], body.difficulty, body.question_count)
        r = revision.schedule_for_topic(db, user.id, w.topic_code, origin="weak_area", settings=body.settings())
        if r:
            r.due_date = body.due_date or r.due_date
            out.append(r)
    for r in out:
        _topic_changed(db, user, r.topic_code)
    db.commit()
    return [rev_out(r) for r in out]


@router.get("/revisions/options")
def get_revision_options(topic_code: str, difficulty: str = Query("mixed", pattern="^(easy|medium|hard|mixed)$"), user: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    if not taxonomy.is_valid(topic_code):
        raise HTTPException(422, "Unknown CAT topic")
    return revision_options(topic_code, difficulty, db)


@router.patch("/revisions/{rid}")
def update_revision(rid: str, body: RevisionPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _owned_rev(db, rid, user)
    if r.status == "completed":
        raise HTTPException(409, "This revision is already completed")
    lock_user(db, user.id)
    db.refresh(r)
    changes = body.settings()
    now = revision.settings_of(db, r)
    want = {k: changes.get(k) or now[k] for k in ("difficulty", "question_count")}
    if any(want[k] != now[k] for k in want):
        _check_level(db, [r.topic_code], want["difficulty"], want["question_count"])
    _apply(db, r, changes)
    for k, v in body.model_dump(exclude_unset=True).items():
        if k not in revision.SETTINGS and (v is not None or k == "notes"):
            setattr(r, k, v)
    _topic_changed(db, user, r.topic_code)
    db.commit()
    return rev_out(r)


@router.delete("/revisions/{rid}")
def delete_revision(rid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _owned_rev(db, rid, user)
    if r.status == "completed":
        raise HTTPException(409, "Completed revisions stay in your history")
    code = r.topic_code
    db.delete(r)
    _topic_changed(db, user, code)
    db.commit()
    return {"ok": True}


@router.post("/revisions/{rid}/complete")
def complete_revision(rid: str, body: RevisionComplete, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _owned_rev(db, rid, user)
    lock_user(db, user.id)
    db.refresh(r)
    if r.status == "completed":
        raise HTTPException(409, "Already completed")
    nxt = revision.complete(db, user, r, body.rating, body.notes)
    db.commit()
    return {"completed": rev_out(r), "next": rev_out(nxt) if nxt else None}


@router.get("/revisions/history")
def revision_history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"id": h.id, "result": t.result, "session_id": t.session_id if t.result else None, "topic": taxonomy.label(h.topic_code), "topic_code": h.topic_code, "rating": h.self_rating,
             "accuracy_before": h.accuracy_before, "next_due_date": h.next_due_date, "completed_at": h.completed_at}
            for h, t in db.execute(select(RevisionHistory, RevisionTask).join(RevisionTask, RevisionTask.id == RevisionHistory.task_id)
                                   .where(RevisionHistory.user_id == user.id).order_by(RevisionHistory.completed_at.desc()).limit(200))]


_ = timedelta
