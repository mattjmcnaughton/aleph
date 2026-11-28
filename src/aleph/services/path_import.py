"""Import a fully written path: units, lessons and Quick checks from outside.

An assistant (through MCP) or a script can hand Aleph a path it wrote. The
content is untrusted (Constitution §9), so it passes **the same validators
generated content does**: the outline caps and unique lesson titles
(``agents.outline.validate_outline``), and per lesson the Read passage word
band, 3-4 distinct options, an in-range answer, a non-empty explanation and the
Grading key bands (``agents.lesson.validate_lesson_content``). Interactive
Visuals are not accepted, so a ```visual fence is rejected too. Passages are
stored as Markdown source and rendered by the same safe renderer as generated
ones.

The path is written in one transaction already ``ready`` with every lesson
``generated``, so nothing is generated for it later: no model is called and the
poll-as-trigger resume has no work. As in generation, each Quick check's
options are shuffled on the way in, seeded on the lesson id.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic_ai import ModelRetry
from sqlalchemy import func

from aleph import events
from aleph.agents.lesson import (
    GradingKey,
    LessonCaps,
    LessonContent,
    QuickCheck,
    validate_lesson_content,
)
from aleph.agents.outline import (
    LessonOutline,
    OutlineCaps,
    PathOutline,
    UnitOutline,
    validate_outline,
)
from aleph.domains.answer_order import shuffle_options
from aleph.models import LessonGenerationState, PathStatus
from aleph.repositories import (
    LessonRepository,
    PathRepository,
    QuickCheckRepository,
    UnitRepository,
)

if TYPE_CHECKING:
    import uuid

    from sqlalchemy.ext.asyncio import AsyncSession

    from aleph.config import Settings
    from aleph.dtos.path_import import ImportPathRequest
    from aleph.models import Path


class ImportInvalidError(Exception):
    """The content breaks a rule generated content must also meet."""


def validate_import(config: Settings, body: ImportPathRequest) -> None:
    """Raise :class:`ImportInvalidError` naming the first rule broken, and where."""
    outline = PathOutline(
        units=[
            UnitOutline(
                title=unit.title,
                summary=unit.summary,
                lessons=[LessonOutline(title=lesson.title) for lesson in unit.lessons],
            )
            for unit in body.units
        ]
    )
    caps = OutlineCaps(
        units_target=config.outline_units_target,
        max_units=config.max_units,
        lessons_per_unit_min=config.lessons_per_unit_min,
        lessons_per_unit_max=config.lessons_per_unit_max,
        max_lessons_per_path=config.max_lessons_per_path,
    )
    try:
        validate_outline(caps, outline)
    except ModelRetry as exc:
        raise ImportInvalidError(f"Outline: {exc.message}") from exc

    lesson_caps = LessonCaps(
        passage_words_min=config.read_passage_words_min,
        passage_words_max=config.read_passage_words_max,
    )
    for unit_number, unit in enumerate(body.units, start=1):
        for lesson_number, lesson in enumerate(unit.lessons, start=1):
            check = lesson.quick_check
            content = LessonContent(
                read_passage=lesson.read_passage,
                quick_check=QuickCheck(
                    stem=check.stem,
                    options=list(check.options),
                    correct_index=check.correct_index,
                    explanation=check.explanation,
                    grading_key=GradingKey(
                        points=list(check.grading_key.points),
                        misconceptions=list(check.grading_key.misconceptions),
                    ),
                ),
            )
            try:
                validate_lesson_content(lesson_caps, content)
            except ModelRetry as exc:
                raise ImportInvalidError(
                    f"Unit {unit_number}, lesson {lesson_number} "
                    f"({lesson.title!r}): {exc.message}"
                ) from exc


async def import_path(
    session: AsyncSession,
    config: Settings,
    *,
    user_id: uuid.UUID,
    body: ImportPathRequest,
) -> Path:
    """Validate, then write the whole path in one transaction."""
    validate_import(config, body)
    path = await PathRepository(session).create(
        user_id=user_id,
        topic=body.topic,
        level=body.level,
        teaching_style=body.teaching_style,
    )
    path.title = body.title
    path.status = PathStatus.READY
    units, lessons = UnitRepository(session), LessonRepository(session)
    quick_checks = QuickCheckRepository(session)
    position_in_path = 0
    for unit_position, unit in enumerate(body.units, start=1):
        unit_row = await units.create(
            path_id=path.id,
            position=unit_position,
            title=unit.title,
            summary=unit.summary,
        )
        for lesson_position, lesson in enumerate(unit.lessons, start=1):
            position_in_path += 1
            row = await lessons.create(
                unit_id=unit_row.id,
                path_id=path.id,
                position_in_path=position_in_path,
                position_in_unit=lesson_position,
                title=lesson.title,
            )
            row.generation_state = LessonGenerationState.GENERATED
            row.read_passage = lesson.read_passage
            row.generated_at = func.now()
            check = lesson.quick_check
            ordered = shuffle_options(
                list(check.options), check.correct_index, seed=str(row.id)
            )
            await quick_checks.create(
                lesson_id=row.id,
                stem=check.stem,
                options=list(ordered.options),
                correct_index=ordered.correct_index,
                explanation=check.explanation,
                grading_key=check.grading_key.model_dump(),
            )
    await session.commit()
    events.emit_path_created(
        account_id=user_id, path_id=path.id, path_level=body.level.value
    )
    return path
