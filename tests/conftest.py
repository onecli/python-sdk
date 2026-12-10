"""Fixtures every test shares."""

from __future__ import annotations

import pytest

# The settings a client reads from the environment. Each test starts with all
# of them empty, which the SDK reads as unset, as node-sdk's tests do.
ENV_NAMES = (
    "ONECLI_API_KEY",
    "ONECLI_AUTH_KEY",
    "ONECLI_URL",
    "ONECLI_AGENT_TOKEN",
    "ONECLI_API_HOST",
    "ONECLI_PROJECT_ID",
)


@pytest.fixture(autouse=True)
def _empty_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.setenv(name, "")


@pytest.fixture(params=["asyncio", "trio"])
def anyio_backend(request: pytest.FixtureRequest) -> str:
    """Every async test runs on both event loops anyio supports."""
    return str(request.param)
