# Made from tests/_async/shapes.py by scripts/gen_sync.py. Do not edit.
"""What the type checkers refuse and allow.

The port of node-sdk's test/types.test.ts. pyright and ty are the real test
here: each expected error carries a ``pyright: ignore`` and a ``ty: ignore``
for its rule, and both checkers fail on an ignore that is no longer needed, as
``@ts-expect-error`` does. The code in ``shapes`` is never run, and pytest
does not collect this file.

Where the types differ from node-sdk's:

- Two lifetimes at once (``ttl_seconds`` with ``expires_at`` or ``no_expiry``)
  type-check on ``agent_sessions.create``, which refuses them before any
  call. Spelling the rule out would take eight overloads. ``extend`` does
  spell it out: it has three.
- node-sdk's "keep code written for 4.0 compiling" checks have no Python twin:
  the Python SDK starts at 0.1.0, with no ``VaultDetail``.
- What ``create`` takes on each part is the type in the brackets of
  ``AgentSessions``: ``Literal[True]`` where a start may name no vault. Node
  writes the input's own type there, and Python has no such type: the input
  is keywords.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, assert_type

from onecli import (
    AgentSession,
    AgentSessionRequest,
    AgentSessions,
    CreatedAuthKey,
    OneCLI,
    SandboxSession,
)
from onecli.types import (
    AccessRequest,
    AgentSessionDetails,
    AgentSessionSummary,
    AuthKey,
    Identity,
    IdentitySelf,
    OwnService,
    Page,
    Service,
    Source,
    Vault,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from onecli import OneCLIAgentSession, OneCLIIdentity
    from onecli._sync._http import Http


def shapes(onecli: OneCLI) -> None:
    create = onecli.agent_sessions.create

    # One vault, by id or by name, and the services the session may use.
    create(vault_id="v1", services="all")
    create(vault_name="Production", services=["svc1", "svc2"])
    create(vault_id="v1", services=("svc1",), source_ids=["src1"])
    create(vault_id="v1", services=[])
    # services is required: leaving it out never means "all".
    create(vault_id="v1")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    create(vault_name="Production", name="bot")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    # None is not a way to say "all" either.
    create(vault_id="v1", services=None)  # pyright: ignore[reportArgumentType]  # ty: ignore[no-matching-overload]
    # A vault is required.
    create(services="all")  # pyright: ignore[reportCallIssue]  # ty: ignore[invalid-argument-type]
    # Not both a vault_id and a vault_name.
    create(vault_id="v1", vault_name="Production", services="all")  # pyright: ignore[reportCallIssue, reportArgumentType]  # ty: ignore[no-matching-overload]

    # The lifetimes.
    create(vault_id="v1", services="all", ttl_seconds=600)
    create(vault_id="v1", services="all", expires_at="2026-12-24T00:00:00Z")
    create(vault_id="v1", services="all", no_expiry=True)
    # ttl_seconds is a number.
    create(vault_id="v1", services="all", ttl_seconds="600")  # pyright: ignore[reportArgumentType]  # ty: ignore[no-matching-overload]

    # The labels.
    create(
        vault_name="Production",
        services="all",
        name="nightly",
        runtime="docker",
        provider="e2b",
        kind="claude",
        home="/home/agent/.onecli",
        ttl_seconds=900,
    )
    # A field the call does not have: the server takes no host.
    create(vault_id="v1", services="all", host="box-7")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    # No token you already hold goes into a start.
    create(vault_id="v1", services="all", held_credential="x")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]

    # The answer always has the token.
    assert_type(create(vault_id="v1", services="all"), AgentSession)
    assert_type(
        create(vault_name="Production", services="all", timeout=5.0, max_retries=0),
        AgentSession,
    )

    # The reads answer plain shapes, with no token.
    sessions = onecli.agent_sessions
    assert_type(sessions.list(vault="v1", status="live"), Page[AgentSessionSummary])
    assert_type(sessions.get("s1"), AgentSessionDetails)
    assert_type(sessions.rename("s1", name="x"), AgentSessionDetails)
    # status is live or ended: expired sessions are listed with the ended ones.
    sessions.list(status="expired")  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]

    # extend takes exactly one end.
    assert_type(sessions.extend("s1", ttl_seconds=600), AgentSessionDetails)
    assert_type(sessions.extend("s1", expires_at="2026-12-24T00:00:00Z"), AgentSessionDetails)
    assert_type(sessions.extend("s1", no_expiry=True), AgentSessionDetails)
    sessions.extend("s1")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    sessions.extend("s1", ttl_seconds=600, no_expiry=True)  # pyright: ignore[reportCallIssue, reportArgumentType]  # ty: ignore[no-matching-overload]
    assert_type(sessions.add_service("s1", "svc1"), None)
    assert_type(sessions.end("s1"), None)

    # Access requests.
    assert_type(
        onecli.access_requests.list(vault="v1", session="s1", status="pending"),
        Page[AccessRequest],
    )
    assert_type(onecli.access_requests.allow("r1", service_id="svc1"), AccessRequest)
    assert_type(onecli.access_requests.deny("r1"), AccessRequest)

    # The per-call options are keywords on every kind of method.
    assert_type(onecli.vaults.list(q="pr", timeout=5.0), Page[Vault])
    assert_type(onecli.vaults.get_by_name("Production", timeout=2.0), Vault)
    assert_type(onecli.vaults.sources("v1"), Page[Source])
    assert_type(onecli.vaults.create(name="Prod", idempotency_key="k", max_retries=3), Vault)
    assert_type(onecli.services.update("i1", name="n", if_match=3), Service)
    assert_type(onecli.services.delete("i1", destroy=True), None)
    # set_value needs the version that was read.
    onecli.services.set_value("i1", "made-up-value")  # pyright: ignore[reportCallIssue]  # ty: ignore[missing-argument]
    # An option the calls do not have.
    onecli.vaults.get("v1", retries=2)  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    # Options are never positional.
    onecli.vaults.list("pr")  # pyright: ignore[reportCallIssue]  # ty: ignore[too-many-positional-arguments]


def sandbox_members(session: AgentSession) -> None:
    """The session's sandbox members."""
    assert_type(session.token, str)
    assert_type(session.env, dict[str, str])
    assert_type(session.setup_command, str)
    assert_type(session.allow_hosts, list[str])
    base_url: Callable[[str], str] = session.base_url
    end: Callable[[], None] = session.end
    with session as held:
        assert_type(held, AgentSession)
    del base_url, end


def request_and_sandbox(me: OneCLIAgentSession) -> None:
    """A session request answers a started session. A token you hold answers a sandbox session."""
    request = OneCLI.request_session(name="bot", runtime="linux", kind="claude", home="/tmp/x")
    assert_type(request, AgentSessionRequest)
    assert_type(request.user_code, str)
    assert_type(request.interval, int)
    assert_type(request.wait(), AgentSession)
    held = me.sandbox(home="/tmp/x", timeout=5, max_retries=1)
    assert_type(held, SandboxSession)
    # A session you were handed is not yours to end by leaving a scope.
    with held:  # pyright: ignore[reportGeneralTypeIssues]  # ty: ignore[invalid-context-manager]
        pass
    # The person who approves picks the vault and the services, not the request.
    OneCLI.request_session(vault_id="v1")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    OneCLI.request_session(services="all")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    # A request takes no token: it is how a place gets one.
    OneCLI.request_session(token="x")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    # Options are never positional.
    OneCLI.request_session("bot")  # pyright: ignore[reportCallIssue]  # ty: ignore[too-many-positional-arguments]
    # The session agent_sessions.create answers is a sandbox session too.
    started: SandboxSession = OneCLI(key="k").agent_sessions.create(vault_id="v1", services="all")
    del started

    # What the session's own part asks for: exactly one thing.
    assert_type(me.services(), Page[OwnService])
    assert_type(me.request(service="github", reason="why"), AccessRequest)
    assert_type(me.request(more_seconds=3600), AccessRequest)
    me.request()  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    me.request(service="github", more_seconds=60)  # pyright: ignore[reportCallIssue, reportArgumentType]  # ty: ignore[no-matching-overload]
    # The thing to ask for is named: a bare word could be either.
    me.request("github")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    assert_type(me.wait_for_request("r1", timeout_seconds=60), AccessRequest)
    assert_type(me.end(), None)


def identities_and_auth_keys(onecli: OneCLI) -> None:
    """The owner part makes identities and their auth keys."""
    identities = onecli.identities
    assert_type(identities.list("v1", kind="computer", limit=5), Page[Identity])
    assert_type(identities.create("v1", name="ci", description="d"), Identity)
    assert_type(identities.update("d1", description=None, paused=True), Identity)
    assert_type(identities.delete("d1"), None)
    # A list is of a vault's identities or of computers, nothing else.
    identities.list("v1", kind="person")  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
    # No route makes a computer: an identity made here belongs to the vault.
    identities.create("v1", name="ci", kind="computer")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]

    keys = onecli.auth_keys
    assert_type(keys.list("d1"), Page[AuthKey])
    made = keys.create("d1", name="runner", expires_in_days=30)
    assert_type(made, CreatedAuthKey)
    assert_type(made.key, str)
    assert_type(made.expires_at, str)
    assert_type(keys.revoke("d1", "k1", end_sessions=True), None)
    # The call is sent once, so it takes no key that would let it be sent again.
    keys.create("d1", name="runner", idempotency_key="k")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    # A key always has a name.
    keys.create("d1")  # pyright: ignore[reportCallIssue]  # ty: ignore[missing-argument]
    assert_type(onecli.keys.revoke("k1", revoke_auth_keys=True), None)
    onecli.agent_sessions.list(identity="d1")


def agent_sessions_of_a_part(http: Http) -> None:
    """The type in the brackets and the flag a part makes it with are one fact."""
    assert_type(AgentSessions(http), AgentSessions[Literal[False]])
    assert_type(AgentSessions(http, vault_optional=True), AgentSessions[Literal[True]])
    AgentSessions[Literal[True]](http)  # pyright: ignore[reportCallIssue]  # ty: ignore[invalid-argument-type]
    AgentSessions[Literal[False]](http, vault_optional=True)  # pyright: ignore[reportArgumentType]  # ty: ignore[no-matching-overload]


def identity_part(me: OneCLIIdentity, onecli: OneCLI) -> None:
    """The identity part starts sessions, reads its vaults and manages nothing."""
    assert_type(me.me(), IdentitySelf)
    assert_type(me.agent_sessions, AgentSessions[Literal[True]])
    owners: AgentSessions = onecli.agent_sessions
    assert_type(owners, AgentSessions[Literal[False]])

    # A vault's identity has one vault, so a start may name none. A computer names one.
    start = me.agent_sessions.create
    assert_type(start(services="all"), AgentSession)
    assert_type(start(vault_id="v1", services=["svc1"]), AgentSession)
    assert_type(start(vault_name="Production", services="all"), AgentSession)
    # Not both, here too.
    start(vault_id="v1", vault_name="Production", services="all")  # pyright: ignore[reportCallIssue, reportArgumentType]  # ty: ignore[no-matching-overload]
    # services is required on every part.
    start()  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    # The rest of agent sessions is the owner part's.
    assert_type(me.agent_sessions.extend("s1", ttl_seconds=600), AgentSessionDetails)
    assert_type(me.agent_sessions.end("s1"), None)

    # The reads of vaults and services, and none of the writes.
    assert_type(me.vaults.list(q="pr"), Page[Vault])
    assert_type(me.vaults.get_by_name("Production"), Vault)
    assert_type(me.vaults.sources("v1"), Page[Source])
    assert_type(me.services.list("v1"), Page[Service])
    me.vaults.create(name="Prod")  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]  # ty: ignore[missing-attribute]
    me.vaults.delete("v1")  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]  # ty: ignore[missing-attribute]
    me.services.get("i1")  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]  # ty: ignore[missing-attribute]
    me.services.set_value("i1", "made-up-value", if_match=1)  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]  # ty: ignore[missing-attribute]
    # Nothing that manages, and nothing a session's own token does.
    _ = me.keys  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # ty: ignore[missing-attribute]
    _ = me.identities  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # ty: ignore[missing-attribute]
    _ = me.auth_keys  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # ty: ignore[missing-attribute]
    _ = me.sandbox  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # ty: ignore[missing-attribute]
