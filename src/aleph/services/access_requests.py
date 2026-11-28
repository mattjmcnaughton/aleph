"""Request access (docs/access-requests.md): a signed-out visitor leaves an email.

The answer is the same whether the email is new, already requested or already
has an account, so the form cannot be used to learn who uses Aleph. The email
is never logged or put on a span; only the operator's job prints the list.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from aleph.repositories.access_requests import AccessRequestRepository

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


class TooManyAccessRequestsError(Exception):
    """The hourly cap on new Access requests, across everyone, is reached."""


class AccessRequestService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.requests = AccessRequestRepository(session)

    async def request(self, email: str, *, hourly_limit: int) -> None:
        """Store ``email`` once, unless the last hour already holds ``hourly_limit``.

        The count is read without a lock, so a burst of concurrent requests can
        pass the cap by the number in flight; that bound is fine for a spam brake.
        """
        since = datetime.now(UTC) - timedelta(hours=1)
        if await self.requests.count_since(since) >= hourly_limit:
            raise TooManyAccessRequestsError
        await self.requests.add(email)
        await self.session.commit()

    async def list_oldest_first(self) -> list[tuple[str, datetime]]:
        return await self.requests.list_oldest_first()
