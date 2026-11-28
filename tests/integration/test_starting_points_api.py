"""Contract tests for the Starting points API (docs/tdds/starting-point.md).

Real Postgres and the real cookie flow, with the deterministic stub model at the
model-resolution seam. The stub's grader counts a Why as solid when it has at
least 12 words and says "because", and fails on ``[force-grader-failure]``,
so each test picks every concept's standing through what it answers.
"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from aleph.app import create_app
from aleph.auth import AuthIdentity
from aleph.services.starting_point import (
    STARTING_POINTS_PER_DAY,
    starting_point_service,
)
from aleph.services.stub_model import FORCE_GRADER_FAILURE

from .conftest import _enable_flag_globally, stub_resolver


def _identity(name: str) -> AuthIdentity:
    return AuthIdentity(
        issuer="https://issuer.example.test",
        subject=f"{name}-subject",
        username=name,
        display_name=name,
        email=f"{name}@example.com",
    )


LEARNER = _identity("starting-learner")
OTHER = _identity("other-learner")
TOPIC = "Rust ownership"
SOLID = "Because one rule holds in every case, the borrow checker can apply it here."


class StubOAuthClient:
    async def authorize_access_token(self, _request: object) -> dict[str, str]:
        return {"access_token": "stub"}


async def _sign_in(
    http: AsyncClient, monkeypatch: pytest.MonkeyPatch, who: AuthIdentity
) -> None:
    monkeypatch.setattr("aleph.routers.auth.fetch_identity", lambda *_a: who)
    response = await http.get("/auth/callback", follow_redirects=False)
    assert response.status_code == 303, response.text


@pytest.fixture
async def client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(starting_point_service, "_resolve_model", stub_resolver())
    monkeypatch.setattr(
        "aleph.routers.auth.oauth.create_client", lambda _p: StubOAuthClient()
    )
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://testserver"
    ) as http:
        await _sign_in(http, monkeypatch, LEARNER)
        yield http


async def _start(client: AsyncClient, level: str = "some_experience") -> dict:
    response = await client.post(
        "/api/v1/starting-points", json={"topic": TOPIC, "level": level}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _right(question: dict) -> int:
    # The stub's right option is its "one principle" option, wherever the
    # shuffle put it.
    return next(i for i, o in enumerate(question["options"]) if "principle" in o)


def _wrong(question: dict) -> int:
    return next(i for i, o in enumerate(question["options"]) if "principle" not in o)


@pytest.mark.anyio
async def test_the_router_is_hidden_while_the_flag_is_off(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/starting-points", json={"topic": TOPIC, "level": "new_to_it"}
    )
    assert response.status_code == 404


@pytest.mark.anyio
async def test_questions_then_result(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable_flag_globally(monkeypatch, "starting_point")
    check = await _start(client)
    questions = check["questions"]
    assert len(questions) == 5
    # Keys stay hidden until the answers are in.
    assert all(set(q) == {"id", "concept", "stem", "options"} for q in questions)
    prereq_new, prereq_known, core_known, core_shaky, core_new = questions

    response = await client.post(
        f"/api/v1/starting-points/{check['id']}/answers",
        json={
            "answers": [
                {"question_id": prereq_new["id"], "option_index": None},
                {
                    "question_id": prereq_known["id"],
                    "option_index": _right(prereq_known),
                    "why": SOLID,
                },
                {
                    "question_id": core_known["id"],
                    "option_index": _right(core_known),
                    "why": SOLID,
                },
                # The right option with no Why might be a guess.
                {"question_id": core_shaky["id"], "option_index": _right(core_shaky)},
                {
                    "question_id": core_new["id"],
                    "option_index": _wrong(core_new),
                    "why": "no idea",
                },
            ]
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    standings = {c["concept"]: c["standing"] for c in result["concepts"]}
    assert standings == {
        prereq_new["concept"]: "new",
        prereq_known["concept"]: "known",
        core_known["concept"]: "known",
        core_shaky["concept"]: "shaky",
        core_new["concept"]: "new",
    }
    # A missing prerequisite starts the learner at the beginning.
    assert result["level"] == "new_to_it"
    assert result["level_changed"] is True
    assert result["guidance_lines"] == [
        f"I already understand {core_known['concept']}: review briefly, "
        "don't re-teach.",
        f"I'm shaky on {core_shaky['concept']}: go slowly there.",
        f"Start with short prep lessons on {prereq_new['concept']}.",
    ]
    by_concept = {c["concept"]: c for c in result["concepts"]}
    assert by_concept[core_shaky["concept"]]["why"] is None
    assert by_concept[core_known["concept"]]["why_checked"] is True
    assert by_concept[core_known["concept"]]["feedback"]
    assert "principle" in by_concept[core_new["concept"]]["correct_option"]

    again = await client.post(
        f"/api/v1/starting-points/{check['id']}/answers",
        json={"answers": [{"question_id": q["id"]} for q in questions]},
    )
    assert again.status_code == 409


@pytest.mark.anyio
async def test_a_failed_grader_leaves_the_why_unchecked(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable_flag_globally(monkeypatch, "starting_point")
    check = await _start(client)
    first, *rest = check["questions"]
    response = await client.post(
        f"/api/v1/starting-points/{check['id']}/answers",
        json={
            "answers": [
                {
                    "question_id": first["id"],
                    "option_index": _right(first),
                    "why": f"{SOLID} {FORCE_GRADER_FAILURE}",
                },
                *(
                    {"question_id": q["id"], "option_index": _right(q), "why": SOLID}
                    for q in rest
                ),
            ]
        },
    )
    assert response.status_code == 200, response.text
    concept = response.json()["concepts"][0]
    assert concept["why_checked"] is False
    assert concept["feedback"] is None
    # Unchecked is never known: the option alone may be a guess.
    assert concept["standing"] == "shaky"


@pytest.mark.anyio
async def test_answers_must_cover_every_question_once(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable_flag_globally(monkeypatch, "starting_point")
    check = await _start(client)
    first = check["questions"][0]
    url = f"/api/v1/starting-points/{check['id']}/answers"
    missing = await client.post(url, json={"answers": [{"question_id": first["id"]}]})
    assert missing.status_code == 422
    out_of_range = await client.post(
        url,
        json={
            "answers": [
                {"question_id": q["id"], "option_index": 9} for q in check["questions"]
            ]
        },
    )
    assert out_of_range.status_code == 422


@pytest.mark.anyio
async def test_another_learners_check_is_not_found(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable_flag_globally(monkeypatch, "starting_point")
    check = await _start(client)
    await _sign_in(client, monkeypatch, OTHER)
    response = await client.post(
        f"/api/v1/starting-points/{check['id']}/answers",
        json={"answers": [{"question_id": q["id"]} for q in check["questions"]]},
    )
    assert response.status_code == 404


@pytest.mark.anyio
async def test_checks_are_capped_per_day(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable_flag_globally(monkeypatch, "starting_point")
    for _ in range(STARTING_POINTS_PER_DAY):
        await _start(client)
    response = await client.post(
        "/api/v1/starting-points", json={"topic": TOPIC, "level": "new_to_it"}
    )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
