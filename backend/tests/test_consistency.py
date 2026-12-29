"""One set of saved records behind every page: totals reconcile with the database, and retries never count twice."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from sqlalchemy import func, select

from app.db import SessionLocal, local_today
from app.models import ActivityEvent, DailyTask, QuestionAttempt, RevisionHistory, RevisionTask, StudyLog, TopicMastery, User
from tests.test_journey import wrong

API = "/api/v1"


def uid(c):
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == c.email))


def key(q):
    from app.models import PracticeQuestion

    with SessionLocal() as db:
        return db.get(PracticeQuestion, q["id"]).correct_answer


def practise(c, topics, count=4, right=0, skip=0, submit=True):
    s = c.post(f"{API}/practice/generate", json={"subject": topics[0].split(".")[0], "topic_codes": topics, "difficulty": "medium", "count": count})
    assert s.status_code == 201, s.text
    s = s.json()
    solve(c, s, right, skip)
    return c.post(f"{API}/practice/sessions/{s['id']}/submit", json={"elapsed_seconds": 60}).json() if submit else s


def solve(c, s, right=0, skip=0):
    for i, q in enumerate(s["questions"]):
        if i >= len(s["questions"]) - skip:
            continue
        r = c.put(f"{API}/practice/sessions/{s['id']}/questions/{q['id']}/response", json={"answer": key(q) if i < right else wrong(q), "time_seconds": 20})
        assert r.status_code == 200, r.text


def reconcile(c):
    """The Dashboard and Analytics must equal what the tables hold."""
    u = uid(c)
    dash, an = c.get(f"{API}/dashboard").json(), c.get(f"{API}/analytics").json()
    with SessionLocal() as db:
        by = dict(db.execute(select(QuestionAttempt.outcome, func.count()).where(QuestionAttempt.user_id == u).group_by(QuestionAttempt.outcome)).tuples().all())
        seconds = db.scalar(select(func.coalesce(func.sum(StudyLog.seconds), 0)).where(StudyLog.user_id == u))
        tasks = list(db.scalars(select(DailyTask.status).where(DailyTask.user_id == u, DailyTask.due_date == local_today())))
        overdue = db.scalar(select(func.count()).where(RevisionTask.user_id == u, RevisionTask.status == "pending", RevisionTask.due_date < local_today()))
        started = db.scalar(select(func.count()).where(TopicMastery.user_id == u, TopicMastery.status != "not_started"))
        revised = db.scalar(select(func.count()).where(RevisionHistory.user_id == u))
        by_subject = dict(db.execute(select(QuestionAttempt.subject, func.count()).where(
            QuestionAttempt.user_id == u, QuestionAttempt.outcome != "unattempted").group_by(QuestionAttempt.subject)).tuples().all())
    for t in (dash["totals"], an["totals"]):
        assert (t["correct"], t["incorrect"], t["unattempted"]) == tuple(by.get(k, 0) for k in ("correct", "incorrect", "unattempted"))
        assert t["attempted"] == by.get("correct", 0) + by.get("incorrect", 0) and t["study_seconds"] == seconds
    assert (dash["tasks"]["total"], dash["tasks"]["completed"]) == (len(tasks), tasks.count("completed"))
    assert dash["revisions"]["overdue_count"] == overdue and dash["syllabus"]["started"] == started
    assert an["revision_effectiveness"]["revisions_completed"] == revised
    assert {s["subject"]: s["correct"] + s["incorrect"] for s in dash["subjects"] if s["correct"] + s["incorrect"]} == by_subject
    return dash


def test_dashboard_reconciles_through_a_full_workflow(user):
    assert reconcile(user)["totals"]["attempted"] == 0
    s = practise(user, ["QA.ARITH.PERCENT", "QA.ARITH.PLD"], count=6, right=2, skip=1, submit=False)
    assert reconcile(user)["totals"]["attempted"] == 0, "generated and unsubmitted questions are not attempts"
    url = f"{API}/practice/sessions/{s['id']}/submit"
    done = user.post(url, json={"elapsed_seconds": 60}).json()
    d = reconcile(user)
    assert d["totals"]["attempted"] == 5 and d["totals"]["correct"] == 2 and d["today_questions"] == 5
    user.post(url)
    user.get(f"{API}/practice/sessions/{s['id']}")
    assert reconcile(user)["totals"] == d["totals"], "submitting again or reopening adds nothing"
    retry = user.post(f"{API}/practice/sessions/{s['id']}/retry-incorrect").json()
    assert len(retry["questions"]) == done["summary"]["incorrect"] + done["summary"]["unattempted"]
    assert reconcile(user)["totals"] == d["totals"], "a retry counts only once it is submitted"
    assert d["syllabus"]["total"] > 50 and 0 < d["syllabus"]["coverage"] < 1


def test_simultaneous_submits_and_completions_count_once(user):
    s = practise(user, ["QA.ARITH.PERCENT"], count=3, submit=False)
    with ThreadPoolExecutor(6) as pool:
        rs = list(pool.map(lambda _: user.post(f"{API}/practice/sessions/{s['id']}/submit", json={"elapsed_seconds": 60}), range(6)))
    assert [r.status_code for r in rs] == [200] * 6
    assert reconcile(user)["totals"]["attempted"] == 3
    r = user.get(f"{API}/revisions").json()["upcoming"][0]
    with ThreadPoolExecutor(6) as pool:
        codes = sorted(x.status_code for x in pool.map(lambda _: user.post(f"{API}/revisions/{r['id']}/complete", json={"rating": 3}), range(6)))
    assert codes == [200] + [409] * 5
    revs = user.get(f"{API}/revisions").json()
    assert len(revs["completed"]) == 1 and len(revs["upcoming"]) == 1
    with ThreadPoolExecutor(6) as pool:
        ids = {x.json()["id"] for x in pool.map(lambda _: user.post(f"{API}/revisions", json={"topic_code": "QA.ARITH.PLD"}), range(6))}
    assert len(ids) == 1, "one open revision per topic"


def test_task_is_created_once_and_unticking_takes_its_time_back(user):
    body = {"id": str(uuid4()), "title": "Read notes", "planned_minutes": 40, "due_date": str(local_today())}
    with ThreadPoolExecutor(5) as pool:
        rs = list(pool.map(lambda _: user.post(f"{API}/daily-plan/tasks", json=body), range(5)))
    assert {r.status_code for r in rs} == {201} and len(user.get(f"{API}/daily-plan").json()["tasks"]) == 1
    url = f"{API}/daily-plan/tasks/{body['id']}"
    for _ in range(2):
        user.patch(url, json={"status": "completed"})
    d = reconcile(user)
    assert d["totals"]["study_seconds"] == 2400 and d["streak"] == 1 and d["tasks"]["percent"] == 100
    user.patch(url, json={"planned_minutes": 50})
    assert reconcile(user)["totals"]["study_seconds"] == 3000
    user.patch(url, json={"status": "pending"})
    d = reconcile(user)
    assert d["totals"]["study_seconds"] == 0 and d["streak"] == 0
    assert not user.get(f"{API}/activity", params={"type": "tasks"}).json()["items"]
    user.patch(url, json={"status": "completed"})
    assert reconcile(user)["totals"]["study_seconds"] == 3000
    assert user.patch(url, json={"title": None}).status_code == 422
    assert user.patch(url, json={"subject": "VARC", "topic_code": "QA.ARITH.PLD"}).status_code == 422
    assert user.delete(url).status_code == 200
    d = reconcile(user)
    assert d["tasks"]["total"] == 0 and d["totals"]["study_seconds"] == 3000, "deleting a finished task keeps the study it recorded"


def test_approving_the_same_plan_twice_adds_it_once(user):
    sug = user.post(f"{API}/daily-plan/recommendations").json()["suggestions"]
    body = {"date": str(local_today()), "suggestions": sug}
    assert len(user.post(f"{API}/daily-plan/recommendations/approve", json=body).json()) == len(sug)
    assert user.post(f"{API}/daily-plan/recommendations/approve", json=body).json() == []
    assert len(user.get(f"{API}/daily-plan").json()["tasks"]) == len(sug)


def test_start_revision_opens_earlier_mistakes_and_completion_updates_mastery(user, client_factory):
    done = practise(user, ["QA.ARITH.PERCENT"], count=4, right=1)
    missed = {q["stem"] for q in done["questions"] if q["outcome"] == "incorrect"}
    r = user.get(f"{API}/revisions").json()["upcoming"][0]
    s = user.post(f"{API}/practice/revisions/{r['id']}/start")
    assert s.status_code == 201, s.text
    s = s.json()
    assert missed <= {q["stem"] for q in s["questions"]} and len(s["questions"]) == 10 and s["mode"] == "revision"
    assert {k: s["revision"][k] for k in ("id", "status", "subtopic")} == {"id": r["id"], "status": "pending", "subtopic": r["subtopic"]}
    assert all("correct_answer" not in q for q in s["questions"])
    assert user.post(f"{API}/practice/revisions/{r['id']}/start").json()["id"] == s["id"], "a second click opens the same set"
    before = user.get(f"{API}/weak-areas/QA.ARITH.PERCENT").json()["mastery"]["p_known"]
    solve(user, s, right=10)
    done = user.post(f"{API}/practice/sessions/{s['id']}/submit", json={"elapsed_seconds": 30}).json()
    assert done["revision"]["status"] == "completed", "submitting the set completes the revision"
    assert user.get(f"{API}/weak-areas/QA.ARITH.PERCENT").json()["mastery"]["p_known"] > before
    assert user.post(f"{API}/practice/revisions/{r['id']}/start").status_code == 409
    assert user.delete(f"{API}/revisions/{r['id']}").status_code == 409, "history is not removed"
    acts = user.get(f"{API}/activity", params={"type": "revision"}).json()["items"]
    assert sorted(a["type"] for a in acts) == ["revision_completed", "revision_scheduled"]
    reconcile(user)
    # A topic without mistakes gets a new set, and nobody can open another student's revision.
    fresh = user.post(f"{API}/revisions", json={"topic_code": "QA.ARITH.PLD"}).json()
    new = user.post(f"{API}/practice/revisions/{fresh['id']}/start").json()
    assert new["mode"] == "revision" and {q["topic_code"] for q in new["questions"]} == {"QA.ARITH.PLD"}
    other = client_factory()
    other.post(f"{API}/auth/register", json={"full_name": "Other", "email": "other-rev@example.com", "password": "StrongPass123", "confirm_password": "StrongPass123"})
    assert other.post(f"{API}/practice/revisions/{fresh['id']}/start").status_code in {401, 403, 404}


def test_weak_topics_are_scheduled_only_when_not_already_open(user):
    for _ in range(3):
        practise(user, ["QA.ARITH.PERCENT"], count=3)
    assert user.get(f"{API}/weak-areas").json()["weak"]
    assert user.post(f"{API}/revisions/from-recommendations").json() == [], "mistakes already scheduled it"
    r = user.get(f"{API}/revisions").json()["upcoming"][0]
    assert user.delete(f"{API}/revisions/{r['id']}").status_code == 200
    assert len(user.post(f"{API}/revisions/from-recommendations").json()) == 1


def test_readiness_waits_for_evidence(user):
    r = user.get(f"{API}/dashboard").json()["readiness"]
    assert r == {"enough_data": False, "score": None, "level": None, "needed": {"answers": 20, "topics": 3}}
    for topics in (["QA.ARITH.PERCENT"], ["QA.ARITH.PLD"], ["QA.ARITH.TSD"]):
        for _ in range(3):
            practise(user, topics, count=4, right=3)
    d = user.get(f"{API}/dashboard").json()
    assert d["totals"]["attempted"] >= 20, d["totals"]
    assert d["readiness"]["enough_data"] and 0 < d["readiness"]["score"] < 60 and d["readiness"]["level"]


def test_deleting_a_file_removes_its_text_and_count(user):
    from app.models import DocumentChunk
    from app.services.processing import process_resource
    from tests.test_resources import NOTES, upload

    res = upload(user, "gone.txt", NOTES.encode())
    process_resource(res["id"], 0)
    before = user.get(f"{API}/resources/storage").json()
    assert user.delete(f"{API}/resources/{res['id']}").status_code == 200
    after = user.get(f"{API}/resources/storage").json()
    assert after["file_count"] == before["file_count"] - 1 and after["used_bytes"] < before["used_bytes"]
    with SessionLocal() as db:
        assert not db.scalar(select(func.count()).where(DocumentChunk.resource_id == res["id"]))
        assert db.scalar(select(func.count()).where(ActivityEvent.type == "resource_deleted", ActivityEvent.ref_id == res["id"])) == 1
    assert user.get(f"{API}/resources/{res['id']}").status_code == 404
