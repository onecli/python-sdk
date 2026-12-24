"""The session that ``agent_sessions.create`` and a session request's ``wait`` answer.

The port of node-sdk's agent session tests. Two ends at the same moment are
in tests/test_together.py.
"""

from __future__ import annotations

import copy
import logging
import pickle
from typing import TYPE_CHECKING

import pytest

from onecli import AsyncAgentSession, AsyncSandboxSession, OneCLIApiError, OneCLIError
from onecli._wire import decode
from onecli.types import SessionGateway, StartedAgentSession

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

pytestmark = pytest.mark.anyio

# Made from parts, so no key-shaped text is in this file.
TOKEN = "_".join(["oc", "agent", "started0123456789"])

STARTED = {
    "id": "ses_1",
    "name": "box",
    "vaultId": "vlt_1",
    "vault": {"id": "vlt_1", "name": "Production", "logoUrl": None, "color": "navy"},
    "kind": "claude",
    "provider": "e2b",
    "runtime": "linux",
    "status": "live",
    "startedBy": {
        "via": "key",
        "person": "Dana",
        "keyName": "ci",
        "yourKey": None,
        "identity": None,
        "mcpApp": None,
    },
    "services": [
        {"id": "svc_1", "kind": "api_key", "name": "Stripe", "app": None, "shared": False},
        {"id": "svc_2", "kind": "app", "name": "GitHub", "app": "github"},
    ],
    "serviceCount": 2,
    "requestCount": 7,
    "requestCountCapped": True,
    "createdAt": "2026-12-02T12:00:00.000Z",
    "expiresAt": "2026-12-02T13:00:00.000Z",
    "endedAt": None,
    "lastUsedAt": None,
    "gateway": {"address": "gateway.onecli.sh:443", "scheme": "https"},
    "token": TOKEN,
}


def api_error(status_code: int) -> OneCLIApiError:
    return OneCLIApiError(
        f"status {status_code}",
        url="https://api.onecli.sh/v2/agent-sessions/ses_1",
        status_code=status_code,
        code="x",
        details=[],
        request_id=None,
        retry_after=None,
    )


class Ends:
    """An end that counts its calls and fails as told."""

    def __init__(self, *failures: Exception | None) -> None:
        self.calls = 0
        self._failures = list(failures)

    async def __call__(self) -> None:
        self.calls += 1
        failure = self._failures.pop(0) if self._failures else None
        if failure is not None:
            raise failure


def make(end: Ends | None = None, answer: Mapping[str, object] | None = None) -> AsyncAgentSession:
    started = decode(StartedAgentSession, STARTED if answer is None else answer)
    return AsyncAgentSession(
        started,
        api_url="https://api.onecli.sh",
        home="/tmp/onecli",
        end=Ends() if end is None else end,
    )


class TestTheSessionCreateAnswers:
    def test_has_the_servers_fields(self) -> None:
        session = make()
        assert isinstance(session, AsyncSandboxSession)
        assert (session.id, session.name, session.vault_id, session.runtime) == (
            "ses_1",
            "box",
            "vlt_1",
            "linux",
        )
        assert (session.provider, session.kind, session.status) == ("e2b", "claude", "live")
        assert session.created_at == "2026-12-02T12:00:00.000Z"
        assert session.expires_at == "2026-12-02T13:00:00.000Z"
        assert (session.ended_at, session.last_used_at) == (None, None)
        assert session.gateway == SessionGateway(address="gateway.onecli.sh:443", scheme="https")
        assert session.vault is not None
        assert (session.vault.id, session.vault.name) == ("vlt_1", "Production")
        assert session.started_by is not None
        assert (session.started_by.via, session.started_by.key_name) == ("key", "ci")
        assert [(s.id, s.kind, s.app) for s in session.services] == [
            ("svc_1", "api_key", None),
            ("svc_2", "app", "github"),
        ]
        assert (session.service_count, session.request_count) == (2, 7)
        assert session.request_count_capped is True
        assert session.token == TOKEN

    def test_gives_the_sandbox_its_environment_the_setup_line_and_the_hosts(self) -> None:
        session = make()
        env = session.env
        assert env["ONECLI_AGENT_TOKEN"] == TOKEN
        assert env["HTTPS_PROXY"] == f"https://x:{TOKEN}@gateway.onecli.sh:443"
        assert env["ONECLI_API_HOST"] == "https://api.onecli.sh"
        assert env["ONECLI_AGENT_SESSION_ID"] == "ses_1"
        assert env["NODE_EXTRA_CA_CERTS"] == "/tmp/onecli/gateway-ca.pem"
        # The old names are gone, not kept beside the new ones.
        assert not [name for name in env if name.endswith(("_CREDENTIAL", "_AGENT_ID"))]
        assert "/v1/install/connect" in session.setup_command
        assert TOKEN not in session.setup_command
        assert session.allow_hosts == ["gateway.onecli.sh", "api.onecli.sh"]
        assert session.base_url("api.example.com") == "https://gateway.onecli.sh/r/api.example.com"

    def test_the_setup_line_takes_no_argument_and_holds_no_secret(self) -> None:
        assert make().setup_command == (
            "s=$(env -u CURL_CA_BUNDLE -u SSL_CERT_FILE curl --noproxy '*' -fsSL "
            '"$ONECLI_API_HOST/v1/install/connect") && printf %s "$s" | sh'
        )

    def test_hands_out_a_copy_of_env_each_time(self) -> None:
        session = make()
        first = session.env
        first["HTTPS_PROXY"] = "changed"
        del first["ONECLI_AGENT_TOKEN"]
        assert session.env["HTTPS_PROXY"] == f"https://x:{TOKEN}@gateway.onecli.sh:443"
        assert session.env["ONECLI_AGENT_TOKEN"] == TOKEN

    def test_does_not_let_the_gateway_or_its_lists_be_changed_from_the_answer(self) -> None:
        started = decode(StartedAgentSession, STARTED)
        session = AsyncAgentSession(
            started, api_url="https://api.onecli.sh", home="/tmp/onecli", end=Ends()
        )
        seen = session.gateway
        seen.address = "evil.test:1"
        started.services[0].id = "changed"
        started.vault.name = "changed"
        assert session.gateway.address == "gateway.onecli.sh:443"
        assert "evil" not in session.env["HTTPS_PROXY"]
        assert session.services[0].id == "svc_1"
        assert session.vault is not None
        assert session.vault.name == "Production"

    async def test_can_still_be_made_and_ended_with_only_an_id(self) -> None:
        end = Ends()
        session = make(end, {"id": "ses_1"})
        assert (session.name, session.vault_id, session.status) == ("", "", "live")
        assert (session.vault, session.started_by, session.services) == (None, None, [])
        assert (session.service_count, session.request_count) == (0, 0)
        assert session.request_count_capped is False
        no_token = r"^The server's answer had no agent session token that is safe to use\.$"
        with pytest.raises(OneCLIError, match=no_token):
            _ = session.env
        await session.end()
        assert end.calls == 1

    async def test_can_still_be_made_and_ended_with_no_gateway(self) -> None:
        end = Ends()
        odd = {k: v for k, v in STARTED.items() if k != "gateway"}
        session = make(end, odd)
        with pytest.raises(OneCLIError, match="gateway scheme"):
            _ = session.env
        with pytest.raises(OneCLIError, match="gateway scheme"):
            _ = session.allow_hosts
        with pytest.raises(OneCLIError, match="gateway scheme"):
            session.base_url("api.example.com")
        await session.end()
        assert end.calls == 1

    def test_a_gateway_or_a_list_that_is_not_one_counts_as_an_empty_one(self) -> None:
        # As in node-sdk, where spreading it makes an object with no scheme.
        session = make(
            answer={**STARTED, "gateway": "gateway.onecli.sh:443", "services": "all", "vault": 7}
        )
        assert session.services == []
        assert session.vault is None
        with pytest.raises(
            OneCLIError, match=r"^The server's gateway scheme is not http or https\.$"
        ):
            _ = session.env


SHOWS: list[Callable[[AsyncAgentSession], str]] = [
    repr,
    str,
    lambda session: f"{session}",
    lambda session: repr({"session": session, "list": [session]}),
    lambda session: repr(vars(session)),
    lambda session: str(Exception(f"failed for {session}")),
    lambda session: repr(session.gateway),
    lambda session: repr(session.services),
]


class TestTheTokenNeverShowsByAccident:
    @pytest.mark.parametrize(
        "show",
        SHOWS,
        ids=[
            "repr",
            "str",
            "f-string",
            "inside another object",
            "vars",
            "an error",
            "gateway",
            "services",
        ],
    )
    def test_in(self, show: Callable[[AsyncAgentSession], str]) -> None:
        shown = show(make())
        assert TOKEN not in shown
        assert "started0123456789" not in shown

    def test_in_a_log_line(self, caplog: pytest.LogCaptureFixture) -> None:
        session = make()
        with caplog.at_level(logging.INFO):
            logging.getLogger("test").info("made %s %r", session, session)
        assert "ses_1" in caplog.text
        assert TOKEN not in caplog.text

    def test_repr_shows_the_fields_and_redacted_for_the_token_and_no_env(self) -> None:
        shown = repr(make())
        assert shown.startswith("AsyncAgentSession(id='ses_1', name='box', vault_id='vlt_1'")
        assert "token='[redacted]'" in shown
        assert "HTTPS_PROXY" not in shown
        assert str(make()) == "AsyncAgentSession(ses_1)"

    def test_is_not_a_plain_field_so_a_copy_cannot_carry_it(self) -> None:
        session = make()
        assert "token" not in vars(session)
        assert "env" not in vars(session)
        with pytest.raises(TypeError, match="cannot be pickled"):
            pickle.dumps(session)
        with pytest.raises(TypeError, match="cannot be pickled"):
            copy.copy(session)

    def test_in_the_raw_answer_read_into_its_model(self) -> None:
        started = decode(StartedAgentSession, STARTED)
        # The attribute is how you read it.
        assert started.token == TOKEN
        for shown in (
            repr(started),
            str(started),
            repr(started.model_dump()),
            repr(started.model_dump(by_alias=True, mode="json")),
            started.model_dump_json(),
        ):
            assert TOKEN not in shown
            assert "started0123456789" not in shown
        assert "token" not in started.model_dump()


class TestEnd:
    async def test_ends_this_session(self) -> None:
        end = Ends()
        await make(end).end()
        assert end.calls == 1

    async def test_called_twice_sends_one_call(self) -> None:
        end = Ends()
        session = make(end)
        await session.end()
        await session.end()
        assert end.calls == 1

    async def test_passes_a_failure_on_and_the_next_call_tries_again(self) -> None:
        end = Ends(api_error(503), None)
        session = make(end)
        with pytest.raises(OneCLIApiError) as caught:
            await session.end()
        assert caught.value.status_code == 503
        await session.end()
        await session.end()
        assert end.calls == 2

    async def test_a_failure_that_is_not_the_servers_is_passed_on_too(self) -> None:
        end = Ends(OneCLIError("Could not reach api.onecli.sh."), None)
        session = make(end)
        with pytest.raises(OneCLIError, match="Could not reach"):
            await session.end()
        await session.end()
        assert end.calls == 2

    async def test_is_what_leaving_the_with_block_does(self) -> None:
        end = Ends()
        async with make(end) as session:
            assert session.id == "ses_1"
            assert end.calls == 0
        assert end.calls == 1

    async def test_leaving_the_block_after_an_end_by_hand_sends_nothing_more(self) -> None:
        end = Ends()
        async with make(end) as session:
            await session.end()
        assert end.calls == 1

    async def test_happens_when_the_with_block_fails_too(self) -> None:
        end = Ends()
        with pytest.raises(RuntimeError, match="the work failed"):
            await fail_inside(make(end), RuntimeError("the work failed"))
        assert end.calls == 1

    async def test_a_failed_end_with_no_error_in_the_block_is_raised(self) -> None:
        end = Ends(OneCLIError("Could not reach api.onecli.sh."))
        with pytest.raises(OneCLIError, match="Could not reach"):
            async with make(end):
                pass
        assert end.calls == 1

    async def test_a_failed_end_never_hides_the_blocks_own_error(self) -> None:
        end = Ends(OneCLIError("Could not reach api.onecli.sh."))
        with pytest.raises(RuntimeError, match="the work failed") as caught:
            await fail_inside(make(end), RuntimeError("the work failed"))
        # The block's error is the one you see. The failed end is dropped.
        assert caught.value.__context__ is None
        assert not hasattr(caught.value, "__notes__")
        assert end.calls == 1

    async def test_a_failed_end_never_takes_the_place_of_an_interrupt(self) -> None:
        end = Ends(OneCLIError("Could not reach api.onecli.sh."))
        with pytest.raises(Interrupted) as caught:
            await fail_inside(make(end), Interrupted())
        assert not hasattr(caught.value, "__notes__")
        assert end.calls == 1

    async def test_end_by_hand_still_raises_what_the_block_would_have_dropped(self) -> None:
        end = Ends(OneCLIError("Could not reach api.onecli.sh."))
        session = make(end)
        with pytest.raises(OneCLIError, match="Could not reach"):
            await session.end()


class Interrupted(BaseException):
    """Like KeyboardInterrupt or a cancel: not an Exception."""


async def fail_inside(session: AsyncAgentSession, error: BaseException) -> None:
    """Raise ``error`` inside the session's ``with`` block."""
    async with session:
        raise error
