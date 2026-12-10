"""Machines and auth keys on the owner part, and the identity part's own calls.

The port of node-sdk's test/machines.test.ts and of the "agentSessions.create
on the identity part" block of its test/agent-sessions.test.ts, through the
public client against a stub transport.
"""

from __future__ import annotations

import copy
import pickle
import re
from typing import TYPE_CHECKING, Any, cast

import httpx2
import pytest

from onecli import (
    AsyncAgentSession,
    AsyncAuthKeys,
    AsyncMachines,
    AsyncOneCLI,
    AsyncOneCLIIdentity,
    AsyncServiceReads,
    AsyncVaultReads,
    CreatedAuthKey,
    OneCLIApiError,
    OneCLIError,
)
from onecli.types import NewAuthKey
from tests._async.recording import fake_clock, record
from tests.stubs import RecordedCall, fail, in_order, json_answer, lost, v2_error

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable

pytestmark = pytest.mark.anyio

URL = "https://api.test"
# Made from parts, so no key-shaped text is in this file.
KEY = "_".join(["oc", "key", "identitiestest0123456789"])
AUTH_KEY = "_".join(["oc", "auth", "identitiestest0123456789"])
TOKEN = "_".join(["oc", "agent", "identitiestest0123456789"])

# A machine, as every machine route answers it.
MACHINE: dict[str, object] = {
    "id": "idn_1",
    "name": "nightly-ci",
    "description": None,
    "vaultId": "vlt_1",
    "paused": False,
    "createdAt": "2026-12-07T12:00:00.000Z",
    "lastUsedAt": None,
    "authKeyCount": 1,
    "liveSessionCount": 0,
    "createdBy": {"person": "Dana", "keyName": None},
    "canChange": True,
}
# An auth key as the lists show it: never the key itself.
LISTED: dict[str, object] = {
    "id": "ak_1",
    "name": "runner",
    "createdAt": "2026-12-07T12:00:00.000Z",
    "expiresAt": "2027-03-07T12:00:00.000Z",
    "lastUsedAt": None,
}
CREATED: dict[str, object] = {**LISTED, "key": AUTH_KEY}
# What GET /v2/identity answers for a machine's auth key.
SELF: dict[str, object] = {
    "identity": {"id": "idn_1", "kind": "machine", "name": "nightly-ci", "vaultId": "vlt_1"},
    "organization": {"id": "org_1", "name": "Acme", "slug": "acme"},
    "key": {"id": "ak_1", "name": "runner", "expiresAt": "2027-03-07T12:00:00.000Z"},
}
STARTER = {
    "id": "idn_1",
    "name": "nightly-ci",
    "kind": "machine",
    "paused": False,
    "deleted": False,
}
# A session a machine started.
STARTED: dict[str, object] = {
    "id": "ses_1",
    "name": "box",
    "vaultId": "vlt_1",
    "vault": {"id": "vlt_1", "name": "Production", "logoUrl": None},
    "kind": None,
    "provider": None,
    "runtime": None,
    "status": "live",
    "startedBy": {
        "via": "identity",
        "person": None,
        "keyName": None,
        "yourKey": None,
        "identity": STARTER,
    },
    "services": [],
    "serviceCount": 0,
    "createdAt": "2026-12-07T12:00:00.000Z",
    "expiresAt": "2026-12-07T13:00:00.000Z",
    "endedAt": None,
    "lastUsedAt": None,
    "gateway": {"address": "gw.test:443", "scheme": "https"},
    "token": TOKEN,
}
MAY_HAVE_RUN = (
    "The call may have run: an auth key may have been made. List the machine's "
    "auth keys with auth_keys.list(machine_id) and revoke the one with your name "
    "with auth_keys.revoke(machine_id, key_id)."
)
UUID = re.compile(r"[0-9a-f-]{36}")


def owner() -> AsyncOneCLI:
    return AsyncOneCLI(key=KEY, url=URL)


def identity_part() -> AsyncOneCLIIdentity:
    return AsyncOneCLI.identity(auth_key=AUTH_KEY, url=URL)


async def drain(rows: AsyncIterator[object]) -> None:
    """Read an iterator to its end."""
    async for _ in rows:
        pass


def lines(calls: list[RecordedCall]) -> list[str]:
    return [call.line for call in calls]


def wire(model: object) -> object:
    """A model as the server's JSON, to compare with what was sent."""
    dump = getattr(model, "model_dump", None)
    assert dump is not None
    return dump(mode="json", by_alias=True, exclude_unset=True)


def page(data: list[object], next_cursor: str | None = None) -> httpx2.Response:
    return json_answer(200, {"data": data, "nextCursor": next_cursor})


def first_then_last(row: dict[str, object], last: dict[str, object]) -> Any:
    """A list of two pages: a call with no cursor and no limit gets the first."""

    def answer(call: RecordedCall) -> httpx2.Response:
        if "cursor" not in call.query and "limit" not in call.query:
            return page([row], "c2")
        return page([last])

    return answer


def issue(status: int, code: str, issue_name: str) -> httpx2.Response:
    body = v2_error(code, "Refused.")
    cast("dict[str, Any]", body["error"])["details"] = [
        {"field": "", "issue": issue_name, "message": "Refused."}
    ]
    return json_answer(status, body)


class TestMachines:
    async def test_lists_a_vaults_machines_and_walks_every_page(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, first_then_last(MACHINE, MACHINE))
        machines = owner().machines
        listed = await machines.list("vlt_1", limit=5)
        assert [wire(row) for row in listed.data] == [MACHINE]
        await machines.list("vlt_1", limit=5, cursor="c9")
        names = [one.name async for one in machines.iterate("vlt_1")]
        assert names == ["nightly-ci", "nightly-ci"]
        assert lines(calls) == [
            "GET /v2/vaults/vlt_1/machines?limit=5",
            "GET /v2/vaults/vlt_1/machines?limit=5&cursor=c9",
            "GET /v2/vaults/vlt_1/machines",
            "GET /v2/vaults/vlt_1/machines?cursor=c2",
        ]

    async def test_makes_one_with_a_key_of_the_sdks_own_so_the_call_is_safe_to_try_again(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        busy = json_answer(503, v2_error("unavailable", "Not now."))
        calls = record(monkeypatch, in_order(busy, json_answer(201, MACHINE)))
        made = await owner().machines.create(
            "vlt_1", name="nightly-ci", description="The nightly run."
        )
        assert wire(made) == MACHINE
        assert lines(calls) == ["POST /v2/vaults/vlt_1/machines"] * 2
        assert calls[0].body == {"name": "nightly-ci", "description": "The nightly run."}
        assert UUID.fullmatch(calls[0].headers["idempotency-key"])
        assert calls[1].headers["idempotency-key"] == calls[0].headers["idempotency-key"]

    async def test_sends_a_callers_own_idempotency_key_and_no_description_that_was_not_given(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, MACHINE)))
        await owner().machines.create("vlt_1", name="nightly-ci", idempotency_key="mine")
        assert calls[0].headers["idempotency-key"] == "mine"
        assert calls[0].body == {"name": "nightly-ci"}

    async def test_reads_renames_pauses_turns_on_and_deletes_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        paused = json_answer(200, {**MACHINE, "paused": True})
        calls = record(monkeypatch, in_order(paused, paused, paused, json_answer(204)))
        machines = owner().machines
        await machines.get("idn_1")
        assert (await machines.update("idn_1", paused=True)).paused is True
        await machines.update("idn_1", name="ci", description=None, paused=False)
        assert await machines.delete("idn_1") is None
        assert lines(calls) == [
            "GET /v2/machines/idn_1",
            "PATCH /v2/machines/idn_1",
            "PATCH /v2/machines/idn_1",
            "DELETE /v2/machines/idn_1",
        ]
        # Only what was given is sent. None clears a description.
        assert calls[1].body == {"paused": True}
        assert calls[2].body == {"name": "ci", "description": None, "paused": False}
        assert calls[3].body is None

    async def test_passes_on_a_taken_name_and_a_machine_a_person_may_not_change(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        forbidden = json_answer(403, v2_error("forbidden", "No."))
        record(monkeypatch, in_order(issue(409, "conflict", "name_taken"), forbidden))
        with pytest.raises(OneCLIApiError) as taken:
            await owner().machines.create("vlt_1", name="nightly-ci")
        assert (taken.value.status_code, taken.value.code) == (409, "conflict")
        assert taken.value.details[0].issue == "name_taken"
        with pytest.raises(OneCLIApiError) as refused:
            await owner().machines.update("idn_2", paused=True)
        assert refused.value.status_code == 403

    async def test_refuses_an_empty_id_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        oc = owner()
        for call in (
            lambda: oc.machines.list(""),
            lambda: oc.machines.create("", name="x"),
            lambda: oc.machines.get(""),
            lambda: oc.machines.delete(""),
            lambda: oc.auth_keys.list(""),
            lambda: oc.auth_keys.create("", name="runner"),
            lambda: oc.auth_keys.revoke("idn_1", ""),
            lambda: oc.auth_keys.revoke("", "ak_1"),
            lambda: oc.machines.update("", paused=True),
            lambda: drain(oc.machines.iterate("")),
            lambda: drain(oc.auth_keys.iterate("")),
        ):
            with pytest.raises(OneCLIError, match="id is required"):
                await call()
        with pytest.raises(OneCLIError, match="An id cannot be"):
            await oc.machines.update("..", paused=True)
        assert calls == []

    async def test_iterate_asks_for_pages_of_the_size_given(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(page([MACHINE], "c2"), page([MACHINE])))
        await drain(owner().machines.iterate("vlt_1", limit=5))
        assert lines(calls) == [
            "GET /v2/vaults/vlt_1/machines?limit=5",
            "GET /v2/vaults/vlt_1/machines?limit=5&cursor=c2",
        ]


# Every call this change added, on both parts, given a time limit and no second try.
ONCE: dict[str, Any] = {"timeout": 3.0, "max_retries": 0}
OWNER_CALLS: dict[str, Callable[[AsyncOneCLI], Awaitable[object]]] = {
    "machines.list": lambda oc: oc.machines.list("vlt_1", **ONCE),
    "machines.iterate": lambda oc: drain(oc.machines.iterate("vlt_1", **ONCE)),
    "machines.create": lambda oc: oc.machines.create("vlt_1", name="x", **ONCE),
    "machines.get": lambda oc: oc.machines.get("idn_1", **ONCE),
    "machines.update": lambda oc: oc.machines.update("idn_1", paused=True, **ONCE),
    "machines.delete": lambda oc: oc.machines.delete("idn_1", **ONCE),
    "auth_keys.list": lambda oc: oc.auth_keys.list("idn_1", **ONCE),
    "auth_keys.iterate": lambda oc: drain(oc.auth_keys.iterate("idn_1", **ONCE)),
    "auth_keys.create": lambda oc: oc.auth_keys.create("idn_1", name="runner", **ONCE),
    "auth_keys.revoke": lambda oc: oc.auth_keys.revoke("idn_1", "ak_1", **ONCE),
}
MACHINE_CALLS: dict[str, Callable[[AsyncOneCLIIdentity], Awaitable[object]]] = {
    "me": lambda me: me.me(**ONCE),
    "vaults.list": lambda me: me.vaults.list(**ONCE),
    "vaults.get": lambda me: me.vaults.get("vlt_1", **ONCE),
    "services.list": lambda me: me.services.list("vlt_1", **ONCE),
    "vaults.sources": lambda me: me.vaults.sources("vlt_1", **ONCE),
    "agent_sessions.create": lambda me: me.agent_sessions.create(services="all", **ONCE),
}


class TestPerCallOptions:
    """A busy server (429) is asked again by default: only ``max_retries=0`` stops at one try."""

    @pytest.mark.parametrize("name", OWNER_CALLS)
    async def test_an_owner_call_passes_on_its_time_limit_and_its_tries(
        self, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        fake_clock(monkeypatch)
        calls = record(monkeypatch, lambda _call: fail(429))
        with pytest.raises(OneCLIApiError):
            await OWNER_CALLS[name](owner())
        # One try, given what is left of the three seconds.
        assert [call.timeout for call in calls] == [pytest.approx(3.0, abs=0.5)]

    @pytest.mark.parametrize("name", MACHINE_CALLS)
    async def test_an_identity_call_passes_on_its_time_limit_and_its_tries(
        self, monkeypatch: pytest.MonkeyPatch, name: str
    ) -> None:
        fake_clock(monkeypatch)
        calls = record(monkeypatch, lambda _call: fail(429))
        with pytest.raises(OneCLIApiError):
            await MACHINE_CALLS[name](identity_part())
        # One try, given what is left of the three seconds.
        assert [call.timeout for call in calls] == [pytest.approx(3.0, abs=0.5)]


class TestAuthKeys:
    async def test_lists_a_machines_auth_keys_never_the_key_itself_and_walks_every_page(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, first_then_last(LISTED, {**LISTED, "id": "ak_2"}))
        keys = owner().auth_keys
        listed = await keys.list("idn_1", limit=2)
        assert not hasattr(listed.data[0], "key")
        assert [key.id async for key in keys.iterate("idn_1")] == ["ak_1", "ak_2"]
        assert lines(calls) == [
            "GET /v2/machines/idn_1/auth-keys?limit=2",
            "GET /v2/machines/idn_1/auth-keys",
            "GET /v2/machines/idn_1/auth-keys?cursor=c2",
        ]

    async def test_create_answers_the_key_once_with_its_end_date_as_the_server_set_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CREATED)))
        made = await owner().auth_keys.create("idn_1", name="runner", expires_in_days=30)
        assert type(made) is CreatedAuthKey
        assert made.key == AUTH_KEY
        assert (made.id, made.name, made.created_at, made.expires_at, made.last_used_at) == (
            "ak_1",
            "runner",
            "2026-12-07T12:00:00.000Z",
            "2027-03-07T12:00:00.000Z",
            None,
        )
        assert lines(calls) == ["POST /v2/machines/idn_1/auth-keys"]
        assert calls[0].body == {"name": "runner", "expiresInDays": 30}

    async def test_create_sends_the_body_as_given_with_no_days_the_server_gives_90(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CREATED)))
        await owner().auth_keys.create("idn_1", name="runner")
        assert calls[0].body == {"name": "runner"}

    async def test_the_created_key_shows_in_no_print_of_the_object_only_in_its_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(json_answer(201, CREATED)))
        made = await owner().auth_keys.create("idn_1", name="runner")
        assert repr(made) == (
            "CreatedAuthKey(id='ak_1', name='runner', created_at='2026-12-07T12:00:00.000Z', "
            "expires_at='2027-03-07T12:00:00.000Z', last_used_at=None, key='[redacted]')"
        )
        assert str(made) == "CreatedAuthKey(ak_1)"
        shown = " ".join([repr(made), str(made), f"{made}", repr(vars(made)), repr([made])])
        assert AUTH_KEY not in shown
        assert "identitiestest" not in shown
        with pytest.raises(TypeError, match="cannot be pickled"):
            pickle.dumps(made)
        with pytest.raises(TypeError, match="cannot be pickled"):
            copy.deepcopy(made)

    def test_the_answer_as_the_server_sent_it_keeps_the_key_out_of_its_prints_too(self) -> None:
        answer = NewAuthKey.model_validate(CREATED)
        assert answer.key == AUTH_KEY
        assert (
            AUTH_KEY not in f"{answer!r} {answer} {answer.model_dump()} {answer.model_dump_json()}"
        )

    def test_a_created_key_read_from_an_answer_that_lacks_a_field_still_prints(self) -> None:
        # An answer read loosely can lack a field: nothing here raises for one.
        # The key is never one of them: ``auth_keys.create`` refuses such an answer.
        empty = CreatedAuthKey(object())
        assert (empty.id, empty.name, empty.expires_at, empty.last_used_at) == ("", "", "", None)
        assert str(empty) == "CreatedAuthKey()"

    @pytest.mark.parametrize(
        ("answer", "said"),
        [
            (httpx2.Response(201, content=b""), "OneCLI answered with no body."),
            (
                httpx2.Response(201, content=b"<html>"),
                "OneCLI answered with a body that is not JSON.",
            ),
            (json_answer(201, LISTED), "OneCLI answered without the auth key."),
            (json_answer(201, {**LISTED, "key": KEY}), "OneCLI answered without the auth key."),
            (json_answer(201, {**LISTED, "key": 7}), "OneCLI answered without the auth key."),
            (json_answer(201, [AUTH_KEY]), "OneCLI answered without the auth key."),
        ],
        ids=["no body", "not JSON", "no key", "another kind of key", "a number", "a list"],
    )
    async def test_create_refuses_an_answer_without_the_auth_key_at_the_call(
        self, monkeypatch: pytest.MonkeyPatch, answer: httpx2.Response, said: str
    ) -> None:
        calls = record(monkeypatch, in_order(answer))
        with pytest.raises(OneCLIError) as caught:
            await owner().auth_keys.create("idn_1", name="runner")
        # The call ran, so a key exists: the error says how to find it.
        assert str(caught.value).endswith(f"{said} {MAY_HAVE_RUN}")
        assert KEY not in str(caught.value)
        assert len(calls) == 1

    async def test_create_sends_no_idempotency_key_the_server_refuses_one_on_this_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, CREATED)))
        await owner().auth_keys.create("idn_1", name="runner")
        assert "idempotency-key" not in calls[0].headers
        # It takes none from the caller either.
        with pytest.raises(TypeError):
            await cast("Any", owner().auth_keys.create)(
                "idn_1", name="runner", idempotency_key="mine"
            )
        assert len(calls) == 1

    async def test_create_is_never_sent_twice_when_the_answer_is_lost_and_says_how_to_find_the_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, lost)
        with pytest.raises(OneCLIError) as caught:
            await owner().auth_keys.create("idn_1", name="runner")
        assert str(caught.value) == f"Could not reach api.test. {MAY_HAVE_RUN}"
        assert len(calls) == 1

    @pytest.mark.parametrize("status", [500, 502, 503, 504])
    async def test_create_is_never_sent_twice_after_a_failure_that_may_have_run(
        self, monkeypatch: pytest.MonkeyPatch, status: int
    ) -> None:
        calls = record(monkeypatch, lambda _call: json_answer(status, v2_error("unavailable", "x")))
        with pytest.raises(OneCLIApiError) as caught:
            await owner().auth_keys.create("idn_1", name="runner")
        assert caught.value.status_code == status
        assert len(calls) == 1

    async def test_create_is_sent_again_only_after_a_429_the_limiter_answered_before_it_ran(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        busy = json_answer(429, v2_error("rate_limited", "Slow down."), {"retry-after": "0"})
        calls = record(monkeypatch, in_order(busy, json_answer(201, CREATED)))
        assert (await owner().auth_keys.create("idn_1", name="runner")).key == AUTH_KEY
        assert len(calls) == 2
        for call in calls:
            assert "idempotency-key" not in call.headers

    async def test_an_answered_error_says_nothing_of_a_lost_call_and_never_holds_a_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        words = f"You may not make an auth key here. {AUTH_KEY}"
        record(monkeypatch, in_order(json_answer(409, v2_error("conflict", words))))
        with pytest.raises(OneCLIApiError) as caught:
            await owner().auth_keys.create("idn_1", name="runner")
        error = caught.value
        assert "may have run" not in str(error)
        assert AUTH_KEY not in f"{error} {error!r} {error.reason} {error.args!r}"

    async def test_revoke_leaves_the_sessions_running_unless_told_to_end_them(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, lambda _call: json_answer(204))
        keys = owner().auth_keys
        assert await keys.revoke("idn_1", "ak_1") is None
        await keys.revoke("idn_1", "ak_1", end_sessions=False)
        await keys.revoke("idn_1", "ak_1", end_sessions=True)
        assert lines(calls) == [
            "DELETE /v2/machines/idn_1/auth-keys/ak_1",
            "DELETE /v2/machines/idn_1/auth-keys/ak_1",
            "DELETE /v2/machines/idn_1/auth-keys/ak_1?endSessions=true",
        ]
        # A DELETE carries no body: the option is part of the address.
        assert [call.body for call in calls] == [None, None, None]

    @pytest.mark.parametrize("given", ["false", "true", 0, 1, None])
    async def test_an_option_that_destroys_is_true_false_or_left_out(
        self, monkeypatch: pytest.MonkeyPatch, given: object
    ) -> None:
        # Read by truth, the text "false" would end sessions that were meant to stay.
        calls = record(monkeypatch, lambda _call: json_answer(204))
        oc = owner()
        refused: dict[str, Callable[[Any], Awaitable[object]]] = {
            "end_sessions": lambda value: oc.auth_keys.revoke("idn_1", "ak_1", end_sessions=value),
            "revoke_auth_keys": lambda value: oc.keys.revoke("k1", revoke_auth_keys=value),
            "destroy": lambda value: oc.services.delete("svc_1", destroy=value),
        }
        for option, call in refused.items():
            with pytest.raises(OneCLIError) as caught:
                await call(given)
            assert str(caught.value) == f"{option} must be True or False."
        assert calls == []


class TestTheIdentityPart:
    async def test_me_answers_the_identity_its_organization_and_the_auth_key_that_called(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(200, SELF)))
        me = await identity_part().me()
        assert wire(me) == SELF
        assert (me.identity.kind, me.identity.vault_id) == ("machine", "vlt_1")
        assert (me.organization.slug, me.key.expires_at) == (
            "acme",
            "2027-03-07T12:00:00.000Z",
        )
        # Never the key itself.
        assert AUTH_KEY not in f"{me!r} {me.model_dump_json()}"
        assert lines(calls) == ["GET /v2/identity"]
        assert calls[0].headers["authorization"] == f"Bearer {AUTH_KEY}"

    async def test_takes_a_device_key_and_me_answers_the_device(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        device_key = "_".join(["oc", "device", "abcdefghijkl", "devicesecret0123456789"])
        device = {
            **SELF,
            "identity": {"id": "dev_1", "kind": "device", "name": "laptop", "vaultId": None},
        }
        calls = record(monkeypatch, in_order(json_answer(200, device)))
        me = await AsyncOneCLI.identity(auth_key=device_key, url=URL).me()
        assert wire(me) == device
        assert (me.identity.kind, me.identity.vault_id) == ("device", None)
        assert calls[0].headers["authorization"] == f"Bearer {device_key}"

    async def test_reads_its_vaults_their_services_and_sources_with_the_owner_parts_own_calls(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        vault = {"id": "vlt_1", "name": "Production"}

        def answer(call: RecordedCall) -> httpx2.Response:
            return json_answer(200, vault) if call.path == "/v2/vaults/vlt_1" else page([vault])

        calls = record(monkeypatch, answer)
        own = identity_part()
        await own.vaults.list(limit=5)
        await own.vaults.get("vlt_1")
        assert (await own.vaults.get_by_name("Production")).id == "vlt_1"
        await own.vaults.sources("vlt_1")
        await own.services.list("vlt_1")
        assert [service.name async for service in own.services.iterate("vlt_1")] == ["Production"]
        assert lines(calls) == [
            "GET /v2/vaults?limit=5",
            "GET /v2/vaults/vlt_1",
            "GET /v2/vaults?q=Production&limit=100",
            "GET /v2/vaults/vlt_1/sources",
            "GET /v2/vaults/vlt_1/services",
            "GET /v2/vaults/vlt_1/services",
        ]
        for call in calls:
            assert call.headers["authorization"] == f"Bearer {AUTH_KEY}"

    def test_has_the_reads_and_the_sessions_and_nothing_that_manages(self) -> None:
        def public(target: object) -> list[str]:
            return sorted(name for name in dir(target) if not name.startswith("_"))

        own = identity_part()
        assert public(own) == sorted(["aclose", "agent_sessions", "me", "services", "vaults"])
        assert type(own.vaults) is AsyncVaultReads
        assert public(own.vaults) == [
            "get",
            "get_by_name",
            "iterate",
            "iterate_sources",
            "list",
            "sources",
        ]
        assert type(own.services) is AsyncServiceReads
        assert public(own.services) == ["iterate", "list"]
        # The owner part has the same reads, from the same classes.
        oc = owner()
        assert isinstance(oc.vaults, AsyncVaultReads)
        assert isinstance(oc.services, AsyncServiceReads)
        assert type(oc.machines) is AsyncMachines
        assert type(oc.auth_keys) is AsyncAuthKeys

    async def test_passes_on_the_401_of_an_auth_key_that_ran_out_or_was_revoked_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        dead = json_answer(401, v2_error("unauthenticated", "This auth key is not valid."))
        calls = record(monkeypatch, lambda _call: dead)
        with pytest.raises(OneCLIApiError) as caught:
            await identity_part().me()
        error = caught.value
        assert (error.status_code, error.code, error.reason) == (
            401,
            "unauthenticated",
            "This auth key is not valid.",
        )
        # It is not tried again.
        assert len(calls) == 1

    async def test_passes_on_the_403_of_a_paused_identity_with_its_issue(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(issue(403, "forbidden", "identity_paused")))
        with pytest.raises(OneCLIApiError) as caught:
            await identity_part().vaults.list()
        assert (caught.value.status_code, caught.value.code) == (403, "forbidden")
        assert caught.value.details[0].issue == "identity_paused"

    async def test_closes_its_pool_and_cannot_be_pickled(self) -> None:
        async with identity_part() as own:
            assert repr(own) == "AsyncOneCLIIdentity(url='https://api.test')"
            with pytest.raises(TypeError, match="cannot be pickled"):
                pickle.dumps(own)
        await own.aclose()


class TestAgentSessionsCreateOnTheIdentityPart:
    async def test_starts_with_no_vault_named_a_machine_has_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, STARTED)))
        session = await identity_part().agent_sessions.create(services="all", name="nightly")
        assert lines(calls) == ["POST /v2/agent-sessions"]
        # The server picks the vault: the body names none.
        assert calls[0].body == {"services": "all", "name": "nightly"}
        assert calls[0].headers["authorization"] == f"Bearer {AUTH_KEY}"
        assert "idempotency-key" not in calls[0].headers
        assert type(session) is AsyncAgentSession
        assert session.token == TOKEN
        assert session.started_by is not None
        assert session.started_by.via == "identity"
        assert wire(session.started_by.identity) == STARTER

    async def test_sends_the_vault_that_was_given_by_id_or_by_name_a_device_names_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, lambda _call: json_answer(201, STARTED))
        sessions = identity_part().agent_sessions
        await sessions.create(vault_id="vlt_1", services=["svc_1"])
        await sessions.create(vault_name="Production", services="all")
        assert [call.body for call in calls] == [
            {"vaultId": "vlt_1", "services": ["svc_1"]},
            {"vaultName": "Production", "services": "all"},
        ]

    async def test_refuses_both_a_vault_id_and_a_vault_name_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError) as caught:
            await cast("Any", identity_part().agent_sessions.create)(
                vault_id="v", vault_name="n", services="all"
            )
        assert str(caught.value) == (
            "agent_sessions.create takes a vault_id or a vault_name, not both."
        )
        assert calls == []

    @pytest.mark.parametrize(
        "vault",
        [{"vault_id": ""}, {"vault_name": ""}, {"vault_id": 7}, {"vault_id": "", "vault_name": ""}],
        ids=["an empty id", "an empty name", "a number", "both empty"],
    )
    async def test_refuses_a_vault_that_is_given_and_names_nothing_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch, vault: dict[str, object]
    ) -> None:
        # Most often a variable that was never set: never a silent start on the own vault.
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError) as caught:
            await cast("Any", identity_part().agent_sessions.create)(services="all", **vault)
        assert str(caught.value) == (
            "agent_sessions.create: a vault_id or a vault_name that is given must be text "
            "that is not empty. Leave both out to start on the machine's own vault."
        )
        assert calls == []

    async def test_an_answer_that_is_not_json_says_a_session_may_have_started(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(httpx2.Response(201, content=b"<html>")))
        with pytest.raises(OneCLIError) as caught:
            await identity_part().agent_sessions.create(services="all")
        assert str(caught.value).endswith(
            "OneCLI answered with a body that is not JSON. "
            "The call may have run: a session may have started. Find it with "
            'agent_sessions.list(q=name, status="live") and end it with agent_sessions.end(id).'
        )
        assert len(calls) == 1

    async def test_the_owner_part_still_refuses_a_start_with_no_vault_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError) as caught:
            await cast("Any", owner().agent_sessions.create)(services="all")
        assert str(caught.value) == (
            "agent_sessions.create needs a vault_id or a vault_name, and not both."
        )
        assert calls == []

    async def test_is_never_sent_twice_when_the_answer_is_lost_and_ends_with_the_auth_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(lost, json_answer(201, STARTED), json_answer(204)))
        with pytest.raises(OneCLIError, match="The call may have run: a session may have started"):
            await identity_part().agent_sessions.create(services="all")
        assert len(calls) == 1
        session = await identity_part().agent_sessions.create(services="all")
        await session.end()
        assert lines(calls) == [
            "POST /v2/agent-sessions",
            "POST /v2/agent-sessions",
            "DELETE /v2/agent-sessions/ses_1",
        ]
        assert calls[2].headers["authorization"] == f"Bearer {AUTH_KEY}"

    async def test_passes_on_the_403_of_a_paused_identity_and_the_404_of_a_vault_it_does_not_reach(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gone = json_answer(404, v2_error("not_found", "Not found."))
        record(monkeypatch, in_order(issue(403, "forbidden", "identity_paused"), gone))
        sessions = identity_part().agent_sessions
        with pytest.raises(OneCLIApiError) as paused:
            await sessions.create(services="all")
        assert (paused.value.status_code, paused.value.code) == (403, "forbidden")
        assert paused.value.details[0].issue == "identity_paused"
        with pytest.raises(OneCLIApiError) as unreached:
            await sessions.create(vault_id="vlt_other", services="all")
        assert (unreached.value.status_code, unreached.value.code) == (404, "not_found")

    async def test_lists_only_what_one_identity_started(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, lambda _call: page([]))
        await owner().agent_sessions.list(identity="idn_1", status="live")
        assert [s.id async for s in owner().agent_sessions.iterate(identity="idn_1")] == []
        assert lines(calls) == [
            "GET /v2/agent-sessions?status=live&identity=idn_1",
            "GET /v2/agent-sessions?identity=idn_1",
        ]
