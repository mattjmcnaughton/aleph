"""A learner's Exa key (docs/model-keys.md#search-keys)."""

from __future__ import annotations

import uuid  # noqa: TC003 - SQLAlchemy resolves mapped annotations at runtime.

from sqlalchemy import ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from aleph.db import Base
from aleph.models.base import UUIDAuditMixin


class UserSearchKey(Base, UUIDAuditMixin):
    """At most one Exa key per learner, paying for their web search.

    Only ever pasted by the learner in Settings. ``ciphertext`` is Fernet under
    ``MODEL_KEY_ENCRYPTION_KEY``; only ``hint``, the last four characters, is
    kept in the clear.
    """

    __tablename__ = "user_search_keys"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    hint: Mapped[str] = mapped_column(String(4), nullable=False)
