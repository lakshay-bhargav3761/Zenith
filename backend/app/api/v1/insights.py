"""Dashboard, weak areas, analytics (+exports), syllabus coverage and activity history."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.deps import current_user
from app.db import get_db, local_day_start_utc, local_today, utcnow, local_now
from app.models import (
    ActivityEvent, DailyTask, ModelEvaluation, ModelVersion, PracticeQuestion, PracticeSession, Profile, PyqQuestion, QuestionAttempt, Resource,
    RevisionTask, TopicMastery, User, WeaknessPrediction,
)
from app.services import analytics, taxonomy, weakness
from app.services.activity import record

router = APIRouter(tags=["insights"])
STREAK_REWARD_DAYS = 30


@router.get("/dashboard")
def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.api.v1.account import exam_config
    from app.api.v1.planning import rev_out, task_out

    today = local_today()
    data = analytics.summary(db, user)
    tasks = list(db.scalars(select(DailyTask).where(DailyTask.user_id == user.id, DailyTask.due_date == today)))
    done = sum(t.status == "completed" for t in tasks)
    pending_rev = list(db.scalars(select(RevisionTask).where(RevisionTask.user_id == user.id, RevisionTask.status == "pending").order_by(RevisionTask.due_date)))
    weakness.ensure_fresh(db, user.id)
    weak = list(db.scalars(select(WeaknessPrediction).where(WeaknessPrediction.user_id == user.id, WeaknessPrediction.is_weak.is_(True))
                           .order_by(WeaknessPrediction.weakness_score.desc()).limit(3)))
    start = today - timedelta(days=today.weekday() + 7 * 25)  # 26 calendar weeks, Monday first
    days = analytics.active_days(db, user.id)
    streak, longest = analytics.streaks(days, today)
    prof = user.profile
    if longest >= STREAK_REWARD_DAYS and not prof.streak_reward_at:
        prof.streak_reward_at = utcnow()  # earned once, kept for good even if the streak later breaks
    db.commit()
    daily = {d["date"]: d for d in data["daily"] if d["date"] >= start}
    today_q = daily.get(today, {}).get("attempted", 0)
    cfg = exam_config(db)
    cov = data["coverage"]
    return {
        "user": {"full_name": user.full_name, "first_name": user.full_name.split()[0]},
        "today": today, "exam": cfg,
        "targets": {"daily_minutes": user.profile.daily_study_minutes, "daily_questions": user.profile.daily_question_target,
                    "target_percentile": user.profile.target_percentile},
        "tasks": {"total": len(tasks), "completed": done, "pending": len(tasks) - done,
                  "percent": round(done / len(tasks) * 100) if tasks else 0,
                  "planned_minutes": sum(t.planned_minutes for t in tasks), "completed_minutes": sum(t.planned_minutes for t in tasks if t.status == "completed"),
                  "items": [task_out(t) for t in tasks][:6]},
        "today_questions": today_q,
        "totals": data["totals"], "streak": streak, "longest_streak": longest,
        "streak_reward": {"unlocked": bool(prof.streak_reward_at), "announce": bool(prof.streak_reward_at and not prof.streak_reward_seen_at)},
        "subjects": data["subjects"],
        "syllabus": {"total": cov["total_topics"], "started": cov["touched"], "coverage": cov["coverage"],
                     "mastered": cov["counts"].get("mastered", 0), "practised": cov["counts"].get("practised", 0),
                     "needs_revision": cov["counts"].get("needs_revision", 0)},
        "readiness": analytics.readiness(db, user.id, cov, data["totals"]["correct"], data["totals"]["incorrect"]),
        "weakest": [{"topic_code": w.topic_code, "topic": taxonomy.label(w.topic_code), "subject": w.topic_code.split(".")[0],
                     "score": w.weakness_score, "reason": (w.reasons or [""])[0]} for w in weak],
        "revisions": {"due_today": [rev_out(r) for r in pending_rev if r.due_date == today][:5],
                      "overdue": [rev_out(r) for r in pending_rev if r.due_date < today][:5],
                      "upcoming": [rev_out(r) for r in pending_rev if r.due_date > today][:5],
                      "overdue_count": sum(r.due_date < today for r in pending_rev)},
        "activity": [{"date": str(start + timedelta(days=i)), "attempted": daily.get(start + timedelta(days=i), {}).get("attempted", 0),
                      "study_seconds": daily.get(start + timedelta(days=i), {}).get("study_seconds", 0),
                      "active": start + timedelta(days=i) in days} for i in range((today - start).days + 1)],
    }


@router.post("/dashboard/streak-reward/seen")
def streak_reward_seen(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Claims the one-time unlock notice. Only the first call gets show=true, whatever tab or device it comes from."""
    r = db.execute(update(Profile).where(Profile.user_id == user.id, Profile.streak_reward_at.is_not(None),
                                         Profile.streak_reward_seen_at.is_(None)).values(streak_reward_seen_at=utcnow()))
    db.commit()
    return {"show": r.rowcount == 1}


# ---------------- weak areas ----------------

@router.get("/weak-areas")
def weak_areas(subject: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    weakness.ensure_fresh(db, user.id)
    db.commit()
    rows = list(db.scalars(select(WeaknessPrediction).where(WeaknessPrediction.user_id == user.id).order_by(WeaknessPrediction.weakness_score.desc())))
    if subject:
        rows = [r for r in rows if r.topic_code.startswith(subject + ".")]
    mv = weakness.active_model(db)

    def card(r: WeaknessPrediction) -> dict:
        t = taxonomy.get(r.topic_code)
        f = r.features
        action = ("Revise the concept, then practise 10 easy-to-medium questions" if r.is_weak and f.get("smoothed_accuracy", 1) < 0.45 else
                  "Practise mixed-difficulty questions and review mistakes" if r.is_weak else
                  "Keep practising to build evidence" if f.get("n_attempts", 0) < weakness.MIN_ATTEMPTS else "Maintain with periodic revision")
        return {"topic_code": r.topic_code, "subject": t.subject, "chapter": t.chapter, "subtopic": t.subtopic, "is_weak": r.is_weak,
                "score": r.weakness_score, "confidence": r.confidence, "method": r.method,
                "attempts": f.get("n_attempts"), "accuracy": (f["n_correct"] / f["n_attempts"]) if f.get("n_attempts") else None,
                "avg_time_ratio": f.get("time_ratio"), "trend": f.get("trend"), "reasons": r.reasons, "recommended_action": action,
                "updated_at": r.created_at}

    cards = [card(r) for r in rows if taxonomy.get(r.topic_code)]
    return {"weak": [c for c in cards if c["is_weak"]], "watch": [c for c in cards if not c["is_weak"] and (c["attempts"] or 0) < weakness.MIN_ATTEMPTS],
            "strong": [c for c in cards if not c["is_weak"] and (c["attempts"] or 0) >= weakness.MIN_ATTEMPTS],
            "method": {"baseline": "statistical-v1", "min_attempts": weakness.MIN_ATTEMPTS, "min_mistakes": weakness.MIN_MISTAKES,
                       "active_model": {"name": mv.name, "version": mv.version} if mv else None}}


@router.get("/weak-areas/{topic_code}")
def weak_topic(topic_code: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = taxonomy.get(topic_code)
    if not t:
        raise HTTPException(404, "Unknown topic")
    atts = list(db.scalars(select(QuestionAttempt).where(QuestionAttempt.user_id == user.id, QuestionAttempt.topic_code == topic_code)
                           .order_by(QuestionAttempt.attempted_at.desc()).limit(200)))
    pq = {q.id: q for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.id.in_([a.practice_question_id for a in atts if a.practice_question_id])))}
    yq = {q.id: q for q in db.scalars(select(PyqQuestion).where(PyqQuestion.id.in_([a.pyq_question_id for a in atts if a.pyq_question_id])))}
    pred = db.scalar(select(WeaknessPrediction).where(WeaknessPrediction.user_id == user.id, WeaknessPrediction.topic_code == topic_code))
    m = db.scalar(select(TopicMastery).where(TopicMastery.user_id == user.id, TopicMastery.topic_code == topic_code))
    diff: dict = {}
    for a in atts:
        if a.outcome == "unattempted":
            continue
        d = diff.setdefault(a.difficulty, {"correct": 0, "incorrect": 0})
        d[a.outcome] += 1
    wrong = []
    stems: dict[str, int] = {}
    for a in atts:
        q = pq.get(a.practice_question_id) or yq.get(a.pyq_question_id)
        if a.outcome == "incorrect" and q:
            stems[q.fingerprint if hasattr(q, "fingerprint") else q.id] = stems.get(q.fingerprint if hasattr(q, "fingerprint") else q.id, 0) + 1
            wrong.append({"attempt_id": a.id, "source": a.source, "stem": q.stem[:300], "selected": a.selected_answer, "correct": a.correct_answer,
                          "session_id": a.practice_session_id, "pyq_question_id": a.pyq_question_id, "attempted_at": a.attempted_at})
    trend = analytics.summary(db, user, topic=topic_code)["topics"]
    return {"topic_code": topic_code, "subject": t.subject, "chapter": t.chapter, "subtopic": t.subtopic,
            "prediction": {"score": pred.weakness_score, "confidence": pred.confidence, "is_weak": pred.is_weak, "reasons": pred.reasons,
                           "method": pred.method, "features": pred.features} if pred else None,
            "mastery": {"p_known": m.p_known, "status": m.status, "attempts": m.attempts, "correct": m.correct} if m else None,
            "attempts": [{"id": a.id, "source": a.source, "outcome": a.outcome, "difficulty": a.difficulty, "time_seconds": a.time_seconds,
                          "attempted_at": a.attempted_at, "session_id": a.practice_session_id} for a in atts],
            "incorrect": wrong[:50], "repeated_mistakes": sum(1 for v in stems.values() if v > 1),
            "difficulty": diff, "trend": trend[0]["trend"] if trend else []}


# ---------------- syllabus ----------------

class StatusIn(BaseModel):
    status: str | None = Field(None, pattern="^(not_started|in_progress|practised|needs_revision|mastered)$")


@router.get("/syllabus")
def syllabus(subject: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    cov = analytics.coverage(db, user.id, subject)
    return {**cov, "taxonomy_version": taxonomy.load_raw()["version"], "source_note": taxonomy.load_raw()["source_note"]}


@router.put("/syllabus/{topic_code}/status")
def set_status(topic_code: str, body: StatusIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not taxonomy.is_valid(topic_code):
        raise HTTPException(404, "Unknown topic")
    from app.services.performance import mastery_row, refresh_status

    row = mastery_row(db, user.id, topic_code)
    row.manual_status = body.status  # None clears the override and returns to the computed status
    refresh_status(db, user.id, topic_code)
    db.commit()
    return {"topic_code": topic_code, "status": row.status, "manual": bool(row.manual_status)}


# ---------------- analytics ----------------

def _parse(start, end, subject, topic):
    if subject and subject not in taxonomy.SUBJECTS:
        raise HTTPException(422, "Unknown subject")
    return start, end, subject, topic


@router.get("/analytics")
def get_analytics(start: date | None = None, end: date | None = None, subject: str | None = None, topic: str | None = None,
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    return analytics.summary(db, user, *_parse(start, end, subject, topic))


@router.get("/analytics/export")
def export(format: str = Query(pattern="^(csv|pdf)$"), start: date | None = None, end: date | None = None, subject: str | None = None,
           topic: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    data = analytics.summary(db, user, *_parse(start, end, subject, topic))
    stamp = local_now().strftime("%Y%m%d")  # the student's own date
    record(db, user.id, "report_exported", f"Exported analytics ({format.upper()})", f"export:{format}:{datetime.utcnow().timestamp():.0f}")
    db.commit()
    if format == "csv":
        return Response(analytics.export_csv(data), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="zenith-analytics-{stamp}.csv"'})
    return Response(analytics.export_pdf(data, user), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="zenith-report-{stamp}.pdf"'})


@router.get("/ml/models")
def ml_models(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Transparency: which models exist, how they were produced, and their recorded evaluation metrics."""
    out = []
    for m in db.scalars(select(ModelVersion).order_by(ModelVersion.created_at.desc())):
        evals = [{"split": e.split, "metrics": e.metrics, "created_at": e.created_at}
                 for e in db.scalars(select(ModelEvaluation).where(ModelEvaluation.model_version_id == m.id))]
        out.append({"name": m.name, "kind": m.kind, "version": m.version, "is_active": m.is_active, "training_data": m.training_data,
                    "created_at": m.created_at, "evaluations": evals})
    from app.services.embeddings import get_embedder
    from app.services.llm import get_provider

    p = get_provider()
    return {"models": out, "integrations": [
        {"name": get_embedder().name, "kind": "pretrained" if get_embedder().name.startswith("st:") else "deterministic_fallback",
         "role": "chunk and question embeddings"},
        {"name": p.name if p else "none", "kind": "api", "role": "question generation" if p else "not configured — template generators in use"},
        {"name": "bkt-fixed-priors", "kind": "rule_based", "role": "knowledge tracing (not fitted)"},
        {"name": "keyword-taxonomy-classifier-v1", "kind": "rule_based", "role": "topic classification baseline"},
    ]}


# ---------------- activity ----------------

ACTIVITY_GROUPS = {
    "practice": ["practice_generated", "practice_completed", "practice_retry"],
    "pyq": ["pyq_attempt"],
    "revision": ["revision_scheduled", "revision_completed"],
    "resources": ["resource_uploaded", "resource_processed", "processing_failed", "resource_deleted"],
    "tasks": ["task_completed"],
    "bookmarks": ["bookmark_added"],
    "reports": ["report_exported"],
}


@router.get("/activity")
def activity(type: str | None = None, subject: str | None = None, chapter: str | None = None, start: date | None = None,
             end: date | None = None, page: int = Query(1, ge=1), page_size: int = Query(30, ge=1, le=100),
             user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(ActivityEvent).where(ActivityEvent.user_id == user.id, ActivityEvent.type != "reminder_sent")
    if type:
        stmt = stmt.where(ActivityEvent.type.in_(ACTIVITY_GROUPS.get(type, [type])))
    if subject:
        stmt = stmt.where(or_(ActivityEvent.subject == subject, ActivityEvent.topic_code.like(subject + ".%")))
    if chapter:
        stmt = stmt.where(ActivityEvent.topic_code.like(chapter + ".%"))
    if start:
        stmt = stmt.where(ActivityEvent.created_at >= local_day_start_utc(start))
    if end:
        stmt = stmt.where(ActivityEvent.created_at < local_day_start_utc(end + timedelta(days=1)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(ActivityEvent.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
    return {"items": [{"id": e.id, "type": e.type, "title": e.title, "subject": e.subject, "topic_code": e.topic_code,
                       "topic": taxonomy.label(e.topic_code) if e.topic_code else None, "ref_type": e.ref_type, "ref_id": e.ref_id,
                       "payload": e.payload, "created_at": e.created_at} for e in rows],
            "total": total, "page": page, "page_size": page_size, "groups": list(ACTIVITY_GROUPS)}


@router.get("/activity/attempts")
def attempt_history(subject: str | None = None, source: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(50, le=200),
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(QuestionAttempt).where(QuestionAttempt.user_id == user.id)
    if subject:
        stmt = stmt.where(QuestionAttempt.subject == subject)
    if source:
        stmt = stmt.where(QuestionAttempt.source == source)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = list(db.scalars(stmt.order_by(QuestionAttempt.attempted_at.desc()).offset((page - 1) * page_size).limit(page_size)))
    pq = {q.id: q for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.id.in_([a.practice_question_id for a in rows if a.practice_question_id])))}
    yq = {q.id: q for q in db.scalars(select(PyqQuestion).where(PyqQuestion.id.in_([a.pyq_question_id for a in rows if a.pyq_question_id])))}
    items = []
    for a in rows:
        q = pq.get(a.practice_question_id) or yq.get(a.pyq_question_id)
        items.append({"id": a.id, "source": a.source, "subject": a.subject, "topic": taxonomy.label(a.topic_code), "outcome": a.outcome,
                      "selected": a.selected_answer, "correct": a.correct_answer, "time_seconds": a.time_seconds, "attempted_at": a.attempted_at,
                      "stem": q.stem[:240] if q else None, "explanation": (getattr(q, "explanation", None) or getattr(q, "solution", None)) if q else None,
                      "session_id": a.practice_session_id, "pyq_question_id": a.pyq_question_id,
                      "slot_id": getattr(q, "slot_id", None) if q else None})
    return {"items": items, "total": total, "page": page}
