"""Pins the SDK to the server's API description (openapi/v2.json).

The port of node-sdk's test/spec-coverage.test.ts. It calls every public method
of both parts once against a stub, then checks the recorded calls against the
operations of the spec. A wrong path fails. So does a new operation that nobody
looked at: add a method for it, or name it in NOT_COVERED with the reason.
"""

from __future__ import annotations

import inspect
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

import pytest
from pydantic import BaseModel

from onecli import AsyncOneCLI, AsyncOneCLIAgent
from onecli.types import NetworkTarget
from tests._async.recording import fake_clock, record
from tests.stubs import RecordedCall, json_answer

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable

    import httpx2

pytestmark = pytest.mark.anyio

URL = "https://api.test"
SPEC = Path(__file__).resolve().parents[2] / "openapi" / "v2.json"
# Made from parts, so no key-shaped text is in this file.
KEY = "_".join(["oc", "key", "speccoverage0123456789"])
CRED = "_".join(["oc", "agent", "speccoverage0123456789"])
CONNECT = "_".join(["oc", "connect", "speccoverage0123456789"])

# One body that every SDK method can read: a page, an agent with its own vault and
# gateway, the app's address.
BODY: dict[str, object] = {
    "data": [],
    "nextCursor": None,
    "truncated": False,
    "id": "a1",
    "name": "box",
    "vault": {"id": "v1", "name": "Prod"},
    "gateway": {"address": "gateway.test:443", "scheme": "https"},
    "origins": {"external": "https://app.test"},
}

# A started sign-up, and the agent its poll collects.
STARTED: dict[str, object] = {
    "id": "s1",
    "userCode": "BCDF-GHJK",
    "verificationUrl": "https://app.test/connect",
    "pollToken": "_".join(["oc", "poll", "speccoverage0123456789"]),
    "expiresAt": "2099-01-01T00:00:00.000Z",
    "interval": 5,
}
COLLECTED: dict[str, object] = {**BODY, "vaultId": "v1", "credential": CRED}

# The answer to a search for the vault named Prod, which vaults.get_by_name needs.
FOUND: dict[str, object] = {"data": [{"id": "v1", "name": "Prod"}], "nextCursor": None}

START = datetime(2026, 1, 1, tzinfo=UTC)
END = datetime(2026, 1, 2, tzinfo=UTC)


async def drain(rows: AsyncIterator[object]) -> None:
    async for _ in rows:
        pass


# Every public method of the owner part, by its name on the client.
OWNER_CALLS: dict[str, Callable[[AsyncOneCLI], Awaitable[object]]] = {
    "health": lambda oc: oc.health(),
    "vaults.list": lambda oc: oc.vaults.list(q="pr", limit=5, cursor="c1"),
    "vaults.iterate": lambda oc: drain(oc.vaults.iterate()),
    "vaults.get": lambda oc: oc.vaults.get("v1"),
    "vaults.get_by_name": lambda oc: oc.vaults.get_by_name("Prod"),
    "vaults.create": lambda oc: oc.vaults.create(name="Prod"),
    "vaults.rename": lambda oc: oc.vaults.rename("v1", name="Prod2"),
    "vaults.delete": lambda oc: oc.vaults.delete("v1"),
    "vaults.connect_token.get": lambda oc: oc.vaults.connect_token.get("v1"),
    "vaults.connect_token.create": lambda oc: oc.vaults.connect_token.create("v1"),
    "vaults.connect_token.disable": lambda oc: oc.vaults.connect_token.disable("v1"),
    "vaults.connect_tokens.list": lambda oc: oc.vaults.connect_tokens.list(
        "v1", limit=5, cursor="c1"
    ),
    "vaults.connect_tokens.iterate": lambda oc: drain(oc.vaults.connect_tokens.iterate("v1")),
    "vaults.connect_tokens.create": lambda oc: oc.vaults.connect_tokens.create("v1", name="box"),
    "vaults.connect_tokens.revoke": lambda oc: oc.vaults.connect_tokens.revoke("v1", "t1"),
    "items.list": lambda oc: oc.items.list("v1", deleted=True, limit=5, cursor="c1"),
    "items.iterate": lambda oc: drain(oc.items.iterate("v1")),
    "items.create": lambda oc: oc.items.create(
        "v1", kind="api_key", name="k", value="made-up-value", host_pattern="api.example.com"
    ),
    "items.get": lambda oc: oc.items.get("i1"),
    "items.update": lambda oc: oc.items.update("i1", name="n", if_match=3),
    "items.set_value": lambda oc: oc.items.set_value("i1", "another-made-up-value", if_match=4),
    "items.delete": lambda oc: oc.items.delete("i1", destroy=True),
    "items.restore": lambda oc: oc.items.restore("i1"),
    "items.versions": lambda oc: oc.items.versions("i1"),
    "items.restore_version": lambda oc: oc.items.restore_version("i1", 2),
    "items.get_permissions": lambda oc: oc.items.get_permissions("i1"),
    "items.set_permissions": lambda oc: oc.items.set_permissions("i1", item="ask"),
    "agents.list": lambda oc: oc.agents.list(vault="v1", q="bot", limit=5, cursor="c1"),
    "agents.iterate": lambda oc: drain(oc.agents.iterate()),
    "agents.get": lambda oc: oc.agents.get("a1"),
    "agents.create": lambda oc: oc.agents.create(vault_id="v1"),
    "agents.rename": lambda oc: oc.agents.rename("a1", name="x"),
    "agents.disconnect": lambda oc: oc.agents.disconnect("a1"),
    "approvals.list": lambda oc: oc.approvals.list(vault="v1"),
    "approvals.decide": lambda oc: oc.approvals.decide("p1", vault="v1", decision="approve"),
    "keys.list": lambda oc: oc.keys.list(limit=5, cursor="c1"),
    "keys.iterate": lambda oc: drain(oc.keys.iterate()),
    "keys.get": lambda oc: oc.keys.get("k1"),
    "keys.revoke": lambda oc: oc.keys.revoke("k1"),
    "org_rules.list": lambda oc: oc.org_rules.list(),
    "org_rules.get": lambda oc: oc.org_rules.get("r1"),
    "org_rules.create": lambda oc: oc.org_rules.create(
        name="Block",
        action="block",
        targets=[NetworkTarget(kind="network", host_pattern="x.test")],
    ),
    "org_rules.update": lambda oc: oc.org_rules.update("r1", enabled=False),
    "org_rules.delete": lambda oc: oc.org_rules.delete("r1"),
    "activity.list": lambda oc: oc.activity.list(
        vault="v1", agent="a1", result="blocked", from_=START, to=END, limit=5, cursor="c1"
    ),
    "activity.iterate": lambda oc: drain(oc.activity.iterate()),
    "activity.usage": lambda oc: oc.activity.usage(days=4, vault="v1", agent="a1"),
}

# Every public method of the agent part.
AGENT_CALLS: dict[str, Callable[[AsyncOneCLIAgent], Awaitable[object]]] = {
    "status": lambda me: me.status(),
    "sandbox": lambda me: me.sandbox(home="/tmp/box"),
    "items": lambda me: me.items(limit=5, cursor="c1"),
    "iterate_items": lambda me: drain(me.iterate_items()),
    "check": lambda me: me.check("GET", "https://api.example.com/x"),
    "request": lambda me: me.request("github"),
}

# Not walked, as node-sdk's toJSON and v1 are not: aclose makes no call, agent
# makes the agent part (walked by itself), and connect and sign_up are the static
# calls, made by themselves below.
NOT_WALKED = frozenset({"aclose", "agent", "connect", "sign_up"})

# The operations of the spec that the SDK does not call, each with the reason.
# The reasons come from what the spec says about the operation.
NOT_COVERED: dict[str, str] = {
    "POST /v2/agent-signups/verify": (
        "agent sign-up: a signed-in person looks the code up in the dashboard."
    ),
    "POST /v2/agent-signups/{id}/approve": (
        "agent sign-up: a signed-in person approves it in the dashboard."
    ),
    "POST /v2/agent-signups/{id}/deny": (
        "agent sign-up: a signed-in person denies it in the dashboard."
    ),
    "GET /v2/apps": "no SDK call yet: the list of apps that can be connected.",
    "GET /v2/audit": "signed-in session only: the audit log.",
    "GET /v2/counts": "no SDK call yet: totals for the dashboard's overview.",
    "POST /v2/keys": "signed-in session only: a key can never make a key.",
    "GET /v2/me": "no SDK call yet: who the caller is and their organizations.",
    "PATCH /v2/me": "signed-in session only: a person changes their own name.",
    "PATCH /v2/org": "the owner, signed in: renames the organization.",
    "DELETE /v2/org": "the owner, signed in: deletes the organization.",
    "GET /v2/org/apps": (
        "no SDK call yet: the apps that take an OAuth app of the organization's own."
    ),
    "GET /v2/org/apps/{provider}": "no SDK call yet: the organization's own app settings.",
    "PUT /v2/org/apps/{provider}": (
        "no SDK call yet: saves the organization's own app settings, with a secret."
    ),
    "DELETE /v2/org/apps/{provider}": (
        "no SDK call yet: removes the organization's own app settings."
    ),
    "PUT /v2/org/logo": "dashboard only: an image upload, by the owner, signed in.",
    "DELETE /v2/org/logo": "dashboard only: removes the logo, by the owner, signed in.",
    "GET /v2/organization-logos/{organizationId}/{key}": (
        "an image for an <img> tag, not a JSON call."
    ),
    "PUT /v2/vaults/{id}/logo": "dashboard only: an image upload, signed in.",
    "DELETE /v2/vaults/{id}/logo": "dashboard only: removes the vault's image, signed in.",
    "GET /v2/vault-logos/{vaultId}/{key}": "an image for an <img> tag, not a JSON call.",
    "POST /v2/organizations": "signed-in session only: makes an organization.",
    "POST /v2/session/confirmation": (
        "signed-in session only: checks the person's password again."
    ),
    "GET /v2/skill": "no SDK call yet: a markdown page for agents, not JSON.",
    "GET /v2/vaults/{id}/sources": ("no SDK call yet: the password managers paired with a vault."),
}

IdempotencyKey = Literal["takes", "refuses", "none", "unknown"]
METHODS = ("get", "post", "put", "patch", "delete")


class Operation(BaseModel, frozen=True):
    key: str
    """Like ``GET /v2/vaults/{id}``."""
    method: str
    template: str
    query: tuple[str, ...]
    """The names of the query parameters the operation takes."""
    idempotency_key: IdempotencyKey
    """What the operation says about an Idempotency-Key header: it takes one,
    it refuses one, it has no such header, or it says something this test does
    not know yet."""


def _record(value: object) -> dict[str, object] | None:
    """A JSON object as a dict, or None for anything else."""
    return cast("dict[str, object]", value) if isinstance(value, dict) else None


def _records(value: object) -> list[dict[str, object]]:
    """The JSON objects in a JSON array. Anything else holds none."""
    if not isinstance(value, list):
        return []
    return [r for r in map(_record, cast("list[object]", value)) if r is not None]


def _parameters(operation: dict[str, object]) -> list[dict[str, object]]:
    return _records(operation.get("parameters"))


def _query_names(operation: dict[str, object]) -> tuple[str, ...]:
    return tuple(
        name
        for p in _parameters(operation)
        if p.get("in") == "query" and isinstance(name := p.get("name"), str)
    )


def _idempotency_key_of(operation: dict[str, object]) -> IdempotencyKey:
    """The spec says in the header's own words whether a call takes a key."""
    header = next(
        (
            p
            for p in _parameters(operation)
            if p.get("in") == "header" and p.get("name") == "Idempotency-Key"
        ),
        None,
    )
    if header is None:
        return "none"
    words = header.get("description")
    words = words if isinstance(words, str) else ""
    if words.startswith("Not accepted on this call."):
        return "refuses"
    if words.startswith("Optional."):
        return "takes"
    return "unknown"


def read_operations() -> list[Operation]:
    spec = _record(json.loads(SPEC.read_text(encoding="utf-8")))
    paths = _record(spec.get("paths")) if spec is not None else None
    if paths is None:
        msg = "openapi/v2.json has no paths."
        raise TypeError(msg)
    operations: list[Operation] = []
    for template, value in paths.items():
        item = _record(value)
        if item is None:
            continue
        for method in METHODS:
            operation = _record(item.get(method))
            if operation is None:
                continue
            upper = method.upper()
            operations.append(
                Operation(
                    key=f"{upper} {template}",
                    method=upper,
                    template=template,
                    query=_query_names(operation),
                    idempotency_key=_idempotency_key_of(operation),
                )
            )
    return operations


def _is_param(segment: str) -> bool:
    return segment.startswith("{") and segment.endswith("}")


def fits(template: str, path: str) -> bool:
    """Whether a sent path fits a template like ``/v2/vaults/{id}/items``."""
    want = template.split("/")
    got = path.split("/")
    return len(want) == len(got) and all(
        got[i] != "" if _is_param(s) else s == got[i] for i, s in enumerate(want)
    )


def _fixed_parts(template: str) -> int:
    return sum(1 for s in template.split("/") if not _is_param(s))


def operation_of(operations: list[Operation], call: RecordedCall) -> Operation | None:
    """The operation a call belongs to. ``/v2/agents/me`` wins over ``/v2/agents/{id}``."""
    matches = [o for o in operations if o.method == call.method and fits(o.template, call.path)]
    matches.sort(key=lambda o: _fixed_parts(o.template), reverse=True)
    return matches[0] if matches else None


def method_names(target: object, prefix: str = "") -> list[str]:
    """The names of the methods on a client, like ``vaults.connect_tokens.list``."""
    names: list[str] = []
    for key in dir(target):
        if key.startswith("_") or key in NOT_WALKED:
            continue
        value: object = getattr(target, key)
        if inspect.isroutine(value):
            names.append(prefix + key)
        elif type(value).__module__.startswith("onecli."):
            names.extend(method_names(value, f"{prefix}{key}."))
    return sorted(names)


def owner() -> AsyncOneCLI:
    return AsyncOneCLI(key=KEY, url=URL)


def agent() -> AsyncOneCLIAgent:
    return AsyncOneCLI.agent(credential=CRED, url=URL)


OPERATIONS = read_operations()
SPEC_KEYS = [o.key for o in OPERATIONS]


def answer(call: RecordedCall) -> httpx2.Response:
    if call.path == "/v2/vaults" and call.query.get("q") == "Prod":
        return json_answer(200, FOUND)
    if call.path == "/v2/agent-signups":
        return json_answer(201, STARTED)
    if call.path == "/v2/agent-signups/s1/token":
        return json_answer(200, COLLECTED)
    return json_answer(200, BODY)


@pytest.fixture
async def calls(monkeypatch: pytest.MonkeyPatch) -> list[RecordedCall]:
    recorded = record(monkeypatch, answer)
    fake_clock(monkeypatch)
    oc = owner()
    for call in OWNER_CALLS.values():
        await call(oc)
    # The static calls: an agent connects with a vault's connect token, and an
    # agent with no credential signs up and is approved.
    await AsyncOneCLI.connect(CONNECT, name="box", url=URL)
    signup = await AsyncOneCLI.sign_up(name="box", runtime="linux", kind="claude", url=URL)
    await signup.wait()
    me = agent()
    for call in AGENT_CALLS.values():
        await call(me)
    return recorded


async def test_calls_every_public_method_of_both_parts(calls: list[RecordedCall]) -> None:
    assert sorted(OWNER_CALLS) == method_names(owner())
    assert sorted(AGENT_CALLS) == method_names(agent())
    # One call or more for each method.
    assert len(calls) >= len(OWNER_CALLS) + len(AGENT_CALLS) + 3


async def test_sends_every_v2_call_to_an_operation_of_the_spec(
    calls: list[RecordedCall],
) -> None:
    v2 = [c for c in calls if c.path.startswith("/v2/")]
    assert v2
    assert [c.line for c in v2 if operation_of(OPERATIONS, c) is None] == []


async def test_sends_only_query_names_the_operation_takes(calls: list[RecordedCall]) -> None:
    wrong: list[str] = []
    for call in calls:
        operation = operation_of(OPERATIONS, call)
        if operation is None:
            continue
        wrong.extend(
            f"{operation.key} ?{name}" for name in call.query if name not in operation.query
        )
    assert wrong == []


async def test_calls_every_operation_of_the_spec_or_says_why_not(
    calls: list[RecordedCall],
) -> None:
    called = {o.key for c in calls if (o := operation_of(OPERATIONS, c)) is not None}
    assert [key for key in SPEC_KEYS if key not in called and key not in NOT_COVERED] == []
    # An operation the SDK calls has no place in NOT_COVERED.
    assert [key for key in NOT_COVERED if key in called] == []


def test_not_covered_names_only_operations_the_spec_has() -> None:
    assert [key for key in NOT_COVERED if key not in SPEC_KEYS] == []
    assert all(len(reason) > 10 for reason in NOT_COVERED.values())


def test_understands_what_every_operation_says_about_an_idempotency_key() -> None:
    # A new wording in the spec must be read by a person before the SDK trusts it.
    assert [o.key for o in OPERATIONS if o.idempotency_key == "unknown"] == []
    # Only a POST has the header at all.
    assert [o.key for o in OPERATIONS if o.idempotency_key != "none" and o.method != "POST"] == []
    assert [o.key for o in OPERATIONS if o.method == "POST" and o.idempotency_key == "none"] == []


async def test_sends_its_own_key_to_every_post_that_takes_one_and_to_none_that_refuses(
    calls: list[RecordedCall],
) -> None:
    # The key is what makes a POST safe to try again. On a call that refuses
    # one the server answers 400, and the SDK must never send that call twice.
    wrong: list[str] = []
    with_key = 0
    without_key = 0
    for call in calls:
        sent = "idempotency-key" in call.headers
        if call.method != "POST":
            if sent:
                wrong.append(f"{call.line} sent a key")
            continue
        operation = operation_of(OPERATIONS, call)
        if operation is None:
            continue
        if sent:
            with_key += 1
        else:
            without_key += 1
        if operation.idempotency_key == "takes" and not sent:
            wrong.append(f"{operation.key} takes a key and got none")
        if operation.idempotency_key == "refuses" and sent:
            wrong.append(f"{operation.key} refuses a key and got one")
    assert wrong == []
    # Both kinds were seen, so the check above looked at something.
    assert with_key > 0
    assert without_key > 0
