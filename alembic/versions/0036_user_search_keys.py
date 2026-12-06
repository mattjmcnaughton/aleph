"""Per-user search keys: each learner's own Exa key.

``user_search_keys`` holds at most one row per learner (docs/model-keys.md): the
Fernet ciphertext of the key under ``MODEL_KEY_ENCRYPTION_KEY`` and its last four
characters. Replaces the shared ``EXA_API_KEY``. Purely additive; the downgrade
drops the table and every saved Exa key with it.

Revision ID: 0036_user_search_keys
Revises: 0033_drop_feature_flags
Create Date: 2026-12-05
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "0036_user_search_keys"
down_revision: str | None = "0033_drop_feature_flags"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "user_search_keys",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("ciphertext", sa.Text(), nullable=False),
        sa.Column("hint", sa.String(4), nullable=False),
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
        sa.UniqueConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("user_search_keys")
