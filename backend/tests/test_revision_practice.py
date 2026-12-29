"""Revision Planner and its practice sets: exact counts, saved settings, signed answers, and one honest result everywhere."""
import random
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.db import SessionLocal, local_today
from app.models import ActivityEvent, PracticeQuestion, PracticeSession, QuestionAttempt, RevisionHistory, RevisionTask, StudyLog, TopicMastery
from app.services import concept_templates, concepts, more_templates, validation
from tests.test_consistency import API, key, practise, reconcile, solve, uid
from tests.test_journey import wrong

PCT = "QA.ARITH.PERCENT"


def schedule(c, code=PCT, **kw):
    r = c.post(f"{API}/revisions", json={"topic_code": code, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def start(c, r):
    s = c.post(f"{API}/practice/revisions/{r['id']}/start")
    assert s.status_code == 201, s.text
    return s.json()


def submit(c, s, seconds=60):
    r = c.post(f"{API}/practice/sessions/{s['id']}/submit", json={"elapsed_seconds": seconds})
    assert r.status_code == 200, r.text
    return r.json()


def find(c, rid):
    d = c.get(f"{API}/revisions").json()
    return next(x for k in ("overdue", "due_today", "upcoming", "completed") for x in d[k] if x["id"] == rid)


# ---------------------------------------------------------------- number of questions

@pytest.mark.parametrize("n", [5, 10, 15, 20, 25, 30])
def test_exactly_the_chosen_number_is_generated(user, n):
    r = schedule(user, question_count=n)
    assert r["question_count"] == n
    s = start(user, r)
    assert len(s["questions"]) == n == s["question_count"] and s["generation_report"]["shortfall"] is None
    assert len({q["stem"] for q in s["questions"]}) == n, "no question appears twice"
    assert {q["topic_code"] for q in s["questions"]} == {PCT}
    with SessionLocal() as db:
        rows = list(db.scalars(select(PracticeQuestion).where(PracticeQuestion.session_id == s["id"])))
        assert len(rows) == n and all(q.correct_answer and q.explanation and q.meta["answer_format"] and (q.validation["status"] == "verified" or "ratio" in q.stem) for q in rows)


@pytest.mark.parametrize("part", range(3))
def test_every_topic_and_level_gives_a_full_set_or_is_refused_when_scheduling(user, part):
    topics = sorted({c.topic for c in concepts.CATALOGUE if c.topic.startswith("QA")}) + ["DILR.DI.TABLES"]
    for i, code in enumerate(topics[part::3]):
        for level in ("easy", "medium", "hard", "mixed"):
            opt = user.get(f"{API}/revisions/options", params={"topic_code": code, "difficulty": level}).json()
            r = user.post(f"{API}/revisions", json={"topic_code": code, "difficulty": level, "question_count": 30})
            assert (r.status_code == 201) == opt["available"], (code, level, r.text)
            if not opt["available"]:
                assert opt["reason"] == r.json()["detail"] and "Choose" in opt["reason"]
                continue
            s = start(user, r.json())
            assert len({(q["stem"], q["group_id"]) for q in s["questions"]}) == 30, (code, level)
            if level != "mixed":
                assert {q["difficulty"] for q in s["questions"]} == {level}, (code, level)
            assert user.delete(f"{API}/revisions/{r.json()['id']}").status_code == 200


def test_automatic_and_old_revisions_use_the_default_from_settings(user):
    assert user.get(f"{API}/auth/me").json()["preferences"]["revision_default_count"] == 10
    assert user.patch(f"{API}/settings/preferences", json={"revision_default_count": 15}).status_code == 200
    practise(user, [PCT], count=3)
    r = user.get(f"{API}/revisions").json()["upcoming"][0]
    assert r["origin"] == "practice" and r["question_count"] == 15
    with SessionLocal() as db:  # a revision from before the setting existed
        db.get(RevisionTask, r["id"]).question_count = None
        db.commit()
    assert find(user, r["id"])["question_count"] == 15 and len(start(user, r)["questions"]) == 15


def test_invalid_settings_are_refused(user):
    for bad in ({"question_count": 1}, {"question_count": 7}, {"question_count": 35}, {"difficulty": "brutal"}, {"time_limit_minutes": 1}, {"priority": "x"}):
        assert user.post(f"{API}/revisions", json={"topic_code": PCT, **bad}).status_code == 422, bad


def test_a_set_that_cannot_be_made_is_explained_and_nothing_is_saved(user, monkeypatch):
    r = schedule(user, "DILR.LR.ARRANGE")
    s = user.post(f"{API}/practice/revisions/{r['id']}/start")
    assert s.status_code == 503 and "AI model" in s.json()["detail"]
    # Too few verified questions: an error with the real number, never a shorter set.
    monkeypatch.setattr(concepts, "patterns", lambda topics, d, offline: [(concepts.BY_ID["PROB.ATLEAST"], "easy")])
    p = schedule(user, "QA.MODERN.PROB", question_count=10)
    s = user.post(f"{API}/practice/revisions/{p['id']}/start")
    assert s.status_code == 422 and "Only 3 of the 10" in s.json()["detail"]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).where(PracticeSession.user_id == uid(user))) == 0


# ---------------------------------------------------------------- question quality

def test_variety_levels_and_earlier_mistakes(user):
    done = practise(user, [PCT], count=4, right=1)
    missed = {q["stem"] for q in done["questions"] if q["outcome"] == "incorrect"}
    r = user.get(f"{API}/revisions").json()["upcoming"][0]
    user.patch(f"{API}/revisions/{r['id']}", json={"question_count": 20})
    s = start(user, r)
    assert missed <= {q["stem"] for q in s["questions"]}, "questions still wrong come back"
    comp = s["generation_report"]["composition"]
    assert comp == {"total": 20, "from_mistakes": 3, "types": 20, "repeats": 0}, "20 different question types, none repeated"
    levels = [q["difficulty"] for q in s["questions"]]
    assert levels == sorted(levels, key=["easy", "medium", "hard"].index) and all(4 <= levels.count(x) <= 10 for x in ("easy", "medium", "hard"))
    assert {q["qtype"] for q in s["questions"]} == {"mcq", "tita"}
    # A question answered correctly the last time is no longer a mistake to repeat.
    solve(user, s, right=20)
    submit(user, s)
    nxt = user.get(f"{API}/revisions").json()["upcoming"][0]
    again = start(user, nxt)
    assert again["generation_report"]["composition"]["from_mistakes"] == 0
    assert not {q["stem"] for q in again["questions"]} & {q["stem"] for q in s["questions"]}, "a new revision brings new questions"


def test_repeats_are_spread_out_and_reported(user):
    s = start(user, schedule(user, "QA.GEOM.TRIG", question_count=15))
    comp = s["generation_report"]["composition"]
    kinds = user.get(f"{API}/revisions/options", params={"topic_code": "QA.GEOM.TRIG"}).json()["types"]
    assert comp["types"] == kinds and comp["repeats"] == 15 - kinds
    with SessionLocal() as db:
        used = [q.meta["concept_id"] + q.difficulty for q in db.scalars(select(PracticeQuestion).where(PracticeQuestion.session_id == s["id"]))]
    counts = [used.count(k) for k in set(used)]
    assert max(counts) - min(counts) <= 3, counts


@pytest.mark.parametrize("cid,level", sorted((cid, lvl) for cid, fns in more_templates.TEMPLATES.items() for lvl in fns))
def test_new_question_types_agree_with_sympy(cid, level):
    for seed in range(25):
        q = concept_templates.generate(cid, level, random.Random(seed))
        ok, problems, rep = validation.validate_question(q, "QA", [concepts.BY_ID[cid].topic])
        assert ok and rep["status"] == "verified", (problems, q["stem"])


# ---------------------------------------------------------------- answers

@pytest.mark.parametrize("given,answer", [
    ("-10", "-10"), ("\u221210", "-10"), ("\u201310", "-10"), (" - 10 ", "-10"), ("-10.0", "-10"), ("-10.", "-10"), ("-10%", "-10"), ("-20/2", "-10"), ("10/-1", "-10"),
    ("+10", "10"), ("007", "7"), ("12.50", "12.5"), (".5", "1/2"), ("0.5", "1/2"), ("2/4", "0.5"), ("-1/2", "-0.5"), ("1 1/2", "1.5"), ("-2 1/2", "-2.5"),
    ("\u00bd", "0.5"), ("100/3", "33.33"), ("33.33", "100/3"), ("2.33", "7/3"), ("1,20,000", "120000"), ("1 200", "1200"), ("\u20b91,250", "1250"), ("3*4-2", "10"),
    ("2^5", "32"), ("sqrt(16)", "4"), ("-(5+5)", "-10")])
def test_equal_answers_are_accepted(given, answer):
    assert validation.answers_match(given, answer, "tita")


@pytest.mark.parametrize("given,answer", [
    ("10", "-10"), ("+10", "-10"), ("-10", "10"), ("\u221210", "10"), ("-35", "35"), ("1/2", "-1/2"), ("9.99", "10"), ("10.004", "10"), ("2.3", "7/3"), ("0.001", "0"),
    ("1 5", "15"), ("12,5", "12.5"), ("-", "-10"), ("", "0"), ("1/0", "0"), ("abc", "-10"), ("9**9**9**9", "1"), ("9^999999", "1")])
def test_different_answers_are_rejected(given, answer):
    assert not validation.answers_match(given, answer, "tita")


def _signed_question(c):
    """The reported question, stored in a real revision set."""
    s = start(c, schedule(c, question_count=5))
    q = s["questions"][0]
    with SessionLocal() as db:
        row = db.get(PracticeQuestion, q["id"])
        row.stem = ("The price of an article is first increased by 50% and then decreased by 40%. What is the net percentage change in its price? "
                    "(Enter a negative number for a decrease.)")
        row.qtype, row.options, row.correct_answer = "tita", [], "-10"
        row.explanation = "1.5 × 0.6 = 0.9, a decrease of 10%."
        db.commit()
    return s, q


@pytest.mark.parametrize("typed,outcome,slip", [("-10", "correct", False), ("\u221210", "correct", False), ("-10.0", "correct", False), ("10", "incorrect", True), ("-12", "incorrect", False)])
def test_the_sign_is_part_of_the_answer_end_to_end(user, typed, outcome, slip):
    s, q = _signed_question(user)
    url = f"{API}/practice/sessions/{s['id']}/questions/{q['id']}/response"
    assert user.put(url, json={"answer": typed, "time_seconds": 5}).json()["answer"] == typed, "stored as typed"
    shown = next(x for x in user.get(f"{API}/practice/sessions/{s['id']}").json()["questions"] if x["id"] == q["id"])
    assert shown["answer_format"]["type"] == "signed_number" and "positive number for an increase" in shown["stem"] and "correct_answer" not in shown
    r = next(x for x in submit(user, s)["questions"] if x["id"] == q["id"])
    assert (r["outcome"], r["sign_slip"]) == (outcome, slip)
    assert r["correct_answer"] == "-10" and "decrease of 10%" in r["explanation"]


def test_a_signed_question_never_hints_at_its_own_sign():
    for cid, levels in concept_templates.TEMPLATES.items():
        for level in levels[1]:
            stem = concept_templates.generate(cid, level, random.Random(3))["stem"]
            assert "(Enter a negative number for a" not in stem, cid


# ---------------------------------------------------------------- settings are saved and reused

def test_settings_are_saved_used_and_inherited(user):
    due = str(local_today() + timedelta(days=3))
    r = schedule(user, question_count=5, difficulty="medium", time_limit_minutes=20, priority="high", due_date=due, notes="watch the base")
    got = find(user, r["id"])
    assert {k: got[k] for k in ("question_count", "difficulty", "time_limit_minutes", "priority", "due_date", "notes")} == {
        "question_count": 5, "difficulty": "medium", "time_limit_minutes": 20, "priority": "high", "due_date": due, "notes": "watch the base"}
    s = start(user, r)
    assert s["timer_seconds"] == 1200 and s["difficulty"] == "medium" and {q["difficulty"] for q in s["questions"]} == {"medium"}
    assert start(user, r)["id"] == s["id"], "opening it again returns the same set"
    solve(user, s, right=5)
    submit(user, s)
    nxt = next(x for x in user.get(f"{API}/revisions").json()["upcoming"] if x["series_id"] == r["series_id"])
    assert (nxt["question_count"], nxt["difficulty"], nxt["time_limit_minutes"], nxt["priority"]) == (5, "medium", 20, "high")


def test_changed_settings_replace_an_untouched_set_but_never_answers(user):
    r = schedule(user, question_count=5)
    s = start(user, r)
    assert user.patch(f"{API}/revisions/{r['id']}", json={"question_count": 10}).status_code == 200
    new = start(user, r)
    assert len(new["questions"]) == 10 and user.get(f"{API}/practice/sessions/{s['id']}").status_code == 404
    solve(user, new, right=1, skip=9)
    blocked = user.patch(f"{API}/revisions/{r['id']}", json={"question_count": 20})
    assert blocked.status_code == 409 and "already started" in blocked.json()["detail"]
    assert user.patch(f"{API}/revisions/{r['id']}", json={"priority": "low", "due_date": str(local_today())}).status_code == 200
    again = start(user, r)
    assert again["id"] == new["id"] and sum(bool(q["response"]["answer"]) for q in again["questions"]) == 1
    # Scheduling the same topic again updates the open revision instead of adding a second one.
    assert schedule(user, priority="high")["id"] == r["id"]


def test_weak_topics_are_scheduled_with_the_chosen_settings(user):
    for _ in range(3):
        practise(user, [PCT], count=3)
    r = user.get(f"{API}/revisions").json()["upcoming"][0]
    user.delete(f"{API}/revisions/{r['id']}")
    due = str(local_today() + timedelta(days=2))
    assert user.post(f"{API}/revisions/from-recommendations", json={"topic_codes": []}).json() == []
    out = user.post(f"{API}/revisions/from-recommendations", json={"topic_codes": [PCT], "question_count": 15, "difficulty": "hard", "due_date": due}).json()
    assert len(out) == 1 and (out[0]["question_count"], out[0]["difficulty"], out[0]["due_date"], out[0]["priority"]) == (15, "hard", due, "high")
    assert len(start(user, out[0])["questions"]) == 15
    assert user.post(f"{API}/revisions/from-recommendations", json={"question_count": 5}).json() == []


# ---------------------------------------------------------------- results reach every page, once

def test_completion_updates_everything_once(user):
    practise(user, [PCT], count=4, right=1)
    r = user.get(f"{API}/revisions").json()["upcoming"][0]
    before = reconcile(user)
    s = start(user, r)
    solve(user, s, right=8, skip=1)
    res = submit(user, s, 300)
    assert (res["summary"]["correct"], res["summary"]["incorrect"], res["summary"]["unattempted"]) == (8, 1, 1)
    link = res["revision"]
    assert link["status"] == "completed" and link["completed_here"] and link["rating"] == 3 and link["next_due_date"]
    for _ in range(2):  # submitted again, reopened, completed again: nothing is counted twice
        assert submit(user, s, 900)["summary"] == res["summary"]
        assert user.get(f"{API}/practice/sessions/{s['id']}").json()["summary"] == res["summary"]
        assert user.post(f"{API}/revisions/{r['id']}/complete", json={"rating": 4}).status_code == 409
        assert user.post(f"{API}/practice/revisions/{r['id']}/start").status_code == 409
    want = {"total": 10, "attempted": 9, "correct": 8, "incorrect": 1, "unattempted": 1, "accuracy": round(8 / 9, 4), "time_seconds": 300}
    done = find(user, r["id"])
    assert done["status"] == "completed" and done["result"] == want and done["session_id"] == s["id"] and done["question_count"] == 10
    dash = reconcile(user)
    assert dash["totals"]["attempted"] == before["totals"]["attempted"] + 9 and dash["totals"]["study_seconds"] == before["totals"]["study_seconds"] + 300
    assert len(dash["revisions"]["upcoming"]) == 1 and dash["revisions"]["upcoming"][0]["id"] != r["id"]
    h = user.get(f"{API}/revisions/history").json()
    assert len(h) == 1 and h[0]["result"] == want and h[0]["accuracy_before"] == 0.25, "'before' leaves out the revision's own answers"
    eff = user.get(f"{API}/analytics").json()["revision_effectiveness"]
    assert eff["revisions_completed"] == 1 and eff["pairs"][0]["before"] == 0.25 and eff["pairs"][0]["after"] == round(8 / 9, 3)
    acts = user.get(f"{API}/activity", params={"type": "revision"}).json()["items"]
    assert sorted(a["type"] for a in acts) == ["revision_completed", "revision_scheduled"]
    with SessionLocal() as db:
        u = uid(user)
        assert db.scalar(select(func.count()).where(QuestionAttempt.practice_session_id == s["id"])) == 10
        assert db.scalar(select(func.count()).where(StudyLog.user_id == u, StudyLog.ref_id.contains(s["id"]))) == 1
        assert db.scalar(select(func.count()).where(RevisionTask.user_id == u, RevisionTask.status == "pending")) == 1


def test_mastery_comes_only_from_answers(user):
    done = practise(user, [PCT], count=4)
    assert done["summary"]["correct"] == 0
    r = user.get(f"{API}/revisions").json()["upcoming"][0]

    def known():
        with SessionLocal() as db:
            m = db.scalar(select(TopicMastery).where(TopicMastery.user_id == uid(user), TopicMastery.topic_code == PCT))
            return m.p_known, m.attempts, m.correct
    was = known()
    seconds = user.get(f"{API}/dashboard").json()["totals"]["study_seconds"]
    assert user.post(f"{API}/revisions/{r['id']}/complete", json={"rating": 4}).status_code == 200
    assert known() == was, "rating yourself 'Easy' proves nothing"
    assert user.get(f"{API}/dashboard").json()["totals"]["study_seconds"] == seconds, "no study time is made up"
    assert find(user, r["id"])["result"] is None


def test_a_blank_set_completes_nothing(user):
    r = schedule(user, question_count=5)
    s = start(user, r)
    assert submit(user, s)["revision"]["status"] == "pending"
    assert find(user, r["id"])["status"] == "pending" and user.get(f"{API}/revisions/history").json() == []
    new = start(user, r)
    assert new["id"] != s["id"] and len(new["questions"]) == 5


def test_simultaneous_starts_and_submits_make_one_of_each(user):
    r = schedule(user, question_count=5)
    with ThreadPoolExecutor(4) as ex:
        ids = {x.json()["id"] for x in ex.map(lambda _: user.post(f"{API}/practice/revisions/{r['id']}/start"), range(4))}
    assert len(ids) == 1
    s = start(user, r)
    solve(user, s, right=4)
    with ThreadPoolExecutor(4) as ex:
        assert {x.status_code for x in ex.map(lambda _: user.post(f"{API}/practice/sessions/{s['id']}/submit", json={"elapsed_seconds": 50}), range(4))} == {200}
    with SessionLocal() as db:
        u = uid(user)
        assert db.scalar(select(func.count()).where(PracticeSession.user_id == u)) == 1
        assert db.scalar(select(func.count()).where(RevisionHistory.user_id == u)) == 1
        assert db.scalar(select(func.count()).where(RevisionTask.user_id == u)) == 2
        assert db.scalar(select(func.count()).where(ActivityEvent.user_id == u, ActivityEvent.type == "revision_completed")) == 1


def test_the_daily_plan_uses_the_saved_number(user):
    schedule(user, question_count=20, time_limit_minutes=45, due_date=str(local_today()))
    tip = next(x for x in user.post(f"{API}/daily-plan/recommendations").json()["suggestions"] if x["kind"] == "revision")
    assert (tip["question_target"], tip["planned_minutes"]) == (20, 45)


def test_migration_matches_the_models():
    text = "".join(p.read_text(encoding="utf-8") for p in (Path(__file__).parents[1] / "migrations" / "versions").glob("*.py"))
    for col in ("question_count", "difficulty", "time_limit_minutes", "priority", "session_id", "result", "revision_default_count"):
        assert f'"{col}"' in text, col


_ = wrong
