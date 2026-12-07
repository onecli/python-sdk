"""Live test against a real OneCLI API.

The port of node-sdk's test/live/live.test.ts. Skipped unless ONECLI_LIVE_URL
and ONECLI_LIVE_KEY are set. ONECLI_LIVE_KEY_OTHER, when set, is a managing key
of another organization, to prove it cannot see what this test makes.

It makes one vault, one API key item and two agents, and deletes them all when
the module ends, proving each is gone (404). Run::

    ONECLI_LIVE_URL=... ONECLI_LIVE_KEY=... uv run pytest tests/live --no-cov

The tests run in file order and share what the first ones make. The sync client
is used: the async one runs the same code over another transport.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from urllib.parse import parse_qs

import httpx2
import pytest
from pydantic_core import to_jsonable_python

from onecli import ConnectedAgent, OneCLI, OneCLIApiError, OneCLIError, SandboxAgent
from onecli.types import HeaderInjection, Item, Vault

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

URL = os.environ.get("ONECLI_LIVE_URL", "")
KEY = os.environ.get("ONECLI_LIVE_KEY", "")
OTHER_KEY = os.environ.get("ONECLI_LIVE_KEY_OTHER", "")
NOT_FOUND = 404

pytestmark = pytest.mark.skipif(
    not (URL and KEY), reason="set ONECLI_LIVE_URL and ONECLI_LIVE_KEY to run the live test"
)


@dataclass
class Made:
    """What the tests make, for the later tests and the cleanup."""

    tag: str
    vault: Vault | None = None
    item: Item | None = None
    agent: ConnectedAgent | None = None
    sandbox_agent: ConnectedAgent | None = None
    cleanup: list[str] = field(default_factory=list[str])


def status_of(call: Callable[[], object]) -> int:
    """200 when the call answers, else the status of its OneCLIApiError."""
    try:
        call()
    except OneCLIApiError as error:
        return error.status_code
    return 200


def as_json(value: object) -> str:
    """The value as JSON, the way node-sdk's test reads it with JSON.stringify."""
    return json.dumps(to_jsonable_python(value, by_alias=True))


def quietly(call: Callable[[], object]) -> None:
    """Run a cleanup step whose failure the 404 check after it will show."""
    with contextlib.suppress(OneCLIError):
        call()


@pytest.fixture(scope="module")
def oc() -> Iterator[OneCLI]:
    with OneCLI(key=KEY, url=URL) as client:
        yield client


@pytest.fixture(scope="module")
def raw() -> Iterator[httpx2.Client]:
    """A plain HTTP client, for the calls the SDK does not make."""
    with httpx2.Client(timeout=30.0) as client:
        yield client


@pytest.fixture(scope="module")
def made(oc: OneCLI) -> Iterator[Made]:
    made = Made(tag=f"sdk-live-py-{int(time.time() * 1000):x}")
    yield made
    if made.sandbox_agent is not None:
        sandbox_agent = made.sandbox_agent
        quietly(sandbox_agent.disconnect)
        assert status_of(lambda: oc.agents.get(sandbox_agent.id)) == NOT_FOUND
        made.cleanup.append(f"sandbox agent {sandbox_agent.id}: 404")
    if made.agent is not None:
        agent = made.agent
        quietly(lambda: oc.agents.disconnect(agent.id))
        assert status_of(lambda: oc.agents.get(agent.id)) == NOT_FOUND
        made.cleanup.append(f"agent {agent.id}: 404")
    if made.item is not None:
        item = made.item
        quietly(lambda: oc.items.delete(item.id))
        quietly(lambda: oc.items.delete(item.id, destroy=True))
        assert status_of(lambda: oc.items.get(item.id)) == NOT_FOUND
        made.cleanup.append(f"item {item.id}: 404")
    if made.vault is not None:
        vault = made.vault
        quietly(lambda: oc.vaults.delete(vault.id))
        assert status_of(lambda: oc.vaults.get(vault.id)) == NOT_FOUND
        assert [v.id for v in oc.vaults.iterate(q=made.tag)] == []
        made.cleanup.append(f"vault {vault.id}: 404, none named {made.tag} left")
    print("live cleanup:\n  " + "\n  ".join(made.cleanup))  # noqa: T201 - the report of the run


def test_health_answers(oc: OneCLI) -> None:
    assert oc.health().status == "ok"


def test_makes_a_vault_a_key_item_and_an_agent_with_an_expiry(oc: OneCLI, made: Made) -> None:
    vault = made.vault = oc.vaults.create(name=made.tag)
    assert oc.vaults.get(vault.id).agent_count == 0
    assert vault.name == made.tag

    item = made.item = oc.items.create(
        vault.id,
        kind="api_key",
        name=f"{made.tag}-key",
        value=f"live-test-value-{made.tag}",
        host_pattern="httpbin.org",
        injection_config=HeaderInjection(header_name="X-Live-Test"),
    )
    assert item.kind == "api_key"
    assert "live-test-value" not in as_json(oc.items.get(item.id))
    assert item.id in [i.id for i in oc.items.list(vault.id).data]

    assert oc.items.set_permissions(item.id, item="allow").item == "allow"

    agent = made.agent = oc.agents.create(
        vault_id=vault.id,
        name=f"{made.tag}-agent",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    assert agent.credential.startswith("oc_agent_")
    assert agent.vault_id == vault.id
    assert isinstance(agent.gateway.address, str)
    assert agent.id in [a.id for a in oc.agents.list(vault=vault.id).data]


def test_the_agent_part_sees_its_vault_and_its_item_never_a_value(made: Made) -> None:
    agent, vault, item = made.agent, made.vault, made.item
    assert agent is not None, "setup failed"
    assert vault is not None, "setup failed"
    assert item is not None, "setup failed"
    with OneCLI.agent(credential=agent.credential, url=URL) as me:
        status = me.status()
        assert status.id == agent.id
        assert status.vault.id == vault.id
        assert status.gateway == agent.gateway

        items = me.items().data
        assert [i.id for i in items] == [item.id]
        assert "live-test-value" not in as_json(items)

        assert me.check("GET", "https://httpbin.org/get").decision in {"allowed", "unknown"}
        assert me.check("GET", "https://api.github.com/user").decision in {"no_item", "unknown"}

        request = me.request("github")
        assert request.path.startswith(f"/w/{vault.id}/connections?")
        query = parse_qs(request.path.partition("?")[2])
        assert query.get("connect") == ["github"]
        assert query.get("agent_id") == [agent.id]
        assert me.request("api.example.com").path == f"/w/{vault.id}"


def test_the_agent_credential_cannot_reach_an_owner_call(made: Made, raw: httpx2.Client) -> None:
    agent = made.agent
    assert agent is not None, "setup failed"
    # The client refuses it before any call. Prove the server refuses it too.
    answer = raw.get(f"{URL}/v2/vaults", headers={"Authorization": f"Bearer {agent.credential}"})
    assert answer.status_code in {401, 403}


def test_finds_a_vault_by_its_exact_name_and_says_so_when_none_has_it(
    oc: OneCLI, made: Made
) -> None:
    vault = made.vault
    assert vault is not None, "setup failed"
    assert oc.vaults.get_by_name(made.tag).id == vault.id
    with pytest.raises(OneCLIError):
        oc.vaults.get_by_name(f"{made.tag}-no-such-vault")


def test_an_agent_for_a_sandbox_has_everything_the_sandbox_needs(
    oc: OneCLI, made: Made, raw: httpx2.Client
) -> None:
    vault = made.vault
    assert vault is not None, "setup failed"
    sandbox_agent = oc.agents.create(
        vault_name=made.tag, ttl_seconds=300, provider="sdk-live", kind="test"
    )
    assert isinstance(sandbox_agent, ConnectedAgent)
    made.sandbox_agent = sandbox_agent
    assert sandbox_agent.vault_id == vault.id
    assert sandbox_agent.expires_at is not None
    ends = datetime.fromisoformat(sandbox_agent.expires_at)
    lives_for = (ends - datetime.now(UTC)).total_seconds()
    assert 290 < lives_for < 330

    # What can be printed holds no credential.
    credential = sandbox_agent.credential
    for shown in (repr(sandbox_agent), str(sandbox_agent), repr(vars(sandbox_agent))):
        assert credential not in shown
    assert credential not in sandbox_agent.setup_command
    assert sandbox_agent.env["ONECLI_AGENT_CREDENTIAL"] == credential
    assert sandbox_agent.env["ONECLI_API_HOST"] == URL

    # The SDK builds the environment itself. The served connect script writes
    # its own copy: every name it exports must be one the SDK gives too.
    script = raw.get(f"{URL}/v1/install/connect").text
    script_names = set(re.findall(r'say "export ([A-Za-z_]+)=', script))
    assert len(script_names) >= 15
    assert script_names <= set(sandbox_agent.env)
    # The setup command gives the script these two, so the files land where the environment points.
    assert "ONECLI_HOME" in script
    assert "ONECLI_PROFILE" in script


def test_a_credential_you_hold_gives_the_same_sandbox_settings(made: Made) -> None:
    sandbox_agent = made.sandbox_agent
    assert sandbox_agent is not None, "setup failed"
    with OneCLI.agent(credential=sandbox_agent.credential, url=URL) as me:
        held = me.sandbox()
    assert isinstance(held, SandboxAgent)
    assert not isinstance(held, ConnectedAgent)
    assert (held.id, held.vault_id) == (sandbox_agent.id, sandbox_agent.vault_id)
    assert held.env == sandbox_agent.env
    assert held.allow_hosts == sandbox_agent.allow_hosts
    assert held.setup_command == sandbox_agent.setup_command
    assert held.base_url("httpbin.org") == sandbox_agent.base_url("httpbin.org")
    assert sandbox_agent.credential not in repr(held)


def test_the_gateway_takes_the_address_form_with_the_credential_and_refuses_it_without(
    made: Made, raw: httpx2.Client
) -> None:
    sandbox_agent = made.sandbox_agent
    assert sandbox_agent is not None, "setup failed"
    assert made.item is not None, "setup failed"
    base = sandbox_agent.base_url("httpbin.org")
    bare = raw.get(f"{base}/headers")
    assert bare.status_code == 401
    assert bare.headers.get("x-onecli-decision") == "unauthenticated"

    signed = {"Authorization": f"Bearer {sandbox_agent.credential}"}
    answer = raw.get(f"{base}/headers", headers=signed)
    # A new agent can take a moment to reach the gateway.
    for _ in range(5):
        if answer.status_code != 401:
            break
        time.sleep(2)
        answer = raw.get(f"{base}/headers", headers=signed)
    # The gateway let the call through: it adds this header only when it refuses one.
    assert answer.headers.get("x-onecli-decision") is None
    # httpbin.org echoes the headers it got. It is not ours, so only a good answer is read.
    if answer.status_code == 200:
        assert f"live-test-value-{made.tag}" in answer.text
        assert sandbox_agent.credential not in answer.text


def test_disconnect_is_safe_to_call_twice_and_the_agent_is_gone(oc: OneCLI, made: Made) -> None:
    sandbox_agent = made.sandbox_agent
    assert sandbox_agent is not None, "setup failed"
    sandbox_agent.disconnect()
    sandbox_agent.disconnect()
    assert status_of(lambda: oc.agents.get(sandbox_agent.id)) == NOT_FOUND


@pytest.mark.skipif(not OTHER_KEY, reason="set ONECLI_LIVE_KEY_OTHER to run it")
def test_another_organizations_key_cannot_see_what_this_test_made(made: Made) -> None:
    vault, item, agent = made.vault, made.item, made.agent
    assert vault is not None, "setup failed"
    assert item is not None, "setup failed"
    assert agent is not None, "setup failed"
    with OneCLI(key=OTHER_KEY, url=URL) as other:
        assert status_of(lambda: other.vaults.get(vault.id)) == NOT_FOUND
        assert status_of(lambda: other.items.get(item.id)) == NOT_FOUND
        assert status_of(lambda: other.agents.get(agent.id)) == NOT_FOUND
