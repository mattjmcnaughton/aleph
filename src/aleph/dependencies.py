"""FastAPI dependencies shared by API routers (AL-020 auth gate).

Ported from habagou, trimmed of its workflow-event emission. ``get_current_user``
is the current-user dependency AL-021 (session/admin) and AL-050/051 (route
protection) consume to gate ``/api/v1/*`` endpoints.

Two credentials resolve to the same local account:

* **Bearer token** (native clients): when an ``Authorization`` header is
  present, it alone decides the request. A valid ``Bearer`` access token
  (``aleph/bearer.py``) resolves the account by ``(issuer, subject)`` through
  the cookie flow's own :class:`~aleph.services.auth.AuthService` mapping; a
  malformed or invalid one is ``401`` — never a fall back to the cookie, so a
  client cannot have a bad token silently papered over by an ambient cookie.
  The session is neither read nor written on this path.
* **Session cookie** (the web SPA): no ``Authorization`` header, the existing
  behaviour, unchanged.

Either way the request's ``client`` (TDD §12, D18) is bound for its product
events: ``home_screen`` for a standalone cookie request, otherwise ``web``;
for a bearer token the label its client id
maps to in ``OIDC_CLIENT_MAP``, else ``unknown``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated
from urllib.parse import urlsplit
from uuid import UUID

import structlog
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import (  # noqa: TC002 - FastAPI resolves annotations.
    AsyncSession,
)

from aleph import events
from aleph.bearer import (
    BearerAuthenticator,
    IdentityProviderUnavailable,
    InvalidBearerToken,
    get_bearer_authenticator,
)
from aleph.config import settings
from aleph.db import get_session
from aleph.models import (  # noqa: TC001 - FastAPI resolves annotations.
    User,
)
from aleph.services import api_keys
from aleph.services.auth import AccessNotGrantedError, AuthService
from aleph.services.time_zone import observe

if TYPE_CHECKING:
    from collections.abc import Mapping

logger = structlog.get_logger()

# RFC 6750 §3: a rejected bearer credential names the scheme and the error.
_INVALID_TOKEN_HEADERS = {"WWW-Authenticate": 'Bearer error="invalid_token"'}


async def get_current_user(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    authenticator: Annotated[
        BearerAuthenticator | None, Depends(get_bearer_authenticator)
    ],
) -> User:
    """Resolve the authenticated user or reject the request with ``401``."""
    user = await get_optional_current_user(request, session, authenticator)
    if user is not None:
        return user

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="authentication required",
    )


async def get_optional_current_user(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    authenticator: Annotated[
        BearerAuthenticator | None, Depends(get_bearer_authenticator)
    ],
) -> User | None:
    """Resolve the signed-in user, clearing a stale or malformed session.

    ``None`` means anonymous. A present ``Authorization`` header is never
    anonymous: it either authenticates or raises ``401``.
    """
    token = bearer_token(request)
    if token is not None:
        return await _resolve_bearer_user(request, session, authenticator, token)

    raw_user_id = request.session.get("user_id")
    if not raw_user_id:
        return None

    try:
        user_id = UUID(str(raw_user_id))
    except ValueError:
        request.session.clear()
        return None

    # ``session.get`` (identity-map lookup by PK) is habagou-shape: the cookie
    # carries only the local UUID, so a single primary-key load resolves the
    # user; a row that has since been deleted clears the stale cookie.
    user = await session.get(User, user_id)
    if user is None:
        request.session.clear()
        return None

    # Starlette persists only modified sessions. Touch the validated cookie
    # identity so authenticated activity renews its signature and Max-Age.
    request.session["user_id"] = str(user.id)
    _bind_user_to_request(
        request,
        user,
        client=(
            "home_screen"
            if request.headers.get("X-Aleph-Display-Mode") == "standalone"
            else events.CLIENT_WEB
        ),
    )
    await observe(session, user, request.headers.get("X-Aleph-Time-Zone"))
    return user


def bearer_token(request: Request) -> str | None:
    """The ``Authorization: Bearer`` token, ``None`` when no header is sent.

    Any ``Authorization`` header that is not exactly one well-formed ``Bearer
    <token>`` (another scheme, an empty token, repeated headers) is ``401``:
    the client clearly meant to authenticate with it, so it must not degrade
    to the cookie or to anonymous.
    """
    values = request.headers.getlist("authorization")
    if not values:
        return None
    if len(values) == 1:
        scheme, _, token = values[0].strip().partition(" ")
        token = token.strip()
        if scheme.lower() == "bearer" and token and " " not in token:
            return token
    logger.info("bearer_auth_rejected", reason="malformed authorization header")
    raise _invalid_token()


async def _resolve_bearer_user(
    request: Request,
    session: AsyncSession,
    authenticator: BearerAuthenticator | None,
    token: str,
) -> User:
    if api_keys.is_api_key(token):
        # Any live key on a call /mcp forwards; only a hand-made key directly
        # (services/api_keys).
        return await resolve_api_key_user(
            request, session, token, direct=not api_keys.forwarding.get()
        )
    if authenticator is None:
        logger.info("bearer_auth_rejected", reason="bearer auth not configured")
        raise _invalid_token()
    try:
        authenticated = await authenticator.authenticate(token)
    except InvalidBearerToken as exc:
        logger.info("bearer_auth_rejected", reason=str(exc))
        raise _invalid_token() from exc
    except IdentityProviderUnavailable as exc:
        logger.warning("bearer_auth_provider_unavailable", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="identity provider unavailable",
        ) from exc

    # Bound before the account is resolved, so a first request's
    # ``account_created`` is attributed to the client that caused it too.
    client = bearer_client(authenticated.client_id, settings.oidc_client_labels)
    events.request_client.set(client)
    # The cookie flow's own identity -> account mapping (provision on first
    # sight, refresh presentation claims), so a learner reaches the same
    # account from the web and from the app.
    try:
        user = await AuthService(session).resolve(authenticated.identity)
    except AccessNotGrantedError as exc:
        logger.info("bearer_auth_rejected", reason="access not granted")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has not been approved yet. Request access first.",
        ) from exc
    _bind_user_to_request(request, user, auth_method="bearer", client=client)
    await observe(session, user, request.headers.get("X-Aleph-Time-Zone"))
    return user


async def resolve_api_key_user(
    request: Request, session: AsyncSession, token: str, *, direct: bool = False
) -> User:
    """The account an API key belongs to, else ``401`` (a revoked key too).

    ``direct`` marks a request straight to ``/api/v1``, attributed to client
    ``api`` rather than ``mcp`` (see ``api_keys.authenticate``).
    """
    user = await api_keys.authenticate(session, token, direct=direct)
    if user is None:
        logger.info("bearer_auth_rejected", reason="unknown or revoked api key")
        raise _invalid_token()
    # Learner powers only (authz.is_admin), on this request's instance alone.
    user.acting_by_api_key = True
    _bind_user_to_request(
        request, user, auth_method="api_key", client="api" if direct else "mcp"
    )
    await observe(session, user, request.headers.get("X-Aleph-Time-Zone"))
    return user


def _origin_of(url: str) -> str | None:
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


async def require_same_origin(request: Request) -> None:
    """Reject a cookie-authenticated write from another origin (TDD §4, SR 5).

    ``SameSite=Lax`` alone still lets a same-site page drive these writes, and
    these publish a learner's data, so they check ``Origin`` (``Referer`` when a
    browser omits it). A request with neither is rejected: every browser sends
    ``Origin`` on a cross-origin or non-GET ``fetch``. Bearer requests skip the
    check; they carry no ambient credential to forge. Accepted origins: the
    request's own, ``PUBLIC_BASE_URL`` and ``CSRF_TRUSTED_ORIGINS``.
    """
    if request.method in ("GET", "HEAD", "OPTIONS") or bearer_token(request):
        return
    claimed = request.headers.get("origin") or request.headers.get("referer")
    origin = _origin_of(claimed) if claimed else None
    own = _origin_of(str(request.base_url))
    if origin is not None and (
        origin == own or origin in settings.csrf_trusted_origin_set
    ):
        return
    logger.info("same_origin_rejected", origin=claimed)
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN, detail="cross-origin request"
    )


def bearer_client(client_id: str | None, labels: Mapping[str, str]) -> str:
    """The ``client`` label for a bearer token's client id (TDD §12, D18).

    An exact match in the configured map (``OIDC_CLIENT_MAP``), else
    ``unknown`` — never a guess from the id's shape.
    """
    if client_id and client_id in labels:
        return labels[client_id]
    return events.CLIENT_UNKNOWN


def _invalid_token() -> HTTPException:
    # One generic message for every failure: the client learns nothing about
    # which check rejected the token (the reason is logged server-side).
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="invalid bearer token",
        headers=_INVALID_TOKEN_HEADERS,
    )


def _bind_user_to_request(
    request: Request,
    user: User,
    *,
    client: str,
    auth_method: str = "session",
) -> None:
    user_id = str(user.id)
    request.state.current_user_id = user_id
    request.state.auth_method = auth_method
    # The request's product events (and the tasks it spawns) carry ``client``.
    events.request_client.set(client)
    structlog.contextvars.bind_contextvars(user_id=user_id, auth_method=auth_method)
