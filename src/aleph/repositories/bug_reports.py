"""Data access for Bug reports.

Never opens or commits a transaction; :mod:`aleph.services.bug_reports` owns the
unit of work. Every query is scoped to one learner.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from aleph.models.bug_report import BugReport

if TYPE_CHECKING:
    import uuid

    from sqlalchemy.ext.asyncio import AsyncSession


class BugReportRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_for_user(self, user_id: uuid.UUID) -> list[BugReport]:
        """The learner's latest 200 reports, newest first."""
        return list(
            await self.session.scalars(
                select(BugReport)
                .where(BugReport.user_id == user_id)
                .order_by(BugReport.created_at.desc(), BugReport.id.desc())
                .limit(200)
            )
        )

    async def add(
        self, *, user_id: uuid.UUID, kind: str, note: str, context: dict[str, Any]
    ) -> BugReport:
        report = BugReport(
            user_id=user_id, kind=kind, note=note, context=context, status="open"
        )
        self.session.add(report)
        await self.session.flush()
        await self.session.refresh(report)
        return report

    async def get_for_user(
        self, user_id: uuid.UUID, report_id: uuid.UUID
    ) -> BugReport | None:
        return await self.session.scalar(
            select(BugReport).where(
                BugReport.id == report_id, BugReport.user_id == user_id
            )
        )
