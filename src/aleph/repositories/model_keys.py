"""Data access for learners' model keys (docs/model-keys.md).

Never opens or commits a transaction; :mod:`aleph.services.model_keys` owns the
unit of work.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from aleph.models.model_key import UserModelKey

if TYPE_CHECKING:
    import uuid
    from decimal import Decimal

    from sqlalchemy.ext.asyncio import AsyncSession


class ModelKeyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, user_id: uuid.UUID) -> UserModelKey | None:
        return await self.session.scalar(
            select(UserModelKey).where(UserModelKey.user_id == user_id)
        )

    async def replace(
        self,
        *,
        user_id: uuid.UUID,
        source: str,
        ciphertext: str,
        hint: str,
        openrouter_hash: str | None = None,
        limit_usd: Decimal | None = None,
        limit_reset: str | None = None,
    ) -> UserModelKey:
        """Store the learner's one key, replacing any earlier one."""
        await self.delete(user_id)
        key = UserModelKey(
            user_id=user_id,
            source=source,
            ciphertext=ciphertext,
            hint=hint,
            openrouter_hash=openrouter_hash,
            limit_usd=limit_usd,
            limit_reset=limit_reset,
        )
        self.session.add(key)
        await self.session.flush()
        return key

    async def delete(self, user_id: uuid.UUID) -> None:
        await self.session.execute(
            delete(UserModelKey).where(UserModelKey.user_id == user_id)
        )
