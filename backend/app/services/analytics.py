"""Analytics computed from stored attempts, study logs, revisions and mastery records."""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal, local_date, local_day_start_utc, local_today, local_now
from app.models import (
    AnalyticsSnapshot, PyqQuestion, PyqSlot, PyqYear, QuestionAttempt, RevisionHistory, RevisionTask, StudyLog, TopicMastery, User,
)
from app.services import taxonomy


def _attempts(db: Session, user_id: str, start: date | None, end: date | None, subject: str | None, topic: str | None,
              source: str | None = None) -> list[QuestionAttempt]:
    stmt = select(QuestionAttempt).where(QuestionAttempt.user_id == user_id)
    if start:
        stmt = stmt.where(QuestionAttempt.attempted_at >= local_day_start_utc(start))
    if end:
        stmt = stmt.where(QuestionAttempt.attempted_at < local_day_start_utc(end + timedelta(days=1)))
    if subject:
        stmt = stmt.where(QuestionAttempt.subject == subject)
    if topic:
        stmt = stmt.where(QuestionAttempt.topic_code.like(topic + "%"))
    if source:
        stmt = stmt.where(QuestionAttempt.source == source)
    return list(db.scalars(stmt.order_by(QuestionAttempt.attempted_at)))


def _acc(c: int, i: int) -> float | None:
    return round(c / (c + i), 4) if c + i else None


def coverage(db: Session, user_id: str, subject: str | None = None) -> dict:
    rows = {m.topic_code: m for m in db.scalars(select(TopicMastery).where(TopicMastery.user_id == user_id))}
    counts = defaultdict(int)
    tree = []
    total = 0
    for s in taxonomy.SUBJECTS:
        if subject and s != subject:
            continue
        chs = []
        for ch in taxonomy.chapters(s):
            subs = []
            for st in ch["subtopics"]:
                m = rows.get(st["code"])
                status = m.status if m else "not_started"
                counts[status] += 1
                total += 1
                subs.append({"code": st["code"], "name": st["name"], "status": status, "attempts": m.attempts if m else 0,
                             "accuracy": _acc(m.correct, m.attempts - m.correct) if m and m.attempts else None,
                             "mastery": round(m.p_known, 3) if m else None, "manual": bool(m and m.manual_status)})
            chs.append({"code": ch["code"], "name": ch["name"], "subtopics": subs})
        tree.append({"subject": s, "name": taxonomy.SUBJECT_NAMES[s], "chapters": chs})
    touched = total - counts["not_started"]
    return {"counts": dict(counts), "total_topics": total, "touched": touched,
            "coverage": round(touched / total, 4) if total else 0.0,
            "mastered_share": round(counts["mastered"] / total, 4) if total else 0.0, "tree": tree}


READY_MIN_ANSWERS, READY_MIN_TOPICS = 20, 3


def readiness(db: Session, user_id: str, cov: dict, correct: int, incorrect: int) -> dict:
    """How far the preparation has come (0-100), from saved records only. It is not a percentile prediction.

    Nothing is scored until there is some evidence: 20 answered questions across 3 topics."""
    p = dict(db.execute(select(TopicMastery.topic_code, TopicMastery.p_known).where(
        TopicMastery.user_id == user_id, TopicMastery.attempts > 0)).tuples().all())
    answered = correct + incorrect
    need = {"answers": max(0, READY_MIN_ANSWERS - answered), "topics": max(0, READY_MIN_TOPICS - len(p))}
    if need["answers"] or need["topics"]:
        return {"enough_data": False, "score": None, "level": None, "needed": need}
    today = local_today()
    since = today - timedelta(days=27)
    done = len(list(db.scalars(select(RevisionHistory.id).where(RevisionHistory.user_id == user_id,
                                                                RevisionHistory.completed_at >= local_day_start_utc(since)))))
    overdue = len(list(db.scalars(select(RevisionTask.id).where(RevisionTask.user_id == user_id, RevisionTask.status == "pending",
                                                                RevisionTask.due_date < today))))
    parts = {
        "coverage": (0.25, cov["coverage"]),
        "mastery": (0.25, sum(p.values()) / cov["total_topics"] if cov["total_topics"] else 0.0),  # untouched topics count as zero
        "accuracy": (0.25, correct / answered),
        "consistency": (0.15, min(1.0, len([d for d in active_days(db, user_id) if d >= since]) / 20)),
        "revision": (0.10, done / (done + overdue) if done + overdue else 0.0),
    }
    score = round(100 * sum(w * v for w, v in parts.values()))
    level = "Strong" if score >= 70 else "On track" if score >= 45 else "Building" if score >= 20 else "Early stage"
    return {"enough_data": True, "score": score, "level": level, "needed": need, "parts": {k: round(v, 3) for k, (_, v) in parts.items()}}


def active_days(db: Session, user_id: str) -> set[date]:
    """Local days of genuine study: an answered practice or PYQ question, a completed task or a completed revision.
    Signing in, opening pages and submitting a session with every question blank never count."""
    days = set(db.scalars(select(StudyLog.day).where(StudyLog.user_id == user_id, StudyLog.source.in_(("task", "revision")))))
    days |= {local_date(d) for d in db.scalars(select(RevisionHistory.completed_at).where(RevisionHistory.user_id == user_id))}
    return days | {local_date(a) for a in db.scalars(select(QuestionAttempt.attempted_at).where(
        QuestionAttempt.user_id == user_id, QuestionAttempt.outcome != "unattempted"))}


def streaks(days: set[date], today: date) -> tuple[int, int]:
    """(current, longest) run of consecutive active days. A day still in progress does not break the current streak."""
    longest = run = 0
    prev = None
    for d in sorted(days):
        run = run + 1 if prev and d - prev == timedelta(days=1) else 1
        longest, prev = max(longest, run), d
    d = today if today in days else today - timedelta(days=1)
    current = 0
    while d in days:
        current += 1
        d -= timedelta(days=1)
    return current, longest


def summary(db: Session, user: User, start: date | None = None, end: date | None = None, subject: str | None = None,
            topic: str | None = None) -> dict:
    atts = _attempts(db, user.id, start, end, subject, topic)
    tot = {"correct": 0, "incorrect": 0, "unattempted": 0}
    subj = defaultdict(lambda: {"correct": 0, "incorrect": 0, "unattempted": 0, "time": 0})
    topics = defaultdict(lambda: {"correct": 0, "incorrect": 0, "unattempted": 0, "time": 0})
    diff = defaultdict(lambda: {"correct": 0, "incorrect": 0})
    daily = defaultdict(lambda: {"attempted": 0, "correct": 0, "study_seconds": 0})
    weekly_topic = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    time_sum = 0
    for a in atts:
        tot[a.outcome] += 1
        subj[a.subject][a.outcome] += 1
        topics[a.topic_code][a.outcome] += 1
        if a.outcome != "unattempted":
            subj[a.subject]["time"] += a.time_seconds
            topics[a.topic_code]["time"] += a.time_seconds
            diff[a.difficulty][a.outcome] += 1
            time_sum += a.time_seconds
            d = local_date(a.attempted_at)
            daily[d]["attempted"] += 1
            daily[d]["correct"] += int(a.outcome == "correct")
            wk = (d - timedelta(days=d.weekday())).isoformat()
            weekly_topic[a.topic_code][wk][0] += int(a.outcome == "correct")
            weekly_topic[a.topic_code][wk][1] += 1
    logs = select(StudyLog).where(StudyLog.user_id == user.id)
    if start:
        logs = logs.where(StudyLog.day >= start)
    if end:
        logs = logs.where(StudyLog.day <= end)
    study_seconds = 0
    for log in db.scalars(logs):
        daily[log.day]["study_seconds"] += log.seconds
        study_seconds += log.seconds
    attempted = tot["correct"] + tot["incorrect"]
    accuracy = _acc(tot["correct"], tot["incorrect"])
    cov = coverage(db, user.id, subject)

    # Weekly and monthly roll-ups of the daily series.
    weekly, monthly = defaultdict(lambda: {"attempted": 0, "correct": 0, "study_seconds": 0}), defaultdict(lambda: {"attempted": 0, "correct": 0, "study_seconds": 0})
    for d, v in daily.items():
        for bucket, key in ((weekly, (d - timedelta(days=d.weekday())).isoformat()), (monthly, d.strftime("%Y-%m"))):
            for k in v:
                bucket[key][k] += v[k]

    # Revision effectiveness: accuracy on a topic in the 14 days before a completed revision vs in its practice set and the 14 days
    # after it. The set's own answers are never counted as "before".
    eff = []
    own = dict(db.execute(select(RevisionTask.id, RevisionTask.session_id).where(RevisionTask.user_id == user.id, RevisionTask.status == "completed",
                                                                                 RevisionTask.session_id.is_not(None))).tuples().all())
    for h in db.scalars(select(RevisionHistory).where(RevisionHistory.user_id == user.id).order_by(RevisionHistory.completed_at)):
        if subject and not h.topic_code.startswith(subject):
            continue
        before = [a for a in atts if a.topic_code == h.topic_code and a.outcome != "unattempted" and h.completed_at - timedelta(days=14) <= a.attempted_at < h.completed_at
                  and not (own.get(h.task_id) and a.practice_session_id == own[h.task_id])]
        after = [a for a in atts if a.topic_code == h.topic_code and a.outcome != "unattempted" and (h.completed_at <= a.attempted_at < h.completed_at + timedelta(days=14)
                 or (own.get(h.task_id) and a.practice_session_id == own[h.task_id]))]
        if before and after:
            b = sum(a.outcome == "correct" for a in before) / len(before)
            af = sum(a.outcome == "correct" for a in after) / len(after)
            eff.append({"topic": taxonomy.label(h.topic_code), "before": round(b, 3), "after": round(af, 3), "date": local_date(h.completed_at)})
    rev_eff = {"pairs": eff[-20:], "avg_change": round(sum(e["after"] - e["before"] for e in eff) / len(eff), 3) if eff else None,
               "revisions_completed": len(list(db.scalars(select(RevisionHistory.id).where(RevisionHistory.user_id == user.id))))}

    # PYQ performance by year and slot.
    pyq_ids = {a.pyq_question_id for a in atts if a.source == "pyq"}
    pyq_perf = []
    if pyq_ids:
        meta = {q.id: (y.year, s.label, s.id) for q, s, y in db.execute(
            select(PyqQuestion, PyqSlot, PyqYear).join(PyqSlot, PyqSlot.id == PyqQuestion.slot_id).join(PyqYear, PyqYear.id == PyqSlot.year_id)
            .where(PyqQuestion.id.in_(pyq_ids))).all()}
        agg = defaultdict(lambda: {"correct": 0, "incorrect": 0, "unattempted": 0})
        for a in atts:
            if a.source == "pyq" and a.pyq_question_id in meta:
                agg[meta[a.pyq_question_id]][a.outcome] += 1
        pyq_perf = [{"year": k[0], "slot": k[1], "slot_id": k[2], **v, "accuracy": _acc(v["correct"], v["incorrect"])}
                    for k, v in sorted(agg.items())]

    topic_rows = []
    for code, v in topics.items():
        att = v["correct"] + v["incorrect"]
        t = taxonomy.get(code)
        topic_rows.append({"topic_code": code, "subject": t.subject if t else None, "chapter": t.chapter if t else None,
                           "subtopic": t.subtopic if t else code, **v, "accuracy": _acc(v["correct"], v["incorrect"]),
                           "avg_time": round(v["time"] / att, 1) if att else None,
                           "trend": [{"week": w, "accuracy": round(c / n, 3), "attempted": n} for w, (c, n) in sorted(weekly_topic[code].items())]})
    topic_rows.sort(key=lambda r: (r["accuracy"] if r["accuracy"] is not None else 2, -r["correct"] - r["incorrect"]))
    return {
        "filters": {"start": start, "end": end, "subject": subject, "topic": topic},
        "totals": {**tot, "attempted": attempted, "total": len(atts), "accuracy": accuracy, "study_seconds": study_seconds,
                   "avg_time_seconds": round(time_sum / attempted, 1) if attempted else None},
        "subjects": [{"subject": s, **v, "accuracy": _acc(v["correct"], v["incorrect"]),
                      "avg_time": round(v["time"] / (v["correct"] + v["incorrect"]), 1) if v["correct"] + v["incorrect"] else None}
                     for s, v in sorted(subj.items())],
        "topics": topic_rows,
        "difficulty": [{"difficulty": k, **v, "accuracy": _acc(v["correct"], v["incorrect"])} for k, v in sorted(diff.items())],
        "daily": [{"date": d, **v} for d, v in sorted(daily.items())],
        "weekly": [{"week": k, **v} for k, v in sorted(weekly.items())],
        "monthly": [{"month": k, **v} for k, v in sorted(monthly.items())],
        "coverage": {k: v for k, v in cov.items() if k != "tree"},
        "mastery_tree": cov["tree"],
        "revision_effectiveness": rev_eff,
        "pyq": pyq_perf,
    }


def export_csv(data: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    t = data["totals"]
    w.writerow(["Zenith analytics export", local_now().strftime("%Y-%m-%d %H:%M %Z")])
    w.writerow(["Filters", *(f"{k}={v}" for k, v in data["filters"].items() if v)])
    w.writerow([])
    w.writerow(["Metric", "Value"])
    for k in ("total", "attempted", "correct", "incorrect", "unattempted", "accuracy", "study_seconds", "avg_time_seconds"):
        w.writerow([k, t[k]])
    w.writerow([])
    w.writerow(["Subject", "Correct", "Incorrect", "Unattempted", "Accuracy", "Avg time (s)"])
    for s in data["subjects"]:
        w.writerow([s["subject"], s["correct"], s["incorrect"], s["unattempted"], s["accuracy"], s["avg_time"]])
    w.writerow([])
    w.writerow(["Subject", "Chapter", "Subtopic", "Correct", "Incorrect", "Unattempted", "Accuracy", "Avg time (s)"])
    for r in data["topics"]:
        w.writerow([r["subject"], r["chapter"], r["subtopic"], r["correct"], r["incorrect"], r["unattempted"], r["accuracy"], r["avg_time"]])
    w.writerow([])
    w.writerow(["Date", "Attempted", "Correct", "Study seconds"])
    for d in data["daily"]:
        w.writerow([d["date"], d["attempted"], d["correct"], d["study_seconds"]])
    if data["pyq"]:
        w.writerow([])
        w.writerow(["PYQ year", "Slot", "Correct", "Incorrect", "Unattempted", "Accuracy"])
        for p in data["pyq"]:
            w.writerow([p["year"], p["slot"], p["correct"], p["incorrect"], p["unattempted"], p["accuracy"]])
    return buf.getvalue().encode("utf-8-sig")


def export_pdf(data: dict, user: User) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    gold = colors.HexColor("#A98A55")
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title="Zenith performance report")
    ss = getSampleStyleSheet()
    h = ss["Heading2"]
    h.textColor = gold
    story = [Paragraph("Zenith — Performance Report", ss["Title"]),
             Paragraph(f"{user.full_name} · generated {local_now():%d %b %Y}", ss["Normal"])]
    f = {k: v for k, v in data["filters"].items() if v}
    if f:
        story.append(Paragraph("Filters: " + ", ".join(f"{k} {v}" for k, v in f.items()), ss["Normal"]))
    story.append(Spacer(1, 6 * mm))

    def table(rows, widths=None):
        t = Table(rows, colWidths=widths, hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111317")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#E5C58A")),
                               ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CCCCCC")),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F4EE")])]))
        return t

    pct = lambda v: "—" if v is None else f"{v * 100:.1f}%"  # noqa: E731
    t = data["totals"]
    story += [Paragraph("Overview", h), table([["Attempted", "Correct", "Incorrect", "Unattempted", "Accuracy", "Study time", "Avg time/q"],
                                             [t["attempted"], t["correct"], t["incorrect"], t["unattempted"], pct(t["accuracy"]),
                                              f"{t['study_seconds'] / 3600:.1f} h", f"{t['avg_time_seconds'] or 0:.0f} s"]])]
    story += [Spacer(1, 3 * mm),
              Paragraph(f"Syllabus coverage: {pct(data['coverage']['coverage'])} of {data['coverage']['total_topics']} subtopics touched; "
                        f"{data['coverage']['counts'].get('mastered', 0)} mastered.", ss["Normal"])]
    if data["subjects"]:
        story += [Paragraph("By subject", h), table([["Subject", "Correct", "Incorrect", "Unattempted", "Accuracy", "Avg time"]] +
                                                    [[s["subject"], s["correct"], s["incorrect"], s["unattempted"], pct(s["accuracy"]), f"{s['avg_time'] or 0:.0f} s"] for s in data["subjects"]])]
    if data["topics"]:
        story += [Paragraph("By topic (weakest first)", h),
                  table([["Subject", "Chapter", "Subtopic", "C", "I", "Acc", "Avg"]] +
                        [[x["subject"], x["chapter"], Paragraph(x["subtopic"], ss["BodyText"]), x["correct"], x["incorrect"], pct(x["accuracy"]),
                          f"{x['avg_time'] or 0:.0f}s"] for x in data["topics"][:40]], [16 * mm, 38 * mm, 58 * mm, 10 * mm, 10 * mm, 16 * mm, 14 * mm])]
    if data["difficulty"]:
        story += [Paragraph("By difficulty", h), table([["Difficulty", "Correct", "Incorrect", "Accuracy"]] +
                                                       [[d["difficulty"], d["correct"], d["incorrect"], pct(d["accuracy"])] for d in data["difficulty"]])]
    if data["pyq"]:
        story += [Paragraph("CAT previous-year questions", h), table([["Year", "Slot", "Correct", "Incorrect", "Accuracy"]] +
                                                                    [[p["year"], p["slot"], p["correct"], p["incorrect"], pct(p["accuracy"])] for p in data["pyq"]])]
    doc.build(story)
    return buf.getvalue()


def snapshot_all() -> None:
    db = SessionLocal()
    try:
        for user in db.scalars(select(User)):
            if not user.profile or not user.profile.onboarding_completed:
                continue
            data = summary(db, user)
            payload = {"totals": data["totals"], "coverage": data["coverage"]}
            row = db.scalar(select(AnalyticsSnapshot).where(AnalyticsSnapshot.user_id == user.id, AnalyticsSnapshot.snapshot_date == local_today()))
            if row:
                row.payload = payload
            else:
                db.add(AnalyticsSnapshot(user_id=user.id, snapshot_date=local_today(), payload=_jsonable(payload)))
            db.commit()
    finally:
        db.close()


def _jsonable(o):
    import json

    return json.loads(json.dumps(o, default=str))
