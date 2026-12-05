"""Cross-account and permission tests (spec §11.1, §13.2). Every private route is listed here."""
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.ai import gateway
from app.db import SessionLocal
from app.main import app
from app.models import Assessment, AssessmentItem, Course, CourseModule, Exercise, Lesson, User
from tests import files

X = str(uuid.uuid4())
# (method, route template) — the coverage test below fails if a route is missing.
PRIVATE = [
    ("get", "/api/v1/auth/me"),
    ("get", "/api/v1/auth/sessions"),
    ("post", "/api/v1/auth/logout"),
    ("post", "/api/v1/auth/logout-all"),
    ("delete", "/api/v1/auth/sessions/{session_id}"),
    ("get", "/api/v1/admin/users"),
    ("post", "/api/v1/documents"),
    ("get", "/api/v1/documents"),
    ("get", "/api/v1/documents/{doc_id}"),
    ("patch", "/api/v1/documents/{doc_id}"),
    ("delete", "/api/v1/documents/{doc_id}"),
    ("post", "/api/v1/documents/{doc_id}/versions"),
    ("get", "/api/v1/documents/{doc_id}/versions"),
    ("post", "/api/v1/documents/{doc_id}/process"),
    ("get", "/api/v1/documents/{doc_id}/status"),
    ("get", "/api/v1/documents/{doc_id}/pages"),
    ("get", "/api/v1/documents/{doc_id}/download"),
    ("get", "/api/v1/folders"),
    ("post", "/api/v1/folders"),
    ("patch", "/api/v1/folders/{folder_id}"),
    ("delete", "/api/v1/folders/{folder_id}"),
]
PUBLIC = {"/api/v1/health", "/api/v1/docs", "/api/v1/openapi.json", "/docs/oauth2-redirect",
          "/api/v1/files/{token}"} | {
    f"/api/v1/auth/{p}" for p in
    ("register", "verify-email", "login", "forgot-password", "reset-password")}


def fill(path: str, ids: dict[str, str] | None = None) -> str:
    path = path.replace("{task_type}", "rag_answer")
    for k in ("session_id", "doc_id", "folder_id", "provider_id", "conversation_id", "course_id", "lesson_id", "exercise_id", "assessment_id"):
        path = path.replace("{" + k + "}", (ids or {}).get(k, X))
    return path


@pytest.mark.parametrize("method,path", PRIVATE)
def test_private_routes_need_session(method, path):
    assert getattr(TestClient(app), method)(fill(path)).status_code == 401


def test_every_private_route_is_covered():
    routes = {(m.lower(), r.path) for r in app.routes if hasattr(r, "methods")
              for m in r.methods if m != "HEAD"}
    missing = {r for r in routes if r[1] not in PUBLIC} - set(PRIVATE)
    assert missing == set(), "add new private routes to PRIVATE"


def test_cannot_touch_other_users_objects(alice, bob):
    """Bob creates a session, a folder and a document; Alice gets 404 on every route using them."""
    doc = bob.post("/api/v1/documents", files={"file": ("b.pdf", files.pdf(["Bob secret"]))}).json()
    folder = bob.post("/api/v1/folders", json={"name": "Bob"}).json()
    sid = bob.get("/api/v1/auth/sessions").json()[0]["id"]
    ids = {"doc_id": doc["id"], "folder_id": folder["id"], "session_id": sid}
    body = {"patch": {"json": {"name": "x", "filename": "x"}},
            "post": {"files": {"file": ("a.pdf", files.pdf(["Alice"]))}}}
    for method, path in PRIVATE:
        if "{" not in path:
            continue
        kw = ({"json": {"level": "intermediate", "title": "x", "answer": True, "exercise_id": exercise_id}} if path.endswith(("/summarize", "/explain", "/reformulate", "/modules", "/quiz", "/submit", "/report", "/start", "/answer"))
              else body.get(method, {}))
        r = getattr(alice, method)(fill(path, ids), **kw)
        assert r.status_code == 404, (method, path, r.status_code)
    # Bob's objects are untouched.
    assert bob.get(f"/api/v1/documents/{doc['id']}").json()["filename"] == "b.pdf"
    assert bob.get("/api/v1/auth/me").status_code == 200
    assert len(bob.get("/api/v1/folders").json()) == 1


def test_lists_are_own_only(alice, bob):
    bob.post("/api/v1/documents", files={"file": ("b.pdf", files.pdf(["Bob"]))})
    bob.post("/api/v1/folders", json={"name": "Bob"})
    assert alice.get("/api/v1/documents").json()["items"] == []
    assert alice.get("/api/v1/folders").json() == []
    ids_a = {s["id"] for s in alice.get("/api/v1/auth/sessions").json()}
    ids_b = {s["id"] for s in bob.get("/api/v1/auth/sessions").json()}
    assert ids_a and ids_b and not ids_a & ids_b


def test_cannot_file_into_other_users_folder(alice, bob):
    folder = bob.post("/api/v1/folders", json={"name": "Bob"}).json()
    r = alice.post("/api/v1/documents", data={"folder_id": folder["id"]},
                   files={"file": ("a.pdf", files.pdf(["A"]))})
    assert r.status_code == 404
    r = alice.post("/api/v1/folders", json={"name": "sub", "parent_id": folder["id"]})
    assert r.status_code == 404


def test_download_link_bound_to_owner(alice, bob):
    doc = bob.post("/api/v1/documents", files={"file": ("b.pdf", files.pdf(["Bob"]))}).json()
    url = bob.get(f"/api/v1/documents/{doc['id']}/download").json()["url"]
    bob.delete(f"/api/v1/documents/{doc['id']}")
    assert alice.get(url).status_code == 404


def test_admin_route_forbidden_for_user(alice):
    assert alice.get("/api/v1/admin/users").status_code == 403


def test_admin_cannot_read_user_documents(alice, bob):
    doc = bob.post("/api/v1/documents", files={"file": ("b.pdf", files.pdf(["Bob"]))}).json()
    with SessionLocal() as db:
        db.execute(update(User).where(User.email == "alice@example.com").values(role="admin"))
        db.commit()
    assert alice.get(f"/api/v1/documents/{doc['id']}").status_code == 404
    assert alice.get(f"/api/v1/documents/{doc['id']}/pages").status_code == 404


def test_admin_sees_metadata_only(alice):
    with SessionLocal() as db:
        db.execute(update(User).values(role="admin"))
        db.commit()
    rows = alice.get("/api/v1/admin/users").json()
    assert set(rows[0]) == {"id", "email", "role", "email_verified", "locked", "created_at"}
