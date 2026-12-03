"""``agents.create`` for a sandbox, a vault by name, and the client's retry options.

The port of node-sdk's test/sandbox-agent.test.ts, through the public client
against a stub transport. Stopping a call is in tests/test_cancel.py.
"""

from __future__ import annotations

import random
import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

import pytest

import onecli._lifetime
from onecli import AsyncConnectedAgent, AsyncOneCLI, OneCLIApiError, OneCLIError, ResponseInfo
from onecli.types import KeptAgent
from tests._async.recording import record
from tests.stubs import in_order, json_answer, lost, v2_error

if TYPE_CHECKING:
    import httpx2

    from tests.stubs import RecordedCall

pytestmark = pytest.mark.anyio

URL = "https://api.test"
# Made from parts, so no key-shaped text is in this file.
KEY = "_".join(["oc", "key", "sandboxtest0123456789"])
CRED = "_".join(["oc", "agent", "sandboxtest0123456789"])
HELD = "_".join(["oc", "agent", "heldbefore0123456789"])

NOW = datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC)
NOW_MS = int(NOW.timestamp() * 1000)

CREATED = {
    "id": "agt_1",
    "name": "box",
    "vaultId": "vlt_1",
    "runtime": "linux",
    "provider": None,
    "kind": None,
    "createdAt": "2026-12-02T12:00:00.000Z",
    "expiresAt": "2026-12-02T13:00:15.000Z",
    "gateway": {"address": "gw.test:443", "scheme": "https"},
    "credential": CRED,
}
KEPT = {k: v for k, v in CREATED.items() if k != "credential"}


def ahead(seconds: int) -> str:
    moment = NOW + timedelta(seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def vault(vault_id: str, name: str) -> dict[str, object]:
    return {
        "id": vault_id,
        "name": name,
        "slug": None,
        "private": False,
        "agentCount": 0,
        "itemCount": 0,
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


@pytest.fixture(autouse=True)
def _now(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(onecli._lifetime, "now_ms", lambda: NOW_MS)


class TestAgentsCreateForASandbox:
    async def test_answers_an_agent_with_everything_the_sandbox_needs(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CREATED)))
        agent = await owner().agents.create(vault_id="vlt_1")
        assert isinstance(agent, AsyncConnectedAgent)
        assert agent.id == "agt_1"
        assert agent.credential == CRED
        assert agent.env["HTTPS_PROXY"] == f"https://x:{CRED}@gw.test:443"
        # The API's address is the one this client was made with.
        assert agent.env["ONECLI_API_HOST"] == URL
        assert agent.env["ONECLI_HOME"] == "/tmp/onecli"
        assert agent.allow_hosts == ["gw.test", "api.test"]
        assert agent.base_url("api.example.com") == "https://gw.test/r/api.example.com"
        assert lines(calls) == ["POST /v2/agents"]

    async def test_gives_the_agent_one_hour_when_no_lifetime_is_given(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CREATED)))
        await owner().agents.create(vault_id="vlt_1")
        assert calls[0].body == {"vaultId": "vlt_1", "expiresAt": ahead(3600 + 15)}

    async def test_turns_ttl_seconds_into_the_moment_the_server_wants(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CREATED)))
        await owner().agents.create(vault_id="vlt_1", ttl_seconds=900)
        assert calls[0].body == {"vaultId": "vlt_1", "expiresAt": ahead(900 + 15)}

    async def test_passes_expires_at_on_as_it_is(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answers = (json_answer(201, CREATED), json_answer(201, CREATED))
        calls = record(monkeypatch, in_order(*answers))
        await owner().agents.create(vault_id="vlt_1", expires_at=datetime(2026, 12, 24, tzinfo=UTC))
        await owner().agents.create(vault_id="vlt_1", expires_at="2026-12-24T00:00:00Z")
        assert calls[0].body == {"vaultId": "vlt_1", "expiresAt": "2026-12-24T00:00:00.000Z"}
        assert calls[1].body == {"vaultId": "vlt_1", "expiresAt": "2026-12-24T00:00:00Z"}

    async def test_sends_no_expiry_only_when_no_expiry_true_is_written(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (json_answer(201, CREATED), json_answer(201, CREATED))
        calls = record(monkeypatch, in_order(*answers))
        await owner().agents.create(vault_id="vlt_1", no_expiry=True)
        await owner().agents.create(vault_id="vlt_1", no_expiry=False)
        assert calls[0].body == {"vaultId": "vlt_1"}
        assert calls[1].body == {"vaultId": "vlt_1", "expiresAt": ahead(3600 + 15)}

    async def test_sends_the_words_that_describe_the_agent_and_keeps_home_to_itself(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CREATED)))
        agent = await owner().agents.create(
            vault_id="vlt_1",
            name="nightly",
            runtime="docker",
            host="box-7",
            provider="e2b",
            kind="claude",
            ttl_seconds=600,
            home="/home/agent/.onecli/",
        )
        assert calls[0].body == {
            "vaultId": "vlt_1",
            "name": "nightly",
            "runtime": "docker",
            "host": "box-7",
            "provider": "e2b",
            "kind": "claude",
            "expiresAt": ahead(615),
        }
        assert agent.env["ONECLI_HOME"] == "/home/agent/.onecli"
        assert agent.env["SSL_CERT_FILE"] == "/home/agent/.onecli/ca-bundle.pem"

    async def test_sends_no_idempotency_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CREATED)))
        await owner().agents.create(vault_id="vlt_1")
        assert "idempotency-key" not in calls[0].headers

    async def test_is_never_sent_twice_when_the_answer_is_lost(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, lost)
        with pytest.raises(OneCLIError) as caught:
            await owner().agents.create(vault_id="vlt_1")
        assert str(caught.value) == "Could not reach api.test."
        assert lines(calls) == ["POST /v2/agents"]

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
            await cast("Any", owner().agents.create)(**options)
        assert calls == []

    async def test_with_a_held_credential_on_the_same_vault_answers_the_kept_agent(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(200, KEPT)))
        agent = await owner().agents.create(vault_id="vlt_1", held_credential=HELD)
        assert isinstance(agent, KeptAgent)
        assert agent.model_dump(mode="json", by_alias=True, exclude_unset=True) == KEPT
        assert calls[0].headers["onecli-agent-credential"] == HELD

    async def test_with_a_held_credential_and_replace_answers_the_new_agent(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CREATED)))
        agent = await owner().agents.create(vault_id="vlt_2", held_credential=HELD, replace=True)
        assert isinstance(agent, AsyncConnectedAgent)
        assert calls[0].body == {"vaultId": "vlt_2", "replace": True, "expiresAt": ahead(3615)}


class TestTheAgentsDisconnect:
    async def test_deletes_this_agent_once_however_often_it_is_called(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CREATED), json_answer(204)))
        agent = await owner().agents.create(vault_id="vlt_1")
        await agent.disconnect()
        await agent.disconnect()
        assert lines(calls) == ["POST /v2/agents", "DELETE /v2/agents/agt_1"]

    async def test_counts_a_404_as_done(self, monkeypatch: pytest.MonkeyPatch) -> None:
        gone = json_answer(404, v2_error("not_found", "No such agent."))
        record(monkeypatch, in_order(json_answer(201, CREATED), gone))
        agent = await owner().agents.create(vault_id="vlt_1")
        await agent.disconnect()

    async def test_runs_when_the_with_block_ends(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CREATED), json_answer(204)))
        oc = owner()
        async with await oc.agents.create(vault_id="vlt_1") as agent:
            assert agent.id == "agt_1"
        assert lines(calls) == ["POST /v2/agents", "DELETE /v2/agents/agt_1"]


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

    async def test_agents_create_with_vault_name_looks_the_vault_up_then_connects(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (page([vault("vlt_1", "Production")]), json_answer(201, CREATED))
        calls = record(monkeypatch, in_order(*answers))
        agent = await owner().agents.create(vault_name="Production", ttl_seconds=600)
        assert isinstance(agent, AsyncConnectedAgent)
        assert lines(calls) == ["GET /v2/vaults?q=Production&limit=100", "POST /v2/agents"]
        assert calls[1].body == {"vaultId": "vlt_1", "expiresAt": ahead(615)}

    @pytest.mark.parametrize(
        "vaults",
        [[], [vault("vlt_1", "Production"), vault("vlt_2", "Production")]],
        ids=["no vault has the name", "two vaults have the name"],
    )
    async def test_agents_create_makes_no_agent_when(
        self, monkeypatch: pytest.MonkeyPatch, vaults: list[object]
    ) -> None:
        calls = record(monkeypatch, in_order(page(vaults)))
        with pytest.raises(OneCLIError):
            await owner().agents.create(vault_name="Production")
        assert lines(calls) == ["GET /v2/vaults?q=Production&limit=100"]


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
            AsyncOneCLI.agent(credential=CRED, url=URL, max_retries=cast("Any", max_retries))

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
            json_answer(201, CREATED, {"x-request-id": "req_2"}),
        )
        record(monkeypatch, in_order(*answers))
        oc = owner(on_response=seen.append)
        with pytest.raises(OneCLIApiError) as caught:
            await oc.vaults.get("vlt_1", max_retries=0)
        assert caught.value.request_id == "req_1"
        await oc.agents.create(vault_id="vlt_1")
        assert [(i.method, i.path, i.status, i.request_id, i.attempt) for i in seen] == [
            ("GET", "/v2/vaults/vlt_1", 503, "req_1", 1),
            ("POST", "/v2/agents", 201, "req_2", 1),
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
        assert CRED not in repr(seen)

    def test_refuses_an_on_response_that_is_not_callable(self) -> None:
        with pytest.raises(OneCLIError, match=r"^on_response must be callable\.$"):
            owner(on_response="log")
