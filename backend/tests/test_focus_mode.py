"""Focus Mode lock, streaks, exam countdown and automatic grounding."""
from datetime import date, datetime, timedelta

from app.db import SessionLocal, local_today
from app.models import StudyLog, User
from app.services.analytics import streaks
from app.services.processing import process_resource
from tests.test_resources import NOTES, upload


def make(user, **kw):
    r = user.post("/api/v1/practice/generate", json={"subject": "QA", "topic_codes": ["QA.ARITH.PERCENT"], "count": 3, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def active(user):
    return user.get("/api/v1/auth/me").json()["active_practice_id"]


def test_lock_follows_start_submit_and_exit(user):
    a, b = make(user), make(user, mode="adaptive", topic_codes=[])
    assert active(user) is None, "generating does not lock"
    url = f"/api/v1/practice/sessions/{a['id']}"
    assert user.post(url + "/start").status_code == 200
    assert active(user) == a["id"]
    assert user.post(f"/api/v1/practice/sessions/{b['id']}/start").status_code == 409, "one active session at a time"

    q = a["questions"][1]["id"]
    assert a["questions"][0]["chapter"] and a["questions"][0]["subtopic"]
    user.put(f"{url}/questions/{q}/response", json={"answer": "A" if a["questions"][1]["qtype"] == "mcq" else "7", "marked_for_review": True})
    user.post(url + "/progress", json={"elapsed_seconds": 40, "position": 1})
    s = user.get(url).json()
    assert (s["position"], s["elapsed_seconds"]) == (1, 40) and s["questions"][1]["response"]["marked_for_review"]

    # Leaving keeps the answers and scores nothing; the session can be resumed.
    assert user.post(url + "/exit", json={"elapsed_seconds": 55, "position": 0}).json()["status"] == "in_progress"
    assert active(user) is None
    assert user.get("/api/v1/activity/attempts").json()["total"] == 0
    assert user.post(url + "/start").status_code == 200 and active(user) == a["id"]
    s = user.get(url).json()
    assert (s["elapsed_seconds"], s["position"]) == (55, 0) and s["questions"][1]["response"]["answer"]

    assert user.post(url + "/submit", json={"elapsed_seconds": 60}).json()["status"] == "completed"
    assert active(user) is None
    assert user.post(url + "/start").status_code == 409
    assert user.post(f"/api/v1/practice/sessions/{b['id']}/start").status_code == 200


def test_sessions_left_open_before_focus_mode_do_not_lock(user):
    s = make(user)
    user.put(f"/api/v1/practice/sessions/{s['id']}/questions/{s['questions'][0]['id']}/response", json={"time_seconds": 3})
    assert user.get(f"/api/v1/practice/sessions/{s['id']}").json()["status"] == "in_progress"
    assert active(user) is None


def test_lock_is_private(user, client_factory):
    s = make(user)
    assert client_factory().post(f"/api/v1/practice/sessions/{s['id']}/start").status_code == 401


def test_revision_mode_is_gone(user):
    assert user.post("/api/v1/practice/generate", json={"subject": "QA", "mode": "revision"}).status_code == 422


def test_material_is_used_without_being_selected(user):
    none = make(user)
    assert not none["retrieval"].get("chunks"), "no material: no source is claimed"
    done = user.post(f"/api/v1/practice/sessions/{none['id']}/submit").json()
    assert all(not q["source_refs"] for q in done["questions"])

    res = upload(user, "notes.txt", NOTES.encode())
    process_resource(res["id"], 0)
    s = make(user)
    assert {c["resource_id"] for c in s["retrieval"]["chunks"]} == {res["id"]}
    # A topic the notes do not cover is still generated, and does not cite them.
    other = make(user, topic_codes=["QA.ALG.QUAD"], count=1)
    assert not other["retrieval"].get("chunks")


def test_streaks():
    t = date(2026, 12, 23)
    days = {t - timedelta(days=n) for n in (1, 2, 5, 6, 7, 8)}
    assert streaks(days, t) == (2, 4)
    assert streaks(days | {t}, t) == (3, 4)
    assert streaks({t - timedelta(days=2)}, t) == (0, 1)
    assert streaks(set(), t) == (0, 0)


def test_dashboard_activity_is_real(user):
    d = user.get("/api/v1/dashboard").json()
    assert d["streak"] == d["longest_streak"] == 0 and not any(x["active"] for x in d["activity"]), "signing in is not activity"
    assert date.fromisoformat(d["activity"][0]["date"]).weekday() == 0 and d["activity"][-1]["date"] == str(local_today())
    uid = user.get("/api/v1/auth/me").json()["user"]["id"]
    with SessionLocal() as db:
        assert db.get(User, uid)
        for n in (0, 1, 10, 11, 12):
            db.add(StudyLog(user_id=uid, day=local_today() - timedelta(days=n), seconds=600, source="task", ref_id=f"{uid}:t{n}"))
        db.commit()
    d = user.get("/api/v1/dashboard").json()
    assert (d["streak"], d["longest_streak"]) == (2, 3) and sum(x["active"] for x in d["activity"]) == 5


def _log(uid, days):
    with SessionLocal() as db:
        for n in days:
            db.add(StudyLog(user_id=uid, day=local_today() - timedelta(days=n), seconds=600, source="task", ref_id=f"{uid}:x{n}"))
        db.commit()


def test_streak_reward_unlocks_at_30_days_is_announced_once_and_is_permanent(user):
    uid = user.get("/api/v1/auth/me").json()["user"]["id"]
    _log(uid, range(1, 30))  # 29 days in a row
    d = user.get("/api/v1/dashboard").json()
    assert d["longest_streak"] == 29 and d["streak_reward"] == {"unlocked": False, "announce": False}
    assert user.post("/api/v1/dashboard/streak-reward/seen").json() == {"show": False}
    _log(uid, [0])
    assert user.get("/api/v1/dashboard").json()["streak_reward"] == {"unlocked": True, "announce": True}
    assert [user.post("/api/v1/dashboard/streak-reward/seen").json()["show"] for _ in range(2)] == [True, False]
    with SessionLocal() as db:  # the streak breaks: the reward stays
        db.query(StudyLog).filter(StudyLog.user_id == uid, StudyLog.day > local_today() - timedelta(days=5)).delete()
        db.commit()
    d = user.get("/api/v1/dashboard").json()
    assert d["streak"] == 0 and d["streak_reward"] == {"unlocked": True, "announce": False}


def test_only_real_study_counts_and_old_tasks_count_when_done(user):
    old = str(local_today() - timedelta(days=9))
    t = user.post("/api/v1/daily-plan/tasks", json={"title": "Old task", "due_date": old}).json()
    s = user.post("/api/v1/practice/generate", json={"subject": "QA", "chapter_code": "QA.ARITH", "difficulty": "medium", "count": 3}).json()
    user.post(f"/api/v1/practice/sessions/{s['id']}/submit", json={"elapsed_seconds": 60})
    assert user.get("/api/v1/dashboard").json()["streak"] == 0, "a blank submission is not study"
    user.patch(f"/api/v1/daily-plan/tasks/{t['id']}", json={"status": "completed"})
    d = user.get("/api/v1/dashboard").json()
    assert [x["date"] for x in d["activity"] if x["active"]] == [str(local_today())]


def test_exam_time_is_in_ist(user):
    e = user.get("/api/v1/dashboard").json()["exam"]
    assert datetime.fromisoformat(e["exam_at"]).utcoffset() == timedelta(hours=5, minutes=30)
    assert e["exam_at"].startswith(str(e["exam_date"]))
