"""Fixtures shared across the backend unit suite."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator

    from aleph.config import Settings


@pytest.fixture(autouse=True)
def default_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run every unit test against ``Settings`` defaults, not the local environment.

    Orbs and dev machines keep a ``.env`` (copied from ``.env.example``) for the
    integration suite, and the shell may export the same variables; either would
    leak values such as ``OIDC_API_AUDIENCE`` or ``LOG_FORMAT`` into unit tests.
    This stops ``Settings()`` from reading the dotenv, removes every settings
    variable from the environment, and resets the live ``config.settings``
    singleton (already built from ``.env`` at import) to the defaults. Tests can
    still ``monkeypatch.setenv`` or ``setattr`` on top; all of it is undone after.
    """
    from aleph.config import Settings
    from aleph.config import settings as live_settings

    monkeypatch.setitem(Settings.model_config, "env_file", None)
    fields = set(Settings.model_fields)
    for name in list(os.environ):
        if name.lower() in fields:
            monkeypatch.delenv(name)
    defaults = Settings()
    for name in fields:
        monkeypatch.setattr(live_settings, name, getattr(defaults, name))


@pytest.fixture
def restored_live_settings() -> Iterator[Settings]:
    """The live ``config.settings`` singleton, put back after the test.

    ``scripts/e2e_backend.create_stub_app`` — the factory the Playwright harness
    boots — mutates the module-level singleton *in place*, so any test that boots
    it has to restore it: an escaped ``stub`` would silently reconfigure the rest
    of this worker's tests. The whole singleton is snapshotted rather than the
    handful of fields under assertion, so whatever fields the factory grows next
    are restored too.
    """
    from aleph.config import settings as live_settings
    from aleph.services.notifications import notification_service

    snapshot = live_settings.model_dump()
    sender = notification_service.sender
    try:
        yield live_settings
    finally:
        for name, value in snapshot.items():
            setattr(live_settings, name, value)
        notification_service.sender = sender
