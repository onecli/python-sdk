"""``agent_sessions.create`` for a sandbox, a vault by name, and the client's retry options.

The port of node-sdk's sandbox session tests, through the public client
against a stub transport. Stopping a call is in tests/test_cancel.py.
"""

from __future__ import annotations

import random
import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

import pytest

from onecli import (
    AsyncAgentSession,
    AsyncOneCLI,
    AsyncSandboxSession,
    OneCLIApiError,
    OneCLIError,
    ResponseInfo,
)
from tests._async.recording import record, stub_client
from tests.stubs import in_order, json_answer, lost, v2_error

if TYPE_CHECKING:
    import httpx2

    from tests.stubs import RecordedCall

pytestmark = pytest.mark.anyio

URL = "https://api.test"
# Made from parts, so no key-shaped text is in this file.
KEY = "_".join(["oc", "key", "sandboxtest0123456789"])
TOKEN = "_".join(["oc", "agent", "sandboxtest0123456789"])

NOW = datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC)

STARTED = {
    "id": "ses_1",
    "name": "box",
    "vaultId": "vlt_1",
    "vault": {"id": "vlt_1", "name": "Production", "logoUrl": None},
    "kind": None,
    "provider": None,
    "runtime": "linux",
    "status": "live",
    "startedBy": {"via": "key", "person": "Dana", "keyName": "ci", "yourKey": None},
    "services": [{"id": "svc_1", "kind": "api_key", "name": "k", "app": None, "shared": False}],
    "serviceCount": 1,
    "createdAt": "2026-12-02T12:00:00.000Z",
    "expiresAt": "2026-12-02T13:00:00.000Z",
    "endedAt": None,
    "lastUsedAt": None,
    "gateway": {"address": "gw.test:443", "scheme": "https"},
    "token": TOKEN,
}
SELF = {
    "id": "ses_1",
    "name": "box",
    "expiresAt": None,
    "vault": {"id": "vlt_1", "name": "Production"},
    "gateway": {"address": "gw.test:443", "scheme": "https"},
}


def vault(vault_id: str, name: str) -> dict[str, object]:
    return {
        "id": vault_id,
        "name": name,
        "slug": None,
        "canManage": True,
        "sessionCount": 0,
        "serviceCount": 0,
        "memberCount": 1,
        "lastUsedAt": None,
        "createdAt": "2026-11-28T00:00:00Z",
    }


def page(data: list[object], next_cursor: str | None = None) -> httpx2.Response:
    return json_answer(200, {"data": data, "nextCursor": next_cursor})


def lines(calls: list[RecordedCall]) -> list[str]:
    return [call.line for call in calls]


def owner(**options: object) -> AsyncOneCLI:
    # Any, so a test can hand the client a setting of the wrong type on purpose.
    loose: dict[str, Any] = dict(options)
    return AsyncOneCLI(key=KEY, url=URL, **loose)


class TestAgentSessionsCreateForASandbox:
    async def test_answers_a_session_with_everything_the_sandbox_needs(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, STARTED)))
        session = await owner().agent_sessions.create(vault_id="vlt_1", services="all")
        assert isinstance(session, AsyncAgentSession)
        assert session.id == "ses_1"
        assert session.token == TOKEN
        assert session.env["HTTPS_PROXY"] == f"https://x:{TOKEN}@gw.test:443"
        # The API's address is the one this client was made with.
        assert session.env["ONECLI_API_HOST"] == URL
        assert session.env["ONECLI_HOME"] == "/tmp/onecli"
        assert session.allow_hosts == ["gw.test", "api.test"]
        assert session.base_url("api.example.com") == "https://gw.test/r/api.example.com"
        assert lines(calls) == ["POST /v2/agent-sessions"]

    async def test_keeps_home_to_itself(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, STARTED)))
        session = await owner().agent_sessions.create(
            vault_id="vlt_1", services=["svc_1"], home="/home/agent/.onecli/"
        )
        assert calls[0].body == {"vaultId": "vlt_1", "services": ["svc_1"]}
        assert session.env["ONECLI_HOME"] == "/home/agent/.onecli"
        assert session.env["SSL_CERT_FILE"] == "/home/agent/.onecli/ca-bundle.pem"

    async def test_ends_after_the_client_that_started_it_was_closed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, STARTED), json_answer(204)))
        async with owner() as oc:
            session = await oc.agent_sessions.create(vault_id="vlt_1", services="all")
        # The client is closed. The session ends all the same, with the key.
        await session.end()
        assert lines(calls) == ["POST /v2/agent-sessions", "DELETE /v2/agent-sessions/ses_1"]
        assert calls[1].headers["authorization"] == f"Bearer {KEY}"

    async def test_leaving_its_block_ends_it_after_the_client_was_closed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, STARTED), json_answer(404)))
        async with owner() as oc:
            session = await oc.agent_sessions.create(vault_id="vlt_1", services="all")
        async with session:
            pass
        # A session the server no longer has counts as done there too.
        assert lines(calls) == ["POST /v2/agent-sessions", "DELETE /v2/agent-sessions/ses_1"]

    async def test_sends_no_idempotency_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, STARTED)))
        await owner().agent_sessions.create(vault_id="vlt_1", services="all")
        assert "idempotency-key" not in calls[0].headers

    async def test_is_never_sent_twice_when_the_answer_is_lost(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, lost)
        with pytest.raises(OneCLIError) as caught:
            await owner().agent_sessions.create(vault_id="vlt_1", services="all")
        assert str(caught.value) == (
            "Could not reach api.test. The call may have run: a session may have started. "
            'Find it with agent_sessions.list(q=name, status="live") and end it with '
            "agent_sessions.end(id)."
        )
        assert type(caught.value) is OneCLIError
        assert lines(calls) == ["POST /v2/agent-sessions"]

    async def test_a_start_that_was_answered_says_nothing_of_a_lost_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(json_answer(403, v2_error("forbidden", "No."))))
        with pytest.raises(OneCLIApiError) as caught:
            await owner().agent_sessions.create(vault_id="vlt_1", services="all")
        assert "may have run" not in str(caught.value)

    async def test_a_lost_read_says_nothing_of_a_started_session(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, lost)
        with pytest.raises(OneCLIError) as caught:
            await owner(max_retries=0).agent_sessions.list()
        assert str(caught.value) == "Could not reach api.test."

    @pytest.mark.parametrize("status", [500, 502, 503, 504])
    async def test_is_never_sent_twice_when_the_server_may_have_started_it(
        self, monkeypatch: pytest.MonkeyPatch, status: int
    ) -> None:
        # The answer shows the token once: a second send could start a second
        # session whose token nobody holds.
        calls = record(monkeypatch, lambda _call: json_answer(status, v2_error("x", "later")))
        with pytest.raises(OneCLIApiError) as caught:
            await owner().agent_sessions.create(vault_id="vlt_1", services="all")
        assert caught.value.status_code == status
        assert len(calls) == 1

    async def test_is_tried_again_only_when_the_limiter_answered_before_it_ran(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(random, "random", lambda: 0.0)
        limited = json_answer(429, v2_error("rate_limited", "slow"))
        calls = record(monkeypatch, in_order(limited, json_answer(201, STARTED)))
        session = await owner().agent_sessions.create(vault_id="vlt_1", services="all")
        assert session.token == TOKEN
        assert len(calls) == 2
        for call in calls:
            assert "idempotency-key" not in call.headers

    @pytest.mark.parametrize(
        ("options", "message"),
        [
            ({}, "needs a vault_id or a vault_name"),
            ({"vault_id": ""}, "needs a vault_id or a vault_name"),
            ({"vault_id": "vlt_1", "vault_name": "Prod"}, "not both"),
            (
                {
                    "vault_id": "vlt_1",
                    "ttl_seconds": 600,
                    "expires_at": NOW + timedelta(minutes=10),
                },
                "only one of",
            ),
            ({"vault_id": "vlt_1", "ttl_seconds": 600, "no_expiry": True}, "only one of"),
            ({"vault_id": "vlt_1", "ttl_seconds": 0}, "ttl_seconds must be"),
            ({"vault_id": "vlt_1", "ttl_seconds": 299}, "ttl_seconds must be"),
            ({"vault_id": "vlt_1", "ttl_seconds": 600.5}, "ttl_seconds must be"),
            ({"vault_id": "vlt_1", "no_expiry": "yes"}, "no_expiry must be True"),
            ({"vault_id": "vlt_1", "home": "onecli"}, "home must be an absolute path"),
            ({"vault_name": "Prod", "home": "/tmp/$(id)"}, "home must be an absolute path"),
            ({"vault_name": "Prod", "ttl_seconds": 1}, "ttl_seconds must be"),
            ({"vault_id": "vlt_1", "expires_at": datetime(2026, 12, 24)}, "no timezone"),  # noqa: DTZ001
        ],
        ids=[
            "no vault",
            "an empty vault_id",
            "both a vault_id and a vault_name",
            "two lifetimes",
            "ttl_seconds with no_expiry",
            "ttl_seconds 0, which never means forever",
            "a ttl_seconds under 5 minutes",
            "a ttl_seconds that is not whole",
            "no_expiry as a word",
            "a home that is not absolute",
            "a home with a shell character",
            "a bad lifetime with a vault name",
            "a moment with no timezone",
        ],
    )
    async def test_refuses_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch, options: dict[str, Any], message: str
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=message):
            await cast("Any", owner().agent_sessions.create)(services="all", **options)
        assert calls == []


class TestEndingAStartedSession:
    async def test_deletes_this_session_once_however_often_it_is_called(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, STARTED), json_answer(204)))
        session = await owner().agent_sessions.create(vault_id="vlt_1", services="all")
        await session.end()
        await session.end()
        assert lines(calls) == ["POST /v2/agent-sessions", "DELETE /v2/agent-sessions/ses_1"]
        # With the key that started it, not with the session's token.
        assert calls[1].headers["authorization"] == f"Bearer {KEY}"

    async def test_counts_a_404_as_done(self, monkeypatch: pytest.MonkeyPatch) -> None:
        gone = json_answer(404, v2_error("not_found", "No such agent session."))
        calls = record(monkeypatch, in_order(json_answer(201, STARTED), gone))
        session = await owner().agent_sessions.create(vault_id="vlt_1", services="all")
        await session.end()
        await session.end()
        assert len(calls) == 2

    async def test_passes_any_other_failure_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        refused = json_answer(403, v2_error("forbidden", "Not yours."))
        record(monkeypatch, in_order(json_answer(201, STARTED), refused))
        session = await owner().agent_sessions.create(vault_id="vlt_1", services="all")
        with pytest.raises(OneCLIApiError) as caught:
            await session.end()
        assert caught.value.status_code == 403

    async def test_runs_when_the_with_block_ends(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, STARTED), json_answer(204)))
        oc = owner()
        async with await oc.agent_sessions.create(vault_id="vlt_1", services="all") as session:
            assert session.id == "ses_1"
        assert lines(calls) == ["POST /v2/agent-sessions", "DELETE /v2/agent-sessions/ses_1"]


class TestASessionWhoseTokenYouHold:
    async def test_sandbox_answers_the_session_ready_for_a_sandbox(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(200, SELF)))
        me = AsyncOneCLI.agent_session(token=TOKEN, url=URL)
        session = await me.sandbox(home="/home/agent/.onecli")
        assert type(session) is AsyncSandboxSession
        assert (session.id, session.name, session.vault_id, session.expires_at) == (
            "ses_1",
            "box",
            "vlt_1",
            None,
        )
        assert session.token == TOKEN
        assert session.env["ONECLI_AGENT_TOKEN"] == TOKEN
        assert session.env["ONECLI_HOME"] == "/home/agent/.onecli"
        assert session.allow_hosts == ["gw.test", "api.test"]
        assert lines(calls) == ["GET /v2/agent-sessions/me"]
        assert repr(session) == (
            "AsyncSandboxSession(id='ses_1', name='box', vault_id='vlt_1', expires_at=None, "
            "gateway=SessionGateway(address='gw.test:443', scheme='https'), token='[redacted]')"
        )
        assert str(session) == "AsyncSandboxSession(ses_1)"

    @pytest.mark.parametrize(
        "answer",
        [
            {**SELF, "gateway": None},
            {**SELF, "gateway": {"address": "gw.test:443; rm -rf /", "scheme": "https"}},
            {**SELF, "id": "ses 1"},
            {**SELF, "vault": None},
            {},
        ],
        ids=["no gateway", "a gateway that is not an address", "a bad id", "no vault", "nothing"],
    )
    async def test_sandbox_checks_the_servers_answer_before_it_answers(
        self, monkeypatch: pytest.MonkeyPatch, answer: dict[str, object]
    ) -> None:
        record(monkeypatch, in_order(json_answer(200, answer)))
        with pytest.raises(OneCLIError, match="The server's"):
            await AsyncOneCLI.agent_session(token=TOKEN, url=URL).sandbox()

    async def test_sandbox_refuses_a_bad_home_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match="home must be an absolute path"):
            await AsyncOneCLI.agent_session(token=TOKEN, url=URL).sandbox(home="onecli")
        assert calls == []

    async def test_its_end_ends_the_session_with_its_own_token_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(200, SELF), json_answer(204)))
        async with AsyncOneCLI.agent_session(token=TOKEN, url=URL) as me:
            session = await me.sandbox()
        # It works after the part that made it was closed.
        await session.end()
        await session.end()
        assert lines(calls) == ["GET /v2/agent-sessions/me", "DELETE /v2/agent-sessions/me"]
        assert calls[1].headers["authorization"] == f"Bearer {TOKEN}"

    async def test_its_end_is_not_done_when_the_server_does_not_know_the_token(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gone = json_answer(401, v2_error("unauthenticated", "No such session."))
        calls = record(monkeypatch, in_order(json_answer(200, SELF), gone, gone))
        session = await AsyncOneCLI.agent_session(token=TOKEN, url=URL).sandbox()
        for _ in range(2):
            with pytest.raises(OneCLIApiError) as caught:
                await session.end()
            assert (caught.value.status_code, caught.value.code) == (401, "unauthenticated")
            assert "does not know this token" in str(caught.value)
        assert len(calls) == 3

    async def test_its_end_counts_a_session_that_is_over_as_done(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        over = json_answer(401, v2_error("session_over", "This agent session is over."))
        calls = record(monkeypatch, in_order(json_answer(200, SELF), over))
        session = await AsyncOneCLI.agent_session(token=TOKEN, url=URL).sandbox()
        await session.end()
        await session.end()
        assert len(calls) == 2

    async def test_its_end_does_not_count_a_paused_session_as_ended(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        paused = json_answer(401, v2_error("session_paused", "This agent session is paused."))
        calls = record(monkeypatch, in_order(json_answer(200, SELF), paused, json_answer(204)))
        session = await AsyncOneCLI.agent_session(token=TOKEN, url=URL).sandbox()
        with pytest.raises(OneCLIApiError) as caught:
            await session.end()
        assert (caught.value.status_code, caught.value.code) == (401, "session_paused")
        await session.end()
        assert len(calls) == 3

    async def test_its_end_passes_any_other_failure_on_and_can_be_tried_again(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (
            json_answer(200, SELF),
            json_answer(400, v2_error("bad_request", "no")),
            json_answer(204),
        )
        calls = record(monkeypatch, in_order(*answers))
        session = await AsyncOneCLI.agent_session(token=TOKEN, url=URL).sandbox()
        with pytest.raises(OneCLIApiError):
            await session.end()
        await session.end()
        assert len(calls) == 3

    async def test_its_end_uses_a_client_you_gave_and_leaves_it_open(self) -> None:
        calls: list[RecordedCall] = []
        given = stub_client(in_order(json_answer(200, SELF), json_answer(204)), calls)
        me = AsyncOneCLI.agent_session(token=TOKEN, url=URL, http_client=given)
        session = await me.sandbox()
        await session.end()
        assert len(calls) == 2
        assert not given.is_closed
        await given.aclose()

    def test_is_not_a_scope_a_session_you_were_handed_is_not_yours_to_end_by_leaving(
        self,
    ) -> None:
        assert not hasattr(AsyncSandboxSession, "__aenter__")
        assert not hasattr(AsyncSandboxSession, "__enter__")


class TestAVaultByName:
    async def test_get_by_name_finds_the_one_vault_with_exactly_that_name(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        found = page(
            [
                vault("vlt_9", "Production EU"),
                vault("vlt_1", "Production"),
                vault("vlt_8", "production"),
            ]
        )
        calls = record(monkeypatch, in_order(found))
        assert (await owner().vaults.get_by_name("Production")).id == "vlt_1"
        assert lines(calls) == ["GET /v2/vaults?q=Production&limit=100"]

    async def test_reads_every_page_before_it_answers(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (
            page([vault("vlt_9", "Production EU")], "c2"),
            page([vault("vlt_1", "Production")]),
        )
        calls = record(monkeypatch, in_order(*answers))
        assert (await owner().vaults.get_by_name(" Production ")).id == "vlt_1"
        assert lines(calls) == [
            "GET /v2/vaults?q=Production&limit=100",
            "GET /v2/vaults?q=Production&limit=100&cursor=c2",
        ]

    async def test_says_so_when_no_vault_has_the_name(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(page([vault("vlt_9", "Production EU")])))
        message = (
            'No vault is named "Production". The name must match exactly, capital letters too.'
        )
        with pytest.raises(OneCLIError, match=f"^{re.escape(message)}$"):
            await owner().vaults.get_by_name("Production")

    async def test_lists_the_ids_when_more_than_one_vault_has_the_name(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (page([vault("vlt_1", "Production")], "c2"), page([vault("vlt_2", "Production")]))
        record(monkeypatch, in_order(*answers))
        message = '2 vaults are named "Production": vlt_1, vlt_2. Use a vault\'s id instead.'
        with pytest.raises(OneCLIError, match=f"^{re.escape(message)}$"):
            await owner().vaults.get_by_name("Production")

    @pytest.mark.parametrize("name", ["", "   ", "\ufeff\u2028", 7])
    async def test_refuses_an_empty_name_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=r"^A vault name is required\.$"):
            await owner().vaults.get_by_name(name)
        assert calls == []

    async def test_searches_with_the_first_100_utf16_units_of_a_long_name(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(page([])))
        long_name = "a" * 99 + "\U0001f600" + "b"
        with pytest.raises(OneCLIError, match="No vault is named"):
            await owner().vaults.get_by_name(long_name)
        # JavaScript cuts the pair in half; URLSearchParams sends the half as U+FFFD.
        assert calls[0].query["q"] == "a" * 99 + "\ufffd"

    async def test_agent_sessions_create_sends_the_name_and_looks_nothing_up(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, STARTED)))
        session = await owner().agent_sessions.create(
            vault_name="Production", services="all", ttl_seconds=600
        )
        assert isinstance(session, AsyncAgentSession)
        assert lines(calls) == ["POST /v2/agent-sessions"]
        assert calls[0].body == {"vaultName": "Production", "services": "all", "expiresIn": 600}


def busy() -> httpx2.Response:
    return json_answer(503, v2_error("unavailable", "Not now."))


class TestTheClientsRetryOptions:
    @pytest.fixture(autouse=True)
    def _no_wait(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # No wait between tries.
        monkeypatch.setattr(random, "random", lambda: 0.0)

    async def test_tries_a_read_again_by_default_two_more_tries(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(busy(), busy(), page([])))
        await owner().vaults.list()
        assert len(calls) == 3

    async def test_max_retries_0_on_the_client_turns_that_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(busy()))
        with pytest.raises(OneCLIApiError) as caught:
            await owner(max_retries=0).vaults.list()
        assert caught.value.status_code == 503
        assert len(calls) == 1

    async def test_max_retries_on_one_call_wins_over_the_clients(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(busy(), page([])))
        await owner(max_retries=0).vaults.list(max_retries=1)
        assert len(calls) == 2

    @pytest.mark.parametrize("max_retries", [-1, 1.5, 11, float("nan"), True])
    def test_refuses_max_retries_when_the_client_is_made(self, max_retries: float) -> None:
        with pytest.raises(
            OneCLIError, match=r"^max_retries must be a whole number from 0 to 10\.$"
        ):
            owner(max_retries=max_retries)
        with pytest.raises(OneCLIError, match="max_retries"):
            AsyncOneCLI.agent_session(token=TOKEN, url=URL, max_retries=cast("Any", max_retries))

    async def test_a_create_that_takes_a_key_gets_one_the_same_on_every_try(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(busy(), json_answer(201, vault("vlt_1", "Prod"))))
        await owner().vaults.create(name="Prod")
        keys = [call.headers["idempotency-key"] for call in calls]
        assert re.fullmatch(r"[0-9a-f-]{36}", keys[0])
        assert keys[1] == keys[0]

    async def test_a_callers_own_idempotency_key_is_the_one_sent(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(busy(), json_answer(201, vault("vlt_1", "Prod"))))
        await owner().vaults.create(name="Prod", idempotency_key="mine")
        assert [call.headers["idempotency-key"] for call in calls] == ["mine", "mine"]

    @pytest.mark.parametrize(
        "key",
        ["", "two words", "a\nb", "clé", "k" * 256, 7],
        ids=[
            "an empty one",
            "one with a space",
            "one with a line break",
            "one with a letter outside ASCII",
            "one of 256 characters",
            "a number",
        ],
    )
    async def test_refuses_an_idempotency_key_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch, key: str
    ) -> None:
        calls = record(monkeypatch)
        message = "idempotency_key must be 1 to 255 letters, digits or signs, with no space."
        with pytest.raises(OneCLIError, match=f"^{re.escape(message)}$"):
            await owner().vaults.create(name="Prod", idempotency_key=key)
        assert calls == []

    async def test_takes_an_idempotency_key_of_255_visible_characters(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        key = "k" * 255
        calls = record(monkeypatch, in_order(json_answer(201, vault("vlt_1", "Prod"))))
        await owner().vaults.create(name="Prod", idempotency_key=key)
        assert calls[0].headers["idempotency-key"] == key

    async def test_on_response_hears_of_every_answer_and_never_a_secret(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: list[ResponseInfo] = []
        unavailable = v2_error("unavailable", "Not now.", "req_1")
        answers = (
            json_answer(503, unavailable, {"x-request-id": "req_1"}),
            json_answer(201, STARTED, {"x-request-id": "req_2"}),
        )
        record(monkeypatch, in_order(*answers))
        oc = owner(on_response=seen.append)
        with pytest.raises(OneCLIApiError) as caught:
            await oc.vaults.get("vlt_1", max_retries=0)
        assert caught.value.request_id == "req_1"
        await oc.agent_sessions.create(vault_id="vlt_1", services="all")
        assert [(i.method, i.path, i.status, i.request_id, i.attempt) for i in seen] == [
            ("GET", "/v2/vaults/vlt_1", 503, "req_1", 1),
            ("POST", "/v2/agent-sessions", 201, "req_2", 1),
        ]
        for info in seen:
            assert sorted(vars(info) if hasattr(info, "__dict__") else info.__slots__) == [
                "attempt",
                "duration_ms",
                "method",
                "path",
                "request_id",
                "status",
            ]
        assert KEY not in repr(seen)
        assert TOKEN not in repr(seen)

    def test_refuses_an_on_response_that_is_not_callable(self) -> None:
        with pytest.raises(OneCLIError, match=r"^on_response must be callable\.$"):
            owner(on_response="log")
