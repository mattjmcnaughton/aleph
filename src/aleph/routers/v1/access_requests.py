"""Request access: ``POST /api/v1/access-requests`` (docs/access-requests.md).

The one write that needs no sign-in. It reads no session or bearer token and
always answers ``202 {"requested": true}`` (or ``429`` past the hourly cap), so
the answer says nothing about whether the email already has an account.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002

from aleph.config import settings
from aleph.db import get_session
from aleph.dtos.access_requests import AccessRequestAccepted, AccessRequestCreate
from aleph.services.access_requests import (
    AccessRequestService,
    TooManyAccessRequestsError,
)

Session = Annotated[AsyncSession, Depends(get_session)]
router = APIRouter(prefix="/api/v1/access-requests", tags=["access-requests"])


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def request_access(
    body: AccessRequestCreate, session: Session
) -> AccessRequestAccepted:
    if not body.website:
        try:
            await AccessRequestService(session).request(
                body.email, hourly_limit=settings.access_requests_per_hour
            )
        except TooManyAccessRequestsError as exc:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests right now. Try again later.",
            ) from exc
    return AccessRequestAccepted()
