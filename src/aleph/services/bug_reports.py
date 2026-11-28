"""Report bug: file, list and close a listed learner's notes about Aleph itself.

Mirrored from accanto's TDD 21. Not learning activity: a report reads and
changes nothing else. Only learners whose email is in ``REPORT_BUG_EMAILS``
(``aleph.authz.can_report_bug``) have the feature; the router answers ``404``
to everyone else, so its presence reveals nothing.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from aleph.repositories.bug_reports import BugReportRepository

if TYPE_CHECKING:
    import uuid

    from sqlalchemy.ext.asyncio import AsyncSession

    from aleph.models.bug_report import BugReport


async def list_reports(session: AsyncSession, user_id: uuid.UUID) -> list[BugReport]:
    return await BugReportRepository(session).list_for_user(user_id)


async def create_report(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    kind: str,
    note: str,
    context: dict[str, Any],
) -> BugReport:
    """A retried ``POST`` files a second report: a duplicate line in a private
    list costs less than an idempotency key (as in accanto)."""
    report = await BugReportRepository(session).add(
        user_id=user_id, kind=kind, note=note, context=context
    )
    await session.commit()
    return report


async def set_status(
    session: AsyncSession, *, user_id: uuid.UUID, report_id: uuid.UUID, status: str
) -> BugReport | None:
    """Set the final status; ``None`` when the learner owns no such report."""
    report = await BugReportRepository(session).get_for_user(user_id, report_id)
    if report is None:
        return None
    report.status = status
    report.resolved_at = None if status == "open" else datetime.now(UTC)
    await session.commit()
    await session.refresh(report)
    return report
