"""FastAPI application factory."""

import uuid
from collections.abc import Mapping
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from aleph.auth import register_provider
from aleph.config import settings
from aleph.errors import error_response
from aleph.logging import configure_logging
from aleph.routers import auth, health, mcp, oauth
from aleph.routers.v1 import access_requests as v1_access_requests
from aleph.routers.v1 import account as v1_account
from aleph.routers.v1 import api_keys as v1_api_keys
from aleph.routers.v1 import beats as v1_beats
from aleph.routers.v1 import bug_reports as v1_bug_reports
from aleph.routers.v1 import feature_flags as v1_feature_flags
from aleph.routers.v1 import lessons as v1_lessons
from aleph.routers.v1 import model_keys as v1_model_keys
from aleph.routers.v1 import notifications as v1_notifications
from aleph.routers.v1 import path_drafts as v1_path_drafts
from aleph.routers.v1 import paths as v1_paths
from aleph.routers.v1 import progress as v1_progress
from aleph.routers.v1 import public as v1_public
from aleph.routers.v1 import shaping as v1_shaping
from aleph.routers.v1 import starting_points as v1_starting_points
from aleph.routers.v1 import tutor as v1_tutor
from aleph.services.generation import generation_orchestrator
from aleph.services.lifecycle import GenerationLifecycle
from aleph.telemetry import setup_telemetry
from aleph.web.serve import mount_frontend

DESCRIPTION = "Mobile-friendly AI tutor: name a topic, get a generated learning path"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler.

    Starts the generation lifecycle (AL-041, §5.4): it binds the module-level
    orchestrator's runtime seams (the task registry + the concurrency semaphore)
    and launches the in-process reconciler loop, then tears them down on
    shutdown — cancelling in-flight generation so its rows revert via stale
    recovery and stay re-claimable.
    """
    configure_logging()
    lifecycle = GenerationLifecycle(generation_orchestrator, config=settings)
    await lifecycle.start()
    app.state.generation_lifecycle = lifecycle
    try:
        yield
    finally:
        await lifecycle.stop()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    register_provider(settings)
    app = FastAPI(
        title="aleph",
        description=DESCRIPTION,
        version="0.1.0",
        lifespan=lifespan,
    )

    # First-party signed session cookie (TDD §7/D2): HttpOnly, SameSite=Lax,
    # holding only the local user UUID. ``https_only`` (Secure) is on in prod.
    # Cookie-authenticated requests renew it via get_optional_current_user.
    # P3 accepts a 90-day sliding signed bearer with no server-side revocation:
    # logout clears the browser's copy, not a leaked cookie. A leaked copy can
    # be replayed until expiry (and renewed through use) or secret rotation.
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret_key,
        max_age=settings.session_max_age_seconds,
        same_site="lax",
        https_only=settings.session_cookie_secure,
    )

    setup_telemetry(app)
    _install_cache_policy(app)
    _install_request_id(app)
    _install_error_handlers(app)

    app.include_router(health.router)
    app.include_router(auth.router)
    # Request access: the one write that needs no sign-in (docs/access-requests.md).
    app.include_router(v1_access_requests.router)
    app.include_router(v1_paths.router)
    app.include_router(v1_path_drafts.router)
    app.include_router(v1_starting_points.router)
    app.include_router(v1_lessons.router)
    app.include_router(v1_notifications.router)
    app.include_router(v1_account.router)
    app.include_router(v1_feature_flags.router)
    # Every route on this one is hidden behind the ``tutor`` feature flag
    # (404 when it resolves off), so mounting it is safe in production while
    # Phase 2 is still being built (epic #82, owner amendment 1).
    app.include_router(v1_tutor.router)
    # Likewise behind the ``shaping`` flag (epic #114, adopted convention 1) —
    # a separate key, so Phase 2B can ship dark and be killed without
    # disturbing the already-launched in-lesson tutor.
    app.include_router(v1_shaping.router)
    # Likewise behind the ``streaks`` flag (Phase 5 TDD D7) — its own key, so
    # this slice can ship dark and be killed without disturbing either
    # already-launched surface above.
    app.include_router(v1_progress.router)
    # Likewise behind the ``analyst`` flag (Phase 6 TDD D12) — its own key,
    # so this slice can ship dark (deploy, list, the rail, retry, and the
    # Brief routes all 404 by default) and be dogfooded by admins without
    # disturbing any already-launched surface above.
    app.include_router(v1_beats.router)
    # Public profiles: anonymous reads with no auth dependency at all. Every
    # read checks the ``public_profiles`` flag for the profile owner (TDD D9).
    app.include_router(v1_public.router)
    # The content MCP server, behind the ``mcp`` flag (docs/mcp.md).
    app.include_router(mcp.router)
    app.include_router(oauth.router)
    app.include_router(oauth.consent_router)
    app.include_router(v1_api_keys.router)
    # Behind the ``model_keys`` flag (docs/model-keys.md).
    app.include_router(v1_model_keys.router)
    # Report bug: 404 unless the learner is listed in ``REPORT_BUG_EMAILS``.
    app.include_router(v1_bug_reports.router)

    # Mount frontend static files (only serves if dist/ exists)
    mount_frontend(app)

    return app


PUBLIC_API_PREFIX = "/api/v1/public/"
CONSENT_PAGE = oauth.CONSENT_PAGE


def _install_cache_policy(app: FastAPI) -> None:
    """No shared cache stores account, session or public data (Constitution §1).

    Every ``/api/*`` and ``/auth/*`` response that has not set its own
    ``Cache-Control`` gets ``no-store`` (Public profiles TDD §4). Public reads
    also get ``X-Robots-Tag: noindex``, and never carry a cookie: a public
    route never touches the session, and this strips one regardless, so the
    rule holds even if something upstream starts writing it. Added after
    ``SessionMiddleware`` so it wraps it and sees its ``Set-Cookie``. The
    OAuth consent page (``/connect``) also refuses to be framed.
    """

    @app.middleware("http")
    async def cache_policy_middleware(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith(("/api/", "/auth/")):
            response.headers.setdefault("Cache-Control", "no-store")
        if path.startswith(PUBLIC_API_PREFIX):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Robots-Tag"] = "noindex"
            del response.headers["set-cookie"]
        if path.rstrip("/") == CONSENT_PAGE:
            # The OAuth consent page must never be framed: a framed Connect
            # button is a clickjacking grant to whatever app asked.
            response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
            response.headers["X-Frame-Options"] = "DENY"
        return response


def _install_request_id(app: FastAPI) -> None:
    """Assign a request id used by the error envelope and echoed to the client.

    The envelope (``errors.error_response``) reads ``request.state.request_id``;
    this is the single place it is set. Full request-log emission is a separate
    observability concern (not part of the AL-020 auth surface).
    """

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


def _install_error_handlers(app: FastAPI) -> None:
    """Render every API error through the shared envelope (ported from habagou)."""

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        message, details = _detail_parts(exc.detail)
        response = error_response(
            request,
            status_code=exc.status_code,
            code=_http_error_code(exc.status_code),
            message=message,
            details=details,
        )
        # Carry the exception's own headers (e.g. a bearer ``401``'s
        # ``WWW-Authenticate``, RFC 6750) onto the enveloped response.
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ):
        # ``jsonable_encoder``, not ``exc.errors()`` raw (AL-410): a
        # ``model_validator`` that rejects its input with a plain
        # ``ValueError`` makes
        # pydantic-core populate that error's ``ctx.error`` with the raw
        # exception *instance* — which ``JSONResponse``'s bare ``json.dumps``
        # cannot serialize, turning every such `422` into an unhandled `500`
        # instead. FastAPI's own default handler already guards this exact
        # case the same way (`fastapi.exception_handlers`); the human-readable
        # ``msg`` field survives either way, so nothing about the message a
        # client actually reads changes.
        return error_response(
            request,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="request validation failed",
            details=jsonable_encoder(exc.errors()),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, _exc: Exception):
        return error_response(
            request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="internal_error",
            message="internal server error",
        )


def _detail_parts(detail: object) -> tuple[str, object | None]:
    """Split an ``HTTPException`` detail into the envelope's message + details.

    A plain string detail is the message and carries no details — every Phase 1
    and Phase 2 route, unchanged.

    A **mapping** detail may name its own ``message``, and then it is used
    verbatim while the rest of the mapping becomes ``details``. Phase 2B's
    apply/undo conflicts need exactly that shape: the envelope's ``code`` is
    ``conflict`` for every ``409``, but the proposal card has to render *which*
    conflict ("this lesson has been started since") and offer the matching
    affordance, so the coded ``reason`` rides in ``details`` alongside a message
    written for a human. Without this, such a route would answer the useless
    "request failed" and hide its own sentence inside ``details``.
    """
    if isinstance(detail, str):
        return detail, None
    if isinstance(detail, Mapping):
        message = detail.get("message")
        if isinstance(message, str):
            rest = {key: value for key, value in detail.items() if key != "message"}
            return message, rest or None
    return "request failed", detail


def _http_error_code(status_code: int) -> str:
    return {
        401: "unauthenticated",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        422: "validation_error",
        429: "rate_limited",
        502: "bad_gateway",
        503: "service_unavailable",
    }.get(status_code, f"http_{status_code}")


app = create_app()
