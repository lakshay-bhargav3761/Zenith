"""Weak-area analysis.

Stage 1 (always on): a transparent statistical baseline over accuracy (Beta-smoothed), recency,
solving time, difficulty mix, repeated mistakes and revision history. A topic is never marked
weak on thin evidence (minimum attempts and at least two mistakes).

Stage 2 (optional): when a weakness model trained by ml/train_weakness.py has been evaluated and
activated (model_versions.is_active), its probability is blended with the baseline.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime
from functools import lru_cache

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db import SessionLocal, local_date, local_today
from app.ml_features import EXPECTED_SECONDS, topic_features, vector
from app.models import ModelVersion, QuestionAttempt, RevisionHistory, User, WeaknessPrediction
from app.services import taxonomy

log = logging.getLogger("zenith.weakness")
MIN_ATTEMPTS = 4
MIN_MISTAKES = 2


@lru_cache(maxsize=4)
def _load_model(path: str):
    import joblib

    return joblib.load(path)


def active_model(db: Session) -> ModelVersion | None:
    return db.scalar(select(ModelVersion).where(ModelVersion.name.like("weakness_%"), ModelVersion.is_active.is_(True))
                     .order_by(ModelVersion.created_at.desc()))


def statistical(f: dict, subject: str) -> tuple[float, float, bool, list[str]]:
    reasons: list[str] = []
    n = f["n_attempts"]
    score = 1 - f["smoothed_accuracy"]
    if f["recent_accuracy"] < f["smoothed_accuracy"]:
        score += 0.15 * (f["smoothed_accuracy"] - f["recent_accuracy"])
    if f["time_ratio"] > 1.4:
        score += 0.05
    score = max(0.0, min(1.0, score))
    confidence = round(min(1.0, n / 15) * (0.6 + 0.4 * abs(score - 0.5) * 2), 3)
    incorrect_total = f["n_incorrect"]
    weak = n >= MIN_ATTEMPTS and incorrect_total >= MIN_MISTAKES and score >= 0.45
    acc_pct = round(f["n_correct"] / n * 100) if n else 0
    if n < MIN_ATTEMPTS:
        reasons.append(f"Only {n} attempt(s) so far; at least {MIN_ATTEMPTS} are needed before judging this topic.")
    else:
        reasons.append(f"Accuracy {acc_pct}% over {n} attempts ({incorrect_total} incorrect).")
        if f["recent_accuracy"] < 0.5:
            reasons.append(f"Recent accuracy is {round(f['recent_accuracy'] * 100)}% across the last attempts.")
        if f["trend"] < -0.15:
            reasons.append("Performance is declining compared with earlier attempts.")
        elif f["trend"] > 0.15:
            reasons.append("Performance is improving compared with earlier attempts.")
        if f["time_ratio"] > 1.4:
            reasons.append(f"Average solving time is {f['time_ratio']:.1f}× the typical {EXPECTED_SECONDS[subject]} s for {subject}.")
        if f["repeated_mistakes"] >= 3:
            reasons.append(f"{f['repeated_mistakes']} mistakes in the last 30 days.")
        if f["revisions_done"] == 0 and weak:
            reasons.append("No revision has been completed for this topic yet.")
    return round(score, 4), confidence, weak, reasons


def analyse(db: Session, user_id: str, topic_codes: list[str] | None = None) -> list[dict]:
    stmt = select(QuestionAttempt).where(QuestionAttempt.user_id == user_id, QuestionAttempt.outcome != "unattempted")
    if topic_codes:
        stmt = stmt.where(QuestionAttempt.topic_code.in_(topic_codes))
    by_topic: dict[str, list[dict]] = defaultdict(list)
    for a in db.scalars(stmt.order_by(QuestionAttempt.attempted_at)):
        by_topic[a.topic_code].append({"outcome": a.outcome, "time_seconds": a.time_seconds, "difficulty": a.difficulty,
                                       "attempted_at": a.attempted_at})
    revs = dict(db.execute(select(RevisionHistory.topic_code, func.count()).where(RevisionHistory.user_id == user_id)
                           .group_by(RevisionHistory.topic_code)).all())
    mv = active_model(db)
    model = None
    if mv and mv.artifact_path:
        try:
            model = _load_model(mv.artifact_path)
        except Exception as e:
            log.warning("could not load weakness model %s: %s", mv.artifact_path, e)
    now = datetime.utcnow()
    out = []
    for code, atts in by_topic.items():
        if not taxonomy.is_valid(code):
            continue
        subject = taxonomy.get(code).subject
        f = topic_features(atts, subject, now, revs.get(code, 0))
        score, conf, weak, reasons = statistical(f, subject)
        method = "statistical-v1"
        if model is not None and f["n_attempts"] >= MIN_ATTEMPTS:
            try:
                p = float(model.predict_proba([vector(f)])[0][1])
                score = round(0.5 * score + 0.5 * p, 4)
                weak = weak or (p >= 0.6 and f["n_attempts"] >= MIN_ATTEMPTS)
                method = f"blend:statistical-v1+{mv.name}@{mv.version}"
                reasons.append(f"Trained model ({mv.name} {mv.version}) estimates a {round(p * 100)}% chance of low accuracy on upcoming questions.")
            except Exception as e:
                log.warning("model inference failed: %s", e)
        out.append({"topic_code": code, "score": score, "confidence": conf, "is_weak": weak, "method": method, "features": f,
                    "reasons": reasons, "model_version_id": mv.id if mv and method.startswith("blend") else None})
    return out


def refresh_user(db: Session, user_id: str, topic_codes: list[str] | None = None) -> list[WeaknessPrediction]:
    results = analyse(db, user_id, topic_codes)
    codes = [r["topic_code"] for r in results]
    if codes:
        db.execute(delete(WeaknessPrediction).where(WeaknessPrediction.user_id == user_id, WeaknessPrediction.topic_code.in_(codes)))
    rows = []
    for r in results:
        feats = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r["features"].items()}
        row = WeaknessPrediction(user_id=user_id, topic_code=r["topic_code"], weakness_score=r["score"], confidence=r["confidence"],
                                 is_weak=r["is_weak"], method=r["method"], features=feats, reasons=r["reasons"],
                                 model_version_id=r["model_version_id"])
        db.add(row)
        rows.append(row)
    db.flush()
    return rows


def ensure_fresh(db: Session, user_id: str) -> None:
    """Recompute when something changed since the last result, or once a new day has started (recency is part of the score)."""
    last = db.scalar(select(func.max(WeaknessPrediction.created_at)).where(WeaknessPrediction.user_id == user_id))
    newest = db.scalar(select(func.max(QuestionAttempt.attempted_at)).where(QuestionAttempt.user_id == user_id))
    if newest and (last is None or last < newest or local_date(last) < local_today()):
        refresh_user(db, user_id)


def refresh_all() -> None:
    db = SessionLocal()
    try:
        for uid in db.scalars(select(User.id)):
            refresh_user(db, uid)
            db.commit()
    finally:
        db.close()
