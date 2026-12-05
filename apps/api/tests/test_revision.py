"""Revision Engine (spec §4.7, §4.8, phase 7): FSRS, Anki CSV, deterministic planner, progress."""
import json
import random
import uuid
from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import select, update

from app.ai import gateway
from app.ai.providers import base
from app.db import SessionLocal
from app.models import (Course, CourseModule, Exercise, Lesson, LessonSource, StudySession, User, UserProgress,
                        now)
from app.revision import planner
from tests import files

KEY = "sk-test-SECRET-rev-7777"
CARDS = [
    {"question": "Where is energy released?", "answer": "mitochondria", "explanation": "e", "sources": [1]},
    {"question": "Invented?", "answer": "quantum teleportation", "sources": [1]},
    {"question": "Bad source", "answer": "mitochondria", "sources": [7]},
]


def handler(req: httpx.Request) -> httpx.Response:
    if KEY not in req.headers.get("authorization", ""):
        return httpx.Response(401)
    if req.url.path.endswith("/models"):
        return httpx.Response(200, json={"data": [{"id": "m"}]})
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"cards": CARDS})}}],
                                     "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


@pytest.fixture(autouse=True)
def mock_http(monkeypatch):
    monkeypatch.setattr(gateway, "TRANSPORT", httpx.MockTransport(handler))
    monkeypatch.setattr(base, "BACKOFF", 0)


def course_with_lessons(c, email="alice@example.com", n=3):
    """Lesson i+1 lists lesson i's concept as a prerequisite, so the order is forced."""
    doc = uuid.UUID(c.post("/api/v1/documents", files={"file": ("bio.pdf", files.pdf(["x"]))}).json()["id"])
    with SessionLocal() as db:
        uid = db.scalar(select(User.id).where(User.email == email))
        co = Course(user_id=uid, title="Bio", status="ready", language="en")
        db.add(co)
        db.flush()
        m = CourseModule(course_id=co.id, title="M", position=1)
        db.add(m)
        db.flush()
        ids = []
        for i in reversed(range(n)):  # stored in reverse: the planner must reorder by prerequisites
            les = Lesson(module_id=m.id, title=f"L{i}", position=n - i, status="ready", level="intermediate",
                         content={"key_concepts": [{"term": f"concept {i}", "definition": "d"}],
                                  "prerequisites": [f"concept {i - 1}"] if i else []})
            db.add(les)
            db.flush()
            db.add(LessonSource(lesson_id=les.id, document_id=doc, page_number=1,
                                quote="Energy is released in the mitochondria."))
            ids.insert(0, str(les.id))
        db.commit()
        return str(co.id), ids, uid


# ---------- planner (pure) ----------

def check(p: planner.Plan, today, exam, daily, weekdays, fixed, items):
    per = {}
    for s in p.sessions:
        assert today <= s.day < exam and s.day.weekday() in weekdays
        assert s.minutes > 0
        per[s.day] = per.get(s.day, 0) + s.minutes
    for d, m in per.items():
        assert m + fixed.get(d, 0) <= daily, (d, m, fixed.get(d, 0), daily)
    # prerequisites: a lesson's first session never comes before its prerequisite's last one
    seq = [s.lesson_id for s in p.sessions if s.lesson_id]
    for it in items:
        for pre in it.prereqs:
            if it.id in seq and pre in seq:
                assert seq.index(it.id) > len(seq) - 1 - seq[::-1].index(pre)
    demand = sum(m for it in items for _, m in planner.tasks_for(it))
    done = sum(s.minutes for s in p.sessions if s.lesson_id)
    assert p.deficit_minutes == demand - done


def test_planner_respects_time_in_every_case():
    rng = random.Random(7)
    for _ in range(400):
        today = date(2026, 12, 7) + timedelta(rng.randint(0, 6))
        exam = today + timedelta(rng.randint(0, 40))
        daily = rng.choice([10, 15, 25, 30, 45, 60, 90, 240])
        weekdays = set(rng.sample(range(7), rng.randint(1, 7)))
        n = rng.randint(0, 12)
        items = [planner.Item(f"l{i}", f"L{i}", rng.choice(list(planner.LEVEL)), rng.choice([0, 0.3, 0.7, 0.9]),
                              [f"l{j}" for j in range(i) if rng.random() < 0.2]) for i in range(n)]
        rng.shuffle(items)  # acyclic prerequisites, stored in any order
        fixed = {today + timedelta(k): rng.randint(0, daily + 20) for k in range(0, 40, 5)}
        cards = [today + timedelta(rng.randint(-5, 40)) for _ in range(rng.randint(0, 80))]
        a = planner.build(today, exam, daily, weekdays, items, ["l3"], cards, fixed)
        b = planner.build(today, exam, daily, weekdays, items, ["l3"], cards, fixed)
        assert a == b  # deterministic
        check(a, today, exam, daily, weekdays, fixed, items)
        if a.deficit_minutes:
            assert a.uncovered and a.daily_minutes_needed > daily or not any(
                d.weekday() in weekdays for d in (today + timedelta(k) for k in range((exam - today).days)))


def test_planner_deficit_options_and_priority():
    items = [planner.Item(f"l{i}", f"L{i}") for i in range(6)]
    p = planner.build(date(2026, 12, 7), date(2026, 12, 9), 30, set(range(7)), items)
    assert p.deficit_minutes > 0 and p.daily_minutes_needed > 30 and p.uncovered
    q = planner.build(date(2026, 12, 7), date(2026, 12, 9), p.daily_minutes_needed, set(range(7)), items)
    assert q.deficit_minutes == 0
    r = planner.build(date(2026, 12, 7), date(2026, 12, 30), 60, set(range(7)), items, ["l4"])
    assert r.sessions[0].lesson_id == "l4"


# ---------- flashcards ----------

def test_fsrs_review_and_due(alice):
    card = alice.post("/api/v1/flashcards", json={"question": "Q", "answer": "A"}).json()
    assert [x["id"] for x in alice.get("/api/v1/flashcards/due").json()] == [card["id"]]
    good = alice.post(f"/api/v1/flashcards/{card['id']}/review", json={"rating": 3}).json()
    assert good["due_at"] > card["due_at"]
    assert alice.get("/api/v1/flashcards/due").json() == []
    assert alice.post(f"/api/v1/flashcards/{card['id']}/review", json={"rating": 5}).status_code == 422
    for r in (4, 4):
        easy = alice.post(f"/api/v1/flashcards/{card['id']}/review", json={"rating": r}).json()
    assert easy["due_at"] > good["due_at"]
    assert alice.get("/api/v1/progress/overview").json()["reviews"] == 3


def test_anki_csv_round_trip(alice):
    for q, a in (("Tab\tinside", 'quote " and; semicolon'), ("ما هي الخلية؟", "وحدة الحياة")):
        alice.post("/api/v1/flashcards", json={"question": q, "answer": a, "tags": "bio"})
    out = alice.get("/api/v1/flashcards/export")
    assert out.headers["content-type"].startswith("text/tab-separated-values")
    assert out.text.startswith("#separator:tab\n#html:false\n#columns:Front\tBack\tTags\n")
    r = alice.post("/api/v1/flashcards/import", files={"file": ("a.txt", out.content)})
    assert r.json() == {"imported": 2}
    qs = sorted(x["question"] for x in alice.get("/api/v1/flashcards").json())
    assert qs == sorted(["Tab\tinside", "ما هي الخلية؟"] * 2)
    plain = "Front\tBack\tTags\nQ1\tA1\nQ2\tA2\tt\n".encode()
    assert alice.post("/api/v1/flashcards/import", files={"file": ("b.txt", plain)}).json() == {"imported": 2}
    bad = alice.post("/api/v1/flashcards/import", files={"file": ("c.txt", b"Q1\tA1\nonly-front\n")})
    assert bad.status_code == 422 and bad.json()["title"] == "BAD_ROW:2"
    assert len(alice.get("/api/v1/flashcards").json()) == 6  # nothing half-imported
    big = alice.post("/api/v1/flashcards/import", files={"file": ("d.txt", b"x" * (1024 * 1024 + 1))})
    assert big.status_code == 413


def test_generation_keeps_supported_cards_only(alice):
    _, lessons, _ = course_with_lessons(alice)
    pid = alice.post("/api/v1/ai/providers", json={"provider": "openai", "api_key": KEY}).json()["id"]
    alice.patch(f"/api/v1/ai/providers/{pid}", json={"consent": True})
    r = alice.post("/api/v1/flashcards/generate", json={"lesson_id": lessons[0]})
    assert r.status_code == 409 and r.json()["title"].startswith("NO_ROUTE")
    alice.put("/api/v1/ai/routes/flashcard_generation", json={"provider_id": pid, "model": "m"})
    r = alice.post("/api/v1/flashcards/generate", json={"lesson_id": lessons[0]}).json()
    assert r["rejected"] == 2 and [c["answer"] for c in r["cards"]] == ["mitochondria"]
    assert r["cards"][0]["sources"] == [{"document_id": r["cards"][0]["sources"][0]["document_id"], "page": 1}]
    assert KEY not in json.dumps(r)


# ---------- plans ----------

def plan_body(course, days=10, daily=60, **kw):
    return {"course_id": course, "exam_date": (now().date() + timedelta(days)).isoformat(),
            "daily_minutes": daily, **kw}


def test_plan_orders_prerequisites_and_keeps_manual_edits(alice):
    course, lessons, _ = course_with_lessons(alice)
    p = alice.post("/api/v1/study-plans", json=plan_body(course)).json()
    assert p["status"] == "ok" and p["deficit_minutes"] == 0
    seq = list(dict.fromkeys(s["lesson_id"] for s in p["sessions"] if s["lesson_id"]))
    assert seq == lessons  # L0 -> L1 -> L2 although stored in reverse
    per = {}
    for s in p["sessions"]:
        per[s["scheduled_at"][:10]] = per.get(s["scheduled_at"][:10], 0) + s["duration_minutes"]
    assert max(per.values()) <= 60
    assert len(alice.get("/api/v1/study-sessions/today").json()["sessions"]) >= 1

    first = p["sessions"][0]
    moved = (now().date() + timedelta(3)).isoformat() + "T18:00:00Z"
    e = alice.patch(f"/api/v1/study-sessions/{first['id']}", json={"scheduled_at": moved, "duration_minutes": 50}).json()
    assert e["manually_edited"] is True
    done = alice.patch(f"/api/v1/study-sessions/{p['sessions'][1]['id']}", json={"status": "done"}).json()
    assert done["manually_edited"] is False
    p2 = alice.patch(f"/api/v1/study-plans/{p['id']}", json={"daily_minutes": 55}).json()
    kept = [s for s in p2["sessions"] if s["id"] == first["id"]][0]
    assert kept["duration_minutes"] == 50 and kept["scheduled_at"].startswith(moved[:10])
    per = {}
    for s in p2["sessions"]:
        if s["status"] == "planned":
            per[s["scheduled_at"][:10]] = per.get(s["scheduled_at"][:10], 0) + s["duration_minutes"]
    assert all(v <= 55 for v in per.values())


def test_plan_insufficient_time_and_missed(alice):
    course, _, _ = course_with_lessons(alice)
    p = alice.post("/api/v1/study-plans", json=plan_body(course, days=1, daily=10)).json()
    assert p["status"] == "insufficient_time" and p["deficit_minutes"] > 0
    assert p["daily_minutes_needed"] > 10 and p["uncovered_lessons"]
    assert alice.post("/api/v1/study-plans", json=plan_body(course, days=0)).status_code == 422

    ok = alice.post("/api/v1/study-plans", json=plan_body(course)).json()
    with SessionLocal() as db:  # pretend the first sessions were yesterday
        first = uuid.UUID(ok["sessions"][0]["id"])
        db.execute(update(StudySession).where(StudySession.id == first)
                   .values(scheduled_at=now() - timedelta(days=1)))
        db.commit()
    again = alice.patch(f"/api/v1/study-plans/{ok['id']}", json={}).json()
    assert [s["status"] for s in again["sessions"] if s["id"] == str(first)] == ["missed"]
    n = alice.get("/api/v1/notifications").json()
    assert n and n[0]["title"] == "study_reminder"
    assert alice.post(f"/api/v1/notifications/{n[0]['id']}/read").json() == {"status": "read"}


# ---------- progress and mistakes ----------

def validated(uid, lesson, kind="calculation", **sol):
    with SessionLocal() as db:
        ex = Exercise(user_id=uid, lesson_id=uuid.UUID(lesson), statement="2+2?", difficulty=1,
                      exercise_type=kind, validation_status="validated",
                      solution={"answer": 4, "tolerance": 0.001, "correction": "It is 4.", "skill": "add", **sol})
        db.add(ex)
        db.commit()
        return str(ex.id)


def test_mistakes_notebook_and_mastery(alice):
    course, lessons, uid = course_with_lessons(alice)
    ex = validated(uid, lessons[0])
    alice.post(f"/api/v1/exercises/{ex}/submit", json={"answer": "5"})
    m = alice.get("/api/v1/mistakes").json()
    assert len(m) == 1 and m[0]["category"] == "calculation" and m[0]["explanation"] == "It is 4."
    alice.post(f"/api/v1/exercises/{ex}/submit", json={"answer": ""})
    m = alice.get("/api/v1/mistakes?status=open").json()
    assert len(m) == 1 and m[0]["category"] == "not_answered"  # one open entry per exercise
    assert alice.get("/api/v1/progress/weak-topics").json()[0]["lesson_id"] == lessons[0]
    alice.post(f"/api/v1/exercises/{ex}/submit", json={"answer": "4"})
    assert alice.get("/api/v1/mistakes?status=open").json() == []
    assert alice.get("/api/v1/mistakes?status=resolved").json()[0]["exercise_id"] == ex
    pc = alice.get(f"/api/v1/progress/courses/{course}").json()
    row = [x for x in pc["lessons"] if x["lesson_id"] == lessons[0]][0]
    assert row["attempts"] == 3 and row["mastery"] == pytest.approx(0.3)
    assert alice.patch(f"/api/v1/mistakes/{m[0]['id'] if m else alice.get('/api/v1/mistakes').json()[0]['id']}",
                       json={"status": "reviewed"}).json() == {"status": "reviewed"}
    a = alice.get("/api/v1/analytics").json()
    assert a["days"][-1]["attempts"] == 3


def test_exam_progress_counted_once_at_the_end(alice):
    _, lessons, uid = course_with_lessons(alice)
    ex = validated(uid, lessons[1])
    a = alice.post("/api/v1/assessments", json={"mode": "exam", "exercise_ids": [ex], "duration_seconds": 600}).json()
    alice.post(f"/api/v1/assessments/{a['id']}/start")
    for v in ("1", "2", "4"):
        alice.post(f"/api/v1/assessments/{a['id']}/answer", json={"exercise_id": ex, "answer": v})
    with SessionLocal() as db:
        assert db.scalar(select(UserProgress).where(UserProgress.lesson_id == uuid.UUID(lessons[1]))) is None
    alice.post(f"/api/v1/assessments/{a['id']}/submit")
    with SessionLocal() as db:
        p = db.scalar(select(UserProgress).where(UserProgress.lesson_id == uuid.UUID(lessons[1])))
        assert (p.attempts_count, p.mastery_score) == (1, 1.0)
    assert alice.get("/api/v1/mistakes").json() == []
