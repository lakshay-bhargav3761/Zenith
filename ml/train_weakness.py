"""Train and evaluate weakness-prediction models (Logistic Regression, Random Forest, XGBoost).

Task: for a (user, topic, cutoff) snapshot, predict whether the student's accuracy on the NEXT
`--horizon` attempts of that topic will be below 50%. Features come only from attempts before the
cutoff (app.ml_features), so there is no look-ahead leakage.

Splits are grouped by user (GroupShuffleSplit): 70% train / 15% validation / 15% test users.
Model selection uses validation ROC-AUC; the test split is scored once and recorded.

Usage (from the backend/ directory, with the backend virtualenv):
    python ../ml/train_weakness.py                       # real data from DATABASE_URL
    python ../ml/train_weakness.py --activate            # also activate the best model if it beats the baseline
    python ../ml/train_weakness.py --synthetic           # pipeline smoke test on simulated students; never activated

Nothing is claimed about model quality until this script has been run on real data and its
metrics are stored in model_evaluations.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.ml_features import FEATURES, topic_features, vector  # noqa: E402

MIN_ROWS = 200


def snapshots(attempts_by_ut: dict, horizon: int, min_history: int = 4):
    X, y, groups, base = [], [], [], []
    for (uid, topic), atts in attempts_by_ut.items():
        subject = topic.split(".")[0]
        for cut in range(min_history, len(atts) - horizon + 1, 2):
            hist, fut = atts[:cut], atts[cut:cut + horizon]
            f = topic_features(hist, subject, hist[-1]["attempted_at"] + timedelta(hours=1))
            X.append(vector(f))
            y.append(int(sum(a["outcome"] == "correct" for a in fut) / horizon < 0.5))
            groups.append(uid)
            base.append(1 - f["smoothed_accuracy"])  # statistical baseline score
    return np.array(X, dtype=np.float32), np.array(y), np.array(groups), np.array(base)


def load_real(database_url: str | None):
    from sqlalchemy import create_engine, text

    eng = create_engine(database_url or os.environ.get("DATABASE_URL") or "sqlite:///zenith_dev.db")
    out = defaultdict(list)
    with eng.connect() as c:
        for uid, topic, outcome, t, diff, at in c.execute(text(
                "SELECT user_id, topic_code, outcome, time_seconds, difficulty, attempted_at FROM question_attempts "
                "WHERE outcome != 'unattempted' ORDER BY attempted_at")):
            if isinstance(at, str):
                at = datetime.fromisoformat(at)
            out[(uid, topic)].append({"outcome": outcome, "time_seconds": t, "difficulty": diff, "attempted_at": at})
    return out


def simulate(n_users=300, seed=7):
    """Simulated students with latent per-topic skill that drifts with practice. For pipeline testing ONLY."""
    rng = random.Random(seed)
    topics = ["QA.ARITH.PERCENT", "QA.ALG.QUAD", "DILR.DI.TABLES", "VARC.RC.INFER", "QA.NUM.DIVIS"]
    out = defaultdict(list)
    for u in range(n_users):
        t0 = datetime(2026, 1, 1)
        for tp in topics:
            skill = rng.uniform(0.15, 0.9)
            for i in range(rng.randint(8, 40)):
                diff = rng.choice(["easy", "medium", "hard"])
                p = max(0.05, min(0.97, skill - {"easy": -0.1, "medium": 0, "hard": 0.15}[diff]))
                ok = rng.random() < p
                skill = min(0.97, skill + (0.01 if ok else 0.02) * rng.random())
                out[(f"u{u}", tp)].append({"outcome": "correct" if ok else "incorrect", "difficulty": diff,
                                           "time_seconds": int(rng.gauss(150 - 80 * skill, 20)), "attempted_at": t0 + timedelta(hours=i * 7)})
    return out


def metrics(y, p, thr=0.5):
    from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score

    pred = (p >= thr).astype(int)
    m = {"accuracy": accuracy_score(y, pred), "precision": precision_score(y, pred, zero_division=0),
         "recall": recall_score(y, pred, zero_division=0), "f1": f1_score(y, pred, zero_division=0), "n": int(len(y)),
         "positive_rate": float(np.mean(y))}
    m["roc_auc"] = roc_auc_score(y, p) if len(set(y)) > 1 else None
    return {k: (round(float(v), 4) if isinstance(v, (float, np.floating)) else v) for k, v in m.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--activate", action="store_true")
    ap.add_argument("--database-url")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "artifacts"))
    args = ap.parse_args()

    data = simulate() if args.synthetic else load_real(args.database_url)
    X, y, groups, base = snapshots(data, args.horizon)
    print(f"{len(X)} snapshots from {len(set(groups))} users ({'SYNTHETIC' if args.synthetic else 'real'} data)")
    if len(X) < MIN_ROWS or len(set(groups)) < 10 or len(set(y)) < 2:
        print(f"Not enough data to train responsibly (need >= {MIN_ROWS} snapshots from >= 10 users with both classes). "
              "The statistical baseline remains in use.")
        return 1

    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupShuffleSplit
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from xgboost import XGBClassifier

    gss = GroupShuffleSplit(n_splits=1, test_size=0.3, random_state=42)
    tr, rest = next(gss.split(X, y, groups))
    gss2 = GroupShuffleSplit(n_splits=1, test_size=0.5, random_state=43)
    va_i, te_i = next(gss2.split(X[rest], y[rest], groups[rest]))
    va, te = rest[va_i], rest[te_i]
    assert not (set(groups[tr]) & set(groups[va]) or set(groups[tr]) & set(groups[te]) or set(groups[va]) & set(groups[te]))

    candidates = {
        "weakness_lr": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, class_weight="balanced")),
        "weakness_rf": RandomForestClassifier(n_estimators=300, min_samples_leaf=5, class_weight="balanced", random_state=0, n_jobs=-1),
        "weakness_xgb": XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.9, colsample_bytree=0.9,
                                      eval_metric="logloss", random_state=0),
    }
    results = {"baseline_statistical": {"validation": metrics(y[va], base[va]), "test": metrics(y[te], base[te])}}
    fitted = {}
    for name, model in candidates.items():
        model.fit(X[tr], y[tr])
        fitted[name] = model
        results[name] = {"validation": metrics(y[va], model.predict_proba(X[va])[:, 1]),
                         "test": metrics(y[te], model.predict_proba(X[te])[:, 1])}
    print(json.dumps(results, indent=2))
    best = max(candidates, key=lambda n: results[n]["validation"]["roc_auc"] or 0)
    beats = (results[best]["validation"]["roc_auc"] or 0) > (results["baseline_statistical"]["validation"]["roc_auc"] or 0) + 0.01
    print(f"Best on validation: {best} (beats baseline: {beats})")

    import joblib
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    if args.database_url:
        os.environ["DATABASE_URL"] = args.database_url
    from app.models import ModelEvaluation, ModelVersion

    version = datetime.utcnow().strftime("%Y%m%d%H%M")
    Path(args.out).mkdir(parents=True, exist_ok=True)
    eng = create_engine(args.database_url or os.environ.get("DATABASE_URL") or "sqlite:///zenith_dev.db")
    with Session(eng) as db:
        for name, model in fitted.items():
            path = str(Path(args.out) / f"{name}-{version}.joblib")
            joblib.dump(model, path)
            mv = ModelVersion(name=name, kind="synthetic_pipeline_test" if args.synthetic else "custom_trained", version=version,
                              artifact_path=path, params={"features": FEATURES, "horizon": args.horizon},
                              training_data={"source": "synthetic" if args.synthetic else "question_attempts",
                                             "rows": {"train": int(len(tr)), "validation": int(len(va)), "test": int(len(te))},
                                             "users": {"train": len(set(groups[tr])), "validation": len(set(groups[va])), "test": len(set(groups[te]))}},
                              is_active=False)
            db.add(mv)
            db.flush()
            for split in ("validation", "test"):
                db.add(ModelEvaluation(model_version_id=mv.id, split=split, metrics=results[name][split]))
            if args.activate and not args.synthetic and name == best and beats:
                for old in db.query(ModelVersion).filter(ModelVersion.name.like("weakness_%"), ModelVersion.is_active.is_(True)):
                    old.is_active = False
                mv.is_active = True
                print(f"Activated {name}@{version}")
        db.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
