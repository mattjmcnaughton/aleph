"""Request access DTOs (``POST /api/v1/access-requests``)."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=320,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
]


class AccessRequestCreate(BaseModel):
    email: Email
    # Hidden from people; a bot that fills it in is answered but not stored.
    website: str = Field("", max_length=200)


class AccessRequestAccepted(BaseModel):
    requested: bool = True
