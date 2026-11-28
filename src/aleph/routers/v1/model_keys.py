"""The learner's OpenRouter key (docs/model-keys.md): read, save, remove, spend.

Behind the ``model_keys`` flag (off -> ``404``). **Browser session only**, like
API keys: any ``Authorization`` header is ``403 browser_session_required``, so
no API key, MCP client or script can read or set a model key. The key is
accepted once and never returned; reads show its last four characters.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002

from aleph.db import get_session
from aleph.dependencies import get_current_user, require_same_origin
from aleph.dtos.model_keys import ModelKeyDTO, ModelKeyUsageDTO, SaveModelKeyRequest
from aleph.models import User  # noqa: TC001 - FastAPI resolves annotations.
from aleph.routers.v1.api_keys import require_browser_session
from aleph.services import model_keys

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]


async def require_model_keys_enabled(user: CurrentUser, session: Session) -> None:
    if not await model_keys.enabled_for(session, user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")


router = APIRouter(
    prefix="/api/v1/model-key",
    tags=["model-keys"],
    dependencies=[
        Depends(require_browser_session),
        Depends(require_model_keys_enabled),
    ],
)


def _transport(request: Request):  # noqa: ANN202 - an httpx transport or None.
    """A fake OpenRouter in tests (``app.state.openrouter_transport``)."""
    return getattr(request.app.state, "openrouter_transport", None)


@router.get("")
async def get_key(user: CurrentUser, session: Session) -> ModelKeyDTO:
    return ModelKeyDTO(**await model_keys.read(session, user))


@router.put("", dependencies=[Depends(require_same_origin)])
async def put_key(
    body: SaveModelKeyRequest, request: Request, user: CurrentUser, session: Session
) -> ModelKeyDTO:
    """Check the key with OpenRouter, then store it encrypted."""
    return ModelKeyDTO(
        **await model_keys.save_own(
            session, user, body.key.get_secret_value(), transport=_transport(request)
        )
    )


@router.delete("", dependencies=[Depends(require_same_origin)])
async def delete_key(user: CurrentUser, session: Session) -> ModelKeyDTO:
    return ModelKeyDTO(**await model_keys.remove_own(session, user))


@router.get("/usage")
async def get_usage(
    request: Request, user: CurrentUser, session: Session
) -> ModelKeyUsageDTO:
    return ModelKeyUsageDTO(
        **await model_keys.usage(session, user, transport=_transport(request))
    )
