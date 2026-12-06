"""Per-user Exa keys (docs/model-keys.md#search-keys), after the OpenRouter keys.

Web search runs on the learner's own Exa key and nothing else: there is no
shared key. That covers Beat research, the optional web search on a path's
outline and lessons, and reading linked Material (articles and docs sites).
Without a key a learner simply has no web search: routes that start it answer
``409 search_key_required`` (the client's "add your Exa key" prompt), the hourly
tick skips their Beats, and a path created with web search generates without it.

The key is stored like the OpenRouter key: Fernet ciphertext under
``MODEL_KEY_ENCRYPTION_KEY``, decrypted only to search, held as ``SecretStr`` and
never returned, logged or put in an error; reads show its last four characters.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import httpx
import structlog
from cryptography.fernet import InvalidToken
from pydantic import SecretStr

from aleph.config import STUB_MODEL_ID
from aleph.config import settings as global_settings
from aleph.db import new_session
from aleph.repositories.search_keys import SearchKeyRepository
from aleph.repositories.users import UserRepository
from aleph.services import model_keys
from aleph.services.material import (
    ExaMaterialReader,
    MaterialReader,
    StubMaterialReader,
)
from aleph.services.model_keys import ModelKeyError
from aleph.services.retrieval import ExaRetriever, Retriever, StubRetriever

if TYPE_CHECKING:
    import uuid
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager

    from sqlalchemy.ext.asyncio import AsyncSession

    from aleph.config import Settings
    from aleph.models import User
    from aleph.models.search_key import UserSearchKey

logger = structlog.get_logger(__name__)

EXA_SEARCH_URL = "https://api.exa.ai/search"
KEY_REQUIRED_MESSAGE = (
    "Web search runs on your own Exa key. Add one in Settings → AI key to use it."
)


async def usable_key(
    session: AsyncSession, user_id: uuid.UUID, config: Settings = global_settings
) -> SecretStr | None:
    """The learner's Exa key in the clear, or None when they have none it can read."""
    row = await SearchKeyRepository(session).get(user_id)
    if row is None:
        return None
    try:
        fernet = model_keys._cipher(config)
        return SecretStr(fernet.decrypt(row.ciphertext.encode()).decode())
    except (InvalidToken, ModelKeyError):
        logger.warning("search_key_unreadable")
        return None


async def has_usable_key(
    session: AsyncSession, user_id: uuid.UUID, config: Settings = global_settings
) -> bool:
    """Whether web search for ``user_id`` can run (always, on the stub)."""
    if not model_keys.keys_needed(config):
        return True
    return await usable_key(session, user_id, config) is not None


async def require_key(
    session: AsyncSession, user: User, config: Settings = global_settings
) -> None:
    """Refuse web search up front: ``409 search_key_required`` without a key."""
    if not await has_usable_key(session, user.id, config):
        raise ModelKeyError("search_key_required", KEY_REQUIRED_MESSAGE, 409)


def view(row: UserSearchKey | None) -> dict[str, Any]:
    return {"available": model_keys.available(), "hint": row.hint if row else None}


async def read(session: AsyncSession, user: User) -> dict[str, Any]:
    return view(await SearchKeyRepository(session).get(user.id))


async def _check(key: str, transport: httpx.AsyncBaseTransport | None) -> None:
    """Prove Exa accepts the key without spending from it.

    Exa authenticates before it validates the body, so an empty search is
    refused with ``401`` for a bad key and ``400`` for a good one, and runs
    nothing either way.
    """
    try:
        async with httpx.AsyncClient(transport=transport, timeout=20) as client:
            response = await client.post(
                EXA_SEARCH_URL, json={}, headers={"x-api-key": key}
            )
    except httpx.HTTPError:
        logger.warning("search_key_check_failed")
        raise ModelKeyError(
            "search_key_unavailable", "Exa could not be reached. Try again.", 502
        ) from None
    logger.info("search_key_check", status=response.status_code)
    if response.status_code in (400, 200):
        return
    if response.status_code in (401, 403):
        raise ModelKeyError("search_key_rejected", "Exa rejected this key.", 422)
    if response.status_code == 402:
        raise ModelKeyError(
            "search_key_rejected",
            "This Exa key has no credits left. Top it up at dashboard.exa.ai.",
            422,
        )
    raise ModelKeyError(
        "search_key_unavailable", "Exa returned an error. Try again.", 502
    )


async def save_own(
    session: AsyncSession,
    user: User,
    key: str,
    *,
    config: Settings = global_settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Check the key with Exa, then store it encrypted, replacing any earlier one."""
    key = key.strip()
    if not 20 <= len(key) <= 400 or any(c.isspace() for c in key):
        raise ModelKeyError("search_key_invalid", "Paste an Exa API key.", 422)
    fernet = model_keys._cipher(config)
    # Hold no transaction open across the network call.
    await session.commit()
    await _check(key, transport)
    await UserRepository(session).lock_by_id(user.id)
    saved = await SearchKeyRepository(session).replace(
        user_id=user.id,
        ciphertext=fernet.encrypt(key.encode()).decode(),
        hint=key[-4:],
    )
    result = view(saved)
    await session.commit()
    logger.info("search_key_saved")
    return result


async def remove_own(session: AsyncSession, user: User) -> dict[str, Any]:
    await UserRepository(session).lock_by_id(user.id)
    await SearchKeyRepository(session).delete(user.id)
    await session.commit()
    logger.info("search_key_removed")
    return view(None)


async def retriever_for_user(
    bound: Retriever | None,
    user_id: uuid.UUID,
    *,
    max_documents: int,
    session_factory: Callable[[], AbstractAsyncContextManager[AsyncSession]] = (
        new_session
    ),
    config: Settings = global_settings,
) -> Retriever | None:
    """The retriever that searches for ``user_id``, or None without their key.

    A bound retriever (a test's fake, the e2e harness's) and the stub model need
    no key; otherwise it is Exa on the learner's own key.
    """
    if bound is not None:
        return bound
    if not model_keys.keys_needed(config):
        return StubRetriever()
    async with session_factory() as session:
        key = await usable_key(session, user_id, config)
    if key is None:
        return None
    return ExaRetriever(api_key=key.get_secret_value(), max_documents=max_documents)


async def material_reader_for_user(
    session: AsyncSession, user_id: uuid.UUID, config: Settings = global_settings
) -> MaterialReader | None:
    """What reads the learner's links: the stub under the stub model (dev, CI,
    e2e), else Exa on their key, else None."""
    if config.model_default == STUB_MODEL_ID:
        return StubMaterialReader()
    key = await usable_key(session, user_id, config)
    return None if key is None else ExaMaterialReader(key.get_secret_value())
