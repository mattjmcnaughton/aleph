"""Model key DTOs (``/api/v1/model-key``, docs/model-keys.md)."""

from __future__ import annotations

from decimal import Decimal  # noqa: TC003 - pydantic resolves annotations at runtime.
from typing import Literal

from pydantic import BaseModel, SecretStr


class SaveModelKeyRequest(BaseModel):
    # No length rule on purpose: FastAPI's 422 would echo the key back. The
    # service checks its shape and answers with a fixed message.
    key: SecretStr


class ModelKeyDTO(BaseModel):
    """The learner's key as shown: never the key, only its last four characters.

    ``available`` is false while ``MODEL_KEY_ENCRYPTION_KEY`` is unset, so no key
    can be saved; the shared key pays for every model call meanwhile.
    """

    available: bool
    source: Literal["own", "provisioned"] | None
    hint: str | None
    limit_usd: Decimal | None
    limit_reset: Literal["daily", "weekly", "monthly"] | None


class ModelKeyUsageDTO(BaseModel):
    """Spend on the key in USD, read live from OpenRouter; ``source`` null without
    a key, and then every other field is null too."""

    source: Literal["own", "provisioned"] | None
    usd_today: float | None = None
    usd_week: float | None = None
    usd_month: float | None = None
    usd_total: float | None = None
    limit_usd: float | None = None
    remaining_usd: float | None = None
    limit_reset: str | None = None
