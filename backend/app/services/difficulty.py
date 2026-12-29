"""CAT difficulty rubric and post-generation difficulty validation.

Difficulty is judged from the reasoning a question demands, not from its length or the size of its numbers:

- Easy: direct application of one familiar idea; one or two short steps; little interpretation.
- Medium: a method has to be chosen; several steps; moderate calculation or interpretation; a non-obvious use of the idea.
- Hard: several interacting conditions, a reverse or unknown-quantity formulation, non-routine reasoning or a
  combination of ideas within the syllabus.

The deterministic part below measures features of the question and its worked solution (reasoning steps,
interacting conditions, calculation depth, reverse formulation, direct-substitution). An independent model
review (`judge_prompt`) can be combined with it; the rules keep a veto, so the generating model cannot certify
its own difficulty. Thresholds are calibrated against tests/data/difficulty_calibration.json.
"""
from __future__ import annotations

import re

LEVELS = ("easy", "medium", "hard")
RANK = {lvl: i for i, lvl in enumerate(LEVELS)}

RUBRIC = {
    "easy": "Direct application of a familiar concept, one or two reasoning steps, straightforward calculation, low conceptual complexity.",
    "medium": "Meaningful conceptual understanding, several reasoning steps, choosing an appropriate method, moderate calculation or "
              "interpretation, a non-obvious application of the concept.",
    "hard": "Deeper reasoning, several interacting conditions, non-routine problem solving or careful interpretation, or a combination "
            "of concepts within the CAT syllabus.",
}

STEP_LINE = re.compile(r"^\s*(step\s*\d+|\d+[.)])", re.I | re.M)
NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")
CONDITION = re.compile(r"\b(then|later|after|remaining|remains|of what|each|every|while|but|if|such that|at least|at most|"
                       r"respectively|overall|whole|both|neither|another|also|first|second|third|next year|in place of)\b", re.I)
REVERSE = re.compile(r"\b(find (?:x|b|k|z|the original|the number|a\b)|original|what was|how many (?:people|complete|years|votes)|"
                     r"by what percentage must|what percentage of the class are|what are the maximum|by what percentage (?:above|did))\b", re.I)
OPS = re.compile(r"[-+*/^]")


def features(q: dict, context: str = "") -> dict:
    stem = q.get("stem") or ""
    expl = q.get("explanation") or ""
    expr = q.get("answer_expression") or ""
    explicit = len(STEP_LINE.findall(expl))
    implicit = len([s for s in re.split(r"(?<=[.;])\s+|\n", expl) if "=" in s or "→" in s])
    steps = explicit or implicit
    numbers = len(set(NUMBER.findall(stem)))
    conds = len(CONDITION.findall(stem))
    ops = len(OPS.findall(expr))
    depth = max((len(m) for m in re.findall(r"\(+", expr)), default=0)
    reverse = bool(REVERSE.search(stem))
    words = len(stem.split())
    return {"steps": steps, "givens": numbers, "conditions": conds, "operations": ops, "nesting": depth,
            "reverse": reverse, "direct": steps <= 1 and not reverse, "stem_words": words, "context_words": len(context.split())}


def demand(f: dict) -> int:
    """Reasoning demand: steps, plus one for a reverse/unknown-quantity formulation, plus one for several interacting givens."""
    return f["steps"] + (1 if f["reverse"] else 0) + (1 if f["givens"] >= 4 or f["conditions"] >= 3 else 0)


def classify(f: dict) -> str:
    d = demand(f)
    if f["steps"] <= 2 and d <= 3:
        return "easy"
    if f["steps"] >= 4 and d >= 5:
        return "hard"
    return "medium"


def estimate(q: dict, subject: str, context: str = "") -> dict:
    f = features(q, context)
    d = demand(f)
    if subject == "VARC" or (subject == "DILR" and f["steps"] == 0):
        # VARC difficulty lives in the passage and the closeness of the options, which these features can't measure.
        return {"level": None, "score": d, "features": f, "confidence": "low"}
    level = classify(f)
    edge = (f["steps"] in (2, 3) and d in (3, 4)) or (f["steps"] in (3, 4) and d in (4, 5))
    return {"level": level, "score": d, "features": f, "confidence": "medium" if edge else "high"}


def check(q: dict, subject: str, requested: str, context: str = "", judge_level: str | None = None) -> tuple[bool, dict]:
    """Accept or reject a question for the requested level. Returns (ok, report)."""
    est = estimate(q, subject, context)
    f, det = est["features"], est["level"]
    reasons: list[str] = []
    ok = True
    # Hard vetoes from the rubric, independent of any model's opinion.
    if requested in {"medium", "hard"} and f["direct"] and subject != "VARC":
        ok = False
        reasons.append("solvable by direct substitution into one formula")
    if requested == "hard" and f["steps"] < 3 and subject == "QA":
        ok = False
        reasons.append(f"only {f['steps']} reasoning step(s); Hard needs several interacting steps")
    if requested == "easy" and f["steps"] >= 5:
        ok = False
        reasons.append(f"{f['steps']} reasoning steps is beyond Easy")
    if ok and det is not None and det != requested:
        gap = abs(RANK[det] - RANK[requested])
        if gap >= 2 or not (judge_level == requested and est["confidence"] != "high"):
            ok = False
            reasons.append(f"measured as {det} (score {est['score']}), requested {requested}")
    if ok and det is None and judge_level is not None and judge_level != requested:
        ok = False
        reasons.append(f"independent review rated it {judge_level}")
    final = requested if ok else (det or judge_level or "unknown")
    return ok, {"requested": requested, "measured": det, "judge": judge_level, "score": est["score"], "features": f,
                "confidence": est["confidence"], "accepted": ok, "reasons": reasons, "final": final, "rubric_version": 1}


JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"ratings": {"type": "array", "items": {
        "type": "object",
        "properties": {"index": {"type": "integer"}, "level": {"type": "string", "enum": list(LEVELS)}, "reason": {"type": "string"}},
        "required": ["index", "level", "reason"], "additionalProperties": False}}},
    "required": ["ratings"], "additionalProperties": False,
}


def judge_prompt(subject: str, items: list[dict]) -> tuple[str, str]:
    system = ("You are a strict CAT (India) question reviewer. Rate each question's difficulty from the reasoning it demands, "
              "not its length or the size of its numbers. Rubric:\n" + "\n".join(f"- {k}: {v}" for k, v in RUBRIC.items()) +
              "\nA question that is solved by substituting into one standard formula is easy, however it is worded.")
    lines = []
    for i, it in enumerate(items):
        ctx = (it.get("context") or "")[:1200]
        lines.append(f"[{i}] {('Context: ' + ctx + chr(10)) if ctx else ''}Question: {it['stem']}\nSolution: {it.get('explanation', '')[:1200]}")
    return system, f"Subject: {subject}\nRate every question below.\n\n" + "\n\n".join(lines)
