"""Pins the SDK to the server's API description (openapi/v2.json).

The port of node-sdk's test/spec-coverage.test.ts. It calls every public method
of the three parts once against a stub, then checks the recorded calls against the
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

from onecli import AsyncOneCLI, AsyncOneCLIAgentSession, AsyncOneCLIIdentity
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
TOKEN = "_".join(["oc", "agent", "speccoverage0123456789"])
AUTH_KEY = "_".join(["oc", "auth", "speccoverage0123456789"])
# One body that every SDK method can read: a page, a session with its own vault and
# gateway, a new auth key with its key.
BODY: dict[str, object] = {
    "data": [],
    "nextCursor": None,
    "truncated": False,
    "id": "s1",
    "name": "box",
    "status": "allowed",
    "vault": {"id": "v1", "name": "Prod"},
    "gateway": {"address": "gateway.test:443", "scheme": "https"},
    "key": AUTH_KEY,
}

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
    "skill": lambda oc: oc.skill(),
    "vaults.list": lambda oc: oc.vaults.list(q="pr", limit=5, cursor="c1"),
    "vaults.iterate": lambda oc: drain(oc.vaults.iterate()),
    "vaults.get": lambda oc: oc.vaults.get("v1"),
    "vaults.get_by_name": lambda oc: oc.vaults.get_by_name("Prod"),
    "vaults.create": lambda oc: oc.vaults.create(name="Prod"),
    "vaults.rename": lambda oc: oc.vaults.rename("v1", name="Prod2"),
    "vaults.delete": lambda oc: oc.vaults.delete("v1"),
    "vaults.sources": lambda oc: oc.vaults.sources("v1", limit=5, cursor="c1"),
    "vaults.iterate_sources": lambda oc: drain(oc.vaults.iterate_sources("v1")),
    "vaults.connect_source": lambda oc: oc.vaults.connect_source(
        "v1", provider="bitwarden", pairing_code="made-up-code"
    ),
    "sources.get": lambda oc: oc.sources.get("src1"),
    "sources.disconnect": lambda oc: oc.sources.disconnect("src1"),
    "sources.entries": lambda oc: oc.sources.entries(
        "src1", parent="e1", search="open", limit=5, cursor="c1"
    ),
    "sources.iterate_entries": lambda oc: drain(oc.sources.iterate_entries("src1")),
    "sources.check": lambda oc: oc.sources.check("src1", "op://a/b/c"),
    "services.list": lambda oc: oc.services.list(
        "v1", deleted=True, source="onepassword", limit=5, cursor="c1"
    ),
    "services.iterate": lambda oc: drain(oc.services.iterate("v1")),
    "services.create": lambda oc: oc.services.create(
        "v1", kind="api_key", name="k", value="made-up-value", host_pattern="api.example.com"
    ),
    "services.get": lambda oc: oc.services.get("i1"),
    "services.update": lambda oc: oc.services.update("i1", name="n", if_match=3),
    "services.set_value": lambda oc: oc.services.set_value(
        "i1", "another-made-up-value", if_match=4
    ),
    "services.delete": lambda oc: oc.services.delete("i1", destroy=True),
    "services.restore": lambda oc: oc.services.restore("i1"),
    "services.versions": lambda oc: oc.services.versions("i1"),
    "services.restore_version": lambda oc: oc.services.restore_version("i1", 2),
    "services.get_permissions": lambda oc: oc.services.get_permissions("i1"),
    "services.set_permissions": lambda oc: oc.services.set_permissions("i1", service="ask"),
    "agent_sessions.list": lambda oc: oc.agent_sessions.list(
        vault="v1", q="ci", service="svc_1", status="live", identity="d1", limit=5, cursor="c1"
    ),
    "agent_sessions.iterate": lambda oc: drain(oc.agent_sessions.iterate()),
    "agent_sessions.get": lambda oc: oc.agent_sessions.get("s1"),
    "agent_sessions.create": lambda oc: oc.agent_sessions.create(vault_id="v1", services="all"),
    "agent_sessions.rename": lambda oc: oc.agent_sessions.rename("s1", name="x"),
    "agent_sessions.extend": lambda oc: oc.agent_sessions.extend("s1", ttl_seconds=600),
    "agent_sessions.add_service": lambda oc: oc.agent_sessions.add_service("s1", "i1"),
    "agent_sessions.remove_service": lambda oc: oc.agent_sessions.remove_service("s1", "i1"),
    "agent_sessions.end": lambda oc: oc.agent_sessions.end("s1"),
    "approvals.list": lambda oc: oc.approvals.list(vault="v1"),
    "approvals.decide": lambda oc: oc.approvals.decide("p1", vault="v1", decision="approve"),
    "keys.list": lambda oc: oc.keys.list(limit=5, cursor="c1"),
    "keys.iterate": lambda oc: drain(oc.keys.iterate()),
    "keys.get": lambda oc: oc.keys.get("k1"),
    "keys.revoke": lambda oc: oc.keys.revoke("k1", revoke_auth_keys=True),
    "machines.list": lambda oc: oc.machines.list("v1", limit=5, cursor="c1"),
    "machines.iterate": lambda oc: drain(oc.machines.iterate("v1")),
    "machines.create": lambda oc: oc.machines.create(
        "v1", name="ci", description="The nightly run."
    ),
    "machines.get": lambda oc: oc.machines.get("d1"),
    "machines.update": lambda oc: oc.machines.update(
        "d1", name="ci2", description=None, paused=True
    ),
    "machines.delete": lambda oc: oc.machines.delete("d1"),
    "auth_keys.list": lambda oc: oc.auth_keys.list("d1", limit=5, cursor="c1"),
    "auth_keys.iterate": lambda oc: drain(oc.auth_keys.iterate("d1")),
    "auth_keys.create": lambda oc: oc.auth_keys.create("d1", name="runner"),
    "auth_keys.revoke": lambda oc: oc.auth_keys.revoke("d1", "k1", end_sessions=True),
    "org_rules.list": lambda oc: oc.org_rules.list(),
    "org_rules.get": lambda oc: oc.org_rules.get("r1"),
    "org_rules.create": lambda oc: oc.org_rules.create(
        name="Block",
        action="block",
        targets=[NetworkTarget(kind="network", host_pattern="x.test")],
    ),
    "org_rules.update": lambda oc: oc.org_rules.update("r1", enabled=False),
    "org_rules.delete": lambda oc: oc.org_rules.delete("r1"),
    "org_mcp_apps.list": lambda oc: oc.org_mcp_apps.list(),
    "org_mcp_apps.set": lambda oc: oc.org_mcp_apps.set("claude", allowed=False),
    "activity.list": lambda oc: oc.activity.list(
        vault="v1", session="s1", result="blocked", from_=START, to=END, limit=5, cursor="c1"
    ),
    "activity.iterate": lambda oc: drain(oc.activity.iterate()),
    "activity.usage": lambda oc: oc.activity.usage(days=4, vault="v1", session="s1"),
}

# Every public method of a session's own part.
SESSION_CALLS: dict[str, Callable[[AsyncOneCLIAgentSession], Awaitable[object]]] = {
    "status": lambda me: me.status(),
    "sandbox": lambda me: me.sandbox(home="/tmp/box"),
    "services": lambda me: me.services(limit=5, cursor="c1"),
    "iterate_services": lambda me: drain(me.iterate_services()),
    "check": lambda me: me.check("GET", "https://api.example.com/x"),
    "request_service": lambda me: me.request_service("gmail"),
    "end": lambda me: me.end(),
}

# Every public method of the identity part. Its groups are the owner part's own
# classes, so the calls are made again here with an auth key: what the part
# offers is checked by name, and each path against the spec.
IDENTITY_CALLS: dict[str, Callable[[AsyncOneCLIIdentity], Awaitable[object]]] = {
    "me": lambda me: me.me(),
    "signups.me": lambda me: me.signups.me(),
    "signups.replace_key": lambda me: me.signups.replace_key(),
    "vaults.list": lambda me: me.vaults.list(q="pr", limit=5, cursor="c1"),
    "vaults.iterate": lambda me: drain(me.vaults.iterate()),
    "vaults.get": lambda me: me.vaults.get("v1"),
    "vaults.get_by_name": lambda me: me.vaults.get_by_name("Prod"),
    "vaults.sources": lambda me: me.vaults.sources("v1", limit=5, cursor="c1"),
    "vaults.iterate_sources": lambda me: drain(me.vaults.iterate_sources("v1")),
    "services.list": lambda me: me.services.list("v1", limit=5, cursor="c1"),
    "services.iterate": lambda me: drain(me.services.iterate("v1")),
    "agent_sessions.list": lambda me: me.agent_sessions.list(
        vault="v1", q="ci", status="live", identity="d1"
    ),
    "agent_sessions.iterate": lambda me: drain(me.agent_sessions.iterate()),
    "agent_sessions.get": lambda me: me.agent_sessions.get("s1"),
    # No vault named: a machine has one.
    "agent_sessions.create": lambda me: me.agent_sessions.create(services="all"),
    "agent_sessions.rename": lambda me: me.agent_sessions.rename("s1", name="x"),
    "agent_sessions.extend": lambda me: me.agent_sessions.extend("s1", ttl_seconds=600),
    "agent_sessions.add_service": lambda me: me.agent_sessions.add_service("s1", "i1"),
    "agent_sessions.remove_service": lambda me: me.agent_sessions.remove_service("s1", "i1"),
    "agent_sessions.end": lambda me: me.agent_sessions.end("s1"),
}

# Not walked, as node-sdk's toJSON and v1 are not: aclose makes no call,
# identity and agent_session make the other two parts (each walked by itself),
# and signup is the static call, made by itself below.
NOT_WALKED = frozenset({"aclose", "agent_session", "identity", "signup"})

# The operations of the spec that the SDK does not call, each with the reason.
# The reasons come from what the spec says about the operation.
NOT_COVERED: dict[str, str] = {
    "GET /v2/apps": "no SDK call yet: the list of apps that can be connected.",
    "GET /v2/audit": "signed-in session only: the audit log.",
    "GET /v2/counts": "no SDK call yet: totals for the dashboard's overview.",
    "POST /v2/keys": "signed-in session only: a key can never make a key.",
    "GET /v2/me/devices": "the CLI's own: a person's devices, which `onecli login` makes.",
    "DELETE /v2/me/devices": "the CLI's own: signs out every device of a person.",
    "PATCH /v2/me/devices/{id}": "the CLI's own: renames a device.",
    "DELETE /v2/me/devices/{id}": "the CLI's own: signs one device out.",
    "DELETE /v2/me/device": "the CLI's own: `onecli logout` signs the calling device out.",
    "GET /v2/agent-sessions/me/approvals": (
        "the CLI's own: `onecli approvals` lists the session's calls that wait."
    ),
    "GET /v2/agent-sessions/me/approvals/{id}": (
        "the CLI's own: `onecli approvals wait` collects a call's outcome."
    ),
    "DELETE /v2/agent-sessions/me/approvals/{id}": (
        "the CLI's own: `onecli approvals cancel` cancels a waiting call, "
        "or drops a read's kept answer."
    ),
    "GET /v2/agent-sessions/me/gateway-ca": (
        "no SDK call yet: the gateway's certificates, for a session that holds an older copy."
    ),
    "GET /v2/changes": (
        "signed-in session only: a stream of events for a page that shows requests as they happen."
    ),
    "GET /v2/mcp-authorizations/{id}": (
        "signed-in session only: the page where a person approves a chat app reads its request."
    ),
    "PATCH /v2/mcp-authorizations/{id}": (
        "signed-in session only: a person approves or denies a chat app's request."
    ),
    "GET /v2/me": "no SDK call yet: who the caller is and their organizations.",
    "PATCH /v2/me": "signed-in session only: a person changes their own name.",
    "PATCH /v2/org": "the owner, signed in: renames the organization.",
    "DELETE /v2/org": "the owner, signed in: deletes the organization.",
    "GET /v2/org/connections/{id}/connect-fields": (
        "signed-in session only: what an organization connection's connect form starts from."
    ),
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
    "POST /v2/signups/lookup": "the claim page: shows a sign-up before any sign-in.",
    "PATCH /v2/signups/me": "the CLI's own: changes the calling key's sign-up.",
    "DELETE /v2/signups/me": "the CLI's own: deletes the calling key's sign-up.",
    "POST /v2/signups/verify": "the claim page: a signed-in person looks a code up.",
    "POST /v2/signups/{id}/claim": "the claim page: a signed-in person claims a sign-up.",
    "GET /v2/services/{id}/connect-fields": (
        "no SDK call yet: what a connected app's connect form starts from."
    ),
    "GET /v2/skill/{file}": "no SDK call yet: one more file of the skill, as markdown.",
    "GET /v2/vaults/{id}/requested-services": (
        "dashboard only: what agents asked for when a sign-up was claimed into the vault."
    ),
    "DELETE /v2/vaults/{id}/requested-services": (
        "dashboard only: clears what agents asked for on a vault."
    ),
    "GET /v2/vaults/{id}/llm-key-order": (
        "no SDK call yet: the order a vault's LLM keys are tried in."
    ),
    "PUT /v2/vaults/{id}/llm-key-order/{provider}": (
        "no SDK call yet: saves the order of one provider's keys."
    ),
    "DELETE /v2/vaults/{id}/llm-key-order/{provider}": (
        "no SDK call yet: goes back to the default order."
    ),
    "GET /v2/vaults/{id}/llm-key-rests": "no SDK call yet: which of a vault's LLM keys rest now.",
    "DELETE /v2/vaults/{id}/llm-key-rests/{serviceId}": "no SDK call yet: wakes a resting LLM key.",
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
    body: tuple[str, ...] | None
    """The names of the fields the operation's JSON body takes. None: it takes no body."""
    security: tuple[str, ...]
    """The names of the security schemes the operation takes."""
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


def _security_names(operation: dict[str, object]) -> tuple[str, ...]:
    return tuple(name for scheme in _records(operation.get("security")) for name in scheme)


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
    # A refusal gives its reason between these two ends.
    if words.startswith("Not accepted on this call: ") and words.endswith(
        " Sending it is 400 bad_request."
    ):
        return "refuses"
    if words.startswith("Optional."):
        return "takes"
    return "unknown"


def _field_names(spec: dict[str, object], schema: object, into: set[str]) -> set[str]:
    """Every field name a schema allows at its top level, through its references and unions."""
    record = _record(schema)
    if record is None:
        return into
    ref = record.get("$ref")
    if isinstance(ref, str):
        schemas = _record((_record(spec.get("components")) or {}).get("schemas")) or {}
        return _field_names(spec, schemas.get(ref.removeprefix("#/components/schemas/")), into)
    into.update(_record(record.get("properties")) or {})
    for key in ("oneOf", "anyOf", "allOf"):
        for part in _records(record.get(key)):
            _field_names(spec, part, into)
    return into


def _body_fields(spec: dict[str, object], operation: dict[str, object]) -> tuple[str, ...] | None:
    content = _record((_record(operation.get("requestBody")) or {}).get("content")) or {}
    body = _record(content.get("application/json"))
    return None if body is None else tuple(sorted(_field_names(spec, body.get("schema"), set())))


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
                    body=_body_fields(spec or {}, operation),
                    security=_security_names(operation),
                    idempotency_key=_idempotency_key_of(operation),
                )
            )
    return operations


def _is_param(segment: str) -> bool:
    return segment.startswith("{") and segment.endswith("}")


def fits(template: str, path: str) -> bool:
    """Whether a sent path fits a template like ``/v2/vaults/{id}/services``."""
    want = template.split("/")
    got = path.split("/")
    return len(want) == len(got) and all(
        got[i] != "" if _is_param(s) else s == got[i] for i, s in enumerate(want)
    )


def _fixed_parts(template: str) -> int:
    return sum(1 for s in template.split("/") if not _is_param(s))


def operation_of(operations: list[Operation], call: RecordedCall) -> Operation | None:
    """The operation a call belongs to: ``/v2/agent-sessions/me`` wins over ``.../{id}``."""
    matches = [o for o in operations if o.method == call.method and fits(o.template, call.path)]
    matches.sort(key=lambda o: _fixed_parts(o.template), reverse=True)
    return matches[0] if matches else None


def method_names(target: object, prefix: str = "") -> list[str]:
    """The names of the methods on a client, like ``agent_sessions.add_service``."""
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


def session() -> AsyncOneCLIAgentSession:
    return AsyncOneCLI.agent_session(token=TOKEN, url=URL)


def identity() -> AsyncOneCLIIdentity:
    return AsyncOneCLI.identity(auth_key=AUTH_KEY, url=URL)


# The security schemes of the spec that each part's credential answers to. An
# auth key also reads and swaps its own sign-up (signupKeyBearer).
SCHEME_OF = {
    KEY: ("userBearer",),
    TOKEN: ("agentSessionBearer",),
    AUTH_KEY: ("identityBearer", "signupKeyBearer"),
}


OPERATIONS = read_operations()
SPEC_KEYS = [o.key for o in OPERATIONS]


def answer(call: RecordedCall) -> httpx2.Response:
    if call.path == "/v2/vaults" and call.query.get("q") == "Prod":
        return json_answer(200, FOUND)
    return json_answer(200, BODY)


@pytest.fixture
async def calls(monkeypatch: pytest.MonkeyPatch) -> list[RecordedCall]:
    recorded = record(monkeypatch, answer)
    fake_clock(monkeypatch)
    oc = owner()
    for call in OWNER_CALLS.values():
        await call(oc)
    # The static call: an agent with no key signs up.
    await AsyncOneCLI.signup(computer="agent", name="box", kind="claude", url=URL)
    me = session()
    for call in SESSION_CALLS.values():
        await call(me)
    own = identity()
    for call in IDENTITY_CALLS.values():
        await call(own)
    return recorded


async def test_calls_every_public_method_of_the_three_parts(calls: list[RecordedCall]) -> None:
    assert sorted(OWNER_CALLS) == method_names(owner())
    assert sorted(SESSION_CALLS) == method_names(session())
    assert sorted(IDENTITY_CALLS) == method_names(identity())
    # One call or more for each method.
    assert len(calls) >= len(OWNER_CALLS) + len(SESSION_CALLS) + len(IDENTITY_CALLS) + 1


async def test_sends_each_parts_credential_only_to_operations_that_take_it(
    calls: list[RecordedCall],
) -> None:
    # The identity part offers a call only when the spec lets an auth key make
    # it. The same holds for the other two parts and their credentials.
    wrong: list[str] = []
    by_identity = 0
    for call in calls:
        bearer = call.headers.get("authorization", "").removeprefix("Bearer ")
        schemes = SCHEME_OF.get(bearer)
        operation = operation_of(OPERATIONS, call)
        if operation is None or schemes is None:
            continue
        by_identity += bearer == AUTH_KEY
        if not any(s in operation.security for s in schemes):
            wrong.append(f"{operation.key} does not take {' or '.join(schemes)}")
    assert wrong == []
    assert by_identity >= len(IDENTITY_CALLS)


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


async def test_sends_only_body_fields_the_operation_takes_and_a_body_only_where_it_takes_one(
    calls: list[RecordedCall],
) -> None:
    wrong: list[str] = []
    bodies = 0
    for call in calls:
        operation = operation_of(OPERATIONS, call)
        if operation is None or call.body is None:
            continue
        bodies += 1
        sent = _record(call.body)
        if operation.body is None or sent is None:
            wrong.append(f"{operation.key} takes no such body")
            continue
        wrong.extend(f"{operation.key} body.{name}" for name in sent if name not in operation.body)
    assert bodies > 10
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
