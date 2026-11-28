"""Request access and closed sign-up (docs/access-requests.md), on real Postgres.

Every email is an invented ``example.test`` address.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from aleph import db
from aleph.auth import AuthIdentity
from aleph.bearer import get_bearer_authenticator
from aleph.config import settings
from aleph.models import AccessRequest, User
from tests._bearer_fakes import USERINFO, fake_authenticator, mint
from tests.integration.conftest import build_authprobe_app

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from fastapi import FastAPI

ISSUER = "https://issuer.example.test"
URL = "/api/v1/access-requests"


class StubOAuthClient:
    async def authorize_access_token(self, _request):
        return {"access_token": "stub"}


@pytest.fixture
def app() -> FastAPI:
    return build_authprobe_app()


@pytest.fixture
async def client(app: FastAPI) -> AsyncGenerator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


def _identity(subject: str, email: str | None) -> AuthIdentity:
    return AuthIdentity(
        issuer=ISSUER,
        subject=subject,
        username=subject,
        display_name=subject,
        email=email,
    )


async def _callback(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, identity: AuthIdentity
):
    monkeypatch.setattr(
        "aleph.routers.auth.oauth.create_client", lambda _p: StubOAuthClient()
    )
    monkeypatch.setattr("aleph.routers.auth.fetch_identity", lambda *_a: identity)
    return await client.get("/auth/callback", follow_redirects=False)


async def _stored_emails() -> list[str]:
    async with db.async_session() as session:
        return list(
            await session.scalars(
                select(AccessRequest.email).order_by(AccessRequest.email)
            )
        )


async def _account_count() -> int:
    async with db.async_session() as session:
        return await session.scalar(select(func.count(User.id))) or 0


# --- Closed sign-up -------------------------------------------------------------


@pytest.mark.anyio
async def test_an_unlisted_first_sign_in_gets_no_account_and_no_session(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "allowed_emails", "friend@example.test")
    response = await _callback(
        client, monkeypatch, _identity("stranger", "stranger@example.test")
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/?access=not_approved"
    assert await _account_count() == 0
    assert (await client.get("/api/v1/_authprobe")).status_code == 401
    session = (await client.get("/api/v1/auth/session")).json()
    assert session["authenticated"] is False


@pytest.mark.anyio
async def test_a_listed_email_and_an_admin_domain_create_accounts(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "allowed_emails", "Friend@Example.test")
    listed = await _callback(
        client, monkeypatch, _identity("friend", "friend@example.test")
    )
    assert listed.headers["location"] == "/"

    # Production's own default: ``ALLOWED_EMAILS`` unset, and the admin domain
    # still gets in.
    monkeypatch.setattr(settings, "allowed_emails", "")
    client.cookies.clear()
    admin = await _callback(
        client, monkeypatch, _identity("matt", "matt@mattjmcnaughton.com")
    )
    assert admin.headers["location"] == "/"
    assert (await client.get("/api/v1/auth/session")).json()["user"]["is_admin"]
    assert await _account_count() == 2


@pytest.mark.anyio
async def test_an_existing_account_keeps_its_access_after_sign_up_closes(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Signed up while sign-up was open (the autouse fixture's ``*``)...
    identity = _identity("early", "early@example.test")
    assert (await _callback(client, monkeypatch, identity)).headers["location"] == "/"
    # ...then sign-up closes without listing them.
    monkeypatch.setattr(settings, "allowed_emails", "")
    client.cookies.clear()

    again = await _callback(client, monkeypatch, identity)

    assert again.headers["location"] == "/"
    assert (await client.get("/api/v1/_authprobe")).status_code == 200
    assert await _account_count() == 1


@pytest.mark.anyio
async def test_an_existing_bearer_account_keeps_its_access_after_sign_up_closes(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    authenticator = fake_authenticator(USERINFO)
    app.dependency_overrides[get_bearer_authenticator] = lambda: authenticator
    headers = {"Authorization": f"Bearer {mint()}"}
    first = await client.get("/api/v1/_authprobe", headers=headers)
    assert first.status_code == 200

    monkeypatch.setattr(settings, "allowed_emails", "")
    again = await client.get("/api/v1/_authprobe", headers=headers)

    assert again.status_code == 200
    assert again.json() == first.json()


@pytest.mark.anyio
async def test_an_unlisted_bearer_token_is_forbidden_and_creates_nothing(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "allowed_emails", "friend@example.test")
    authenticator = fake_authenticator(USERINFO)  # dev@example.com, unlisted
    app.dependency_overrides[get_bearer_authenticator] = lambda: authenticator

    response = await client.get(
        "/api/v1/_authprobe", headers={"Authorization": f"Bearer {mint()}"}
    )

    assert response.status_code == 403
    assert await _account_count() == 0


# --- Request access -------------------------------------------------------------


@pytest.mark.anyio
async def test_an_email_is_stored_once_lowercased_and_answered_the_same(
    client: AsyncClient,
) -> None:
    first = await client.post(URL, json={"email": "  Visitor-X@Example.TEST "})
    repeat = await client.post(URL, json={"email": "visitor-x@example.test"})

    assert first.status_code == repeat.status_code == 202
    assert first.json() == repeat.json() == {"requested": True}
    assert await _stored_emails() == ["visitor-x@example.test"]
    # Answering never signs anyone in.
    assert "set-cookie" not in first.headers


@pytest.mark.anyio
async def test_a_filled_trap_field_is_answered_but_not_stored(
    client: AsyncClient,
) -> None:
    response = await client.post(
        URL, json={"email": "bot@example.test", "website": "https://spam.example.test"}
    )

    assert response.status_code == 202
    assert response.json() == {"requested": True}
    assert await _stored_emails() == []


@pytest.mark.anyio
@pytest.mark.parametrize("email", ["not-an-email", "a@b", "two words@example.test", ""])
async def test_a_malformed_email_is_rejected(client: AsyncClient, email: str) -> None:
    response = await client.post(URL, json={"email": email})

    assert response.status_code == 422
    assert await _stored_emails() == []


@pytest.mark.anyio
async def test_past_the_hourly_cap_new_requests_are_refused(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "access_requests_per_hour", 2)

    answers = [
        (await client.post(URL, json={"email": f"v{i}@example.test"})).status_code
        for i in range(3)
    ]

    assert answers == [202, 202, 429]
    assert await _stored_emails() == ["v0@example.test", "v1@example.test"]
