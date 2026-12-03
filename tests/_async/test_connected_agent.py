"""The agent that ``agents.create`` answers.

The port of node-sdk's test/connected-agent.test.ts. Two disconnects at the
same moment are in tests/test_together.py.
"""

from __future__ import annotations

import copy
import logging
import pickle
from typing import TYPE_CHECKING

import pytest

from onecli import AsyncConnectedAgent, OneCLIApiError, OneCLIError
from onecli._wire import decode
from onecli.types import AgentGateway, CreatedAgent

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

pytestmark = pytest.mark.anyio

# Made from parts, so no key-shaped text is in this file.
CRED = "_".join(["oc", "agent", "connected0123456789"])

CREATED = {
    "id": "agt_1",
    "name": "box",
    "vaultId": "vlt_1",
    "runtime": "linux",
    "provider": "e2b",
    "kind": "claude",
    "createdAt": "2026-12-02T12:00:00.000Z",
    "expiresAt": "2026-12-02T13:00:15.000Z",
    "gateway": {"address": "gateway.onecli.sh:443", "scheme": "https"},
    "credential": CRED,
}


def api_error(status_code: int) -> OneCLIApiError:
    return OneCLIApiError(
        f"status {status_code}",
        url="https://api.onecli.sh/v2/agents/agt_1",
        status_code=status_code,
        code="x",
        details=[],
        request_id=None,
        retry_after=None,
    )


class Disconnects:
    """A disconnect that records the ids and fails as told."""

    def __init__(self, *failures: Exception | None) -> None:
        self.ids: list[str] = []
        self._failures = list(failures)

    async def __call__(self, agent_id: str) -> None:
        self.ids.append(agent_id)
        failure = self._failures.pop(0) if self._failures else None
        if failure is not None:
            raise failure


def make(
    disconnect: Disconnects | None = None, answer: Mapping[str, object] | None = None
) -> AsyncConnectedAgent:
    created = decode(CreatedAgent, CREATED if answer is None else answer)
    return AsyncConnectedAgent(
        created,
        api_url="https://api.onecli.sh",
        home="/tmp/onecli",
        disconnect=Disconnects() if disconnect is None else disconnect,
    )


class TestTheAgentAgentsCreateAnswers:
    def test_has_the_servers_fields(self) -> None:
        agent = make()
        assert (agent.id, agent.name, agent.vault_id, agent.runtime) == (
            "agt_1",
            "box",
            "vlt_1",
            "linux",
        )
        assert (agent.provider, agent.kind) == ("e2b", "claude")
        assert agent.created_at == "2026-12-02T12:00:00.000Z"
        assert agent.expires_at == "2026-12-02T13:00:15.000Z"
        assert agent.gateway == AgentGateway(address="gateway.onecli.sh:443", scheme="https")
        assert agent.credential == CRED

    def test_gives_the_sandbox_its_environment_the_setup_line_and_the_hosts(self) -> None:
        agent = make()
        env = agent.env
        assert env["ONECLI_AGENT_CREDENTIAL"] == CRED
        assert env["HTTPS_PROXY"] == f"https://x:{CRED}@gateway.onecli.sh:443"
        assert env["ONECLI_API_HOST"] == "https://api.onecli.sh"
        assert env["ONECLI_AGENT_ID"] == "agt_1"
        assert env["NODE_EXTRA_CA_CERTS"] == "/tmp/onecli/gateway-ca.pem"
        assert "/v1/install/connect" in agent.setup_command
        assert CRED not in agent.setup_command
        assert agent.allow_hosts == ["gateway.onecli.sh", "api.onecli.sh"]
        assert agent.base_url("api.example.com") == "https://gateway.onecli.sh/r/api.example.com"

    def test_hands_out_a_copy_of_env_each_time(self) -> None:
        agent = make()
        first = agent.env
        first["HTTPS_PROXY"] = "changed"
        del first["ONECLI_AGENT_CREDENTIAL"]
        assert agent.env["HTTPS_PROXY"] == f"https://x:{CRED}@gateway.onecli.sh:443"
        assert agent.env["ONECLI_AGENT_CREDENTIAL"] == CRED

    def test_does_not_let_the_gateway_be_changed(self) -> None:
        agent = make()
        seen = agent.gateway
        seen.address = "evil.test:1"
        assert agent.gateway.address == "gateway.onecli.sh:443"
        assert "evil" not in agent.env["HTTPS_PROXY"]

    async def test_can_still_be_made_and_disconnected_with_no_gateway(self) -> None:
        disconnect = Disconnects()
        odd = {k: v for k, v in CREATED.items() if k != "gateway"}
        agent = make(disconnect, odd)
        with pytest.raises(OneCLIError, match="gateway scheme"):
            _ = agent.env
        with pytest.raises(OneCLIError, match="gateway scheme"):
            _ = agent.allow_hosts
        with pytest.raises(OneCLIError, match="gateway scheme"):
            agent.base_url("api.example.com")
        await agent.disconnect()
        assert disconnect.ids == ["agt_1"]

    def test_a_gateway_that_is_not_one_counts_as_an_empty_one(self) -> None:
        # As in node-sdk, where spreading it makes an object with no scheme.
        agent = make(answer={**CREATED, "gateway": "gateway.onecli.sh:443"})
        with pytest.raises(
            OneCLIError, match=r"^The server's gateway scheme is not http or https\.$"
        ):
            _ = agent.env


SHOWS: list[Callable[[AsyncConnectedAgent], str]] = [
    repr,
    str,
    lambda agent: f"{agent}",
    lambda agent: repr({"agent": agent, "list": [agent]}),
    lambda agent: repr(vars(agent)),
    lambda agent: str(Exception(f"failed for {agent}")),
    lambda agent: repr(agent.gateway),
]


class TestTheCredentialNeverShowsByAccident:
    @pytest.mark.parametrize(
        "show",
        SHOWS,
        ids=["repr", "str", "f-string", "inside another object", "vars", "an error", "gateway"],
    )
    def test_in(self, show: Callable[[AsyncConnectedAgent], str]) -> None:
        shown = show(make())
        assert CRED not in shown
        assert "connected0123456789" not in shown

    def test_in_a_log_line(self, caplog: pytest.LogCaptureFixture) -> None:
        agent = make()
        with caplog.at_level(logging.INFO):
            logging.getLogger("test").info("made %s %r", agent, agent)
        assert "agt_1" in caplog.text
        assert CRED not in caplog.text

    def test_repr_shows_the_fields_and_redacted_for_the_credential_and_no_env(self) -> None:
        shown = repr(make())
        assert shown.startswith("AsyncConnectedAgent(id='agt_1', name='box', vault_id='vlt_1'")
        assert "credential='[redacted]'" in shown
        assert "HTTPS_PROXY" not in shown
        assert str(make()) == "AsyncConnectedAgent(agt_1)"

    def test_is_not_a_plain_field_so_a_copy_cannot_carry_it(self) -> None:
        agent = make()
        assert "credential" not in vars(agent)
        assert "env" not in vars(agent)
        with pytest.raises(TypeError, match="cannot be pickled"):
            pickle.dumps(agent)
        with pytest.raises(TypeError, match="cannot be pickled"):
            copy.copy(agent)


class TestDisconnect:
    async def test_disconnects_this_agent(self) -> None:
        disconnect = Disconnects()
        await make(disconnect).disconnect()
        assert disconnect.ids == ["agt_1"]

    async def test_called_twice_sends_one_call(self) -> None:
        disconnect = Disconnects()
        agent = make(disconnect)
        await agent.disconnect()
        await agent.disconnect()
        assert disconnect.ids == ["agt_1"]

    async def test_counts_an_agent_that_is_already_gone_as_done(self) -> None:
        disconnect = Disconnects(api_error(404))
        agent = make(disconnect)
        await agent.disconnect()
        await agent.disconnect()
        assert disconnect.ids == ["agt_1"]

    async def test_passes_any_other_failure_on_and_the_next_call_tries_again(self) -> None:
        disconnect = Disconnects(api_error(503), None)
        agent = make(disconnect)
        with pytest.raises(OneCLIApiError) as caught:
            await agent.disconnect()
        assert caught.value.status_code == 503
        await agent.disconnect()
        assert disconnect.ids == ["agt_1", "agt_1"]

    async def test_a_failure_that_is_not_the_servers_is_passed_on_too(self) -> None:
        disconnect = Disconnects(OneCLIError("Could not reach api.onecli.sh."), None)
        agent = make(disconnect)
        with pytest.raises(OneCLIError, match="Could not reach"):
            await agent.disconnect()
        await agent.disconnect()
        assert len(disconnect.ids) == 2

    async def test_is_what_leaving_the_with_block_does(self) -> None:
        disconnect = Disconnects()
        async with make(disconnect) as agent:
            assert agent.id == "agt_1"
            assert disconnect.ids == []
        assert disconnect.ids == ["agt_1"]

    async def test_happens_when_the_with_block_fails_too(self) -> None:
        disconnect = Disconnects()
        with pytest.raises(RuntimeError, match="the work failed"):
            await fail_inside(make(disconnect), RuntimeError("the work failed"))
        assert disconnect.ids == ["agt_1"]

    async def test_a_failed_disconnect_after_an_error_is_raised_with_the_error_as_its_context(
        self,
    ) -> None:
        disconnect = Disconnects(OneCLIError("Could not reach api.onecli.sh."))
        with pytest.raises(OneCLIError, match="Could not reach") as caught:
            await fail_inside(make(disconnect), RuntimeError("the work failed"))
        assert isinstance(caught.value.__context__, RuntimeError)

    async def test_a_failed_disconnect_is_a_note_on_an_interrupt_never_in_its_place(
        self,
    ) -> None:
        disconnect = Disconnects(OneCLIError("Could not reach api.onecli.sh."))
        with pytest.raises(Interrupted) as caught:
            await fail_inside(make(disconnect), Interrupted())
        assert caught.value.__notes__ == [
            "Disconnecting agent agt_1 failed too: Could not reach api.onecli.sh."
        ]


class Interrupted(BaseException):
    """Like KeyboardInterrupt or a cancel: not an Exception."""


async def fail_inside(agent: AsyncConnectedAgent, error: BaseException) -> None:
    """Raise ``error`` inside the agent's ``with`` block."""
    async with agent:
        raise error
