"""Access request ORM model (docs/access-requests.md)."""

from __future__ import annotations

from sqlalchemy import Text
from sqlalchemy.orm import Mapped, mapped_column

from aleph.db import Base
from aleph.models.base import UUIDAuditMixin


class AccessRequest(Base, UUIDAuditMixin):
    """An email a visitor left on the landing page to ask for an account.

    Not a User and not an approval: it admits no one. The operator reads the
    list (``python -m aleph.jobs.access_requests``) and approves an email by
    adding it to ``ALLOWED_EMAILS``. One row per lowercased address.
    """

    __tablename__ = "access_requests"

    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
