from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.db import SessionLocal
from app.main import app
from app.models import User, UserSession, now
from app.services import mailer
from tests.conftest import PW, last_token, make_user

A = "/api/v1/auth"


def test_register_verify_login_me():
    c = make_user("Alice@Example.com")
    me = c.get(f"{A}/me").json()
    assert me["email"] == "alice@example.com" and me["email_verified"] and me["role"] == "user"
    assert "password_hash" not in me


def test_cookie_is_httponly_lax():
    c = TestClient(app)
    c.post(f"{A}/register", json={"email": "x@example.com", "password": PW})
    r = c.post(f"{A}/login", json={"email": "x@example.com", "password": PW})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_short_password_rejected_without_echo():
    r = TestClient(app).post(f"{A}/register", json={"email": "a@example.com", "password": "short"})
    assert r.status_code == 422
    assert r.headers["content-type"].startswith("application/problem+json")
    assert "short" not in r.text


def test_duplicate_register_does_not_reveal_account(alice):
    r = TestClient(app).post(f"{A}/register", json={"email": "alice@example.com", "password": PW})
    assert r.status_code == 202


def test_token_single_use():
    c = TestClient(app)
    c.post(f"{A}/register", json={"email": "t@example.com", "password": PW})
    tok = last_token()
    assert c.post(f"{A}/verify-email", json={"token": tok}).status_code == 204
    assert c.post(f"{A}/verify-email", json={"token": tok}).status_code == 400


def test_lockout_after_five_failures(alice):
    c = TestClient(app)
    for _ in range(5):
        assert c.post(f"{A}/login", json={"email": "alice@example.com", "password": "x" * 12}).status_code == 401
    r = c.post(f"{A}/login", json={"email": "alice@example.com", "password": PW})
    assert r.status_code == 423


def test_unknown_email_same_error():
    r = TestClient(app).post(f"{A}/login", json={"email": "nobody@example.com", "password": PW})
    assert r.status_code == 401


def test_rate_limit_on_auth_routes():
    c = TestClient(app)
    codes = [c.post(f"{A}/forgot-password", json={"email": "z@example.com"}).status_code
             for _ in range(25)]
    assert 429 in codes


def test_logout_revokes_all_sessions():
    a1 = make_user("alice@example.com")
    a2 = TestClient(app)
    a2.post(f"{A}/login", json={"email": "alice@example.com", "password": PW})
    assert a1.post(f"{A}/logout").status_code == 204
    assert a2.get(f"{A}/me").status_code == 401


def test_sessions_list_and_revoke(alice):
    other = TestClient(app)
    other.post(f"{A}/login", json={"email": "alice@example.com", "password": PW})
    rows = alice.get(f"{A}/sessions").json()
    assert len(rows) == 2
    target = next(r for r in rows if not r["current"])
    assert alice.delete(f"{A}/sessions/{target['id']}").status_code == 204
    assert other.get(f"{A}/me").status_code == 401
    assert alice.get(f"{A}/me").status_code == 200


def test_reset_password_revokes_sessions(alice):
    c = TestClient(app)
    c.post(f"{A}/forgot-password", json={"email": "alice@example.com"})
    new = "another long passphrase"
    assert c.post(f"{A}/reset-password", json={"token": last_token(), "password": new}).status_code == 204
    assert alice.get(f"{A}/me").status_code == 401
    assert c.post(f"{A}/login", json={"email": "alice@example.com", "password": new}).status_code == 204


def test_forgot_unknown_email_sends_nothing():
    TestClient(app).post(f"{A}/forgot-password", json={"email": "ghost@example.com"})
    assert mailer.OUTBOX == []


def test_idle_session_expires(alice):
    with SessionLocal() as db:
        db.execute(update(UserSession).values(last_seen_at=now() - timedelta(days=15)))
        db.commit()
    assert alice.get(f"{A}/me").status_code == 401


def test_token_rotates_after_a_day(alice):
    old = alice.cookies.get("docuai_session")
    with SessionLocal() as db:
        db.execute(update(UserSession).values(rotated_at=now() - timedelta(days=2)))
        db.commit()
    r = alice.get(f"{A}/me")
    assert r.status_code == 200 and alice.cookies.get("docuai_session") != old
    assert alice.get(f"{A}/me").status_code == 200


def test_session_token_stored_hashed(alice):
    raw = alice.cookies.get("docuai_session")
    with SessionLocal() as db:
        assert raw not in db.scalars(select(UserSession.token_hash)).all()


def test_foreign_origin_rejected():
    r = TestClient(app).post(f"{A}/login", headers={"Origin": "https://evil.example"},
                             json={"email": "a@example.com", "password": PW})
    assert r.status_code == 403


def test_security_headers():
    r = TestClient(app).get("/api/v1/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in r.headers["content-security-policy"]


def test_unverified_user_can_login_but_is_flagged():
    c = make_user("u@example.com", verify=False)
    assert c.get(f"{A}/me").json()["email_verified"] is False


def test_password_hash_is_argon2id(alice):
    with SessionLocal() as db:
        assert db.scalar(select(User.password_hash)).startswith("$argon2id$")
