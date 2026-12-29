"""End-to-end journey: upload → process → generate → attempt → weak areas → revision → analytics → activity."""
from datetime import date, timedelta

from app.db import SessionLocal
from app.services import llm
from app.services.processing import process_resource
from app.services.pyq_import import import_paper
from tests.test_resources import NOTES, upload


def answer_all(c, sess, correct_ids=()):
    for q in sess["questions"]:
        ans = "A" if q["qtype"] == "mcq" else "0"
        r = c.put(f"/api/v1/practice/sessions/{sess['id']}/questions/{q['id']}/response", json={"answer": ans, "time_seconds": 45})
        assert r.status_code == 200, r.text


def test_practice_generation_attempts_and_downstream(user):
    res = upload(user, "notes.txt", NOTES.encode())
    process_resource(res["id"], 0)

    r = user.post("/api/v1/practice/generate", json={"subject": "QA", "topic_codes": ["QA.ARITH.PERCENT", "QA.ARITH.PLD"], "difficulty": "medium",
                                                     "count": 6, "mode": "custom", "timer_minutes": 15, "resource_ids": [res["id"]]})
    assert r.status_code == 201, r.text
    sess = r.json()
    assert len(sess["questions"]) == 6 and sess["generator"] == "template:concepts-v2"
    assert sess["retrieval"]["chunks"], "retrieval should find the uploaded notes"
    assert all("correct_answer" not in q for q in sess["questions"]), "solutions must be hidden before submission"
    assert {q["topic_code"] for q in sess["questions"]} <= {"QA.ARITH.PERCENT", "QA.ARITH.PLD"}

    # Mark for review, bookmark, clear answer.
    q0 = sess["questions"][0]
    assert user.put(f"/api/v1/practice/sessions/{sess['id']}/questions/{q0['id']}/response", json={"marked_for_review": True}).json()["marked_for_review"]
    assert user.post("/api/v1/practice/bookmarks", json={"kind": "practice", "question_id": q0["id"], "bookmarked": True}).status_code == 200
    answer_all(user, sess)
    assert user.put(f"/api/v1/practice/sessions/{sess['id']}/questions/{q0['id']}/response", json={"clear": True}).json()["answer"] is None

    done = user.post(f"/api/v1/practice/sessions/{sess['id']}/submit", json={"elapsed_seconds": 400}).json()
    s = done["summary"]
    assert s["total"] == 6 and s["unattempted"] == 1 and s["correct"] + s["incorrect"] == 5
    assert all("correct_answer" in q and q["explanation"] for q in done["questions"])
    # Submitting twice does not duplicate attempts.
    user.post(f"/api/v1/practice/sessions/{sess['id']}/submit")
    hist = user.get("/api/v1/activity/attempts", params={"source": "practice"}).json()
    assert hist["total"] == 6

    # Reopening returns the identical stored session (never regenerated).
    again = user.get(f"/api/v1/practice/sessions/{sess['id']}").json()
    assert [q["stem"] for q in again["questions"]] == [q["stem"] for q in done["questions"]]

    if s["incorrect"] or s["unattempted"]:
        retry = user.post(f"/api/v1/practice/sessions/{sess['id']}/retry-incorrect").json()
        assert retry["mode"] == "retry" and len(retry["questions"]) == s["incorrect"] + s["unattempted"]
        assert {q["stem"] for q in retry["questions"]} <= {q["stem"] for q in done["questions"]}
    similar = user.post(f"/api/v1/practice/sessions/{sess['id']}/similar", json={"question_id": q0["id"], "count": 3})
    assert similar.status_code == 201 and all(q["topic_code"] == q0["topic_code"] for q in similar.json()["questions"])

    # Revisions were auto-scheduled for topics with mistakes.
    revs = user.get("/api/v1/revisions").json()
    if s["incorrect"]:
        assert revs["upcoming"] or revs["due_today"]

    an = user.get("/api/v1/analytics").json()
    assert an["totals"]["total"] == 6 and an["totals"]["study_seconds"] >= 400
    assert "readiness" not in an
    csv = user.get("/api/v1/analytics/export", params={"format": "csv"})
    assert csv.status_code == 200 and b"Subject" in csv.content
    from app.db import local_now
    assert f"{local_now():%Y%m%d}" in csv.headers["content-disposition"]  # the student's date, not UTC
    pdf = user.get("/api/v1/analytics/export", params={"format": "pdf"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    act = user.get("/api/v1/activity", params={"type": "practice"}).json()
    assert any(e["ref_id"] == sess["id"] for e in act["items"])
    dash = user.get("/api/v1/dashboard").json()
    assert dash["totals"]["total"] >= 6


def wrong(q):
    """An answer that is certainly incorrect (students are never sent the key, so it is read from the database)."""
    if q["qtype"] != "mcq":
        return "999999"
    from app.db import SessionLocal
    from app.models import PracticeQuestion

    with SessionLocal() as db:
        return "B" if db.get(PracticeQuestion, q["id"]).correct_answer == "A" else "A"


def test_weak_area_needs_evidence_and_revision_completion(user):
    def run(n_correct, n):
        sess = user.post("/api/v1/practice/generate", json={"subject": "QA", "topic_codes": ["QA.ALG.QUAD"], "difficulty": "easy", "count": n}).json()
        for i, q in enumerate(sess["questions"]):
            user.put(f"/api/v1/practice/sessions/{sess['id']}/questions/{q['id']}/response", json={
                "answer": wrong(q), "time_seconds": 30})
        return user.post(f"/api/v1/practice/sessions/{sess['id']}/submit").json()

    run(0, 1)
    wa = user.get("/api/v1/weak-areas").json()
    assert not wa["weak"], "one mistake must not make a topic weak"
    # Offline, Quadratic Equations has one distinct question pattern, so each session holds one question.
    for _ in range(6):
        run(0, 1)
    wa = user.get("/api/v1/weak-areas").json()
    weak = [w for w in wa["weak"] if w["topic_code"] == "QA.ALG.QUAD"]
    assert weak and weak[0]["reasons"] and weak[0]["attempts"] >= 7
    detail = user.get("/api/v1/weak-areas/QA.ALG.QUAD").json()
    assert detail["incorrect"] and detail["mastery"]["p_known"] < 0.2

    revs = user.get("/api/v1/revisions").json()
    task = (revs["due_today"] + revs["upcoming"] + revs["overdue"])[0]
    r = user.post(f"/api/v1/revisions/{task['id']}/complete", json={"rating": 3}).json()
    assert r["completed"]["status"] == "completed" and r["next"]["due_date"] > str(date.today())
    assert user.post(f"/api/v1/revisions/{task['id']}/complete", json={"rating": 3}).status_code == 409
    an = user.get("/api/v1/analytics").json()
    assert an["revision_effectiveness"]["revisions_completed"] == 1
    syl = user.get("/api/v1/syllabus").json()
    assert syl["counts"].get("needs_revision", 0) + syl["counts"].get("in_progress", 0) + syl["counts"].get("practised", 0) >= 1

    # Daily plan recommendations require approval before they become tasks.
    rec = user.post("/api/v1/daily-plan/recommendations").json()
    assert rec["suggestions"] and not user.get("/api/v1/daily-plan").json()["tasks"]
    created = user.post("/api/v1/daily-plan/recommendations/approve", json={"date": str(date.today()), "suggestions": rec["suggestions"][:2]}).json()
    assert len(created) == 2 and all(t["origin"] == "ai" for t in created)
    t = created[0]
    user.patch(f"/api/v1/daily-plan/tasks/{t['id']}", json={"status": "completed"})
    plan = user.get("/api/v1/daily-plan").json()
    assert plan["progress"]["completed"] == 1
    moved = user.patch(f"/api/v1/daily-plan/tasks/{created[1]['id']}", json={"due_date": str(date.today() + timedelta(days=1))}).json()
    assert moved["due_date"] == str(date.today() + timedelta(days=1))


def test_varc_works_without_llm(user):
    r = user.post("/api/v1/practice/generate", json={"subject": "VARC", "count": 4})
    assert r.status_code == 201 and len(r.json()["questions"]) == 4 and r.json()["generator"] == "library:varc-v1"


class FakeLLM:
    name = "llm:fake"

    def generate_json(self, system, prompt, schema, max_tokens=16000):
        good = {"topic_code": "VARC.RC.INFER", "difficulty": "medium", "qtype": "mcq", "stem": "Which of the following can be inferred from the passage?",
                "options": ["Cities shape habits", "Rivers are dry", "Trains are slow", "None of these"], "correct_answer": "A",
                "explanation": "The second paragraph links urban design to daily habits, supporting option A.", "formulas": [],
                "answer_expression": "", "source_chunk_ids": []}
        bad = {**good, "stem": "Bad question with only two options listed here", "options": ["x", "y"]}
        off = {**good, "topic_code": "QA.ARITH.PERCENT", "stem": "A quantitative question that does not belong in VARC"}
        return {"groups": [{"title": "Urban habits", "context": "Passage text " * 60, "questions": [good, bad, off]}]}


def test_llm_output_is_validated(user):
    llm.set_provider(FakeLLM())
    try:
        r = user.post("/api/v1/practice/generate", json={"subject": "VARC", "count": 3, "source": "ai"})
        assert r.status_code == 201, r.text
        s = r.json()  # nothing the model wrote was good enough, so the set comes from the library
        assert s["generator"] == "library:varc-v1" and len(s["questions"]) == 3 and s["groups"][0]["kind"] == "rc_passage"
        assert not any("Cities shape habits" in q["options"] for q in s["questions"])
        assert len(s["generation_report"]["rejected"]) >= 2
    finally:
        llm.set_provider(None)


PAPER = {
    "year": 2024, "source_note": "Test fixture",
    "slots": [{
        "slot_number": 1, "label": "Slot 1", "verification": "verified", "is_complete": False, "source": "unit-test fixture",
        "license_note": "test only", "answer_key_source": "fixture",
        "sections": [
            {"subject": "QA", "questions": [
                {"number": 1, "topic_code": "QA.ARITH.PERCENT", "qtype": "tita", "stem": "Test question one about percentages?", "correct_answer": "25",
                 "solution": "Because."},
                {"number": 2, "topic_code": "QA.ALG.QUAD", "qtype": "mcq", "stem": "Test question two about quadratics?", "options": ["1", "2", "3", "4"],
                 "correct_answer": "B", "solution": "Because."}]},
            {"subject": "DILR", "groups": [{"key": "s1", "kind": "dilr_set", "title": "Set 1", "context": "A shared table for the set goes here."}],
             "questions": [{"number": 1, "topic_code": "DILR.DI.TABLES", "qtype": "tita", "stem": "From the table, how many?", "correct_answer": "3", "group": "s1"}]},
        ]}],
}


def test_pyq_bank(user):
    with SessionLocal() as db:
        stats = import_paper(db, PAPER, replace=True)
    assert stats == {"year": 2024, "slots": 1, "questions": 3}
    years = user.get("/api/v1/pyq/years").json()
    y = [y for y in years if y["year"] == 2024][0]
    slot = y["slots"][0]
    assert slot["subjects"] == {"DILR": 1, "QA": 2} and slot["is_complete"] is False
    qs = user.get("/api/v1/pyq/questions", params={"slot_id": slot["id"]}).json()
    assert [q["subject"] for q in qs["items"]] == ["DILR", "QA", "QA"]  # VARC → DILR → QA, original order
    assert qs["groups"] and all("correct_answer" not in q for q in qs["items"])
    q = [q for q in qs["items"] if q["subject"] == "QA" and q["qtype"] == "mcq"][0]
    r = user.post(f"/api/v1/pyq/questions/{q['id']}/attempt", json={"answer": "c", "time_seconds": 70, "client_attempt_id": "attempt-0001"}).json()
    assert r["outcome"] == "incorrect" and r["question"]["correct_answer"] == "B"
    dup = user.post(f"/api/v1/pyq/questions/{q['id']}/attempt", json={"answer": "c", "time_seconds": 70, "client_attempt_id": "attempt-0001"}).json()
    assert len(dup["question"]["attempts"]) == 1  # idempotent retry
    user.post(f"/api/v1/pyq/questions/{q['id']}/attempt", json={"answer": "B", "time_seconds": 40, "client_attempt_id": "attempt-0002"})
    assert user.put(f"/api/v1/pyq/questions/{q['id']}/mark", json={"marked_for_review": True}).json()["marked_for_review"]
    assert user.post("/api/v1/practice/bookmarks", json={"kind": "pyq", "question_id": q["id"], "bookmarked": True}).status_code == 200
    bm = user.get("/api/v1/pyq/questions", params={"status": "bookmarked"}).json()
    assert [x["id"] for x in bm["items"]] == [q["id"]]
    an = user.get("/api/v1/analytics").json()
    assert an["pyq"] and an["pyq"][0]["year"] == 2024 and an["pyq"][0]["correct"] == 1
    assert any(e["type"] == "pyq_attempt" for e in user.get("/api/v1/activity", params={"type": "pyq"}).json()["items"])


def test_weak_areas_update_by_themselves(user):
    s = user.post("/api/v1/practice/generate", json={"subject": "QA", "topic_codes": ["QA.ARITH.PERCENT"], "chapter_code": "QA.ARITH", "difficulty": "easy", "count": 6}).json()
    for q in s["questions"]:
        user.put(f"/api/v1/practice/sessions/{s['id']}/questions/{q['id']}/response", json={"answer": wrong(q), "time_seconds": 30})
    assert user.post(f"/api/v1/practice/sessions/{s['id']}/submit", json={"elapsed_seconds": 180}).status_code == 200
    w = user.get("/api/v1/weak-areas").json()
    first = {c["topic_code"]: c["updated_at"] for c in w["weak"] + w["watch"] + w["strong"]}
    assert first
    assert {c["topic_code"]: c["updated_at"] for k in ("weak", "watch", "strong") for c in user.get("/api/v1/weak-areas").json()[k]} == first, "no needless recomputing"
    code = next(iter(first))
    r = user.post("/api/v1/revisions", json={"topic_code": code}).json()
    assert user.post(f"/api/v1/revisions/{r['id']}/complete", json={"rating": 3}).status_code == 200
    after = {c["topic_code"]: c["updated_at"] for k in ("weak", "watch", "strong") for c in user.get("/api/v1/weak-areas").json()[k]}
    assert after[code] > first[code], "finishing a revision updates the topic"
