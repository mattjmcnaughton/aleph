"""Per-user OpenRouter keys (docs/model-keys.md), mirroring accanto's TDD 24.

While a learner's ``model_keys`` flag is on (dark: off for everyone, admins too), every
model call made for them (paths, lessons, the Tutor, shaping, Quick check
Reasonings, path drafts, Beats and the Learning summary) runs on their own key:
one they pasted in Settings, or one an operator provisioned with a spend limit
(``python -m aleph.jobs.model_keys``). Without one those calls fail rather than
fall back to the shared ``OPENROUTER_API_KEY``. With the flag off nothing
changes: the shared key pays, as before.

The key is Fernet ciphertext at rest under ``MODEL_KEY_ENCRYPTION_KEY``,
decrypted only to build a model or read its spend, held as ``SecretStr``, and
never returned, logged or put in an error; reads show its last four characters.
Spend is limited only by the limit on the key in OpenRouter, read live.
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any

import structlog
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import func, select

from aleph.config import STUB_MODEL_ID
from aleph.config import settings as global_settings
from aleph.db import new_session
from aleph.models import User
from aleph.repositories.model_keys import ModelKeyRepository
from aleph.repositories.users import UserRepository
from aleph.services.feature_flags import FeatureFlag, FeatureFlagService
from aleph.services.openrouter import (
    ModelKeyRequiredError,
    resolve_model,
    use_model_key,
)
from aleph.services.openrouter_keys import RESETS, OpenRouterKeyError, OpenRouterKeys

if TYPE_CHECKING:
    import uuid
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager

    import httpx
    from pydantic_ai.models import Model
    from sqlalchemy.ext.asyncio import AsyncSession

    from aleph.config import Settings
    from aleph.models.model_key import UserModelKey

logger = structlog.get_logger(__name__)

PREFIX = "sk-or-"
# What a provisioned key may spend unless the operator says otherwise (accanto's
# default, chosen by Matt on 2026-11-28).
DEFAULT_LIMIT_USD = Decimal(10)
DEFAULT_RESET = "monthly"

# What a model call runs on: a learner's key, an error to raise instead, or
# None for the shared key (``services/openrouter.use_model_key``).
type Binding = SecretStr | ModelKeyRequiredError | None

KEY_REQUIRED_MESSAGE = "Add your OpenRouter key in Settings to use Aleph's AI."


class ModelKeyError(HTTPException):
    """A refused key operation, rendered as the shared envelope with a reason."""

    def __init__(self, reason: str, message: str, status_code: int) -> None:
        super().__init__(
            status_code=status_code, detail={"message": message, "reason": reason}
        )


def _from(error: OpenRouterKeyError) -> ModelKeyError:
    return ModelKeyError(error.reason, error.message, error.status)


def _cipher(config: Settings) -> Fernet:
    try:
        return Fernet(config.model_key_encryption_key.encode())
    except ValueError:
        raise ModelKeyError(
            "model_keys_unconfigured",
            "Model keys can't be saved yet: an operator must set "
            "MODEL_KEY_ENCRYPTION_KEY.",
            503,
        ) from None


def _client(
    config: Settings, transport: httpx.AsyncBaseTransport | None
) -> OpenRouterKeys:
    return OpenRouterKeys(base_url=config.openrouter_api_url, transport=transport)


def _decrypt(row: UserModelKey, config: Settings) -> SecretStr | None:
    """The key in the clear, or None when it can no longer be read."""
    try:
        return SecretStr(_cipher(config).decrypt(row.ciphertext.encode()).decode())
    except (InvalidToken, ModelKeyError):
        return None


async def enabled_for(
    session: AsyncSession, user: User, config: Settings = global_settings
) -> bool:
    flags = await FeatureFlagService(session, config=config).resolve_for_user(user)
    return flags.get(FeatureFlag.MODEL_KEYS, False)


async def binding_for(
    session: AsyncSession, user_id: uuid.UUID, config: Settings = global_settings
) -> Binding:
    """Whose key a model call for ``user_id`` runs on (see the module docstring).

    Wrap the model's construction in ``use_model_key(binding)``.
    """
    user = await session.get(User, user_id)
    if user is None or not await enabled_for(session, user, config):
        return None
    row = await ModelKeyRepository(session).get(user_id)
    if row is None:
        return ModelKeyRequiredError(KEY_REQUIRED_MESSAGE)
    key = _decrypt(row, config)
    if key is None:
        logger.warning("model_key_unreadable")
        return ModelKeyRequiredError(
            "Your saved OpenRouter key can no longer be read. Paste it again in "
            "Settings."
        )
    return key


def view(row: UserModelKey | None) -> dict[str, Any]:
    return {
        "source": row.source if row else None,
        "hint": row.hint if row else None,
        "limit_usd": None if row is None or row.limit_usd is None else row.limit_usd,
        "limit_reset": row.limit_reset if row else None,
    }


async def read(session: AsyncSession, user: User) -> dict[str, Any]:
    return view(await ModelKeyRepository(session).get(user.id))


def _provisioned() -> ModelKeyError:
    return ModelKeyError(
        "model_key_provisioned",
        "Your OpenRouter key is provided for you. Ask an admin to change it.",
        409,
    )


async def save_own(
    session: AsyncSession,
    user: User,
    key: str,
    *,
    config: Settings = global_settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Check the key with OpenRouter, then store it encrypted, replacing an own
    key. A provisioned key stays until an operator revokes it."""
    key = key.strip()
    if not key.startswith(PREFIX) or not 20 <= len(key) <= 400:
        raise ModelKeyError(
            "model_key_invalid", "Paste an OpenRouter key; it starts with sk-or-.", 422
        )
    fernet = _cipher(config)
    repo = ModelKeyRepository(session)
    if (row := await repo.get(user.id)) and row.source != "own":
        raise _provisioned()
    # Release the read before the network call so no transaction waits on it.
    await session.commit()
    try:
        await _client(config, transport).usage(key)
    except OpenRouterKeyError as error:
        raise _from(error) from None
    await UserRepository(session).lock_by_id(user.id)
    if (row := await repo.get(user.id)) and row.source != "own":
        raise _provisioned()
    saved = await repo.replace(
        user_id=user.id,
        source="own",
        ciphertext=fernet.encrypt(key.encode()).decode(),
        hint=key[-4:],
    )
    result = view(saved)
    await session.commit()
    logger.info("model_key_saved", source="own")
    return result


async def remove_own(session: AsyncSession, user: User) -> dict[str, Any]:
    await UserRepository(session).lock_by_id(user.id)
    repo = ModelKeyRepository(session)
    row = await repo.get(user.id)
    if row and row.source != "own":
        raise _provisioned()
    if row:
        await repo.delete(user.id)
        logger.info("model_key_removed", source="own")
    await session.commit()
    return view(None)


async def usage(
    session: AsyncSession,
    user: User,
    *,
    config: Settings = global_settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Spend on the learner's key, read live from OpenRouter; nothing is stored."""
    row = await ModelKeyRepository(session).get(user.id)
    if row is None:
        return {"source": None}
    key = _decrypt(row, config)
    if key is None:
        raise ModelKeyError(
            "model_key_unreadable",
            "Your saved OpenRouter key can no longer be read. Paste it again.",
            409,
        )
    await session.commit()
    try:
        spend = await _client(config, transport).usage(key.get_secret_value())
    except OpenRouterKeyError as error:
        raise _from(error) from None
    return {
        "source": row.source,
        "usd_today": spend.daily,
        "usd_week": spend.weekly,
        "usd_month": spend.monthly,
        "usd_total": spend.total,
        "limit_usd": spend.limit,
        "remaining_usd": spend.remaining,
        "limit_reset": spend.reset,
    }


# Operator commands: python -m aleph.jobs.model_keys ---------------------------


def _management(config: Settings) -> str:
    if not config.openrouter_management_key:
        raise ModelKeyError(
            "management_key_unconfigured",
            "Set OPENROUTER_MANAGEMENT_KEY to provision keys.",
            503,
        )
    return config.openrouter_management_key


async def _user_by_email(session: AsyncSession, email: str) -> User:
    users = list(
        await session.scalars(
            select(User).where(func.lower(User.email) == email.strip().lower())
        )
    )
    if len(users) != 1:
        raise ModelKeyError(
            "user_not_found", "No single learner has signed in with that email.", 404
        )
    return users[0]


async def provision(
    session: AsyncSession,
    email: str,
    *,
    limit_usd: Decimal = DEFAULT_LIMIT_USD,
    reset: str | None = DEFAULT_RESET,
    config: Settings = global_settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Create a key in OpenRouter with this spend limit and give it to the
    learner. Refuses one who already has a key: revoke it, or they remove theirs.
    """
    if reset is not None and reset not in RESETS:
        raise ModelKeyError("invalid_reset", "Reset is daily, weekly or monthly.", 422)
    if limit_usd < 0:
        raise ModelKeyError("invalid_limit", "The limit cannot be negative.", 422)
    management = _management(config)
    fernet = _cipher(config)
    user = await _user_by_email(session, email)
    if await ModelKeyRepository(session).get(user.id):
        raise ModelKeyError(
            "model_key_exists", "That learner already has an OpenRouter key.", 409
        )
    await session.commit()
    keys = _client(config, transport)
    try:
        key, key_hash = await keys.create(
            management,
            name=f"aleph user {user.id}",
            limit_usd=float(limit_usd),
            reset=reset,
        )
    except OpenRouterKeyError as error:
        raise _from(error) from None
    try:
        await UserRepository(session).lock_by_id(user.id)
        saved = await ModelKeyRepository(session).replace(
            user_id=user.id,
            source="provisioned",
            ciphertext=fernet.encrypt(key.encode()).decode(),
            hint=key[-4:],
            openrouter_hash=key_hash,
            limit_usd=limit_usd,
            limit_reset=reset,
        )
        result = view(saved)
        await session.commit()
    except BaseException:
        # Nothing stored it, so nothing would ever revoke it.
        await session.rollback()
        await keys.delete(management, key_hash)
        raise
    logger.info("model_key_saved", source="provisioned")
    return {"user_id": str(user.id), **result}


async def revoke(
    session: AsyncSession,
    email: str,
    *,
    config: Settings = global_settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Delete the learner's provisioned key in OpenRouter, then here."""
    management = _management(config)
    user = await _user_by_email(session, email)
    row = await ModelKeyRepository(session).get(user.id)
    if row is None or row.source != "provisioned" or row.openrouter_hash is None:
        raise ModelKeyError(
            "model_key_not_provisioned", "That learner has no provisioned key.", 404
        )
    key_hash = row.openrouter_hash
    await session.commit()
    try:
        await _client(config, transport).delete(management, key_hash)
    except OpenRouterKeyError as error:
        raise _from(error) from None
    await ModelKeyRepository(session).delete(user.id)
    await session.commit()
    logger.info("model_key_removed", source="provisioned")
    return {"user_id": str(user.id), "revoked": True}


async def resolve_for_user(
    resolve_fn: Callable[[str], Model],
    model_id: str,
    user_id: uuid.UUID,
    *,
    session_factory: Callable[[], AbstractAsyncContextManager[AsyncSession]] = (
        new_session
    ),
    config: Settings = global_settings,
) -> Model:
    """Build ``model_id`` with the key that pays for ``user_id``'s calls.

    Only the real OpenRouter resolver needs a key: the stub and a test's
    injected resolver bill nobody, so they skip the lookup. Raises
    :class:`ModelKeyRequiredError` when the learner's flag is on and they have
    no usable key; every caller already treats a resolve error as a failed run.
    """
    binding: Binding = None
    if resolve_fn is resolve_model and model_id != STUB_MODEL_ID:
        async with session_factory() as session:
            binding = await binding_for(session, user_id, config)
    with use_model_key(binding):
        return resolve_fn(model_id)
