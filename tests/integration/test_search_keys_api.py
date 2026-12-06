"""Per-user Exa keys (docs/model-keys.md#search-keys), against real Postgres and
a fake Exa: nothing here reaches api.exa.ai or spends money.

The fake answers the empty ``POST /search`` that checks a key the way Exa does:
``400`` (bad body) for a key it knows, ``401`` for one it doesn't, and ``402``
for a key with no credits.
"""

from __future__ import annotations

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select

from aleph import db
from aleph.app import create_app
from aleph.config import settings
from aleph.models import Beat, Path, UserSearchKey
from aleph.services import model_keys, search_keys
from aleph.services.generation import generation_orchestrator
from aleph.services.retrieval import ExaRetriever

from .conftest import CollectingSpawn
from .test_model_keys_api import ORIGIN, _learner_id, _signed_in

URL = "/api/v1/search-key"
EXA_KEY = "0f1e2d3c-exa-learner-key-canary-9b8a"
BROKE_KEY = "0f1e2d3c-exa-learner-key-no-credit-0000"


class FakeExa:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        key = request.headers.get("x-api-key", "")
        self.calls.append(request.url.path)
        if key == EXA_KEY:
            return httpx.Response(400, json={"error": "query is required"})
        if key == BROKE_KEY:
            return httpx.Response(402, json={"tag": "NO_MORE_CREDITS"})
        return httpx.Response(401, json={"tag": "INVALID_API_KEY"})


@pytest.fixture
def fake() -> FakeExa:
    return FakeExa()


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch, model_keys_needed: None) -> None:
    monkeypatch.setattr(
        settings, "model_key_encryption_key", Fernet.generate_key().decode()
    )


@pytest.fixture
def app(fake: FakeExa):  # noqa: ANN201 - a FastAPI app.
    app = create_app()
    app.state.exa_transport = httpx.MockTransport(fake)
    return app


async def _has_search_key(client: httpx.AsyncClient) -> bool:
    return (await client.get("/api/v1/auth/session")).json()["user"]["has_search_key"]


async def _retriever(user_id):  # noqa: ANN001, ANN202
    return await search_keys.retriever_for_user(None, user_id, max_documents=4)


@pytest.mark.anyio
@pytest.mark.usefixtures("configured")
async def test_own_exa_key_is_checked_stored_encrypted_and_pays_for_search(
    app, fake: FakeExa, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _signed_in(app, monkeypatch) as client:
        assert (await client.get(URL)).json() == {"available": True, "hint": None}
        user_id = await _learner_id()
        # No shared key: without their own, a learner has no web search.
        assert await _has_search_key(client) is False
        assert await _retriever(user_id) is None

        resp = await client.put(URL, json={"key": EXA_KEY}, headers=ORIGIN)
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"available": True, "hint": "9b8a"}
        assert EXA_KEY not in resp.text
        assert fake.calls == ["/search"]

        async with db.new_session() as session:
            row = await session.scalar(select(UserSearchKey))
        assert row is not None
        assert EXA_KEY not in row.ciphertext
        assert await _has_search_key(client) is True
        retriever = await _retriever(user_id)
        assert isinstance(retriever, ExaRetriever)
        assert retriever._api_key == EXA_KEY  # noqa: SLF001

        resp = await client.delete(URL, headers=ORIGIN)
        assert resp.json()["hint"] is None
        assert await _has_search_key(client) is False
        assert await _retriever(user_id) is None


@pytest.mark.anyio
@pytest.mark.usefixtures("configured")
async def test_bad_exa_keys_are_refused_without_echoing_them(
    app, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _signed_in(app, monkeypatch) as client:
        for key, reason in [
            ("short", "search_key_invalid"),
            ("0f1e2d3c-unknown-to-exa-key-0001", "search_key_rejected"),
            (BROKE_KEY, "search_key_rejected"),
        ]:
            resp = await client.put(URL, json={"key": key}, headers=ORIGIN)
            assert resp.status_code == 422, resp.text
            assert resp.json()["error"]["details"]["reason"] == reason
            assert key not in resp.text
        async with db.new_session() as session:
            assert await session.scalar(select(UserSearchKey)) is None


@pytest.mark.anyio
@pytest.mark.usefixtures("configured")
async def test_without_an_exa_key_only_web_search_is_refused(
    app, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A learner with an OpenRouter key but no Exa key keeps every AI feature
    except web search, which is refused up front with its own reason."""

    async def has_model_key(*_args: object) -> bool:
        return True

    monkeypatch.setattr(model_keys, "has_usable_key", has_model_key)
    monkeypatch.setattr(generation_orchestrator, "_spawn", CollectingSpawn())
    async with _signed_in(app, monkeypatch) as client:
        refused = [
            client.post(
                "/api/v1/beats",
                json={
                    "topic": "EU AI regulation",
                    "level": "new_to_it",
                    "anchor_weekday": 0,
                },
            ),
            client.post(
                "/api/v1/paths",
                json={
                    "topic": "Rust ownership",
                    "level": "new_to_it",
                    "search_lessons": True,
                },
            ),
            client.post(
                "/api/v1/paths",
                json={
                    "topic": "Rust ownership",
                    "level": "new_to_it",
                    "material_mode": "teach",
                    "material": [
                        {"kind": "article", "url": "https://example.com/rust"}
                    ],
                },
            ),
        ]
        for request in refused:
            resp = await request
            assert resp.status_code == 409, resp.text
            assert resp.json()["error"]["details"]["reason"] == "search_key_required"
        async with db.new_session() as session:
            assert await session.scalar(select(func.count()).select_from(Beat)) == 0
            assert await session.scalar(select(func.count()).select_from(Path)) == 0

        plain = await client.post(
            "/api/v1/paths", json={"topic": "Rust ownership", "level": "new_to_it"}
        )
        assert plain.status_code == 202, plain.text
