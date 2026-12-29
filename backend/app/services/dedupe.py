"""Multi-stage duplicate and near-duplicate detection for generated questions.

Stages, cheapest first:
1. exact      - identical normalised text (validation.fingerprint).
2. skeleton   - identical text once numbers, names and currency are masked: the same template with new values.
3. structure  - high overlap of word 3-grams in the masked text: the same reasoning pattern reworded slightly.
4. semantic   - embedding cosine similarity above a per-subject, per-embedder threshold.
5. concept    - two questions in one session occupying the same concept slot.

Thresholds were evaluated in tests/test_generation_quality.py on same-concept pairs (should match) and
different-concept pairs from one topic (should not).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

import numpy as np

from app.services.validation import fingerprint

# Cosine thresholds by embedder family and subject. Measured with the hashing fallback on Percentages templates:
# same template, new numbers >= 0.68; different concepts <= 0.51 (99th percentile 0.39). Word 3-gram overlap of
# masked text: same template >= 0.60; different concepts <= 0.15. The sentence-transformer values are untested here.
SEMANTIC = {
    "hashing": {"QA": 0.62, "DILR": 0.70, "VARC": 0.70},
    "st": {"QA": 0.92, "DILR": 0.90, "VARC": 0.86},
}
STRUCTURE = {"QA": 0.50, "DILR": 0.55, "VARC": 0.55}

_NAME = re.compile(r"(?<=[a-z,;:] )[A-Z][a-z]+")
_NUM = re.compile(r"[-+]?\d+(?:[.,]\d+)*(?:/\d+)?")


def skeleton(text: str) -> str:
    t = _NAME.sub("@", text)
    t = t.replace("₹", " ").replace("Rs.", " ")
    t = _NUM.sub("#", t.lower())
    t = re.sub(r"[^a-z#@% ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _shingles(skel: str, n: int = 3) -> set[str]:
    w = skel.split()
    return {" ".join(w[i:i + n]) for i in range(max(len(w) - n + 1, 1))}


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


@dataclass
class Entry:
    fp: str
    skel_hash: str
    shingles: set[str]
    vec: np.ndarray | None
    concept: str | None
    stem: str
    source: str  # "session" | "history"
    set_id: str = ""  # fingerprint of the shared passage or data, if any
    stem_shingles: set[str] = field(default_factory=set)


@dataclass
class DedupeIndex:
    subject: str
    embedder: str = "hashing"
    entries: list[Entry] = field(default_factory=list)

    @staticmethod
    def text_of(q: dict, context: str = "") -> str:
        return (context[:300] + " " + (q.get("stem") or "")).strip()

    def entry(self, q: dict, context: str, vec: np.ndarray | None, source: str) -> Entry:
        text = self.text_of(q, context)
        sk = skeleton(text)
        return Entry(fingerprint(q.get("stem", ""), context), hashlib.sha1(sk.encode()).hexdigest(), _shingles(sk), vec,
                     q.get("concept_id"), q.get("stem", ""), source,
                     fingerprint(context, "") if context else "", _shingles(skeleton(q.get("stem", ""))))

    def add(self, e: Entry) -> None:
        self.entries.append(e)

    def check(self, e: Entry, *, strict_history: bool = True, exact_only: bool = False) -> tuple[bool, str]:
        """Return (is_duplicate, reason). strict_history=False compares history by exact text only; exact_only does so for the
        whole session too (used for a pattern repeated on purpose)."""
        fam = "st" if self.embedder.startswith("st:") else "hashing"
        sem_t = SEMANTIC[fam].get(self.subject, 0.9)
        str_t = STRUCTURE.get(self.subject, 0.6)
        for x in self.entries:
            where = "an earlier question in this session" if x.source == "session" else "a question from your recent sessions"
            if e.fp == x.fp:
                return True, f"identical to {where}"
            if e.set_id and e.set_id == x.set_id:
                # Questions on one passage or table share all of its text, so only their own wording is compared.
                if jaccard(e.stem_shingles, x.stem_shingles) >= str_t:
                    return True, "repeats another question of the same set"
                continue
            if exact_only or (x.source == "history" and not strict_history):
                continue
            if e.concept and x.source == "session" and e.concept == x.concept:
                return True, f"tests the same concept ({e.concept}) as {where}"
            if e.skel_hash == x.skel_hash:
                return True, f"same question as {where} with only numbers or names changed"
            j = jaccard(e.shingles, x.shingles)
            if j >= str_t:
                return True, f"same structure as {where} (overlap {j:.2f})"
            if e.vec is not None and x.vec is not None:
                s = float(e.vec @ x.vec)
                if s >= sem_t:
                    return True, f"semantically near-identical to {where} (similarity {s:.2f})"
        return False, ""
