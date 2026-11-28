"""API keys: minted in Settings, accepted only through ``/mcp`` (real Postgres).

The learner signs in with the real cookie flow (a stubbed OIDC code exchange,
as in ``test_lessons_api``) and creates a key; an MCP client then calls
``/mcp`` with only that key. No OIDC bearer setup is involved.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from aleph import db
from aleph.app import create_app
from aleph.auth import AuthIdentity
from aleph.bearer import get_bearer_authenticator
from aleph.config import settings
from aleph.models import ApiKey
from aleph.services import generation as gen_module
from tests._bearer_fakes import USERINFO, fake_authenticator, mint

from .conftest import CollectingSpawn, stub_resolver

if TYPE_CHECKING:
    from fastapi import FastAPI

ORIGIN = {"Origin": "http://testserver"}
KEYS = "/api/v1/api-keys"
OWNER = AuthIdentity(
    issuer="https://issuer.example.test",
    subject="owner-subject",
    username="owner",
    display_name="Owner User",
    email="owner@example.com",
)
OTHER = AuthIdentity(
    issuer="https://issuer.example.test",
    subject="other-subject",
    username="other",
    display_name="Other User",
    email="other@example.com",
)


class StubOAuthClient:
    async def authorize_access_token(self, _request: object) -> dict[str, str]:
        return {"access_token": "stub"}


@pytest.fixture
def app() -> FastAPI:
    return create_app()


@pytest.fixture
def spawn(monkeypatch: pytest.MonkeyPatch) -> CollectingSpawn:
    collector = CollectingSpawn()
    monkeypatch.setattr(
        gen_module.generation_orchestrator, "_resolve_model", stub_resolver()
    )
    monkeypatch.setattr(gen_module.generation_orchestrator, "_spawn", collector)
    return collector


@pytest.fixture
def mcp_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "feature_flag_defaults", "mcp:on")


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


async def _create(client: AsyncClient, name: str = "Claude") -> dict[str, Any]:
    resp = await client.post(KEYS, json={"name": name}, headers=ORIGIN)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _mcp(app: FastAPI, key: str, method: str, **params: Any):
    # A fresh client with no cookie jar: an MCP client has only the key.
    async with _client(app) as mcp:
        return await mcp.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            headers={"Authorization": f"Bearer {key}"},
        )


@pytest.mark.anyio
async def test_a_new_key_is_shown_once_and_stored_only_as_a_digest(
    app: FastAPI, mcp_on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _client(app) as client:
        await _sign_in(client, monkeypatch, OWNER)
        created = await _create(client, "  Claude desktop  ")
        listed = await client.get(KEYS)

    key = created["key"]
    assert len(key) == 43  # secrets.token_urlsafe(32), as in accanto
    assert "." not in key
    assert created["name"] == "Claude desktop"
    [row] = listed.json()["keys"]
    assert row["id"] == created["id"]
    assert set(row) == {"id", "name", "created_at", "revoked_at"}
    assert key not in listed.text
    async with db.async_session() as session:
        [stored] = await session.scalars(select(ApiKey))
    assert stored.digest == hashlib.sha256(key.encode()).hexdigest()


@pytest.mark.anyio
async def test_a_key_drives_mcp_tools_and_the_api_directly_but_not_key_management(
    app: FastAPI, mcp_on: None, spawn: CollectingSpawn, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _client(app) as client:
        await _sign_in(client, monkeypatch, OWNER)
        key = (await _create(client))["key"]
        bearer = {"Authorization": f"Bearer {key}"}

        created = await _mcp(
            app,
            key,
            "tools/call",
            name="create_path",
            arguments={"topic": "Rust ownership", "level": "new_to_it"},
        )
        await spawn.drain()
        async with _client(app) as script:  # no cookies: only the key
            direct_create = await script.post(
                "/api/v1/paths",
                json={"topic": "Bayesian statistics", "level": "some_experience"},
                headers=bearer,
            )
            await spawn.drain()
            direct_list = await script.get("/api/v1/paths", headers=bearer)
            keys = await script.get(KEYS, headers=bearer)
            mint = await script.post(KEYS, json={"name": "x"}, headers=bearer)
            consent = await script.post(
                "/api/v1/oauth/consent",
                json={"id": "any", "approve": True},
                headers={**bearer, **ORIGIN},
            )
        # The learner's own web session sees both paths.
        web = (await client.get("/api/v1/paths")).json()["paths"]

        monkeypatch.setattr(settings, "feature_flag_defaults", "mcp:off")
        async with _client(app) as script:
            killed = await script.get("/api/v1/paths", headers=bearer)

    mcp_id = created.json()["result"]["structuredContent"]["id"]
    assert direct_create.status_code == 202, direct_create.text
    direct_id = direct_create.json()["id"]
    assert direct_list.status_code == 200
    assert {p["id"] for p in direct_list.json()["paths"]} == {mcp_id, direct_id}
    assert {p["id"] for p in web} == {mcp_id, direct_id}
    # Key management stays browser-session only, for every key.
    assert (keys.status_code, mint.status_code) == (403, 403)
    # So does approving an OAuth connection: a key never grants itself another.
    assert consent.status_code == 403
    assert consent.json()["error"]["details"] == {"reason": "browser_session_required"}
    # The ``mcp`` flag is the kill switch for direct use as well.
    assert killed.status_code == 401


@pytest.mark.anyio
async def test_revoking_stops_a_key_keeps_its_record_and_needs_the_owner(
    app: FastAPI, mcp_on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _client(app) as owner, _client(app) as other:
        await _sign_in(owner, monkeypatch, OWNER)
        created = await _create(owner)
        key, key_id = created["key"], created["id"]
        assert (await _mcp(app, key, "ping")).status_code == 200

        await _sign_in(other, monkeypatch, OTHER)
        foreign = await other.delete(f"{KEYS}/{key_id}", headers=ORIGIN)
        still_works = await _mcp(app, key, "ping")
        revoked = await owner.delete(f"{KEYS}/{key_id}", headers=ORIGIN)
        first_stamp = (await owner.get(KEYS)).json()["keys"][0]["revoked_at"]
        again = await owner.delete(f"{KEYS}/{key_id}", headers=ORIGIN)
        listed = (await owner.get(KEYS)).json()["keys"]
        after = await _mcp(app, key, "ping")
        unknown = await _mcp(app, "not-a-real-key", "ping")

    assert foreign.status_code == 404
    assert still_works.status_code == 200
    assert (revoked.status_code, again.status_code) == (204, 204)
    assert first_stamp is not None
    assert [(row["id"], row["revoked_at"]) for row in listed] == [(key_id, first_stamp)]
    assert after.status_code == 401
    assert unknown.status_code == 401


@pytest.mark.anyio
async def test_key_routes_need_a_browser_session_the_flag_and_same_origin(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _client(app) as client:
        assert (await client.get(KEYS)).status_code == 401
        await _sign_in(client, monkeypatch, OWNER)
        monkeypatch.setattr(settings, "feature_flag_defaults", "mcp:off")
        assert (await client.get(KEYS)).status_code == 404

        monkeypatch.setattr(settings, "feature_flag_defaults", "mcp:on")
        cross = await client.post(
            KEYS, json={"name": "x"}, headers={"Origin": "https://evil.example"}
        )
        blank = await client.post(KEYS, json={"name": "   "}, headers=ORIGIN)
        # A valid OIDC access token is still not a browser session.
        authenticator = fake_authenticator(USERINFO)
        app.dependency_overrides[get_bearer_authenticator] = lambda: authenticator
        async with _client(app) as script:
            oidc = await script.post(
                KEYS,
                json={"name": "x"},
                headers={"Authorization": f"Bearer {mint()}", **ORIGIN},
            )

    assert cross.status_code == 403
    assert blank.status_code == 422
    assert oidc.status_code == 403
    assert oidc.json()["error"]["details"] == {"reason": "browser_session_required"}


@pytest.mark.anyio
async def test_mcp_flag_off_turns_a_valid_key_away(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "feature_flag_defaults", "mcp:on")
    async with _client(app) as client:
        await _sign_in(client, monkeypatch, OWNER)
        key = (await _create(client))["key"]
    monkeypatch.setattr(settings, "feature_flag_defaults", "mcp:off")

    assert (await _mcp(app, key, "ping")).status_code == 404


ADMIN = AuthIdentity(
    issuer="https://issuer.example.test",
    subject="admin-subject",
    username="admin",
    display_name="Admin User",
    email="admin@mattjmcnaughton.com",
)


@pytest.mark.anyio
async def test_an_admins_key_has_learner_powers_only(
    app: FastAPI, mcp_on: None, spawn: CollectingSpawn, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "admin_email_domains", "mattjmcnaughton.com")
    monkeypatch.setattr(settings, "rate_limit_paths_per_day", 1)
    path = {"topic": "Rust ownership", "level": "new_to_it"}
    async with _client(app) as browser:
        await _sign_in(browser, monkeypatch, ADMIN)
        key = (await _create(browser))["key"]
        bearer = {"Authorization": f"Bearer {key}"}
        async with _client(app) as script:
            session = (await script.get("/api/v1/auth/session", headers=bearer)).json()
            flags = await script.get("/api/v1/admin/feature-flags", headers=bearer)
            picked = await script.post(
                "/api/v1/paths",
                json={**path, "model_outline": settings.allowlist_ids[0]},
                headers=bearer,
            )
            first = await script.post("/api/v1/paths", json=path, headers=bearer)
            await spawn.drain()
            # The admin's daily-cap exemption is gone too, directly and via /mcp.
            over = await script.post("/api/v1/paths", json=path, headers=bearer)
        over_mcp = await _mcp(
            app, key, "tools/call", name="create_path", arguments=path
        )
        # The same admin in the browser keeps their powers.
        web_flags = await browser.get("/api/v1/admin/feature-flags")
        web_more = await browser.post("/api/v1/paths", json=path, headers=ORIGIN)
        await spawn.drain()

    assert session["user"]["is_admin"] is False
    assert session["user"]["model_allowlist"] == []
    assert flags.status_code == 403
    assert picked.status_code == 403
    assert first.status_code == 202
    assert over.status_code == 429
    result = over_mcp.json()["result"]
    assert result["isError"] is True
    assert result["content"][0]["text"].startswith("429")
    assert web_flags.status_code == 200
    assert web_more.status_code == 202
