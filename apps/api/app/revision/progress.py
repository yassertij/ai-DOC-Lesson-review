"""Progress (mastery per lesson) and mistakes notebook, fed by every graded attempt (spec §7.2)."""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (CourseModule, Exercise, ExerciseAttempt, Lesson, UserMistake, UserProgress, now)

ALPHA = 0.3  # weight of the newest result in the mastery moving average


def category(ex: Exercise, answer, score: float, fb: dict) -> str:
    empty = answer is None or (isinstance(answer, str) and not answer.strip()) or (
        isinstance(answer, list) and not any(str(x).strip() for x in answer))
    if empty:
        return "not_answered"
    if fb.get("comment") == "UNREADABLE_NUMBER":
        return "format"
    if ex.exercise_type == "calculation":
        return "calculation"
    return "partial" if score > 0 else "concept"


def record(db: Session, uid: uuid.UUID, ex: Exercise, attempt: ExerciseAttempt) -> None:
    """Call after the attempt is added (flushed); commits."""
    db.flush()
    if ex.lesson_id:
        course_id = db.scalar(select(CourseModule.course_id).join(Lesson, Lesson.module_id == CourseModule.id)
                              .where(Lesson.id == ex.lesson_id))
        p = db.scalar(select(UserProgress).where(UserProgress.user_id == uid,
                                                 UserProgress.lesson_id == ex.lesson_id))
        if not p:
            db.add(UserProgress(user_id=uid, course_id=course_id, lesson_id=ex.lesson_id,
                                mastery_score=attempt.score, attempts_count=1, last_activity_at=now()))
        else:
            p.mastery_score = round((1 - ALPHA) * p.mastery_score + ALPHA * attempt.score, 4)
            p.attempts_count += 1
            p.last_activity_at = now()

    open_ = list(db.scalars(select(UserMistake).join(ExerciseAttempt, ExerciseAttempt.id == UserMistake.exercise_attempt_id)
                            .where(UserMistake.user_id == uid, ExerciseAttempt.exercise_id == ex.id,
                                   UserMistake.correction_status != "resolved")))
    if attempt.score >= 0.999:
        for m in open_:
            m.correction_status = "resolved"
    else:
        cat = category(ex, attempt.answer.get("value"), attempt.score, attempt.feedback)
        why = attempt.feedback.get("correction") or attempt.feedback.get("comment")
        if open_:  # one open entry per exercise, pointing at the latest wrong attempt
            m = open_[0]
            m.exercise_attempt_id, m.error_category, m.explanation, m.correction_status = attempt.id, cat, why, "open"
        else:
            db.add(UserMistake(user_id=uid, exercise_attempt_id=attempt.id, error_category=cat, explanation=why))
    db.commit()
