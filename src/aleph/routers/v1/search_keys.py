"""The learner's Exa key (docs/model-keys.md#search-keys): read, save, remove.

Browser session only, like the OpenRouter key: any ``Authorization`` header is
``403 browser_session_required``. The key is accepted once and never returned.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002

from aleph.db import get_session
from aleph.dependencies import get_current_user, require_same_origin
from aleph.dtos.search_keys import SaveSearchKeyRequest, SearchKeyDTO
from aleph.models import User  # noqa: TC001 - FastAPI resolves annotations.
from aleph.routers.v1.api_keys import require_browser_session
from aleph.services import search_keys

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]


async def require_search_key(user: CurrentUser, session: Session) -> None:
    """Mount on every route that starts web search: ``409 search_key_required``
    when the learner has no usable Exa key, before anything starts."""
    await search_keys.require_key(session, user)


SearchKeyRequired = Depends(require_search_key)


router = APIRouter(
    prefix="/api/v1/search-key",
    tags=["search-keys"],
    dependencies=[Depends(require_browser_session), Depends(get_current_user)],
)


@router.get("")
async def get_key(user: CurrentUser, session: Session) -> SearchKeyDTO:
    return SearchKeyDTO(**await search_keys.read(session, user))


@router.put("", dependencies=[Depends(require_same_origin)])
async def put_key(
    body: SaveSearchKeyRequest, request: Request, user: CurrentUser, session: Session
) -> SearchKeyDTO:
    """Check the key with Exa, then store it encrypted."""
    return SearchKeyDTO(
        **await search_keys.save_own(
            session,
            user,
            body.key.get_secret_value(),
            # A fake Exa in tests.
            transport=getattr(request.app.state, "exa_transport", None),
        )
    )


@router.delete("", dependencies=[Depends(require_same_origin)])
async def delete_key(user: CurrentUser, session: Session) -> SearchKeyDTO:
    return SearchKeyDTO(**await search_keys.remove_own(session, user))
