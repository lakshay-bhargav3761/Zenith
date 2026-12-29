"""Spaced-repetition revision scheduling (adaptive ladder: Day 1, 2, 4, 7, 15, then growing)."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.db import local_date, local_today, new_id, utcnow
from app.models import (
    ActivityEvent, PracticeQuestion, PracticeResponse, PracticeSession, Preference, QuestionAttempt, RevisionHistory, RevisionTask, User,
)
from app.services import taxonomy
from app.services.activity import lock_user, record
from app.services.performance import mastery_row, refresh_status

LADDER = [1, 2, 4, 7, 15]


def interval_for(stage: int, p_known: float) -> int:
    base = LADDER[stage] if stage < len(LADDER) else int(LADDER[-1] * (2.0 ** (stage - len(LADDER) + 1)))
    # Adapt to mastery: weaker topics come back sooner, strong ones later (0.7x .. 1.3x).
    return max(1, round(base * (0.7 + 0.6 * p_known)))


COUNTS = (5, 10, 15, 20, 25, 30)
SETTINGS = ("question_count", "difficulty", "time_limit_minutes", "priority")


class RevisionLocked(Exception):
    """The practice set of this revision has been started, so its size and difficulty can no longer change."""


def default_count(db: Session, user_id: str) -> int:
    return db.scalar(select(Preference.revision_default_count).where(Preference.user_id == user_id)) or 10


def _fitting_count(db: Session, topic_code: str, difficulty: str, count: int) -> int:
    """The student's default, lowered where a topic has fewer different questions than that."""
    from app.services.generation import revision_options

    most = revision_options(topic_code, difficulty, db)["max"]
    return count if most is None or most < 5 else min(count, most // 5 * 5)


def settings_of(db: Session, r: RevisionTask) -> dict:
    """The settings a set is made with. Revisions from before these settings existed use the student's default."""
    return {"question_count": r.question_count or default_count(db, r.user_id), "difficulty": r.difficulty or "mixed",
            "time_limit_minutes": r.time_limit_minutes, "priority": r.priority or "medium"}


def open_session(db: Session, r: RevisionTask) -> PracticeSession | None:
    """The unfinished set of this revision, if there is one."""
    s = db.get(PracticeSession, r.session_id) if r.session_id else None
    return s if s and s.user_id == r.user_id and s.status != "completed" else None


def matches(db: Session, r: RevisionTask, s: PracticeSession) -> bool:
    want = settings_of(db, r)
    # Offline table sets asked for as Mixed are labelled Easy, so the request is compared, not the label.
    asked = (s.generation_report or {}).get("asked_difficulty", s.difficulty)
    return (s.requested_count, asked, s.timer_seconds) == (want["question_count"], want["difficulty"], (want["time_limit_minutes"] or 0) * 60 or None)


def discard_untouched(db: Session, r: RevisionTask) -> None:
    """Drop a set made for this revision that has no answers, so a new one can follow changed settings. A set with answers is kept."""
    s = open_session(db, r)
    if not s:
        return
    if s.focus_at or db.scalar(select(PracticeResponse.id).where(PracticeResponse.session_id == s.id, PracticeResponse.answer.is_not(None)).limit(1)):
        raise RevisionLocked("You have already started this revision's questions. Finish that set first; its number of questions, difficulty "
                             "and time limit stay as they are.")
    r.session_id = None
    db.execute(delete(ActivityEvent).where(ActivityEvent.user_id == r.user_id, ActivityEvent.ref_type == "practice_session", ActivityEvent.ref_id == s.id))
    db.delete(s)
    db.flush()


def apply_settings(db: Session, r: RevisionTask, changes: dict) -> None:
    before = settings_of(db, r)
    for k in SETTINGS:
        if k in changes and (changes[k] is not None or k == "time_limit_minutes"):
            setattr(r, k, changes[k])
    after = settings_of(db, r)
    if any(before[k] != after[k] for k in SETTINGS[:3]):
        s = open_session(db, r)
        if s and not matches(db, r, s):
            discard_untouched(db, r)


def schedule_for_topic(db: Session, user_id: str, topic_code: str, *, origin: str = "auto", question_refs: list[str] | None = None,
                       title: str | None = None, start: date | None = None, settings: dict | None = None) -> RevisionTask | None:
    """Ensure a pending revision exists for the topic (never duplicates an open series)."""
    if not taxonomy.is_valid(topic_code):
        return None
    lock_user(db, user_id)
    open_task = db.scalar(select(RevisionTask).where(RevisionTask.user_id == user_id, RevisionTask.topic_code == topic_code,
                                                     RevisionTask.status == "pending"))
    if open_task:
        if question_refs:
            open_task.question_refs = list(dict.fromkeys([*open_task.question_refs, *question_refs]))[:50]
        # New mistakes pull an existing revision earlier, never later.
        soon = (start or local_today()) + timedelta(days=1)
        if open_task.due_date > soon and origin in {"practice", "pyq"}:
            open_task.due_date = soon
        if settings:
            apply_settings(db, open_task, settings)
        return open_task
    # The number of questions is fixed here, so a later change of the default does not alter what was scheduled.
    chosen = {"question_count": _fitting_count(db, topic_code, (settings or {}).get("difficulty") or "mixed", default_count(db, user_id)), "difficulty": "mixed", "priority": "high" if origin == "weak_area" else "medium",
              **{k: v for k, v in (settings or {}).items() if k in SETTINGS and v is not None}}
    t = RevisionTask(user_id=user_id, topic_code=topic_code, title=title or f"Revise {taxonomy.get(topic_code).subtopic}",
                     due_date=(start or local_today()) + timedelta(days=LADDER[0]), stage=0, interval_days=LADDER[0], origin=origin,
                     question_refs=(question_refs or [])[:50], series_id=new_id(), **chosen)
    db.add(t)
    db.flush()
    tx = taxonomy.get(topic_code)
    record(db, user_id, "revision_scheduled", f"Scheduled a revision of {tx.subtopic}", f"rev-sched:{t.id}", subject=tx.subject, topic_code=topic_code,
           ref_type="revision_task", ref_id=t.id, payload={"origin": origin, "question_count": t.question_count, "difficulty": t.difficulty})
    return t


def still_wrong(db: Session, user_id: str, topic_code: str, limit: int = 40) -> list[PracticeQuestion]:
    """Questions whose latest answer was wrong, most recent first (copies of a question share a fingerprint)."""
    seen, wrong = set(), []
    for a, q in db.execute(select(QuestionAttempt, PracticeQuestion).join(PracticeQuestion, PracticeQuestion.id == QuestionAttempt.practice_question_id)
                           .where(QuestionAttempt.user_id == user_id, QuestionAttempt.topic_code == topic_code, QuestionAttempt.outcome != "unattempted")
                           .order_by(QuestionAttempt.attempted_at.desc(), QuestionAttempt.id).limit(300)):
        k = q.fingerprint or q.stem
        if k in seen:
            continue
        seen.add(k)
        if a.outcome == "incorrect":
            wrong.append(q)
    return wrong[:limit]


def rating_for(correct: int, total: int) -> int:
    """How well the topic was recalled, from the score. Skipped questions count as not recalled."""
    share = correct / total if total else 0
    return 1 if share < 0.4 else 2 if share < 0.65 else 3 if share < 0.9 else 4


def complete_from_session(db: Session, user: User, s: PracticeSession) -> tuple[RevisionTask, RevisionTask | None] | None:
    """Submitting a revision's practice set completes the revision with that score. A blank set completes nothing."""
    rid = (s.generation_report or {}).get("revision_id")
    task = db.get(RevisionTask, rid) if rid else None
    if not task or task.user_id != user.id or task.status == "completed" or task.session_id not in (None, s.id):
        return None
    m = s.summary or {}
    if not m.get("correct", 0) + m.get("incorrect", 0):
        return None
    task.session_id = s.id
    task.result = {"total": m["total"], "attempted": m["correct"] + m["incorrect"], "correct": m["correct"], "incorrect": m["incorrect"],
                   "unattempted": m["unattempted"], "accuracy": m["accuracy"], "time_seconds": m["time_seconds"]}
    return task, complete(db, user, task, rating_for(m["correct"], m["total"]))


def complete(db: Session, user: User, task: RevisionTask, rating: int, notes: str | None = None) -> RevisionTask | None:
    """Complete a revision (1 forgot · 2 hard · 3 good · 4 easy) and schedule the next one, if any. Mastery comes from graded
    answers only: how a revision is rated sets the next gap and never moves the knowledge estimate."""
    if task.status == "completed":
        return None
    row = mastery_row(db, user.id, task.topic_code)
    stmt = select(QuestionAttempt.outcome).where(QuestionAttempt.user_id == user.id, QuestionAttempt.topic_code == task.topic_code,
                                                 QuestionAttempt.outcome != "unattempted")
    if task.result:  # "before" must not include the answers of this very revision
        stmt = stmt.where(or_(QuestionAttempt.practice_session_id.is_(None), QuestionAttempt.practice_session_id != task.session_id))
    recent = list(db.scalars(stmt.order_by(QuestionAttempt.attempted_at.desc()).limit(10)))
    before = sum(o == "correct" for o in recent) / len(recent) if recent else None
    task.status, task.completed_at = "completed", utcnow()
    if notes:
        task.notes = notes
    stage = {1: 0, 2: task.stage, 3: task.stage + 1, 4: task.stage + 2}[rating]
    evidence = task.result["accuracy"] if task.result else before
    if evidence is not None and evidence < 0.5:
        stage = min(stage, task.stage)  # objective evidence overrides an optimistic self-rating
    nxt = None
    finished = stage >= 7 and row.p_known >= 0.85 and rating >= 3
    if not finished:
        days = interval_for(stage, row.p_known)
        nxt = RevisionTask(user_id=user.id, topic_code=task.topic_code, title=task.title, due_date=local_today() + timedelta(days=days),
                           stage=stage, interval_days=days, origin=task.origin, question_refs=task.question_refs, series_id=task.series_id,
                           **{k: getattr(task, k) for k in SETTINGS})
        db.add(nxt)
    db.add(RevisionHistory(user_id=user.id, task_id=task.id, topic_code=task.topic_code, self_rating=rating, accuracy_before=before,
                           next_due_date=nxt.due_date if nxt else None))
    db.flush()
    refresh_status(db, user.id, task.topic_code)
    # Study time is what the practice set measured (logged when it is submitted). No time is assumed for a revision done elsewhere.
    t = taxonomy.get(task.topic_code)
    title = (f"Revised {t.subtopic}: {task.result['correct']}/{task.result['total']} correct" if task.result
             else f"Revised {t.subtopic} (rated {rating}/4)")
    record(db, user.id, "revision_completed", title, f"rev-done:{task.id}", subject=t.subject,
           topic_code=task.topic_code, ref_type="revision_task", ref_id=task.id,
           payload={"rating": rating, "next_due": str(nxt.due_date) if nxt else None, "stage": stage, "session_id": task.session_id if task.result else None,
                    **(task.result or {})})
    from app.services.weakness import refresh_user

    refresh_user(db, user.id, [task.topic_code])  # overdue and completed revisions are part of the weak-area score
    return nxt


def send_due_reminders() -> None:
    """Hourly job: email users whose reminder hour matches and who have revisions due today."""
    from datetime import datetime

    from app.db import SessionLocal
    from zoneinfo import ZoneInfo

    from app.core.config import settings
    from app.services.verification import deliver

    db = SessionLocal()
    try:
        hour = datetime.now(ZoneInfo(settings.app_timezone)).strftime("%H")  # reminder_time is local time
        for pref in db.scalars(select(Preference).where(Preference.revision_reminders.is_(True), Preference.email_notifications.is_(True))):
            if not pref.reminder_time.startswith(hour):
                continue
            user = db.get(User, pref.user_id)
            due = list(db.scalars(select(RevisionTask).where(RevisionTask.user_id == user.id, RevisionTask.status == "pending",
                                                             RevisionTask.due_date <= local_today())))
            if due:
                key = f"reminder:{local_today()}"
                ev = record(db, user.id, "reminder_sent", f"Revision reminder: {len(due)} due", key)
                if local_date(ev.created_at) == local_today() and ev.payload.get("sent") is None:
                    row = deliver(db, user.id, "revision_reminder", user.email, f"{len(due)} revision(s) due today",
                                  "Due today:\n" + "\n".join(f"- {t.title}" for t in due[:10]))
                    ev.payload = {"sent": row.status in {"accepted", "logged"}, "status": row.status, "count": len(due)}
                db.commit()
    finally:
        db.close()
