"""OpenRouter model resolution seam (TDD §5.3, D4; ticket AL-030).

A thin factory, not a client — pydantic-ai's ``OpenRouterProvider`` owns the
protocol. This service owns what pydantic-ai can't: building
``OpenAIChatModel(id, provider=OpenRouterProvider)`` from *our* config, **caching
built models per id** so each doesn't leak a fresh ``httpx.AsyncClient`` pool per
request (habagou's documented rationale — the provider owns the pool, so identity
matters), picker display labels, and **resolving the ``stub`` id** to the
deterministic test model (``services/stub_model.py``, §12).

It also preserves the layering rule: agents bind no model, so the binding lives
here in ``services/`` (which may import config), never in ``agents/``.

**Whose key pays (docs/model-keys.md).** A model is built with the key bound by
:func:`use_model_key` in the current context, or with the shared
``OPENROUTER_API_KEY`` when nothing is bound. ``services/model_keys.py`` binds
a learner's own key around each model call when their ``model_keys`` flag is
on, or binds a :class:`ModelKeyRequiredError` when they have none, so the call
fails instead of silently billing the shared key. The stub never needs a key.
"""

from __future__ import annotations

import contextlib
import hashlib
from contextvars import ContextVar
from typing import TYPE_CHECKING

from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openrouter import OpenRouterProvider

from aleph.config import STUB_MODEL_ID, settings
from aleph.services.stub_model import build_stub_model

if TYPE_CHECKING:
    from collections.abc import Iterator

    from pydantic import SecretStr
    from pydantic_ai.models import Model

# Keyed on (model id, SHA-256 of the API key) so tests that flip configuration
# get a matching model, and each learner's key gets its own HTTP pool. Cleared
# past ``_MAX_CACHED`` so rotated keys cannot accumulate.
_model_cache: dict[tuple[str, str], OpenAIChatModel] = {}
_MAX_CACHED = 64


class ModelKeyRequiredError(Exception):
    """This learner's model calls need their own key and none can be used.

    The message is safe to show: it never carries a key.
    """


# The key the current context's model calls run on: a learner's key, an error
# to raise instead of running, or ``None`` for the shared key.
_bound_key: ContextVar[SecretStr | ModelKeyRequiredError | None] = ContextVar(
    "model_key", default=None
)


@contextlib.contextmanager
def use_model_key(
    key: SecretStr | ModelKeyRequiredError | None,
) -> Iterator[None]:
    """Build models inside this block with ``key`` (see the module docstring)."""
    token = _bound_key.set(key)
    try:
        yield
    finally:
        _bound_key.reset(token)


def _api_key() -> str:
    bound = _bound_key.get()
    if isinstance(bound, ModelKeyRequiredError):
        raise bound
    return settings.openrouter_api_key if bound is None else bound.get_secret_value()


# Display names for the admin model picker (§5.3). Ids outside this map fall back
# to the raw OpenRouter id — accurate if less pretty, never a blocker.
_MODEL_LABELS = {
    "openai/gpt-6-luna": "GPT-6 Luna",
    "openai/gpt-6.2-sol": "GPT-6.2 Sol",
    "anthropic/claude-haiku-5.5": "Claude Haiku 5.5",
    "anthropic/claude-sonnet-5.5": "Claude Sonnet 5.5",
    "anthropic/claude-opus-5.5": "Claude Opus 5.5",
    STUB_MODEL_ID: "Deterministic stub (CI/e2e)",
}


def model_label(model_id: str) -> str:
    """Human-readable picker label for an OpenRouter model id."""
    return _MODEL_LABELS.get(model_id, model_id)


def build_openrouter_model(model_name: str) -> OpenAIChatModel:
    """Return a cached OpenRouter-backed model for ``model_name``.

    Constructing the model performs no network I/O; the request happens when an
    agent runs. Callers gate on configuration (an API key) before running. The
    key is the one bound by :func:`use_model_key`, else the shared key.
    """
    api_key = _api_key()
    key = (model_name, hashlib.sha256(api_key.encode()).hexdigest())
    model = _model_cache.get(key)
    if model is None:
        if len(_model_cache) >= _MAX_CACHED:
            _model_cache.clear()
        model = OpenAIChatModel(
            model_name,
            provider=OpenRouterProvider(api_key=api_key),
        )
        _model_cache[key] = model
    return model


def resolve_model(model_id: str) -> Model:
    """Resolve a configured model id to a runnable pydantic-ai model.

    The ``stub`` id (TDD §12/D9) resolves to the deterministic
    :class:`~pydantic_ai.models.function.FunctionModel`; every other id resolves
    to a cached OpenRouter-backed :class:`OpenAIChatModel`. The production guard
    that forbids ``stub`` lives in ``config.py`` (fails fast at startup), so this
    resolver trusts the id it is handed.

    ``build_stub_model`` is itself cached (``functools.cache``), so repeated
    ``resolve_model("stub")`` calls return the same instance — identity, like
    the OpenRouter models.
    """
    if model_id == STUB_MODEL_ID:
        return build_stub_model()
    return build_openrouter_model(model_id)
