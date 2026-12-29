import os
import shutil
import tempfile

_tmp = tempfile.mkdtemp(prefix="zenith-test-")
os.environ.update({
    "ENVIRONMENT": "test",
    "DATABASE_URL": f"sqlite:///{_tmp}/test.db",
    "LOCAL_STORAGE_DIR": f"{_tmp}/storage",
    "QDRANT_URL": "",
    "REDIS_URL": "",
    "ANTHROPIC_API_KEY": "",
    "OPENAI_API_KEY": "",
    "GEMINI_API_KEY": "",
    "LLM_USE_CLI_PROFILE": "false",
    "SECRET_KEY": "test-secret",
    # Never send real email from tests, whatever backend/.env contains.
    "EMAIL_PROVIDER": "console",
    "RESEND_API_KEY": "",
    "SMTP_HOST": "",
    "SMTP_USER": "",
    "SMTP_PASSWORD": "",
    "UPLOAD_CHUNK_BYTES": "1024",
    "DEFAULT_STORAGE_QUOTA_BYTES": "200000",
})

import re  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import mailer  # noqa: E402

H = {"X-Zenith-Client": "web"}


@pytest.fixture(scope="session")
def client_factory():
    with TestClient(app) as _:
        pass

    def make():
        c = TestClient(app)
        c.__enter__()
        c.headers.update(H)
        return c

    yield make
    shutil.rmtree(_tmp, ignore_errors=True)


def last_token(email: str, kind: str = "verify-email") -> str:
    for m in reversed(mailer.OUTBOX):
        if m["to"] == email:
            found = re.search(rf"/{kind}\?token=([\w\-]+)", m["body"])
            if found:
                return found.group(1)
    raise AssertionError("no email token")


_counter = [0]


@pytest.fixture
def user(client_factory):
    """A registered, verified and onboarded user with an authenticated client."""
    _counter[0] += 1
    c = client_factory()
    email = f"student{_counter[0]}@example.com"
    r = c.post("/api/v1/auth/register", json={"full_name": "Asha Rao", "email": email, "password": "StrongPass123", "confirm_password": "StrongPass123"})
    assert r.status_code == 201, r.text
    assert c.post("/api/v1/auth/verify-email", json={"token": last_token(email)}).status_code == 200
    r = c.post("/api/v1/onboarding", json={"target_year": 2027, "preferred_subjects": ["QA", "DILR"], "daily_study_minutes": 120, "daily_question_target": 20})
    assert r.status_code == 200, r.text
    c.email = email
    return c
