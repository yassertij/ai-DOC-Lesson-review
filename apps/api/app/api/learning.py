"""Learning routes (spec §8.5). The quiz route arrives with the exercise validation chain (Phase 6)."""
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.assistant import ai_errors
from app.api.deps import Current, current
from app.core.config import settings
from app.db import get_db
from app.learning import engine
from app.learning.schema import Level
from app.models import Course, CourseDocument, CourseModule, Lesson, LessonSource

router = APIRouter(tags=["learning"])


class GenerateIn(BaseModel):
    document_ids: list[uuid.UUID] = Field(min_length=1, max_length=20)
    language: str | None = Field(None, pattern="^(fr|en|ar)$")
    level: Level = "intermediate"


class ModuleIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)


class LevelIn(BaseModel):
    level: Level


class ReformulateIn(BaseModel):
    level: Level | None = None


def own_course(db: Session, user_id: uuid.UUID, cid: uuid.UUID) -> Course:
    c = db.get(Course, cid)
    if not c or c.user_id != user_id:
        raise HTTPException(404, "Not found")
    return c


def own_lesson(db: Session, user_id: uuid.UUID, lid: uuid.UUID) -> tuple[Lesson, Course]:
    row = db.execute(select(Lesson, Course).join(CourseModule, CourseModule.id == Lesson.module_id)
                     .join(Course, Course.id == CourseModule.course_id)
                     .where(Lesson.id == lid, Course.user_id == user_id)).first()
    if not row:
        raise HTTPException(404, "Not found")
    return row[0], row[1]


def course_out(c: Course) -> dict:
    return {"id": c.id, "title": c.title, "description": c.description, "language": c.language, "level": c.level,
            "status": c.status, "error_code": c.error_code, "created_at": c.created_at}


def lesson_brief(lesson: Lesson) -> dict:
    return {"id": lesson.id, "title": lesson.title, "position": lesson.position, "status": lesson.status,
            "level": lesson.level, "parent_lesson_id": lesson.parent_lesson_id}


@router.post("/courses/generate", status_code=202)
def generate(body: GenerateIn, bg: BackgroundTasks, c: Current = Depends(current),
             db: Session = Depends(get_db)):
    try:
        course = ai_errors(engine.queue, db, c.user.id, body.document_ids, body.language, body.level)
    except LookupError:
        raise HTTPException(404, "Not found")
    except engine.NotReady:
        raise HTTPException(409, "NOT_INDEXED")
    if settings.worker_mode == "inline":
        bg.add_task(engine.generate, course.id)
    return course_out(course)


@router.get("/courses")
def courses(c: Current = Depends(current), db: Session = Depends(get_db)):
    rows = db.scalars(select(Course).where(Course.user_id == c.user.id).order_by(Course.created_at.desc()))
    return [course_out(x) for x in rows]


@router.get("/courses/{course_id}")
def course(course_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    co = own_course(db, c.user.id, course_id)
    mods = list(db.scalars(select(CourseModule).where(CourseModule.course_id == co.id)
                           .order_by(CourseModule.position)))
    lessons = list(db.scalars(select(Lesson).where(Lesson.module_id.in_([m.id for m in mods]))
                              .order_by(Lesson.position, Lesson.created_at)))
    docs = list(db.scalars(select(CourseDocument.document_id).where(CourseDocument.course_id == co.id)))
    return {**course_out(co), "document_ids": docs, "modules": [
        {"id": m.id, "title": m.title, "position": m.position,
         "lessons": [lesson_brief(x) for x in lessons if x.module_id == m.id and not x.parent_lesson_id],
         } for m in mods]}


@router.delete("/courses/{course_id}", status_code=204)
def delete_course(course_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    db.delete(own_course(db, c.user.id, course_id))
    db.commit()


@router.post("/courses/{course_id}/modules", status_code=201)
def add_module(course_id: uuid.UUID, body: ModuleIn, c: Current = Depends(current),
               db: Session = Depends(get_db)):
    co = own_course(db, c.user.id, course_id)
    last = db.scalar(select(func.max(CourseModule.position)).where(CourseModule.course_id == co.id))
    m = CourseModule(course_id=co.id, title=body.title, position=(last or 0) + 1)
    db.add(m)
    db.commit()
    return {"id": m.id, "title": m.title, "position": m.position, "lessons": []}


@router.get("/lessons/{lesson_id}")
def lesson(lesson_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    ls, co = own_lesson(db, c.user.id, lesson_id)
    root = ls.parent_lesson_id or ls.id
    variants = db.scalars(select(Lesson).where((Lesson.id == root) | (Lesson.parent_lesson_id == root))
                          .order_by(Lesson.created_at))
    srcs = db.scalars(select(LessonSource).where(LessonSource.lesson_id == ls.id)
                      .order_by(LessonSource.page_number))
    return {**lesson_brief(ls), "course_id": co.id, "content": ls.content,
            "variants": [lesson_brief(v) for v in variants],
            "sources": [{"document_id": s.document_id, "page": s.page_number, "section": s.section_title,
                         "quote": s.quote[:400]} for s in srcs]}


@router.post("/lessons/{lesson_id}/explain")
def explain(lesson_id: uuid.UUID, body: LevelIn, c: Current = Depends(current),
            db: Session = Depends(get_db)):
    ls, co = own_lesson(db, c.user.id, lesson_id)
    return {"level": body.level, "text": ai_errors(engine.explain, db, c.user.id, ls, co, body.level)}


@router.post("/lessons/{lesson_id}/reformulate", status_code=201)
def reformulate(lesson_id: uuid.UUID, body: ReformulateIn, c: Current = Depends(current),
                db: Session = Depends(get_db)):
    ls, co = own_lesson(db, c.user.id, lesson_id)
    try:
        return lesson_brief(ai_errors(engine.reformulate, db, c.user.id, ls, co, body.level))
    except ValueError:
        raise HTTPException(502, "INVALID_LESSON")

