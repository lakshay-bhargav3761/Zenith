from tests.conftest import last_token


def test_full_auth_flow(client_factory):
    c = client_factory()
    # Protected routes reject anonymous users.
    assert c.get("/api/v1/dashboard").status_code == 401
    bad = c.post("/api/v1/auth/register", json={"full_name": "A B", "email": "x@example.com", "password": "short", "confirm_password": "short"})
    assert bad.status_code == 422
    mismatch = c.post("/api/v1/auth/register", json={"full_name": "A B", "email": "x@example.com", "password": "LongPassword1", "confirm_password": "LongPassword2"})
    assert mismatch.status_code == 422 and "match" in mismatch.json()["detail"]

    r = c.post("/api/v1/auth/register", json={"full_name": "  Meera   Iyer ", "email": "Meera@Example.com", "password": "LongPassword1", "confirm_password": "LongPassword1"})
    assert r.status_code == 201
    me = r.json()
    assert me["user"]["email"] == "meera@example.com" and me["user"]["full_name"] == "Meera Iyer"
    assert me["user"]["email_verified"] is False and me["profile"]["target_exam"] == "CAT" and me["profile"]["target_year"] == 2027
    assert me["storage"]["quota_bytes"] > 0

    # Unverified users cannot onboard or use the app.
    assert c.post("/api/v1/onboarding", json={}).status_code == 403
    # Same address + different password is refused; same password on an unverified account is a safe "resend".
    assert c.post("/api/v1/auth/register", json={"full_name": "Dup", "email": "meera@example.com", "password": "OtherPassword9", "confirm_password": "OtherPassword9"}).status_code == 409
    assert c.post("/api/v1/auth/register", json={"full_name": "Dup", "email": "meera@example.com", "password": "LongPassword1", "confirm_password": "LongPassword1"}).status_code == 200

    assert c.post("/api/v1/auth/verify-email", json={"token": "x" * 20}).status_code == 400
    assert c.post("/api/v1/auth/verify-email", json={"token": last_token("meera@example.com")}).status_code == 200
    assert c.get("/api/v1/dashboard").status_code == 403  # onboarding still pending
    r = c.post("/api/v1/onboarding", json={"preferred_subjects": ["VARC"], "target_percentile": 99, "daily_study_minutes": 90})
    assert r.status_code == 200 and r.json()["profile"]["onboarding_completed"]
    assert c.post("/api/v1/onboarding", json={"preferred_subjects": ["Physics"]}).status_code == 422
    assert c.get("/api/v1/dashboard").status_code == 200

    # Logout clears the session.
    assert c.post("/api/v1/auth/logout").status_code == 200
    assert c.get("/api/v1/auth/me").status_code == 401

    # Login.
    assert c.post("/api/v1/auth/login", json={"email": "meera@example.com", "password": "wrongwrong1"}).status_code == 401
    assert c.post("/api/v1/auth/login", json={"email": "MEERA@example.com", "password": "LongPassword1"}).status_code == 200
    assert c.get("/api/v1/auth/me").json()["user"]["email_verified"]


def test_csrf_header_required(client_factory):
    c = client_factory()
    c.headers.pop("X-Zenith-Client")
    r = c.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "x"})
    assert r.status_code == 403


def test_password_reset_and_sessions(user, client_factory):
    other = client_factory()
    assert other.post("/api/v1/auth/login", json={"email": user.email, "password": "StrongPass123"}).status_code == 200
    sessions = user.get("/api/v1/auth/sessions").json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
    assert user.post("/api/v1/auth/sessions/revoke-others").json()["revoked"] == 1
    assert other.get("/api/v1/auth/me").status_code == 401

    # Change password requires the current one.
    assert user.post("/api/v1/auth/change-password", json={"current_password": "nope", "new_password": "NewPass12345", "confirm_password": "NewPass12345"}).status_code == 400
    assert user.post("/api/v1/auth/change-password", json={"current_password": "StrongPass123", "new_password": "NewPass12345", "confirm_password": "NewPass12345"}).status_code == 200

    anon = client_factory()
    assert anon.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"}).json() == {"ok": True}
    assert anon.post("/api/v1/auth/forgot-password", json={"email": user.email}).status_code == 200
    tok = last_token(user.email, "reset-password")
    assert anon.post("/api/v1/auth/reset-password", json={"token": tok, "password": "Reset123456", "confirm_password": "Reset123456"}).status_code == 200
    assert anon.post("/api/v1/auth/reset-password", json={"token": tok, "password": "Reset123456", "confirm_password": "Reset123456"}).status_code == 400
    assert user.get("/api/v1/auth/me").status_code == 401  # reset signs out every session
    assert anon.post("/api/v1/auth/login", json={"email": user.email, "password": "Reset123456"}).status_code == 200


def test_profile_and_preferences_persist(user):
    r = user.patch("/api/v1/profile", json={"full_name": "Asha R", "daily_study_minutes": 180, "target_percentile": 97.5})
    assert r.status_code == 200 and r.json()["profile"]["daily_study_minutes"] == 180
    r = user.patch("/api/v1/settings/preferences", json={"theme": "light", "practice_default_count": 15})
    assert r.json()["preferences"]["theme"] == "light"
    me = user.get("/api/v1/auth/me").json()
    assert me["user"]["full_name"] == "Asha R" and me["preferences"]["theme"] == "light" and me["profile"]["target_percentile"] == 97.5
    assert user.patch("/api/v1/settings/preferences", json={"theme": "neon"}).status_code == 422


def test_account_export_and_delete(user):
    r = user.get("/api/v1/account/export")
    assert r.status_code == 200 and b"password_hash" not in r.content
    assert user.request("DELETE", "/api/v1/account", json={"password": "StrongPass123", "confirm": "nope"}).status_code == 422
    assert user.request("DELETE", "/api/v1/account", json={"password": "StrongPass123", "confirm": "DELETE"}).status_code == 200
    assert user.get("/api/v1/auth/me").status_code == 401
