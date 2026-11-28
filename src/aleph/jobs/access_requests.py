"""List the Access requests left on the landing page (docs/access-requests.md).

    python -m aleph.jobs.access_requests

Prints one JSON line per request, oldest first. To approve someone, add their
email to ``ALLOWED_EMAILS``; their next sign-in creates the account.
"""

from __future__ import annotations

import argparse
import asyncio
import json

from aleph import db
from aleph.logging import configure_logging
from aleph.services.access_requests import AccessRequestService


async def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(
        prog="python -m aleph.jobs.access_requests", description=__doc__
    ).parse_args(argv)
    configure_logging()
    try:
        async with db.new_session() as session:
            rows = await AccessRequestService(session).list_oldest_first()
    finally:
        await db.dispose_engine()
    for email, requested_at in rows:
        print(json.dumps({"email": email, "requested_at": requested_at.isoformat()}))  # noqa: T201
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
