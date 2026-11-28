"""Report bug: list, file and change the status of a learner's Bug reports.

Mirrored from accanto's TDD 21. Only a learner listed in ``REPORT_BUG_EMAILS``
has it; to anyone else every route is ``404``. **Browser session only**, like
API keys: any ``Authorization`` header is ``403 browser_session_required``, so
no key, script or agent files or reads reports.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI resolves route-param annotations.

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002

from aleph.authz import can_report_bug
from aleph.config import settings
from aleph.db import get_session
from aleph.dependencies import get_current_user, require_same_origin
from aleph.dtos.bug_reports import (
    BugReportDTO,
    CreateBugReportRequest,
    UpdateBugReportRequest,
)
from aleph.models import User  # noqa: TC001 - FastAPI resolves annotations.
from aleph.models.bug_report import BugReport  # noqa: TC001
from aleph.routers.v1.api_keys import require_browser_session
from aleph.services import bug_reports

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]


async def require_report_bug(user: CurrentUser) -> None:
    if not can_report_bug(user, settings):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")


router = APIRouter(
    prefix="/api/v1/bug-reports",
    tags=["bug-reports"],
    dependencies=[Depends(require_browser_session), Depends(require_report_bug)],
)


def _dto(report: BugReport) -> BugReportDTO:
    return BugReportDTO.model_validate(report, from_attributes=True)


@router.get("")
async def list_reports(user: CurrentUser, session: Session) -> list[BugReportDTO]:
    return [_dto(report) for report in await bug_reports.list_reports(session, user.id)]


@router.post(
    "", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_same_origin)]
)
async def file_report(
    body: CreateBugReportRequest, user: CurrentUser, session: Session
) -> BugReportDTO:
    report = await bug_reports.create_report(
        session,
        user_id=user.id,
        kind=body.kind,
        note=body.note,
        context=body.context.model_dump(mode="json"),
    )
    return _dto(report)


@router.patch("/{report_id}", dependencies=[Depends(require_same_origin)])
async def change_status(
    report_id: UUID, body: UpdateBugReportRequest, user: CurrentUser, session: Session
) -> BugReportDTO:
    report = await bug_reports.set_status(
        session, user_id=user.id, report_id=report_id, status=body.status
    )
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return _dto(report)
