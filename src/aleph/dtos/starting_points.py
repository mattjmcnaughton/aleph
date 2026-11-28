"""Starting point API DTOs (docs/tdds/starting-point.md, API).

``POST /api/v1/starting-points`` answers the questions without their keys, the
way a Quick check is served before its Attempt. ``POST .../answers`` answers
the result, which reveals them.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from aleph.domains.grading import REASONING_MAX_CHARS
from aleph.dtos.paths import GuidanceStr, TopicStr
from aleph.models import Level

WhyStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=REASONING_MAX_CHARS
    ),
]


class CreateStartingPointRequest(BaseModel):
    topic: TopicStr
    level: Level
    guidance: GuidanceStr | None = None


class StartingPointQuestionDTO(BaseModel):
    id: str
    concept: str
    stem: str
    options: list[str]


class StartingPointDTO(BaseModel):
    id: str
    questions: list[StartingPointQuestionDTO]


class StartingPointAnswerDTO(BaseModel):
    question_id: str
    # None is "I don't know yet".
    option_index: int | None = None
    why: WhyStr | None = None


class StartingPointAnswersRequest(BaseModel):
    answers: list[StartingPointAnswerDTO] = Field(min_length=1, max_length=6)


class StartingPointConceptDTO(BaseModel):
    question_id: str
    concept: str
    tier: Literal["prerequisite", "core"]
    standing: Literal["known", "shaky", "new"]
    chosen_index: int | None
    correct_index: int
    correct_option: str
    explanation: str
    why: str | None
    # False when the learner wrote a Why that could not be graded.
    why_checked: bool
    feedback: str | None


class StartingPointResultDTO(BaseModel):
    level: Level
    level_changed: bool
    concepts: list[StartingPointConceptDTO]
    guidance_lines: list[str]
