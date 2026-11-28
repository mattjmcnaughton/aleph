"""Data access for Access requests (docs/access-requests.md).

The caller owns the transaction, as in every repository.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from aleph.models import AccessRequest

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession


class AccessRequestRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def count_since(self, since: datetime) -> int:
        return (
            await self.session.scalar(
                select(func.count())
                .select_from(AccessRequest)
                .where(AccessRequest.created_at > since)
            )
            or 0
        )

    async def add(self, email: str) -> None:
        """Store ``email`` once; a repeat is absorbed by the unique column."""
        await self.session.execute(
            insert(AccessRequest)
            .values(email=email)
            .on_conflict_do_nothing(index_elements=[AccessRequest.email])
        )

    async def list_oldest_first(self) -> list[tuple[str, datetime]]:
        rows = await self.session.execute(
            select(AccessRequest.email, AccessRequest.created_at).order_by(
                AccessRequest.created_at, AccessRequest.email
            )
        )
        return [(email, created_at) for email, created_at in rows.all()]
