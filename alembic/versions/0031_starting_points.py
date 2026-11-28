"""Starting points: the "Check what you know" questions asked on New path.

docs/tdds/starting-point.md D3a. One row per check a learner starts:
``questions`` holds the questions with their keys and shuffled options,
``result`` the graded answers once submitted (null until then). Nothing else
references a row and nothing reads one after Build; the hourly tick deletes
rows two days old. Purely additive; the downgrade drops the table.

Revision ID: 0031_starting_points
Revises: 0030_paper_digests
Create Date: 2026-11-28
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0031_starting_points"
down_revision: str | None = "0030_paper_digests"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "starting_points",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("questions", postgresql.JSONB(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_starting_points_user_created",
        "starting_points",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_starting_points_user_created", table_name="starting_points")
    op.drop_table("starting_points")
