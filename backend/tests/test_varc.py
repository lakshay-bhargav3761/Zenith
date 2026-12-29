"""VARC without any AI model: the library, the sets made from it, and the optional providers on top of it."""
from __future__ import annotations

import json
import random
import re
from collections import Counter
from statistics import mean

import httpx
import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import PracticeQuestion, PracticeSession, VarcItem, VarcPassage
from app.services import llm, taxonomy, varc_bank, varc_engine
from app.services import varc_text as vt

API = "/api/v1"
VA = list(vt.VA_TYPES.values())
PASSAGES, ITEMS = varc_bank.bundled()


@pytest.fixture(autouse=True)
def no_model():
    llm.set_provider(None)
    yield
    llm.set_provider(None)


def make(c, status=201, **body):
    r = c.post(f"{API}/practice/generate", json={"subject": "VARC", **body})
    assert r.status_code == status, r.text
    return r.json()


def keys(sid):
    with SessionLocal() as db:
        return {q.id: q for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.session_id == sid))}


def finish(c, s, right=None, seconds=30):
    """Answers the first `right` questions correctly (all by default) and the rest wrongly."""
    k = keys(s["id"])
    for i, q in enumerate(s["questions"]):
        ans = k[q["id"]].correct_answer
        if right is not None and i >= right:
            ans = {"A": "B"}.get(ans, "A") if q["qtype"] == "mcq" else ("1234" if len(ans) == 4 else str(int(ans) % 5 + 1))
        assert c.put(f"{API}/practice/sessions/{s['id']}/questions/{q['id']}/response", json={"answer": ans, "time_seconds": seconds}).status_code == 200
    r = c.post(f"{API}/practice/sessions/{s['id']}/submit", json={"elapsed_seconds": seconds * len(s["questions"])})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- the content itself

def test_every_library_entry_passes_the_checks():
    assert vt.check_all(PASSAGES, ITEMS) == {}
    assert Counter((p["area"], p["level"]) for p in PASSAGES) == {(a, lvl): 1 for a in vt.AREAS for lvl in vt.LEVELS}
    assert all({q["type"] for q in p["questions"]} == set(vt.RC_TYPES) for p in PASSAGES)
    assert Counter((i["kind"], i["level"]) for i in ITEMS) == {(k, lvl): 6 for k in vt.VA_TYPES for lvl in vt.LEVELS}


def test_levels_differ_in_the_text_not_only_in_the_label():
    by = {lvl: [vt.score(p["text"], True) for p in PASSAGES if p["level"] == lvl] for lvl in vt.LEVELS}
    assert max(by["easy"]) < min(by["medium"]) and max(by["medium"]) < min(by["hard"])
    for kind in vt.VA_TYPES:
        e, m, h = (mean(vt.score(vt.full_text(i), False) for i in ITEMS if i["kind"] == kind and i["level"] == lvl) for lvl in vt.LEVELS)
        assert e + 2 < m < h + 1 and e + 3 < h, kind
    # Harder answers repeat fewer of the passage's own words.
    match = {lvl: mean(vt.overlap(q["correct"], " ".join(q["evidence"])) for p in PASSAGES if p["level"] == lvl for q in p["questions"]) for lvl in vt.LEVELS}
    assert match["easy"] > match["medium"] > match["hard"]


def test_the_right_option_cannot_be_found_by_its_length():
    qs = [q for p in PASSAGES for q in p["questions"]] + [i for i in ITEMS if i.get("wrong")]
    longest = sum(len(q["correct"]) > max(len(w["text"]) for w in q["wrong"]) for q in qs) / len(qs)
    shortest = sum(len(q["correct"]) < min(len(w["text"]) for w in q["wrong"]) for q in qs) / len(qs)
    assert longest <= 0.35 and shortest <= 0.35


def test_checks_catch_broken_entries():
    import copy

    p = copy.deepcopy(PASSAGES[0])
    p["questions"][0]["evidence"] = ["words that are not there"]
    p["questions"][1]["wrong"][0]["text"] = p["questions"][1]["correct"]
    p["questions"][2]["explanation"] = ""
    found = " | ".join(vt.check_passage(p))
    assert "not in the passage" in found and "options are the same" in found and "explanation is missing" in found
    hard = copy.deepcopy(next(x for x in PASSAGES if x["level"] == "hard"))
    hard["level"] = "easy"
    assert any("labelled easy" in x for x in vt.check_passage(hard))
    j = copy.deepcopy(next(i for i in ITEMS if i["kind"] == "jumble"))
    j["sentences"][1], j["sentences"][2] = j["sentences"][2], j["sentences"][1]
    assert any("linking words" in x for x in vt.check_item(j))
    o = copy.deepcopy(next(i for i in ITEMS if i["kind"] == "odd"))
    o["odd"]["text"] = "Zebras gallop quickly."
    assert any("shares no word" in x for x in vt.check_item(o))
    assert any("nearly the same text" in x for v in vt.check_all([p, {**PASSAGES[0], "slug": "copy"}], []).values() for x in v)


def test_answers_are_right_after_shuffling(user):
    """Rebuilds every verbal question many times and works the answer out again from what the student sees."""
    with SessionLocal() as db:
        lib = varc_engine.load(db)
        rng, letters = random.Random(3), Counter()
        for item in lib.verbal + [i for v in lib.on_passage.values() for i in v]:
            for _ in range(4):
                q, p = varc_engine.build(item, rng), item.payload
                shown = dict(re.findall(r"(?m)^(\d)\. (.+)$", q["stem"]))
                if item.kind == "jumble":
                    assert [shown[d] for d in q["correct_answer"]] == p["sentences"] and q["correct_answer"] != "1234"
                elif item.kind == "odd":
                    assert shown[q["correct_answer"]] == p["odd"]["text"] and len(shown) == 5
                elif item.kind == "place":
                    n = "ABCD".index(q["correct_answer"]) + 1
                    assert vt.full_text(p) in q["explanation"]
                    body = q["stem"].split("**Paragraph:** ")[1].replace(f"**({n}) ____**", p["missing"])
                    assert re.sub(r" \*\*\(\d\) ____\*\*", "", body) == vt.full_text(p)
                else:
                    assert q["options"]["ABCD".index(q["correct_answer"])] == p["correct"]
                    for w in p["wrong"]:
                        assert f"{'ABCD'[q['options'].index(w['text'])]}: {w['why']}" in q["explanation"]
                    letters[q["correct_answer"]] += 1
        assert min(letters.values()) > 0.8 * max(letters.values()), "no letter is the answer more often than others"


def test_loading_again_changes_nothing_and_updates_keep_saved_sessions(user):
    with SessionLocal() as db:
        assert varc_bank.seed(db)["changed"] == 0
    s = make(user, topic_codes=["VARC.VA.SUMMARY"], count=5)
    q = s["questions"][0]
    with SessionLocal() as db:
        row = db.scalar(select(VarcItem).where(VarcItem.slug == keys(s["id"])[q["id"]].meta["bank_id"]))
        row.payload, row.content_hash = {**row.payload, "text": "Changed."}, "x"
        db.commit()
    assert next(x for x in user.get(f"{API}/practice/sessions/{s['id']}").json()["questions"] if x["id"] == q["id"])["stem"] == q["stem"]
    with SessionLocal() as db:
        assert varc_bank.seed(db)["changed"] == 1


# ---------------------------------------------------------------- the twelve things that must work without a key

def test_1_the_generator_is_open(user):
    assert user.get(f"{API}/config/public").json()["llm_enabled"] is False
    o = user.get(f"{API}/practice/varc/options").json()
    assert o["ai"] is False and o["passages"] == {"easy": 9, "medium": 9, "hard": 9} and len(o["areas"]) == 9
    assert {v["code"] for v in o["verbal"]} == set(VA) and all(v["counts"] == {"easy": 6, "medium": 6, "hard": 6} for v in o["verbal"])
    s = make(user, count=24)
    assert len(s["questions"]) == 24 and s["generator"] == "library:varc-v1"
    assert sum(q["group_id"] is not None for q in s["questions"]) == 16 and len(s["groups"]) == 4


@pytest.mark.parametrize("passages,per", [(1, 3), (2, 4), (3, 5), (4, 4), (6, 5)])
def test_2_3_passages_with_several_linked_questions(user, passages, per):
    s = make(user, chapter_code="VARC.RC", rc_passages=passages, questions_per_passage=per, count=passages * per)
    assert len(s["groups"]) == passages and Counter(q["group_id"] for q in s["questions"]) == {g["id"]: per for g in s["groups"]}
    order = [q["group_id"] for q in s["questions"]]
    assert order == sorted(order, key=[g["id"] for g in s["groups"]].index), "questions of one passage stay together"
    for g in s["groups"]:
        qs = [q for q in s["questions"] if q["group_id"] == g["id"]]
        assert g["kind"] == "rc_passage" and len(g["context"].split()) >= 200 and g["data"]["area"] in vt.AREAS.values() and g["data"]["difficulty"]
        assert len({q["topic_code"] for q in qs}) == per and all(len(q["options"]) == 4 and "correct_answer" not in q for q in qs)
        assert {q["difficulty"] for q in qs} == {g["data"]["difficulty"]}


@pytest.mark.parametrize("code,kind", [("VARC.VA.PARAJUMBLE", "sequence"), ("VARC.VA.SUMMARY", "option"), ("VARC.VA.ODDOUT", "sentence"),
                                       ("VARC.VA.PLACEMENT", "option"), ("VARC.VA.COMPLETION", "option")])
def test_4_5_6_each_verbal_type(user, code, kind):
    s = make(user, topic_codes=[code], count=6)
    assert len(s["questions"]) == 6 and not s["groups"]
    assert {q["topic_code"] for q in s["questions"]} == {code} and {q["answer_format"]["type"] for q in s["questions"]} == {kind}
    assert len({q["stem"] for q in s["questions"]}) == 6


@pytest.mark.parametrize("level", ["easy", "medium", "hard", "mixed"])
def test_7_levels(user, level):
    for body in ({"chapter_code": "VARC.RC", "count": 12}, {"chapter_code": "VARC.VA", "count": 10}, {"count": 15}):
        s = make(user, difficulty=level, **body)
        got = Counter(q["difficulty"] for q in s["questions"])
        assert len(s["questions"]) == body["count"]
        assert set(got) == ({level} if level != "mixed" else {"easy", "medium", "hard"}), (body, got)
        for g in s["groups"]:
            lo, hi = vt.PASSAGE_BANDS[g["data"]["difficulty"]]
            assert lo <= vt.score(g["context"], True) < hi


def test_8_9_10_answers_explanations_and_reopening(user):
    s = make(user, topic_codes=["VARC.VA.PARAJUMBLE", "VARC.VA.ODDOUT", "VARC.RC.INFER", "VARC.VA.SUMMARY"], count=12)
    opened = user.get(f"{API}/practice/sessions/{s['id']}").json()
    assert opened["questions"] == s["questions"] and opened["groups"] == s["groups"]
    hidden = {"explanation", "correct_answer", "solution", "meta", "bank_id"}
    assert not any(hidden & set(q) for q in opened["questions"]), "nothing that gives the answer away before submission"
    jumble = next(q for q in s["questions"] if q["topic_code"] == "VARC.VA.PARAJUMBLE")
    key = keys(s["id"])[jumble["id"]].correct_answer
    url = f"{API}/practice/sessions/{s['id']}/questions/{jumble['id']}/response"
    assert user.put(url, json={"answer": "-".join(key)}).json()["answer"] == key
    assert user.put(url, json={"answer": ", ".join(key)}).json()["answer"] == key
    assert user.put(url, json={"answer": key[:3]}).json()["answer"] == key[:3]  # unfinished answers are kept as typed
    done = finish(user, s, right=8)
    assert (done["summary"]["correct"], done["summary"]["incorrect"], done["summary"]["accuracy"]) == (8, 4, round(8 / 12, 4))
    assert all(q["correct_answer"] and len(q["explanation"]) > 120 for q in done["questions"])
    again = user.get(f"{API}/practice/sessions/{s['id']}").json()
    assert again["questions"] == done["questions"] and again["groups"] == done["groups"]
    assert [q["stem"] for q in again["questions"]] == [q["stem"] for q in s["questions"]]
    retry = user.post(f"{API}/practice/sessions/{s['id']}/retry-incorrect").json()
    assert len(retry["questions"]) == 4 and all(q["group_id"] is None or any(g["id"] == q["group_id"] and g["context"] for g in retry["groups"]) for q in retry["questions"])
    similar = user.post(f"{API}/practice/sessions/{s['id']}/similar", json={"count": 5})
    assert similar.status_code == 201 and len(similar.json()["questions"]) == 5


def test_11_results_reach_the_rest_of_the_app(user):
    s = make(user, chapter_code="VARC.RC", rc_passages=2, questions_per_passage=5, count=10)
    finish(user, s, right=6, seconds=60)
    for path in ("/dashboard", "/analytics", "/weak-areas", "/syllabus", "/activity"):
        r = user.get(f"{API}{path}")
        if r.status_code == 404:
            continue
        assert r.status_code == 200 and "VARC" in r.text, path
    text = user.get(f"{API}/dashboard").text
    assert '"VARC"' in text
    sched = [r["topic_code"] for r in user.get(f"{API}/revisions").json()["upcoming"]]
    assert sched and all(c.startswith("VARC.RC.") for c in sched), "topics with mistakes are planned for revision"


@pytest.mark.parametrize("code,n", [("VARC.RC.INFER", 10), ("VARC.RC.TONE", 30), ("VARC.VA.PARAJUMBLE", 15), ("VARC.VA.ODDOUT", 10), ("VARC.VA.COMPLETION", 5)])
def test_12_revision(user, code, n):
    first = make(user, topic_codes=[code], count=6)
    done = finish(user, first, right=0)
    missed = {q["stem"].split("\n")[-1] if ".VA." in code else q["stem"] for q in done["questions"] if q["topic_code"] == code}
    r = user.post(f"{API}/revisions", json={"topic_code": code, "question_count": n, "difficulty": "mixed"})
    assert r.status_code == 201, r.text
    s = user.post(f"{API}/practice/revisions/{r.json()['id']}/start")
    assert s.status_code == 201, s.text
    s = s.json()
    assert len(s["questions"]) == n and s["mode"] == "revision" and s["revision"]["status"] == "pending"
    varc = s["generation_report"]["varc"]
    assert varc["from_mistakes"] >= 1 and missed
    on = [q for q in s["questions"] if q["topic_code"] == code]
    if ".RC." in code:
        assert len(on) == len(s["groups"]) and all(q["group_id"] for q in s["questions"]), "every passage has a question of the revised type"
    else:
        assert len(on) == n
    assert user.post(f"{API}/practice/revisions/{r.json()['id']}/start").json()["id"] == s["id"], "opening it again returns the same set"
    done = finish(user, s)
    assert done["revision"]["completed_here"] and done["revision"]["status"] == "completed"


# ---------------------------------------------------------------- limits are explained

def test_what_the_library_cannot_do_is_explained(user):
    d = make(user, 422, topic_codes=["VARC.VA.PARAJUMBLE"], difficulty="hard", count=10)["detail"]
    assert "6 different Hard Para Jumbles" in d and "Mixed difficulty" in d
    d = make(user, 422, chapter_code="VARC.RC", area="economics", difficulty="hard", rc_passages=2, questions_per_passage=4, count=8)["detail"]
    assert "1 Hard passage on Economics" in d and "1 passage," in d
    assert "make 12 questions, not 10" in make(user, 422, chapter_code="VARC.RC", rc_passages=3, questions_per_passage=4, count=10)["detail"]
    assert "at most 5" in make(user, 422, chapter_code="VARC.RC", rc_passages=1, count=10)["detail"]
    assert "library" in make(user, 422, source="ai", count=5)["detail"]
    assert user.get(f"{API}/practice/sessions").json()["total"] == 0
    r = user.post(f"{API}/revisions", json={"topic_code": "VARC.VA.SUMMARY", "question_count": 20})
    assert r.status_code == 422 and "18 different" in r.json()["detail"] and "15 or fewer" in r.json()["detail"]
    r = user.post(f"{API}/revisions", json={"topic_code": "VARC.VA.SUMMARY", "question_count": 15})
    assert r.status_code == 201
    assert user.patch(f"{API}/revisions/{r.json()['id']}", json={"difficulty": "hard"}).status_code == 422


def test_automatic_revisions_fit_the_library(user):
    user.patch(f"{API}/settings/preferences", json={"revision_default_count": 25})
    finish(user, make(user, topic_codes=["VARC.VA.SUMMARY"], count=3), right=0)
    r = user.get(f"{API}/revisions").json()["upcoming"][0]
    assert r["question_count"] == 15
    assert len(user.post(f"{API}/practice/revisions/{r['id']}/start").json()["questions"]) == 15


def test_new_questions_come_before_seen_ones(user):
    seen: list[str] = []
    for n in range(3):
        s = make(user, topic_codes=["VARC.VA.SUMMARY"], difficulty="easy", count=3)
        seen.append({q.meta["bank_id"] for q in keys(s["id"]).values()})
        assert s["generation_report"]["varc"]["seen_before"] == (3 if n == 2 else 0)
    assert not seen[0] & seen[1] and seen[2] == seen[0], "the ones from longest ago come back first"


def test_adaptive_and_weak_topic_sets_are_always_complete(user):
    finish(user, make(user, topic_codes=["VARC.VA.SUMMARY"], count=6), right=1)
    for body in ({"mode": "adaptive", "count": 30}, {"mode": "adaptive", "count": 5}, {"prefer_weak_topics": True, "count": 11, "rc_passages": 2, "questions_per_passage": 4},
                 {"prefer_weak_topics": True, "count": 25, "difficulty": "hard"}):
        s = make(user, **body)
        assert len(s["questions"]) == body["count"], body
        assert {q["topic_code"] for q in s["questions"] if q["group_id"] is None} <= set(s["topic_codes"])
    assert {q["difficulty"] for q in s["questions"]} == {"hard"} and s["generation_report"]["varc"]["widened"]


def test_subject_area(user):
    s = make(user, chapter_code="VARC.RC", area="philosophy", rc_passages=3, questions_per_passage=3, count=9)
    assert {g["data"]["area"] for g in s["groups"]} == {"Philosophy"}
    r = user.post(f"{API}/practice/generate", json={"subject": "QA", "count": 3, "area": "philosophy"})
    assert r.status_code == 422


# ---------------------------------------------------------------- adding content

ENTRY = """@summary {slug} | economics | easy
A small shop near our school sells pens one by one. A pen from a box of ten is cheaper, but few children have money for a whole box. The owner earns a little more on each pen, and the children get a pen when they need it. Both sides are happy with a price that looks high on paper.
= Selling pens one by one costs children more for each pen but suits both them and the shop.
- Selling pens one by one is unfair, because children pay more than people who buy a box do. ~ The passage says that both sides are happy.
- Children should save their money until they are able to buy a whole box of ten pens at once. ~ The passage gives no such advice.
- The shop near the school earns more money than shops that sell pens only by the box of ten. ~ No other shops are mentioned.
! The passage gives the higher price of a single pen and the reason why the shop and the children both accept it. The summary needs both.
"""


def test_import_checks_everything_first(user):
    url = f"{API}/admin/varc/import"
    body = {"source": "Unit test", "licence": "Written for this test"}
    assert user.post(url, json={**body, "text": ENTRY.format(slug="imp-pens")}).json() == {"passages": 0, "questions_on_passages": 0, "verbal": 1, "stored": False}
    broken = ENTRY.format(slug="imp-bad").replace("- Children should save", "= Children should save")
    assert user.post(url, json={**body, "text": broken}).status_code == 422
    assert user.post(url, json={**body, "text": ENTRY.format(slug="ps-ants")}).status_code == 422, "a bundled entry cannot be replaced"
    assert user.post(url, json={**body, "source": varc_bank.SOURCE, "text": ENTRY.format(slug="imp-pens")}).status_code == 422
    assert user.post(url, json={**body, "text": "no entries here, only a line of words"}).status_code == 422
    try:
        assert user.post(url, json={**body, "dry_run": False, "text": ENTRY.format(slug="imp-pens")}).json()["stored"]
        r = user.post(url, json={**body, "text": ENTRY.format(slug="imp-copy")})
        assert r.status_code == 422 and "nearly the same text as imp-pens" in r.json()["detail"]
        found = user.get(f"{API}/admin/varc", params={"q": "box of ten"}).json()["verbal"]
        assert [x["slug"] for x in found] == ["imp-pens"] and found[0]["licence"] == "Written for this test"
        with SessionLocal() as db:
            varc_bank.seed(db)
            assert db.scalar(select(VarcItem.status).where(VarcItem.slug == "imp-pens")) == "active", "loading the bundled files leaves imports alone"
    finally:
        with SessionLocal() as db:
            db.delete(db.scalar(select(VarcItem).where(VarcItem.slug == "imp-pens")))
            db.commit()
    assert [p["slug"] for p in user.get(f"{API}/admin/varc", params={"q": "Theseus"}).json()["passages"]] == ["rc-ship-planks"]


# ---------------------------------------------------------------- optional AI on top

class Writer:
    """A model that writes usable material: the library's own entries under new names, so the real checks run on them."""

    name = "llm:writer"

    def __init__(self, solve_right=True, fail=False):
        self.solve_right, self.fail, self.calls, self.key = solve_right, fail, 0, {}

    def generate_json(self, system, prompt, schema, max_tokens=16000):
        self.calls += 1
        if self.fail:
            raise llm.LLMUnavailable("The LLM provider rejected the API key.")
        if schema is varc_engine.SOLVE_SCHEMA:
            stems = re.split(r"(?m)^\[\d+\] ", prompt)[1:]
            return {"answers": [{"index": i, "answer": self.key[s.split("\nA. ")[0].strip()] if self.solve_right else "?", "ambiguous": False} for i, s in enumerate(stems)]}
        if "ratings" in schema["properties"]:
            return {"ratings": []}
        rng, groups = random.Random(1), []
        with SessionLocal() as db:
            lib = varc_engine.load(db)
            for n, level, size in re.findall(r"(?m)^(\d+)\. a (\w+) reading passage with exactly (\d)", prompt):
                p = [x for x in lib.passages if x.difficulty == level][int(n) - 1]
                groups.append((int(n), {"title": p.title, "context": p.text, "questions": [varc_engine.build(i, rng) for i in lib.on_passage[p.id][: int(size)]]}))
            for n, level, topic in re.findall(r"(?m)^(\d+)\. one (\w+) question, topic_code (\S+)", prompt):
                i = [x for x in lib.verbal if x.difficulty == level and x.topic_code == topic][int(n) % 6]
                groups.append((int(n), {"title": "", "context": "", "questions": [varc_engine.build(i, rng)]}))
        for _, g in groups:
            for q in g["questions"]:
                q.pop("meta")
                self.key[q["stem"]] = q["correct_answer"]
        return {"groups": [g for _, g in sorted(groups, key=lambda x: x[0])]}


def test_ai_writes_when_asked_and_is_checked(user):
    llm.set_provider(Writer())
    s = make(user, source="ai", chapter_code="VARC.RC", rc_passages=2, questions_per_passage=4, count=8, difficulty="medium")
    v = s["generation_report"]["varc"]
    assert len(s["questions"]) == 8 and v["written_by_ai"] == 8 and s["generator"] == "llm:writer", s["generation_report"]["rejected"]
    assert all(q.validation["status"] == "independently_solved" for q in keys(s["id"]).values())
    j = make(user, source="ai", topic_codes=["VARC.VA.PARAJUMBLE"], count=2, difficulty="hard")
    assert {q["answer_format"]["type"] for q in j["questions"]} == {"sequence"}


def test_ai_answers_that_do_not_hold_up_are_dropped_and_the_library_steps_in(user):
    llm.set_provider(Writer(solve_right=False))
    s = make(user, source="ai", count=9)
    assert len(s["questions"]) == 9 and s["generation_report"]["varc"]["from_library"] == 9 and s["generator"] == "library:varc-v1"
    assert any("second check" in p for x in s["generation_report"]["rejected"] for p in x["problems"])


def test_a_failing_provider_never_blocks_varc(user):
    w = Writer(fail=True)
    llm.set_provider(w)
    s = make(user, source="ai", count=6)
    assert len(s["questions"]) == 6 and "API key" in s["generation_report"]["varc"]["ai_note"]
    w.calls = 0
    s = make(user, count=6)
    assert len(s["questions"]) == 6 and w.calls == 0, "unseen library questions need no model"


def test_ai_adds_what_the_library_does_not_have(user):
    llm.set_provider(Writer())
    finish(user, make(user, topic_codes=["VARC.VA.ODDOUT"], difficulty="easy", count=4, source="library"))
    s = make(user, topic_codes=["VARC.VA.ODDOUT"], difficulty="easy", count=4)
    v = s["generation_report"]["varc"]
    assert len(s["questions"]) == 4 and v["from_library"] >= 2 and v["from_library"] + v["written_by_ai"] == 4


SCHEMA = {"type": "object", "properties": {"a": {"type": "array", "items": {"type": "object", "properties": {}, "additionalProperties": False}}},
          "required": ["a"], "additionalProperties": False}


def test_openai_provider():
    seen = {}

    def handler(r: httpx.Request):
        seen.update(url=str(r.url), auth=r.headers["authorization"], body=json.loads(r.content))
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": '{"a": []}'}}]})

    p = llm.OpenAIProvider("k1", "some-model", "https://api.example.test/v1", httpx.MockTransport(handler))
    assert p.generate_json("sys", "user", SCHEMA) == {"a": []} and p.name == "llm:some-model"
    assert seen["url"] == "https://api.example.test/v1/chat/completions" and seen["auth"] == "Bearer k1"
    assert seen["body"]["response_format"]["json_schema"]["schema"] == SCHEMA


def test_gemini_provider():
    seen = {}

    def handler(r: httpx.Request):
        seen.update(url=str(r.url), key=r.headers["x-goog-api-key"], body=json.loads(r.content))
        return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": '{"a": '}, {"text": "[]}"}]}}]})

    p = llm.GeminiProvider("k2", "some-model", "https://g.example.test/v1beta", httpx.MockTransport(handler))
    assert p.generate_json("sys", "user", SCHEMA) == {"a": []}
    assert seen["url"] == "https://g.example.test/v1beta/models/some-model:generateContent" and seen["key"] == "k2"
    assert "additionalProperties" not in json.dumps(seen["body"]["generationConfig"])


@pytest.mark.parametrize("status,body,words", [
    (401, {}, "rejected the API key"), (400, {}, "error (400)"), (200, {"choices": [{"finish_reason": "length", "message": {"content": "{"}}]}, "cut off"),
    (200, {"choices": [{"finish_reason": "stop", "message": {"refusal": "no", "content": None}}]}, "declined"),
    (200, {"choices": [{"finish_reason": "stop", "message": {"content": "not json"}}]}, "malformed"),
])
def test_provider_errors_are_readable_and_hide_the_key(status, body, words):
    p = llm.OpenAIProvider("secret-key", "m", "https://x.test", httpx.MockTransport(lambda r: httpx.Response(status, json=body)))
    with pytest.raises(llm.LLMUnavailable) as e:
        p.generate_json("s", "p", SCHEMA)
    assert words in str(e.value) and "secret-key" not in str(e.value)


def test_provider_choice(monkeypatch):
    s = llm.settings
    for k, v in {"llm_provider": "auto", "anthropic_api_key": "", "llm_use_cli_profile": False, "openai_api_key": "k", "openai_model": "", "gemini_api_key": "g",
                 "gemini_model": "gm"}.items():
        monkeypatch.setattr(s, k, v)
    assert isinstance(llm._configured(), llm.GeminiProvider), "a key without a model is not used"
    monkeypatch.setattr(s, "openai_model", "om")
    assert isinstance(llm._configured(), llm.OpenAIProvider)
    monkeypatch.setattr(s, "llm_provider", "gemini")
    assert isinstance(llm._configured(), llm.GeminiProvider)
    monkeypatch.setattr(s, "llm_provider", "none")
    assert llm._configured() is None


def test_every_varc_topic_can_be_practised(user):
    for code in [c for c in taxonomy.topics() if c.startswith("VARC.")]:
        assert len(make(user, topic_codes=[code], count=5)["questions"]) == 5, code
    with SessionLocal() as db:
        assert len(list(db.scalars(select(VarcPassage)))) == 27 and db.scalar(select(PracticeSession.id).limit(1))
