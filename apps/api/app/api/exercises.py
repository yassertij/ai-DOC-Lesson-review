"""Exercise and assessment routes (spec §8.6) plus the lesson quiz (spec §8.5)."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.assistant import ai_errors
from app.api.deps import Current, current
from app.api.learning import own_course, own_lesson
from app.db import get_db
from app.exercises import assessment as asm
from app.exercises import engine
from app.revision import progress
from app.models import Assessment, Exercise, ExerciseAttempt, aware, now

router = APIRouter(tags=["exercises"])
Type = Literal["mcq", "true_false", "open", "calculation", "completion"]
Answer = int | bool | float | str | list[str] | None


class GenerateIn(BaseModel):
    lesson_id: uuid.UUID
    count: int = Field(5, ge=1, le=10)
    difficulty: int | None = Field(None, ge=1, le=5)
    types: list[Type] | None = None


class SubmitIn(BaseModel):
    answer: Answer = None


class ReportIn(BaseModel):
    reason: str = Field("", max_length=1000)


class AssessmentIn(BaseModel):
    mode: Literal["learning", "training", "exam"]
    exercise_ids: list[uuid.UUID] | None = Field(None, max_length=100)
    lesson_id: uuid.UUID | None = None
    course_id: uuid.UUID | None = None
    count: int = Field(10, ge=1, le=100)
    duration_seconds: int | None = Field(None, ge=60, le=4 * 3600)
    points_by_difficulty: dict[Literal["1", "2", "3", "4", "5"], float] = Field(default_factory=dict)

    @model_validator(mode="after")
    def exam_needs_time(self):
        if self.mode == "exam" and not self.duration_seconds:
            raise ValueError("exam mode needs duration_seconds")
        if any(v < 0 or v > 100 for v in self.points_by_difficulty.values()):
            raise ValueError("points must be between 0 and 100")
        return self


class AnswerIn(BaseModel):
    exercise_id: uuid.UUID
    answer: Answer = None


class QuizIn(BaseModel):
    count: int = Field(5, ge=1, le=10)


def own_ex(db: Session, uid: uuid.UUID, eid: uuid.UUID) -> Exercise:
    e = db.get(Exercise, eid)
    if not e or e.user_id != uid:
        raise HTTPException(404, "Not found")
    return e


def own_asm(db: Session, uid: uuid.UUID, aid: uuid.UUID) -> Assessment:
    a = db.get(Assessment, aid)
    if not a or a.user_id != uid:
        raise HTTPException(404, "Not found")
    asm.expire_if_due(db, a)
    return a


def gen(db, uid, lesson, course, count, difficulty=None, types=None):
    try:
        return ai_errors(engine.generate, db, uid, lesson, course, count, difficulty, types)
    except engine.NoExercises:
        raise HTTPException(409, "NO_SOURCES")
    except ValueError as e:
        raise HTTPException(502, str(e))


# ---------- exercises ----------

@router.post("/exercises/generate")
def generate(body: GenerateIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    lesson, course = own_lesson(db, c.user.id, body.lesson_id)
    out = gen(db, c.user.id, lesson, course, body.count, body.difficulty, body.types)
    reasons: dict[str, int] = {}
    for e in out:
        if e.validation_status != "validated":
            r = (e.source_metadata or {}).get("reason") or "UNKNOWN"
            reasons[r] = reasons.get(r, 0) + 1
    return {"validated": [engine.public(e) for e in out if e.validation_status == "validated"],
            "rejected": sum(reasons.values()), "rejection_reasons": reasons}


@router.get("/exercises")
def list_exercises(lesson_id: uuid.UUID | None = None, include_unvalidated: bool = False,
                   c: Current = Depends(current), db: Session = Depends(get_db)):
    q = select(Exercise).where(Exercise.user_id == c.user.id)
    if lesson_id:
        q = q.where(Exercise.lesson_id == lesson_id)
    if not include_unvalidated:  # spec §8.6: validated only by default
        q = q.where(Exercise.validation_status == "validated")
    return [engine.public(e) for e in db.scalars(q.order_by(Exercise.difficulty, Exercise.created_at))]


@router.get("/exercises/{exercise_id}")
def get_exercise(exercise_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    return engine.public(own_ex(db, c.user.id, exercise_id))


@router.get("/exercises/{exercise_id}/hints")
def hints(exercise_id: uuid.UUID, n: int = Query(1, ge=1, le=3), c: Current = Depends(current),
          db: Session = Depends(get_db)):
    return {"hints": own_ex(db, c.user.id, exercise_id).solution.get("hints", [])[:n]}


@router.post("/exercises/{exercise_id}/submit")
def submit(exercise_id: uuid.UUID, body: SubmitIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    ex = own_ex(db, c.user.id, exercise_id)
    if ex.validation_status != "validated":
        raise HTTPException(409, "NOT_VALIDATED")
    try:
        score, fb = ai_errors(engine.grade, db, c.user.id, ex, body.answer, asm.course_lang(db, ex))
    except ValueError as e:
        raise HTTPException(502, str(e))
    t = ExerciseAttempt(exercise_id=ex.id, user_id=c.user.id, answer={"value": body.answer},
                        score=score, feedback=fb)
    db.add(t)
    progress.record(db, c.user.id, ex, t)
    return fb


@router.get("/exercises/{exercise_id}/feedback")
def feedback(exercise_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    ex = own_ex(db, c.user.id, exercise_id)
    t = db.scalar(select(ExerciseAttempt).where(
        ExerciseAttempt.exercise_id == ex.id, ExerciseAttempt.user_id == c.user.id,
        ExerciseAttempt.assessment_id.is_(None)).order_by(ExerciseAttempt.created_at.desc()))
    if not t:
        raise HTTPException(404, "No attempt yet")
    return {"answer": t.answer["value"], **t.feedback}


@router.post("/exercises/{exercise_id}/report")
def report_exercise(exercise_id: uuid.UUID, body: ReportIn, c: Current = Depends(current),
                    db: Session = Depends(get_db)):
    ex = own_ex(db, c.user.id, exercise_id)
    ex.validation_status = "reported"  # no longer served (spec §4.6)
    ex.source_metadata = {**(ex.source_metadata or {}), "report": body.reason}
    db.commit()
    return {"status": ex.validation_status}


# ---------- assessments ----------

def state(db: Session, a: Assessment) -> dict:
    exs = asm.items(db, a)
    tries = {t.exercise_id: t for t in db.scalars(select(ExerciseAttempt).where(
        ExerciseAttempt.assessment_id == a.id).order_by(ExerciseAttempt.created_at))}
    left = max(0, int((aware(a.deadline_at) - now()).total_seconds())) if a.deadline_at else None
    return {"id": a.id, "mode": a.mode, "status": a.status, "duration_seconds": a.duration_seconds,
            "remaining_seconds": left, "scoring_rules": a.scoring_rules, "items": [
                {**engine.public(e), "answered": e.id in tries,
                 **({"feedback": tries[e.id].feedback} if a.mode == "learning" and e.id in tries else {})}
                for e in exs]}


@router.post("/assessments", status_code=201)
def create_assessment(body: AssessmentIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    if body.lesson_id:
        own_lesson(db, c.user.id, body.lesson_id)
    if body.course_id:
        own_course(db, c.user.id, body.course_id)
    try:
        exs = asm.pick(db, c.user.id, body.exercise_ids, body.lesson_id, body.course_id, body.count)
    except LookupError:
        raise HTTPException(404, "Not found")
    if not exs:
        raise HTTPException(409, "NO_EXERCISES")
    a = asm.create(db, c.user.id, body.mode, exs, body.duration_seconds, body.points_by_difficulty)
    return state(db, a)


@router.get("/assessments")
def list_assessments(c: Current = Depends(current), db: Session = Depends(get_db)):
    rows = db.scalars(select(Assessment).where(Assessment.user_id == c.user.id)
                      .order_by(Assessment.created_at.desc()).limit(100))
    return [{"id": a.id, "mode": a.mode, "status": a.status, "created_at": a.created_at} for a in rows]


@router.get("/assessments/{assessment_id}")
def get_assessment(assessment_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    return state(db, own_asm(db, c.user.id, assessment_id))


@router.post("/assessments/{assessment_id}/start")
def start(assessment_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    return state(db, asm.start(db, own_asm(db, c.user.id, assessment_id)))


@router.post("/assessments/{assessment_id}/answer")
def answer(assessment_id: uuid.UUID, body: AnswerIn, c: Current = Depends(current),
           db: Session = Depends(get_db)):
    a = own_asm(db, c.user.id, assessment_id)
    ex = db.get(Exercise, body.exercise_id)
    try:
        return ai_errors(asm.answer, db, c.user.id, a, body.exercise_id, body.answer, asm.course_lang(db, ex))
    except asm.Closed:
        raise HTTPException(409, "ASSESSMENT_CLOSED")
    except LookupError:
        raise HTTPException(404, "Not found")
    except ValueError as e:
        raise HTTPException(502, str(e))


@router.post("/assessments/{assessment_id}/submit")
def submit_assessment(assessment_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    a = own_asm(db, c.user.id, assessment_id)
    if a.status == "created":
        raise HTTPException(409, "NOT_STARTED")
    return asm.report(db, asm.finish(db, a))


@router.get("/assessments/{assessment_id}/report")
def report(assessment_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    a = own_asm(db, c.user.id, assessment_id)
    if a.status != "completed" and a.mode != "learning":
        raise HTTPException(409, "NOT_FINISHED")  # no answers leak before the end
    return asm.report(db, a)


@router.post("/lessons/{lesson_id}/quiz", status_code=201)
def quiz(lesson_id: uuid.UUID, body: QuizIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    """Learning-mode assessment on a lesson; generates exercises first if it has none."""
    lesson, course = own_lesson(db, c.user.id, lesson_id)
    exs = asm.pick(db, c.user.id, None, lesson.id, None, body.count)
    if not exs:
        gen(db, c.user.id, lesson, course, body.count)
        exs = asm.pick(db, c.user.id, None, lesson.id, None, body.count)
    if not exs:
        raise HTTPException(409, "NO_EXERCISES")
    a = asm.start(db, asm.create(db, c.user.id, "learning", exs, None, {}))
    return state(db, a)
