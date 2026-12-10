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
    AsyncAgentSession,
    AsyncAgentSessionRequest,
    AsyncAgentSessions,
    AsyncOneCLI,
    AsyncSandboxSession,
    CreatedAuthKey,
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
    from collections.abc import Awaitable, Callable

    from onecli import AsyncOneCLIAgentSession, AsyncOneCLIIdentity
    from onecli._async._http import AsyncHttp


async def shapes(onecli: AsyncOneCLI) -> None:
    create = onecli.agent_sessions.create

    # One vault, by id or by name, and the services the session may use.
    await create(vault_id="v1", services="all")
    await create(vault_name="Production", services=["svc1", "svc2"])
    await create(vault_id="v1", services=("svc1",), source_ids=["src1"])
    await create(vault_id="v1", services=[])
    # services is required: leaving it out never means "all".
    await create(vault_id="v1")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    await create(vault_name="Production", name="bot")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    # None is not a way to say "all" either.
    await create(vault_id="v1", services=None)  # pyright: ignore[reportArgumentType]  # ty: ignore[no-matching-overload]
    # A vault is required.
    await create(services="all")  # pyright: ignore[reportCallIssue]  # ty: ignore[invalid-argument-type]
    # Not both a vault_id and a vault_name.
    await create(vault_id="v1", vault_name="Production", services="all")  # pyright: ignore[reportCallIssue, reportArgumentType]  # ty: ignore[no-matching-overload]

    # The lifetimes.
    await create(vault_id="v1", services="all", ttl_seconds=600)
    await create(vault_id="v1", services="all", expires_at="2026-12-24T00:00:00Z")
    await create(vault_id="v1", services="all", no_expiry=True)
    # ttl_seconds is a number.
    await create(vault_id="v1", services="all", ttl_seconds="600")  # pyright: ignore[reportArgumentType]  # ty: ignore[no-matching-overload]

    # The labels.
    await create(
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
    await create(vault_id="v1", services="all", host="box-7")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    # No token you already hold goes into a start.
    await create(vault_id="v1", services="all", held_credential="x")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]

    # The answer always has the token.
    assert_type(await create(vault_id="v1", services="all"), AsyncAgentSession)
    assert_type(
        await create(vault_name="Production", services="all", timeout=5.0, max_retries=0),
        AsyncAgentSession,
    )

    # The reads answer plain shapes, with no token.
    sessions = onecli.agent_sessions
    assert_type(await sessions.list(vault="v1", status="live"), Page[AgentSessionSummary])
    assert_type(await sessions.get("s1"), AgentSessionDetails)
    assert_type(await sessions.rename("s1", name="x"), AgentSessionDetails)
    # status is live or ended: expired sessions are listed with the ended ones.
    await sessions.list(status="expired")  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]

    # extend takes exactly one end.
    assert_type(await sessions.extend("s1", ttl_seconds=600), AgentSessionDetails)
    assert_type(await sessions.extend("s1", expires_at="2026-12-24T00:00:00Z"), AgentSessionDetails)
    assert_type(await sessions.extend("s1", no_expiry=True), AgentSessionDetails)
    await sessions.extend("s1")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    await sessions.extend("s1", ttl_seconds=600, no_expiry=True)  # pyright: ignore[reportCallIssue, reportArgumentType]  # ty: ignore[no-matching-overload]
    assert_type(await sessions.add_service("s1", "svc1"), None)
    assert_type(await sessions.end("s1"), None)

    # Access requests.
    assert_type(
        await onecli.access_requests.list(vault="v1", session="s1", status="pending"),
        Page[AccessRequest],
    )
    assert_type(await onecli.access_requests.allow("r1", service_id="svc1"), AccessRequest)
    assert_type(await onecli.access_requests.deny("r1"), AccessRequest)

    # The per-call options are keywords on every kind of method.
    assert_type(await onecli.vaults.list(q="pr", timeout=5.0), Page[Vault])
    assert_type(await onecli.vaults.get_by_name("Production", timeout=2.0), Vault)
    assert_type(await onecli.vaults.sources("v1"), Page[Source])
    assert_type(await onecli.vaults.create(name="Prod", idempotency_key="k", max_retries=3), Vault)
    assert_type(await onecli.services.update("i1", name="n", if_match=3), Service)
    assert_type(await onecli.services.delete("i1", destroy=True), None)
    # set_value needs the version that was read.
    await onecli.services.set_value("i1", "made-up-value")  # pyright: ignore[reportCallIssue]  # ty: ignore[missing-argument]
    # An option the calls do not have.
    await onecli.vaults.get("v1", retries=2)  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    # Options are never positional.
    await onecli.vaults.list("pr")  # pyright: ignore[reportCallIssue]  # ty: ignore[too-many-positional-arguments]


async def sandbox_members(session: AsyncAgentSession) -> None:
    """The session's sandbox members."""
    assert_type(session.token, str)
    assert_type(session.env, dict[str, str])
    assert_type(session.setup_command, str)
    assert_type(session.allow_hosts, list[str])
    base_url: Callable[[str], str] = session.base_url
    end: Callable[[], Awaitable[None]] = session.end
    async with session as held:
        assert_type(held, AsyncAgentSession)
    del base_url, end


async def request_and_sandbox(me: AsyncOneCLIAgentSession) -> None:
    """A session request answers a started session. A token you hold answers a sandbox session."""
    request = await AsyncOneCLI.request_session(
        name="bot", runtime="linux", kind="claude", home="/tmp/x"
    )
    assert_type(request, AsyncAgentSessionRequest)
    assert_type(request.user_code, str)
    assert_type(request.interval, int)
    assert_type(await request.wait(), AsyncAgentSession)
    held = await me.sandbox(home="/tmp/x", timeout=5, max_retries=1)
    assert_type(held, AsyncSandboxSession)
    # A session you were handed is not yours to end by leaving a scope.
    async with held:  # pyright: ignore[reportGeneralTypeIssues]  # ty: ignore[invalid-context-manager]
        pass
    # The person who approves picks the vault and the services, not the request.
    await AsyncOneCLI.request_session(vault_id="v1")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    await AsyncOneCLI.request_session(services="all")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    # A request takes no token: it is how a place gets one.
    await AsyncOneCLI.request_session(token="x")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    # Options are never positional.
    await AsyncOneCLI.request_session("bot")  # pyright: ignore[reportCallIssue]  # ty: ignore[too-many-positional-arguments]
    # The session agent_sessions.create answers is a sandbox session too.
    started: AsyncSandboxSession = await AsyncOneCLI(key="k").agent_sessions.create(
        vault_id="v1", services="all"
    )
    del started

    # What the session's own part asks for: exactly one thing.
    assert_type(await me.services(), Page[OwnService])
    assert_type(await me.request(service="github", reason="why"), AccessRequest)
    assert_type(await me.request(more_seconds=3600), AccessRequest)
    await me.request()  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    await me.request(service="github", more_seconds=60)  # pyright: ignore[reportCallIssue, reportArgumentType]  # ty: ignore[no-matching-overload]
    # The thing to ask for is named: a bare word could be either.
    await me.request("github")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    assert_type(await me.wait_for_request("r1", timeout_seconds=60), AccessRequest)
    assert_type(await me.end(), None)


async def identities_and_auth_keys(onecli: AsyncOneCLI) -> None:
    """The owner part makes identities and their auth keys."""
    identities = onecli.identities
    assert_type(await identities.list("v1", kind="computer", limit=5), Page[Identity])
    assert_type(await identities.create("v1", name="ci", description="d"), Identity)
    assert_type(await identities.update("d1", description=None, paused=True), Identity)
    assert_type(await identities.delete("d1"), None)
    # A list is of a vault's identities or of computers, nothing else.
    await identities.list("v1", kind="person")  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
    # No route makes a computer: an identity made here belongs to the vault.
    await identities.create("v1", name="ci", kind="computer")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]

    keys = onecli.auth_keys
    assert_type(await keys.list("d1"), Page[AuthKey])
    made = await keys.create("d1", name="runner", expires_in_days=30)
    assert_type(made, CreatedAuthKey)
    assert_type(made.key, str)
    assert_type(made.expires_at, str)
    assert_type(await keys.revoke("d1", "k1", end_sessions=True), None)
    # The call is sent once, so it takes no key that would let it be sent again.
    await keys.create("d1", name="runner", idempotency_key="k")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    # A key always has a name.
    await keys.create("d1")  # pyright: ignore[reportCallIssue]  # ty: ignore[missing-argument]
    assert_type(await onecli.keys.revoke("k1", revoke_auth_keys=True), None)
    await onecli.agent_sessions.list(identity="d1")


def agent_sessions_of_a_part(http: AsyncHttp) -> None:
    """The type in the brackets and the flag a part makes it with are one fact."""
    assert_type(AsyncAgentSessions(http), AsyncAgentSessions[Literal[False]])
    assert_type(AsyncAgentSessions(http, vault_optional=True), AsyncAgentSessions[Literal[True]])
    AsyncAgentSessions[Literal[True]](http)  # pyright: ignore[reportCallIssue]  # ty: ignore[invalid-argument-type]
    AsyncAgentSessions[Literal[False]](http, vault_optional=True)  # pyright: ignore[reportArgumentType]  # ty: ignore[no-matching-overload]


async def identity_part(me: AsyncOneCLIIdentity, onecli: AsyncOneCLI) -> None:
    """The identity part starts sessions, reads its vaults and manages nothing."""
    assert_type(await me.me(), IdentitySelf)
    assert_type(me.agent_sessions, AsyncAgentSessions[Literal[True]])
    owners: AsyncAgentSessions = onecli.agent_sessions
    assert_type(owners, AsyncAgentSessions[Literal[False]])

    # A vault's identity has one vault, so a start may name none. A computer names one.
    start = me.agent_sessions.create
    assert_type(await start(services="all"), AsyncAgentSession)
    assert_type(await start(vault_id="v1", services=["svc1"]), AsyncAgentSession)
    assert_type(await start(vault_name="Production", services="all"), AsyncAgentSession)
    # Not both, here too.
    await start(vault_id="v1", vault_name="Production", services="all")  # pyright: ignore[reportCallIssue, reportArgumentType]  # ty: ignore[no-matching-overload]
    # services is required on every part.
    await start()  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    # The rest of agent sessions is the owner part's.
    assert_type(await me.agent_sessions.extend("s1", ttl_seconds=600), AgentSessionDetails)
    assert_type(await me.agent_sessions.end("s1"), None)

    # The reads of vaults and services, and none of the writes.
    assert_type(await me.vaults.list(q="pr"), Page[Vault])
    assert_type(await me.vaults.get_by_name("Production"), Vault)
    assert_type(await me.vaults.sources("v1"), Page[Source])
    assert_type(await me.services.list("v1"), Page[Service])
    await me.vaults.create(name="Prod")  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]  # ty: ignore[missing-attribute]
    await me.vaults.delete("v1")  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]  # ty: ignore[missing-attribute]
    await me.services.get("i1")  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]  # ty: ignore[missing-attribute]
    await me.services.set_value("i1", "made-up-value", if_match=1)  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]  # ty: ignore[missing-attribute]
    # Nothing that manages, and nothing a session's own token does.
    _ = me.keys  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # ty: ignore[missing-attribute]
    _ = me.identities  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # ty: ignore[missing-attribute]
    _ = me.auth_keys  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # ty: ignore[missing-attribute]
    _ = me.sandbox  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType]  # ty: ignore[missing-attribute]
