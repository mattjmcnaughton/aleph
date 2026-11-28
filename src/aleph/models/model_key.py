"""A learner's OpenRouter key (docs/model-keys.md; the ``model_keys`` flag)."""

from __future__ import annotations

import uuid  # noqa: TC003 - SQLAlchemy resolves mapped annotations at runtime.
from decimal import Decimal  # noqa: TC003 - SQLAlchemy resolves mapped annotations.

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from aleph.db import Base
from aleph.models.base import UUIDAuditMixin


class UserModelKey(Base, UUIDAuditMixin):
    """At most one OpenRouter key per learner, paying for their model calls.

    ``source`` is ``own`` (pasted in Settings) or ``provisioned`` (created by
    an admin through OpenRouter's management API, with ``openrouter_hash`` and
    a spend limit). ``ciphertext`` is Fernet under ``MODEL_KEY_ENCRYPTION_KEY``;
    only ``hint``, the last four characters, is kept in the clear.
    """

    __tablename__ = "user_model_keys"
    __table_args__ = (
        CheckConstraint(
            "(source = 'own' AND openrouter_hash IS NULL AND limit_usd IS NULL) OR "
            "(source = 'provisioned' AND openrouter_hash IS NOT NULL "
            "AND limit_usd >= 0)",
            name="ck_user_model_keys_source",
        ),
        CheckConstraint(
            "limit_reset IS NULL OR limit_reset IN ('daily', 'weekly', 'monthly')",
            name="ck_user_model_keys_limit_reset",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    source: Mapped[str] = mapped_column(String(12), nullable=False)
    ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    hint: Mapped[str] = mapped_column(String(4), nullable=False)
    openrouter_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    limit_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    limit_reset: Mapped[str | None] = mapped_column(String(10), nullable=True)
