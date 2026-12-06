"""Data access for learners' Exa keys (docs/model-keys.md#search-keys).

Never opens or commits a transaction; :mod:`aleph.services.search_keys` owns the
unit of work.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from aleph.models.search_key import UserSearchKey

if TYPE_CHECKING:
    import uuid

    from sqlalchemy.ext.asyncio import AsyncSession


class SearchKeyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, user_id: uuid.UUID) -> UserSearchKey | None:
        return await self.session.scalar(
            select(UserSearchKey).where(UserSearchKey.user_id == user_id)
        )

    async def replace(
        self, *, user_id: uuid.UUID, ciphertext: str, hint: str
    ) -> UserSearchKey:
        """Store the learner's one key, replacing any earlier one."""
        await self.delete(user_id)
        key = UserSearchKey(user_id=user_id, ciphertext=ciphertext, hint=hint)
        self.session.add(key)
        await self.session.flush()
        return key

    async def delete(self, user_id: uuid.UUID) -> None:
        await self.session.execute(
            delete(UserSearchKey).where(UserSearchKey.user_id == user_id)
        )
