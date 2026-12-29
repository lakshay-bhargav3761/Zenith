"""Attempt recording, Bayesian Knowledge Tracing (BKT) and syllabus status.

BKT parameters are fixed priors (not fitted): P(L0)=0.2, P(T)=0.12, P(slip)=0.12, P(guess)=0.22
(0.25 for 4-option MCQ is the theoretical guess rate; TITA has a much lower guess rate, 0.05).
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import local_today, utcnow
from app.models import QuestionAttempt, RevisionTask, TopicMastery
from app.services import taxonomy

P_TRANSIT, P_SLIP = 0.12, 0.12
GUESS = {"mcq": 0.22, "tita": 0.05}
STATUSES = ["not_started", "in_progress", "practised", "needs_revision", "mastered"]


def bkt_update(p_known: float, correct: bool, qtype: str = "mcq") -> float:
    g = GUESS.get(qtype, 0.2)
    if correct:
        post = p_known * (1 - P_SLIP) / (p_known * (1 - P_SLIP) + (1 - p_known) * g)
    else:
        post = p_known * P_SLIP / (p_known * P_SLIP + (1 - p_known) * (1 - g))
    return min(0.999, post + (1 - post) * P_TRANSIT)


def mastery_row(db: Session, user_id: str, topic_code: str) -> TopicMastery:
    row = db.scalar(select(TopicMastery).where(TopicMastery.user_id == user_id, TopicMastery.topic_code == topic_code))
    if not row:
        row = TopicMastery(user_id=user_id, topic_code=topic_code, p_known=0.2, attempts=0, correct=0, status="not_started")
        db.add(row)
        db.flush()
    return row


def derive_status(row: TopicMastery, has_overdue_revision: bool, recent_accuracy: float | None) -> str:
    if row.manual_status:
        return row.manual_status
    if row.attempts == 0:
        return "not_started"
    if row.attempts >= 10 and row.p_known >= 0.85 and (recent_accuracy is None or recent_accuracy >= 0.75) and not has_overdue_revision:
        return "mastered"
    if has_overdue_revision or (row.attempts >= 5 and row.p_known < 0.45):
        return "needs_revision"
    if row.attempts >= 5:
        return "practised"
    return "in_progress"


def refresh_status(db: Session, user_id: str, topic_code: str) -> TopicMastery:
    row = mastery_row(db, user_id, topic_code)
    today = local_today()
    overdue = db.scalar(select(RevisionTask.id).where(RevisionTask.user_id == user_id, RevisionTask.topic_code == topic_code,
                                                      RevisionTask.status == "pending", RevisionTask.due_date < today)) is not None
    recent = list(db.scalars(select(QuestionAttempt.outcome).where(
        QuestionAttempt.user_id == user_id, QuestionAttempt.topic_code == topic_code,
        QuestionAttempt.attempted_at >= utcnow() - timedelta(days=21)).order_by(QuestionAttempt.attempted_at.desc()).limit(15)))
    acc = (sum(o == "correct" for o in recent) / len(recent)) if recent else None
    row.status = derive_status(row, overdue, acc)
    return row


def record_attempt(db: Session, *, user_id: str, source: str, key: str, subject: str, topic_code: str, difficulty: str,
                   qtype: str, selected: str | None, correct_answer: str, is_correct: bool, time_seconds: int,
                   practice_session_id: str | None = None, practice_question_id: str | None = None,
                   pyq_question_id: str | None = None) -> tuple[QuestionAttempt, bool]:
    """Idempotent: the same key never creates a second attempt or double-counts mastery. Returns (attempt, created)."""
    idem = f"{user_id}:{key}"
    existing = db.scalar(select(QuestionAttempt).where(QuestionAttempt.idempotency_key == idem))
    if existing:
        return existing, False
    outcome = "unattempted" if selected in (None, "") else ("correct" if is_correct else "incorrect")
    att = QuestionAttempt(user_id=user_id, source=source, practice_session_id=practice_session_id,
                          practice_question_id=practice_question_id, pyq_question_id=pyq_question_id, subject=subject,
                          topic_code=topic_code if taxonomy.is_valid(topic_code) else topic_code, difficulty=difficulty,
                          selected_answer=selected, correct_answer=correct_answer, outcome=outcome,
                          time_seconds=max(0, min(int(time_seconds or 0), 3600)), idempotency_key=idem)
    try:
        with db.begin_nested():
            db.add(att)
    except IntegrityError:  # the same answer arrived twice at the same moment
        return db.scalar(select(QuestionAttempt).where(QuestionAttempt.idempotency_key == idem)), False
    if outcome != "unattempted" and taxonomy.is_valid(topic_code):
        row = mastery_row(db, user_id, topic_code)
        row.p_known = bkt_update(row.p_known, outcome == "correct", qtype)
        row.attempts += 1
        row.correct += int(outcome == "correct")
        row.last_practised_at = utcnow()
        db.flush()
        refresh_status(db, user_id, topic_code)
    return att, True
