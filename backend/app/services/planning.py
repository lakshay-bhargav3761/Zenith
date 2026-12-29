"""Daily plan recommendations (suggestions only; the user approves before anything is saved)."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DailyPlan, DailyTask, RevisionTask, TopicMastery, User, WeaknessPrediction
from app.services import taxonomy
from app.services.revision import settings_of


def recommend(db: Session, user: User, day: date) -> list[dict]:
    budget = user.profile.daily_study_minutes or 120
    q_target = user.profile.daily_question_target or 30
    preferred = user.profile.preferred_subjects or list(taxonomy.SUBJECTS)
    existing = {(t.topic_code, t.title) for t in db.scalars(select(DailyTask).join(DailyPlan).where(DailyPlan.user_id == user.id, DailyPlan.plan_date == day))}
    out: list[dict] = []
    used = 0

    def add(item: dict) -> None:
        nonlocal used
        if used + item["planned_minutes"] > budget * 1.1 or (item["topic_code"], item["title"]) in existing:
            return
        if any(o["topic_code"] == item["topic_code"] and o["kind"] == item["kind"] for o in out):
            return
        out.append(item)
        used += item["planned_minutes"]

    # 1. Unfinished tasks from earlier days.
    for t in db.scalars(select(DailyTask).where(DailyTask.user_id == user.id, DailyTask.status.in_(["pending", "in_progress"]),
                                                DailyTask.due_date < day).order_by(DailyTask.due_date).limit(3)):
        add({"kind": "carry_over", "title": t.title, "subject": t.subject, "topic_code": t.topic_code, "planned_minutes": t.planned_minutes,
             "question_target": t.question_target, "priority": "high", "source_task_id": t.id,
             "reason": f"Unfinished from {t.due_date:%d %b}."})
    # 2. Overdue and due revisions (scheduled separately in the Revision Planner; here they get study time).
    for r in db.scalars(select(RevisionTask).where(RevisionTask.user_id == user.id, RevisionTask.status == "pending",
                                                   RevisionTask.due_date <= day).order_by(RevisionTask.due_date).limit(3)):
        t = taxonomy.get(r.topic_code)
        late = (day - r.due_date).days
        want = settings_of(db, r)
        # The student's own time limit, or about two minutes a question (the pace of the CAT).
        add({"kind": "revision", "title": f"Revision: {t.subtopic}", "subject": t.subject, "topic_code": r.topic_code,
             "planned_minutes": want["time_limit_minutes"] or 2 * want["question_count"],
             "question_target": want["question_count"], "priority": "high" if late > 0 else want["priority"], "revision_task_id": r.id,
             "reason": f"Revision {'overdue by ' + str(late) + ' day(s)' if late > 0 else 'due today'} (spaced-repetition stage {r.stage + 1})."})
    # 3. Weak topics.
    for w in db.scalars(select(WeaknessPrediction).where(WeaknessPrediction.user_id == user.id, WeaknessPrediction.is_weak.is_(True))
                        .order_by(WeaknessPrediction.weakness_score.desc()).limit(3)):
        t = taxonomy.get(w.topic_code)
        if not t:
            continue
        add({"kind": "weak_practice", "title": f"Practise {t.subtopic}", "subject": t.subject, "topic_code": w.topic_code,
             "planned_minutes": 30, "question_target": 10, "priority": "high",
             "reason": (w.reasons[0] if w.reasons else "Identified as a weak area.")})
    # 4. Fill the remaining budget with untouched topics in preferred subjects (syllabus coverage).
    touched = set(db.scalars(select(TopicMastery.topic_code).where(TopicMastery.user_id == user.id, TopicMastery.attempts > 0)))
    for s in preferred:
        if used >= budget:
            break
        for t in taxonomy.topics().values():
            if t.subject == s and t.code not in touched:
                add({"kind": "new_topic", "title": f"Start {t.subtopic}", "subject": s, "topic_code": t.code, "planned_minutes": 30,
                     "question_target": 8, "priority": "medium", "reason": f"Not started yet; extends your {s} syllabus coverage."})
                break
    # 5. Keep daily question goal in view.
    planned_q = sum(o["question_target"] for o in out)
    if planned_q < q_target and used < budget:
        s = preferred[0]
        add({"kind": "mixed_practice", "title": f"Mixed {s} practice", "subject": s, "topic_code": None,
             "planned_minutes": min(30, budget - used) or 15, "question_target": q_target - planned_q, "priority": "low",
             "reason": f"Reaches your daily target of {q_target} questions."})
    return out
