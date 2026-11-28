"""Starting point: ask a few questions on New path and say where the learner starts.

docs/tdds/starting-point.md (S1, a Topic alone). ``start`` runs the agent once,
shuffles each question's options as Quick checks are shuffled, and stores the
questions with their keys. ``answer`` grades the chosen options by the app,
grades each own-words Why with the existing reasoning grader (in parallel, and
with no follow-up question), derives the result with the pure rule in
``domains/starting_point.py``, and stores it once.

Nothing here touches a path. The result proposes a Level and Guidance lines
that the learner may copy into the New path form (Constitution §2); it is
discarded at Build. A failed agent run raises :class:`StartingPointFailedError`
rather than returning no questions, and a failed grader leaves that Why
unchecked rather than graded (Constitution §4).
"""

from __future__ import annotations

import asyncio
import datetime
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import structlog

from aleph import db
from aleph.agents.reasoning_grader import ReasoningDeps
from aleph.agents.starting_point import (
    StartingLevel,
    StartingPointDeps,
    StartingPointQuestion,
    build_starting_point_agent,
    build_starting_point_prompt,
)
from aleph.config import settings as global_settings
from aleph.domains.answer_order import shuffle_options
from aleph.domains.grading import Attempt, Outcome, grade, grade_reasoning
from aleph.domains.starting_point import StartingPointAnswer, Tier, assess, standing
from aleph.repositories.starting_points import StartingPointRepository
from aleph.services.about_you import get_about_you
from aleph.services.model_keys import resolve_for_user
from aleph.services.openrouter import resolve_model
from aleph.services.reasoning import ReasoningService

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from pydantic_ai.models import Model
    from sqlalchemy.ext.asyncio import AsyncSession

    from aleph.config import Settings
    from aleph.models import StartingPoint

logger = structlog.get_logger(__name__)

# Each check is one question run, one grading run and nothing more, so a daily
# count of checks bounds their spend (TDD D11). Admins are exempt, as for every
# other daily cap.
STARTING_POINTS_PER_DAY = 10
# Rows are deleted this long after creation by the hourly tick.
KEEP_FOR = datetime.timedelta(hours=48)


class StartingPointFailedError(Exception):
    """The agent run failed; there are no questions to show."""


class StartingPointRateLimitedError(Exception):
    """The learner has started today's allowance of checks."""


class AlreadyAnsweredError(Exception):
    """The check's answers were already submitted."""


class InvalidAnswersError(ValueError):
    """The answers don't address every question exactly once, or name no option."""


@dataclass(frozen=True)
class SubmittedAnswer:
    question_id: str
    option_index: int | None
    why: str | None


def _start_of_utc_day(now: datetime.datetime) -> datetime.datetime:
    return now.astimezone(datetime.UTC).replace(
        hour=0, minute=0, second=0, microsecond=0
    )


def _stored_question(
    index: int, question: StartingPointQuestion, *, seed: str
) -> dict[str, Any]:
    ordered = shuffle_options(
        question.options, question.correct_index, seed=f"{seed}:{index}"
    )
    return {
        "id": f"q{index + 1}",
        "concept": question.concept,
        "tier": question.tier,
        "stem": question.stem,
        "options": list(ordered.options),
        "correct_index": ordered.correct_index,
        "explanation": question.explanation,
        "key_points": list(question.key_points),
        "misconceptions": list(question.misconceptions),
    }


class StartingPointService:
    def __init__(
        self,
        *,
        resolve_model_fn: Callable[[str], Model] = resolve_model,
        config: Settings = global_settings,
        now: Callable[[], datetime.datetime] = lambda: datetime.datetime.now(
            datetime.UTC
        ),
    ) -> None:
        self._resolve_model = resolve_model_fn
        self._config = config
        self._now = now

    async def start(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        *,
        is_admin: bool,
        topic: str,
        level: StartingLevel,
        guidance: str | None,
    ) -> StartingPoint:
        """Write and store one check's questions, or raise."""
        repo = StartingPointRepository(session)
        if not is_admin:
            used = await repo.count_since(
                user_id=user_id, since=_start_of_utc_day(self._now())
            )
            if used >= STARTING_POINTS_PER_DAY:
                raise StartingPointRateLimitedError
        deps = StartingPointDeps(
            topic=topic,
            level=level,
            guidance=guidance,
            about_you=await get_about_you(session, user_id),
        )
        try:
            async with asyncio.timeout(self._config.generation_timeout_seconds):
                result = await build_starting_point_agent().run(
                    build_starting_point_prompt(deps),
                    deps=deps,
                    model=await resolve_for_user(
                        self._resolve_model,
                        self._config.model_default,
                        user_id,
                        config=self._config,
                    ),
                )
        except Exception as exc:  # noqa: BLE001 - any provider error is a failed run
            logger.exception("starting_point_failed")
            raise StartingPointFailedError from exc
        seed = uuid.uuid4().hex
        row = await repo.create(
            user_id=user_id,
            topic=topic,
            level=level,
            questions=[
                _stored_question(index, question, seed=seed)
                for index, question in enumerate(result.output.concept_questions)
            ],
        )
        await session.commit()
        logger.info("starting_point_started", questions=len(row.questions))
        return row

    async def _grade_why(
        self, question: dict[str, Any], selected: int, why: str, user_id: uuid.UUID
    ) -> dict[str, Any] | None:
        assessment = await ReasoningService(
            resolve_model_fn=self._resolve_model, config=self._config
        ).assess(
            ReasoningDeps(
                stem=question["stem"],
                options=tuple(question["options"]),
                correct_index=question["correct_index"],
                selected_index=selected,
                key_points=tuple(question["key_points"]),
                misconceptions=tuple(question["misconceptions"]),
                reasoning=why,
                ask_follow_up=False,
            ),
            user_id,
        )
        return assessment.model_dump() if assessment else None

    async def answer(
        self,
        session: AsyncSession,
        row: StartingPoint,
        answers: Sequence[SubmittedAnswer],
    ) -> dict[str, Any]:
        """Grade every answer, derive the result, and store it once."""
        if row.result is not None:
            raise AlreadyAnsweredError
        questions = {q["id"]: q for q in row.questions}
        by_id = {a.question_id: a for a in answers}
        if len(by_id) != len(answers) or set(by_id) != set(questions):
            raise InvalidAnswersError("answer every question exactly once")
        for answer in answers:
            options = questions[answer.question_id]["options"]
            if answer.option_index is not None and not (
                0 <= answer.option_index < len(options)
            ):
                raise InvalidAnswersError("option_index names no option")

        ordered = [(questions[qid], by_id[qid]) for qid in questions]
        # "I don't know yet" has nothing to explain, so its Why is not graded.
        to_grade = [
            (question, answer)
            for question, answer in ordered
            if answer.option_index is not None and (answer.why or "").strip()
        ]
        assessments = await asyncio.gather(
            *(
                self._grade_why(
                    question, answer.option_index or 0, answer.why or "", row.user_id
                )
                for question, answer in to_grade
            )
        )
        graded = {
            question["id"]: assessment
            for (question, _), assessment in zip(to_grade, assessments, strict=True)
        }

        concepts: list[dict[str, Any]] = []
        domain_answers: list[StartingPointAnswer] = []
        for question, answer in ordered:
            outcome = (
                None
                if answer.option_index is None
                else grade(
                    Attempt(answer.option_index),
                    correct_index=question["correct_index"],
                )
            )
            assessment = graded.get(question["id"])
            reasoning = (
                grade_reasoning(
                    point_count=len(question["key_points"]),
                    covered_points=assessment["covered_points"],
                    misconceptions_shown=assessment["misconceptions_shown"],
                    outcome=outcome or Outcome.INCORRECT,
                )
                if assessment is not None
                else None
            )
            domain_answer = StartingPointAnswer(
                concept=question["concept"],
                tier=Tier(question["tier"]),
                outcome=outcome,
                reasoning=reasoning,
            )
            domain_answers.append(domain_answer)
            concepts.append(
                {
                    "question_id": question["id"],
                    "concept": question["concept"],
                    "tier": question["tier"],
                    "standing": standing(domain_answer).value,
                    "chosen_index": answer.option_index,
                    "correct_index": question["correct_index"],
                    "correct_option": question["options"][question["correct_index"]],
                    "explanation": question["explanation"],
                    "why": answer.why,
                    "why_checked": assessment is not None,
                    "feedback": assessment["feedback"].strip() if assessment else None,
                }
            )

        result = assess(domain_answers, mode=None)
        stored = {
            "level": result.level,
            "level_changed": result.level != row.level,
            "concepts": concepts,
            "guidance_lines": list(result.guidance_lines),
        }
        if not await StartingPointRepository(session).record_result(row.id, stored):
            await session.rollback()
            raise AlreadyAnsweredError
        await session.commit()
        logger.info(
            "starting_point_completed",
            known=len(result.known),
            shaky=len(result.shaky),
            new=len(result.new),
            whys=len(to_grade),
            whys_checked=sum(1 for a in assessments if a is not None),
            level_changed=stored["level_changed"],
        )
        return stored

    async def purge(self) -> dict[str, int]:
        """The tick step: delete checks older than :data:`KEEP_FOR`."""
        async with db.new_session() as session:
            deleted = await StartingPointRepository(session).delete_created_before(
                self._now() - KEEP_FOR
            )
            await session.commit()
        return {"deleted": deleted}


starting_point_service = StartingPointService()
