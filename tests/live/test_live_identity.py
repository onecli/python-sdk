"""Live test of the identity part, with an auth key of a vault's identity.

The port of the identity block of node-sdk's test/live/live.test.ts: the same
cases in the same order. Skipped unless ONECLI_LIVE_URL and
ONECLI_LIVE_AUTH_KEY are set. It starts one agent session with no service and
ends it. Run::

    ONECLI_LIVE_URL=... ONECLI_LIVE_AUTH_KEY=... uv run pytest tests/live --no-cov

``test_live.py`` has the owner part's cases, which make an identity and an
auth key of their own. The sync client is used: the async one runs the same
code over another transport.
"""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import httpx2
import pytest

from onecli import AgentSession, OneCLI, OneCLIError, OneCLIIdentity

if TYPE_CHECKING:
    from collections.abc import Iterator

URL = os.environ.get("ONECLI_LIVE_URL", "")
AUTH_KEY = os.environ.get("ONECLI_LIVE_AUTH_KEY", "")
FORBIDDEN = 403

pytestmark = pytest.mark.skipif(
    not (URL and AUTH_KEY),
    reason="set ONECLI_LIVE_URL and ONECLI_LIVE_AUTH_KEY to run the identity part's live test",
)


@pytest.fixture(scope="module")
def identity() -> Iterator[OneCLIIdentity]:
    with OneCLI.identity(auth_key=AUTH_KEY, url=URL) as own:
        yield own


def test_me_answers_the_identity_its_organization_and_the_calling_auth_key(
    identity: OneCLIIdentity,
) -> None:
    me = identity.me()
    assert (me.identity.kind, me.identity.paused, me.identity.can_change) == ("vault", False, False)
    assert isinstance(me.identity.vault_id, str)
    assert isinstance(me.organization.id, str)
    assert datetime.fromisoformat(me.auth_key.expires_at) > datetime.now(UTC)
    assert AUTH_KEY not in f"{me!r} {me.model_dump_json()}"


def test_starts_a_session_on_its_own_vault_with_no_vault_named_and_ends_it(
    identity: OneCLIIdentity,
) -> None:
    own = identity.me().identity
    assert [v.id for v in identity.vaults.list().data] == [own.vault_id]
    # No service: the session proves the start, and can reach nothing.
    session = identity.agent_sessions.create(
        services=[], name=f"sdk-live-py-{int(time.time() * 1000):x}"
    )
    try:
        assert type(session) is AgentSession
        assert session.vault_id == own.vault_id
        starter = session.started_by
        assert starter is not None
        assert starter.via == "identity"
        assert starter.identity is not None
        assert starter.identity.id == own.id
        assert identity.agent_sessions.get(session.id).status == "live"
    finally:
        session.end()
    assert identity.agent_sessions.get(session.id).status == "ended"


def test_a_managing_call_answers_403_and_the_owner_part_refuses_the_auth_key_before_any_call() -> (
    None
):
    # Sent by hand: the SDK's identity part has no managing call.
    refused = httpx2.post(
        f"{URL}/v2/vaults",
        headers={"Authorization": f"Bearer {AUTH_KEY}"},
        json={"name": "sdk-live-never-made"},
        timeout=30.0,
    )
    assert refused.status_code == FORBIDDEN
    assert "identity_not_allowed" in refused.text
    with pytest.raises(OneCLIError, match=r"OneCLI\.identity\(\)"):
        OneCLI(key=AUTH_KEY, url=URL)
