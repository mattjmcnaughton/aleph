"""Bug report ORM model (CONTEXT.md: *Bug report*), mirrored from accanto's TDD 21.

A note a listed learner files about Aleph itself. The note is the only free
text; ``context`` holds only the allowlisted diagnostics the API checks
(``dtos/bug_reports.py``): never page content.
"""

from __future__ import annotations

import uuid  # noqa: TC003 - SQLAlchemy resolves mapped annotations at runtime.
from datetime import (
    datetime,  # noqa: TC003 - SQLAlchemy resolves mapped annotations at runtime.
)
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from aleph.db import Base
from aleph.models.base import UUIDAuditMixin


class BugReport(Base, UUIDAuditMixin):
    __tablename__ = "bug_reports"
    __table_args__ = (
        CheckConstraint("kind IN ('bug', 'idea', 'fix')", name="ck_bug_reports_kind"),
        CheckConstraint(
            "status IN ('open', 'done', 'wont_do')", name="ck_bug_reports_status"
        ),
        CheckConstraint(
            "(status = 'open') = (resolved_at IS NULL)", name="ck_bug_reports_resolved"
        ),
        Index("ix_bug_reports_user_id_created_at", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(4), nullable=False)
    note: Mapped[str] = mapped_column(String(2000), nullable=False)
    # {screen, build, viewport, theme, user_agent, api, errors}
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(7), nullable=False, default="open", server_default="open"
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
