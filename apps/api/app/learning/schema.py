"""Lesson content schema (spec §4.5): validated with Pydantic on every generation, stored as JSON
with schema_version. Items 1-11 of the spec's lesson list; 12 (exercises) arrives with Phase 6 and
13 (sources) lives in lesson_sources."""
import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

SCHEMA_VERSION = 1
LEVELS = ("very_simple", "intermediate", "university", "advanced")
Level = Literal["very_simple", "intermediate", "university", "advanced"]
S = lambda n: Field(min_length=1, max_length=n)  # noqa: E731


class Concept(BaseModel):
    term: str = S(200)
    definition: str = S(2000)


class Example(BaseModel):
    title: str = S(300)
    content: str = S(5000)


class Formula(BaseModel):
    expression: str = S(500)
    meaning: str = S(2000)


class QA(BaseModel):
    question: str = S(1000)
    answer: str = S(3000)


class LessonContent(BaseModel):
    schema_version: Literal[1] = SCHEMA_VERSION
    objectives: list[str] = Field(min_length=1, max_length=8)
    prerequisites: list[str] = Field(default_factory=list, max_length=10)
    definition: str = S(3000)
    explanation: str = S(20000)
    key_concepts: list[Concept] = Field(default_factory=list, max_length=20)  # the "notions"
    examples: list[Example] = Field(default_factory=list, max_length=10)
    method: list[str] = Field(default_factory=list, max_length=15)
    formulas: list[Formula] = Field(default_factory=list, max_length=20)
    common_mistakes: list[str] = Field(default_factory=list, max_length=10)
    summary: str = S(5000)
    questions: list[QA] = Field(min_length=1, max_length=10)


class PlanLesson(BaseModel):
    title: str = S(300)
    segments: list[int] = Field(min_length=1, max_length=20)


class PlanModule(BaseModel):
    title: str = S(300)
    lessons: list[PlanLesson] = Field(min_length=1, max_length=12)


class CoursePlan(BaseModel):
    title: str = S(300)
    description: str = Field("", max_length=3000)
    modules: list[PlanModule] = Field(min_length=1, max_length=15)


def parse_json(text: str) -> dict:
    """Models without a JSON mode may wrap the object in prose or a ```json fence."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON object")
    return json.loads(m.group(0))


def validate(model: type[BaseModel], text: str):
    try:
        return model.model_validate(parse_json(text))
    except (ValueError, ValidationError):
        return None
