"""The parts of the client against a stub transport.

The port of node-sdk's test/client.test.ts. The kept /v1 call is not in this
SDK, so its tests are not either.
"""

from __future__ import annotations

import pickle
import re
import traceback
from datetime import UTC, datetime
from importlib.metadata import version
from typing import TYPE_CHECKING, Any, cast

import httpx2
import pytest

from onecli import (
    CLIENT_HEADER,
    SDK_VERSION,
    AsyncOneCLI,
    AsyncOneCLIAgentSession,
    AsyncOneCLIIdentity,
    OneCLIApiError,
    OneCLIError,
    OneCLIRequestError,
)
from onecli.types import (
    AgentSessionDetails,
    ApprovalList,
    KeySourceWrite,
    NetworkTarget,
    ServiceRequest,
    SessionCheck,
    SessionCheckApp,
    SessionCheckUnknown,
)
from tests._async.recording import record, stub_client
from tests.stubs import RecordedCall, in_order, json_answer, v2_error

if TYPE_CHECKING:
    from collections.abc import Callable

pytestmark = pytest.mark.anyio

# Made from parts, so no key-shaped text is in this file.
KEY = "_".join(["oc", "key", "ownersecret0123456789"])
TOKEN = "_".join(["oc", "agent", "sessionsecret0123456789"])
AUTH_KEY = "_".join(["oc", "auth", "identitysecret0123456789"])
URL = "https://api.test"

VAULT = {
    "id": "v1",
    "name": "Prod",
    "slug": None,
    "canManage": True,
    "sessionCount": 0,
    "serviceCount": 0,
    "memberCount": 1,
    "lastUsedAt": None,
    "createdAt": "2026-11-28T00:00:00Z",
    "mcpUrl": "https://mcp.test/mcp/v1",
}
SELF = {
    "id": "s1",
    "name": "bot",
    "expiresAt": None,
    "vault": {"id": "v1", "name": "Prod"},
    "gateway": {"address": "gw.example:443", "scheme": "https"},
}
HEALTH = {"status": "ok", "version": "x", "timestamp": "t"}
SUMMARY = {
    "id": "s1",
    "name": "bot",
    "vaultId": "v1",
    "vault": {"id": "v1", "name": "Prod", "logoUrl": None},
    "kind": None,
    "provider": None,
    "runtime": "docker",
    "status": "live",
    "startedBy": {"via": "key", "person": "Dana", "keyName": "ci", "yourKey": None},
    "serviceCount": 1,
    "createdAt": "2026-11-30T00:00:00.000Z",
    "expiresAt": "2026-12-01T00:00:00.000Z",
    "endedAt": None,
    "lastUsedAt": None,
}
SESSION = {
    **SUMMARY,
    "services": [{"id": "svc1", "kind": "api_key", "name": "k", "app": None, "shared": False}],
}
# What starting a session answers: the session, its token once, and the gateway.
STARTED = {
    **SESSION,
    "token": TOKEN,
    "gateway": {"address": "gw.example:10255", "scheme": "http"},
}


def owner() -> AsyncOneCLI:
    return AsyncOneCLI(key=KEY, url=URL)


def session() -> AsyncOneCLIAgentSession:
    return AsyncOneCLI.agent_session(token=TOKEN, url=URL)


def identity() -> AsyncOneCLIIdentity:
    return AsyncOneCLI.identity(auth_key=AUTH_KEY, url=URL)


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
        await session().status()
        await owner().health()
        assert version("onecli-sdk") == SDK_VERSION
        for call in calls:
            assert call.headers[CLIENT_HEADER.lower()] == f"python-sdk/{SDK_VERSION}"

    async def test_sends_the_bearer_of_the_part_and_none_on_public_calls(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (
            json_answer(200, VAULT),
            json_answer(200, SELF),
            json_answer(200, HEALTH),
            json_answer(200, VAULT),
        )
        calls = record(monkeypatch, in_order(*answers))
        await owner().vaults.get("v1")
        await session().status()
        await owner().health()
        await identity().vaults.get("v1")
        assert calls[0].headers["authorization"] == f"Bearer {KEY}"
        assert calls[1].headers["authorization"] == f"Bearer {TOKEN}"
        assert "authorization" not in calls[2].headers
        assert calls[3].headers["authorization"] == f"Bearer {AUTH_KEY}"


class TestTheWrongKeyFailsAtOnce:
    @pytest.mark.parametrize(
        ("key", "message"),
        [
            (TOKEN, r"OneCLI\.agent_session\(\)"),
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

    def test_the_owner_part_refuses_a_machines_auth_key_and_names_the_identity_part(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError) as caught:
            AsyncOneCLI(key=AUTH_KEY)
        assert str(caught.value) == (
            "This is a machine's auth key. Use OneCLI.identity() for the identity part. "
            "OneCLI(key=...) needs a managing key (oc_key_...)."
        )
        monkeypatch.setenv("ONECLI_API_KEY", AUTH_KEY)
        with pytest.raises(OneCLIError, match=r"OneCLI\.identity\(\)"):
            AsyncOneCLI()
        assert calls == []

    @pytest.mark.parametrize(
        "auth_key", [KEY, "some-other-word", "oc_" + "0123456789abcdef" * 4, "oc_scim_abc"]
    )
    def test_the_identity_part_refuses(
        self, monkeypatch: pytest.MonkeyPatch, auth_key: str
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError) as caught:
            AsyncOneCLI.identity(auth_key=auth_key)
        assert str(caught.value) == (
            "OneCLI.identity() needs a machine's auth key (oc_auth_...) "
            "or a device key (oc_device_...). For a managing key use OneCLI(key=...)."
        )
        assert calls == []

    def test_the_identity_part_refuses_an_agent_sessions_token_and_names_its_part(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError) as caught:
            AsyncOneCLI.identity(auth_key=TOKEN)
        assert str(caught.value) == (
            "This is an agent session's token. Use OneCLI.agent_session() for the session's "
            "own part. OneCLI.identity(auth_key=...) needs a machine's auth key (oc_auth_...) "
            "or a device key (oc_device_...)."
        )
        assert calls == []

    @pytest.mark.parametrize("auth_key", [None, "", "   "])
    def test_the_identity_part_needs_an_auth_key(
        self, monkeypatch: pytest.MonkeyPatch, auth_key: str | None
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError) as caught:
            AsyncOneCLI.identity(auth_key=auth_key)
        assert str(caught.value) == (
            "No auth key: pass one to OneCLI.identity(auth_key=...) or set ONECLI_AUTH_KEY."
        )
        assert calls == []

    def test_the_identity_part_refuses_characters_a_key_never_has(self) -> None:
        with pytest.raises(OneCLIError, match="The key has characters a key never has"):
            AsyncOneCLI.identity(auth_key=f"{AUTH_KEY}-tail")

    def test_the_sessions_part_refuses_a_machines_auth_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=r"an agent session's token \(oc_agent_\.\.\.\)"):
            AsyncOneCLI.agent_session(token=AUTH_KEY)
        assert calls == []

    async def test_the_identity_part_reads_its_auth_key_and_its_address_from_the_environment(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ONECLI_AUTH_KEY", AUTH_KEY)
        monkeypatch.setenv("ONECLI_API_HOST", "https://host.test")
        calls = record(monkeypatch)
        assert isinstance(AsyncOneCLI.identity(), AsyncOneCLIIdentity)
        # ONECLI_API_HOST is what the CLI on the same machine reads.
        await AsyncOneCLI.identity().me()
        # ONECLI_URL wins over it, and a url that is given over both.
        monkeypatch.setenv("ONECLI_URL", URL)
        await AsyncOneCLI.identity().me()
        await AsyncOneCLI.identity(url="https://option.test").me()
        assert [call.headers["host"] for call in calls] == ["host.test", "api.test", "option.test"]
        assert lines(calls) == ["GET /v2/identity"] * 3
        for call in calls:
            assert call.headers["authorization"] == f"Bearer {AUTH_KEY}"

    async def test_each_part_reads_only_its_own_key_from_the_environment(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The owner part never reads ONECLI_AUTH_KEY, and the identity part
        # never reads ONECLI_API_KEY.
        calls = record(monkeypatch)
        monkeypatch.setenv("ONECLI_AUTH_KEY", AUTH_KEY)
        with pytest.raises(OneCLIError, match=r"^No key"):
            await AsyncOneCLI(url=URL).vaults.list()
        monkeypatch.setenv("ONECLI_AUTH_KEY", "")
        monkeypatch.setenv("ONECLI_API_KEY", KEY)
        with pytest.raises(OneCLIError, match=r"^No auth key"):
            AsyncOneCLI.identity()
        assert calls == []

    @pytest.mark.parametrize("token", [KEY, "anything", "oc_scim_abc"])
    def test_the_sessions_part_refuses(self, monkeypatch: pytest.MonkeyPatch, token: str) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=r"OneCLI\(key=\.\.\.\)"):
            AsyncOneCLI.agent_session(token=token)
        assert calls == []

    def test_the_sessions_part_refuses_characters_a_token_never_has(self) -> None:
        with pytest.raises(OneCLIError, match="characters a token never has"):
            AsyncOneCLI.agent_session(token=f"{TOKEN} x")

    def test_the_sessions_part_needs_a_token(self) -> None:
        with pytest.raises(OneCLIError, match="ONECLI_AGENT_TOKEN"):
            AsyncOneCLI.agent_session()
        with pytest.raises(OneCLIError, match="ONECLI_AGENT_TOKEN"):
            AsyncOneCLI.agent_session(token="")

    def test_the_owner_part_needs_a_key(self) -> None:
        # An empty key is not refused here, as in node-sdk: the server answers 401.
        assert repr(AsyncOneCLI(url=URL)) == "AsyncOneCLI(url='https://api.test')"

    async def test_reads_keys_from_the_environment(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ONECLI_AGENT_TOKEN", TOKEN)
        monkeypatch.setenv("ONECLI_URL", URL)
        monkeypatch.setenv("ONECLI_API_KEY", KEY)
        calls = record(monkeypatch, in_order(json_answer(200, SELF), json_answer(200, VAULT)))
        assert isinstance(AsyncOneCLI.agent_session(), AsyncOneCLIAgentSession)
        await AsyncOneCLI.agent_session().status()
        await AsyncOneCLI().vaults.get("v1")
        assert [call.headers["authorization"] for call in calls] == [
            f"Bearer {TOKEN}",
            f"Bearer {KEY}",
        ]
        assert lines(calls) == ["GET /v2/agent-sessions/me", "GET /v2/vaults/v1"]

    async def test_the_sessions_part_also_reads_onecli_api_host(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ONECLI_API_HOST", "https://host.test")
        record(monkeypatch, in_order(json_answer(200, SELF)))
        me = AsyncOneCLI.agent_session(token=TOKEN)
        assert repr(me) == "AsyncOneCLIAgentSession(url='https://host.test')"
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
            AsyncOneCLI.agent_session(token=TOKEN, url="")
        with pytest.raises(OneCLIError, match=message):
            AsyncOneCLI.identity(auth_key=AUTH_KEY, url="")
        with pytest.raises(OneCLIError, match=message):
            await AsyncOneCLI.signup(computer="agent", url="")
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
            AsyncOneCLI.agent_session(token=TOKEN, url=URL, timeout=timeout)
        with pytest.raises(OneCLIError, match="timeout"):
            AsyncOneCLI.identity(auth_key=AUTH_KEY, url=URL, timeout=timeout)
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
        created = await oc.vaults.create(name="Prod", idempotency_key="k1")
        assert created.mcp_url == "https://mcp.test/mcp/v1"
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

    async def test_services(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answers = (
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(201, {}),
            json_answer(200, {}),
            json_answer(200, {}),
            json_answer(204),
            json_answer(204),
            json_answer(200, {"service": "allow", "tools": []}),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        await oc.services.list("v1", deleted=True)
        await oc.services.create(
            "v1", kind="api_key", name="k", value="s3cret", host_pattern="api.example.com"
        )
        await oc.services.update("i1", name="n", if_match=3)
        await oc.services.set_value("i1", "new", if_match=4)
        await oc.services.delete("i1")
        await oc.services.delete("i1", destroy=True)
        await oc.services.set_permissions("i1", service="ask")
        assert lines(calls) == [
            "GET /v2/vaults/v1/services?deleted=true",
            "POST /v2/vaults/v1/services",
            "PATCH /v2/services/i1",
            "PUT /v2/services/i1/value",
            "DELETE /v2/services/i1",
            "DELETE /v2/services/i1?destroy=true",
            "PUT /v2/services/i1/permissions",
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
        assert calls[6].body == {"service": "ask"}

    async def test_the_rest_of_services(self, monkeypatch: pytest.MonkeyPatch) -> None:
        version_row = {"version": 2, "createdAt": "t", "createdBy": None}
        answers = (
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(201, {}),
            json_answer(200, {}),
            json_answer(200, {}),
            json_answer(200, {"data": [version_row]}),
            json_answer(200, {}),
            json_answer(200, {"service": None, "tools": []}),
            json_answer(200, {"service": None, "tools": []}),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        await oc.services.list("v1", deleted=False, limit=2, cursor="c")
        await oc.services.create("v1", kind="llm_key", provider="anthropic", value="s3cret")
        await oc.services.get("i1")
        await oc.services.restore("i1", idempotency_key="r1")
        assert [v.version for v in await oc.services.versions("i1")] == [2]
        await oc.services.restore_version("i1", 2)
        await oc.services.get_permissions("i1")
        tools = [{"tool": "send", "level": "never"}]
        await oc.services.set_permissions("i1", service=None, tools=tools)
        assert lines(calls) == [
            "GET /v2/vaults/v1/services?deleted=false&limit=2&cursor=c",
            "POST /v2/vaults/v1/services",
            "GET /v2/services/i1",
            "POST /v2/services/i1/restore",
            "GET /v2/services/i1/versions",
            "POST /v2/services/i1/versions/2/restore",
            "GET /v2/services/i1/permissions",
            "PUT /v2/services/i1/permissions",
        ]
        assert calls[1].body == {"kind": "llm_key", "provider": "anthropic", "value": "s3cret"}
        assert calls[3].headers["idempotency-key"] == "r1"
        assert "idempotency-key" in calls[5].headers
        assert calls[7].body == {"service": None, "tools": tools}

    async def test_a_services_injection_config_takes_python_or_api_names(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, {}), json_answer(201, {})))
        for config in ({"header_name": "X-Key"}, {"headerName": "X-Key"}):
            await owner().services.create(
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

    async def test_services_iterate(self, monkeypatch: pytest.MonkeyPatch) -> None:
        service = {"id": "i1", "kind": "api_key", "name": "k"}
        answers = (
            json_answer(200, {"data": [service], "nextCursor": "c2"}),
            json_answer(200, {"data": [], "nextCursor": None}),
        )
        calls = record(monkeypatch, in_order(*answers))
        assert [i.id async for i in owner().services.iterate("v1", deleted=True)] == ["i1"]
        assert lines(calls) == [
            "GET /v2/vaults/v1/services?deleted=true",
            "GET /v2/vaults/v1/services?deleted=true&cursor=c2",
        ]

    async def test_vault_sources(self, monkeypatch: pytest.MonkeyPatch) -> None:
        source = {"id": "src1", "provider": "onepassword", "name": "Team", "status": "paired"}
        answers = (
            json_answer(200, {"data": [source], "nextCursor": "c2"}),
            json_answer(200, {"data": [source], "nextCursor": "c2"}),
            json_answer(200, {"data": [], "nextCursor": None}),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        assert [s.id for s in (await oc.vaults.sources("v1", limit=1)).data] == ["src1"]
        assert [s.id async for s in oc.vaults.iterate_sources("v1")] == ["src1"]
        assert lines(calls) == [
            "GET /v2/vaults/v1/sources?limit=1",
            "GET /v2/vaults/v1/sources",
            "GET /v2/vaults/v1/sources?cursor=c2",
        ]

    async def test_connect_source_sends_the_providers_own_secret(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        source = {"id": "src1", "provider": "onepassword", "name": None, "status": "paired"}
        calls = record(monkeypatch, in_order(json_answer(201, source), json_answer(200, source)))
        oc = owner()
        made = await oc.vaults.connect_source(
            "v1", provider="onepassword", service_account_token="ops-made-up"
        )
        assert made.id == "src1"
        await oc.vaults.connect_source("v1", provider="bitwarden", pairing_code="a_b")
        assert lines(calls) == ["POST /v2/vaults/v1/sources"] * 2
        assert [call.body for call in calls] == [
            {"provider": "onepassword", "serviceAccountToken": "ops-made-up"},
            {"provider": "bitwarden", "pairingCode": "a_b"},
        ]
        # The server refuses an Idempotency-Key here.
        assert all("idempotency-key" not in call.headers for call in calls)

    @pytest.mark.parametrize(
        "given",
        [
            {"provider": "onepassword"},
            {"provider": "onepassword", "service_account_token": ""},
            {"provider": "onepassword", "pairing_code": "code-made-up"},
            {
                "provider": "onepassword",
                "service_account_token": "token-made-up",
                "pairing_code": "code-made-up",
            },
            {"provider": "bitwarden", "service_account_token": "token-made-up"},
            {
                "provider": "bitwarden",
                "pairing_code": "code-made-up",
                "service_account_token": "token-made-up",
            },
        ],
        ids=repr,
    )
    async def test_connect_source_takes_the_providers_secret_alone(
        self, monkeypatch: pytest.MonkeyPatch, given: dict[str, str]
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(
            OneCLIError, match=re.escape("vaults.connect_source with provider")
        ) as caught:
            await cast("Any", owner().vaults.connect_source)("v1", **given)
        assert "made-up" not in str(caught.value)
        assert calls == []

    @pytest.mark.parametrize(
        ("provider", "field", "secret"),
        [
            (
                "onepassword",
                "service_account_token",
                "ops_" + "eyJzaWduSW5BZGRyZXNzIjoibXkuZXhhbXBsZSJ9" * 3,
            ),
            ("bitwarden", "pairing_code", "0123456789abcdef" * 4 + "_" + "fedcba9876543210" * 4),
        ],
    )
    async def test_a_secret_the_server_echoes_never_reaches_an_error(
        self, monkeypatch: pytest.MonkeyPatch, provider: str, field: str, secret: str
    ) -> None:
        echo = f"refused {secret} here"
        detail = {"field": field, "issue": "connection_rejected", "message": echo}
        body = {"error": {"code": "validation_failed", "message": echo, "details": [detail]}}
        record(monkeypatch, in_order(json_answer(422, body)))
        connect = cast("Any", owner().vaults.connect_source)
        with pytest.raises(OneCLIApiError) as caught:
            await connect("v1", provider=provider, **{field: secret})
        error = caught.value
        assert error.details[0].issue == "connection_rejected"
        assert error.details[0].message == "refused [redacted] here"
        printed = "".join(traceback.format_exception(error))
        for text in (error.message, error.reason, str(error), repr(error), printed):
            assert secret not in text

    async def test_connect_and_check_are_not_sent_again_after_they_may_have_run(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        down = json_answer(503, v2_error("unavailable", "Down."))
        calls = record(monkeypatch, in_order(down, down))
        oc = owner()
        with pytest.raises(OneCLIApiError):
            await oc.vaults.connect_source("v1", provider="bitwarden", pairing_code="a_b")
        with pytest.raises(OneCLIApiError):
            await oc.sources.check("src1", "op://a/b/c")
        assert lines(calls) == ["POST /v2/vaults/v1/sources", "POST /v2/sources/src1/checks"]

    async def test_sources(self, monkeypatch: pytest.MonkeyPatch) -> None:
        details = {
            "id": "src1",
            "provider": "onepassword",
            "capabilities": {"browse": True, "search": False},
            "usedBy": 2,
            "live": {"connected": False, "problem": "unavailable"},
        }
        entry = {
            "id": "e1",
            "kind": "field",
            "name": "credential",
            "detail": None,
            "ref": "op://a/b/c",
        }
        answers = (
            json_answer(200, details),
            json_answer(200, {"data": [entry], "nextCursor": None}),
            json_answer(200, {"data": [entry], "nextCursor": "c2"}),
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(200, {"found": True}),
            json_answer(204),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        got = await oc.sources.get("src1")
        assert got.live.problem == "unavailable"
        assert got.used_by == 2
        page = await oc.sources.entries("src1", parent="i1", search="open", limit=5, cursor="c")
        assert [e.ref for e in page.data] == ["op://a/b/c"]
        assert [e.id async for e in oc.sources.iterate_entries("src1", search="x")] == ["e1"]
        assert (await oc.sources.check("src1", "op://a/b/c")).found is True
        await oc.sources.disconnect("src1")
        assert lines(calls) == [
            "GET /v2/sources/src1",
            "GET /v2/sources/src1/entries?parent=i1&search=open&limit=5&cursor=c",
            "GET /v2/sources/src1/entries?search=x",
            "GET /v2/sources/src1/entries?search=x&cursor=c2",
            "POST /v2/sources/src1/checks",
            "DELETE /v2/sources/src1",
        ]
        assert calls[4].body == {"ref": "op://a/b/c"}

    async def test_a_failed_check_says_why_in_the_first_detail(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        detail = {"field": "ref", "issue": "not_found", "message": "No such item."}
        body = {"error": {"code": "validation_failed", "message": "No.", "details": [detail]}}
        record(monkeypatch, in_order(json_answer(422, body)))
        with pytest.raises(OneCLIApiError) as caught:
            await owner().sources.check("src1", "op://a/b/c")
        assert caught.value.status_code == 422
        assert caught.value.details[0].issue == "not_found"

    async def test_a_key_reads_its_value_from_a_source(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        service = {"id": "i1", "kind": "llm_key", "name": "k", "source": None}
        answers = (
            json_answer(
                201,
                {
                    **service,
                    "source": {"provider": "onepassword", "ref": "op://a/b/c", "label": None},
                },
            ),
            json_answer(201, service),
            json_answer(200, {}),
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(200, {"data": [service], "nextCursor": None}),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        op = {"provider": "onepassword", "ref": "op://a/b/c"}
        made = await oc.services.create("v1", kind="llm_key", provider="openai", source=op)
        assert made.source is not None
        assert made.source.ref == "op://a/b/c"
        bw = KeySourceWrite(provider="bitwarden", ref="bw://x/password", label=["Mail"])
        await oc.services.create(
            "v1", kind="api_key", name="k", source=bw, host_pattern="api.example.com"
        )
        await oc.services.set_value("i1", source=op, if_match=2)
        await oc.services.list("v1", source="bitwarden")
        assert [s.id async for s in oc.services.iterate("v1", source="onepassword")] == ["i1"]
        assert lines(calls) == [
            "POST /v2/vaults/v1/services",
            "POST /v2/vaults/v1/services",
            "PUT /v2/services/i1/value",
            "GET /v2/vaults/v1/services?source=bitwarden",
            "GET /v2/vaults/v1/services?source=onepassword",
        ]
        assert [call.body for call in calls[:3]] == [
            {"kind": "llm_key", "provider": "openai", "source": op},
            {
                "kind": "api_key",
                "name": "k",
                "source": {"provider": "bitwarden", "ref": "bw://x/password", "label": ["Mail"]},
                "hostPattern": "api.example.com",
            },
            {"source": op},
        ]

    @pytest.mark.parametrize("both", [True, False], ids=["both", "neither"])
    async def test_a_key_takes_a_value_or_a_source(
        self, monkeypatch: pytest.MonkeyPatch, both: bool
    ) -> None:
        calls = record(monkeypatch)
        given: dict[str, object] = (
            {"value": "v", "source": {"provider": "onepassword", "ref": "op://a/b/c"}}
            if both
            else {}
        )
        create = cast("Any", owner().services.create)
        set_value = cast("Any", owner().services.set_value)
        with pytest.raises(
            OneCLIError, match=re.escape("services.create needs a value or a source")
        ):
            await create("v1", kind="llm_key", provider="openai", **given)
        with pytest.raises(
            OneCLIError, match=re.escape("services.set_value needs a value or a source")
        ):
            await set_value("i1", if_match=1, **given)
        assert calls == []

    async def test_agent_sessions_create_sends_the_vault_the_services_and_an_iso_end(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, STARTED)))
        made = await owner().agent_sessions.create(
            vault_id="v1",
            services=["svc1"],
            runtime="docker",
            expires_at=datetime(2026, 12, 1, tzinfo=UTC),
        )
        assert calls[0].line == "POST /v2/agent-sessions"
        assert calls[0].body == {
            "vaultId": "v1",
            "services": ["svc1"],
            "runtime": "docker",
            "expiresAt": "2026-12-01T00:00:00.000Z",
        }
        assert wire(made.gateway) == {"address": "gw.example:10255", "scheme": "http"}
        assert made.token == TOKEN
        assert (made.id, made.name, made.vault_id, made.status) == ("s1", "bot", "v1", "live")
        assert [service.id for service in made.services] == ["svc1"]
        assert made.service_count == 1
        assert made.vault is not None
        assert made.vault.name == "Prod"
        assert made.started_by is not None
        assert made.started_by.via == "key"

    async def test_agent_sessions_create_sends_every_setting(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(*[json_answer(201, STARTED)] * 3))
        create = owner().agent_sessions.create
        await create(
            vault_name="Prod",
            services="all",
            name="nightly",
            kind="claude",
            provider="e2b",
            runtime="docker",
            ttl_seconds=600,
            home="/home/agent/.onecli",
        )
        await create(vault_id="v1", services=(), no_expiry=True)
        # With no lifetime the body says nothing, and the server gives one hour.
        await create(vault_id="v1", services=("a", "b"))
        assert [call.body for call in calls] == [
            {
                "vaultName": "Prod",
                "services": "all",
                "name": "nightly",
                "kind": "claude",
                "provider": "e2b",
                "runtime": "docker",
                "expiresIn": 600,
            },
            {"vaultId": "v1", "services": [], "noExpiry": True},
            {"vaultId": "v1", "services": ["a", "b"]},
        ]
        # The vault's name goes as it is: the server finds the vault.
        assert lines(calls) == ["POST /v2/agent-sessions"] * 3

    async def test_agent_sessions_create_never_gives_all_when_services_is_left_out(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        body = v2_error("validation_failed", "services is required.")
        calls = record(monkeypatch, in_order(json_answer(422, body), json_answer(422, body)))
        create = cast("Any", owner().agent_sessions.create)
        # The type checkers refuse this call (tests/_async/shapes.py). Python
        # itself refuses it too, before any call.
        with pytest.raises(TypeError, match="services"):
            await create(vault_id="v1")
        assert calls == []
        # Sent anyway with a value that is no list, the body goes without
        # `services` and the server answers 422.
        for odd in (None, 7):
            with pytest.raises(OneCLIApiError) as caught:
                await create(vault_id="v1", services=odd)
            assert caught.value.status_code == 422
        assert [call.body for call in calls] == [{"vaultId": "v1"}] * 2

    @pytest.mark.parametrize(
        "vault",
        [{}, {"vault_id": "v1", "vault_name": "Prod"}, {"vault_id": ""}, {"vault_name": ""}],
        ids=repr,
    )
    async def test_agent_sessions_create_needs_exactly_one_vault(
        self, monkeypatch: pytest.MonkeyPatch, vault: dict[str, str]
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match="a vault_id or a vault_name, and not both"):
            await cast("Any", owner().agent_sessions.create)(services="all", **vault)
        assert calls == []

    async def test_agent_sessions_list_get_rename_extend_end(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (
            json_answer(200, {"data": [SUMMARY], "nextCursor": None}),
            json_answer(200, SESSION),
            json_answer(200, SESSION),
            json_answer(200, SESSION),
            json_answer(200, SESSION),
            json_answer(200, SESSION),
            json_answer(204),
            json_answer(204),
            json_answer(204),
        )
        calls = record(monkeypatch, in_order(*answers))
        sessions = owner().agent_sessions
        listed = await sessions.list(vault="v1", status="live")
        assert [wire(row) for row in listed.data] == [SUMMARY]
        assert isinstance(await sessions.get("s1"), AgentSessionDetails)
        assert (await sessions.rename("s1", name="x")).id == "s1"
        await sessions.extend("s1", ttl_seconds=900)
        await sessions.extend("s1", expires_at="2026-12-24T00:00:00Z")
        await sessions.extend("s1", no_expiry=True)
        await sessions.add_service("s1", "svc/2")
        await sessions.remove_service("s1", "svc2")
        await sessions.end("s1")
        assert lines(calls) == [
            "GET /v2/agent-sessions?vault=v1&status=live",
            "GET /v2/agent-sessions/s1",
            "PATCH /v2/agent-sessions/s1",
            "PATCH /v2/agent-sessions/s1",
            "PATCH /v2/agent-sessions/s1",
            "PATCH /v2/agent-sessions/s1",
            "PUT /v2/agent-sessions/s1/services/svc%2F2",
            "DELETE /v2/agent-sessions/s1/services/svc2",
            "DELETE /v2/agent-sessions/s1",
        ]
        assert [call.body for call in calls[2:6]] == [
            {"name": "x"},
            {"expiresIn": 900},
            {"expiresAt": "2026-12-24T00:00:00Z"},
            {"noExpiry": True},
        ]
        assert calls[6].body is None

    async def test_agent_sessions_name_the_chat_app_that_started_one_over_mcp(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        started_by = {
            "via": "mcp",
            "person": "Dana",
            "keyName": None,
            "yourKey": None,
            "identity": None,
            "mcpApp": {"id": "claude", "name": "Claude"},
        }
        answers = (
            json_answer(200, {"data": [{**SUMMARY, "startedBy": started_by}], "nextCursor": None}),
            json_answer(200, {**SESSION, "startedBy": started_by}),
        )
        record(monkeypatch, in_order(*answers))
        sessions = owner().agent_sessions
        listed = (await sessions.list()).data[0]
        for session in (listed, await sessions.get("s1")):
            assert session.started_by.via == "mcp"
            assert session.started_by.mcp_app is not None
            assert session.started_by.mcp_app.id == "claude"
            assert session.started_by.mcp_app.name == "Claude"

    async def test_agent_sessions_list_gives_a_paused_session_under_live(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Paused is not over: the list's "live" filter gives it, and the row says which it is.
        paused = {**SUMMARY, "id": "s2", "status": "paused"}
        answers = (
            json_answer(200, {"data": [SUMMARY, paused], "nextCursor": None}),
            json_answer(200, {**SESSION, "id": "s2", "status": "paused"}),
        )
        calls = record(monkeypatch, in_order(*answers))
        sessions = owner().agent_sessions
        listed = await sessions.list(vault="v1", status="live")
        assert [(row.id, row.status) for row in listed.data] == [("s1", "live"), ("s2", "paused")]
        assert [wire(row) for row in listed.data] == [SUMMARY, paused]
        assert (await sessions.get("s2")).status == "paused"
        assert lines(calls) == [
            "GET /v2/agent-sessions?vault=v1&status=live",
            "GET /v2/agent-sessions/s2",
        ]

    async def test_a_conflict_says_why_in_the_first_detail(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # A start refused with 409: details[0] says why and on which field.
        ambiguous = {
            "error": {
                "code": "conflict",
                "message": "More than one vault has this name.",
                "details": [{"field": "vaultName", "issue": "ambiguous", "message": "Ambiguous."}],
                "requestId": None,
            }
        }
        over = {"error": {"code": "conflict", "message": "The session is over.", "requestId": None}}
        calls = record(monkeypatch, in_order(json_answer(409, ambiguous), json_answer(409, over)))
        sessions = owner().agent_sessions
        with pytest.raises(OneCLIApiError) as started:
            await sessions.create(vault_name="prod", services="all", name="box")
        with pytest.raises(OneCLIApiError) as renamed:
            await sessions.rename("s1", name="box")
        for caught in (started, renamed):
            assert (caught.value.status_code, caught.value.code) == (409, "conflict")
        assert (started.value.details[0].field, started.value.details[0].issue) == (
            "vaultName",
            "ambiguous",
        )
        assert renamed.value.details == []
        # Neither is sent again: a 409 is an answer.
        assert lines(calls) == ["POST /v2/agent-sessions", "PATCH /v2/agent-sessions/s1"]

    async def test_agent_sessions_extend_needs_exactly_one_end(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        extend = cast("Any", owner().agent_sessions.extend)
        with pytest.raises(OneCLIError, match=r"^agent_sessions\.extend needs one of ttl_seconds"):
            await extend("s1")
        with pytest.raises(OneCLIError, match="Give only one of"):
            await extend("s1", ttl_seconds=600, no_expiry=True)
        assert calls == []

    async def test_agent_sessions_iterate(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answers = (
            json_answer(200, {"data": [{"id": "s1"}], "nextCursor": "c2"}),
            json_answer(200, {"data": [{"id": "s2"}], "nextCursor": None}),
        )
        calls = record(monkeypatch, in_order(*answers))
        rows = owner().agent_sessions.iterate(
            vault="v1", q="ci", service="svc/1", status="ended", limit=1
        )
        assert [row.id async for row in rows] == ["s1", "s2"]
        assert lines(calls) == [
            "GET /v2/agent-sessions?vault=v1&q=ci&service=svc%2F1&status=ended&limit=1",
            "GET /v2/agent-sessions?vault=v1&q=ci&service=svc%2F1&status=ended&limit=1&cursor=c2",
        ]

    async def test_agent_sessions_list_by_service_alone_sends_only_that(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(200, {"data": [], "nextCursor": None})))
        assert (await owner().agent_sessions.list(service="svc_1")).data == []
        assert lines(calls) == ["GET /v2/agent-sessions?service=svc_1"]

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

    async def test_a_waiting_request_says_whether_it_was_kept_and_where_it_stands(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        row: dict[str, object] = {
            "id": "p1",
            "vaultId": "v1",
            "sessionId": "ses_1",
            "sessionName": "box",
            "app": None,
            "serviceId": None,
            "tool": None,
            "request": {
                "method": "POST",
                "host": "api.stripe.com",
                "path": "/v1/refunds",
                "action": None,
                "details": [],
            },
            "createdAt": "2026-12-22T10:00:00.000Z",
            "expiresAt": "2026-12-22T10:15:00.000Z",
            "kept": True,
            "state": "sending",
            "sendFailure": "unreachable",
            "status": "pending",
        }
        record(monkeypatch, in_order(json_answer(200, {"data": [row], "truncated": False})))
        (waiting,) = (await owner().approvals.list(vault="v1")).data
        assert (waiting.kept, waiting.state, waiting.send_failure) == (
            True,
            "sending",
            "unreachable",
        )

    async def test_a_waiting_request_says_whether_only_its_command_can_be_approved(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # OneCLI could not keep this call: approve is refused on it.
        row: dict[str, object] = {
            "id": "p1",
            "vaultId": "v1",
            "sessionId": "ses_1",
            "sessionName": "box",
            "app": None,
            "serviceId": None,
            "tool": None,
            "request": {
                "method": "PUT",
                "host": "uploads.example.com",
                "path": "/reports/q4.pdf",
                "action": None,
                "details": [],
            },
            "createdAt": "2026-12-22T10:00:00.000Z",
            "expiresAt": "2026-12-22T10:15:00.000Z",
            "kept": True,
            "state": "waiting",
            "sendFailure": None,
            "command": "upload q4.pdf",
            "commandOnly": True,
            "commandReadsOnly": False,
            "status": "pending",
        }
        # A read of the same command: approving the command there covers its reads only.
        read = {**row, "id": "p2", "commandOnly": False, "commandReadsOnly": True}
        record(monkeypatch, in_order(json_answer(200, {"data": [row, read], "truncated": False})))
        waiting, reading = (await owner().approvals.list(vault="v1")).data
        assert (waiting.command, waiting.command_only, waiting.kept, waiting.state) == (
            "upload q4.pdf",
            True,
            True,
            "waiting",
        )
        assert (waiting.command_reads_only, reading.command_reads_only) == (False, True)
        assert reading.command_only is False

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
            await owner().services.delete(bad)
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
        once = AsyncOneCLI.agent_session(token=TOKEN, url=URL, max_retries=0)
        with pytest.raises(OneCLIApiError) as caught:
            await once.services()
        assert caught.value.retry_after == 7

    async def test_keep_the_status_line_for_a_body_that_is_not_the_error_shape(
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
            ("unknown", "OneCLI returned 400", []),
            ("unknown", "OneCLI returned 500", []),
            ("unknown", "No code.", []),
        ]

    async def test_wrap_a_network_failure_without_the_urls_secrets(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(call: RecordedCall) -> httpx2.Response:
            del call
            msg = f"fetch failed for {TOKEN}"
            raise httpx2.ConnectError(msg)

        record(monkeypatch, broken)
        with pytest.raises(OneCLIError) as caught:
            await AsyncOneCLI.agent_session(token=TOKEN, url=URL, max_retries=0).status()
        assert str(caught.value) == "Could not reach api.test."


class TestNoSecretLeaks:
    SECRETS = (KEY, TOKEN, AUTH_KEY, "oc_agent_fromserver", "s3cretpass")

    def leaks(self, text: str) -> list[str]:
        return [secret for secret in self.SECRETS if secret in text]

    def test_from_a_clients_repr_str_or_vars(self) -> None:
        assert repr(identity()) == "AsyncOneCLIIdentity(url='https://api.test')"
        for client in (owner(), session(), identity()):
            assert self.leaks(repr(client)) == []
            assert self.leaks(str(client)) == []
            assert self.leaks(repr(vars(client))) == []
            with pytest.raises(TypeError, match="cannot be pickled"):
                pickle.dumps(client)

    async def test_from_an_error_that_echoes_a_token_or_a_proxy_url(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        message = (
            f"bad {TOKEN} and {AUTH_KEY} via http://x:oc_agent_fromserver@gw:10255 "
            "and https://u:s3cretpass@h"
        )
        body = v2_error("bad_request", message)
        answers = (
            json_answer(400, body),
            json_answer(500, {"error": message}),
            json_answer(400, body),
        )
        record(monkeypatch, in_order(*answers))
        errors: list[OneCLIApiError] = []
        for call in (session().status, owner().vaults.list, identity().me):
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

    @pytest.mark.parametrize(
        "make",
        [
            lambda: AsyncOneCLI(key=TOKEN),
            lambda: AsyncOneCLI(key=AUTH_KEY),
            lambda: AsyncOneCLI.identity(auth_key=KEY),
            lambda: AsyncOneCLI.identity(auth_key=TOKEN),
            lambda: AsyncOneCLI.identity(auth_key=f"{AUTH_KEY}-tail"),
        ],
        ids=[
            "a token as the key",
            "an auth key as the key",
            "a key as the auth key",
            "a token as the auth key",
            "an auth key with a dash",
        ],
    )
    def test_from_the_wrong_key_error(self, make: Callable[[], object]) -> None:
        with pytest.raises(OneCLIError) as caught:
            make()
        assert self.leaks(str(caught.value)) == []
        assert self.leaks("".join(traceback.format_exception(caught.value))) == []


class TestKeysOrgRulesMcpAppsActivityAndUsage:
    async def test_call_their_routes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        rule = {"id": "r1", "name": "Block"}
        app = {"id": "claude", "name": "Claude", "allowed": True}
        stopped = {**app, "allowed": False, "endedSessionCount": 2}
        answers = (
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(200, {"id": "k1"}),
            json_answer(204),
            json_answer(204),
            json_answer(204),
            json_answer(200, {"data": [rule], "nextCursor": None}),
            json_answer(201, rule),
            json_answer(200, rule),
            json_answer(200, rule),
            json_answer(204),
            json_answer(200, {"data": [app], "nextCursor": None}),
            json_answer(200, stopped),
            json_answer(200, {"data": [], "nextCursor": None}),
            json_answer(200, {"days": 4}),
        )
        calls = record(monkeypatch, in_order(*answers))
        oc = owner()
        await oc.keys.list(limit=2)
        await oc.keys.get("k1")
        await oc.keys.revoke("k1")
        await oc.keys.revoke("k1", revoke_auth_keys=True)
        await oc.keys.revoke("k1", revoke_auth_keys=False)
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
        assert [wire(a) for a in await oc.org_mcp_apps.list()] == [app]
        assert wire(await oc.org_mcp_apps.set("claude", allowed=False)) == stopped
        await oc.activity.list(result="blocked", from_=datetime(2026, 1, 1, tzinfo=UTC))
        await oc.activity.usage(days=14, vault="v1", session="s1")
        assert lines(calls) == [
            "GET /v2/keys?limit=2",
            "GET /v2/keys/k1",
            "DELETE /v2/keys/k1",
            # The auth keys the key made keep working unless the caller says otherwise.
            "DELETE /v2/keys/k1?revokeAuthKeys=true",
            "DELETE /v2/keys/k1",
            "GET /v2/org/rules",
            "POST /v2/org/rules",
            "GET /v2/org/rules/r1",
            "PATCH /v2/org/rules/r1",
            "DELETE /v2/org/rules/r1",
            "GET /v2/org/mcp-apps",
            "PATCH /v2/org/mcp-apps/claude",
            "GET /v2/activity?result=blocked&from=2026-01-01T00%3A00%3A00.000Z",
            "GET /v2/usage?days=14&vault=v1&session=s1",
        ]
        assert calls[6].headers["idempotency-key"] == "i"
        assert calls[6].body == {
            "name": "Block",
            "action": "block",
            "targets": [{"kind": "network", "hostPattern": "x.test"}],
        }
        assert calls[8].body == {"enabled": False}
        assert calls[11].body == {"allowed": False}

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
                vault="v1", session="s1", result="allowed", from_="2026-01-01", to="2026-01-02"
            )
        ]
        assert rows == ["e1"]
        await oc.keys.list()
        assert lines(calls) == [
            "GET /v2/activity?vault=v1&session=s1&result=allowed&from=2026-01-01&to=2026-01-02",
            (
                "GET /v2/activity?vault=v1&session=s1&result=allowed&from=2026-01-01&to=2026-01-02"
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


class TestTheSessionsOwnPart:
    async def test_status_and_services_read_the_sessions_own_routes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        service = {
            "id": "svc1",
            "kind": "api_key",
            "name": "k",
            "app": None,
            "hosts": ["api.example.com"],
            "allows": ["read"],
            "needsApproval": False,
            "state": "working",
            "example": None,
        }
        answers = (
            json_answer(200, SELF),
            json_answer(200, {"data": [service], "nextCursor": None}),
            json_answer(200, {"data": [], "nextCursor": None}),
        )
        calls = record(monkeypatch, in_order(*answers))
        me = session()
        assert wire((await me.status()).gateway) == SELF["gateway"]
        assert [wire(row) async for row in me.iterate_services()] == [service]
        await me.services(limit=5, cursor="c1")
        assert lines(calls) == [
            "GET /v2/agent-sessions/me",
            "GET /v2/agent-sessions/me/services",
            "GET /v2/agent-sessions/me/services?limit=5&cursor=c1",
        ]

    async def test_check_posts_the_call_and_maps_a_503_to_unknown(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        allowed = {
            "decision": "allowed",
            "service": {"id": "svc1"},
            "rule": None,
            "reason": "ok",
            "code": None,
        }
        answers = (
            json_answer(200, allowed),
            json_answer(503, {"decision": "unknown", "reason": "policy not loaded"}),
        )
        calls = record(monkeypatch, in_order(*answers))
        assert (await session().check("get", "https://api.example.com/x")).decision == "allowed"
        assert calls[0].line == "POST /v2/agent-sessions/me/check"
        assert calls[0].body == {"method": "GET", "url": "https://api.example.com/x"}
        assert "idempotency-key" not in calls[0].headers
        unknown = await session().check("GET", "https://api.example.com/x")
        assert unknown == SessionCheckUnknown(decision="unknown", reason="OneCLI returned 503")
        assert len(calls) == 2

    async def test_check_sends_service_id_only_when_given(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(200, {"decision": "allowed"})))
        await session().check("GET", "https://api.example.com/x", service_id="svc_1")
        assert calls[0].body == {
            "method": "GET",
            "url": "https://api.example.com/x",
            "serviceId": "svc_1",
        }

    @pytest.mark.parametrize("service_id", ["", "s" * 65])
    async def test_check_refuses_a_bad_service_id_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch, service_id: str
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=r"^check: serviceId "):
            await session().check("GET", "https://a", service_id=service_id)
        assert calls == []

    async def test_check_names_the_service_a_session_could_ask_for(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answer = {
            "decision": "no_service",
            "service": {"id": "svc9"},
            "rule": None,
            "reason": "The vault has a service for this host that this session was not given.",
            "code": "not_in_session",
        }
        record(monkeypatch, in_order(json_answer(200, answer)))
        found = await session().check("GET", "https://api.example.com/x")
        assert isinstance(found, SessionCheck)
        assert (found.decision, found.code) == ("no_service", "not_in_session")
        assert found.service is not None
        assert found.service.id == "svc9"

    async def test_check_passes_any_other_failure_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        record(monkeypatch, in_order(json_answer(403, {"error": "no"})))
        with pytest.raises(OneCLIApiError) as caught:
            await session().check("GET", "https://api.example.com/x")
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
            await session().check(method, url)
        assert calls == []

    @pytest.mark.parametrize("url", ["HTTPS://a", "http://a?x", "https://a/" + "x" * 8182])
    async def test_check_takes_any_full_http_address(
        self, monkeypatch: pytest.MonkeyPatch, url: str
    ) -> None:
        record(monkeypatch, in_order(json_answer(200, {"decision": "allowed"})))
        assert (await session().check("GET", url)).decision == "allowed"

    async def test_check_asks_about_a_service_and_passes_the_link_and_the_app_on(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answer = {
            "decision": "no_service",
            "service": None,
            "rule": None,
            "reason": "The vault has nothing for gmail.",
            "code": None,
            "url": "https://app.test/v/v1?add=gmail",
            "app": {"id": "gmail", "name": "Gmail"},
            "approveUrl": None,
        }
        calls = record(monkeypatch, in_order(json_answer(200, answer)))
        found = await session().check(service="gmail")
        assert calls[0].body == {"service": "gmail"}
        assert isinstance(found, SessionCheck)
        assert found.url == answer["url"]
        assert found.app == SessionCheckApp(id="gmail", name="Gmail")
        assert found.approve_url is None

    async def test_check_passes_the_approval_link_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answer = {
            "decision": "needs_approval",
            "service": None,
            "rule": None,
            "reason": "A person approves each call.",
            "code": None,
            "url": None,
            "app": None,
            "approveUrl": "https://app.test/approve/s1",
        }
        record(monkeypatch, in_order(json_answer(200, answer)))
        found = await session().check("POST", "https://a/send")
        assert found.decision == "needs_approval"
        assert found.approve_url == "https://app.test/approve/s1"

    @pytest.mark.parametrize(
        "given",
        [
            {"method": "GET", "service": "gmail"},
            {"url": "https://a", "service": "gmail"},
            {"service_id": "svc_1", "service": "gmail"},
            {"service": ""},
            {"service": "s" * 254},
        ],
    )
    async def test_check_refuses_a_bad_service_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch, given: dict[str, str]
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=r"^check: "):
            await session().check(**cast("Any", given))
        assert calls == []

    @pytest.mark.parametrize(
        ("answer", "expected"),
        [
            (
                {"decision": "allowed", "url": None, "app": {"id": "gmail", "name": "Gmail"}},
                (True, None, None),
            ),
            # The session has it: a call only waits for a person's yes.
            ({"decision": "needs_approval", "url": None, "app": None}, (True, None, None)),
            (
                {"decision": "no_service", "url": "https://app.test/a", "app": None},
                (False, "https://app.test/a", "Tap to add gmail: https://app.test/a"),
            ),
            (
                {
                    "decision": "no_service",
                    "url": "https://app.test/a",
                    "app": {"id": "gmail", "name": "Gmail"},
                },
                (False, "https://app.test/a", "Tap to add Gmail: https://app.test/a"),
            ),
            # Nothing a person can do: no line to send.
            ({"decision": "blocked", "url": None, "app": None}, (False, None, None)),
        ],
    )
    async def test_request_service_answers_ready_or_the_line_for_the_person(
        self,
        monkeypatch: pytest.MonkeyPatch,
        answer: dict[str, object],
        expected: tuple[bool, str | None, str | None],
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(200, answer)))
        asked = await session().request_service("gmail")
        assert calls[0].line == "POST /v2/agent-sessions/me/check"
        assert calls[0].body == {"service": "gmail"}
        assert (asked.ready, asked.url, asked.line) == expected
        app = answer["app"]
        assert asked.app == (None if app is None else SessionCheckApp.model_validate(app))

    async def test_request_service_is_not_ready_with_no_line_when_the_server_cannot_tell(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(json_answer(503, {"decision": "unknown"})))
        asked = await session().request_service("api.stripe.com")
        assert asked == ServiceRequest(ready=False, url=None, app=None, line=None)

    async def test_end_ends_the_session_once(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = record(monkeypatch, in_order(json_answer(204)))
        me = session()
        await me.end()
        await me.end()
        assert lines(calls) == ["DELETE /v2/agent-sessions/me"]
        assert calls[0].headers["authorization"] == f"Bearer {TOKEN}"

    @pytest.mark.parametrize(
        "answer",
        [
            json_answer(401, v2_error("unauthenticated", "No such session.")),
            # A proxy's own 401, or a server that is not OneCLI: no code at all.
            json_answer(401, {"message": "Unauthorized"}),
        ],
    )
    async def test_end_is_not_done_when_the_server_does_not_know_the_token(
        self, monkeypatch: pytest.MonkeyPatch, answer: httpx2.Response
    ) -> None:
        # A wrong ONECLI_URL answers this while the session lives on.
        calls = record(monkeypatch, in_order(answer, answer))
        me = session()
        for _ in range(2):
            with pytest.raises(OneCLIApiError) as caught:
                await me.end()
            assert caught.value.status_code == 401
            assert caught.value.code != "session_over"
            assert str(caught.value).endswith(
                "The server does not know this token, so the SDK cannot tell that the "
                "session ended."
            )
        # Not done: the second end() asked again.
        assert len(calls) == 2

    async def test_end_passes_on_any_other_failure_as_it_is(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(json_answer(403, v2_error("forbidden", "No."))))
        with pytest.raises(OneCLIApiError) as caught:
            await session().end()
        assert (caught.value.status_code, caught.value.reason) == (403, "No.")

    async def test_end_does_not_count_a_paused_session_as_ended(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Paused is not over: the 401 is passed on, and the next end() asks again.
        paused = json_answer(401, v2_error("session_paused", "This agent session is paused."))
        calls = record(monkeypatch, in_order(paused, paused, json_answer(204)))
        me = session()
        for _ in range(2):
            with pytest.raises(OneCLIApiError) as caught:
                await me.end()
            assert (caught.value.status_code, caught.value.code) == (401, "session_paused")
        await me.end()
        assert len(calls) == 3

    async def test_end_counts_a_session_that_is_over_as_done(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        over = json_answer(401, v2_error("session_over", "This agent session is over."))
        calls = record(monkeypatch, in_order(over))
        me = session()
        await me.end()
        await me.end()
        assert len(calls) == 1

    async def test_end_can_be_tried_again_after_a_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        answers = (json_answer(500, v2_error("internal", "boom")), json_answer(204))
        calls = record(monkeypatch, in_order(*answers))
        me = AsyncOneCLI.agent_session(token=TOKEN, url=URL, max_retries=0)
        with pytest.raises(OneCLIApiError):
            await me.end()
        await me.end()
        assert len(calls) == 2

    def test_has_no_owner_calls(self) -> None:
        me = session()
        owner_only = (
            "vaults",
            "agent_sessions",
            "approvals",
            "keys",
            "machines",
            "auth_keys",
            "org_rules",
            "org_mcp_apps",
            "activity",
            "v1",
        )
        for name in owner_only:
            assert not hasattr(me, name)
        # It can never start, change or extend a session.
        for name in ("create", "extend", "rename", "add_service"):
            assert not hasattr(me, name)
        assert callable(me.services)


class TestWithNoKey:
    async def test_the_skill_is_read_as_text_with_no_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        page = httpx2.Response(
            200, content=b"# Skill", headers={"content-type": "text/markdown; charset=utf-8"}
        )
        calls = record(monkeypatch, in_order(page))
        assert await owner().skill() == "# Skill"
        assert lines(calls) == ["GET /v2/skill"]
        assert "authorization" not in calls[0].headers

    async def test_a_failed_skill_is_the_api_error_of_every_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(json_answer(500, v2_error("internal", "Down."))))
        with pytest.raises(OneCLIApiError) as caught:
            await owner().skill(max_retries=0)
        assert (caught.value.status_code, caught.value.code) == (500, "internal")

    async def test_a_client_with_no_key_reads_what_needs_none_and_refuses_the_rest_unsent(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("ONECLI_API_KEY", raising=False)
        answers = (json_answer(200, HEALTH), httpx2.Response(200, content=b"# Skill"))
        calls = record(monkeypatch, in_order(*answers))
        oc = AsyncOneCLI(url=URL)
        assert (await oc.health()).status == "ok"
        assert await oc.skill() == "# Skill"
        with pytest.raises(OneCLIError) as caught:
            await oc.vaults.list()
        assert str(caught.value) == "No key: pass one to OneCLI(key=...) or set ONECLI_API_KEY."
        assert not isinstance(caught.value, OneCLIApiError)
        assert lines(calls) == ["GET /v2/health", "GET /v2/skill"]

    @pytest.mark.parametrize("blank", ["   ", "\t\n", "\u00a0"], ids=repr)
    async def test_a_key_of_only_whitespace_is_no_key_and_is_never_sent(
        self, monkeypatch: pytest.MonkeyPatch, blank: str
    ) -> None:
        # Sent, it would be a bare "Bearer" and a 401 that names no cause.
        calls = record(monkeypatch, in_order())
        with pytest.raises(OneCLIError) as caught:
            await AsyncOneCLI(key=blank, url=URL).vaults.list()
        assert str(caught.value) == "No key: pass one to OneCLI(key=...) or set ONECLI_API_KEY."
        assert lines(calls) == []

    def test_a_session_token_of_only_whitespace_is_no_token(self) -> None:
        with pytest.raises(OneCLIError) as caught:
            AsyncOneCLI.agent_session(token="   ", url=URL)
        assert str(caught.value).startswith("No agent session token:")


class TestClosing:
    async def test_a_client_closes_its_pool_and_leaves_a_given_one_open(self) -> None:
        calls: list[RecordedCall] = []
        given = stub_client(in_order(json_answer(200, HEALTH), json_answer(200, SELF)), calls)
        async with AsyncOneCLI(key=KEY, url=URL, http_client=given) as oc:
            await oc.health()
        async with AsyncOneCLI.agent_session(token=TOKEN, url=URL, http_client=given) as me:
            await me.status()
        assert not given.is_closed
        assert len(calls) == 2
        await given.aclose()

    async def test_closing_twice_is_fine(self) -> None:
        oc = owner()
        await oc.aclose()
        await oc.aclose()
        me = session()
        async with me:
            pass
        await me.aclose()
        own = identity()
        async with own:
            pass
        await own.aclose()


def test_the_methods_take_their_options_by_name() -> None:
    with pytest.raises(TypeError):
        cast("Any", owner().vaults.list)("pr")
    assert re.fullmatch(r"\d+\.\d+\.\d+.*", SDK_VERSION)
