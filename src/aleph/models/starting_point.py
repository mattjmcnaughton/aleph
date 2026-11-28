"""Starting point ORM model (docs/tdds/starting-point.md D3a)."""

from __future__ import annotations

import uuid  # noqa: TC003 - SQLAlchemy resolves mapped annotations at runtime.
from typing import Any

from sqlalchemy import ForeignKey, Index, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from aleph.db import Base
from aleph.models.base import UUIDAuditMixin


class StartingPoint(Base, UUIDAuditMixin):
    """One "Check what you know" a learner started on New path.

    ``questions`` is the agent's questions after option shuffling, keys
    included; the API never returns the keys before the answers. ``result`` is
    the graded answers and the derived result, written once (a guarded
    ``UPDATE``). No path references a row: the result reaches a path only
    through the form inputs the learner accepted, and is discarded at Build.
    """

    __tablename__ = "starting_points"
    __table_args__ = (
        Index("ix_starting_points_user_created", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    questions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
