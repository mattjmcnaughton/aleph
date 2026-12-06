"""Which clients Aleph's OAuth server accepts, and where it lets them return.

The documents are the real MCP clients' Client ID Metadata Documents, as
published on 2026-12-03 (trimmed to the fields Aleph reads), each paired with
a redirect URI that client really sends. A change that stops any of them
connecting, or that lets a client send the browser somewhere unsafe, fails
here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from aleph.services.oauth import OAuthError, redirect_allowed, resolve_client

if TYPE_CHECKING:
    from collections.abc import Mapping

# (metadata document, a redirect URI the client sends)
KNOWN_CLIENTS: dict[str, tuple[dict[str, Any], str]] = {
    "Claude": (
        {
            "client_id": "https://claude.ai/oauth/mcp-oauth-client-metadata",
            "client_name": "Claude",
            "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
            "token_endpoint_auth_method": "none",
        },
        "https://claude.ai/api/mcp/auth_callback",
    ),
    "Claude Code": (
        {
            "client_id": "https://claude.ai/oauth/claude-code-client-metadata",
            "client_name": "Claude Code",
            "redirect_uris": ["http://localhost/callback", "http://127.0.0.1/callback"],
            "token_endpoint_auth_method": "none",
        },
        "http://localhost:51234/callback",
    ),
    "Amp": (
        {
            "client_id": "https://ampcode.com/oauth/client-metadata.json",
            "client_name": "Amp",
            "redirect_uris": ["https://ampcode.com/auth/mcp/callback"],
            "token_endpoint_auth_method": "none",
        },
        "https://ampcode.com/auth/mcp/callback",
    ),
    # Prefers private_key_jwt but can use none, the only method Aleph offers.
    "ChatGPT": (
        {
            "client_id": "https://chatgpt.com/oauth/client.json",
            "client_name": "ChatGPT",
            "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
            "token_endpoint_auth_method": "private_key_jwt",
            "token_endpoint_auth_methods_supported": ["none", "private_key_jwt"],
        },
        "https://chatgpt.com/connector_platform_oauth_redirect",
    ),
    "Codex": (
        {
            "client_id": "https://chatgpt.com/oauth/codex/client.json",
            "client_name": "Codex",
            "redirect_uris": ["http://127.0.0.1/callback", "http://localhost/callback"],
            "token_endpoint_auth_method": "none",
        },
        "http://127.0.0.1:1455/callback",
    ),
    "VS Code": (
        {
            "client_id": "https://vscode.dev/oauth/client-metadata.json",
            "client_name": "Visual Studio Code",
            "redirect_uris": ["http://127.0.0.1:33418/", "https://vscode.dev/redirect"],
            "token_endpoint_auth_method": "none",
        },
        "http://127.0.0.1:33419/",
    ),
    "Cursor": (
        {
            "client_id": "https://cursor.com/oauth/mcp-client.json",
            "client_name": "Cursor",
            "redirect_uris": [
                "https://www.cursor.com/agents/mcp/oauth/callback",
                "http://localhost:8787/callback",
            ],
            "token_endpoint_auth_method": "none",
        },
        "http://localhost:8787/callback",
    ),
}

CLIENT_ID = "https://client.example/oauth/metadata.json"


class DictFetcher:
    def __init__(self, doc: Mapping[str, Any]) -> None:
        self.doc = doc

    async def fetch(self, url: str) -> Mapping[str, Any]:
        return self.doc


@pytest.mark.anyio
@pytest.mark.parametrize("name", KNOWN_CLIENTS)
async def test_published_mcp_clients_connect_with_their_real_redirects(
    name: str,
) -> None:
    doc, redirect = KNOWN_CLIENTS[name]
    client = await resolve_client(DictFetcher(doc), doc["client_id"])
    assert client.client_name == doc["client_name"]
    assert redirect_allowed(client, redirect)


@pytest.mark.anyio
async def test_a_client_that_can_only_authenticate_is_refused() -> None:
    doc = {
        "client_id": CLIENT_ID,
        "redirect_uris": ["https://client.example/cb"],
        "token_endpoint_auth_method": "private_key_jwt",
        "token_endpoint_auth_methods_supported": ["private_key_jwt"],
    }
    with pytest.raises(OAuthError):
        await resolve_client(DictFetcher(doc), CLIENT_ID)


UNSAFE = [
    "javascript:alert(document.cookie)//",
    "JavaScript:alert(1)",
    " javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
    "http://client.example/cb",  # plain http off this device
    "https://claude.ai@evil.example/cb",  # reads as claude.ai on the consent page
    "https://client.example/cb#frag",
    "com.example.app:/cb",  # private-use schemes are not offered
    "https://[::1/cb",
]


@pytest.mark.anyio
@pytest.mark.parametrize("uri", UNSAFE)
async def test_unsafe_redirect_uris_are_never_allowed(uri: str) -> None:
    doc = {"client_id": CLIENT_ID, "redirect_uris": [uri, "https://client.example/ok"]}
    client = await resolve_client(DictFetcher(doc), CLIENT_ID)
    assert client.redirect_uris == ("https://client.example/ok",)
    assert not redirect_allowed(client, uri)

    only_unsafe = {"client_id": CLIENT_ID, "redirect_uris": [uri]}
    with pytest.raises(OAuthError) as raised:
        await resolve_client(DictFetcher(only_unsafe), CLIENT_ID)
    assert raised.value.error == "invalid_client"


@pytest.mark.anyio
async def test_a_loopback_redirect_still_needs_its_listed_host_and_path() -> None:
    doc = {"client_id": CLIENT_ID, "redirect_uris": ["http://127.0.0.1/callback"]}
    client = await resolve_client(DictFetcher(doc), CLIENT_ID)
    assert redirect_allowed(client, "http://127.0.0.1:9/callback")
    assert not redirect_allowed(client, "http://localhost:9/callback")
    assert not redirect_allowed(client, "http://127.0.0.1:9/other")
    assert not redirect_allowed(client, "http://127.0.0.1:9/callback#x")
