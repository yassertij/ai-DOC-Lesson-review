"""Exercise schema (spec §4.6). Each generated item is validated on its own so one bad item does
not sink the batch."""
from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter

TYPES = ("mcq", "true_false", "open", "calculation", "completion")
BLANK = "___"


def T(n: int):
    return Field(min_length=1, max_length=n)


class Common(BaseModel):
    statement: str = T(4000)
    difficulty: int = Field(ge=1, le=5)
    skill: str = T(200)
    hints: list[str] = Field(default_factory=list, max_length=3)
    correction: str = T(8000)
    criteria: list[str] = Field(default_factory=list, max_length=8)
    sources: list[int] = Field(min_length=1, max_length=10)


class MCQ(Common):
    type: Literal["mcq"]
    options: list[str] = Field(min_length=3, max_length=6)
    correct: int = Field(ge=0)


class TrueFalse(Common):
    type: Literal["true_false"]
    answer: bool


class Open(Common):
    type: Literal["open"]
    expected_answer: str = T(4000)


class Calculation(Common):
    type: Literal["calculation"]
    expression: str = T(300)  # recomputed by app.exercises.calc
    answer: float
    unit: str | None = Field(None, max_length=40)
    tolerance: float = Field(0.001, ge=0, le=0.1)  # relative


class Completion(Common):
    type: Literal["completion"]
    text: str = T(4000)  # contains one ___ per blank
    answers: list[str] = Field(min_length=1, max_length=10)


Item = Annotated[Union[MCQ, TrueFalse, Open, Calculation, Completion], Field(discriminator="type")]
ITEM = TypeAdapter(Item)
