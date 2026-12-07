"""``OneCLIAgent.sandbox()``: a sandbox's settings for a credential you hold.

The port of node-sdk's test/held-credential.test.ts, through the public client
against a stub transport.
"""

from __future__ import annotations

import copy
import pickle
from typing import TYPE_CHECKING

import pytest

from onecli import AsyncOneCLI, AsyncOneCLIAgent, OneCLIApiError, OneCLIError, SandboxAgent
from tests._async.recording import record
from tests.stubs import json_answer, v2_error

if TYPE_CHECKING:
    from collections.abc import Callable

    import httpx2

    from tests.stubs import RecordedCall

pytestmark = pytest.mark.anyio

URL = "https://api.test"
# Made from parts, so no key-shaped text is in this file.
CRED = "_".join(["oc", "agent", "heldcredential0123456789"])

SELF: dict[str, object] = {
    "id": "agt_1",
    "name": "research-bot",
    "runtime": "linux",
    "provider": "boat",
    "expiresAt": "2026-12-07T13:00:00.000Z",
    "vault": {"id": "vlt_1", "name": "Personal"},
    "gateway": {"address": "gw.test:443", "scheme": "https"},
}


def me(*, max_retries: int | None = None) -> AsyncOneCLIAgent:
    return AsyncOneCLI.agent(credential=CRED, url=URL, max_retries=max_retries)


def answer(body: dict[str, object]) -> Callable[[RecordedCall], httpx2.Response]:
    def reply(call: RecordedCall) -> httpx2.Response:
        del call
        return json_answer(200, body)

    return reply


async def test_makes_one_call_and_answers_everything_the_sandbox_needs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = record(monkeypatch, answer(SELF))
    agent = await me().sandbox()
    assert [call.line for call in calls] == ["GET /v2/agents/me"]
    assert calls[0].headers["authorization"] == f"Bearer {CRED}"
    assert isinstance(agent, SandboxAgent)
    assert (agent.id, agent.name, agent.vault_id, agent.runtime, agent.provider) == (
        "agt_1",
        "research-bot",
        "vlt_1",
        "linux",
        "boat",
    )
    assert agent.expires_at == "2026-12-07T13:00:00.000Z"
    assert agent.credential == CRED
    env = agent.env
    assert env["ONECLI_AGENT_CREDENTIAL"] == CRED
    assert env["ONECLI_AGENT_ID"] == "agt_1"
    assert env["ONECLI_VAULT_ID"] == "vlt_1"
    assert env["ONECLI_API_HOST"] == URL
    assert env["HTTPS_PROXY"] == f"https://x:{CRED}@gw.test:443"
    assert env["NODE_EXTRA_CA_CERTS"] == "/tmp/onecli/gateway-ca.pem"
    assert env["SSL_CERT_FILE"] == "/tmp/onecli/ca-bundle.pem"
    assert "/v1/install/connect" in agent.setup_command
    assert CRED not in agent.setup_command
    assert agent.allow_hosts == ["gw.test", "api.test"]
    assert agent.base_url("api.example.com") == "https://gw.test/r/api.example.com"


async def test_puts_the_certificate_files_in_the_home_it_is_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record(monkeypatch, answer(SELF))
    agent = await me().sandbox(home="/home/user/.onecli/")
    assert agent.env["ONECLI_HOME"] == "/home/user/.onecli"
    assert agent.env["NODE_EXTRA_CA_CERTS"] == "/home/user/.onecli/gateway-ca.pem"


async def test_uses_onecli_api_host_the_way_a_connected_sandbox_has_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ONECLI_API_HOST", "https://host.test")
    monkeypatch.setenv("ONECLI_AGENT_CREDENTIAL", CRED)
    calls = record(monkeypatch, answer(SELF))
    agent = await AsyncOneCLI.agent().sandbox()
    assert len(calls) == 1
    assert agent.env["ONECLI_API_HOST"] == "https://host.test"
    assert agent.allow_hosts == ["gw.test", "host.test"]


@pytest.mark.parametrize("home", ["tmp", "/", "/tmp/../etc"])
async def test_refuses_a_bad_home_before_any_call(
    monkeypatch: pytest.MonkeyPatch, home: str
) -> None:
    calls = record(monkeypatch, answer(SELF))
    with pytest.raises(OneCLIError):
        await me().sandbox(home=home)
    assert calls == []


@pytest.mark.parametrize(
    "change",
    [
        {"gateway": None},
        {"gateway": {"address": "gw.test:443", "scheme": "ftp"}},
        {"gateway": {"address": "gw test:443", "scheme": "https"}},
        {"id": "agt_1; rm -rf /"},
        {"vault": None},
        {"vault": {"id": "$(id)", "name": "x"}},
    ],
    ids=[
        "no gateway",
        "a gateway that is not http or https",
        "a gateway address with a space",
        "an agent id that is not safe in a shell",
        "no vault",
        "a vault id that is not safe in a shell",
    ],
)
async def test_fails_at_the_call_when_the_answer_has(
    monkeypatch: pytest.MonkeyPatch, change: dict[str, object]
) -> None:
    record(monkeypatch, answer({**SELF, **change}))
    with pytest.raises(OneCLIError) as caught:
        await me().sandbox()
    assert CRED not in str(caught.value)


async def test_passes_the_refusal_on_with_the_credential_kept_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(call: RecordedCall) -> httpx2.Response:
        del call
        return json_answer(401, v2_error("unauthenticated", f"bad {CRED}"))

    record(monkeypatch, refuse)
    with pytest.raises(OneCLIApiError) as caught:
        await me(max_retries=0).sandbox()
    assert (caught.value.status_code, caught.value.code) == (401, "unauthenticated")
    assert CRED not in str(caught.value)


SHOWS: list[Callable[[SandboxAgent], str]] = [
    repr,
    str,
    lambda agent: f"{agent}",
    lambda agent: repr(vars(agent)),
    lambda agent: repr({"agent": agent}),
    lambda agent: repr(agent.gateway),
]


@pytest.mark.parametrize(
    "show",
    SHOWS,
    ids=["repr", "str", "f-string", "vars", "inside another object", "gateway"],
)
async def test_never_shows_the_credential_in(
    monkeypatch: pytest.MonkeyPatch, show: Callable[[SandboxAgent], str]
) -> None:
    record(monkeypatch, answer(SELF))
    assert CRED not in show(await me().sandbox())


async def test_repr_shows_the_fields_and_redacted_for_the_credential(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record(monkeypatch, answer(SELF))
    agent = await me().sandbox()
    assert repr(agent) == (
        "SandboxAgent(id='agt_1', name='research-bot', vault_id='vlt_1', "
        "runtime='linux', provider='boat', expires_at='2026-12-07T13:00:00.000Z', "
        "gateway=AgentGateway(address='gw.test:443', scheme='https'), "
        "credential='[redacted]')"
    )
    assert str(agent) == "SandboxAgent(agt_1)"
    with pytest.raises(TypeError, match="cannot be pickled"):
        pickle.dumps(agent)
    with pytest.raises(TypeError, match="cannot be pickled"):
        copy.deepcopy(agent)


async def test_cannot_disconnect_the_agent_only_a_person_can(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record(monkeypatch, answer(SELF))
    agent = await me().sandbox()
    assert not hasattr(agent, "disconnect")
    assert not hasattr(agent, "__aexit__")
    assert not hasattr(agent, "__exit__")


async def test_hands_out_a_copy_of_env_and_of_the_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record(monkeypatch, answer(SELF))
    agent = await me().sandbox()
    first = agent.env
    first["HTTPS_PROXY"] = "changed"
    assert agent.env["HTTPS_PROXY"] == f"https://x:{CRED}@gw.test:443"
    gateway = agent.gateway
    gateway.address = "evil.test:443"
    assert agent.gateway.address == "gw.test:443"
