"""``POST /api/v1/paths/import``: a fully written path, validated like model output.

Real Postgres and the real cookie sign-in (stubbed OIDC code exchange, as in
``test_paths_api``). The model resolver records every call, so the tests can
show an imported path never asks a model for anything.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from aleph import db
from aleph.app import create_app
from aleph.auth import AuthIdentity
from aleph.config import settings
from aleph.models import Path, QuickCheck
from aleph.services import generation as gen_module

from .conftest import CollectingSpawn, recording_resolver

if TYPE_CHECKING:
    from fastapi import FastAPI

OWNER = AuthIdentity(
    issuer="https://issuer.example.test",
    subject="owner-subject",
    username="owner",
    display_name="Owner User",
    email="owner@example.com",
)
IMPORT = "/api/v1/paths/import"


class StubOAuthClient:
    async def authorize_access_token(self, _request: object) -> dict[str, str]:
        return {"access_token": "stub"}


@pytest.fixture
def app() -> FastAPI:
    return create_app()


@pytest.fixture
def model_calls(monkeypatch: pytest.MonkeyPatch) -> tuple[CollectingSpawn, list[str]]:
    resolve, calls = recording_resolver()
    spawn = CollectingSpawn()
    monkeypatch.setattr(gen_module.generation_orchestrator, "_resolve_model", resolve)
    monkeypatch.setattr(gen_module.generation_orchestrator, "_spawn", spawn)
    return spawn, calls


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver")


async def _sign_in(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "aleph.routers.auth.oauth.create_client", lambda _p: StubOAuthClient()
    )
    monkeypatch.setattr("aleph.routers.auth.fetch_identity", lambda *_a: OWNER)
    assert (await client.get("/auth/callback")).status_code == 303


def passage(subject: str, words: int = 250) -> str:
    body = " ".join(f"{subject}{i}" for i in range(words - 2))
    return f"## {subject}\n\n{body}"


def lesson(title: str, correct: int = 2) -> dict[str, Any]:
    return {
        "title": title,
        "read_passage": passage(title.replace(" ", "")),
        "quick_check": {
            "stem": f"What is true of {title}?",
            "options": ["It moves", "It copies", "It borrows", "It leaks"],
            "correct_index": correct,
            "explanation": "Borrowing lends access without giving up ownership.",
            "grading_key": {
                "points": ["names borrowing", "says ownership stays put"],
                "misconceptions": ["thinks a borrow copies the value"],
            },
        },
    }


def body() -> dict[str, Any]:
    return {
        "topic": "Rust ownership",
        "level": "some_experience",
        "title": "Ownership, written by Claude",
        "teaching_style": "Short examples first.",
        "units": [
            {
                "title": "Moves",
                "summary": "What a move is.",
                "lessons": [lesson("Moving values"), lesson("Moves in calls", 0)],
            },
            {"title": "Borrows", "lessons": [lesson("Shared borrows", 3)]},
        ],
    }


async def _paths() -> int:
    async with db.async_session() as session:
        return await session.scalar(select(func.count()).select_from(Path)) or 0


@pytest.mark.anyio
async def test_an_imported_path_is_ready_and_never_calls_a_model(
    app: FastAPI,
    model_calls: tuple[CollectingSpawn, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spawn, calls = model_calls
    async with _client(app) as client:
        await _sign_in(client, monkeypatch)
        created = await client.post(IMPORT, json=body())
        assert created.status_code == 201, created.text
        path_id = created.json()["id"]
        path = (await client.get(f"/api/v1/paths/{path_id}")).json()
        await spawn.drain()
        lessons = [row for unit in path["units"] for row in unit["lessons"]]
        first = (await client.get(f"/api/v1/lessons/{lessons[0]['id']}")).json()
        await spawn.drain()
        async with db.async_session() as session:
            check = await session.scalar(
                select(QuickCheck).where(QuickCheck.lesson_id == lessons[0]["id"])
            )
            assert check is not None
        answered = await client.post(
            f"/api/v1/lessons/{lessons[0]['id']}/attempt",
            json={"selected_index": check.correct_index},
        )

    assert path["status"] == "ready"
    assert (path["title"], path["topic"]) == (
        "Ownership, written by Claude",
        "Rust ownership",
    )
    assert path["teaching_style"] == "Short examples first."
    assert [unit["title"] for unit in path["units"]] == ["Moves", "Borrows"]
    assert [row["title"] for row in lessons] == [
        "Moving values",
        "Moves in calls",
        "Shared borrows",
    ]
    assert {row["generation_state"] for row in lessons} == {"generated"}
    assert first["read_passage"] == passage("Movingvalues")
    # The answer stays hidden until an Attempt, as for generated lessons, and
    # the shuffled check still keys the author's correct option.
    assert set(first["quick_check"]) >= {"stem", "options"}
    assert first["attempt"] is None
    assert check.options[check.correct_index] == "It borrows"
    assert answered.json()["outcome"] == "correct"
    assert calls == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            lambda b: b["units"][1]["lessons"][0]["quick_check"].update(
                options=["Same", "same ", "Other", "More"]
            ),
            "Unit 2, lesson 1 ('Shared borrows'): The Quick check options must be",
        ),
        (
            lambda b: b["units"][0]["lessons"][1]["quick_check"].update(
                correct_index=4
            ),
            "Unit 1, lesson 2 ('Moves in calls'): correct_index is 4",
        ),
        (
            lambda b: b["units"][0]["lessons"][0].update(read_passage="Too short."),
            "Unit 1, lesson 1 ('Moving values'): The Read passage is 2 words",
        ),
        (
            lambda b: b["units"][0]["lessons"][0].update(
                read_passage=passage("x") + "\n\n```visual visual-1\n```\n"
            ),
            "Unit 1, lesson 1 ('Moving values'): The passage fences ```visual",
        ),
        (
            lambda b: b["units"][1]["lessons"][0].update(title="moving VALUES "),
            "Outline: Lesson titles must be unique",
        ),
        (
            lambda b: b["units"][0]["lessons"][0]["quick_check"]["grading_key"].update(
                points=["only one"]
            ),
            "Unit 1, lesson 1 ('Moving values'): The grading key has 1 points",
        ),
    ],
)
async def test_content_breaking_a_generation_rule_is_422_and_stores_nothing(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch, change: Any, message: str
) -> None:
    payload = copy.deepcopy(body())
    change(payload)
    async with _client(app) as client:
        await _sign_in(client, monkeypatch)
        resp = await client.post(IMPORT, json=payload)

    assert resp.status_code == 422, resp.text
    assert resp.json()["error"]["message"].startswith(message)
    assert await _paths() == 0


@pytest.mark.anyio
async def test_schema_limits_and_the_daily_cap_apply(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rate_limit_paths_per_day", 1)
    async with _client(app) as client:
        assert (await client.post(IMPORT, json=body())).status_code == 401
        await _sign_in(client, monkeypatch)
        extra = await client.post(IMPORT, json={**body(), "status": "ready"})
        no_key = copy.deepcopy(body())
        del no_key["units"][0]["lessons"][0]["quick_check"]["grading_key"]
        missing = await client.post(IMPORT, json=no_key)
        first = await client.post(IMPORT, json=body())
        over = await client.post(IMPORT, json=body())

    assert (extra.status_code, missing.status_code) == (422, 422)
    assert first.status_code == 201
    assert over.status_code == 429
    assert await _paths() == 1
