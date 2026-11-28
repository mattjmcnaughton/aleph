"""Provision or revoke a learner's OpenRouter key (docs/model-keys.md).

    python -m aleph.jobs.model_keys provision <email> [--limit-usd 10] \
        [--reset daily|weekly|monthly|none]
    python -m aleph.jobs.model_keys revoke <email>

Needs ``OPENROUTER_MANAGEMENT_KEY`` and ``MODEL_KEY_ENCRYPTION_KEY``. Creating a
key spends nothing by itself; the learner's calls then spend up to its limit.
Prints the learner's id, the key's last four characters and its limit, never
the key.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from decimal import Decimal

from aleph import db
from aleph.logging import configure_logging
from aleph.services import model_keys


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m aleph.jobs.model_keys")
    commands = parser.add_subparsers(dest="command", required=True)
    provision = commands.add_parser("provision", help="give a learner a key")
    provision.add_argument("email")
    provision.add_argument(
        "--limit-usd", type=Decimal, default=model_keys.DEFAULT_LIMIT_USD
    )
    provision.add_argument(
        "--reset",
        choices=["daily", "weekly", "monthly", "none"],
        default=model_keys.DEFAULT_RESET,
    )
    revoke = commands.add_parser("revoke", help="delete a learner's provisioned key")
    revoke.add_argument("email")
    args = parser.parse_args(argv)

    configure_logging()
    try:
        async with db.new_session() as session:
            if args.command == "provision":
                result = await model_keys.provision(
                    session,
                    args.email,
                    limit_usd=args.limit_usd,
                    reset=None if args.reset == "none" else args.reset,
                )
            else:
                result = await model_keys.revoke(session, args.email)
    except model_keys.ModelKeyError as error:
        print(json.dumps(error.detail), file=sys.stderr)  # noqa: T201
        return 1
    finally:
        await db.dispose_engine()
    print(json.dumps(result, default=str))  # noqa: T201
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
