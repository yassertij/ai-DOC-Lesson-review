"""Glue between the database and the pure planner (spec §4.8)."""
import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (Course, CourseModule, Flashcard, Lesson, StudyPlan, StudySession, UserNotification,
                        UserProgress, aware)
from app.rag.text import normalise
from app.revision import planner

START = time(8, 0)  # sessions are laid out from 08:00 UTC; the day is what matters


def course_lessons(db: Session, course: Course) -> list[Lesson]:
    return list(db.scalars(select(Lesson).join(CourseModule, CourseModule.id == Lesson.module_id)
                           .where(CourseModule.course_id == course.id, Lesson.parent_lesson_id.is_(None))
                           .order_by(CourseModule.position, Lesson.position)))


def items(db: Session, plan: StudyPlan, lessons: list[Lesson], studied: set) -> list[planner.Item]:
    mastery = {p.lesson_id: p.mastery_score for p in db.scalars(
        select(UserProgress).where(UserProgress.user_id == plan.user_id, UserProgress.course_id == plan.course_id))}
    names = {les.id: {normalise(les.title).strip()} | {normalise(c.get("term", "")).strip()
             for c in (les.content or {}).get("key_concepts", [])} - {""} for les in lessons}
    out = []
    for les in lessons:
        pre = [normalise(p).strip() for p in (les.content or {}).get("prerequisites", [])]
        deps = [str(o.id) for o in lessons if o.id != les.id and any(p and p in names[o.id] for p in pre)]
        m = mastery.get(les.id, 0.0)
        if les.id in studied:  # studied but not yet practised: only the exercises are left
            m = max(m, 0.5)
        out.append(planner.Item(str(les.id), les.title, les.level or "intermediate", m, deps))
    return out


def rebuild(db: Session, plan: StudyPlan, today: date) -> planner.Plan:
    """Missed sessions are marked, unedited future sessions are replaced, manual ones are kept and
    their minutes taken off the daily budget."""
    rows = list(db.scalars(select(StudySession).where(StudySession.study_plan_id == plan.id)))
    for s in rows:
        if s.status == "planned" and aware(s.scheduled_at).date() < today:
            s.status = "missed"
    for s in rows:
        if s.status == "planned" and not s.manually_edited and aware(s.scheduled_at).date() >= today:
            db.delete(s)
    keep = [s for s in rows if s.manually_edited and s.status == "planned" and aware(s.scheduled_at).date() >= today]
    fixed = Counter()
    for s in keep:
        fixed[aware(s.scheduled_at).date()] += s.duration_minutes
    studied = {s.lesson_id for s in rows if s.status == "done" and s.activity_type == "study"}

    lessons = course_lessons(db, db.get(Course, plan.course_id))
    ids = [les.id for les in lessons]
    due = [max(today, aware(d).date()) for d in db.scalars(select(Flashcard.due_at).where(
        Flashcard.user_id == plan.user_id, Flashcard.lesson_id.in_(ids), Flashcard.due_at < day_start(plan.exam_date)))]
    cfg = plan.settings
    p = planner.build(today, plan.exam_date, plan.daily_minutes, set(cfg["weekdays"]),
                      items(db, plan, lessons, studied), cfg.get("priority", []), due, dict(fixed))

    offset: dict[date, int] = defaultdict(int, fixed)
    for s in p.sessions:
        at = day_start(s.day, START) + timedelta(minutes=offset[s.day])
        offset[s.day] += s.minutes
        db.add(StudySession(study_plan_id=plan.id, user_id=plan.user_id, scheduled_at=at,
                            lesson_id=_uuid(s.lesson_id), duration_minutes=s.minutes, activity_type=s.activity))
    plan.status = "insufficient_time" if p.deficit_minutes else "ok"
    plan.deficit_minutes = p.deficit_minutes
    plan.settings = {**cfg, "uncovered": p.uncovered, "daily_minutes_needed": p.daily_minutes_needed}

    # Reminders (spec phase 7): one per study day, shown in the app on that day.
    db.execute(delete(UserNotification).where(UserNotification.study_plan_id == plan.id,
                                              UserNotification.status == "pending"))
    per_day = Counter()
    for s in p.sessions:
        per_day[s.day] += s.minutes
    for d in keep:
        per_day[aware(d.scheduled_at).date()] += d.duration_minutes
    for d, mins in sorted(per_day.items()):
        db.add(UserNotification(user_id=plan.user_id, study_plan_id=plan.id, title="study_reminder",
                                content=f"{mins}", scheduled_at=day_start(d)))
    db.commit()
    return p


def day_start(d: date, t: time = time(0, 0)) -> datetime:
    return datetime.combine(d, t, timezone.utc)


def _uuid(s: str | None) -> uuid.UUID | None:
    return uuid.UUID(s) if s else None
