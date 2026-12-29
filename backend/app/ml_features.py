"""Shared feature engineering for weakness prediction (used by the API and by ml/ training scripts)."""
from __future__ import annotations

from datetime import datetime, timedelta

EXPECTED_SECONDS = {"QA": 120, "DILR": 180, "VARC": 100}
FEATURES = ["n_attempts", "smoothed_accuracy", "recent_accuracy", "time_ratio", "hard_share", "repeated_mistakes",
            "trend", "days_since_last", "revisions_done"]


def topic_features(attempts: list[dict], subject: str, now: datetime, revisions_done: int = 0) -> dict:
    """attempts: dicts with outcome, time_seconds, difficulty, attempted_at — oldest first; unattempted excluded by caller."""
    n = len(attempts)
    correct = sum(a["outcome"] == "correct" for a in attempts)
    recent = attempts[-10:]
    older = attempts[:-10][-10:]
    r_acc = sum(a["outcome"] == "correct" for a in recent) / len(recent) if recent else 0.5
    o_acc = sum(a["outcome"] == "correct" for a in older) / len(older) if older else r_acc
    avg_time = sum(a["time_seconds"] for a in attempts) / n if n else 0
    cutoff = now - timedelta(days=30)
    return {
        "n_attempts": n,
        "n_correct": correct,  # not a model feature; used for explanations
        "n_incorrect": n - correct,
        "smoothed_accuracy": (correct + 2) / (n + 4),  # Beta(2,2) prior: few attempts stay near 0.5
        "recent_accuracy": r_acc,
        "time_ratio": (avg_time / EXPECTED_SECONDS.get(subject, 120)) if n else 1.0,
        "hard_share": sum(a["difficulty"] == "hard" for a in attempts) / n if n else 0.0,
        "repeated_mistakes": sum(1 for a in attempts if a["outcome"] == "incorrect" and a["attempted_at"] >= cutoff),
        "trend": r_acc - o_acc,
        "days_since_last": (now - attempts[-1]["attempted_at"]).days if n else 999,
        "revisions_done": revisions_done,
    }


def vector(f: dict) -> list[float]:
    return [float(f[k]) for k in FEATURES]
