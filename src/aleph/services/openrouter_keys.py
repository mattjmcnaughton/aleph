"""OpenRouter key adapter (docs/model-keys.md), after accanto's of the same job.

Reads one key's spend (``GET /key``, which also proves the key works) and, with
the operator's management key, creates or deletes keys with a spend limit
(``POST /keys``, ``DELETE /keys/{hash}``). Model calls go through pydantic-ai
instead (``services/openrouter.py``).

Never logs, raises or returns a key: errors carry fixed codes and messages.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx
import structlog

logger = structlog.get_logger(__name__)
RESETS = ("daily", "weekly", "monthly")


class OpenRouterKeyError(Exception):
    """A failed key request: a safe ``reason``, message and HTTP status."""

    def __init__(self, reason: str, message: str, status: int) -> None:
        self.reason, self.message, self.status = reason, message, status
        super().__init__(message)


@dataclass(frozen=True)
class KeyUsage:
    """USD spend on one key; ``limit`` and ``remaining`` are None without a limit."""

    daily: float
    weekly: float
    monthly: float
    total: float
    limit: float | None
    remaining: float | None
    reset: str | None

    @classmethod
    def of(cls, data: dict[str, Any]) -> KeyUsage:
        def usd(name: str) -> float | None:
            value = data.get(name)
            return None if value is None else float(value)

        return cls(
            daily=usd("usage_daily") or 0.0,
            weekly=usd("usage_weekly") or 0.0,
            monthly=usd("usage_monthly") or 0.0,
            total=usd("usage") or 0.0,
            limit=usd("limit"),
            remaining=usd("limit_remaining"),
            reset=data.get("limit_reset"),
        )


def _unavailable(message: str) -> OpenRouterKeyError:
    return OpenRouterKeyError("model_key_unavailable", message, 502)


class OpenRouterKeys:
    def __init__(
        self, *, base_url: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._base = base_url.rstrip("/")
        self._transport = transport

    async def _call(
        self,
        operation: str,
        method: str,
        path: str,
        key: str,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=20, follow_redirects=False
            ) as client:
                response = await client.request(
                    method,
                    self._base + path,
                    json=body,
                    headers={"Authorization": f"Bearer {key}"},
                )
        except httpx.HTTPError:
            logger.warning("openrouter_key_request_failed", operation=operation)
            raise _unavailable("OpenRouter could not be reached.") from None
        logger.info(
            "openrouter_key_request",
            operation=operation,
            status=response.status_code,
            ms=round((time.monotonic() - started) * 1000),
        )
        if response.status_code in (401, 403):
            raise OpenRouterKeyError(
                "model_key_rejected", "OpenRouter rejected this key.", 422
            )
        if response.status_code == 404 and method == "DELETE":
            return {}
        if response.status_code not in (200, 201):
            raise _unavailable("OpenRouter returned an error.")
        try:
            payload = response.json()
        except ValueError:
            raise _unavailable("OpenRouter returned an unreadable reply.") from None
        if not isinstance(payload, dict):
            raise _unavailable("OpenRouter returned an unreadable reply.")
        return payload

    async def usage(self, key: str) -> KeyUsage:
        """The spend on this key; refuses a management key."""
        data = (await self._call("key_usage", "GET", "/key", key)).get("data")
        if not isinstance(data, dict):
            raise _unavailable("OpenRouter returned an unreadable reply.")
        if data.get("is_management_key") or data.get("is_provisioning_key"):
            raise OpenRouterKeyError(
                "model_key_rejected",
                "Paste an inference key, not a management key.",
                422,
            )
        return KeyUsage.of(data)

    async def create(
        self, management_key: str, *, name: str, limit_usd: float, reset: str | None
    ) -> tuple[str, str]:
        """A new key with a USD spend limit, as ``(key, hash)``. OpenRouter shows
        the key once, so the caller must store it straight away."""
        payload = await self._call(
            "key_create",
            "POST",
            "/keys",
            management_key,
            {"name": name, "limit": limit_usd, "limit_reset": reset},
        )
        try:
            return payload["key"], payload["data"]["hash"]
        except (KeyError, TypeError):
            raise _unavailable("OpenRouter returned an unreadable reply.") from None

    async def delete(self, management_key: str, key_hash: str) -> None:
        """Delete a key; one already gone counts as deleted."""
        await self._call("key_delete", "DELETE", f"/keys/{key_hash}", management_key)
