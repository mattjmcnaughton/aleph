"""Report bug: only listed learners file and read their own reports (real Postgres).

Mirrors accanto's ``test_bug_reports.py`` (its TDD 21). The learner signs in
with the real cookie flow (a stubbed OIDC code exchange, as in
``test_api_keys_api``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from aleph import db
from aleph.app import create_app
from aleph.auth import AuthIdentity
from aleph.config import settings
from aleph.models import BugReport

if TYPE_CHECKING:
    from fastapi import FastAPI

ORIGIN = {"Origin": "http://testserver"}
REPORTS = "/api/v1/bug-reports"


def _identity(name: str) -> AuthIdentity:
    return AuthIdentity(
        issuer="https://issuer.example.test",
        subject=f"{name}-subject",
        username=name,
        display_name=f"{name.title()} User",
        email=f"{name}@example.com",
    )


LISTED, OTHER_LISTED, UNLISTED = (
    _identity("listed"),
    _identity("second"),
    _identity("unlisted"),
)
CONFLICT = {
    "method": "POST",
    "path": "/api/v1/lessons/:id/attempts",
    "status": 409,
    "ms": 61,
    "code": "stale_revision",
}
CONTEXT = {
    "screen": "/lessons/:id",
    "build": "24f7b73",
    "viewport": {"width": 390, "height": 844, "pixel_ratio": 3},
    "theme": "dark",
    "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)",
    "api": [
        {
            "method": "GET",
            "path": "/api/v1/lessons/:id",
            "status": 200,
            "ms": 84,
            "code": None,
        },
        CONFLICT,
        {
            "method": "GET",
            "path": "/api/v1/auth/session",
            "status": None,
            "ms": 3,
            "code": "network_unavailable",
        },
    ],
    "errors": [{"name": "TypeError"}],
}


class StubOAuthClient:
    async def authorize_access_token(self, _request: object) -> dict[str, str]:
        return {"access_token": "stub"}


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setattr(
        settings, "report_bug_emails", " Listed@Example.com, second@example.com "
    )
    return create_app()


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver")


async def _sign_in(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, identity: AuthIdentity
) -> None:
    monkeypatch.setattr(
        "aleph.routers.auth.oauth.create_client", lambda _p: StubOAuthClient()
    )
    monkeypatch.setattr("aleph.routers.auth.fetch_identity", lambda *_a: identity)
    resp = await client.get("/auth/callback", follow_redirects=False)
    assert resp.status_code == 303


async def _count() -> int:
    async with db.async_session() as session:
        return await session.scalar(select(func.count()).select_from(BugReport)) or 0


@pytest.mark.anyio
async def test_a_listed_learner_files_lists_and_closes_their_reports(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _client(app) as client:
        await _sign_in(client, monkeypatch, LISTED)
        session = (await client.get("/api/v1/auth/session")).json()
        assert session["user"]["report_bug"] is True

        filed = []
        for kind, note in (("bug", "  Quick check skipped  "), ("idea", "Dark map")):
            resp = await client.post(
                REPORTS,
                json={"kind": kind, "note": note, "context": CONTEXT},
                headers=ORIGIN,
            )
            assert resp.status_code == 201, resp.text
            filed.append(resp.json())
        assert filed[0]["note"] == "Quick check skipped"
        assert filed[0]["status"] == "open" and filed[0]["context"] == CONTEXT

        listed = (await client.get(REPORTS)).json()
        assert [r["note"] for r in listed] == ["Dark map", "Quick check skipped"]

        url = f"{REPORTS}/{filed[0]['id']}"
        closed = await client.patch(url, json={"status": "wont_do"}, headers=ORIGIN)
        assert closed.status_code == 200, closed.text
        assert closed.json()["status"] == "wont_do" and closed.json()["resolved_at"]
        reopened = await client.patch(url, json={"status": "open"}, headers=ORIGIN)
        assert reopened.json()["resolved_at"] is None

        # A write from another origin is refused, like every cookie write.
        cross = await client.post(
            REPORTS,
            json={"note": "Synthetic", "context": CONTEXT},
            headers={"Origin": "https://evil.example"},
        )
        assert cross.status_code == 403


@pytest.mark.anyio
async def test_the_context_is_an_allowlist_and_nothing_else_is_stored(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _client(app) as client:
        await _sign_in(client, monkeypatch, LISTED)
        before = await _count()
        for context in (
            {**CONTEXT, "page_text": "The Read passage says..."},
            {
                **CONTEXT,
                "api": [{**CONFLICT, "path": "/api/v1/paths/Linear Algebra"}],
            },
            {**CONTEXT, "screen": "/paths/Linear Algebra"},
            {**CONTEXT, "errors": [{"name": "TypeError", "message": "secret"}]},
            {**CONTEXT, "errors": [{"name": "Error: answer B is wrong"}]},
            {**CONTEXT, "api": [{**CONFLICT, "code": "Linear Algebra"}]},
            {**CONTEXT, "build": "Linear Algebra"},
        ):
            resp = await client.post(
                REPORTS, json={"note": "Synthetic", "context": context}, headers=ORIGIN
            )
            assert resp.status_code == 422, context
        blank = await client.post(
            REPORTS, json={"note": "   ", "context": CONTEXT}, headers=ORIGIN
        )
        assert blank.status_code == 422
        assert await _count() == before


@pytest.mark.anyio
async def test_anyone_else_sees_no_such_feature(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _client(app) as client:
        await _sign_in(client, monkeypatch, LISTED)
        report = (
            await client.post(
                REPORTS, json={"note": "Mine", "context": CONTEXT}, headers=ORIGIN
            )
        ).json()

    # An unlisted learner gets 404 on every route; their session says so.
    async with _client(app) as client:
        await _sign_in(client, monkeypatch, UNLISTED)
        session = (await client.get("/api/v1/auth/session")).json()
        assert session["user"]["report_bug"] is False
        for method, path, body in (
            ("GET", REPORTS, None),
            ("POST", REPORTS, {"note": "Synthetic", "context": CONTEXT}),
            ("PATCH", f"{REPORTS}/{report['id']}", {"status": "done"}),
        ):
            resp = await client.request(method, path, json=body, headers=ORIGIN)
            assert resp.status_code == 404, (method, path)

    # Another listed learner can neither see nor close it.
    async with _client(app) as client:
        await _sign_in(client, monkeypatch, OTHER_LISTED)
        assert (await client.get(REPORTS)).json() == []
        resp = await client.patch(
            f"{REPORTS}/{report['id']}", json={"status": "done"}, headers=ORIGIN
        )
        assert resp.status_code == 404

    # Browser session only: any Authorization header is refused first.
    async with _client(app) as client:
        resp = await client.get(REPORTS, headers={"Authorization": "Bearer anything"})
        assert resp.status_code == 403

    # Removal from the list takes effect on the next request.
    monkeypatch.setattr(settings, "report_bug_emails", "")
    async with _client(app) as client:
        await _sign_in(client, monkeypatch, LISTED)
        assert (await client.get(REPORTS)).status_code == 404
