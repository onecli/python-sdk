"""What the type checkers refuse and allow.

The port of node-sdk's test/types.test.ts. pyright and ty are the real test
here: each expected error carries a ``pyright: ignore`` and a ``ty: ignore``
for its rule, and both checkers fail on an ignore that is no longer needed, as
``@ts-expect-error`` does. The code in ``shapes`` is never run, and pytest
does not collect this file.

Where the types differ from node-sdk's:

- Two lifetimes at once (``ttl_seconds`` with ``expires_at`` or ``no_expiry``)
  type-check, and ``agents.create`` refuses them before any call. Spelling the
  rule out would take sixteen overloads.
- node-sdk's "keep code written for 4.0 compiling" checks have no Python twin:
  the Python SDK starts at 0.1.0, with no ``VaultDetail``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, assert_type

from onecli import AsyncAgentSignup, AsyncConnectedAgent, AsyncOneCLI, SandboxAgent
from onecli.types import Item, KeptAgent, Page, Vault

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from onecli import AsyncOneCLIAgent


async def shapes(onecli: AsyncOneCLI) -> None:
    create = onecli.agents.create

    # One vault, by id or by name.
    await create(vault_id="v1")
    await create(vault_name="Production")
    # A vault is required.
    await create(name="bot")  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]
    # Not both a vault_id and a vault_name.
    await create(vault_id="v1", vault_name="Production")  # pyright: ignore[reportCallIssue, reportArgumentType]  # ty: ignore[no-matching-overload]

    # The lifetimes.
    await create(vault_id="v1", ttl_seconds=600)
    await create(vault_id="v1", expires_at="2026-12-24T00:00:00Z")
    await create(vault_id="v1", no_expiry=True)
    # ttl_seconds is a number.
    await create(vault_id="v1", ttl_seconds="600")  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]

    # The words that describe an agent.
    await create(
        vault_name="Production",
        name="nightly",
        runtime="docker",
        host="box-7",
        provider="e2b",
        kind="claude",
        home="/home/agent/.onecli",
        ttl_seconds=900,
    )
    # runtime is one of the four the server knows.
    await create(vault_id="v1", runtime="plan9")  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
    # A field the call does not have.
    await create(vault_id="v1", ttl_second=600)  # pyright: ignore[reportCallIssue]  # ty: ignore[no-matching-overload]

    # With no held credential the answer always has a credential.
    assert_type(await create(vault_id="v1"), AsyncConnectedAgent)
    assert_type(
        await create(vault_name="Production", timeout=5.0, max_retries=0), AsyncConnectedAgent
    )
    # With one, the server may answer the agent the place already holds.
    assert_type(await create(vault_id="v1", held_credential="x"), AsyncConnectedAgent | KeptAgent)
    assert_type(
        await create(vault_name="Production", held_credential="x", replace=True),
        AsyncConnectedAgent | KeptAgent,
    )

    # The per-call options are keywords on every kind of method.
    assert_type(await onecli.vaults.list(q="pr", timeout=5.0), Page[Vault])
    assert_type(await onecli.vaults.get_by_name("Production", timeout=2.0), Vault)
    assert_type(await onecli.vaults.create(name="Prod", idempotency_key="k", max_retries=3), Vault)
    assert_type(await onecli.items.update("i1", name="n", if_match=3), Item)
    assert_type(await onecli.items.delete("i1", destroy=True), None)
    # set_value needs the version that was read.
    await onecli.items.set_value("i1", "made-up-value")  # pyright: ignore[reportCallIssue]  # ty: ignore[missing-argument]
    # An option the calls do not have.
    await onecli.vaults.get("v1", retries=2)  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    # Options are never positional.
    await onecli.vaults.list("pr")  # pyright: ignore[reportCallIssue]  # ty: ignore[too-many-positional-arguments]


async def sandbox_members(agent: AsyncConnectedAgent) -> None:
    """The agent's sandbox members."""
    assert_type(agent.env, dict[str, str])
    assert_type(agent.setup_command, str)
    assert_type(agent.allow_hosts, list[str])
    base_url: Callable[[str], str] = agent.base_url
    disconnect: Callable[[], Awaitable[None]] = agent.disconnect
    async with agent as held:
        assert_type(held, AsyncConnectedAgent)
    del base_url, disconnect


async def sign_up_and_sandbox(me: AsyncOneCLIAgent) -> None:
    """A sign-up and a credential you hold answer the same kind of agent."""
    signup = await AsyncOneCLI.sign_up(name="bot", runtime="linux", kind="rakazo", home="/tmp/x")
    assert_type(signup, AsyncAgentSignup)
    assert_type(signup.user_code, str)
    assert_type(signup.interval, int)
    assert_type(await signup.wait(), SandboxAgent)
    assert_type(await me.sandbox(home="/tmp/x", timeout=5, max_retries=1), SandboxAgent)
    # The person who approves picks the vault, not the sign-up.
    await AsyncOneCLI.sign_up(vault_id="v1")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    # A sign-up takes no credential: it is how an agent gets one.
    await AsyncOneCLI.sign_up(credential="x")  # pyright: ignore[reportCallIssue]  # ty: ignore[unknown-argument]
    # runtime is one of the four the server knows.
    await AsyncOneCLI.sign_up(runtime="plan9")  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
    # Options are never positional.
    await AsyncOneCLI.sign_up("bot")  # pyright: ignore[reportCallIssue]  # ty: ignore[too-many-positional-arguments]
    # The agent agents.create answers is one too, that can also disconnect.
    connected: SandboxAgent = await AsyncOneCLI(key="k").agents.create(vault_id="v1")
    del connected
