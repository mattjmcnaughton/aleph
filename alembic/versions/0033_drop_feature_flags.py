"""Drop ``user_feature_overrides``: feature flags are gone.

Every feature is on for every learner, so per-user overrides have nothing left
to override. The downgrade recreates the empty table (``0004``'s shape); the
dropped rows are not restored.

Revision ID: 0033_drop_feature_flags
Revises: 0034_bug_reports
Create Date: 2026-11-28
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "0033_drop_feature_flags"
down_revision: str | None = "0034_bug_reports"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.drop_table("user_feature_overrides")


def downgrade() -> None:
    op.create_table(
        "user_feature_overrides",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("flag_key", sa.String(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "flag_key"),
    )
