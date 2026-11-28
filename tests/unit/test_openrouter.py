"""Unit tests for the OpenRouter resolution seam (TDD §5.3, ticket AL-030).

New file (AL-030). Covers picker labels, per-id caching (no per-request httpx
pools), and resolution of the ``stub`` id to the deterministic FunctionModel.
"""

from __future__ import annotations

import pytest
from pydantic import SecretStr
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.openai import OpenAIChatModel

from aleph.config import STUB_MODEL_ID
from aleph.services import openrouter
from aleph.services.openrouter import (
    ModelKeyRequiredError,
    build_openrouter_model,
    model_label,
    resolve_model,
    use_model_key,
)


def test_model_label_maps_known_ids() -> None:
    assert model_label("openai/gpt-6-luna") == "GPT-6 Luna"
    assert model_label("openai/gpt-6.2-sol") == "GPT-6.2 Sol"
    assert model_label("anthropic/claude-sonnet-5.5") == "Claude Sonnet 5.5"


def test_model_label_falls_back_to_the_id() -> None:
    assert model_label("someone/unmapped-model") == "someone/unmapped-model"


def test_builder_caches_per_model_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(openrouter, "_model_cache", {})

    with use_model_key(SecretStr("sk-or-test")):
        first = build_openrouter_model("anthropic/claude-sonnet-5.5")
        second = build_openrouter_model("openai/gpt-6.2-sol")
        again = build_openrouter_model("anthropic/claude-sonnet-5.5")

    # Distinct ids get distinct models; the same id reuses the cached instance
    # (the provider owns an httpx pool, so identity matters, not just equality).
    assert first is not second
    assert first is again
    assert first.model_name == "anthropic/claude-sonnet-5.5"
    assert second.model_name == "openai/gpt-6.2-sol"


def test_resolve_model_returns_cached_openrouter_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(openrouter, "_model_cache", {})

    with use_model_key(SecretStr("sk-or-test")):
        first = resolve_model("anthropic/claude-sonnet-5.5")
        again = resolve_model("anthropic/claude-sonnet-5.5")

    assert isinstance(first, OpenAIChatModel)
    assert first is again


def test_resolve_model_returns_the_stub_function_model() -> None:
    model = resolve_model(STUB_MODEL_ID)
    assert isinstance(model, FunctionModel)


def test_resolve_stub_is_the_same_instance_each_time() -> None:
    # "Same id twice -> same model instance" also holds for the stub.
    assert resolve_model(STUB_MODEL_ID) is resolve_model(STUB_MODEL_ID)


def test_each_key_gets_its_own_model_and_none_bound_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """There is no shared key: a model is built only inside a key's block."""
    monkeypatch.setattr(openrouter, "_model_cache", {})
    with use_model_key(SecretStr("sk-or-learner-a")):
        a = build_openrouter_model("openai/gpt-6-luna")
    with use_model_key(SecretStr("sk-or-learner-b")):
        b = build_openrouter_model("openai/gpt-6-luna")
    assert a is not b
    assert (a.client.api_key, b.client.api_key) == (
        "sk-or-learner-a",
        "sk-or-learner-b",
    )
    with pytest.raises(ModelKeyRequiredError):
        build_openrouter_model("openai/gpt-6-luna")
    # The stub bills nobody, so it never needs a key.
    assert isinstance(resolve_model(STUB_MODEL_ID), FunctionModel)
