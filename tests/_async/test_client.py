"""Both parts of the client against a stub transport.

The port of node-sdk's test/client.test.ts. The kept /v1 call is not in this
SDK, so its tests are not either.
"""

from __future__ import annotations

import pickle
import re
import traceback
from datetime import UTC, datetime
from importlib.metadata import version
from typing import Any, cast
from unittest.mock import ANY

import httpx2
import pytest

from onecli import (
    CLIENT_HEADER,
    SDK_VERSION,
    AsyncOneCLI,
    AsyncOneCLIAgent,
    OneCLIApiError,
    OneCLIError,
    OneCLIRequestError,
)
from onecli.types import AgentCheckUnknown, ApprovalList, NetworkTarget
from tests._async.recording import record, stub_client
from tests.stubs import RecordedCall, in_order, json_answer, v2_error

pytestmark = pytest.mark.anyio

# Made from parts, so no key-shaped text is in this file.
KEY = "_".join(["oc", "key", "ownersecret0123456789"])
CRED = "_".join(["oc", "agent", "agentsecret0123456789"])
URL = "https://api.test"

VAULT = {
    "id": "v1",
    "name": "Prod",
    "slug": None,
    "private": False,
    "agentCount": 0,
    "itemCount": 0,
    "lastUsedAt": None,
    "createdAt": "2026-11-28T00:00:00Z",
}
SELF = {
    "id": "a1",
    "name": "bot",
    "runtime": "linux",
    "expiresAt": None,
    "vault": {"id": "v1", "name": "Prod"},
    "gateway": {"address": "gw.example:443", "scheme": "https"},
}
HEALTH = {"status": "ok", "version": "x", "timestamp": "t"}


def owner() -> AsyncOneCLI:
    return AsyncOneCLI(key=KEY, url=URL)


def agent() -> AsyncOneCLIAgent:
    return AsyncOneCLI.agent(credential=CRED, url=URL)


def lines(calls: list[RecordedCall]) -> list[str]:
    return [call.line for call in calls]


def wire(model: object) -> object:
    """A model as the server's JSON, to compare with what was sent."""
    dump = getattr(model, "model_dump", None)
    assert dump is not None
    return dump(mode="json", by_alias=True, exclude_unset=True)


class TestTheClientHeader:
    async def test_names_this_package_and_its_version_on_every_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = json_answer(200, {"data": [], "nextCursor": None})
        calls = record(
            monkeypatch, in_order(page, json_answer(200, SELF), json_answer(200, HEALTH))
        )
        await owner().vaults.list()
        await agent().status()
        await owner().health()
        assert version("onecli-sdk") == SDK_VERSION
        for call in calls:
            assert call.headers[CLIENT_HEADER.lower()] == f"python-sdk/{SDK_VERSION}"

    async def test_sends_the_bearer_of_the_part_and_none_on_public_calls(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (json_answer(200, VAULT), json_answer(200, SELF), json_answer(200, HEALTH))
        calls = record(monkeypatch, in_order(*answers))
        await owner().vaults.get("v1")
        await agent().status()
        await owner().health()
        assert calls[0].headers["authorization"] == f"Bearer {KEY}"
        assert calls[1].headers["authorization"] == f"Bearer {CRED}"
        assert "authorization" not in calls[2].headers


class TestTheWrongKeyFailsAtOnce:
    @pytest.mark.parametrize(
        ("key", "message"),
        [
            (CRED, r"OneCLI\.agent\(\)"),
            ("oc_connect_abc", "connect token"),
            ("aoc_abc", r"old agent token\. OneCLI 3\.0 no longer accepts it"),
            ("oat_abc", "managing key"),
            ("oc_poll_abc", "managing key"),
            ("oc_scim_abc", "managing key"),
        ],
    )
    def test_the_owner_part_refuses(
        self, monkeypatch: pytest.MonkeyPatch, key: str, message: str
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=message):
            AsyncOneCLI(key=key)
        assert calls == []

    @pytest.mark.parametrize("credential", [KEY, "oc_old_project_key", "oc_connect_abc"])
    def test_the_agent_part_refuses(self, monkeypatch: pytest.MonkeyPatch, credential: str) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=r"OneCLI\(key=\.\.\.\)"):
            AsyncOneCLI.agent(credential=credential)
        assert calls == []

    def test_the_agent_part_refuses_characters_a_credential_never_has(self) -> None:
        with pytest.raises(OneCLIError, match="characters a credential never has"):
            AsyncOneCLI.agent(credential=f"{CRED} x")

    def test_the_agent_part_needs_a_credential(self) -> None:
        with pytest.raises(OneCLIError, match="ONECLI_AGENT_CREDENTIAL"):
            AsyncOneCLI.agent()
        with pytest.raises(OneCLIError, match="ONECLI_AGENT_CREDENTIAL"):
            AsyncOneCLI.agent(credential="")

    def test_the_owner_part_needs_a_key(self) -> None:
        # An empty key is not refused here, as in node-sdk: the server answers 401.
        assert repr(AsyncOneCLI(url=URL)) == "AsyncOneCLI(url='https://api.test')"

    async def test_reads_keys_from_the_environment(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ONECLI_AGENT_CREDENTIAL", CRED)
        monkeypatch.setenv("ONECLI_URL", URL)
        monkeypatch.setenv("ONECLI_API_KEY", KEY)
        calls = record(monkeypatch, in_order(json_answer(200, SELF), json_answer(200, VAULT)))
        assert isinstance(AsyncOneCLI.agent(), AsyncOneCLIAgent)
        await AsyncOneCLI.agent().status()
        await AsyncOneCLI().vaults.get("v1")
        assert [call.headers["authorization"] for call in calls] == [
            f"Bearer {CRED}",
            f"Bearer {KEY}",
        ]
        assert lines(calls) == ["GET /v2/agents/me", "GET /v2/vaults/v1"]

    async def test_the_agent_part_also_reads_onecli_api_host(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ONECLI_API_HOST", "https://host.test")
        record(monkeypatch, in_order(json_answer(200, SELF)))
        me = AsyncOneCLI.agent(credential=CRED)
        assert repr(me) == "AsyncOneCLIAgent(url='https://host.test')"
        # The owner part does not: its default is the hosted API.
        assert repr(AsyncOneCLI(key=KEY)) == "AsyncOneCLI(url='https://api.onecli.sh')"
        await me.status()

    def test_a_given_setting_wins_over_the_environment(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ONECLI_URL", "https://env.test")
        monkeypatch.setenv("ONECLI_API_KEY", "_".join(["oc", "agent", "fromenv"]))
        assert repr(AsyncOneCLI(key=KEY, url=URL)) == "AsyncOneCLI(url='https://api.test')"

    @pytest.mark.parametrize(
        ("url", "message"),
        [
            ("https://u:p@api.test", "user or password"),
            ("file:///etc", "http:// or https://"),
            ("https://api.test/?x=1", "query"),
            ("https://api.test/#f", "query"),
            ("https://api.test/?", "query"),
            ("not a url", "not a valid URL"),
            ("https://", "not a valid URL"),
        ],
    )
    def test_refuses_a_url_that_is_not_plain_http(self, url: str, message: str) -> None:
        with pytest.raises(OneCLIError, match=message):
            AsyncOneCLI(key=KEY, url=url)

    async def test_an_empty_url_is_refused_not_read_as_left_out(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # As node-sdk's `url ?? ...`: only a url left out falls back.
        monkeypatch.setenv("ONECLI_URL", URL)
        calls = record(monkeypatch)
        message = r"^The OneCLI url is not a valid URL\.$"
        with pytest.raises(OneCLIError, match=message):
            AsyncOneCLI(key=KEY, url="")
        with pytest.raises(OneCLIError, match=message):
            AsyncOneCLI.agent(credential=CRED, url="")
        with pytest.raises(OneCLIError, match=message):
            await AsyncOneCLI.connect("oc_connect_abc", url="")
        assert calls == []

    def test_keeps_a_url_with_a_path_and_drops_its_trailing_slashes(self) -> None:
        oc = AsyncOneCLI(key=KEY, url="https://api.test/base//")
        assert repr(oc) == "AsyncOneCLI(url='https://api.test/base')"

    @pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
    def test_refuses_a_timeout_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch, timeout: float
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match="timeout"):
            AsyncOneCLI(key=KEY, url=URL, timeout=timeout)
        with pytest.raises(OneCLIError, match="timeout"):
            AsyncOneCLI.agent(credential=CRED, url=URL, timeout=timeout)
        assert calls == []


class TestTheOwnerPart:
    async def test_vaults(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answers = (
            json_answer(200, {"data": [VAULT], "nextCursor": None}),
            json_answer(201, VAULT),
            json_answer(200, VAULT),
            json_answer(204),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        assert [wire(v) for v in (await oc.vaults.list(q="pr", limit=5)).data] == [VAULT]
        await oc.vaults.create(name="Prod", idempotency_key="k1")
        await oc.vaults.rename("v1", name="Prod2")
        await oc.vaults.delete("v/1")
        assert lines(calls) == [
            "GET /v2/vaults?q=pr&limit=5",
            "POST /v2/vaults",
            "PATCH /v2/vaults/v1",
            "DELETE /v2/vaults/v%2F1",
        ]
        assert calls[1].headers["idempotency-key"] == "k1"
        assert calls[1].body == {"name": "Prod"}
        assert calls[2].body == {"name": "Prod2"}

    async def test_walks_every_page_and_stops_on_a_repeated_cursor(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (
            json_answer(200, {"data": [VAULT], "nextCursor": "c2"}),
            json_answer(200, {"data": [{**VAULT, "id": "v2"}], "nextCursor": None}),
            json_answer(200, {"data": [], "nextCursor": "c"}),
            json_answer(200, {"data": [], "nextCursor": "c"}),
        )
        calls = record(monkeypatch, in_order(*answers))
        ids = [vault.id async for vault in owner().vaults.iterate()]
        assert ids == ["v1", "v2"]
        assert calls[1].line == "GET /v2/vaults?cursor=c2"
        with pytest.raises(OneCLIError, match="cursor twice"):
            async for _ in owner().vaults.iterate():
                pass

    async def test_iterate_keeps_the_search_and_page_size(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (
            json_answer(200, {"data": [VAULT], "nextCursor": "c2"}),
            json_answer(200, {"data": [], "nextCursor": None}),
        )
        calls = record(monkeypatch, in_order(*answers))
        assert [v.id async for v in owner().vaults.iterate(q="pr", limit=1)] == ["v1"]
        assert lines(calls) == [
            "GET /v2/vaults?q=pr&limit=1",
            "GET /v2/vaults?q=pr&limit=1&cursor=c2",
        ]

    async def test_the_connect_token(self, monkeypatch: pytest.MonkeyPatch) -> None:
        token = "_".join(["oc", "connect", "x"])
        made = {"enabled": True, "createdAt": "t", "lastUsedAt": None, "connectToken": token}
        status = {"enabled": False, "createdAt": None, "lastUsedAt": None}
        answers = (json_answer(201, made), json_answer(204), json_answer(200, status))
        calls = record(monkeypatch, in_order(*answers))
        created = await owner().vaults.connect_token.create("v1")
        assert created.connect_token == token
        assert token not in repr(created)
        await owner().vaults.connect_token.disable("v1")
        assert (await owner().vaults.connect_token.get("v1")).enabled is False
        assert lines(calls) == [
            "POST /v2/vaults/v1/connect-token",
            "DELETE /v2/vaults/v1/connect-token",
            "GET /v2/vaults/v1/connect-token",
        ]
        assert "idempotency-key" not in calls[0].headers

    async def test_one_use_connect_tokens(self, monkeypatch: pytest.MonkeyPatch) -> None:
        row = {
            "id": "t1",
            "vaultId": "v1",
            "name": "box",
            "provider": None,
            "createdAt": "t",
            "expiresAt": "t2",
        }
        token = "_".join(["oc", "connect", "oneuse"])
        answers = (
            json_answer(200, {"data": [row], "nextCursor": "c2"}),
            json_answer(200, {"data": [row], "nextCursor": "c2"}),
            json_answer(200, {"data": [{**row, "id": "t2"}], "nextCursor": None}),
            json_answer(201, {**row, "connectToken": token}),
            json_answer(201, {**row, "connectToken": token}),
            json_answer(204),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        listed = await oc.vaults.connect_tokens.list("v1", limit=1)
        assert [wire(t) for t in listed.data] == [row]
        ids = [t.id async for t in oc.vaults.connect_tokens.iterate("v1")]
        assert ids == ["t1", "t2"]
        made = await oc.vaults.connect_tokens.create("v1", name="box", expires_in_minutes=5)
        assert made.connect_token == token
        await oc.vaults.connect_tokens.create("v1")
        await oc.vaults.connect_tokens.revoke("v1", "t/1")
        assert lines(calls) == [
            "GET /v2/vaults/v1/connect-tokens?limit=1",
            "GET /v2/vaults/v1/connect-tokens",
            "GET /v2/vaults/v1/connect-tokens?cursor=c2",
            "POST /v2/vaults/v1/connect-tokens",
            "POST /v2/vaults/v1/connect-tokens",
            "DELETE /v2/vaults/v1/connect-tokens/t%2F1",
        ]
        assert calls[3].body == {"name": "box", "expiresInMinutes": 5}
        assert calls[4].body == {}
        for call in calls:
            assert "idempotency-key" not in call.headers

    async def test_one_use_connect_tokens_refuse_an_empty_id_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match="id is required"):
            await owner().vaults.connect_tokens.create("")
        with pytest.raises(OneCLIError, match="id is required"):
            await owner().vaults.connect_tokens.revoke("v1", "")
        assert calls == []

    async def test_items(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answers = (
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(201, {}),
            json_answer(200, {}),
            json_answer(200, {}),
            json_answer(204),
            json_answer(204),
            json_answer(200, {"item": "allow", "tools": []}),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        await oc.items.list("v1", deleted=True)
        await oc.items.create(
            "v1", kind="api_key", name="k", value="s3cret", host_pattern="api.example.com"
        )
        await oc.items.update("i1", name="n", if_match=3)
        await oc.items.set_value("i1", "new", if_match=4)
        await oc.items.delete("i1")
        await oc.items.delete("i1", destroy=True)
        await oc.items.set_permissions("i1", item="ask")
        assert lines(calls) == [
            "GET /v2/vaults/v1/items?deleted=true",
            "POST /v2/vaults/v1/items",
            "PATCH /v2/items/i1",
            "PUT /v2/items/i1/value",
            "DELETE /v2/items/i1",
            "DELETE /v2/items/i1?destroy=true",
            "PUT /v2/items/i1/permissions",
        ]
        assert calls[1].body == {
            "kind": "api_key",
            "name": "k",
            "value": "s3cret",
            "hostPattern": "api.example.com",
        }
        assert calls[2].headers["if-match"] == '"3"'
        assert calls[2].body == {"name": "n"}
        assert calls[3].headers["if-match"] == '"4"'
        assert calls[3].body == {"value": "new"}
        assert calls[6].body == {"item": "ask"}

    async def test_the_rest_of_items(self, monkeypatch: pytest.MonkeyPatch) -> None:
        version_row = {"version": 2, "createdAt": "t", "createdBy": None}
        answers = (
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(201, {}),
            json_answer(200, {}),
            json_answer(200, {}),
            json_answer(200, {"data": [version_row]}),
            json_answer(200, {}),
            json_answer(200, {"item": None, "tools": []}),
            json_answer(200, {"item": None, "tools": []}),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        await oc.items.list("v1", deleted=False, limit=2, cursor="c")
        await oc.items.create("v1", kind="llm_key", provider="anthropic", value="s3cret")
        await oc.items.get("i1")
        await oc.items.restore("i1", idempotency_key="r1")
        assert [v.version for v in await oc.items.versions("i1")] == [2]
        await oc.items.restore_version("i1", 2)
        await oc.items.get_permissions("i1")
        tools = [{"tool": "send", "level": "never"}]
        await oc.items.set_permissions("i1", item=None, tools=tools)
        assert lines(calls) == [
            "GET /v2/vaults/v1/items?deleted=false&limit=2&cursor=c",
            "POST /v2/vaults/v1/items",
            "GET /v2/items/i1",
            "POST /v2/items/i1/restore",
            "GET /v2/items/i1/versions",
            "POST /v2/items/i1/versions/2/restore",
            "GET /v2/items/i1/permissions",
            "PUT /v2/items/i1/permissions",
        ]
        assert calls[1].body == {"kind": "llm_key", "provider": "anthropic", "value": "s3cret"}
        assert calls[3].headers["idempotency-key"] == "r1"
        assert "idempotency-key" in calls[5].headers
        assert calls[7].body == {"item": None, "tools": tools}

    async def test_an_items_injection_config_takes_python_or_api_names(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, {}), json_answer(201, {})))
        for config in ({"header_name": "X-Key"}, {"headerName": "X-Key"}):
            await owner().items.create(
                "v1",
                kind="api_key",
                name="k",
                value="v",
                host_pattern="h",
                injection_config=config,
            )
        assert [call.body for call in calls] == [
            {
                "kind": "api_key",
                "name": "k",
                "value": "v",
                "hostPattern": "h",
                "injectionConfig": {"headerName": "X-Key"},
            }
        ] * 2

    async def test_items_iterate(self, monkeypatch: pytest.MonkeyPatch) -> None:
        item = {"id": "i1", "kind": "api_key", "name": "k"}
        answers = (
            json_answer(200, {"data": [item], "nextCursor": "c2"}),
            json_answer(200, {"data": [], "nextCursor": None}),
        )
        calls = record(monkeypatch, in_order(*answers))
        assert [i.id async for i in owner().items.iterate("v1", deleted=True)] == ["i1"]
        assert lines(calls) == [
            "GET /v2/vaults/v1/items?deleted=true",
            "GET /v2/vaults/v1/items?deleted=true&cursor=c2",
        ]

    async def test_agents_create_sends_the_vault_and_an_iso_expiry(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        new_cred = "_".join(["oc", "agent", "new"])
        created = {
            "id": "a1",
            "name": "bot",
            "vaultId": "v1",
            "runtime": "docker",
            "createdAt": "t",
            "expiresAt": "2026-12-01T00:00:00.000Z",
            "gateway": {"address": "gw.example:10255", "scheme": "http"},
            "credential": new_cred,
        }
        calls = record(monkeypatch, in_order(json_answer(201, created)))
        made = await owner().agents.create(
            vault_id="v1", runtime="docker", expires_at=datetime(2026, 12, 1, tzinfo=UTC)
        )
        assert calls[0].body == {
            "vaultId": "v1",
            "runtime": "docker",
            "expiresAt": "2026-12-01T00:00:00.000Z",
        }
        assert "idempotency-key" not in calls[0].headers
        assert wire(made.gateway) == {"address": "gw.example:10255", "scheme": "http"}
        assert made.credential == new_cred

    async def test_agents_list_get_rename_disconnect(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answers = (
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(200, {}),
            json_answer(200, {}),
            json_answer(204),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        await oc.agents.list(vault="v1")
        await oc.agents.get("a1")
        await oc.agents.rename("a1", name="x")
        await oc.agents.disconnect("a1")
        assert lines(calls) == [
            "GET /v2/agents?vault=v1",
            "GET /v2/agents/a1",
            "PATCH /v2/agents/a1",
            "DELETE /v2/agents/a1",
        ]
        assert calls[2].body == {"name": "x"}

    async def test_agents_iterate(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answers = (
            json_answer(200, {"data": [{"id": "a1"}], "nextCursor": "c2"}),
            json_answer(200, {"data": [{"id": "a2"}], "nextCursor": None}),
        )
        calls = record(monkeypatch, in_order(*answers))
        ids = [a.id async for a in owner().agents.iterate(vault="v1", q="b", limit=1)]
        assert ids == ["a1", "a2"]
        assert lines(calls) == [
            "GET /v2/agents?vault=v1&q=b&limit=1",
            "GET /v2/agents?vault=v1&q=b&limit=1&cursor=c2",
        ]

    async def test_approvals(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answers = (
            json_answer(200, {"data": [], "nextCursor": None, "truncated": False}),
            json_answer(200, {"id": "p1", "vaultId": "v1", "status": "approved"}),
        )
        calls = record(monkeypatch, in_order(*answers))
        listed = await owner().approvals.list(vault="v1")
        assert listed == ApprovalList(data=[], truncated=False)
        assert wire(listed) == {"data": [], "truncated": False}
        await owner().approvals.decide("p1", vault="v1", decision="approve")
        assert lines(calls) == ["GET /v2/approvals?vault=v1", "PATCH /v2/approvals/p1"]
        assert calls[1].body == {"vault": "v1", "decision": "approve"}

    async def test_refuses_an_empty_id_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match="id is required"):
            await owner().vaults.get("")
        assert calls == []

    @pytest.mark.parametrize("bad", [".", ".."])
    async def test_refuses_an_id_a_url_parser_would_collapse(
        self, monkeypatch: pytest.MonkeyPatch, bad: str
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError):
            await owner().vaults.delete(bad)
        with pytest.raises(OneCLIError):
            await owner().items.delete(bad)
        assert calls == []


class TestErrors:
    async def test_carry_the_v2_error_shape(self, monkeypatch: pytest.MonkeyPatch) -> None:
        body = v2_error("not_found", "No such vault.", "r1")
        record(monkeypatch, in_order(json_answer(404, body)))
        with pytest.raises(OneCLIApiError) as caught:
            await owner().vaults.get("v9")
        error = caught.value
        assert isinstance(error, OneCLIRequestError)
        assert (error.status_code, error.code, error.reason, error.request_id) == (
            404,
            "not_found",
            "No such vault.",
            "r1",
        )
        assert str(error) == f"[URL={URL}/v2/vaults/v9] [StatusCode=404] No such vault."

    async def test_read_retry_after(self, monkeypatch: pytest.MonkeyPatch) -> None:
        body = v2_error("rate_limited", "slow")
        record(monkeypatch, in_order(json_answer(429, body, {"retry-after": "7"})))
        # One try: with retries on, the SDK would wait the 7 seconds and ask again.
        once = AsyncOneCLI.agent(credential=CRED, url=URL, max_retries=0)
        with pytest.raises(OneCLIApiError) as caught:
            await once.items()
        assert caught.value.retry_after == 7

    async def test_read_the_old_flat_shape_and_any_other_body(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (
            json_answer(400, {"error": "Flat message."}),
            httpx2.Response(500, content=b"<html>"),
            json_answer(422, {"error": {"code": 7, "message": "No code.", "details": "x"}}),
        )
        record(monkeypatch, in_order(*answers))
        errors: list[OneCLIApiError] = []
        for _ in answers:
            with pytest.raises(OneCLIApiError) as caught:
                await owner().vaults.get("v1")
            errors.append(caught.value)
        assert [(e.code, e.reason, e.details) for e in errors] == [
            ("unknown", "Flat message.", []),
            ("unknown", "OneCLI returned 500", []),
            ("unknown", "No code.", []),
        ]

    async def test_wrap_a_network_failure_without_the_urls_secrets(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(call: RecordedCall) -> httpx2.Response:
            del call
            msg = f"fetch failed for {CRED}"
            raise httpx2.ConnectError(msg)

        record(monkeypatch, broken)
        with pytest.raises(OneCLIError) as caught:
            await AsyncOneCLI.agent(credential=CRED, url=URL, max_retries=0).status()
        assert str(caught.value) == "Could not reach api.test."


class TestNoSecretLeaks:
    SECRETS = (KEY, CRED, "oc_agent_fromserver", "s3cretpass")

    def leaks(self, text: str) -> list[str]:
        return [secret for secret in self.SECRETS if secret in text]

    def test_from_a_clients_repr_str_or_vars(self) -> None:
        for client in (owner(), agent()):
            assert self.leaks(repr(client)) == []
            assert self.leaks(str(client)) == []
            assert self.leaks(repr(vars(client))) == []
            with pytest.raises(TypeError, match="cannot be pickled"):
                pickle.dumps(client)

    async def test_from_an_error_that_echoes_a_credential_or_a_proxy_url(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        message = f"bad {CRED} via http://x:oc_agent_fromserver@gw:10255 and https://u:s3cretpass@h"
        body = v2_error("bad_request", message)
        record(monkeypatch, in_order(json_answer(400, body), json_answer(500, {"error": message})))
        errors: list[OneCLIApiError] = []
        for call in (agent().status, owner().vaults.list):
            with pytest.raises(OneCLIApiError) as caught:
                await call()
            errors.append(caught.value)
        for error in errors:
            assert self.leaks(str(error)) == []
            assert self.leaks(repr(error)) == []
            assert self.leaks(error.reason) == []
            assert self.leaks(repr(error.args)) == []
            assert self.leaks("".join(traceback.format_exception(error))) == []
            assert self.leaks(repr(pickle.loads(pickle.dumps(error)))) == []  # noqa: S301 - our own bytes

    def test_from_the_wrong_key_error(self) -> None:
        with pytest.raises(OneCLIError) as caught:
            AsyncOneCLI(key=CRED)
        assert self.leaks(str(caught.value)) == []
        assert self.leaks("".join(traceback.format_exception(caught.value))) == []


class TestKeysOrgRulesActivityAndUsage:
    async def test_call_their_routes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        rule = {"id": "r1", "name": "Block"}
        answers = (
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(200, {"id": "k1"}),
            json_answer(204),
            json_answer(200, {"data": [rule], "nextCursor": None}),
            json_answer(201, rule),
            json_answer(200, rule),
            json_answer(200, rule),
            json_answer(204),
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(200, {"days": 4}),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        await oc.keys.list(limit=2)
        await oc.keys.get("k1")
        await oc.keys.revoke("k1")
        assert [wire(r) for r in await oc.org_rules.list()] == [rule]
        await oc.org_rules.create(
            name="Block",
            action="block",
            targets=[{"kind": "network", "hostPattern": "x.test"}],
            idempotency_key="i",
        )
        await oc.org_rules.get("r1")
        await oc.org_rules.update("r1", enabled=False)
        await oc.org_rules.delete("r1")
        await oc.activity.list(result="blocked", from_=datetime(2026, 1, 1, tzinfo=UTC))
        await oc.activity.usage(days=4, vault="v1")
        assert lines(calls) == [
            "GET /v2/keys?limit=2",
            "GET /v2/keys/k1",
            "DELETE /v2/keys/k1",
            "GET /v2/org/rules",
            "POST /v2/org/rules",
            "GET /v2/org/rules/r1",
            "PATCH /v2/org/rules/r1",
            "DELETE /v2/org/rules/r1",
            "GET /v2/activity?result=blocked&from=2026-01-01T00%3A00%3A00.000Z",
            "GET /v2/usage?days=4&vault=v1",
        ]
        assert calls[4].headers["idempotency-key"] == "i"
        assert calls[4].body == {
            "name": "Block",
            "action": "block",
            "targets": [{"kind": "network", "hostPattern": "x.test"}],
        }
        assert calls[6].body == {"enabled": False}

    async def test_a_rules_parts_take_models_python_names_or_api_names(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(*[json_answer(201, {"id": "r1"})] * 3))
        targets: list[list[object]] = [
            [NetworkTarget(kind="network", host_pattern="x.test")],
            [{"kind": "network", "host_pattern": "x.test"}],
            [{"kind": "network", "hostPattern": "x.test"}],
        ]
        for target in targets:
            await owner().org_rules.create(
                name="Block",
                action="block",
                targets=cast("Any", target),
                conditions=[{"target": "body", "operator": "contains", "text": "x"}],
                identities=[{"type": "vault", "id": "v1"}],
                description="d",
                rate_limit=5,
                rate_limit_window="minute",
                require_approval=True,
                enabled=True,
            )
        sent = {
            "name": "Block",
            "action": "block",
            "targets": [{"kind": "network", "hostPattern": "x.test"}],
            "conditions": [{"target": "body", "operator": "contains", "text": "x"}],
            "identities": [{"type": "vault", "id": "v1"}],
            "description": "d",
            "rateLimit": 5,
            "rateLimitWindow": "minute",
            "requireApproval": True,
            "enabled": True,
        }
        assert [call.body for call in calls] == [sent] * 3

    async def test_a_part_that_fits_no_shape_is_sent_as_written(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, {"id": "r1"})))
        odd = {"kind": "galaxy", "star_name": "x", "nested": [{"a_b": 1}]}
        await owner().org_rules.create(name="Block", action="block", targets=[odd])
        assert calls[0].body == {"name": "Block", "action": "block", "targets": [odd]}

    async def test_a_rule_update_clears_with_none_and_leaves_out_what_is_not_given(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(*[json_answer(200, {"id": "r1"})] * 2))
        await owner().org_rules.update(
            "r1", description=None, rate_limit=None, rate_limit_window=None, conditions=None
        )
        await owner().org_rules.update("r1", name=None, targets=None, rate_limit=7)
        assert [call.body for call in calls] == [
            {"conditions": None, "description": None, "rateLimit": None, "rateLimitWindow": None},
            {"rateLimit": 7},
        ]

    async def test_activity_iterate_and_every_filter(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answers = (
            json_answer(200, {"data": [{"id": "e1"}], "nextCursor": "c2"}),
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(200, {"data": [], "nextCursor": None}),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        rows = [
            row.id
            async for row in oc.activity.iterate(
                vault="v1", agent="a1", result="allowed", from_="2026-01-01", to="2026-01-02"
            )
        ]
        assert rows == ["e1"]
        await oc.keys.list()
        assert lines(calls) == [
            "GET /v2/activity?vault=v1&agent=a1&result=allowed&from=2026-01-01&to=2026-01-02",
            (
                "GET /v2/activity?vault=v1&agent=a1&result=allowed&from=2026-01-01&to=2026-01-02"
                "&cursor=c2"
            ),
            "GET /v2/keys",
        ]

    async def test_keys_iterate(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answers = (
            json_answer(200, {"data": [{"id": "k1"}], "nextCursor": "c2"}),
            json_answer(200, {"data": [], "nextCursor": None}),
        )
        calls = record(monkeypatch, in_order(*answers))
        assert [k.id async for k in owner().keys.iterate()] == ["k1"]
        assert lines(calls) == ["GET /v2/keys", "GET /v2/keys?cursor=c2"]

    async def test_a_moment_without_a_timezone_is_refused(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match="from_ has no timezone"):
            await owner().activity.list(from_=datetime(2026, 1, 1))  # noqa: DTZ001 - the point of the test
        assert calls == []


CONNECTED = {"id": "a1", "vaultId": "v1", "credential": CRED}
TOKEN = "_".join(["oc", "connect", "tok123456"])


class TestConnectingAnAgent:
    async def test_with_a_connect_token_sends_it_as_the_bearer_and_takes_no_vault_id(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CONNECTED)))
        made = await AsyncOneCLI.connect(TOKEN, name="box", url=URL)
        assert wire(made) == CONNECTED
        assert calls[0].line == "POST /v2/agents"
        assert calls[0].headers["authorization"] == f"Bearer {TOKEN}"
        assert calls[0].body == {"name": "box"}

    async def test_sends_a_held_credential_in_its_header_and_replace_in_the_body(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        kept = {"id": "a0", "vaultId": "v1"}
        answers = (json_answer(200, kept), json_answer(201, CONNECTED))
        calls = record(monkeypatch, in_order(*answers))
        await AsyncOneCLI.connect(TOKEN, held_credential=CRED, url=URL)
        await owner().agents.create(vault_id="v2", held_credential=CRED, replace=True)
        assert calls[0].headers["onecli-agent-credential"] == CRED
        assert calls[0].body == {}
        assert calls[1].headers["onecli-agent-credential"] == CRED
        # The owner's create gives a new agent one hour unless told otherwise.
        assert calls[1].body == {"vaultId": "v2", "replace": True, "expiresAt": ANY}

    async def test_sends_every_setting_connect_takes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ONECLI_API_HOST", URL)
        calls = record(monkeypatch, in_order(json_answer(201, CONNECTED)))
        moment = datetime(2026, 12, 24, tzinfo=UTC)
        await AsyncOneCLI.connect(
            TOKEN, name="box", runtime="macos", expires_at=moment, replace=False
        )
        assert calls[0].body == {
            "name": "box",
            "runtime": "macos",
            "expiresAt": "2026-12-24T00:00:00.000Z",
            "replace": False,
        }

    async def test_uses_a_client_it_was_given_and_leaves_it_open(self) -> None:
        calls: list[RecordedCall] = []
        given = stub_client(in_order(json_answer(201, CONNECTED)), calls)
        await AsyncOneCLI.connect(TOKEN, url=URL, http_client=given)
        assert len(calls) == 1
        assert not given.is_closed
        await given.aclose()

    @pytest.mark.parametrize("token", [KEY, CRED, "", "oc_connect_bad token"])
    async def test_refuses_what_is_not_a_connect_token_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch, token: str
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match="connect token"):
            await AsyncOneCLI.connect(token, url=URL)
        assert calls == []


class TestTheAgentPart:
    async def test_status_and_items_read_the_agents_own_routes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        item = {
            "id": "i1",
            "kind": "api_key",
            "name": "k",
            "service": None,
            "hosts": ["api.example.com"],
            "allows": ["read"],
            "needsApproval": False,
            "state": "working",
            "example": None,
        }
        answers = (
            json_answer(200, SELF),
            json_answer(200, {"data": [item], "nextCursor": None}),
            json_answer(200, {"data": [], "nextCursor": None}),
        )
        calls = record(monkeypatch, in_order(*answers))
        me = agent()
        assert wire((await me.status()).gateway) == SELF["gateway"]
        assert [wire(i) async for i in me.iterate_items()] == [item]
        await me.items(limit=5, cursor="c1")
        assert lines(calls) == [
            "GET /v2/agents/me",
            "GET /v2/agents/me/items",
            "GET /v2/agents/me/items?limit=5&cursor=c1",
        ]

    async def test_check_posts_the_call_and_maps_a_503_to_unknown(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        allowed = {
            "decision": "allowed",
            "item": {"id": "i1"},
            "rule": None,
            "reason": "ok",
            "code": None,
        }
        answers = (
            json_answer(200, allowed),
            json_answer(503, {"decision": "unknown", "reason": "policy not loaded"}),
        )
        calls = record(monkeypatch, in_order(*answers))
        assert (await agent().check("get", "https://api.example.com/x")).decision == "allowed"
        assert calls[0].body == {"method": "GET", "url": "https://api.example.com/x"}
        unknown = await agent().check("GET", "https://api.example.com/x")
        assert unknown == AgentCheckUnknown(decision="unknown", reason="OneCLI returned 503")
        assert len(calls) == 2

    async def test_check_passes_any_other_failure_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        record(monkeypatch, in_order(json_answer(403, {"error": "no"})))
        with pytest.raises(OneCLIApiError) as caught:
            await agent().check("GET", "https://api.example.com/x")
        assert caught.value.status_code == 403

    @pytest.mark.parametrize(
        ("method", "url"),
        [
            ("G T", "https://a"),
            ("GET", "ftp://a"),
            ("", "https://a"),
            ("GET", "https://"),
            ("GET", "https://\u3000a"),
            ("GET", "https://a/" + "x" * 8190),
            ("GET", "https://a/" + "\U0001f600" * 4096),
        ],
    )
    async def test_check_refuses_a_bad_method_or_url_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch, method: str, url: str
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=r"^check: "):
            await agent().check(method, url)
        assert calls == []

    @pytest.mark.parametrize("url", ["HTTPS://a", "http://a?x", "https://a/" + "x" * 8182])
    async def test_check_takes_any_full_http_address(
        self, monkeypatch: pytest.MonkeyPatch, url: str
    ) -> None:
        record(monkeypatch, in_order(json_answer(200, {"decision": "allowed"})))
        assert (await agent().check("GET", url)).decision == "allowed"

    async def test_request_gives_an_apps_connect_link_for_an_app_id(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (
            json_answer(200, SELF),
            json_answer(200, {"origins": {"external": "https://app.test/"}}),
        )
        calls = record(monkeypatch, in_order(*answers))
        made = await agent().request(" GitHub ")
        path = "/w/v1/connections?connect=github&source=agent&agent_name=bot&agent_id=a1"
        assert wire(made) == {
            "service": "github",
            "vaultId": "v1",
            "path": path,
            "url": f"https://app.test{path}",
            "message": "Ask your person to add an item for github to the vault Prod. "
            "Do not ask for a key.",
        }
        assert calls[1].line == "GET /v1/instance"
        assert "authorization" not in calls[1].headers

    async def test_request_gives_the_vaults_link_for_a_host(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (
            json_answer(200, SELF),
            json_answer(200, {"origins": {"external": "https://app.test/"}}),
        )
        record(monkeypatch, in_order(*answers))
        made = await agent().request("api.example.com")
        assert made.path == "/w/v1"
        assert made.url == "https://app.test/w/v1"

    async def test_request_encodes_the_agents_name_in_the_link(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (
            json_answer(200, {**SELF, "name": "my bot & co"}),
            json_answer(200, {"origins": {"external": "https://app.test"}}),
        )
        record(monkeypatch, in_order(*answers))
        made = await agent().request("google-calendar")
        assert made.path == (
            "/w/v1/connections?connect=google-calendar&source=agent&agent_name=my+bot+%26+co&agent_id=a1"
        )

    async def test_request_leaves_out_a_name_or_id_the_server_did_not_send(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (
            json_answer(200, {**SELF, "name": "", "id": ""}),
            json_answer(200, {"origins": {"external": "https://app.test:8443"}}),
        )
        record(monkeypatch, in_order(*answers))
        made = await agent().request("github")
        assert made.path == "/w/v1/connections?connect=github&source=agent"
        assert made.url == f"https://app.test:8443{made.path}"

    @pytest.mark.parametrize(
        "origin",
        [
            {"origins": {"external": "https://u:p@evil.test"}},
            {"origins": {"external": "javascript:alert(1)"}},
            {"origins": {"external": "https://app.test/sub"}},
            {"origins": {"external": "https://app.test/?x=1"}},
            {"origins": {"external": "https://app.test/#f"}},
            {"origins": {"external": 42}},
            {"origins": "https://app.test"},
            {},
            [],
        ],
        ids=repr,
    )
    async def test_request_leaves_url_none_for_an_odd_origin(
        self, monkeypatch: pytest.MonkeyPatch, origin: object
    ) -> None:
        record(monkeypatch, in_order(json_answer(200, SELF), json_answer(200, origin)))
        assert (await agent().request("github")).url is None

    @pytest.mark.parametrize(
        "origin",
        [
            "https://app.test/?",
            "https://app.test/#",
            "https://app.test/./",
            "https://app.test/a/..",
        ],
    )
    async def test_request_reads_the_origin_as_a_browser_does(
        self, monkeypatch: pytest.MonkeyPatch, origin: str
    ) -> None:
        answers = (json_answer(200, SELF), json_answer(200, {"origins": {"external": origin}}))
        record(monkeypatch, in_order(*answers))
        assert (await agent().request("api.example.com")).url == "https://app.test/w/v1"

    async def test_request_leaves_url_none_when_the_instance_call_fails(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (json_answer(200, SELF), json_answer(404, {"error": "gone"}))
        record(monkeypatch, in_order(*answers))
        assert (await agent().request("github")).url is None

    @pytest.mark.parametrize("vault", [{"id": "v/1", "name": "x"}, {"name": "x"}, None])
    async def test_request_refuses_a_vault_id_that_is_not_safe(
        self, monkeypatch: pytest.MonkeyPatch, vault: object
    ) -> None:
        record(monkeypatch, in_order(json_answer(200, {**SELF, "vault": vault})))
        with pytest.raises(OneCLIError, match="vault id is not safe"):
            await agent().request("github")

    @pytest.mark.parametrize("service", ["../x", "", " ", "-x", "a" * 101, "a b"])
    async def test_request_refuses_a_bad_service(
        self, monkeypatch: pytest.MonkeyPatch, service: str
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=r"^request: "):
            await agent().request(service)
        assert calls == []

    def test_has_no_owner_calls(self) -> None:
        me = agent()
        for name in ("vaults", "agents", "approvals", "keys", "org_rules", "activity", "v1"):
            assert not hasattr(me, name)
        assert callable(me.items)


class TestClosing:
    async def test_a_client_closes_its_pool_and_leaves_a_given_one_open(self) -> None:
        calls: list[RecordedCall] = []
        given = stub_client(in_order(json_answer(200, HEALTH), json_answer(200, SELF)), calls)
        async with AsyncOneCLI(key=KEY, url=URL, http_client=given) as oc:
            await oc.health()
        async with AsyncOneCLI.agent(credential=CRED, url=URL, http_client=given) as me:
            await me.status()
        assert not given.is_closed
        assert len(calls) == 2
        await given.aclose()

    async def test_closing_twice_is_fine(self) -> None:
        oc = owner()
        await oc.aclose()
        await oc.aclose()
        me = agent()
        async with me:
            pass
        await me.aclose()


def test_the_methods_take_their_options_by_name() -> None:
    with pytest.raises(TypeError):
        cast("Any", owner().vaults.list)("pr")
    assert re.fullmatch(r"\d+\.\d+\.\d+.*", SDK_VERSION)
