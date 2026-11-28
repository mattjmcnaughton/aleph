"""Per-user model keys: each learner's own or provisioned OpenRouter key.

``user_model_keys`` holds at most one row per learner (docs/model-keys.md): the
Fernet ciphertext of the key under ``MODEL_KEY_ENCRYPTION_KEY``, its last four
characters, and for a provisioned key its OpenRouter hash and spend limit.
Used only while a learner's ``model_keys`` flag is on. Purely additive; the
downgrade drops the table, so provisioned keys must then be deleted in
OpenRouter by hand.

Revision ID: 0032_user_model_keys
Revises: 0031_starting_points
Create Date: 2026-11-28
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "0032_user_model_keys"
down_revision: str | None = "0031_starting_points"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    op.create_table(
        "user_model_keys",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(12), nullable=False),
        sa.Column("ciphertext", sa.Text(), nullable=False),
        sa.Column("hint", sa.String(4), nullable=False),
        sa.Column("openrouter_hash", sa.String(128), nullable=True),
        sa.Column("limit_usd", sa.Numeric(10, 2), nullable=True),
        sa.Column("limit_reset", sa.String(10), nullable=True),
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
        sa.CheckConstraint(
            "(source = 'own' AND openrouter_hash IS NULL AND limit_usd IS NULL) OR "
            "(source = 'provisioned' AND openrouter_hash IS NOT NULL "
            "AND limit_usd >= 0)",
            name="ck_user_model_keys_source",
        ),
        sa.CheckConstraint(
            "limit_reset IS NULL OR limit_reset IN ('daily', 'weekly', 'monthly')",
            name="ck_user_model_keys_limit_reset",
        ),
    )


def downgrade() -> None:
    op.drop_table("user_model_keys")
