"""Concept diversity, duplicate rejection and difficulty enforcement in the AI Practice Generator."""
import itertools
import json
import random
import re
from pathlib import Path

from app.services import concept_templates as ct, dedupe, difficulty, llm

GEN = "/api/v1/practice/generate"


def _questions(user, sid):
    return user.get(f"/api/v1/practice/sessions/{sid}").json()


def test_ten_medium_percentage_questions_are_distinct_concepts(user):
    r = user.post(GEN, json={"subject": "QA", "topic_codes": ["QA.ARITH.PERCENT"], "difficulty": "medium", "count": 10})
    assert r.status_code == 201, r.text
    s = r.json()
    qs = s["questions"]
    assert len(qs) == 10
    plan = s["generation_report"]["plan"]
    assert len({p["concept_id"] for p in plan}) == 10, "every question gets its own concept"
    assert all(q["difficulty"] == "medium" for q in qs)
    # No two questions are the same template with new numbers.
    skels = [dedupe.skeleton(q["stem"]) for q in qs]
    assert len(set(skels)) == 10
    for a, b in itertools.combinations(skels, 2):
        assert dedupe.jaccard(dedupe._shingles(a), dedupe._shingles(b)) < 0.5


def test_too_narrow_request_is_refused_honestly(user):
    r = user.post(GEN, json={"subject": "QA", "topic_codes": ["QA.ARITH.PERCENT"], "difficulty": "hard", "count": 10})
    assert r.status_code == 422
    msg = r.json()["detail"]
    assert "7 genuinely different" in msg and "hard" in msg and "7 or fewer" in msg


def test_mixed_session_has_a_deliberate_spread(user):
    s = user.post(GEN, json={"subject": "QA", "chapter_code": "QA.ARITH", "difficulty": "mixed", "count": 10}).json()
    levels = [q["difficulty"] for q in s["questions"]]
    assert len(levels) == 10 and {"easy", "medium", "hard"} <= set(levels)
    assert len({p["concept_id"] for p in s["generation_report"]["plan"]}) == 10


def test_each_level_is_enforced(user):
    for lvl in ("easy", "medium", "hard"):
        s = user.post(GEN, json={"subject": "QA", "topic_codes": ["QA.ARITH.PERCENT", "QA.ARITH.PLD"], "difficulty": lvl, "count": 5}).json()
        assert all(q["difficulty"] == lvl for q in s["questions"]), lvl


def test_calibration_set_agreement():
    data = json.loads(Path(__file__).with_name("data").joinpath("difficulty_calibration.json").read_text(encoding="utf-8"))
    rows = [(it["label"], difficulty.estimate(it, "QA")["level"]) for it in data["items"]]
    agree = sum(a == b for a, b in rows) / len(rows)
    assert agree >= 0.85, rows
    assert not [r for r in rows if abs(difficulty.RANK[r[0]] - difficulty.RANK[r[1]]) >= 2], "never off by two levels"


def test_direct_formula_question_is_rejected_for_medium():
    q = {"stem": "What is 35% of 640?", "explanation": "Step 1: 35/100 × 640 = 224.", "answer_expression": "35/100*640"}
    ok, rep = difficulty.check(q, "QA", "medium")
    assert not ok and any("direct" in r for r in rep["reasons"])


def test_duplicate_stages():
    a = ct.generate("PCT.SUCCESSIVE", "medium", random.Random(1))
    b = ct.generate("PCT.SUCCESSIVE", "medium", random.Random(9))
    c = ct.generate("PCT.ELECTION", "medium", random.Random(1))
    idx = dedupe.DedupeIndex("QA")
    idx.add(idx.entry(a, "", None, "session"))
    assert idx.check(idx.entry(b, "", None, "session"))[0], "same template with new numbers"
    assert not idx.check(idx.entry(c, "", None, "session"))[0], "different concept"
    same_concept = {**c, "concept_id": a["concept_id"]}
    assert "same concept" in idx.check(idx.entry(same_concept, "", None, "session"))[1]


class FakeQA:
    """First round: one slot gets a copy of another slot's template, another gets a one-step question. Then correct."""
    name = "llm:fake-qa"

    def __init__(self):
        self.calls = 0

    def generate_json(self, system, prompt, schema, max_tokens=16000):
        if schema is difficulty.JUDGE_SCHEMA:
            n = len(re.findall(r"^\[\d+\]", prompt, re.M))
            return {"ratings": [{"index": i, "level": "medium", "reason": "multi-step"} for i in range(n)]}
        self.calls += 1
        slots = re.findall(r"concept_id=([\w.]+) \| topic_code=([\w.]+)", prompt)
        out = []
        for i, (cid, topic) in enumerate(slots):
            level = "medium"
            src = cid if "medium" in ct.TEMPLATES.get(cid, (None, set()))[1] else "PCT.MARKS"
            q = ct.generate(src, level, random.Random(i + 100 * self.calls))
            if self.calls == 1 and i == 1:
                q = ct.generate(slots[0][0] if "medium" in ct.TEMPLATES[slots[0][0]][1] else "PCT.MARKS", level, random.Random(77))
            if self.calls == 1 and i == 2:
                q = {**q, "stem": "What is 40% of 350 rupees in total?", "explanation": "Step 1: 40/100 × 350 = 140.",
                     "answer_expression": "40/100*350", "qtype": "tita", "options": [], "correct_answer": "140"}
            out.append({**q, "topic_code": topic, "concept_id": cid, "tested_skill": "x", "source_chunk_ids": []})
        return {"groups": [{"title": "", "context": "", "questions": out}]}


def test_ai_duplicates_and_easy_questions_are_replaced(user, monkeypatch):
    from app.services import concepts

    keep = [c for c in concepts.CATALOGUE if c.id in {"PCT.SUCCESSIVE", "PCT.REVERSE", "PCT.ELECTION", "PCT.WEIGHTED"}]
    monkeypatch.setattr(concepts, "for_topics", lambda topics: keep)
    fake = FakeQA()
    llm.set_provider(fake)
    try:
        r = user.post(GEN, json={"subject": "QA", "topic_codes": ["QA.ARITH.PERCENT"], "difficulty": "medium", "count": 4})
        assert r.status_code == 201, r.text
        s = r.json()
        assert len(s["questions"]) == 4 and fake.calls == 2
        problems = " ".join(p for x in s["generation_report"]["rejected"] for p in x["problems"])
        assert "same question" in problems or "same structure" in problems
        assert "difficulty" in problems
        assert s["generation_report"]["shortfall"] is None
    finally:
        llm.set_provider(None)


def test_offline_data_set_keeps_its_questions(user):
    """Questions of one set share the table text; that must not make them duplicates of each other."""
    for level in ("easy", "mixed"):
        r = user.post("/api/v1/practice/generate", json={"subject": "DILR", "chapter_code": "DILR.DI", "difficulty": level, "count": 4})
        assert r.status_code == 201, r.text
        s = r.json()
        assert len(s["questions"]) == 4 and len(s["groups"]) == 1 and {q["difficulty"] for q in s["questions"]} == {"easy"}
    r = user.post("/api/v1/practice/generate", json={"subject": "DILR", "chapter_code": "DILR.DI", "difficulty": "hard", "count": 4})
    assert r.status_code == 422 and "Easy" in r.json()["detail"]


def test_number_questions_become_valid_multiple_choice():
    import random

    from app.services import concept_templates, templates
    from app.services.validation import validate_question

    rng, mcq, total = random.Random(5), 0, 0
    for concept in list(concept_templates.TEMPLATES)[:60]:
        for level in ("easy", "medium", "hard"):
            try:
                q = concept_templates.generate(concept, level, rng)
            except concept_templates.Unsupported:
                continue
            m = templates.mixed_format(q, rng)
            total += 1
            if m["qtype"] == "mcq":
                mcq += 1
                assert len(set(m["options"])) == 4
            if q["qtype"] == "tita" and m["qtype"] == "mcq":
                assert m["options"]["ABCD".index(m["correct_answer"])] == q["correct_answer"]
                assert m["answer_expression"] == q["answer_expression"]
            ok, problems, _ = validate_question(m, "QA")
            assert ok, (m["stem"], m["options"], problems)
    assert 0.5 < mcq / total < 0.85
