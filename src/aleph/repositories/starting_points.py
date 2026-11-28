"""Data access for Starting points (docs/tdds/starting-point.md D3a)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import delete, func, select, update

from aleph.models import StartingPoint

if TYPE_CHECKING:
    import datetime
    import uuid

    from sqlalchemy.ext.asyncio import AsyncSession


class StartingPointRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        topic: str,
        level: str,
        questions: list[dict[str, Any]],
    ) -> StartingPoint:
        row = StartingPoint(
            user_id=user_id, topic=topic, level=level, questions=questions
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def get_owned(
        self, starting_point_id: uuid.UUID, user_id: uuid.UUID
    ) -> StartingPoint | None:
        result = await self.session.execute(
            select(StartingPoint).where(
                StartingPoint.id == starting_point_id,
                StartingPoint.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    async def count_since(self, *, user_id: uuid.UUID, since: datetime.datetime) -> int:
        result = await self.session.execute(
            select(func.count())
            .select_from(StartingPoint)
            .where(StartingPoint.user_id == user_id, StartingPoint.created_at >= since)
        )
        return result.scalar_one()

    async def record_result(
        self, starting_point_id: uuid.UUID, result: dict[str, Any]
    ) -> bool:
        """Store the result once; ``False`` when one is already stored."""
        written = await self.session.execute(
            update(StartingPoint)
            .where(
                StartingPoint.id == starting_point_id,
                StartingPoint.result.is_(None),
            )
            .values(result=result)
            .returning(StartingPoint.id)
        )
        return written.scalar_one_or_none() is not None

    async def delete_created_before(self, cutoff: datetime.datetime) -> int:
        deleted = await self.session.execute(
            delete(StartingPoint)
            .where(StartingPoint.created_at < cutoff)
            .returning(StartingPoint.id)
        )
        return len(deleted.all())
