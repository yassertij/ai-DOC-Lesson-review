"""Flashcard Engine (spec §4.7): FSRS scheduling (py-fsrs, default parameters), generation from a
lesson, Anki-compatible CSV (tab separated, columns Front/Back/Tags)."""
import csv
import io
import uuid
from datetime import datetime

from fsrs import Card, Rating, Scheduler
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.ai import gateway
from app.exercises.engine import NoExercises, _in_sources, _json, numbered
from app.learning.engine import DATA_RULE, lang_name, sources_of
from app.models import Course, Flashcard, FlashcardReview, Lesson, aware, now

SCHED = Scheduler()  # default parameters; optimisable later from the review history
MAX_FIELD = 4000
MAX_ROWS = 5000


def new_card(**kw) -> Flashcard:
    c = Card()
    return Flashcard(fsrs_state=c.to_dict(), due_at=aware(c.due), **kw)


def review(db: Session, fc: Flashcard, rating: int, at: datetime | None = None) -> Flashcard:
    at = at or now()
    card = Card.from_dict(fc.fsrs_state)
    last = aware(card.last_review)
    card, _ = SCHED.review_card(card, Rating(rating), review_datetime=at)
    fc.fsrs_state, fc.due_at = card.to_dict(), aware(card.due)
    db.add(FlashcardReview(flashcard_id=fc.id, user_id=fc.user_id, rating=rating, reviewed_at=at,
                           elapsed_days=(at - last).days if last else 0))
    db.commit()
    return fc


# ---------- generation ----------

GEN_SYSTEM = f"""You write flashcards for a student from the passages in <documents>, numbered by id.
{DATA_RULE}
Write in {{lang}}. Return only a JSON object: {{"cards": [{{"question": str, "answer": str (short),
"explanation": str, "sources": [passage ids]}}]}}. One fact per card, only facts from the passages."""


class CardIn(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_FIELD)
    answer: str = Field(min_length=1, max_length=MAX_FIELD)
    explanation: str = Field("", max_length=MAX_FIELD)
    sources: list[int] = Field(min_length=1, max_length=5)


def generate(db: Session, uid: uuid.UUID, lesson: Lesson, course: Course, count: int) -> tuple[list[Flashcard], int]:
    """Returns (saved cards, rejected count). A card is kept only if its answer is found in the
    passages it cites."""
    gateway.check_route(db, uid, "flashcard_generation")
    sources = sources_of(db, lesson)
    if not sources:
        raise NoExercises
    d = _json(db, uid, "flashcard_generation", GEN_SYSTEM.replace("{lang}", lang_name(course.language)),
              f"{numbered(sources)}\n\nLesson: {lesson.title}\nWrite {count} flashcards.")
    if not d or not isinstance(d.get("cards"), list):
        raise ValueError("INVALID_FLASHCARDS")
    out, rejected = [], 0
    for r in d["cards"][:count]:
        try:
            c = CardIn.model_validate(r)
        except ValidationError:
            rejected += 1
            continue
        cited = [sources[n - 1] for n in dict.fromkeys(c.sources) if 1 <= n <= len(sources)]
        if len(cited) != len(set(c.sources)) or not _in_sources(c.answer, numbered(cited)):
            rejected += 1
            continue
        fc = new_card(user_id=uid, lesson_id=lesson.id, question=c.question, answer=c.answer,
                      explanation=c.explanation or None, tags=None, source_metadata={"sources": [
                          {"document_id": str(s.document_id), "page": s.page_number, "quote": s.quote[:300]}
                          for s in cited]})
        db.add(fc)
        out.append(fc)
    db.commit()
    return out, rejected


# ---------- Anki CSV ----------

def export_csv(cards: list[Flashcard]) -> str:
    buf = io.StringIO()
    buf.write("#separator:tab\n#html:false\n#columns:Front\tBack\tTags\n")
    w = csv.writer(buf, delimiter="\t", lineterminator="\n")
    for c in cards:
        w.writerow([c.question, c.answer, c.tags or ""])
    return buf.getvalue()


def parse_csv(text: str) -> list[tuple[str, str, str]]:
    """Anki text export: '#' header lines skipped, an optional Front/Back/Tags title row skipped.
    Raises ValueError on a bad row so nothing is half-imported."""
    lines = [ln for ln in text.splitlines() if not ln.startswith("#")]
    rows = []
    for n, r in enumerate(csv.reader(lines, delimiter="\t")):
        if not r or not any(x.strip() for x in r):
            continue
        if n == 0 and [x.strip().lower() for x in r[:2]] == ["front", "back"]:
            continue
        if len(r) < 2 or not r[0].strip() or not r[1].strip():
            raise ValueError(f"BAD_ROW:{n + 1}")
        if any(len(x) > MAX_FIELD for x in r[:3]):
            raise ValueError(f"FIELD_TOO_LONG:{n + 1}")
        rows.append((r[0].strip(), r[1].strip(), (r[2].strip() if len(r) > 2 else "")[:500]))
        if len(rows) > MAX_ROWS:
            raise ValueError("TOO_MANY_ROWS")
    return rows
