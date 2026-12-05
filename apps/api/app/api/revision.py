"""Flashcards, study plans, progress and mistakes (spec §8.7, §8.8)."""
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.assistant import ai_errors
from app.api.deps import Current, current
from app.api.learning import own_course, own_lesson
from app.db import get_db
from app.exercises.engine import NoExercises
from app.models import (Course, CourseModule, Exercise, ExerciseAttempt, Flashcard, FlashcardReview, Lesson,
                        StudyPlan, StudySession, UserMistake, UserNotification, UserProgress, aware, now)
from app.revision import cards, service

router = APIRouter(tags=["revision"])
IMPORT_LIMIT = 1024 * 1024


def today() -> date:
    return now().date()


def own(db: Session, model, uid: uuid.UUID, oid: uuid.UUID):
    o = db.get(model, oid)
    if not o or o.user_id != uid:
        raise HTTPException(404, "Not found")
    return o


def lesson_ids(db: Session, course_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(select(Lesson.id).join(CourseModule, CourseModule.id == Lesson.module_id)
                           .where(CourseModule.course_id == course_id)))


# ---------- flashcards ----------

class GenIn(BaseModel):
    lesson_id: uuid.UUID
    count: int = Field(10, ge=1, le=30)


class CardIn(BaseModel):
    question: str = Field(min_length=1, max_length=cards.MAX_FIELD)
    answer: str = Field(min_length=1, max_length=cards.MAX_FIELD)
    explanation: str | None = Field(None, max_length=cards.MAX_FIELD)
    tags: str | None = Field(None, max_length=500)
    lesson_id: uuid.UUID | None = None


class ReviewIn(BaseModel):
    rating: Literal[1, 2, 3, 4]  # Again, Hard, Good, Easy


def card_out(c: Flashcard) -> dict:
    return {"id": c.id, "lesson_id": c.lesson_id, "question": c.question, "answer": c.answer,
            "explanation": c.explanation, "tags": c.tags, "due_at": aware(c.due_at),
            "state": c.fsrs_state.get("state"), "sources": [{k: v for k, v in s.items() if k != "quote"}
                                                           for s in (c.source_metadata or {}).get("sources", [])]}


def card_query(db, uid, lesson_id, course_id):
    q = select(Flashcard).where(Flashcard.user_id == uid)
    if lesson_id:
        own_lesson(db, uid, lesson_id)
        q = q.where(Flashcard.lesson_id == lesson_id)
    elif course_id:
        own_course(db, uid, course_id)
        q = q.where(Flashcard.lesson_id.in_(lesson_ids(db, course_id)))
    return q


@router.post("/flashcards/generate", status_code=201)
def generate(body: GenIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    lesson, course = own_lesson(db, c.user.id, body.lesson_id)
    try:
        out, rejected = ai_errors(cards.generate, db, c.user.id, lesson, course, body.count)
    except NoExercises:
        raise HTTPException(409, "NO_SOURCES")
    except ValueError as e:
        raise HTTPException(502, str(e))
    return {"cards": [card_out(x) for x in out], "rejected": rejected}


@router.post("/flashcards", status_code=201)
def create(body: CardIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    if body.lesson_id:
        own_lesson(db, c.user.id, body.lesson_id)
    fc = cards.new_card(user_id=c.user.id, **body.model_dump())
    db.add(fc)
    db.commit()
    return card_out(fc)


@router.get("/flashcards")
def list_cards(lesson_id: uuid.UUID | None = None, course_id: uuid.UUID | None = None,
               c: Current = Depends(current), db: Session = Depends(get_db)):
    q = card_query(db, c.user.id, lesson_id, course_id)
    return [card_out(x) for x in db.scalars(q.order_by(Flashcard.created_at).limit(2000))]


@router.get("/flashcards/due")
def due(lesson_id: uuid.UUID | None = None, course_id: uuid.UUID | None = None,
        limit: int = Query(50, ge=1, le=500), c: Current = Depends(current), db: Session = Depends(get_db)):
    q = card_query(db, c.user.id, lesson_id, course_id).where(Flashcard.due_at <= now())
    return [card_out(x) for x in db.scalars(q.order_by(Flashcard.due_at).limit(limit))]


@router.get("/flashcards/export")
def export(course_id: uuid.UUID | None = None, c: Current = Depends(current), db: Session = Depends(get_db)):
    rows = db.scalars(card_query(db, c.user.id, None, course_id).order_by(Flashcard.created_at))
    return Response(cards.export_csv(list(rows)), media_type="text/tab-separated-values; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="docuai-flashcards.txt"'})


@router.post("/flashcards/import", status_code=201)
async def import_cards(file: UploadFile = File(...), c: Current = Depends(current), db: Session = Depends(get_db)):
    data = await file.read(IMPORT_LIMIT + 1)
    if len(data) > IMPORT_LIMIT:
        raise HTTPException(413, "FILE_TOO_LARGE")
    try:
        rows = cards.parse_csv(data.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise HTTPException(422, "NOT_UTF8")
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.add_all(cards.new_card(user_id=c.user.id, question=q, answer=a, tags=t or None) for q, a, t in rows)
    db.commit()
    return {"imported": len(rows)}


@router.post("/flashcards/{card_id}/review")
def review(card_id: uuid.UUID, body: ReviewIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    return card_out(cards.review(db, own(db, Flashcard, c.user.id, card_id), body.rating))


@router.delete("/flashcards/{card_id}", status_code=204)
def delete_card(card_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    db.delete(own(db, Flashcard, c.user.id, card_id))
    db.commit()


# ---------- study plans ----------

def weekdays_ok(v: list[int] | None) -> list[int] | None:
    if v is not None and any(d not in range(7) for d in v):
        raise ValueError("weekdays are 0 (Monday) to 6 (Sunday)")
    return sorted(set(v)) if v is not None else v


class PlanIn(BaseModel):
    course_id: uuid.UUID
    exam_date: date
    daily_minutes: int = Field(ge=10, le=720)
    weekdays: list[int] = Field(default_factory=lambda: list(range(7)), min_length=1, max_length=7)
    priority_lessons: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    level: Literal["very_simple", "intermediate", "university", "advanced"] = "intermediate"
    target_percent: int = Field(70, ge=0, le=100)

    _days = field_validator("weekdays")(lambda v: weekdays_ok(v))


class PlanPatch(BaseModel):
    exam_date: date | None = None
    daily_minutes: int | None = Field(None, ge=10, le=720)
    weekdays: list[int] | None = Field(None, min_length=1, max_length=7)
    priority_lessons: list[uuid.UUID] | None = Field(None, max_length=200)

    _days = field_validator("weekdays")(lambda v: weekdays_ok(v))


def check_exam(d: date) -> None:
    if not today() < d <= today() + timedelta(days=730):
        raise HTTPException(422, "EXAM_DATE_OUT_OF_RANGE")


def plan_out(db: Session, p: StudyPlan) -> dict:
    rows = db.scalars(select(StudySession).where(StudySession.study_plan_id == p.id).order_by(StudySession.scheduled_at))
    return {"id": p.id, "course_id": p.course_id, "exam_date": p.exam_date, "daily_minutes": p.daily_minutes,
            "weekdays": p.settings["weekdays"], "priority_lessons": p.settings.get("priority", []),
            "status": p.status, "deficit_minutes": p.deficit_minutes,
            "daily_minutes_needed": p.settings.get("daily_minutes_needed"),
            "uncovered_lessons": p.settings.get("uncovered", []),
            "sessions": [session_out(s) for s in rows]}


def session_out(s: StudySession) -> dict:
    return {"id": s.id, "study_plan_id": s.study_plan_id, "lesson_id": s.lesson_id,
            "scheduled_at": aware(s.scheduled_at), "duration_minutes": s.duration_minutes,
            "activity_type": s.activity_type, "status": s.status, "manually_edited": s.manually_edited}


def priority(db, course_id, ids):
    allowed = {str(x) for x in lesson_ids(db, course_id)}
    return [str(x) for x in ids if str(x) in allowed]


@router.get("/study-plans")
def list_plans(c: Current = Depends(current), db: Session = Depends(get_db)):
    rows = db.scalars(select(StudyPlan).where(StudyPlan.user_id == c.user.id).order_by(StudyPlan.created_at.desc()))
    return [{"id": p.id, "course_id": p.course_id, "exam_date": p.exam_date, "status": p.status} for p in rows]


@router.post("/study-plans", status_code=201)
def create_plan(body: PlanIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    own_course(db, c.user.id, body.course_id)
    check_exam(body.exam_date)
    p = StudyPlan(user_id=c.user.id, course_id=body.course_id, exam_date=body.exam_date,
                  daily_minutes=body.daily_minutes, settings={
                      "weekdays": body.weekdays, "priority": priority(db, body.course_id, body.priority_lessons),
                      "level": body.level, "target_percent": body.target_percent})
    db.add(p)
    db.flush()
    service.rebuild(db, p, today())
    return plan_out(db, p)


@router.get("/study-plans/{plan_id}")
def get_plan(plan_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    return plan_out(db, own(db, StudyPlan, c.user.id, plan_id))


@router.patch("/study-plans/{plan_id}")
def patch_plan(plan_id: uuid.UUID, body: PlanPatch, c: Current = Depends(current), db: Session = Depends(get_db)):
    """Changes settings and regenerates; manually edited sessions are kept (spec §4.8)."""
    p = own(db, StudyPlan, c.user.id, plan_id)
    if body.exam_date:
        check_exam(body.exam_date)
        p.exam_date = body.exam_date
    if body.daily_minutes:
        p.daily_minutes = body.daily_minutes
    s = dict(p.settings)
    if body.weekdays:
        s["weekdays"] = body.weekdays
    if body.priority_lessons is not None:
        s["priority"] = priority(db, p.course_id, body.priority_lessons)
    p.settings = s
    service.rebuild(db, p, today())
    return plan_out(db, p)


@router.delete("/study-plans/{plan_id}", status_code=204)
def delete_plan(plan_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    db.delete(own(db, StudyPlan, c.user.id, plan_id))
    db.commit()


class SessionPatch(BaseModel):
    scheduled_at: datetime | None = None
    duration_minutes: int | None = Field(None, ge=5, le=720)
    activity_type: Literal["study", "exercises", "review", "flashcards"] | None = None
    status: Literal["planned", "done", "skipped"] | None = None


@router.patch("/study-sessions/{study_session_id}")
def patch_session(study_session_id: uuid.UUID, body: SessionPatch, c: Current = Depends(current),
                  db: Session = Depends(get_db)):
    s = own(db, StudySession, c.user.id, study_session_id)
    edits = body.model_dump(exclude_unset=True, exclude_none=True)
    for k, v in edits.items():
        setattr(s, k, v)
    if set(edits) - {"status"}:
        s.manually_edited = True  # never overwritten by a regeneration
    db.commit()
    return session_out(s)


@router.get("/study-sessions/today")
def sessions_today(c: Current = Depends(current), db: Session = Depends(get_db)):
    start = service.day_start(today())
    rows = db.scalars(select(StudySession).where(
        StudySession.user_id == c.user.id, StudySession.scheduled_at >= start,
        StudySession.scheduled_at < start + timedelta(days=1)).order_by(StudySession.scheduled_at))
    n = db.scalar(select(func.count()).select_from(Flashcard).where(
        Flashcard.user_id == c.user.id, Flashcard.due_at <= now()))
    return {"sessions": [session_out(s) for s in rows], "due_flashcards": n}


@router.get("/notifications")
def notifications(c: Current = Depends(current), db: Session = Depends(get_db)):
    rows = db.scalars(select(UserNotification).where(
        UserNotification.user_id == c.user.id, UserNotification.status == "pending",
        UserNotification.scheduled_at <= now()).order_by(UserNotification.scheduled_at.desc()).limit(50))
    return [{"id": n.id, "title": n.title, "content": n.content, "scheduled_at": aware(n.scheduled_at)} for n in rows]


@router.post("/notifications/{notification_id}/read")
def read_notification(notification_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    own(db, UserNotification, c.user.id, notification_id).status = "read"
    db.commit()
    return {"status": "read"}


# ---------- progress ----------

def course_progress(db: Session, uid: uuid.UUID, course: Course) -> dict:
    prog = {p.lesson_id: p for p in db.scalars(select(UserProgress).where(
        UserProgress.user_id == uid, UserProgress.course_id == course.id))}
    lessons = service.course_lessons(db, course)
    rows = [{"lesson_id": les.id, "title": les.title, "mastery": prog[les.id].mastery_score if les.id in prog else 0.0,
             "attempts": prog[les.id].attempts_count if les.id in prog else 0} for les in lessons]
    return {"course_id": course.id, "title": course.title, "lessons": rows,
            "mastery": round(sum(r["mastery"] for r in rows) / len(rows), 4) if rows else 0.0}


@router.get("/progress/overview")
def overview(c: Current = Depends(current), db: Session = Depends(get_db)):
    uid = c.user.id
    courses = db.scalars(select(Course).where(Course.user_id == uid).order_by(Course.created_at.desc()))
    return {"courses": [{k: v for k, v in course_progress(db, uid, co).items() if k != "lessons"} for co in courses],
            "due_flashcards": db.scalar(select(func.count()).select_from(Flashcard).where(
                Flashcard.user_id == uid, Flashcard.due_at <= now())),
            "open_mistakes": db.scalar(select(func.count()).select_from(UserMistake).where(
                UserMistake.user_id == uid, UserMistake.correction_status == "open")),
            "attempts": db.scalar(select(func.count()).select_from(ExerciseAttempt).where(ExerciseAttempt.user_id == uid)),
            "reviews": db.scalar(select(func.count()).select_from(FlashcardReview).where(FlashcardReview.user_id == uid))}


@router.get("/progress/courses/{course_id}")
def progress_course(course_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    return course_progress(db, c.user.id, own_course(db, c.user.id, course_id))


@router.get("/progress/weak-topics")
def weak_topics(threshold: float = Query(0.6, ge=0, le=1), c: Current = Depends(current),
                db: Session = Depends(get_db)):
    rows = db.execute(select(UserProgress, Lesson.title).join(Lesson, Lesson.id == UserProgress.lesson_id).where(
        UserProgress.user_id == c.user.id, UserProgress.mastery_score < threshold)
        .order_by(UserProgress.mastery_score).limit(50))
    return [{"lesson_id": p.lesson_id, "course_id": p.course_id, "title": t, "mastery": p.mastery_score,
             "attempts": p.attempts_count} for p, t in rows]


@router.get("/mistakes")
def mistakes(status: Literal["open", "reviewed", "resolved"] | None = None, c: Current = Depends(current),
             db: Session = Depends(get_db)):
    q = (select(UserMistake, ExerciseAttempt, Exercise)
         .join(ExerciseAttempt, ExerciseAttempt.id == UserMistake.exercise_attempt_id)
         .join(Exercise, Exercise.id == ExerciseAttempt.exercise_id).where(UserMistake.user_id == c.user.id))
    if status:
        q = q.where(UserMistake.correction_status == status)
    return [{"id": m.id, "exercise_id": e.id, "lesson_id": e.lesson_id, "statement": e.statement,
             "type": e.exercise_type, "answer": t.answer.get("value"), "expected": t.feedback.get("expected"),
             "category": m.error_category, "explanation": m.explanation, "status": m.correction_status,
             "at": aware(t.created_at)} for m, t, e in db.execute(q.order_by(ExerciseAttempt.created_at.desc()).limit(500))]


class MistakePatch(BaseModel):
    status: Literal["open", "reviewed", "resolved"]


@router.patch("/mistakes/{mistake_id}")
def patch_mistake(mistake_id: uuid.UUID, body: MistakePatch, c: Current = Depends(current),
                  db: Session = Depends(get_db)):
    own(db, UserMistake, c.user.id, mistake_id).correction_status = body.status
    db.commit()
    return {"status": body.status}


@router.get("/analytics")
def analytics(days: int = Query(30, ge=1, le=365), c: Current = Depends(current), db: Session = Depends(get_db)):
    since = now() - timedelta(days=days)
    per = defaultdict(lambda: {"attempts": 0, "score": 0.0, "reviews": 0})
    for at, score in db.execute(select(ExerciseAttempt.created_at, ExerciseAttempt.score).where(
            ExerciseAttempt.user_id == c.user.id, ExerciseAttempt.created_at >= since)):
        d = per[aware(at).date().isoformat()]
        d["attempts"] += 1
        d["score"] += score
    for (at,) in db.execute(select(FlashcardReview.reviewed_at).where(
            FlashcardReview.user_id == c.user.id, FlashcardReview.reviewed_at >= since)):
        per[aware(at).date().isoformat()]["reviews"] += 1
    sessions = past_sessions(db, c.user.id, since)
    return {"days": [{"date": k, "attempts": v["attempts"], "reviews": v["reviews"],
                      "avg_score": round(v["score"] / v["attempts"], 4) if v["attempts"] else None}
                     for k, v in sorted(per.items())],
            "sessions": sessions,
            "plan_adherence": round(sessions.get("done", 0) / sum(sessions.values()), 4)
            if sum(sessions.values()) else None}


def past_sessions(db: Session, uid: uuid.UUID, since: datetime) -> dict:
    rows = db.execute(select(StudySession.status, func.count()).where(
        StudySession.user_id == uid, StudySession.scheduled_at >= since, StudySession.scheduled_at < now(),
        StudySession.status != "planned").group_by(StudySession.status))
    return {s: n for s, n in rows}
