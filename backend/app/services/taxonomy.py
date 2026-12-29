"""Central CAT taxonomy. Every resource chunk, question, task, revision and analytics row maps to a topic code."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import TaxonomyVersion, Topic

TAXONOMY_FILE = Path(__file__).resolve().parents[1] / "data" / "taxonomy" / "cat_taxonomy_v1.json"
SUBJECTS = ("QA", "DILR", "VARC")
SUBJECT_NAMES = {"QA": "Quantitative Ability", "DILR": "Data Interpretation & Logical Reasoning", "VARC": "Verbal Ability & Reading Comprehension"}


@dataclass(frozen=True)
class TopicNode:
    code: str
    subject: str
    chapter_code: str
    chapter: str
    subtopic: str
    keywords: tuple[str, ...] = field(default_factory=tuple)


@lru_cache
def load_raw() -> dict:
    return json.loads(TAXONOMY_FILE.read_text(encoding="utf-8"))


@lru_cache
def topics() -> dict[str, TopicNode]:
    raw = load_raw()
    out: dict[str, TopicNode] = {}
    for subject, chapters in raw["subjects"].items():
        for ch_code, ch in chapters.items():
            for st_code, (name, kws) in ch["subtopics"].items():
                code = f"{subject}.{ch_code}.{st_code}"
                out[code] = TopicNode(code, subject, f"{subject}.{ch_code}", ch["name"], name, tuple(kws))
    return out


def get(code: str) -> TopicNode | None:
    return topics().get(code)


def is_valid(code: str | None) -> bool:
    return bool(code) and code in topics()


def chapters(subject: str | None = None) -> list[dict]:
    seen: dict[str, dict] = {}
    for t in topics().values():
        if subject and t.subject != subject:
            continue
        seen.setdefault(t.chapter_code, {"code": t.chapter_code, "name": t.chapter, "subject": t.subject, "subtopics": []})
        seen[t.chapter_code]["subtopics"].append({"code": t.code, "name": t.subtopic})
    return list(seen.values())


def tree() -> dict:
    raw = load_raw()
    return {
        "version": raw["version"],
        "source_note": raw["source_note"],
        "official": raw["official"],
        "subjects": [
            {"code": s, "name": SUBJECT_NAMES[s], "provenance": "official", "chapters": chapters(s)} for s in SUBJECTS
        ],
        "chapter_provenance": "inferred",
    }


def label(code: str | None) -> str:
    t = get(code) if code else None
    return f"{t.chapter} › {t.subtopic}" if t else (code or "Unclassified")


# Off-syllabus markers: content clearly from engineering maths / other exams / school subjects.
OUT_OF_SCOPE_PATTERNS = [
    r"\bintegra(l|tion)\b", r"\bdifferentia(l|tion|te)\b", r"\bderivative\b", r"\bmatri(x|ces)\b",
    r"\beigen", r"\blaplace\b", r"\bfourier\b", r"\bvector calculus\b", r"\bphotosynthesis\b",
    r"\borganic chemistry\b", r"\bnewton'?s laws?\b", r"\bthermodynamics\b", r"\bgeneral (awareness|knowledge)\b",
    r"\bcurrent affairs\b", r"\bbanking awareness\b",
]


def classify_text(text: str, subject_hint: str | None = None) -> tuple[str | None, float, bool]:
    """Keyword-based topic classifier (transparent baseline).

    Returns (topic_code | None, confidence 0..1, in_scope). When no CAT topic scores and
    off-syllabus markers appear, the text is classified outside scope rather than forced
    into a topic.
    """
    low = text.lower()
    scores: dict[str, float] = {}
    for t in topics().values():
        if subject_hint and t.subject != subject_hint:
            continue
        s = 0.0
        for kw in t.keywords:
            n = len(re.findall(r"\b" + re.escape(kw) + r"\b", low))
            if n:
                s += min(n, 5) * (1.0 + 0.15 * len(kw.split()))
        if s:
            scores[t.code] = s
    off = sum(len(re.findall(p, low)) for p in OUT_OF_SCOPE_PATTERNS)
    if not scores:
        return None, 0.0, off == 0
    best = max(scores, key=scores.get)
    total = sum(scores.values())
    conf = scores[best] / total if total else 0.0
    # Strength factor: a single weak hit should not give high confidence.
    conf *= min(1.0, scores[best] / 4.0)
    in_scope = not (off >= 3 and off > scores[best])
    return best, round(conf, 3), in_scope


def sync_to_db(db: Session) -> TaxonomyVersion:
    """Idempotently mirror the JSON taxonomy into the database."""
    raw = load_raw()
    ver = db.scalar(select(TaxonomyVersion).where(TaxonomyVersion.version == raw["version"]))
    if ver is None:
        for old in db.scalars(select(TaxonomyVersion).where(TaxonomyVersion.is_active.is_(True))):
            old.is_active = False
        ver = TaxonomyVersion(version=raw["version"], exam_year=raw["exam_year"], source_note=raw["source_note"], is_active=True)
        db.add(ver)
        db.flush()
    existing = {t.code for t in db.scalars(select(Topic).where(Topic.version_id == ver.id))}
    for node in topics().values():
        if node.code not in existing:
            db.add(Topic(version_id=ver.id, code=node.code, subject=node.subject, chapter_code=node.chapter_code,
                         chapter=node.chapter, subtopic=node.subtopic, provenance="inferred", keywords=list(node.keywords)))
    db.commit()
    return ver
