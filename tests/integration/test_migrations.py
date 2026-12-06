"""Migration integration tests: each branch applies and reverses cleanly.

The per-test database is already at ``head`` (the conftest clones a template
migrated by Alembic), so these tests drive Alembic **down** to an earlier head
and back up again, asserting each step is reversible and no more invasive than
its TDD says.

**A step is asserted from its own vantage point, not from ``head``.** A test
about the ``0003`` step first drives the database down to ``0003``, and only
then compares — otherwise every later migration (``0004``, ``0005``, …) would
turn "the tutor branch alters none of Phase 1's tables" into an assertion about
the *whole* stack, and each new phase would break tests about the previous one.

Synchronous by necessity: ``alembic/env.py`` calls ``asyncio.run``, so it cannot
be driven from inside a running event loop.
"""

from __future__ import annotations

import asyncio

import asyncpg
import pytest

from .conftest import connect, run_alembic

PHASE_1_HEAD = "0002_path_model_overrides"
PHASE_2_HEAD = "0003_tutor_conversations"
# AL-203's step, stacked on the tutor branch: the flag-override table.
FLAGS_HEAD = "0004_user_feature_overrides"
# AL-300's step: the Phase 2B shaping branch.
SHAPING_HEAD = "0005_shaping"
# AL-320's step: shaping messages are path-level, so ``messages.lesson_id``
# becomes nullable.
MESSAGE_LESSON_HEAD = "0006_shaping_message_lesson"
# AL-321's step: one **applied** Change per proposal message, in the database.
APPLIED_CHANGE_HEAD = "0007_applied_change_uniqueness"
APPLIED_CHANGE_INDEX = "uq_path_changes_applied_message"
# Path title + Guidance's step: two additive, nullable columns on ``paths``.
TITLE_GUIDANCE_HEAD = "0008_path_title_and_guidance"
# Phase 5 streaks' step (D6): one partial index covering the one query.
STREAK_INDEX_HEAD = "0009_lesson_completed_at_index"
STREAK_INDEX_NAME = "ix_lessons_path_id_completed_at"

PHASE_1_TABLES = ("users", "paths", "units", "lessons", "quick_checks", "attempts")
PHASE_2_TABLES = ("conversations", "messages")
FLAGS_TABLE = "user_feature_overrides"
# 0033 drops the flag-override table again, so tests about it start here.
BEFORE_FLAG_DROP = "0034_bug_reports"
CHANGES_TABLE = "path_changes"


async def _tables(database_url: str) -> set[str]:
    connection = await connect(database_url)
    try:
        rows = await connection.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
    finally:
        await connection.close()
    return {row["tablename"] for row in rows}


async def _enum_types(database_url: str) -> set[str]:
    connection = await connect(database_url)
    try:
        rows = await connection.fetch(
            "SELECT typname FROM pg_type WHERE typtype = 'e'",
        )
    finally:
        await connection.close()
    return {row["typname"] for row in rows}


# Columns a *later* migration adds to a table an earlier step's test tracks. The
# "earlier tables are unchanged by step N" tests snapshot at head and downgrade
# one step below N, so a column some step after N added to a tracked table would
# otherwise read as "step N's downgrade dropped it". Grows with each such step.
PUBLIC_PROFILE_COLUMNS = {
    "users": {"handle", "profile_public", "profile_show_activity"},
    "paths": {"shared", "source_path_id"},
    "beats": {"shared", "source_beat_id"},
}
# 0026_linked_material: two columns on tracked tables, plus two new tables.
MATERIAL_COLUMNS = {"paths": {"material_mode"}, "lessons": {"material_sections"}}
MATERIAL_TABLES = {"materials", "material_sections"}
# 0030_paper_digests: one column on a tracked table and one on ``materials``.
PAPER_COLUMNS = {"lessons": {"material_concepts"}, "materials": {"digest"}}
LATER_COLUMNS: dict[str, set[str]] = {
    "paths": {"teaching_style", "search_outline", "search_lessons"}
    | PUBLIC_PROFILE_COLUMNS["paths"]
    | MATERIAL_COLUMNS["paths"],
    "lessons": MATERIAL_COLUMNS["lessons"] | PAPER_COLUMNS["lessons"],
    # 0017, 0023, 0025
    "users": {"time_zone", "time_zone_seen_at", "about_you"}
    | PUBLIC_PROFILE_COLUMNS["users"],
    "conversations": {"lesson_id"},  # 0021_lesson_conversations
    "quick_checks": {"grading_key"},  # 0027_quick_check_explanations
}


def _without_later_columns(snapshot: dict[str, set[str]]) -> dict[str, set[str]]:
    return {
        table: columns - LATER_COLUMNS.get(table, set())
        for table, columns in snapshot.items()
    }


async def _columns(database_url: str, table: str) -> set[str]:
    connection = await connect(database_url)
    try:
        rows = await connection.fetch(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = $1",
            table,
        )
    finally:
        await connection.close()
    return {row["column_name"] for row in rows}


async def _seed_phase_1_row(database_url: str) -> str:
    """Insert a users row so the downgrade can be shown not to disturb it."""
    connection = await connect(database_url)
    try:
        return await connection.fetchval(
            "INSERT INTO users (id, issuer, subject, username, display_name) "
            "VALUES (gen_random_uuid(), 'iss', 'sub', 'migration-user', 'M') "
            "RETURNING username"
        )
    finally:
        await connection.close()


async def _count(database_url: str, table: str) -> int:
    connection = await connect(database_url)
    try:
        # ``table`` is always one of this module's constants, never test input.
        return await connection.fetchval(f"SELECT count(*) FROM {table}")
    finally:
        await connection.close()


def test_tutor_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    database_url = isolated_database

    at_head = asyncio.run(_tables(database_url))
    assert PHASE_2_TABLES[0] in at_head
    assert PHASE_2_TABLES[1] in at_head
    assert set(PHASE_1_TABLES) <= at_head

    username = asyncio.run(_seed_phase_1_row(database_url))

    run_alembic(database_url, PHASE_1_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_tables(database_url))
    assert set(PHASE_2_TABLES) & after_downgrade == set()
    # Phase 1 is untouched by the reversal: tables *and* their rows survive.
    assert set(PHASE_1_TABLES) <= after_downgrade
    assert asyncio.run(_count(database_url, "users")) == 1
    # The tutor enum types are dropped with their tables (no orphan types left
    # behind to collide with a re-upgrade).
    assert {"message_role", "message_source"} & asyncio.run(
        _enum_types(database_url)
    ) == set()
    # Phase 1's enums are not collateral damage.
    assert {"level", "path_status", "lesson_generation_state"} <= asyncio.run(
        _enum_types(database_url)
    )

    run_alembic(database_url, PHASE_2_HEAD)

    reapplied = asyncio.run(_tables(database_url))
    assert set(PHASE_2_TABLES) <= reapplied
    assert set(PHASE_1_TABLES) <= reapplied
    assert asyncio.run(_count(database_url, "users")) == 1
    assert username == "migration-user"


def test_tutor_migration_creates_the_documented_columns(
    isolated_database: str,
) -> None:
    database_url = isolated_database
    # Asserted at ``0003``: later branches add their own columns to these
    # tables (2B's ``kind``/``proposal``), which is their business, not this
    # step's.
    run_alembic(database_url, PHASE_2_HEAD, downgrade=True)

    assert asyncio.run(_columns(database_url, "conversations")) == {
        "id",
        "created_at",
        "updated_at",
        "path_id",
    }
    assert asyncio.run(_columns(database_url, "messages")) == {
        "id",
        "created_at",
        "updated_at",
        "conversation_id",
        "position",
        "role",
        "content",
        "lesson_id",
        "source",
        "tutor_check",
    }


def test_phase_1_tables_are_unchanged_by_the_tutor_migration(
    isolated_database: str,
) -> None:
    """The tutor branch adds tables; it alters none of Phase 1's."""
    database_url = isolated_database
    # The comparison brackets *this* step: down to ``0003`` first, so what is
    # measured either side is the ``0003`` transition alone.
    run_alembic(database_url, PHASE_2_HEAD, downgrade=True)

    before = {
        table: asyncio.run(_columns(database_url, table)) for table in PHASE_1_TABLES
    }
    run_alembic(database_url, PHASE_1_HEAD, downgrade=True)
    after = {
        table: asyncio.run(_columns(database_url, table)) for table in PHASE_1_TABLES
    }

    assert before == after


# --------------------------------------------------------------------------- #
# AL-203: the feature-flag override table (migration 0004)
# --------------------------------------------------------------------------- #


async def _seed_override(database_url: str, flag_key: str) -> None:
    """Attach an override to the seeded users row (needs the FK to resolve)."""
    connection = await connect(database_url)
    try:
        await connection.execute(
            "INSERT INTO user_feature_overrides (user_id, flag_key, enabled) "
            "SELECT id, $1, TRUE FROM users LIMIT 1",
            flag_key,
        )
    finally:
        await connection.close()


def test_feature_flag_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    database_url = isolated_database
    run_alembic(database_url, BEFORE_FLAG_DROP, downgrade=True)

    assert FLAGS_TABLE in asyncio.run(_tables(database_url))
    asyncio.run(_seed_phase_1_row(database_url))
    asyncio.run(_seed_override(database_url, "tutor"))
    assert asyncio.run(_count(database_url, FLAGS_TABLE)) == 1

    run_alembic(database_url, PHASE_2_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_tables(database_url))
    assert FLAGS_TABLE not in after_downgrade
    # Strictly additive: the tutor branch and Phase 1 survive the reversal, rows
    # included (the override rows go with their own table and nothing else).
    assert set(PHASE_2_TABLES) <= after_downgrade
    assert set(PHASE_1_TABLES) <= after_downgrade
    assert asyncio.run(_count(database_url, "users")) == 1

    run_alembic(database_url, FLAGS_HEAD)

    assert FLAGS_TABLE in asyncio.run(_tables(database_url))
    assert asyncio.run(_count(database_url, "users")) == 1
    # The table comes back empty — overrides are exceptions, never data to
    # migrate (a deleted flag needs no data migration for the same reason).
    assert asyncio.run(_count(database_url, FLAGS_TABLE)) == 0


def test_feature_flag_migration_creates_the_documented_columns(
    isolated_database: str,
) -> None:
    run_alembic(isolated_database, BEFORE_FLAG_DROP, downgrade=True)
    assert asyncio.run(_columns(isolated_database, FLAGS_TABLE)) == {
        "user_id",
        "flag_key",
        "enabled",
        "updated_at",
    }


def test_feature_flag_overrides_cascade_when_a_user_is_deleted(
    isolated_database: str,
) -> None:
    """``ON DELETE CASCADE`` is a schema property, asserted at the SQL level."""
    database_url = isolated_database
    run_alembic(database_url, BEFORE_FLAG_DROP, downgrade=True)
    asyncio.run(_seed_phase_1_row(database_url))
    asyncio.run(_seed_override(database_url, "tutor"))

    async def _delete_users() -> None:
        connection = await connect(database_url)
        try:
            await connection.execute("DELETE FROM users")
        finally:
            await connection.close()

    asyncio.run(_delete_users())

    assert asyncio.run(_count(database_url, FLAGS_TABLE)) == 0


def test_earlier_tables_are_unchanged_by_the_feature_flag_migration(
    isolated_database: str,
) -> None:
    """The flag branch adds a table; it alters none of the existing ones."""
    database_url = isolated_database
    tracked = (*PHASE_1_TABLES, *PHASE_2_TABLES)
    # Bracket the ``0004`` transition only (see the module docstring).
    run_alembic(database_url, FLAGS_HEAD, downgrade=True)

    before = {table: asyncio.run(_columns(database_url, table)) for table in tracked}
    run_alembic(database_url, PHASE_2_HEAD, downgrade=True)
    after = {table: asyncio.run(_columns(database_url, table)) for table in tracked}

    assert before == after


# --------------------------------------------------------------------------- #
# AL-300: the shaping branch (migration 0005)
# --------------------------------------------------------------------------- #


async def _seed_lesson_conversation(database_url: str) -> None:
    """A 2A-shaped thread: user -> path -> unit -> lesson -> conversation.

    Seeded at ``0004`` — *before* ``conversations.kind`` exists — so the
    backfill assertion is about a genuinely pre-2B row rather than one this test
    wrote through the new column.
    """
    connection = await connect(database_url)
    try:
        await connection.execute(
            """
            WITH u AS (
                INSERT INTO users (id, issuer, subject, username, display_name)
                VALUES (gen_random_uuid(), 'iss', 'sub-2b', 'shaping-user', 'S')
                RETURNING id
            ), p AS (
                INSERT INTO paths (id, user_id, topic, level, status)
                SELECT gen_random_uuid(), u.id, 'Rust ownership',
                       'some_experience', 'ready'
                FROM u
                RETURNING id
            )
            INSERT INTO conversations (id, path_id)
            SELECT gen_random_uuid(), p.id FROM p
            """
        )
    finally:
        await connection.close()


async def _conversation_kinds(database_url: str) -> list[str]:
    connection = await connect(database_url)
    try:
        rows = await connection.fetch("SELECT kind::text AS kind FROM conversations")
    finally:
        await connection.close()
    return [row["kind"] for row in rows]


async def _unique_constraint_columns(database_url: str, table: str) -> dict[str, str]:
    """``{constraint name: its column list}`` for ``table``'s UNIQUE constraints."""
    connection = await connect(database_url)
    try:
        rows = await connection.fetch(
            """
            SELECT conname, pg_get_constraintdef(oid) AS definition
            FROM pg_constraint
            WHERE conrelid = $1::regclass AND contype = 'u'
            """,
            table,
        )
    finally:
        await connection.close()
    return {row["conname"]: row["definition"] for row in rows}


def test_shaping_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    database_url = isolated_database

    at_head = asyncio.run(_tables(database_url))
    assert CHANGES_TABLE in at_head

    asyncio.run(_seed_phase_1_row(database_url))

    run_alembic(database_url, FLAGS_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_tables(database_url))
    assert CHANGES_TABLE not in after_downgrade
    # Everything before 2B survives the reversal, rows included.
    assert set(PHASE_1_TABLES) <= after_downgrade
    assert set(PHASE_2_TABLES) <= after_downgrade
    assert FLAGS_TABLE in after_downgrade
    assert asyncio.run(_count(database_url, "users")) == 1
    # The 2B enum types go with the step (no orphan types to collide with a
    # re-upgrade).
    assert {
        "conversation_kind",
        "path_change_kind",
        "path_change_status",
    } & asyncio.run(_enum_types(database_url)) == set()
    # Earlier phases' enums are not collateral damage.
    assert {"message_role", "message_source", "level", "path_status"} <= asyncio.run(
        _enum_types(database_url)
    )

    run_alembic(database_url, SHAPING_HEAD)

    reapplied = asyncio.run(_tables(database_url))
    assert CHANGES_TABLE in reapplied
    assert set(PHASE_1_TABLES) <= reapplied
    assert asyncio.run(_count(database_url, "users")) == 1
    assert asyncio.run(_count(database_url, CHANGES_TABLE)) == 0


def test_shaping_migration_creates_the_documented_columns(
    isolated_database: str,
) -> None:
    database_url = isolated_database

    assert asyncio.run(_columns(database_url, CHANGES_TABLE)) == {
        "id",
        "created_at",
        "updated_at",
        "path_id",
        "message_id",
        "kind",
        "payload",
        "status",
        "applied_at",
        "undone_at",
    }
    # The three additive columns on existing tables (TDD §4).
    assert "kind" in asyncio.run(_columns(database_url, "conversations"))
    assert "proposal" in asyncio.run(_columns(database_url, "messages"))
    assert "revision_instruction" in asyncio.run(_columns(database_url, "lessons"))


def test_existing_conversations_are_backfilled_to_the_lesson_kind(
    isolated_database: str,
) -> None:
    """The 2A thread a learner already has becomes a ``lesson`` thread (D3).

    The row is written at ``0004``, before the column exists, so this proves the
    *migration* backfills it — the ``DEFAULT 'lesson'`` on the ``ALTER``, which
    is also why the widened unique constraint can be swapped in the same
    transaction without finding a NULL.
    """
    database_url = isolated_database

    run_alembic(database_url, FLAGS_HEAD, downgrade=True)
    asyncio.run(_seed_lesson_conversation(database_url))

    run_alembic(database_url, SHAPING_HEAD)

    assert asyncio.run(_conversation_kinds(database_url)) == ["lesson"]


def test_shaping_migration_swaps_the_conversation_uniqueness(
    isolated_database: str,
) -> None:
    """``UNIQUE (path_id)`` becomes ``UNIQUE (path_id, kind)`` — swapped, not added."""
    database_url = isolated_database
    run_alembic(database_url, SHAPING_HEAD, downgrade=True)

    at_head = asyncio.run(_unique_constraint_columns(database_url, "conversations"))
    assert "uq_conversations_path" not in at_head
    assert "(path_id, kind)" in at_head["uq_conversations_path_kind"]

    run_alembic(database_url, FLAGS_HEAD, downgrade=True)

    reversed_ = asyncio.run(_unique_constraint_columns(database_url, "conversations"))
    assert "uq_conversations_path_kind" not in reversed_
    assert "(path_id)" in reversed_["uq_conversations_path"]


def test_earlier_tables_keep_their_columns_through_the_shaping_reversal(
    isolated_database: str,
) -> None:
    """2B adds columns and one table; it removes nothing from what came before."""
    database_url = isolated_database
    run_alembic(database_url, BEFORE_FLAG_DROP, downgrade=True)
    tracked = (*PHASE_1_TABLES, *PHASE_2_TABLES, FLAGS_TABLE)

    before = {table: asyncio.run(_columns(database_url, table)) for table in tracked}
    run_alembic(database_url, FLAGS_HEAD, downgrade=True)
    after = {table: asyncio.run(_columns(database_url, table)) for table in tracked}

    # Every column added *after* ``FLAGS_HEAD`` — the downgrade above unwinds the
    # whole span, not just 2B, so this map grows with each later migration even
    # though the test is named for the shaping reversal. ``paths.title`` /
    # ``paths.guidance`` arrive in 0008; leaving them out would read as "the
    # downgrade dropped a column it should have kept", which is exactly the
    # regression this test exists to catch.
    added = {
        "conversations": {"kind", "lesson_id"},
        "messages": {"proposal"},
        "lessons": {
            "revision_instruction",
            *MATERIAL_COLUMNS["lessons"],
            *PAPER_COLUMNS["lessons"],
        },
        "quick_checks": {"grading_key"},
        "paths": {
            "title",
            "guidance",
            "teaching_style",
            "search_outline",
            "search_lessons",
            *PUBLIC_PROFILE_COLUMNS["paths"],
            *MATERIAL_COLUMNS["paths"],
        },
        "users": {
            "time_zone",
            "time_zone_seen_at",
            "about_you",
            *PUBLIC_PROFILE_COLUMNS["users"],
        },
    }
    assert {
        table: columns - added.get(table, set()) for table, columns in before.items()
    } == after


# --------------------------------------------------------------------------- #
# AL-320: shaping messages are path-level (migration 0006)
#
# The one schema gap TDD §4 did not spell out. ``messages.lesson_id`` is 2A's
# ``NOT NULL`` — right for a turn asked *in* a lesson, impossible for a shaping
# turn, which is about the path as a whole. The step is a single dropped
# ``NOT NULL``; what is worth asserting is that it really is only that, and that
# the reversal restores the constraint cleanly by removing the rows that could
# not have existed before it.
# --------------------------------------------------------------------------- #


async def _is_nullable(database_url: str, table: str, column: str) -> bool:
    connection = await connect(database_url)
    try:
        value = await connection.fetchval(
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = $1 AND column_name = $2",
            table,
            column,
        )
    finally:
        await connection.close()
    return value == "YES"


async def _seed_both_threads(database_url: str) -> None:
    """A path with an in-lesson turn *and* a shaping turn (the 0006 shape).

    The lesson message names its lesson; the shaping message names none, which
    is only expressible at ``0006`` — and is exactly the row the downgrade has
    to clear before ``NOT NULL`` can come back.
    """
    connection = await connect(database_url)
    try:
        await connection.execute(
            """
            WITH u AS (
                INSERT INTO users (id, issuer, subject, username, display_name)
                VALUES (gen_random_uuid(), 'iss', 'sub-320', 'shaping-msg', 'S')
                RETURNING id
            ), p AS (
                INSERT INTO paths (id, user_id, topic, level, status)
                SELECT gen_random_uuid(), u.id, 'Rust ownership',
                       'some_experience', 'ready'
                FROM u
                RETURNING id
            ), un AS (
                INSERT INTO units (id, path_id, position, title, summary)
                SELECT gen_random_uuid(), p.id, 1, 'Foundations', 's' FROM p
                RETURNING id, path_id
            ), l AS (
                INSERT INTO lessons (
                    id, path_id, unit_id, position_in_path, position_in_unit,
                    title, generation_state
                )
                SELECT gen_random_uuid(), un.path_id, un.id, 1, 1,
                       'What ownership is', 'generated'
                FROM un
                RETURNING id, path_id
            ), lc AS (
                INSERT INTO conversations (id, path_id, kind)
                SELECT gen_random_uuid(), l.path_id, 'lesson' FROM l
                RETURNING id
            ), sc AS (
                INSERT INTO conversations (id, path_id, kind)
                SELECT gen_random_uuid(), l.path_id, 'shaping' FROM l
                RETURNING id
            ), lm AS (
                INSERT INTO messages (
                    id, conversation_id, lesson_id, position, role, content
                )
                SELECT gen_random_uuid(), lc.id, l.id, 1, 'learner', 'in a lesson'
                FROM lc, l
                RETURNING id
            )
            INSERT INTO messages (
                id, conversation_id, lesson_id, position, role, content
            )
            SELECT gen_random_uuid(), sc.id, NULL, 1, 'learner', 'about the path'
            FROM sc
            """
        )
    finally:
        await connection.close()


async def _message_contents(database_url: str) -> set[str]:
    connection = await connect(database_url)
    try:
        rows = await connection.fetch("SELECT content FROM messages")
    finally:
        await connection.close()
    return {row["content"] for row in rows}


def test_the_message_lesson_step_only_drops_a_not_null(
    isolated_database: str,
) -> None:
    """At ``head`` the column is nullable; at ``0005`` it is not. Nothing else moves."""
    database_url = isolated_database

    assert asyncio.run(_is_nullable(database_url, "messages", "lesson_id"))
    at_head = asyncio.run(_columns(database_url, "messages"))

    run_alembic(database_url, SHAPING_HEAD, downgrade=True)

    assert not asyncio.run(_is_nullable(database_url, "messages", "lesson_id"))
    assert asyncio.run(_columns(database_url, "messages")) == at_head, (
        "the step adds and removes no column — it is one constraint"
    )


def test_the_message_lesson_step_reverses_by_dropping_shaping_messages(
    isolated_database: str,
) -> None:
    """The reversal clears exactly the rows ``NOT NULL`` cannot hold.

    A shaping message is *defined* by having no lesson, so restoring the
    constraint means dropping those rows — data-loss-on-downgrade, the standard
    posture, and the same one ``0005`` takes for shaping conversations. The
    in-lesson turn is untouched, which is the half that matters: a downgrade
    must not cost a learner their 2A thread.
    """
    database_url = isolated_database

    run_alembic(database_url, MESSAGE_LESSON_HEAD, downgrade=True)
    asyncio.run(_seed_both_threads(database_url))
    assert asyncio.run(_count(database_url, "messages")) == 2

    run_alembic(database_url, SHAPING_HEAD, downgrade=True)

    assert asyncio.run(_message_contents(database_url)) == {"in a lesson"}

    run_alembic(database_url, MESSAGE_LESSON_HEAD)

    assert asyncio.run(_is_nullable(database_url, "messages", "lesson_id"))
    assert asyncio.run(_message_contents(database_url)) == {"in a lesson"}


# --------------------------------------------------------------------------- #
# AL-321: one applied Change per proposal (migration 0007)
#
# The consent rule — "a Proposal is applied at most once" — moved out of one
# process's lock and into the schema, because a rolling deploy briefly runs two
# machines and neither one's lock excludes the other's. What is worth asserting
# is that the index really is *partial* in both directions: it must reject a
# second **applied** row for one message, and must not stand in the way of the
# two shapes that are legal — an undone row, and the NULL ``message_id`` a
# cleared thread leaves behind (D3).
# --------------------------------------------------------------------------- #


async def _indexes(database_url: str, table: str) -> dict[str, str]:
    """``{index name: its definition}`` for ``table``."""
    connection = await connect(database_url)
    try:
        rows = await connection.fetch(
            "SELECT indexname, indexdef FROM pg_indexes "
            "WHERE schemaname = 'public' AND tablename = $1",
            table,
        )
    finally:
        await connection.close()
    return {row["indexname"]: row["indexdef"] for row in rows}


async def _seed_proposal_message(database_url: str) -> tuple[str, str]:
    """A path with a shaping message on it; returns ``(path_id, message_id)``."""
    connection = await connect(database_url)
    try:
        row = await connection.fetchrow(
            """
            WITH u AS (
                INSERT INTO users (id, issuer, subject, username, display_name)
                VALUES (gen_random_uuid(), 'iss', 'sub-321', 'apply-once', 'A')
                RETURNING id
            ), p AS (
                INSERT INTO paths (id, user_id, topic, level, status)
                SELECT gen_random_uuid(), u.id, 'Rust ownership',
                       'some_experience', 'ready'
                FROM u
                RETURNING id
            ), c AS (
                INSERT INTO conversations (id, path_id, kind)
                SELECT gen_random_uuid(), p.id, 'shaping' FROM p
                RETURNING id, path_id
            )
            INSERT INTO messages (
                id, conversation_id, lesson_id, position, role, content
            )
            SELECT gen_random_uuid(), c.id, NULL, 1, 'tutor', 'a proposal'
            FROM c
            RETURNING id AS message_id,
                      (SELECT path_id FROM c) AS path_id
            """
        )
    finally:
        await connection.close()
    return str(row["path_id"]), str(row["message_id"])


async def _insert_change(
    database_url: str, *, path_id: str, message_id: str | None, status: str
) -> None:
    connection = await connect(database_url)
    try:
        await connection.execute(
            "INSERT INTO path_changes (id, path_id, message_id, kind, payload, status) "
            "VALUES (gen_random_uuid(), $1::uuid, $2::uuid, 'add_lessons', "
            "'{}'::jsonb, $3::path_change_status)",
            path_id,
            message_id,
            status,
        )
    finally:
        await connection.close()


def test_the_applied_change_index_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """Index-only, both ways: nothing else about ``path_changes`` moves."""
    database_url = isolated_database

    at_head = asyncio.run(_indexes(database_url, CHANGES_TABLE))
    assert APPLIED_CHANGE_INDEX in at_head
    assert "UNIQUE" in at_head[APPLIED_CHANGE_INDEX]
    assert "status = 'applied'" in at_head[APPLIED_CHANGE_INDEX]
    columns = asyncio.run(_columns(database_url, CHANGES_TABLE))

    run_alembic(database_url, MESSAGE_LESSON_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_indexes(database_url, CHANGES_TABLE))
    assert APPLIED_CHANGE_INDEX not in after_downgrade
    assert after_downgrade.keys() | {APPLIED_CHANGE_INDEX} == at_head.keys()
    assert asyncio.run(_columns(database_url, CHANGES_TABLE)) == columns

    run_alembic(database_url, APPLIED_CHANGE_HEAD)

    assert asyncio.run(_indexes(database_url, CHANGES_TABLE)).keys() == at_head.keys()


def test_a_proposal_cannot_be_applied_twice(isolated_database: str) -> None:
    """The rule the index exists for, asserted at the SQL level."""
    database_url = isolated_database
    path_id, message_id = asyncio.run(_seed_proposal_message(database_url))

    asyncio.run(
        _insert_change(
            database_url, path_id=path_id, message_id=message_id, status="applied"
        )
    )

    with pytest.raises(asyncpg.UniqueViolationError):
        asyncio.run(
            _insert_change(
                database_url, path_id=path_id, message_id=message_id, status="applied"
            )
        )


def test_the_index_leaves_undone_rows_and_cleared_threads_alone(
    isolated_database: str,
) -> None:
    """Partial and NULL-tolerant: the two legal shapes still fit.

    ``apply → undo → apply`` is a real sequence (the service refuses the second
    tap for its own product reason, which is not this index's business), and a
    Change whose proposal message a "new conversation" cleared carries a NULL
    ``message_id`` — many of those must coexist, which they do because NULLs are
    never equal to one another.
    """
    database_url = isolated_database
    path_id, message_id = asyncio.run(_seed_proposal_message(database_url))

    asyncio.run(
        _insert_change(
            database_url, path_id=path_id, message_id=message_id, status="undone"
        )
    )
    asyncio.run(
        _insert_change(
            database_url, path_id=path_id, message_id=message_id, status="applied"
        )
    )
    asyncio.run(
        _insert_change(database_url, path_id=path_id, message_id=None, status="applied")
    )
    asyncio.run(
        _insert_change(database_url, path_id=path_id, message_id=None, status="applied")
    )

    assert asyncio.run(_count(database_url, CHANGES_TABLE)) == 4


# --------------------------------------------------------------------------- #
# Path title and Guidance: two additive, nullable columns (migration 0008)
#
# The simplest shape a migration can take — two ``add_column``/``drop_column``
# pairs, no new table, no constraint, no backfill (the migration's own
# docstring: every pre-existing row predates both concepts, so ``NULL`` is the
# honest state, not a placeholder). What is worth asserting is exactly that
# minimalism: only ``paths`` gains columns, only these two, no other table or
# column moves, and a downgrade/reapply round-trip is clean (data-loss in the
# two dropped columns themselves is the documented, expected cost).
# --------------------------------------------------------------------------- #


async def _seed_path_row(database_url: str) -> str:
    """Insert a bare ``paths`` row (with its FK user); returns the path id."""
    connection = await connect(database_url)
    try:
        return str(
            await connection.fetchval(
                """
                WITH u AS (
                    INSERT INTO users (
                        id, issuer, subject, username, display_name
                    )
                    VALUES (
                        gen_random_uuid(), 'iss', 'sub-title', 'title-guidance', 'T'
                    )
                    RETURNING id
                )
                INSERT INTO paths (id, user_id, topic, level, status)
                SELECT gen_random_uuid(), u.id, 'Rust ownership',
                       'some_experience', 'ready'
                FROM u
                RETURNING id
                """
            )
        )
    finally:
        await connection.close()


async def _set_title_and_guidance(
    database_url: str, path_id: str, *, title: str, guidance: str
) -> None:
    connection = await connect(database_url)
    try:
        await connection.execute(
            "UPDATE paths SET title = $2, guidance = $3 WHERE id = $1::uuid",
            path_id,
            title,
            guidance,
        )
    finally:
        await connection.close()


async def _title_and_guidance(
    database_url: str, path_id: str
) -> tuple[str | None, str | None]:
    connection = await connect(database_url)
    try:
        row = await connection.fetchrow(
            "SELECT title, guidance FROM paths WHERE id = $1::uuid", path_id
        )
    finally:
        await connection.close()
    assert row is not None
    return row["title"], row["guidance"]


def test_the_title_and_guidance_step_only_adds_two_columns(
    isolated_database: str,
) -> None:
    """At ``0007`` neither column exists; at head both do. Nothing else moves."""
    database_url = isolated_database

    at_head = asyncio.run(_columns(database_url, "paths"))
    assert {"title", "guidance"} <= at_head

    run_alembic(database_url, APPLIED_CHANGE_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_columns(database_url, "paths"))
    assert after_downgrade == at_head - {"title", "guidance"} - LATER_COLUMNS["paths"]

    run_alembic(database_url, TITLE_GUIDANCE_HEAD)

    assert (
        asyncio.run(_columns(database_url, "paths")) == at_head - LATER_COLUMNS["paths"]
    )


def test_the_title_and_guidance_step_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """Applies and reverses (CLAUDE.md pattern): the path row itself survives.

    A downgrade drops the two columns — their contents are lost with them, as
    the migration's own docstring documents — but the ``paths`` row and every
    other column on it are untouched, and reapplying brings the columns back
    (``NULL``, the same "no historical value" state a pre-migration row got).
    """
    database_url = isolated_database
    path_id = asyncio.run(_seed_path_row(database_url))
    asyncio.run(
        _set_title_and_guidance(
            database_url,
            path_id,
            title="Rust ownership, the practical parts",
            guidance="Focus on hands-on examples, skip the history.",
        )
    )
    assert asyncio.run(_title_and_guidance(database_url, path_id)) == (
        "Rust ownership, the practical parts",
        "Focus on hands-on examples, skip the history.",
    )

    run_alembic(database_url, APPLIED_CHANGE_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_columns(database_url, "paths"))
    assert "title" not in after_downgrade
    assert "guidance" not in after_downgrade
    # The row itself, and its other columns, survive the reversal.
    assert asyncio.run(_count(database_url, "paths")) == 1

    run_alembic(database_url, TITLE_GUIDANCE_HEAD)

    # Reapplying is schema-only (no backfill): the columns are back, but empty —
    # the same honest "nothing to compute" state a pre-migration row gets.
    assert asyncio.run(_title_and_guidance(database_url, path_id)) == (None, None)


# --------------------------------------------------------------------------- #
# Phase 5 streaks: the completion-day index (migration 0009)
#
# D1's whole payoff shows up here too: the slice's entire migration is one
# partial index, nothing else — no table, no column, no backfill (TDD §4/D6).
# What is worth asserting mirrors 0007's own index-only step: the index
# appears, is genuinely partial (``WHERE completed_at IS NOT NULL``), and no
# table or column moves either way.
# --------------------------------------------------------------------------- #


def test_the_streak_index_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """Index-only, both ways: nothing else about ``lessons`` moves."""
    database_url = isolated_database

    at_head = asyncio.run(_indexes(database_url, "lessons"))
    assert STREAK_INDEX_NAME in at_head
    assert "completed_at IS NOT NULL" in at_head[STREAK_INDEX_NAME]
    columns = asyncio.run(_columns(database_url, "lessons"))

    run_alembic(database_url, TITLE_GUIDANCE_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_indexes(database_url, "lessons"))
    assert STREAK_INDEX_NAME not in after_downgrade
    assert after_downgrade.keys() | {STREAK_INDEX_NAME} == at_head.keys()
    assert asyncio.run(_columns(database_url, "lessons")) == (
        columns - MATERIAL_COLUMNS["lessons"] - PAPER_COLUMNS["lessons"]
    )

    run_alembic(database_url, STREAK_INDEX_HEAD)

    assert asyncio.run(_indexes(database_url, "lessons")).keys() == at_head.keys()


def test_earlier_tables_are_unchanged_by_the_streak_index_migration(
    isolated_database: str,
) -> None:
    """The step adds one index; it alters no table or column."""
    database_url = isolated_database
    run_alembic(database_url, BEFORE_FLAG_DROP, downgrade=True)
    tracked = (*PHASE_1_TABLES, *PHASE_2_TABLES, FLAGS_TABLE, CHANGES_TABLE)

    before = {table: asyncio.run(_columns(database_url, table)) for table in tracked}
    run_alembic(database_url, TITLE_GUIDANCE_HEAD, downgrade=True)
    after = {table: asyncio.run(_columns(database_url, table)) for table in tracked}

    assert _without_later_columns(before) == after


# --------------------------------------------------------------------------- #
# Phase 3: flashcards (migration 0010)
#
# Three new tables — D1's two (``flashcards``, ``flashcard_reviews``) plus the
# sparse ``flashcard_draft_runs`` claim row (D7) — and two new enum types.
# ``0010`` is the only migration in the repo whose downgrade drops enum types
# alongside its tables (TDD §4), which is exactly the failure a reapply test
# catches: an enum type left behind (or a drop that races the tables using it)
# would collide with, or break, the next upgrade. Mirrors the tutor branch's
# own enum-drop assertions (``0003``).
# --------------------------------------------------------------------------- #

FLASHCARDS_HEAD = "0010_flashcards"
FLASHCARDS_TABLES = ("flashcards", "flashcard_reviews", "flashcard_draft_runs")
FLASHCARDS_ENUM_TYPES = ("flashcard_grade", "flashcard_draft_run_state")


def test_flashcards_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    database_url = isolated_database

    run_alembic(database_url, FLASHCARDS_HEAD, downgrade=True)
    at_head = asyncio.run(_tables(database_url))
    assert set(FLASHCARDS_TABLES) <= at_head

    username = asyncio.run(_seed_phase_1_row(database_url))

    run_alembic(database_url, STREAK_INDEX_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_tables(database_url))
    assert set(FLASHCARDS_TABLES) & after_downgrade == set()
    # Everything before Phase 3 survives the reversal, rows included.
    assert set(PHASE_1_TABLES) <= after_downgrade
    assert set(PHASE_2_TABLES) <= after_downgrade
    assert FLAGS_TABLE in after_downgrade
    assert CHANGES_TABLE in after_downgrade
    assert asyncio.run(_count(database_url, "users")) == 1
    # The two Phase 3 enum types go with the step — no orphan type left behind
    # to collide with a re-upgrade. This is the property this test exists for.
    assert set(FLASHCARDS_ENUM_TYPES) & asyncio.run(_enum_types(database_url)) == set()
    # Earlier phases' enums are not collateral damage.
    assert {
        "message_role",
        "message_source",
        "level",
        "path_status",
        "conversation_kind",
        "path_change_kind",
        "path_change_status",
    } <= asyncio.run(_enum_types(database_url))

    run_alembic(database_url, FLASHCARDS_HEAD)

    reapplied = asyncio.run(_tables(database_url))
    assert set(FLASHCARDS_TABLES) <= reapplied
    assert set(PHASE_1_TABLES) <= reapplied
    assert asyncio.run(_count(database_url, "users")) == 1
    assert username == "migration-user"
    # The tables come back empty — a migration reapply is schema-only.
    for table in FLASHCARDS_TABLES:
        assert asyncio.run(_count(database_url, table)) == 0
    assert set(FLASHCARDS_ENUM_TYPES) <= asyncio.run(_enum_types(database_url))


def test_flashcards_migration_creates_the_documented_columns(
    isolated_database: str,
) -> None:
    """Asserted at ``0010`` (``FLASHCARDS_HEAD``), not at ``head``: ``0011``
    (AL-410) adds two more columns to ``flashcards``, so this step's own
    column set is only stable if bracketed rather than read off whatever
    ``head`` happens to be — the same "a step is asserted from its own
    vantage point" rule the module docstring states.
    """
    database_url = isolated_database
    run_alembic(database_url, FLASHCARDS_HEAD, downgrade=True)

    assert asyncio.run(_columns(database_url, "flashcards")) == {
        "id",
        "user_id",
        "front",
        "back",
        "kept_at",
        "rung",
        "due_on",
        "source_lesson_id",
        "source_path_id",
        "source_lesson_title",
        "source_path_title",
        "source_generated_at",
        "created_at",
        "updated_at",
    }
    assert asyncio.run(_columns(database_url, "flashcard_reviews")) == {
        "id",
        "card_id",
        "user_id",
        "grade",
        "reviewed_at",
        "local_day",
        "rung_before",
        "rung_after",
        "due_on_before",
        "due_on_after",
        "created_at",
        "updated_at",
    }
    assert asyncio.run(_columns(database_url, "flashcard_draft_runs")) == {
        "lesson_id",
        "state",
        "started_at",
        "error",
        "created_at",
        "updated_at",
    }


def test_earlier_tables_are_unchanged_by_the_flashcards_migration(
    isolated_database: str,
) -> None:
    """The Phase 3 branch adds three tables; it alters none of the existing ones."""
    database_url = isolated_database
    run_alembic(database_url, BEFORE_FLAG_DROP, downgrade=True)
    tracked = (
        *PHASE_1_TABLES,
        *PHASE_2_TABLES,
        FLAGS_TABLE,
        CHANGES_TABLE,
        "lessons",
        "paths",
    )

    before = {table: asyncio.run(_columns(database_url, table)) for table in tracked}
    run_alembic(database_url, STREAK_INDEX_HEAD, downgrade=True)
    after = {table: asyncio.run(_columns(database_url, table)) for table in tracked}

    assert _without_later_columns(before) == after


# --------------------------------------------------------------------------- #
# AL-410 (issue #156): card management (migration 0011)
#
# Two nullable columns (`deleted_at`, `edited_at`) plus a rewritten partial
# index and one new one — the migration's own docstring records *why* (soft
# delete protects the streak/D1's replay guarantee; edit provenance protects
# the eval sample). What is worth asserting mirrors every other pure-schema
# step in this file: the columns appear/disappear cleanly, the rewritten
# index's *predicate* really does widen (not just survive under the same
# name), the new index is genuinely partial, and no other table moves either
# way.
# --------------------------------------------------------------------------- #

CARD_MANAGEMENT_HEAD = "0011_flashcard_management"
DUE_ON_INDEX = "ix_flashcards_user_id_due_on"
KEPT_AT_INDEX = "ix_flashcards_user_id_kept_at"


def test_the_card_management_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    database_url = isolated_database

    run_alembic(database_url, CARD_MANAGEMENT_HEAD, downgrade=True)
    at_head = asyncio.run(_columns(database_url, "flashcards"))
    assert {"deleted_at", "edited_at"} <= at_head
    at_head_indexes = asyncio.run(_indexes(database_url, "flashcards"))
    assert KEPT_AT_INDEX in at_head_indexes
    assert "kept_at IS NOT NULL" in at_head_indexes[DUE_ON_INDEX]
    assert "deleted_at IS NULL" in at_head_indexes[DUE_ON_INDEX]

    username = asyncio.run(_seed_phase_1_row(database_url))

    run_alembic(database_url, FLASHCARDS_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_columns(database_url, "flashcards"))
    assert after_downgrade == at_head - {"deleted_at", "edited_at"}
    after_indexes = asyncio.run(_indexes(database_url, "flashcards"))
    assert KEPT_AT_INDEX not in after_indexes
    # The old, narrower predicate comes back exactly — not left widened.
    assert "kept_at IS NOT NULL" in after_indexes[DUE_ON_INDEX]
    assert "deleted_at" not in after_indexes[DUE_ON_INDEX]
    assert asyncio.run(_count(database_url, "users")) == 1

    run_alembic(database_url, CARD_MANAGEMENT_HEAD)

    reapplied = asyncio.run(_columns(database_url, "flashcards"))
    assert reapplied == at_head
    reapplied_indexes = asyncio.run(_indexes(database_url, "flashcards"))
    assert KEPT_AT_INDEX in reapplied_indexes
    assert "kept_at IS NOT NULL" in reapplied_indexes[DUE_ON_INDEX]
    assert "deleted_at IS NULL" in reapplied_indexes[DUE_ON_INDEX]
    assert asyncio.run(_count(database_url, "users")) == 1
    assert username == "migration-user"


def test_the_card_management_migration_widens_the_due_on_index_predicate(
    isolated_database: str,
) -> None:
    """The step this test is named for: ``0011`` does not merely add a
    column, it **rewrites** the one index the daily selection's hot path
    actually uses, so a soft-deleted card cannot linger in it."""
    database_url = isolated_database

    run_alembic(database_url, FLASHCARDS_HEAD, downgrade=True)
    before_indexes = asyncio.run(_indexes(database_url, "flashcards"))
    assert "kept_at IS NOT NULL" in before_indexes[DUE_ON_INDEX]
    assert "deleted_at" not in before_indexes[DUE_ON_INDEX]

    run_alembic(database_url, CARD_MANAGEMENT_HEAD)

    after_indexes = asyncio.run(_indexes(database_url, "flashcards"))
    assert "kept_at IS NOT NULL" in after_indexes[DUE_ON_INDEX]
    assert "deleted_at IS NULL" in after_indexes[DUE_ON_INDEX]


def test_the_new_kept_at_index_is_partial_and_descending(
    isolated_database: str,
) -> None:
    """The card list's own ordering index (§2): partial like the rewritten
    one above, and genuinely ``DESC`` — a plain ascending index would not
    match `ORDER BY kept_at DESC, id DESC`."""
    database_url = isolated_database

    run_alembic(database_url, CARD_MANAGEMENT_HEAD, downgrade=True)
    indexdef = asyncio.run(_indexes(database_url, "flashcards"))[KEPT_AT_INDEX]

    assert "user_id" in indexdef
    assert "kept_at" in indexdef
    assert "DESC" in indexdef
    assert "kept_at IS NOT NULL" in indexdef
    assert "deleted_at IS NULL" in indexdef


def test_earlier_tables_are_unchanged_by_the_card_management_migration(
    isolated_database: str,
) -> None:
    """The step adds two columns and rewrites/adds indexes on ``flashcards``
    alone; it alters no other table."""
    database_url = isolated_database
    tracked = (
        *PHASE_1_TABLES,
        *PHASE_2_TABLES,
        FLAGS_TABLE,
        CHANGES_TABLE,
        "lessons",
        "paths",
        "flashcard_reviews",
        "flashcard_draft_runs",
    )

    run_alembic(database_url, CARD_MANAGEMENT_HEAD, downgrade=True)
    before = {table: asyncio.run(_columns(database_url, table)) for table in tracked}
    run_alembic(database_url, FLASHCARDS_HEAD, downgrade=True)
    after = {table: asyncio.run(_columns(database_url, table)) for table in tracked}

    assert _without_later_columns(before) == after


# --------------------------------------------------------------------------- #
# AL-511 (issue #168): the analyst branch (migration 0012) — beats, briefs,
# brief_sources.
#
# Same shape as the flashcards branch above: three new tables and two new
# enum types (``level`` is reused, not redeclared, per TDD D13's correction),
# additive and reversible by dropping the three tables. Column inventories are
# asserted from ``0012``'s own vantage point, matching every other step in
# this file.
# --------------------------------------------------------------------------- #

ANALYST_HEAD = "0012_analyst"
ANALYST_TABLES = ("beats", "briefs", "brief_sources")
ANALYST_ENUM_TYPES = ("beat_research_state", "brief_kind")
BRIEF_NUMBER_INDEX = "uq_briefs_beat_id_number"
BRIEF_PUBLISHED_ON_INDEX = "ix_briefs_beat_id_published_on"


def test_analyst_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    database_url = isolated_database

    run_alembic(database_url, ANALYST_HEAD, downgrade=True)
    at_head = asyncio.run(_tables(database_url))
    assert set(ANALYST_TABLES) <= at_head

    username = asyncio.run(_seed_phase_1_row(database_url))

    run_alembic(database_url, CARD_MANAGEMENT_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_tables(database_url))
    assert set(ANALYST_TABLES) & after_downgrade == set()
    # Everything before Phase 6 survives the reversal, rows included.
    assert set(PHASE_1_TABLES) <= after_downgrade
    assert set(PHASE_2_TABLES) <= after_downgrade
    assert FLAGS_TABLE in after_downgrade
    assert CHANGES_TABLE in after_downgrade
    assert set(FLASHCARDS_TABLES) <= after_downgrade
    assert asyncio.run(_count(database_url, "users")) == 1
    # The two Phase 6 enum types go with the step — no orphan type left
    # behind to collide with a re-upgrade. This is the property this test
    # exists for.
    assert set(ANALYST_ENUM_TYPES) & asyncio.run(_enum_types(database_url)) == set()
    # ``level`` (reused, not redeclared, D13) survives the reversal — it is
    # migration 0001's type, never touched by this step either way.
    assert "level" in asyncio.run(_enum_types(database_url))

    run_alembic(database_url, ANALYST_HEAD)

    reapplied = asyncio.run(_tables(database_url))
    assert set(ANALYST_TABLES) <= reapplied
    assert set(PHASE_1_TABLES) <= reapplied
    assert asyncio.run(_count(database_url, "users")) == 1
    assert username == "migration-user"
    # The tables come back empty — a migration reapply is schema-only.
    for table in ANALYST_TABLES:
        assert asyncio.run(_count(database_url, table)) == 0
    assert set(ANALYST_ENUM_TYPES) <= asyncio.run(_enum_types(database_url))


def test_analyst_migration_creates_the_documented_columns(
    isolated_database: str,
) -> None:
    database_url = isolated_database
    run_alembic(database_url, ANALYST_HEAD, downgrade=True)

    assert asyncio.run(_columns(database_url, "beats")) == {
        "id",
        "user_id",
        "topic",
        "guidance",
        "level",
        "anchor_weekday",
        "research_state",
        "research_started_at",
        "research_error",
        "refusal_message",
        "model_research",
        "model_brief",
        "created_at",
        "updated_at",
    }
    assert asyncio.run(_columns(database_url, "briefs")) == {
        "id",
        "beat_id",
        "kind",
        "number",
        "published_at",
        "published_on",
        "title",
        "body_markdown",
        "skip_line",
        "claims",
        "read_at",
        "sources_seen_at",
        "created_at",
        "updated_at",
    }
    assert asyncio.run(_columns(database_url, "brief_sources")) == {
        "id",
        "brief_id",
        "position",
        "url",
        "publisher",
        "title",
        "published_on",
        "created_at",
        "updated_at",
    }


def test_analyst_migration_creates_the_partial_unique_index_on_briefs(
    isolated_database: str,
) -> None:
    """D2's storage device: sparse over published Briefs only."""
    database_url = isolated_database
    run_alembic(database_url, ANALYST_HEAD, downgrade=True)

    indexes = asyncio.run(_indexes(database_url, "briefs"))
    assert BRIEF_NUMBER_INDEX in indexes
    assert "UNIQUE" in indexes[BRIEF_NUMBER_INDEX]
    assert "number IS NOT NULL" in indexes[BRIEF_NUMBER_INDEX]
    assert BRIEF_PUBLISHED_ON_INDEX in indexes
    assert "DESC" in indexes[BRIEF_PUBLISHED_ON_INDEX]


def test_earlier_tables_are_unchanged_by_the_analyst_migration(
    isolated_database: str,
) -> None:
    """The step adds three tables; it alters no existing one (TDD §4)."""
    database_url = isolated_database
    tracked = (
        *PHASE_1_TABLES,
        *PHASE_2_TABLES,
        FLAGS_TABLE,
        CHANGES_TABLE,
        "lessons",
        "paths",
        *FLASHCARDS_TABLES,
    )

    run_alembic(database_url, ANALYST_HEAD, downgrade=True)
    before = {table: asyncio.run(_columns(database_url, table)) for table in tracked}
    run_alembic(database_url, CARD_MANAGEMENT_HEAD, downgrade=True)
    after = {table: asyncio.run(_columns(database_url, table)) for table in tracked}

    assert _without_later_columns(before) == after


# --------------------------------------------------------------------------- #
# Code-review FIX 2 on AL-521 (epic #163's correctness review): the daily
# research cap's own counter (migration 0013) — one table, additive on top of
# the analyst branch. Second-pass code-review FIX D: this step shipped with
# NEITHER of the two standard tests every other migration in this file has
# (downgrade/reapply, documented columns) — its `downgrade()` was exercised
# only transitively. Same shape as every other additive step above.
# --------------------------------------------------------------------------- #

BEAT_RESEARCH_RUNS_HEAD = "0013_beat_research_runs"
BEAT_RESEARCH_RUNS_TABLE = "beat_research_runs"
BEAT_RESEARCH_RUNS_USER_STARTED_AT_INDEX = "ix_beat_research_runs_user_id_started_at"
BEAT_RESEARCH_RUNS_BEAT_ID_INDEX = "ix_beat_research_runs_beat_id"


def test_beat_research_runs_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    database_url = isolated_database

    run_alembic(database_url, BEAT_RESEARCH_RUNS_HEAD, downgrade=True)
    at_head = asyncio.run(_tables(database_url))
    assert BEAT_RESEARCH_RUNS_TABLE in at_head

    username = asyncio.run(_seed_phase_1_row(database_url))

    run_alembic(database_url, ANALYST_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_tables(database_url))
    assert BEAT_RESEARCH_RUNS_TABLE not in after_downgrade
    # Everything through the analyst branch survives the reversal, rows
    # included — this step is purely additive on top of it.
    assert set(ANALYST_TABLES) <= after_downgrade
    assert set(PHASE_1_TABLES) <= after_downgrade
    assert set(PHASE_2_TABLES) <= after_downgrade
    assert set(FLASHCARDS_TABLES) <= after_downgrade
    assert asyncio.run(_count(database_url, "users")) == 1

    run_alembic(database_url, BEAT_RESEARCH_RUNS_HEAD)

    reapplied = asyncio.run(_tables(database_url))
    assert BEAT_RESEARCH_RUNS_TABLE in reapplied
    assert set(ANALYST_TABLES) <= reapplied
    assert asyncio.run(_count(database_url, "users")) == 1
    assert username == "migration-user"
    # The table comes back empty — a migration reapply is schema-only.
    assert asyncio.run(_count(database_url, BEAT_RESEARCH_RUNS_TABLE)) == 0


def test_beat_research_runs_migration_creates_the_documented_columns(
    isolated_database: str,
) -> None:
    database_url = isolated_database
    run_alembic(database_url, BEAT_RESEARCH_RUNS_HEAD, downgrade=True)

    assert asyncio.run(_columns(database_url, BEAT_RESEARCH_RUNS_TABLE)) == {
        "id",
        "beat_id",
        "user_id",
        "started_at",
        "created_at",
        "updated_at",
    }

    indexes = asyncio.run(_indexes(database_url, BEAT_RESEARCH_RUNS_TABLE))
    assert BEAT_RESEARCH_RUNS_USER_STARTED_AT_INDEX in indexes
    assert "user_id" in indexes[BEAT_RESEARCH_RUNS_USER_STARTED_AT_INDEX]
    assert "started_at" in indexes[BEAT_RESEARCH_RUNS_USER_STARTED_AT_INDEX]
    assert BEAT_RESEARCH_RUNS_BEAT_ID_INDEX in indexes
    assert "beat_id" in indexes[BEAT_RESEARCH_RUNS_BEAT_ID_INDEX]


def test_earlier_tables_are_unchanged_by_the_beat_research_runs_migration(
    isolated_database: str,
) -> None:
    """The step adds one table; it alters no existing one."""
    database_url = isolated_database
    tracked = (
        *PHASE_1_TABLES,
        *PHASE_2_TABLES,
        FLAGS_TABLE,
        CHANGES_TABLE,
        "lessons",
        "paths",
        *FLASHCARDS_TABLES,
        *ANALYST_TABLES,
    )

    run_alembic(database_url, BEAT_RESEARCH_RUNS_HEAD, downgrade=True)
    before = {table: asyncio.run(_columns(database_url, table)) for table in tracked}
    run_alembic(database_url, ANALYST_HEAD, downgrade=True)
    after = {table: asyncio.run(_columns(database_url, table)) for table in tracked}

    assert _without_later_columns(before) == after


# --------------------------------------------------------------------------- #
# Learner Settings' step (CONTEXT.md: Settings / Auto-draft): one table,
# ``user_settings`` — one row per learner, created on their first change.
# --------------------------------------------------------------------------- #

SETTINGS_HEAD = "0014_user_settings"
SETTINGS_TABLE = "user_settings"


async def _seed_settings_row(database_url: str) -> None:
    """Insert a settings row for the seeded learner, with a non-default value."""
    connection = await connect(database_url)
    try:
        await connection.execute(
            "INSERT INTO user_settings (user_id, auto_draft_flashcards) "
            "SELECT id, false FROM users WHERE username = 'migration-user'"
        )
    finally:
        await connection.close()


async def _column_default(database_url: str, table: str, column: str) -> str | None:
    connection = await connect(database_url)
    try:
        return await connection.fetchval(
            "SELECT column_default FROM information_schema.columns "
            "WHERE table_name = $1 AND column_name = $2",
            table,
            column,
        )
    finally:
        await connection.close()


def test_user_settings_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    database_url = isolated_database

    run_alembic(database_url, SETTINGS_HEAD, downgrade=True)
    at_head = asyncio.run(_tables(database_url))
    assert SETTINGS_TABLE in at_head

    username = asyncio.run(_seed_phase_1_row(database_url))
    asyncio.run(_seed_settings_row(database_url))
    assert asyncio.run(_count(database_url, SETTINGS_TABLE)) == 1

    run_alembic(database_url, BEAT_RESEARCH_RUNS_HEAD, downgrade=True)

    after_downgrade = asyncio.run(_tables(database_url))
    assert SETTINGS_TABLE not in after_downgrade
    # Everything through the analyst branch survives the reversal, rows
    # included — this step is purely additive on top of it.
    assert BEAT_RESEARCH_RUNS_TABLE in after_downgrade
    assert set(ANALYST_TABLES) <= after_downgrade
    assert set(PHASE_1_TABLES) <= after_downgrade
    assert set(PHASE_2_TABLES) <= after_downgrade
    assert set(FLASHCARDS_TABLES) <= after_downgrade
    assert asyncio.run(_count(database_url, "users")) == 1

    run_alembic(database_url, SETTINGS_HEAD)

    reapplied = asyncio.run(_tables(database_url))
    assert SETTINGS_TABLE in reapplied
    assert asyncio.run(_count(database_url, "users")) == 1
    assert username == "migration-user"
    # The table comes back empty — a migration reapply is schema-only, and a
    # learner with no row is simply back on the defaults.
    assert asyncio.run(_count(database_url, SETTINGS_TABLE)) == 0


def test_user_settings_migration_creates_the_documented_columns(
    isolated_database: str,
) -> None:
    database_url = isolated_database
    run_alembic(database_url, SETTINGS_HEAD, downgrade=True)

    assert asyncio.run(_columns(database_url, SETTINGS_TABLE)) == {
        "user_id",
        "auto_draft_flashcards",
        "updated_at",
    }
    # The server default *is* the code default (``services/user_settings.py``):
    # a row created by a first change to some other setting must not flip this
    # one off.
    assert (
        asyncio.run(
            _column_default(database_url, SETTINGS_TABLE, "auto_draft_flashcards")
        )
        == "true"
    )


def test_earlier_tables_are_unchanged_by_the_user_settings_migration(
    isolated_database: str,
) -> None:
    """The step adds one table; it alters no existing one."""
    database_url = isolated_database
    tracked = (
        *PHASE_1_TABLES,
        *PHASE_2_TABLES,
        FLAGS_TABLE,
        CHANGES_TABLE,
        *FLASHCARDS_TABLES,
        *ANALYST_TABLES,
        BEAT_RESEARCH_RUNS_TABLE,
    )

    run_alembic(database_url, SETTINGS_HEAD, downgrade=True)
    before = {table: asyncio.run(_columns(database_url, table)) for table in tracked}
    run_alembic(database_url, BEAT_RESEARCH_RUNS_HEAD, downgrade=True)
    after = {table: asyncio.run(_columns(database_url, table)) for table in tracked}

    assert _without_later_columns(before) == after


# --------------------------------------------------------------------------- #
# Teaching style (migration 0015): one nullable column on ``paths``
# --------------------------------------------------------------------------- #

TEACHING_STYLE_HEAD = "0015_path_teaching_style"


async def _set_teaching_style(database_url: str, path_id: str, value: str) -> None:
    connection = await connect(database_url)
    try:
        await connection.execute(
            "UPDATE paths SET teaching_style = $2 WHERE id = $1::uuid",
            path_id,
            value,
        )
    finally:
        await connection.close()


async def _teaching_style(database_url: str, path_id: str) -> str | None:
    connection = await connect(database_url)
    try:
        return await connection.fetchval(
            "SELECT teaching_style FROM paths WHERE id = $1::uuid", path_id
        )
    finally:
        await connection.close()


def test_the_teaching_style_step_only_adds_one_column(
    isolated_database: str,
) -> None:
    """At ``0014`` the column is absent; at ``0015`` it exists. Nothing else moves."""
    database_url = isolated_database
    tracked = (
        *PHASE_1_TABLES,
        *PHASE_2_TABLES,
        FLAGS_TABLE,
        CHANGES_TABLE,
        *FLASHCARDS_TABLES,
        *ANALYST_TABLES,
        BEAT_RESEARCH_RUNS_TABLE,
        SETTINGS_TABLE,
    )

    run_alembic(database_url, TEACHING_STYLE_HEAD, downgrade=True)
    before = {table: asyncio.run(_columns(database_url, table)) for table in tracked}
    assert "teaching_style" in before["paths"]

    run_alembic(database_url, SETTINGS_HEAD, downgrade=True)
    after = {table: asyncio.run(_columns(database_url, table)) for table in tracked}

    expected = dict(before)
    expected["paths"] = before["paths"] - {"teaching_style"}
    assert after == expected

    run_alembic(database_url, TEACHING_STYLE_HEAD)
    assert asyncio.run(_columns(database_url, "paths")) == before["paths"]


def test_the_teaching_style_step_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """The path row survives a round trip; the column comes back ``NULL``."""
    database_url = isolated_database
    path_id = asyncio.run(_seed_path_row(database_url))
    asyncio.run(_set_teaching_style(database_url, path_id, "More examples."))

    run_alembic(database_url, SETTINGS_HEAD, downgrade=True)
    run_alembic(database_url, TEACHING_STYLE_HEAD)

    assert asyncio.run(_teaching_style(database_url, path_id)) is None
    assert asyncio.run(_title_and_guidance(database_url, path_id)) == (None, None)


# --------------------------------------------------------------------------- #
# Flashcard removal (migration 0016): destructive feature-data retirement.
# --------------------------------------------------------------------------- #

REMOVAL_HEAD = "0016_remove_flashcards"


async def _seed_flashcard_removal_predecessor(database_url: str) -> None:
    connection = await connect(database_url)
    try:
        await connection.execute(
            """
            WITH u AS (
                INSERT INTO users (id, issuer, subject, username, display_name)
                VALUES (gen_random_uuid(), 'iss', 'remove-sub', 'removal-user', 'R')
                RETURNING id
            ), p AS (
                INSERT INTO paths (id, user_id, topic, level, status, teaching_style)
                SELECT gen_random_uuid(), id, 'Retained path',
                       'some_experience', 'ready', 'More examples.'
                FROM u RETURNING id, user_id
            ), un AS (
                INSERT INTO units (id, path_id, position, title, summary)
                SELECT gen_random_uuid(), id, 1, 'Unit', 'Summary' FROM p
                RETURNING id, path_id
            ), l AS (
                INSERT INTO lessons (
                    id, unit_id, path_id, position_in_path, position_in_unit,
                    title, generation_state, completed_at
                )
                SELECT gen_random_uuid(), id, path_id, 1, 1, 'Lesson',
                       'generated', now()
                FROM un RETURNING id, path_id
            ), q AS (
                INSERT INTO quick_checks (
                    id, lesson_id, stem, options, correct_index, explanation
                )
                SELECT gen_random_uuid(), id, 'Check?', '["yes", "no"]'::jsonb, 0, 'Yes'
                FROM l RETURNING id
            ), a AS (
                INSERT INTO attempts (
                    id, quick_check_id, user_id, selected_index, is_correct
                )
                SELECT gen_random_uuid(), q.id, u.id, 0, true FROM q, u RETURNING id
            ), c AS (
                INSERT INTO flashcards (
                    id, user_id, front, back, kept_at, rung, due_on,
                    source_lesson_id, source_path_id, source_lesson_title,
                    source_path_title, source_generated_at
                )
                SELECT gen_random_uuid(), u.id, 'Front', 'Back', now(), 1, current_date,
                       l.id, l.path_id, 'Lesson', 'Retained path', now()
                FROM u, l RETURNING id, user_id
            ), r AS (
                INSERT INTO flashcard_reviews (
                    id, card_id, user_id, grade, reviewed_at, local_day,
                    rung_before, rung_after, due_on_before, due_on_after
                )
                SELECT gen_random_uuid(), id, user_id, 'got_it', now(), current_date,
                       0, 1, current_date, current_date + 1
                FROM c RETURNING id
            ), d AS (
                INSERT INTO flashcard_draft_runs (lesson_id, state, started_at)
                SELECT id, 'generated', now() FROM l RETURNING lesson_id
            ), s AS (
                INSERT INTO user_settings (user_id, auto_draft_flashcards)
                SELECT id, false FROM u RETURNING user_id
            ), o AS (
                INSERT INTO user_feature_overrides (user_id, flag_key, enabled)
                SELECT id, 'flashcards', true FROM u
                UNION ALL SELECT id, 'tutor', false FROM u RETURNING user_id
            )
            INSERT INTO beats (
                id, user_id, topic, level, anchor_weekday, research_state
            )
            SELECT gen_random_uuid(), id, 'Retained beat', 'some_experience', 0, 'idle'
            FROM u
            """
        )
    finally:
        await connection.close()


async def _override_keys(database_url: str) -> set[str]:
    connection = await connect(database_url)
    try:
        rows = await connection.fetch("SELECT flag_key FROM user_feature_overrides")
    finally:
        await connection.close()
    return {row["flag_key"] for row in rows}


async def _retained_removal_rows(database_url: str) -> dict[str, list[str]]:
    """Compare values as well as counts: a reset must not pass as preservation."""
    connection = await connect(database_url)
    try:
        result = {}
        for table in (
            "users",
            "paths",
            "units",
            "lessons",
            "quick_checks",
            "attempts",
            "beats",
        ):
            result[table] = await connection.fetchval(
                f"SELECT array_agg(row_to_json(t)::text ORDER BY id) FROM {table} t"
            )
        result["overrides"] = await connection.fetchval(
            "SELECT array_agg(row_to_json(t)::text ORDER BY user_id, flag_key) "
            "FROM user_feature_overrides t WHERE flag_key <> 'flashcards'"
        )
        return result
    finally:
        await connection.close()


def test_removal_migration_deletes_only_retired_data_and_schema(
    isolated_database: str,
) -> None:
    database_url = isolated_database
    run_alembic(database_url, TEACHING_STYLE_HEAD, downgrade=True)
    asyncio.run(_seed_flashcard_removal_predecessor(database_url))
    before = asyncio.run(_retained_removal_rows(database_url))
    assert all(len(rows) == 1 for rows in before.values())

    run_alembic(database_url, REMOVAL_HEAD)

    tables = asyncio.run(_tables(database_url))
    assert not (set(FLASHCARDS_TABLES) | {SETTINGS_TABLE}) & tables
    assert not set(FLASHCARDS_ENUM_TYPES) & asyncio.run(_enum_types(database_url))
    for table in ("users", "paths", "lessons", "attempts", "beats"):
        assert asyncio.run(_count(database_url, table)) == 1
    assert asyncio.run(_override_keys(database_url)) == {"tutor"}
    assert asyncio.run(_retained_removal_rows(database_url)) == before

    run_alembic(database_url, TEACHING_STYLE_HEAD, downgrade=True)
    for table in (*FLASHCARDS_TABLES, SETTINGS_TABLE):
        assert asyncio.run(_count(database_url, table)) == 0
    assert asyncio.run(_retained_removal_rows(database_url)) == before
    assert asyncio.run(_override_keys(database_url)) == {"tutor"}


def test_removal_migration_fresh_head_and_schema_only_round_trip(
    isolated_database: str,
) -> None:
    database_url = isolated_database
    assert not (set(FLASHCARDS_TABLES) | {SETTINGS_TABLE}) & asyncio.run(
        _tables(database_url)
    )

    run_alembic(database_url, TEACHING_STYLE_HEAD, downgrade=True)

    assert set(FLASHCARDS_TABLES) | {SETTINGS_TABLE} <= asyncio.run(
        _tables(database_url)
    )
    assert set(FLASHCARDS_ENUM_TYPES) <= asyncio.run(_enum_types(database_url))
    assert {"deleted_at", "edited_at"} <= asyncio.run(
        _columns(database_url, "flashcards")
    )
    indexes = asyncio.run(_indexes(database_url, "flashcards"))
    assert {DUE_ON_INDEX, KEPT_AT_INDEX} <= indexes.keys()

    run_alembic(database_url, REMOVAL_HEAD)

    assert not (set(FLASHCARDS_TABLES) | {SETTINGS_TABLE}) & asyncio.run(
        _tables(database_url)
    )


def test_time_zone_migration_nullable_and_reversible(isolated_database: str) -> None:
    database_url = isolated_database
    at_head = asyncio.run(_columns(database_url, "users"))
    for column in ("time_zone", "time_zone_seen_at"):
        assert column in at_head
        assert asyncio.run(_is_nullable(database_url, "users", column))
    run_alembic(database_url, REMOVAL_HEAD, downgrade=True)
    assert asyncio.run(_columns(database_url, "users")) == at_head - {
        "time_zone",
        "time_zone_seen_at",
        "about_you",
        *PUBLIC_PROFILE_COLUMNS["users"],
    }
    run_alembic(database_url, "0017_user_time_zone")
    assert asyncio.run(_columns(database_url, "users")) == at_head - {
        "about_you",
        *PUBLIC_PROFILE_COLUMNS["users"],
    }


async def _retained_conversation_rows(database_url: str) -> dict[str, list[str]]:
    """Snapshot shaping history and Changes, including ids and payloads."""
    connection = await connect(database_url)
    try:
        return {
            "conversations": [
                row["value"]
                for row in await connection.fetch(
                    "SELECT (to_jsonb(c) - 'lesson_id')::text AS value "
                    "FROM conversations c WHERE kind = 'shaping' ORDER BY id"
                )
            ],
            "messages": [
                row["value"]
                for row in await connection.fetch(
                    "SELECT to_jsonb(m)::text AS value FROM messages m "
                    "JOIN conversations c ON c.id = m.conversation_id "
                    "WHERE c.kind = 'shaping' ORDER BY m.id"
                )
            ],
            "changes": [
                row["value"]
                for row in await connection.fetch(
                    "SELECT to_jsonb(c)::text AS value FROM path_changes c ORDER BY id"
                )
            ],
        }
    finally:
        await connection.close()


def test_lesson_conversation_migration_discards_old_tutor_history_only(
    isolated_database: str,
) -> None:
    database_url = isolated_database
    run_alembic(database_url, "0020_reminder_scan_progress", downgrade=True)
    asyncio.run(_seed_both_threads(database_url))
    path_id, message_id = asyncio.run(_seed_proposal_message(database_url))
    asyncio.run(
        _insert_change(
            database_url, path_id=path_id, message_id=message_id, status="applied"
        )
    )
    before = asyncio.run(_retained_conversation_rows(database_url))
    assert {key: len(rows) for key, rows in before.items()} == {
        "conversations": 2,
        "messages": 2,
        "changes": 1,
    }
    assert asyncio.run(_count(database_url, "messages")) == 3

    run_alembic(database_url, "0021_lesson_conversations")

    assert asyncio.run(_conversation_kinds(database_url)) == ["shaping", "shaping"]
    assert asyncio.run(_count(database_url, "messages")) == 2
    assert asyncio.run(_retained_conversation_rows(database_url)) == before
    assert "lesson_id" in asyncio.run(_columns(database_url, "conversations"))

    run_alembic(database_url, "0020_reminder_scan_progress", downgrade=True)
    assert "lesson_id" not in asyncio.run(_columns(database_url, "conversations"))
    assert asyncio.run(_retained_conversation_rows(database_url)) == before
    run_alembic(database_url, "0021_lesson_conversations")
    assert asyncio.run(_retained_conversation_rows(database_url)) == before


def test_web_search_migration_backfills_false_and_roundtrips(
    isolated_database: str,
) -> None:
    database_url = isolated_database
    run_alembic(database_url, "0021_lesson_conversations", downgrade=True)
    before = asyncio.run(_columns(database_url, "paths"))
    path_id = asyncio.run(_seed_path_row(database_url))
    run_alembic(database_url, "0022_path_web_search")
    assert asyncio.run(_columns(database_url, "paths")) == before | {
        "search_outline",
        "search_lessons",
    }

    async def check_defaults() -> None:
        connection = await connect(database_url)
        try:
            row = await connection.fetchrow(
                "SELECT search_outline, search_lessons FROM paths WHERE id = $1::uuid",
                path_id,
            )
            assert row is not None
            assert tuple(row) == (False, False)
            columns = await connection.fetch(
                "SELECT is_nullable, column_default FROM information_schema.columns "
                "WHERE table_name = 'paths' AND column_name IN "
                "('search_outline', 'search_lessons')"
            )
            assert len(columns) == 2
            assert all(tuple(column) == ("NO", "false") for column in columns)
            with pytest.raises(asyncpg.NotNullViolationError):
                await connection.execute("UPDATE paths SET search_lessons = NULL")
        finally:
            await connection.close()

    asyncio.run(check_defaults())
    run_alembic(database_url, "0021_lesson_conversations", downgrade=True)
    assert asyncio.run(_columns(database_url, "paths")) == before
    run_alembic(database_url, "0022_path_web_search")
    asyncio.run(check_defaults())


def test_learner_profile_migration_is_reversible(isolated_database: str) -> None:
    database_url = isolated_database
    assert "learning_summaries" in asyncio.run(_tables(database_url))
    assert asyncio.run(_is_nullable(database_url, "users", "about_you"))
    run_alembic(database_url, "0022_path_web_search", downgrade=True)
    assert "learning_summaries" not in asyncio.run(_tables(database_url))
    assert "about_you" not in asyncio.run(_columns(database_url, "users"))
    run_alembic(database_url, "head")
    assert "learning_summaries" in asyncio.run(_tables(database_url))


# Tables added after 0030, which every downgrade below 0030 removes too.
# 0031_starting_points, 0032_user_model_keys, 0035_access_requests and
# 0034_bug_reports and 0036_user_search_keys add one table each.
MODEL_KEYS_TABLE = "user_model_keys"
ACCESS_REQUESTS_TABLE = "access_requests"
BUG_REPORTS_TABLE = "bug_reports"
SEARCH_KEYS_TABLE = "user_search_keys"
LATER_TABLES = {
    "starting_points",
    MODEL_KEYS_TABLE,
    ACCESS_REQUESTS_TABLE,
    BUG_REPORTS_TABLE,
    SEARCH_KEYS_TABLE,
}


def _without_flags(tables: set[str]) -> set[str]:
    """Tables minus the flag-override table, which 0033 drops and every
    downgrade below it recreates (empty)."""
    return tables - {FLAGS_TABLE}


def test_lesson_visuals_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0024 adds ``lesson_visuals`` (and its enum) and nothing else."""
    database_url = isolated_database
    at_head = asyncio.run(_tables(database_url))
    assert "lesson_visuals" in at_head
    run_alembic(database_url, "0023_learner_profile", downgrade=True)
    # ``reasonings`` is 0027's, ``api_keys`` 0028's, ``oauth_codes`` 0029's and
    # the Material tables
    # are 0026's, so all of them are gone below 0024 too.
    assert _without_flags(asyncio.run(_tables(database_url))) == (
        at_head
        - {"lesson_visuals", "reasonings", "api_keys", "oauth_codes"}
        - LATER_TABLES
        - MATERIAL_TABLES
    )
    assert "lesson_visual_kind" not in asyncio.run(_enum_types(database_url))
    run_alembic(database_url, "0024_lesson_visuals")
    assert _without_flags(asyncio.run(_tables(database_url))) == (
        at_head
        - {"reasonings", "api_keys", "oauth_codes"}
        - MATERIAL_TABLES
        - LATER_TABLES
    )
    assert "lesson_visual_kind" in asyncio.run(_enum_types(database_url))


def test_public_profiles_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0025 adds exactly its columns and removes exactly them on the way down."""
    database_url = isolated_database
    at_head = {
        table: asyncio.run(_columns(database_url, table))
        for table in PUBLIC_PROFILE_COLUMNS
    }
    for table, columns in PUBLIC_PROFILE_COLUMNS.items():
        assert columns <= at_head[table]

    run_alembic(database_url, "0024_lesson_visuals", downgrade=True)
    for table, columns in PUBLIC_PROFILE_COLUMNS.items():
        assert asyncio.run(_columns(database_url, table)) == (
            at_head[table] - columns - MATERIAL_COLUMNS.get(table, set())
        )

    run_alembic(database_url, "head")
    for table in PUBLIC_PROFILE_COLUMNS:
        assert asyncio.run(_columns(database_url, table)) == at_head[table]


def test_linked_material_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0026 adds its two tables and two columns, and removes exactly them."""
    database_url = isolated_database
    tables = asyncio.run(_tables(database_url))
    columns = {t: asyncio.run(_columns(database_url, t)) for t in MATERIAL_COLUMNS}
    assert tables >= MATERIAL_TABLES

    run_alembic(database_url, "0025_public_profiles", downgrade=True)
    # 0027, 0028 and 0029 sit above, so their tables go too.
    assert _without_flags(asyncio.run(_tables(database_url))) == (
        tables
        - MATERIAL_TABLES
        - {"reasonings", "api_keys", "oauth_codes"}
        - LATER_TABLES
    )
    for table, added in MATERIAL_COLUMNS.items():
        assert asyncio.run(_columns(database_url, table)) == (
            columns[table] - added - PAPER_COLUMNS.get(table, set())
        )

    run_alembic(database_url, "head")
    assert _without_flags(asyncio.run(_tables(database_url))) == tables
    for table in MATERIAL_COLUMNS:
        assert asyncio.run(_columns(database_url, table)) == columns[table]


def test_quick_check_explanations_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0027 adds ``quick_checks.grading_key`` and ``reasonings``, nothing else."""
    database_url = isolated_database
    tables = asyncio.run(_tables(database_url))
    columns = asyncio.run(_columns(database_url, "quick_checks"))
    assert "reasonings" in tables
    assert "grading_key" in columns

    run_alembic(database_url, "0026_linked_material", downgrade=True)
    assert _without_flags(
        asyncio.run(_tables(database_url))
    ) == tables - LATER_TABLES - {
        "reasonings",
        "api_keys",
        "oauth_codes",
    }
    assert asyncio.run(_columns(database_url, "quick_checks")) == columns - {
        "grading_key"
    }

    run_alembic(database_url, "head")
    assert _without_flags(asyncio.run(_tables(database_url))) == tables
    assert asyncio.run(_columns(database_url, "quick_checks")) == columns


def test_api_keys_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0028 adds ``api_keys`` and nothing else (0029's table goes with it)."""
    database_url = isolated_database
    tables = asyncio.run(_tables(database_url))
    assert "api_keys" in tables

    run_alembic(database_url, "0027_quick_check_explanations", downgrade=True)
    assert _without_flags(asyncio.run(_tables(database_url))) == (
        tables - {"api_keys", "oauth_codes"} - LATER_TABLES
    )

    run_alembic(database_url, "head")
    assert _without_flags(asyncio.run(_tables(database_url))) == tables


API_KEY_0028_COLUMNS = {
    "id",
    "user_id",
    "name",
    "digest",
    "revoked_at",
    "created_at",
    "updated_at",
}
API_KEY_CONNECTION_COLUMNS = {
    "client_id",
    "expires_at",
    "refresh_digest",
    "previous_refresh_digest",
    "refresh_expires_at",
}


def test_mcp_oauth_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0029 adds ``oauth_codes`` and the connection columns, nothing else."""
    database_url = isolated_database
    tables = asyncio.run(_tables(database_url))
    assert "oauth_codes" in tables
    assert asyncio.run(_columns(database_url, "api_keys")) == (
        API_KEY_0028_COLUMNS | API_KEY_CONNECTION_COLUMNS
    )

    run_alembic(database_url, "0028_api_keys", downgrade=True)
    assert _without_flags(asyncio.run(_tables(database_url))) == (
        tables - {"oauth_codes"} - LATER_TABLES
    )
    assert asyncio.run(_columns(database_url, "api_keys")) == API_KEY_0028_COLUMNS

    run_alembic(database_url, "head")
    assert _without_flags(asyncio.run(_tables(database_url))) == tables
    assert asyncio.run(_columns(database_url, "api_keys")) == (
        API_KEY_0028_COLUMNS | API_KEY_CONNECTION_COLUMNS
    )


def test_paper_digests_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0030 adds ``materials.digest`` and ``lessons.material_concepts`` only."""
    database_url = isolated_database
    tables = asyncio.run(_tables(database_url))
    columns = {t: asyncio.run(_columns(database_url, t)) for t in PAPER_COLUMNS}
    for table, added in PAPER_COLUMNS.items():
        assert added <= columns[table]

    run_alembic(database_url, "0029_mcp_oauth", downgrade=True)
    assert _without_flags(asyncio.run(_tables(database_url))) == tables - LATER_TABLES
    for table, added in PAPER_COLUMNS.items():
        assert asyncio.run(_columns(database_url, table)) == columns[table] - added

    run_alembic(database_url, "head")
    for table in PAPER_COLUMNS:
        assert asyncio.run(_columns(database_url, table)) == columns[table]


def test_starting_points_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """The Starting points migration adds ``starting_points`` and nothing else."""
    database_url = isolated_database
    tables = asyncio.run(_tables(database_url))
    assert "starting_points" in tables

    run_alembic(database_url, "0030_paper_digests", downgrade=True)
    assert _without_flags(asyncio.run(_tables(database_url))) == tables - LATER_TABLES

    run_alembic(database_url, "head")
    assert _without_flags(asyncio.run(_tables(database_url))) == tables


def test_user_model_keys_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0032 adds ``user_model_keys`` and nothing else."""
    database_url = isolated_database
    tables = asyncio.run(_tables(database_url))
    assert MODEL_KEYS_TABLE in tables

    run_alembic(database_url, "0031_starting_points", downgrade=True)
    assert _without_flags(asyncio.run(_tables(database_url))) == tables - {
        MODEL_KEYS_TABLE,
        ACCESS_REQUESTS_TABLE,
        BUG_REPORTS_TABLE,
        SEARCH_KEYS_TABLE,
    }

    run_alembic(database_url, "head")
    assert asyncio.run(_tables(database_url)) == tables


def test_access_requests_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0035 adds ``access_requests`` and nothing else; accounts are untouched."""
    database_url = isolated_database
    tables = asyncio.run(_tables(database_url))
    users = asyncio.run(_columns(database_url, "users"))
    assert ACCESS_REQUESTS_TABLE in tables

    run_alembic(database_url, "0032_user_model_keys", downgrade=True)
    assert _without_flags(asyncio.run(_tables(database_url))) == tables - {
        ACCESS_REQUESTS_TABLE,
        BUG_REPORTS_TABLE,
        SEARCH_KEYS_TABLE,
    }
    assert asyncio.run(_columns(database_url, "users")) == users

    run_alembic(database_url, "head")
    assert asyncio.run(_tables(database_url)) == tables


def test_bug_reports_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0034 adds ``bug_reports`` and nothing else."""
    database_url = isolated_database
    tables = asyncio.run(_tables(database_url))
    assert BUG_REPORTS_TABLE in tables

    run_alembic(database_url, "0035_access_requests", downgrade=True)
    assert _without_flags(asyncio.run(_tables(database_url))) == tables - {
        BUG_REPORTS_TABLE,
        SEARCH_KEYS_TABLE,
    }

    run_alembic(database_url, "head")
    assert asyncio.run(_tables(database_url)) == tables


def test_drop_feature_flags_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0033 drops ``user_feature_overrides`` and nothing else."""
    database_url = isolated_database
    tables = asyncio.run(_tables(database_url))
    assert FLAGS_TABLE not in tables

    run_alembic(database_url, BEFORE_FLAG_DROP, downgrade=True)
    assert asyncio.run(_tables(database_url)) == (tables - {SEARCH_KEYS_TABLE}) | {
        FLAGS_TABLE
    }

    run_alembic(database_url, "head")
    assert asyncio.run(_tables(database_url)) == tables


def test_user_search_keys_migration_downgrades_and_reapplies_cleanly(
    isolated_database: str,
) -> None:
    """0036 adds ``user_search_keys`` and nothing else."""
    database_url = isolated_database
    tables = asyncio.run(_tables(database_url))
    assert SEARCH_KEYS_TABLE in tables

    run_alembic(database_url, "0033_drop_feature_flags", downgrade=True)
    assert asyncio.run(_tables(database_url)) == tables - {SEARCH_KEYS_TABLE}

    run_alembic(database_url, "head")
    assert asyncio.run(_tables(database_url)) == tables
