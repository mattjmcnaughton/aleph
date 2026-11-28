"""Bug reports: notes a listed learner files about Aleph itself.

``bug_reports`` (mirrored from accanto's TDD 21) holds a short note, its kind
(bug, idea or fix), allowlisted diagnostic context and a status of open, done
or won't do. Who may file one is ``REPORT_BUG_EMAILS``, read at request time,
so nothing is stored on ``users``. Purely additive; the downgrade drops the
reports.

Revision ID: 0034_bug_reports
Revises: 0032_user_model_keys
Create Date: 2026-11-28
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "0034_bug_reports"
down_revision: str | None = "0032_user_model_keys"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "bug_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(4), nullable=False),
        sa.Column("note", sa.String(2000), nullable=False),
        sa.Column("context", JSONB(), nullable=False),
        sa.Column("status", sa.String(7), nullable=False, server_default="open"),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "kind IN ('bug', 'idea', 'fix')", name="ck_bug_reports_kind"
        ),
        sa.CheckConstraint(
            "status IN ('open', 'done', 'wont_do')", name="ck_bug_reports_status"
        ),
        sa.CheckConstraint(
            "(status = 'open') = (resolved_at IS NULL)",
            name="ck_bug_reports_resolved",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_bug_reports_user_id_created_at", "bug_reports", ["user_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_bug_reports_user_id_created_at", table_name="bug_reports")
    op.drop_table("bug_reports")
