"""Starting points API: "Check what you know" on New path.

docs/tdds/starting-point.md. ``POST /starting-points`` writes a few questions
on the Topic; ``POST /starting-points/{id}/answers`` grades them and answers a
proposed Level and Guidance lines. Neither creates or changes a path: the
learner copies what they accept into the New path form (Constitution §2).

The whole router is ``404`` unless the ``starting_point`` flag resolves on.
A failed agent run is ``502 starting_point_failed``, never an empty ``200``
(Constitution §4).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI resolves route-param annotations.

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002

from aleph.authz import is_admin
from aleph.config import settings
from aleph.db import get_session
from aleph.dependencies import get_current_user
from aleph.dtos.starting_points import (
    CreateStartingPointRequest,
    StartingPointAnswersRequest,
    StartingPointDTO,
    StartingPointQuestionDTO,
    StartingPointResultDTO,
)
from aleph.errors import error_response
from aleph.models import User  # noqa: TC001 - FastAPI resolves annotations.
from aleph.repositories.starting_points import StartingPointRepository
from aleph.services.feature_flags import FeatureFlag, FeatureFlagService
from aleph.services.starting_point import (
    AlreadyAnsweredError,
    InvalidAnswersError,
    StartingPointFailedError,
    StartingPointRateLimitedError,
    SubmittedAnswer,
    starting_point_service,
)

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]


async def require_starting_point_enabled(user: CurrentUser, session: Session) -> None:
    flags = await FeatureFlagService(session).resolve_for_user(user)
    if not flags.get(FeatureFlag.STARTING_POINT, False):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not found")


router = APIRouter(
    prefix="/api/v1",
    tags=["starting-points"],
    dependencies=[Depends(require_starting_point_enabled)],
)


@router.post(
    "/starting-points",
    status_code=status.HTTP_201_CREATED,
    response_model=StartingPointDTO,
)
async def create_starting_point(
    body: CreateStartingPointRequest,
    request: Request,
    user: CurrentUser,
    session: Session,
) -> StartingPointDTO | Response:
    """Write one check's questions on the Topic. Creates no path."""
    try:
        row = await starting_point_service.start(
            session,
            user.id,
            is_admin=is_admin(user, settings),
            topic=body.topic,
            level=body.level.value,
            guidance=body.guidance,
        )
    except StartingPointRateLimitedError as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="You've checked what you know enough for today. Try again tomorrow.",
        ) from exc
    except StartingPointFailedError:
        return error_response(
            request,
            status_code=502,
            code="starting_point_failed",
            message="Aleph couldn't write your questions just now. Try again.",
        )
    return StartingPointDTO(
        id=str(row.id),
        questions=[
            StartingPointQuestionDTO(
                id=q["id"], concept=q["concept"], stem=q["stem"], options=q["options"]
            )
            for q in row.questions
        ],
    )


@router.post(
    "/starting-points/{starting_point_id}/answers",
    response_model=StartingPointResultDTO,
)
async def answer_starting_point(
    starting_point_id: UUID,
    body: StartingPointAnswersRequest,
    user: CurrentUser,
    session: Session,
) -> StartingPointResultDTO:
    """Grade the answers and propose a Level and Guidance lines. Changes no path."""
    row = await StartingPointRepository(session).get_owned(starting_point_id, user.id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not found")
    try:
        result = await starting_point_service.answer(
            session,
            row,
            [
                SubmittedAnswer(a.question_id, a.option_index, a.why)
                for a in body.answers
            ],
        )
    except AlreadyAnsweredError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="these answers were already submitted"
        ) from exc
    except InvalidAnswersError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    return StartingPointResultDTO.model_validate(result)
