"""Every offline question type: exact answers, honest difficulty, real variety; and full-size sets in every QA chapter."""
import random

import pytest

from app.services import cat_templates, concept_templates as ct, concepts, dedupe, difficulty, validation

ALL = sorted((cid, lvl) for cid, (_, levels) in ct.TEMPLATES.items() for lvl in levels)


@pytest.mark.parametrize("cid,level", ALL)
def test_template(cid, level):
    seen = set()
    for seed in range(12):
        q = ct.generate(cid, level, random.Random(seed))
        seen.add(q["stem"])
        ok, problems, report = validation.validate_question(q, "QA")
        assert ok, (problems, q["stem"])
        # "a : b" answers have no single numeric value, so only those may be checked by structure alone.
        assert report["status"] == "verified" or "ratio" in q["stem"], q["stem"]
        assert q["topic_code"] == concepts.BY_ID[cid].topic
        ok, rep = difficulty.check(q, "QA", level)
        assert ok, (rep["reasons"], q["stem"])
    assert len(seen) >= (4 if level in cat_templates.TEMPLATES.get(cid, {}) else 3)


def test_every_qa_subtopic_has_medium_questions_offline():
    from app.services import taxonomy

    for ch in taxonomy.chapters("QA"):
        for st in ch["subtopics"]:
            assert any("medium" in c.template_levels for c in concepts.for_topics([st["code"]])), st["code"]


@pytest.mark.parametrize("chapter,count", [("QA.ARITH", 15), ("QA.ALG", 12), ("QA.GEOM", 9), ("QA.NUM", 8), ("QA.MODERN", 5)])
def test_full_medium_set_has_no_repeats(user, chapter, count):
    r = user.post("/api/v1/practice/generate", json={"subject": "QA", "chapter_code": chapter, "difficulty": "medium", "count": count})
    assert r.status_code == 201, r.text
    s = r.json()
    assert len(s["questions"]) == count, s["generation_report"]["shortfall"]
    assert {q["difficulty"] for q in s["questions"]} == {"medium"}
    assert len({p["concept_id"] for p in s["generation_report"]["plan"]}) == count
    assert len({dedupe.skeleton(q["stem"]) for q in s["questions"]}) == count
