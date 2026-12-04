import os

# Must be set before the app is imported. CI points TEST_DATABASE_URL at Postgres.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test.db")
os.environ["ENV"] = "test"
os.environ["MASTER_KEY"] = "dGVzdC1tYXN0ZXIta2V5LTMyLWJ5dGVzLWxvbmctISE="  # test-only, 32 bytes
os.environ["STORAGE_DIR"] = os.path.join(os.path.dirname(__file__), ".storage")
os.environ["WORKER_MODE"] = "inline"

import re  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.security import ratelimit  # noqa: E402
from app.services import mailer  # noqa: E402

PW = "correct horse battery"


@pytest.fixture(autouse=True)
def clean_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    mailer.OUTBOX.clear()
    ratelimit.reset()
    yield


def last_token() -> str:
    return re.search(r"token=(\S+)", mailer.OUTBOX[-1]["body"]).group(1)


def make_user(email: str, verify: bool = True) -> TestClient:
    c = TestClient(app)
    assert c.post("/api/v1/auth/register", json={"email": email, "password": PW}).status_code == 202
    if verify:
        assert c.post("/api/v1/auth/verify-email", json={"token": last_token()}).status_code == 204
    assert c.post("/api/v1/auth/login", json={"email": email, "password": PW}).status_code == 204
    return c


@pytest.fixture
def alice():
    return make_user("alice@example.com")


@pytest.fixture
def bob():
    return make_user("bob@example.com")
