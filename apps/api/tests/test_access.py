"""Cross-account and permission tests (spec §11.1, §13.2). Every private route is listed here."""
import uuid
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.ai import gateway
from app.db import SessionLocal
from app.main import app
from app.models import (Assessment, AssessmentItem, Conversation, Course, CourseModule, Exercise, ExerciseAttempt,
                        Lesson, StudyPlan, StudySession, User, UserMistake, UserNotification, now)
from tests import files

X = str(uuid.uuid4())
# (method, route template) — the coverage test below fails if a route is missing.
PRIVATE = [
    ("post", "/api/v1/auth/logout"),
    ("post", "/api/v1/auth/logout-all"),
    ("get", "/api/v1/auth/sessions"),
    ("delete", "/api/v1/auth/sessions/{session_id}"),
    ("get", "/api/v1/auth/me"),
    ("patch", "/api/v1/account"),
    ("delete", "/api/v1/account"),
    ("post", "/api/v1/account/exports"),
    ("get", "/api/v1/account/exports"),
    ("get", "/api/v1/account/exports/{export_id}"),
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
    ("get", "/api/v1/ai/providers"),
    ("post", "/api/v1/ai/providers"),
    ("post", "/api/v1/ai/providers/{provider_id}/test"),
    ("patch", "/api/v1/ai/providers/{provider_id}"),
    ("delete", "/api/v1/ai/providers/{provider_id}"),
    ("get", "/api/v1/ai/models"),
    ("get", "/api/v1/ai/routes"),
    ("put", "/api/v1/ai/routes/{task_type}"),
    ("get", "/api/v1/ai/usage"),
    ("post", "/api/v1/chat"),
    ("post", "/api/v1/documents/search"),
    ("post", "/api/v1/documents/{doc_id}/summarize"),
    ("get", "/api/v1/conversations"),
    ("get", "/api/v1/conversations/{conversation_id}"),
    ("delete", "/api/v1/conversations/{conversation_id}"),
    ("post", "/api/v1/courses/generate"),
    ("get", "/api/v1/courses"),
    ("get", "/api/v1/courses/{course_id}"),
    ("delete", "/api/v1/courses/{course_id}"),
    ("post", "/api/v1/courses/{course_id}/modules"),
    ("get", "/api/v1/lessons/{lesson_id}"),
    ("post", "/api/v1/lessons/{lesson_id}/explain"),
    ("post", "/api/v1/lessons/{lesson_id}/reformulate"),
    ("post", "/api/v1/exercises/generate"),
    ("get", "/api/v1/exercises"),
    ("get", "/api/v1/exercises/{exercise_id}"),
    ("get", "/api/v1/exercises/{exercise_id}/hints"),
    ("post", "/api/v1/exercises/{exercise_id}/submit"),
    ("get", "/api/v1/exercises/{exercise_id}/feedback"),
    ("post", "/api/v1/exercises/{exercise_id}/report"),
    ("get", "/api/v1/assessments"),
    ("post", "/api/v1/assessments"),
    ("get", "/api/v1/assessments/{assessment_id}"),
    ("post", "/api/v1/assessments/{assessment_id}/start"),
    ("post", "/api/v1/assessments/{assessment_id}/answer"),
    ("post", "/api/v1/assessments/{assessment_id}/submit"),
    ("get", "/api/v1/assessments/{assessment_id}/report"),
    ("post", "/api/v1/lessons/{lesson_id}/quiz"),
    ("post", "/api/v1/flashcards/generate"),
    ("post", "/api/v1/flashcards"),
    ("get", "/api/v1/flashcards"),
    ("get", "/api/v1/flashcards/due"),
    ("get", "/api/v1/flashcards/export"),
    ("post", "/api/v1/flashcards/import"),
    ("post", "/api/v1/flashcards/{card_id}/review"),
    ("delete", "/api/v1/flashcards/{card_id}"),
    ("get", "/api/v1/study-plans"),
    ("post", "/api/v1/study-plans"),
    ("get", "/api/v1/study-plans/{plan_id}"),
    ("patch", "/api/v1/study-plans/{plan_id}"),
    ("delete", "/api/v1/study-plans/{plan_id}"),
    ("patch", "/api/v1/study-sessions/{study_session_id}"),
    ("get", "/api/v1/study-sessions/today"),
    ("get", "/api/v1/notifications"),
    ("post", "/api/v1/notifications/{notification_id}/read"),
    ("get", "/api/v1/progress/overview"),
    ("get", "/api/v1/progress/courses/{course_id}"),
    ("get", "/api/v1/progress/weak-topics"),
    ("get", "/api/v1/mistakes"),
    ("patch", "/api/v1/mistakes/{mistake_id}"),
    ("get", "/api/v1/analytics"),
]
PUBLIC = {"/api/v1/health", "/api/v1/docs", "/api/v1/openapi.json", "/docs/oauth2-redirect",
          "/api/v1/files/{token}"} | {
    f"/api/v1/auth/{p}" for p in
    ("register", "verify-email", "login", "forgot-password", "reset-password")}
IDS = ("session_id", "doc_id", "folder_id", "provider_id", "conversation_id", "course_id", "lesson_id",
       "exercise_id", "assessment_id", "card_id", "plan_id", "study_session_id", "notification_id", "mistake_id", "export_id")
KEY = "sk-test-SECRET-access-0000"


@pytest.fixture(autouse=True)
def mock_http(monkeypatch):
    monkeypatch.setattr(gateway, "TRANSPORT", httpx.MockTransport(
        lambda r: httpx.Response(200, json={"data": [{"id": "m"}]})))


def fill(path: str, ids: dict[str, str] | None = None) -> str:
    path = path.replace("{task_type}", "rag_answer")
    for k in IDS:
        path = path.replace("{" + k + "}", (ids or {}).get(k, X))
    return path


@pytest.mark.parametrize("method,path", PRIVATE)
def test_private_routes_need_session(method, path):
    assert getattr(TestClient(app), method)(fill(path)).status_code == 401


def test_every_private_route_is_covered():
    # app.routes hides included routers in recent FastAPI; the OpenAPI schema lists them all.
    routes = {(m, p) for p, ops in app.openapi()["paths"].items() for m in ops}
    assert len(routes) > 60
    missing = {r for r in routes if r[1] not in PUBLIC} - set(PRIVATE)
    assert missing == set(), "add new private routes to PRIVATE"
    assert set(PRIVATE) <= routes, "PRIVATE lists a route that no longer exists"


def bob_world(bob) -> dict[str, str]:
    """One object of every kind, owned by Bob."""
    doc = bob.post("/api/v1/documents", files={"file": ("b.pdf", files.pdf(["Bob secret"]))}).json()
    folder = bob.post("/api/v1/folders", json={"name": "Bob"}).json()
    sid = bob.get("/api/v1/auth/sessions").json()[0]["id"]
    pid = bob.post("/api/v1/ai/providers", json={"provider": "openai", "api_key": KEY}).json()["id"]
    card = bob.post("/api/v1/flashcards", json={"question": "Bob Q", "answer": "Bob A"}).json()
    export = bob.post("/api/v1/account/exports").json()
    with SessionLocal() as db:
        uid = db.scalar(select(User.id).where(User.email == "bob@example.com"))
        conv = Conversation(user_id=uid, title="Bob chat")
        co = Course(user_id=uid, title="Bob course", status="ready")
        db.add_all([conv, co])
        db.flush()
        m = CourseModule(course_id=co.id, title="M", position=1)
        db.add(m)
        db.flush()
        les = Lesson(module_id=m.id, title="L", position=1, status="ready")
        db.add(les)
        db.flush()
        ex = Exercise(user_id=uid, lesson_id=les.id, statement="2+2", difficulty=1, exercise_type="calculation",
                      validation_status="validated", solution={"answer": 4})
        a = Assessment(user_id=uid, mode="learning", scoring_rules={"points_by_difficulty": {"1": 1}})
        plan = StudyPlan(user_id=uid, course_id=co.id, exam_date=now().date() + timedelta(9), daily_minutes=30,
                         settings={"weekdays": list(range(7))})
        db.add_all([ex, a, plan])
        db.flush()
        t = ExerciseAttempt(exercise_id=ex.id, user_id=uid, answer={"value": 5}, score=0, feedback={})
        st = StudySession(study_plan_id=plan.id, user_id=uid, scheduled_at=now(), duration_minutes=30,
                          activity_type="study")
        n = UserNotification(user_id=uid, title="t", content="c", scheduled_at=now() - timedelta(1))
        db.add_all([AssessmentItem(assessment_id=a.id, position=0, exercise_id=ex.id), t, st, n])
        db.flush()
        mi = UserMistake(user_id=uid, exercise_attempt_id=t.id, error_category="concept")
        db.add(mi)
        db.commit()
        return {"doc_id": doc["id"], "folder_id": folder["id"], "session_id": sid, "provider_id": pid,
                "conversation_id": str(conv.id), "course_id": str(co.id), "lesson_id": str(les.id),
                "exercise_id": str(ex.id), "assessment_id": str(a.id), "card_id": card["id"],
                "plan_id": str(plan.id), "study_session_id": str(st.id), "notification_id": str(n.id),
                "mistake_id": str(mi.id), "export_id": export["id"]}


BODIES = {
    ("post", "/api/v1/documents/{doc_id}/versions"): {"files": {"file": ("a.pdf", files.pdf(["Alice"]))}},
    ("patch", "/api/v1/folders/{folder_id}"): {"json": {"name": "x"}},
    ("patch", "/api/v1/documents/{doc_id}"): {"json": {"filename": "x"}},
    ("post", "/api/v1/courses/{course_id}/modules"): {"json": {"title": "x"}},
    ("post", "/api/v1/lessons/{lesson_id}/explain"): {"json": {"level": "intermediate"}},
    ("post", "/api/v1/assessments/{assessment_id}/answer"): {"json": {"exercise_id": X}},
    ("post", "/api/v1/flashcards/{card_id}/review"): {"json": {"rating": 3}},
    ("patch", "/api/v1/mistakes/{mistake_id}"): {"json": {"status": "resolved"}},
}


def test_cannot_touch_other_users_objects(alice, bob):
    """Alice gets 404 on every route that names one of Bob's objects, and Bob's data is unchanged."""
    ids = bob_world(bob)
    for method, path in PRIVATE:
        if "{" not in path or path.endswith("{task_type}"):
            continue
        kw = BODIES.get((method, path), {"json": {}} if method in ("post", "patch", "put") else {})
        r = getattr(alice, method)(fill(path, ids), **kw)
        assert r.status_code == 404, (method, path, r.status_code, r.text[:200])
    # Bob's objects are untouched.
    assert bob.get(f"/api/v1/documents/{ids['doc_id']}").json()["filename"] == "b.pdf"
    assert bob.get("/api/v1/auth/me").status_code == 200
    assert len(bob.get("/api/v1/folders").json()) == 1
    assert bob.get(f"/api/v1/study-plans/{ids['plan_id']}").json()["sessions"][0]["status"] == "planned"
    assert bob.get("/api/v1/mistakes").json()[0]["status"] == "open"
    assert len(bob.get("/api/v1/flashcards").json()) == 1
    assert bob.get(f"/api/v1/account/exports/{ids['export_id']}").status_code == 200


def test_other_users_ids_in_bodies_and_queries(alice, bob):
    ids = bob_world(bob)
    les, co, doc = ids["lesson_id"], ids["course_id"], ids["doc_id"]
    calls = [
        ("post", "/api/v1/exercises/generate", {"json": {"lesson_id": les}}),
        ("post", "/api/v1/assessments", {"json": {"mode": "learning", "lesson_id": les}}),
        ("post", "/api/v1/assessments", {"json": {"mode": "learning", "course_id": co}}),
        ("post", "/api/v1/assessments", {"json": {"mode": "learning", "exercise_ids": [ids["exercise_id"]]}}),
        ("post", "/api/v1/flashcards/generate", {"json": {"lesson_id": les}}),
        ("post", "/api/v1/flashcards", {"json": {"question": "q", "answer": "a", "lesson_id": les}}),
        ("get", f"/api/v1/flashcards?course_id={co}", {}),
        ("get", f"/api/v1/flashcards/due?lesson_id={les}", {}),
        ("get", f"/api/v1/flashcards/export?course_id={co}", {}),
        ("post", "/api/v1/study-plans", {"json": {"course_id": co, "daily_minutes": 30,
                                                   "exam_date": (now().date() + timedelta(9)).isoformat()}}),
        ("post", "/api/v1/courses/generate", {"json": {"document_ids": [doc]}}),
    ]
    for method, url, kw in calls:
        r = getattr(alice, method)(url, **kw)
        assert r.status_code == 404, (method, url, r.status_code, r.text[:200])
    assert alice.get(f"/api/v1/exercises?lesson_id={les}").json() == []


def test_revision_lists_are_own_only(alice, bob):
    bob_world(bob)
    for url in ("/api/v1/flashcards", "/api/v1/flashcards/due", "/api/v1/study-plans", "/api/v1/mistakes",
                "/api/v1/notifications", "/api/v1/progress/weak-topics", "/api/v1/assessments",
                "/api/v1/exercises", "/api/v1/courses", "/api/v1/conversations",
                "/api/v1/account/exports"):
        body = alice.get(url).json()
        assert body in ([], {"items": []}) or body.get("items") == [], (url, body)
    assert alice.get("/api/v1/ai/providers").json()["configured"] == []
    assert alice.get("/api/v1/study-sessions/today").json() == {"sessions": [], "due_flashcards": 0}
    o = alice.get("/api/v1/progress/overview").json()
    assert o["courses"] == [] and o["open_mistakes"] == 0 and o["reviews"] == 0
    assert alice.get("/api/v1/flashcards/export").text.count("\n") == 3  # header only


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
