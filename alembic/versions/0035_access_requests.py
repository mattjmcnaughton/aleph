"""Access requests: emails left on the landing page (docs/access-requests.md).

``access_requests`` holds one row per lowercased email a signed-out visitor
asked with. It is not an account and admits no one. Purely additive: the
previous release never reads it. The downgrade drops the requests.

Revision ID: 0035_access_requests
Revises: 0032_user_model_keys
Create Date: 2026-11-28
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "0035_access_requests"
down_revision: str | None = "0032_user_model_keys"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "access_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )


def downgrade() -> None:
    op.drop_table("access_requests")
