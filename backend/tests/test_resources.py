import math

from app.services.processing import process_resource
from app.services.vectors import search

NOTES = """Chapter 4: Percentages

A percentage expresses a number as a fraction of 100. If a price increases by 20 percent and then decreases by 20 percent,
the net change is a decrease of 4 percent. Successive percentage change: a + b + ab/100.

Profit, Loss and Discount

The marked price is the list price. Selling price equals marked price minus discount. Profit percent is computed on cost price.
A shopkeeper who marks goods 25 percent above cost price and gives a 10 percent discount earns a profit of 12.5 percent.

Time, Speed and Distance

Average speed for equal distances at speeds u and v is 2uv/(u+v). A train crossing a platform covers the sum of the lengths.
Relative speed of two trains moving in opposite directions is the sum of their speeds in km/h.
"""


def upload(c, name: str, data: bytes, folder_id=None):
    r = c.post("/api/v1/resources/uploads", json={"filename": name, "size_bytes": len(data), "mime_type": "text/plain", "folder_id": folder_id})
    assert r.status_code == 201, r.text
    up = r.json()
    size = up["chunk_size"]
    parts = math.ceil(len(data) / size)
    # Upload parts out of order and resume: the status endpoint reports what was received.
    order = list(range(parts))[::-1]
    for i in order[:-1]:
        assert c.put(f"/api/v1/resources/uploads/{up['upload_id']}/parts/{i}", content=data[i * size:(i + 1) * size]).status_code == 200
    status = c.get(f"/api/v1/resources/uploads/{up['upload_id']}").json()
    missing = sorted(set(range(parts)) - set(status["received_parts"]))
    assert missing == [order[-1]]
    early = c.post(f"/api/v1/resources/uploads/{up['upload_id']}/complete")
    assert early.status_code == 409
    for i in missing:
        c.put(f"/api/v1/resources/uploads/{up['upload_id']}/parts/{i}", content=data[i * size:(i + 1) * size])
    r = c.post(f"/api/v1/resources/uploads/{up['upload_id']}/complete")
    assert r.status_code == 201, r.text
    again = c.post(f"/api/v1/resources/uploads/{up['upload_id']}/complete")
    assert again.json()["id"] == r.json()["id"]  # idempotent
    return r.json()


def test_upload_process_and_retrieve(user, client_factory):
    folder = user.post("/api/v1/resources/folders", json={"name": "Arithmetic"}).json()
    res = upload(user, "arith-notes.txt", NOTES.encode(), folder["id"])
    assert res["status"] == "queued" and res["kind"] == "txt"
    process_resource(res["id"], 0)
    process_resource(res["id"], 0)  # duplicate delivery is a no-op
    detail = user.get(f"/api/v1/resources/{res['id']}").json()
    assert detail["status"] == "completed", detail
    assert detail["scope"] == "cat"
    assert "QA" in detail["classification"]["subjects"]
    chunks = user.get(f"/api/v1/resources/{res['id']}/chunks").json()
    assert chunks and any(ch["topic_code"] and ch["topic_code"].startswith("QA.ARITH") for ch in chunks)
    page = user.get(f"/api/v1/resources/{res['id']}/pages/1").json()
    assert "Percentages" in page["text"]

    me = user.get("/api/v1/auth/me").json()
    hits = search(me["user"]["id"], "successive percentage change", subject="QA", k=3)
    assert hits and hits[0]["resource_id"] == res["id"]

    # Library listing, search, rename, move.
    lst = user.get("/api/v1/resources", params={"q": "arith"}).json()
    assert lst["total"] == 1 and lst["items"][0]["folder_name"] == "Arithmetic"
    assert user.patch(f"/api/v1/resources/{res['id']}", json={"display_name": "Arithmetic notes", "move_to_root": True}).json()["folder_id"] is None
    url = user.get(f"/api/v1/resources/{res['id']}/url").json()["url"]
    dl = user.get(url.replace("http://localhost:8000", ""))
    assert dl.status_code == 200 and dl.content == NOTES.encode()
    assert user.get(url.replace("http://localhost:8000", "").replace("sig=", "sig=0")).status_code == 403

    # Another user can never see or touch it.
    other = client_factory()
    other.post("/api/v1/auth/register", json={"full_name": "Other User", "email": "other-res@example.com", "password": "StrongPass123", "confirm_password": "StrongPass123"})
    from tests.conftest import last_token

    other.post("/api/v1/auth/verify-email", json={"token": last_token("other-res@example.com")})
    other.post("/api/v1/onboarding", json={})
    assert other.get(f"/api/v1/resources/{res['id']}").status_code == 404
    assert other.delete(f"/api/v1/resources/{res['id']}").status_code == 404
    other_id = other.get("/api/v1/auth/me").json()["user"]["id"]
    assert search(other_id, "successive percentage change", k=3) == []

    # Reprocess, then delete.
    assert user.post(f"/api/v1/resources/{res['id']}/reprocess").json()["status"] == "queued"
    process_resource(res["id"], 1)
    assert user.get(f"/api/v1/resources/{res['id']}").json()["status"] == "completed"
    assert user.delete(f"/api/v1/resources/{res['id']}").status_code == 200
    assert search(me["user"]["id"], "successive percentage change", k=3) == []


def test_file_validation_and_quota(user):
    assert user.post("/api/v1/resources/uploads", json={"filename": "virus.exe", "size_bytes": 100}).status_code == 415
    # Quota in tests is 200 000 bytes.
    assert user.post("/api/v1/resources/uploads", json={"filename": "big.pdf", "size_bytes": 300_000}).status_code == 413
    # Content must match the extension.
    r = user.post("/api/v1/resources/uploads", json={"filename": "fake.pdf", "size_bytes": 10}).json()
    assert user.put(f"/api/v1/resources/uploads/{r['upload_id']}/parts/0", content=b"not a pdf!").status_code == 415
    # Reservations count against the quota.
    r1 = user.post("/api/v1/resources/uploads", json={"filename": "a.txt", "size_bytes": 150_000})
    assert r1.status_code == 201
    assert user.post("/api/v1/resources/uploads", json={"filename": "b.txt", "size_bytes": 60_000}).status_code == 413
    user.delete(f"/api/v1/resources/uploads/{r1.json()['upload_id']}")
    assert user.post("/api/v1/resources/uploads", json={"filename": "b.txt", "size_bytes": 60_000}).status_code == 201
    st = user.get("/api/v1/resources/storage").json()
    assert st["quota_bytes"] == 200_000


def test_out_of_scope_detection(user):
    text = ("Integration by parts and differential equations. The derivative of a matrix function. Eigenvalues of matrices. "
            "Laplace transform and Fourier series in engineering mathematics. Thermodynamics and Newton's laws.\n\n") * 6
    res = upload(user, "engineering.txt", text.encode())
    process_resource(res["id"], 0)
    d = user.get(f"/api/v1/resources/{res['id']}").json()
    assert d["scope"] == "outside_scope"


def test_unfinished_uploads_are_listed_until_discarded(user):
    u = user.post("/api/v1/resources/uploads", json={"filename": "big.txt", "size_bytes": 5000, "mime_type": "text/plain"}).json()
    user.put(f"/api/v1/resources/uploads/{u['upload_id']}/parts/0", content=b"a" * u["chunk_size"])
    listed = user.get("/api/v1/resources/uploads").json()
    assert [x["upload_id"] for x in listed] == [u["upload_id"]] and 0 < listed[0]["progress"] < 1
    user.delete(f"/api/v1/resources/uploads/{u['upload_id']}")
    assert user.get("/api/v1/resources/uploads").json() == []
