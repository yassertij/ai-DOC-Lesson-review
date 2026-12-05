"""Assessment Engine (spec §4.9): ordered validated exercises + mode + scoring + server-side timer.

learning: feedback after each answer; training: feedback only at the end; exam: shuffled order,
deadline fixed at start, answers refused after it, auto-submitted on the next request."""
import secrets
import uuid
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exercises import engine
from app.revision import progress
from app.models import (Assessment, AssessmentItem, Course, CourseModule, Exercise, ExerciseAttempt,
                        Lesson, aware, now)


class Closed(Exception):
    pass


def pick(db: Session, uid: uuid.UUID, exercise_ids: list[uuid.UUID] | None, lesson_id: uuid.UUID | None,
         course_id: uuid.UUID | None, count: int) -> list[Exercise]:
    q = select(Exercise).where(Exercise.user_id == uid, Exercise.validation_status == "validated")
    if exercise_ids:
        rows = list(db.scalars(q.where(Exercise.id.in_(exercise_ids))))
        if len(rows) != len(set(exercise_ids)):
            raise LookupError  # foreign, missing or not validated
        order = {e: i for i, e in enumerate(exercise_ids)}
        return sorted(rows, key=lambda r: order[r.id])
    if lesson_id:
        q = q.where(Exercise.lesson_id == lesson_id)
    elif course_id:
        q = q.join(Lesson, Lesson.id == Exercise.lesson_id).join(
            CourseModule, CourseModule.id == Lesson.module_id).where(CourseModule.course_id == course_id)
    return list(db.scalars(q.order_by(Exercise.difficulty, Exercise.created_at).limit(count)))


def create(db: Session, uid: uuid.UUID, mode: str, exercises: list[Exercise], duration: int | None,
           points: dict[str, float]) -> Assessment:
    if mode == "exam":
        secrets.SystemRandom().shuffle(exercises)
    a = Assessment(user_id=uid, mode=mode, duration_seconds=duration if mode == "exam" else None,
                   scoring_rules={"points_by_difficulty": {str(k): points.get(str(k), 1.0) for k in range(1, 6)}})
    db.add(a)
    db.flush()
    db.add_all(AssessmentItem(assessment_id=a.id, position=i, exercise_id=e.id) for i, e in enumerate(exercises))
    db.commit()
    return a


def items(db: Session, a: Assessment) -> list[Exercise]:
    return list(db.scalars(select(Exercise).join(AssessmentItem, AssessmentItem.exercise_id == Exercise.id)
                           .where(AssessmentItem.assessment_id == a.id).order_by(AssessmentItem.position)))


def expire_if_due(db: Session, a: Assessment) -> None:
    """Auto-submit at expiry (spec §4.9): any request after the deadline closes the exam."""
    if a.status == "in_progress" and a.deadline_at and now() >= aware(a.deadline_at):
        finish(db, a, at=aware(a.deadline_at))


def start(db: Session, a: Assessment) -> Assessment:
    if a.status == "created":
        a.status, a.started_at = "in_progress", now()
        if a.mode == "exam":
            a.deadline_at = a.started_at + timedelta(seconds=a.duration_seconds)
        db.commit()
    return a


def answer(db: Session, uid: uuid.UUID, a: Assessment, ex_id: uuid.UUID, value, lang: str | None) -> dict:
    expire_if_due(db, a)
    if a.status != "in_progress":
        raise Closed
    ex = next((e for e in items(db, a) if e.id == ex_id), None)
    if not ex:
        raise LookupError
    score, fb = engine.grade(db, uid, ex, value, lang)
    prev = db.scalar(select(ExerciseAttempt).where(ExerciseAttempt.assessment_id == a.id,
                                                   ExerciseAttempt.exercise_id == ex.id))
    if prev and a.mode != "learning":
        prev.answer, prev.score, prev.feedback, prev.created_at = {"value": value}, score, fb, now()
    else:  # learning keeps every try
        t = ExerciseAttempt(exercise_id=ex.id, user_id=uid, assessment_id=a.id,
                            answer={"value": value}, score=score, feedback=fb)
        db.add(t)
        if a.mode == "learning":
            progress.record(db, uid, ex, t)
    db.commit()
    if a.mode == "learning":
        return {"saved": True, "feedback": fb, "hints": ex.solution.get("hints", [])}
    return {"saved": True}


def finish(db: Session, a: Assessment, at=None) -> Assessment:
    if a.status != "completed":
        a.status, a.ended_at = "completed", at or now()
        db.commit()
        if a.mode != "learning":  # final answers only count once the session is over
            exs = {e.id: e for e in items(db, a)}
            for t in db.scalars(select(ExerciseAttempt).where(ExerciseAttempt.assessment_id == a.id)):
                progress.record(db, a.user_id, exs[t.exercise_id], t)
    return a


def report(db: Session, a: Assessment) -> dict:
    exs = items(db, a)
    best: dict[uuid.UUID, ExerciseAttempt] = {}
    for t in db.scalars(select(ExerciseAttempt).where(ExerciseAttempt.assessment_id == a.id)
                        .order_by(ExerciseAttempt.created_at)):
        # learning: best try counts; training/exam: there is only one (the last answer)
        if t.exercise_id not in best or t.score >= best[t.exercise_id].score:
            best[t.exercise_id] = t
    pts = a.scoring_rules["points_by_difficulty"]
    total = earned = 0.0
    by = {"difficulty": defaultdict(lambda: [0.0, 0.0]), "skill": defaultdict(lambda: [0.0, 0.0]),
          "type": defaultdict(lambda: [0.0, 0.0])}
    rows = []
    for e in exs:
        p = float(pts[str(e.difficulty)])
        t = best.get(e.id)
        s = t.score if t else 0.0
        total += p
        earned += p * s
        for k, v in (("difficulty", str(e.difficulty)), ("skill", e.solution.get("skill") or "-"),
                     ("type", e.exercise_type)):
            by[k][v][0] += p * s
            by[k][v][1] += p
        rows.append({**engine.public(e), "answered": t is not None, "answer": t.answer["value"] if t else None,
                     "score": s, "points": p, "feedback": t.feedback if t else
                     {"correct": False, "score": 0, "expected": engine.expected(e),
                      "correction": e.solution.get("correction"), "comment": "NOT_ANSWERED"}})
    duration = ((aware(a.ended_at) - aware(a.started_at)).total_seconds()
                if a.ended_at and a.started_at else None)
    return {"id": a.id, "mode": a.mode, "status": a.status, "score": round(earned, 4), "total": total,
            "percent": round(100 * earned / total, 1) if total else 0.0, "duration_seconds": duration,
            "breakdown": {k: {kk: {"earned": round(x[0], 4), "total": x[1]} for kk, x in v.items()}
                          for k, v in by.items()},
            "mistakes": [r["id"] for r in rows if r["score"] < 1], "items": rows}


def course_lang(db: Session, ex_or_none) -> str | None:
    if not ex_or_none or not ex_or_none.lesson_id:
        return None
    return db.scalar(select(Course.language).join(CourseModule, CourseModule.course_id == Course.id)
                     .join(Lesson, Lesson.module_id == CourseModule.id).where(Lesson.id == ex_or_none.lesson_id))
