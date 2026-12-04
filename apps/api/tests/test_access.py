"""Cross-account and permission tests (spec §11.1, §13.2). Every private route is listed here."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.db import SessionLocal
from app.main import app
from app.models import User

PRIVATE = [
    ("get", "/api/v1/auth/me"),
    ("get", "/api/v1/auth/sessions"),
    ("post", "/api/v1/auth/logout"),
    ("post", "/api/v1/auth/logout-all"),
    ("delete", f"/api/v1/auth/sessions/{uuid.uuid4()}"),
    ("get", "/api/v1/admin/users"),
]


@pytest.mark.parametrize("method,path", PRIVATE)
def test_private_routes_need_session(method, path):
    assert getattr(TestClient(app), method)(path).status_code == 401


def test_every_private_route_is_covered():
    public = {"/api/v1/health", "/api/v1/docs", "/api/v1/openapi.json", "/docs/oauth2-redirect"} | {
        f"/api/v1/auth/{p}" for p in
        ("register", "verify-email", "login", "forgot-password", "reset-password")}
    listed = {p.rsplit("/", 1)[0] + "/{session_id}" if "sessions/" in p else p for _, p in PRIVATE}
    routes = {r.path for r in app.routes if hasattr(r, "methods")}
    assert routes - public - listed == set(), "add new private routes to PRIVATE"


def test_cannot_revoke_other_users_session(alice, bob):
    bob_sid = bob.get("/api/v1/auth/sessions").json()[0]["id"]
    assert alice.delete(f"/api/v1/auth/sessions/{bob_sid}").status_code == 404
    assert bob.get("/api/v1/auth/me").status_code == 200


def test_sessions_list_is_own_only(alice, bob):
    ids_a = {s["id"] for s in alice.get("/api/v1/auth/sessions").json()}
    ids_b = {s["id"] for s in bob.get("/api/v1/auth/sessions").json()}
    assert ids_a and ids_b and not ids_a & ids_b


def test_admin_route_forbidden_for_user(alice):
    assert alice.get("/api/v1/admin/users").status_code == 403


def test_admin_sees_metadata_only(alice):
    with SessionLocal() as db:
        db.execute(update(User).values(role="admin"))
        db.commit()
    rows = alice.get("/api/v1/admin/users").json()
    assert set(rows[0]) == {"id", "email", "role", "email_verified", "locked", "created_at"}
