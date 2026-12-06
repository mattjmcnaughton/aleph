"""Search key DTOs (``/api/v1/search-key``, docs/model-keys.md#search-keys)."""

from __future__ import annotations

from pydantic import BaseModel, SecretStr


class SaveSearchKeyRequest(BaseModel):
    # No length rule on purpose: FastAPI's 422 would echo the key back.
    key: SecretStr


class SearchKeyDTO(BaseModel):
    """The learner's Exa key as shown: only its last four characters.

    ``available`` is false while ``MODEL_KEY_ENCRYPTION_KEY`` is unset, so no key
    can be saved; ``hint`` is null without a key.
    """

    available: bool
    hint: str | None
