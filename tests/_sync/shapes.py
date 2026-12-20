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
    AgentSessions,
    CreatedAuthKey,
    OneCLI,
    SandboxSession,
    SignupKey,
    StartedSignup,
)
from onecli.types import (
    AgentSessionDetails,
    AgentSessionSummary,
    AuthKey,
    IdentitySelf,
    Machine,
    OwnService,
    Page,
    Service,
    ServiceRequest,
    SessionCheck,
    SessionCheckUnknown,
    Signup,
    Source,
    SourceCheck,
    SourceDetails,
    SourceEntry,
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
    create(vault_id="v1", services=("svc1",))
    # Secret managers are no longer given to a session: a key points at an item.
    create(vault_id="v1", services="all", source_ids=["src1"])  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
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


def secret_managers(onecli: OneCLI) -> None:
    # A key's value is kept here or read from a secret manager.
    op = {"provider": "onepassword", "ref": "op://Eng/OpenAI/credential"}
    assert_type(onecli.services.create("v1", kind="llm_key", provider="openai", source=op), Service)
    assert_type(
        onecli.services.create(
            "v1", kind="api_key", name="k", source=op, host_pattern="api.example.com"
        ),
        Service,
    )
    # Not both.
    onecli.services.create("v1", kind="llm_key", provider="openai", value="v", source=op)  # pyright: ignore[reportCallIssue, reportArgumentType]  # ty: ignore[no-matching-overload]
    onecli.services.set_value("i1", source=op, if_match=2)
    # The secret managers of a vault.
    assert_type(onecli.vaults.connect_source("v1", provider="bitwarden", pairing_code="c"), Source)
    assert_type(
        onecli.vaults.connect_source("v1", provider="onepassword", service_account_token="t"),
        Source,
    )
    # 1Password takes a token, not a pairing code.
    onecli.vaults.connect_source("v1", provider="onepassword", pairing_code="c")  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
    assert_type(onecli.sources.get("src1"), SourceDetails)
    assert_type(onecli.sources.entries("src1", parent="e1"), Page[SourceEntry])
    assert_type(onecli.sources.check("src1", "op://Eng/OpenAI/credential"), SourceCheck)
    assert_type(onecli.sources.disconnect("src1"), None)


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


def signup_and_sandbox(me: OneCLIAgentSession) -> None:
    """A sign-up answers its key once. A token you hold answers a sandbox session."""
    signed = OneCLI.signup(computer="agent", name="bot", services=["github"])
    assert_type(signed, StartedSignup)
    assert_type(signed.key, str)
    assert_type(signed.claim_url, str)
    held_by = OneCLI.identity(auth_key=signed.key)
    assert_type(held_by.signups.me(), Signup)
    assert_type(held_by.signups.replace_key(), SignupKey)
    # What the agent runs on is one of two words, and it is never left out.
    OneCLI.signup(computer="server")  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
    OneCLI.signup()  # pyright: ignore[reportCallIssue]  # ty: ignore[missing-argument]
    # Options are never positional.
    OneCLI.signup("agent")  # pyright: ignore[reportCallIssue]  # ty: ignore[too-many-positional-arguments, missing-argument]
    asked = me.request_service("gmail")
    assert_type(asked, ServiceRequest)
    assert_type(asked.line, str | None)
    assert_type(me.check(service="gmail"), SessionCheck | SessionCheckUnknown)
    # A service is asked about alone, never with a call.
    me.check("GET", "https://a", service="gmail")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    held = me.sandbox(home="/tmp/x", timeout=5, max_retries=1)
    assert_type(held, SandboxSession)
    # A session you were handed is not yours to end by leaving a scope.
    with held:  # pyright: ignore[reportGeneralTypeIssues]  # ty: ignore[invalid-context-manager]
        pass
    # The session agent_sessions.create answers is a sandbox session too.
    started: SandboxSession = OneCLI(key="k").agent_sessions.create(vault_id="v1", services="all")
    del started

    # The session's own part.
    assert_type(me.services(), Page[OwnService])
    assert_type(me.end(), None)


def machines_and_auth_keys(onecli: OneCLI) -> None:
    """The owner part makes machines and their auth keys."""
    machines = onecli.machines
    assert_type(machines.list("v1", limit=5), Page[Machine])
    assert_type(machines.create("v1", name="ci", description="d"), Machine)
    assert_type(machines.update("d1", description=None, paused=True), Machine)
    assert_type(machines.delete("d1"), None)
    # A list has no kind: it is a vault's machines.
    machines.list("v1", kind="device")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]

    keys = onecli.auth_keys
    assert_type(keys.list("d1"), Page[AuthKey])
    made = keys.create("d1", name="runner")
    assert_type(made, CreatedAuthKey)
    assert_type(made.key, str)
    assert_type(made.expires_at, str | None)
    # An auth key has no end date to pick.
    keys.create("d1", name="runner", expires_in_days=30)  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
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

    # A machine has one vault, so a start may name none. A device names one.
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
    _ = me.machines  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # ty: ignore[missing-attribute]
    _ = me.auth_keys  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # ty: ignore[missing-attribute]
    _ = me.sandbox  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # ty: ignore[missing-attribute]
