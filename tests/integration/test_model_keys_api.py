"""Per-user model keys (docs/model-keys.md), against real Postgres and a fake
OpenRouter: nothing here reaches openrouter.ai or spends money.

The fake answers ``GET /key`` for keys it knows, ``POST /keys`` with a fresh key
and ``DELETE /keys/{hash}``, and records every call.
"""

from __future__ import annotations

import contextlib
import json
import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from aleph import db
from aleph.app import create_app
from aleph.auth import AuthIdentity
from aleph.config import settings
from aleph.models import Level, Path, PathStatus, User, UserModelKey
from aleph.services import model_keys
from aleph.services.generation import generation_orchestrator
from aleph.services.openrouter import ModelKeyRequiredError, resolve_model

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI

ORIGIN = {"Origin": "http://testserver"}
URL = "/api/v1/model-key"
OWN_KEY = "sk-or-v1-learner-own-key-canary-7f3a"
MANAGEMENT_KEY = "sk-or-v1-management-key-canary-0000"
LEARNER = AuthIdentity(
    issuer="https://issuer.example.test",
    subject="learner-subject",
    username="learner",
    display_name="Learner",
    email="learner@example.com",
)


class FakeOpenRouter:
    def __init__(self) -> None:
        self.keys: dict[str, dict[str, Any]] = {OWN_KEY: {"limit": None}}
        self.calls: list[tuple[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        auth = request.headers["Authorization"].removeprefix("Bearer ")
        self.calls.append((request.method, request.url.path))
        if request.method == "GET" and request.url.path.endswith("/key"):
            if auth == MANAGEMENT_KEY:
                return httpx.Response(200, json={"data": {"is_management_key": True}})
            if auth not in self.keys:
                return httpx.Response(401, json={"error": "nope"})
            limit = self.keys[auth]["limit"]
            return httpx.Response(
                200,
                json={
                    "data": {
                        "usage": 2.5,
                        "usage_daily": 0.25,
                        "usage_weekly": 1.0,
                        "usage_monthly": 2.0,
                        "limit": limit,
                        "limit_remaining": None if limit is None else limit - 2.0,
                        "limit_reset": self.keys[auth].get("reset"),
                    }
                },
            )
        assert auth == MANAGEMENT_KEY
        if request.method == "POST":
            body = json.loads(request.content)
            key = f"sk-or-v1-provisioned-{uuid.uuid4().hex}"
            self.keys[key] = {"limit": body["limit"], "reset": body["limit_reset"]}
            return httpx.Response(
                201, json={"key": key, "data": {"hash": f"hash-{key[-4:]}"}}
            )
        if request.method == "DELETE":
            return httpx.Response(200, json={"deleted": True})
        return httpx.Response(500)


class StubOAuthClient:
    async def authorize_access_token(self, _request: object) -> dict[str, str]:
        return {"access_token": "stub"}


@pytest.fixture
def fake() -> FakeOpenRouter:
    return FakeOpenRouter()


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch, model_keys_needed: None) -> None:
    monkeypatch.setattr(
        settings, "model_key_encryption_key", Fernet.generate_key().decode()
    )
    monkeypatch.setattr(settings, "openrouter_management_key", MANAGEMENT_KEY)


@pytest.fixture
def app(fake: FakeOpenRouter) -> FastAPI:
    app = create_app()
    app.state.openrouter_transport = httpx.MockTransport(fake)
    return app


@contextlib.asynccontextmanager
async def _signed_in(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncClient]:
    monkeypatch.setattr(
        "aleph.routers.auth.oauth.create_client", lambda _p: StubOAuthClient()
    )
    monkeypatch.setattr("aleph.routers.auth.fetch_identity", lambda *_a: LEARNER)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        resp = await client.get("/auth/callback", follow_redirects=False)
        assert resp.status_code == 303
        yield client


async def _learner_id() -> uuid.UUID:
    async with db.new_session() as session:
        user_id = await session.scalar(
            select(User.id).where(User.email == LEARNER.email)
        )
    assert user_id is not None
    return user_id


async def _has_model_key(client: AsyncClient) -> bool:
    return (await client.get("/api/v1/auth/session")).json()["user"]["has_model_key"]


async def _assert_refused(client: AsyncClient) -> None:
    """An AI-starting route answers 409 model_key_required and starts nothing."""
    resp = await client.post(
        "/api/v1/paths", json={"topic": "Rust ownership", "level": "new_to_it"}
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["error"]["details"]["reason"] == "model_key_required"
    async with db.new_session() as session:
        assert await session.scalar(select(func.count()).select_from(Path)) == 0


async def _model_for(user_id: uuid.UUID):  # noqa: ANN202 - a pydantic-ai Model.
    return await model_keys.resolve_for_user(
        resolve_model, "openai/gpt-6-luna", user_id
    )


@pytest.mark.anyio
@pytest.mark.usefixtures("configured")
async def test_own_key_is_checked_stored_encrypted_and_pays_for_model_calls(
    app: FastAPI, fake: FakeOpenRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _signed_in(app, monkeypatch) as client:
        assert (await client.get(URL)).json()["source"] is None
        user_id = await _learner_id()
        # No key yet: there is no shared key, so AI work is refused up front
        # with the code the client turns into its "add your key" prompt.
        assert await _has_model_key(client) is False
        await _assert_refused(client)
        with pytest.raises(ModelKeyRequiredError):
            await _model_for(user_id)

        resp = await client.put(URL, json={"key": OWN_KEY}, headers=ORIGIN)
        assert resp.status_code == 200, resp.text
        assert resp.json() == {
            "available": True,
            "source": "own",
            "hint": "7f3a",
            "limit_usd": None,
            "limit_reset": None,
        }
        assert OWN_KEY not in resp.text
        assert ("GET", "/api/v1/key") in fake.calls

        async with db.new_session() as session:
            row = await session.scalar(select(UserModelKey))
        assert row is not None
        assert OWN_KEY not in row.ciphertext
        assert row.hint == "7f3a"

        model = await _model_for(user_id)
        assert model.client.api_key == OWN_KEY
        assert await _has_model_key(client) is True

        usage = (await client.get(f"{URL}/usage")).json()
        assert usage["usd_today"] == 0.25
        assert usage["usd_month"] == 2.0
        assert usage["limit_usd"] is None

        resp = await client.delete(URL, headers=ORIGIN)
        assert resp.json()["source"] is None
        assert await _has_model_key(client) is False
        with pytest.raises(ModelKeyRequiredError):
            await _model_for(user_id)


@pytest.mark.anyio
@pytest.mark.usefixtures("configured")
async def test_bad_keys_are_refused_without_echoing_them(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _signed_in(app, monkeypatch) as client:
        for key, reason in [
            ("not-a-key", "model_key_invalid"),
            ("sk-or-v1-unknown-to-openrouter-0001", "model_key_rejected"),
            (MANAGEMENT_KEY, "model_key_rejected"),
        ]:
            resp = await client.put(URL, json={"key": key}, headers=ORIGIN)
            assert resp.status_code == 422, resp.text
            assert resp.json()["error"]["details"]["reason"] == reason
            assert key not in resp.text
        async with db.new_session() as session:
            assert await session.scalar(select(UserModelKey)) is None


@pytest.mark.anyio
@pytest.mark.usefixtures("configured")
async def test_an_unreadable_key_counts_as_no_key(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _signed_in(app, monkeypatch) as client:
        resp = await client.put(URL, json={"key": OWN_KEY}, headers=ORIGIN)
        assert resp.status_code == 200, resp.text
        # A rotated encryption key can no longer read the saved key.
        monkeypatch.setattr(
            settings, "model_key_encryption_key", Fernet.generate_key().decode()
        )
        assert await _has_model_key(client) is False
        await _assert_refused(client)
    with pytest.raises(ModelKeyRequiredError):
        await _model_for(await _learner_id())


@pytest.mark.anyio
@pytest.mark.usefixtures("configured")
async def test_routes_refuse_a_bearer_token(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _signed_in(app, monkeypatch) as client:
        resp = await client.get(URL, headers={"Authorization": "Bearer something"})
        assert resp.status_code == 403


@pytest.mark.anyio
@pytest.mark.usefixtures("configured")
async def test_provisioned_key_has_the_default_limit_and_can_be_revoked(
    app: FastAPI, fake: FakeOpenRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    transport = httpx.MockTransport(fake)
    async with _signed_in(app, monkeypatch) as client:
        async with db.new_session() as session:
            result = await model_keys.provision(
                session, "LEARNER@example.com", transport=transport
            )
        assert result["limit_usd"] == Decimal(10)
        assert result["limit_reset"] == "monthly"
        assert ("POST", "/api/v1/keys") in fake.calls

        shown = (await client.get(URL)).json()
        assert shown["source"] == "provisioned"
        assert Decimal(str(shown["limit_usd"])) == Decimal(10)
        # A learner cannot overwrite or remove a provided key.
        resp = await client.put(URL, json={"key": OWN_KEY}, headers=ORIGIN)
        assert resp.status_code == 409
        assert (await client.delete(URL, headers=ORIGIN)).status_code == 409
        usage = (await client.get(f"{URL}/usage")).json()
        assert usage["limit_usd"] == 10
        assert usage["remaining_usd"] == 8

        async with db.new_session() as session:
            with pytest.raises(model_keys.ModelKeyError) as exists:
                await model_keys.provision(
                    session, LEARNER.email or "", transport=transport
                )
        assert exists.value.status_code == 409

        async with db.new_session() as session:
            await model_keys.revoke(session, LEARNER.email or "", transport=transport)
        assert fake.calls[-1][0] == "DELETE"
        assert (await client.get(URL)).json()["source"] is None


@pytest.mark.anyio
@pytest.mark.usefixtures("configured")
async def test_without_the_encryption_key_settings_say_so_and_ai_is_refused(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "model_key_encryption_key", "")
    async with _signed_in(app, monkeypatch) as client:
        shown = await client.get(URL)
        assert shown.status_code == 200
        assert shown.json()["available"] is False
        resp = await client.put(URL, json={"key": OWN_KEY}, headers=ORIGIN)
        assert resp.status_code == 503
        assert resp.json()["error"]["details"]["reason"] == "model_keys_unconfigured"
        await _assert_refused(client)


@pytest.mark.anyio
@pytest.mark.usefixtures("configured")
async def test_generation_without_a_key_claims_nothing_and_leaves_the_path_pending(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A poll or the reconciler resuming a keyless learner's path skips it
    cleanly: no claim, no ``failed`` row, so it runs once they add a key."""
    async with _signed_in(app, monkeypatch):
        user_id = await _learner_id()
    async with db.new_session() as session:
        path = Path(
            user_id=user_id,
            topic="Rust ownership",
            level=Level.NEW_TO_IT,
            status=PathStatus.PENDING,
        )
        session.add(path)
        await session.commit()
        path_id = path.id

    await generation_orchestrator.resume_path(path_id)

    async with db.new_session() as session:
        stored = await session.get(Path, path_id)
        assert stored is not None
        assert stored.status == PathStatus.PENDING
