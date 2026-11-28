"""``POST /api/v1/paths/import``: a fully written path from an outside author.

Field lengths bound the request; the content rules (unit and lesson caps,
unique lesson titles, the Read passage word band, 3-4 distinct options, the
Grading key) are generation's own validators, run by
:mod:`aleph.services.path_import`. Every string is untrusted, exactly like model
output (Constitution §9).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - pydantic resolves annotations at runtime.

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from aleph.dtos.paths import (  # noqa: TC001 - pydantic resolves annotations.
    PathTitleStr,
    TeachingStyleStr,
    TopicStr,
)
from aleph.models import Level  # noqa: TC001 - pydantic resolves annotations.


def _text(max_length: int, *, min_length: int = 1) -> object:
    return StringConstraints(
        strip_whitespace=True, min_length=min_length, max_length=max_length
    )


ShortStr = Annotated[str, _text(200)]
OptionStr = Annotated[str, _text(500)]
ProseStr = Annotated[str, _text(2000)]
# Far above the word band (which the service enforces); bounds the request.
PassageStr = Annotated[str, _text(40_000)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ImportGradingKey(_Strict):
    """What a good Reasoning must say (CONTEXT.md: *Grading key*)."""

    points: list[ProseStr] = Field(max_length=10)
    misconceptions: list[ProseStr] = Field(max_length=10)


class ImportQuickCheck(_Strict):
    stem: ProseStr
    options: list[OptionStr] = Field(max_length=10)
    correct_index: int
    explanation: ProseStr
    grading_key: ImportGradingKey


class ImportLesson(_Strict):
    title: ShortStr
    read_passage: PassageStr
    quick_check: ImportQuickCheck


class ImportUnit(_Strict):
    title: ShortStr
    summary: Annotated[str, _text(1000, min_length=0)] = ""
    lessons: list[ImportLesson] = Field(max_length=200)


class ImportPathRequest(_Strict):
    """A path whose every lesson is already written.

    ``topic``/``level``/``teaching_style`` mean what they mean on
    ``POST /paths``; ``title`` is the optional Path title. Interactive Visuals
    are not accepted, so a passage may not contain a ```visual fence.
    """

    topic: TopicStr
    level: Level
    title: PathTitleStr | None = None
    teaching_style: TeachingStyleStr | None = None
    units: list[ImportUnit] = Field(min_length=1, max_length=50)


class ImportPathResponse(BaseModel):
    id: UUID
