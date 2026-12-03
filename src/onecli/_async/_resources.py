"""The owner part's resources: vaults, items, agents, approvals, keys, rules, activity."""

from __future__ import annotations

import builtins
from datetime import datetime
from typing import TYPE_CHECKING, Final, Literal, TypeVar, cast, overload

from onecli._agent_env import DEFAULT_AGENT_HOME, check_home
from onecli._async._connected_agent import AsyncConnectedAgent
from onecli._errors import OneCLIError
from onecli._js import js_prefix, js_trim
from onecli._lifetime import iso_datetime, resolve_expiry
from onecli._wire import NOT_GIVEN, NotGiven, decode, seg, to_wire
from onecli.types import (
    Activity,
    ActivityResult,
    Agent,
    AgentRuntime,
    ApprovalDecided,
    ApprovalDecision,
    ApprovalList,
    ConnectToken,
    CreatedAgent,
    CreatedConnectToken,
    CreatedOneUseConnectToken,
    InjectionConfig,
    Item,
    ItemDetails,
    ItemPermissions,
    ItemVersion,
    ItemVersionRestored,
    KeptAgent,
    Key,
    LlmProvider,
    OneUseConnectToken,
    OrgRule,
    OrgRuleAction,
    OrgRuleCondition,
    OrgRuleIdentityInput,
    OrgRuleTargetInput,
    Page,
    PermissionLevel,
    RateLimitWindow,
    ToolPermissionWrite,
    Usage,
    UsageDays,
    Vault,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping, Sequence

    from onecli._async._http import AsyncHttp
    from onecli._async._io import PageLoader

__all__ = [
    "AsyncActivities",
    "AsyncAgents",
    "AsyncApprovals",
    "AsyncConnectTokens",
    "AsyncItems",
    "AsyncKeys",
    "AsyncOneUseConnectTokens",
    "AsyncOrgRules",
    "AsyncVaults",
    "async_create_agent",
    "async_paginate",
]

_T = TypeVar("_T")

# The longest text the server's vault search takes.
_MAX_SEARCH: Final = 100


def _has_key(value: object, key: str) -> bool:
    """JavaScript's ``key in value`` for a parsed JSON answer."""
    return isinstance(value, dict) and key in cast("dict[str, object]", value)


def _data_of(answer: object) -> object:
    """The ``data`` of an answer that lists everything at once."""
    return cast("dict[str, object]", answer).get("data") if isinstance(answer, dict) else None


def _moment(value: datetime | str | None, name: str) -> str | None:
    """A moment for a query or a body: a string as it is, an aware datetime as ISO 8601."""
    if isinstance(value, datetime):
        return iso_datetime(value, name)
    return value


def _if_match(version: int | None) -> dict[str, str] | None:
    return None if version is None else {"If-Match": f'"{version}"'}


def _body(**fields: object) -> dict[str, object]:
    """A JSON body of the fields that were given. NOT_GIVEN and None are left out."""
    return {k: v for k, v in fields.items() if v is not None and not isinstance(v, NotGiven)}


async def async_paginate(load: PageLoader[Page[_T]]) -> AsyncIterator[_T]:
    """Walk every page of a cursor list."""
    cursor: str | None = None
    seen: set[str] = set()
    while True:
        page = await load(cursor)
        for row in page.data:
            yield row
        if not page.next_cursor:
            return
        if page.next_cursor in seen:
            msg = "The server returned the same page cursor twice."
            raise OneCLIError(msg)
        seen.add(page.next_cursor)
        cursor = page.next_cursor


async def _vault_by_name(
    http: AsyncHttp, name: object, *, timeout: float | None, max_retries: int | None
) -> Vault:
    """The one vault with exactly this name.

    The server's search finds every vault whose name holds the text, so the
    exact ones are picked out here. Names are not unique: more than one match
    is an error that lists the ids.
    """
    wanted = js_trim(name) if isinstance(name, str) else ""
    if wanted == "":
        msg = "A vault name is required."
        raise OneCLIError(msg)

    async def load(cursor: str | None) -> Page[Vault]:
        # The server counts the search's length in UTF-16 units, as JavaScript does.
        query = {"q": js_trim(js_prefix(wanted, _MAX_SEARCH)), "limit": 100, "cursor": cursor}
        data = await http.json(
            "GET", "/v2/vaults", query=query, timeout=timeout, max_retries=max_retries
        )
        return decode(Page[Vault], data)

    matches = [vault async for vault in async_paginate(load) if vault.name == wanted]
    if not matches:
        msg = f'No vault is named "{wanted}". The name must match exactly, capital letters too.'
        raise OneCLIError(msg)
    if len(matches) > 1:
        ids = ", ".join(vault.id for vault in matches)
        msg = f'{len(matches)} vaults are named "{wanted}": {ids}. Use a vault\'s id instead.'
        raise OneCLIError(msg)
    return matches[0]


async def async_create_agent(
    http: AsyncHttp,
    *,
    body: dict[str, object],
    expires_at: datetime | str | None,
    held_credential: str | None,
    replace: bool | None,
    timeout: float | None,
    max_retries: int | None,
) -> CreatedAgent | KeptAgent:
    """POST /v2/agents.

    With ``held_credential`` the server may answer 200 with the agent the place
    already holds (no credential) instead of making one.
    """
    sent = dict(body)
    moment = _moment(expires_at, "expires_at")
    if moment is not None:
        sent["expiresAt"] = moment
    if replace is not None:
        sent["replace"] = replace
    headers = {"OneCLI-Agent-Credential": held_credential} if held_credential else None
    data = await http.json(
        "POST", "/v2/agents", body=sent, headers=headers, timeout=timeout, max_retries=max_retries
    )
    if _has_key(data, "credential"):
        return decode(CreatedAgent, data)
    return decode(KeptAgent, data)


class AsyncConnectTokens:
    """A vault's connect token: the one command that connects agents from a sandbox."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def get(
        self, vault_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> ConnectToken:
        """Whether the vault's connect command works. Never the token itself."""
        data = await self._http.json(
            "GET",
            f"/v2/vaults/{seg(vault_id)}/connect-token",
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(ConnectToken, data)

    async def create(
        self, vault_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> CreatedConnectToken:
        """Make a new connect token (the old one stops).

        Agents already connected stay connected. The token is in the answer once.
        """
        data = await self._http.json(
            "POST",
            f"/v2/vaults/{seg(vault_id)}/connect-token",
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(CreatedConnectToken, data)

    async def disable(
        self, vault_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> None:
        """Turn the vault's connect command off. Connected agents stay connected."""
        await self._http.json(
            "DELETE",
            f"/v2/vaults/{seg(vault_id)}/connect-token",
            timeout=timeout,
            max_retries=max_retries,
        )


class AsyncOneUseConnectTokens:
    """A vault's one-use connect tokens: each connects one agent and then stops."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        vault_id: str,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[OneUseConnectToken]:
        """The one-use tokens of a vault that still work. Never a token itself."""
        data = await self._http.json(
            "GET",
            f"/v2/vaults/{seg(vault_id)}/connect-tokens",
            query={"limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[OneUseConnectToken], data)

    def iterate(
        self, vault_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AsyncIterator[OneUseConnectToken]:
        """Every one-use token of a vault that still works, page by page."""

        async def load(cursor: str | None) -> Page[OneUseConnectToken]:
            return await self.list(
                vault_id, cursor=cursor, timeout=timeout, max_retries=max_retries
            )

        return async_paginate(load)

    async def create(
        self,
        vault_id: str,
        *,
        name: str | None = None,
        provider: str | None = None,
        expires_in_minutes: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> CreatedOneUseConnectToken:
        """Make a connect token that connects one agent and then stops.

        It also stops by itself after ``expires_in_minutes`` (server default
        15). The token is in the answer once: pass it to the place the agent
        runs in and do not log it. The vault's standing connect token is not
        changed. ``name`` and ``provider`` win over what the connecting place
        sends.

        This call sends no Idempotency-Key: the server refuses one here.
        """
        body = _body(name=name, provider=provider, expiresInMinutes=expires_in_minutes)
        data = await self._http.json(
            "POST",
            f"/v2/vaults/{seg(vault_id)}/connect-tokens",
            body=body,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(CreatedOneUseConnectToken, data)

    async def revoke(
        self,
        vault_id: str,
        token_id: str,
        *,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        """Turn a one-use connect token off before it is used."""
        await self._http.json(
            "DELETE",
            f"/v2/vaults/{seg(vault_id)}/connect-tokens/{seg(token_id)}",
            timeout=timeout,
            max_retries=max_retries,
        )


class AsyncVaults:
    """Vaults: each holds items, and the agents connected to it use them."""

    connect_token: AsyncConnectTokens
    """The vault's standing connect token."""
    connect_tokens: AsyncOneUseConnectTokens
    """The vault's one-use connect tokens."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http
        self.connect_token = AsyncConnectTokens(http)
        self.connect_tokens = AsyncOneUseConnectTokens(http)

    async def list(
        self,
        *,
        q: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[Vault]:
        """One page of the vaults you can use. ``q`` finds vaults by name."""
        data = await self._http.json(
            "GET",
            "/v2/vaults",
            query={"q": q, "limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[Vault], data)

    def iterate(
        self,
        *,
        q: str | None = None,
        limit: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncIterator[Vault]:
        """Every vault you can use, page by page. ``limit`` is the size of each page."""

        async def load(cursor: str | None) -> Page[Vault]:
            return await self.list(
                q=q, limit=limit, cursor=cursor, timeout=timeout, max_retries=max_retries
            )

        return async_paginate(load)

    async def get(
        self, vault_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> Vault:
        """One vault."""
        data = await self._http.json(
            "GET", f"/v2/vaults/{seg(vault_id)}", timeout=timeout, max_retries=max_retries
        )
        return decode(Vault, data)

    async def get_by_name(
        self, name: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> Vault:
        """The vault with exactly this name.

        Raises when no vault has it, and when more than one has it (names are
        not unique, ids are).
        """
        return await _vault_by_name(self._http, name, timeout=timeout, max_retries=max_retries)

    async def create(
        self,
        *,
        name: str,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Vault:
        """Make a vault.

        The SDK sends an Idempotency-Key of its own, the same one on every try,
        so the call is safe to try again. Give ``idempotency_key`` only to make
        two separate calls count as one: the same key gives the first answer
        for 24 hours.
        """
        data = await self._http.json(
            "POST",
            "/v2/vaults",
            body={"name": name},
            keyed=True,
            idempotency_key=idempotency_key,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Vault, data)

    async def rename(
        self,
        vault_id: str,
        *,
        name: str,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Vault:
        """Give a vault a new name."""
        data = await self._http.json(
            "PATCH",
            f"/v2/vaults/{seg(vault_id)}",
            body={"name": name},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Vault, data)

    async def delete(
        self, vault_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> None:
        """Delete a vault with its items. Every agent on it is disconnected."""
        await self._http.json(
            "DELETE", f"/v2/vaults/{seg(vault_id)}", timeout=timeout, max_retries=max_retries
        )


class AsyncItems:
    """Items: the API keys, LLM keys and apps in a vault. No answer ever holds a value."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        vault_id: str,
        *,
        deleted: bool | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[Item]:
        """One page of a vault's items.

        ``deleted=True`` lists deleted items (restorable for 30 days) instead of
        live ones.
        """
        data = await self._http.json(
            "GET",
            f"/v2/vaults/{seg(vault_id)}/items",
            query={"deleted": deleted, "limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[Item], data)

    def iterate(
        self,
        vault_id: str,
        *,
        deleted: bool | None = None,
        limit: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncIterator[Item]:
        """Every item of a vault, page by page."""

        async def load(cursor: str | None) -> Page[Item]:
            return await self.list(
                vault_id,
                deleted=deleted,
                limit=limit,
                cursor=cursor,
                timeout=timeout,
                max_retries=max_retries,
            )

        return async_paginate(load)

    @overload
    async def create(
        self,
        vault_id: str,
        *,
        kind: Literal["api_key"],
        name: str,
        value: str,
        host_pattern: str,
        path_pattern: str | None = None,
        injection_config: InjectionConfig | Mapping[str, object] | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Item: ...

    @overload
    async def create(
        self,
        vault_id: str,
        *,
        kind: Literal["llm_key"],
        provider: LlmProvider,
        value: str,
        name: str | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Item: ...

    async def create(
        self,
        vault_id: str,
        *,
        kind: Literal["api_key", "llm_key"],
        value: str,
        name: str | None = None,
        host_pattern: str | None = None,
        path_pattern: str | None = None,
        injection_config: InjectionConfig | Mapping[str, object] | None = None,
        provider: LlmProvider | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Item:
        """Add an API key or an LLM key to a vault. Apps are connected in their own flow.

        An API key needs ``name``, ``value`` and ``host_pattern``; an LLM key
        needs ``provider`` and ``value``. ``injection_config`` takes a model or
        a mapping with Python or API names. Safe to try again: the SDK sends an
        Idempotency-Key (see ``vaults.create``).
        """
        body = _body(
            kind=kind,
            name=name,
            value=value,
            hostPattern=host_pattern,
            pathPattern=path_pattern,
            injectionConfig=None
            if injection_config is None
            else to_wire(injection_config, InjectionConfig),
            provider=provider,
        )
        data = await self._http.json(
            "POST",
            f"/v2/vaults/{seg(vault_id)}/items",
            body=body,
            keyed=True,
            idempotency_key=idempotency_key,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Item, data)

    async def get(
        self, item_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> ItemDetails:
        """One item, with what the vault's agents may do with it."""
        data = await self._http.json(
            "GET", f"/v2/items/{seg(item_id)}", timeout=timeout, max_retries=max_retries
        )
        return decode(ItemDetails, data)

    async def update(
        self,
        item_id: str,
        *,
        name: str | None = None,
        vault_id: str | None = None,
        allow_plain_http: bool | None = None,
        enabled: bool | None = None,
        if_match: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Item:
        """Exactly one change: rename, move to another vault, plain http, or on/off.

        ``if_match`` is the item's ``version`` as you read it: a newer one on
        the server answers 409.
        """
        body = _body(name=name, vaultId=vault_id, allowPlainHttp=allow_plain_http, enabled=enabled)
        data = await self._http.json(
            "PATCH",
            f"/v2/items/{seg(item_id)}",
            body=body,
            headers=_if_match(if_match),
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Item, data)

    async def set_value(
        self,
        item_id: str,
        value: str,
        *,
        if_match: int,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> ItemDetails:
        """Give a key a new value. ``if_match`` is required: the version you read."""
        data = await self._http.json(
            "PUT",
            f"/v2/items/{seg(item_id)}/value",
            body={"value": value},
            headers=_if_match(if_match),
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(ItemDetails, data)

    async def delete(
        self,
        item_id: str,
        *,
        destroy: bool = False,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        """Delete an item (restorable for 30 days).

        With ``destroy=True``, destroy an item that is already deleted, for good.
        """
        await self._http.json(
            "DELETE",
            f"/v2/items/{seg(item_id)}",
            query={"destroy": "true" if destroy else None},
            timeout=timeout,
            max_retries=max_retries,
        )

    async def restore(
        self,
        item_id: str,
        *,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Item:
        """Bring a deleted item back."""
        data = await self._http.json(
            "POST",
            f"/v2/items/{seg(item_id)}/restore",
            keyed=True,
            idempotency_key=idempotency_key,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Item, data)

    async def versions(
        self, item_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> builtins.list[ItemVersion]:
        """The earlier values of a key, newest first. Never a value itself."""
        data = await self._http.json(
            "GET", f"/v2/items/{seg(item_id)}/versions", timeout=timeout, max_retries=max_retries
        )
        return decode(builtins.list[ItemVersion], _data_of(data))

    async def restore_version(
        self,
        item_id: str,
        version: int,
        *,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> ItemVersionRestored:
        """Make an earlier value of a key its current one again."""
        data = await self._http.json(
            "POST",
            f"/v2/items/{seg(item_id)}/versions/{seg(str(version))}/restore",
            keyed=True,
            idempotency_key=idempotency_key,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(ItemVersionRestored, data)

    async def get_permissions(
        self, item_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> ItemPermissions:
        """What every agent on the item's vault may do with it."""
        data = await self._http.json(
            "GET", f"/v2/items/{seg(item_id)}/permissions", timeout=timeout, max_retries=max_retries
        )
        return decode(ItemPermissions, data)

    async def set_permissions(
        self,
        item_id: str,
        *,
        item: PermissionLevel | None,
        tools: Sequence[ToolPermissionWrite | Mapping[str, object]] | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> ItemPermissions:
        """Set what every agent on the item's vault may do with it.

        ``item`` is the level for the whole item (None: not set); ``tools`` sets
        one level per tool of an app (server default: none).
        """
        body: dict[str, object] = {"item": item}
        if tools is not None:
            body["tools"] = to_wire(list(tools), ToolPermissionWrite)
        data = await self._http.json(
            "PUT",
            f"/v2/items/{seg(item_id)}/permissions",
            body=body,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(ItemPermissions, data)


class AsyncAgents:
    """The agents connected to your vaults."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        *,
        vault: str | None = None,
        q: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[Agent]:
        """One page of agents. ``vault``: only agents on this vault. ``q``: find by name."""
        data = await self._http.json(
            "GET",
            "/v2/agents",
            query={"vault": vault, "q": q, "limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[Agent], data)

    def iterate(
        self,
        *,
        vault: str | None = None,
        q: str | None = None,
        limit: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncIterator[Agent]:
        """Every agent, page by page."""

        async def load(cursor: str | None) -> Page[Agent]:
            return await self.list(
                vault=vault,
                q=q,
                limit=limit,
                cursor=cursor,
                timeout=timeout,
                max_retries=max_retries,
            )

        return async_paginate(load)

    async def get(
        self, agent_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> Agent:
        """One agent."""
        data = await self._http.json(
            "GET", f"/v2/agents/{seg(agent_id)}", timeout=timeout, max_retries=max_retries
        )
        return decode(Agent, data)

    @overload
    async def create(
        self,
        *,
        vault_id: str,
        vault_name: None = None,
        name: str | None = None,
        runtime: AgentRuntime | None = None,
        host: str | None = None,
        provider: str | None = None,
        kind: str | None = None,
        ttl_seconds: int | None = None,
        expires_at: datetime | str | None = None,
        no_expiry: bool = False,
        home: str | None = None,
        held_credential: None = None,
        replace: None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncConnectedAgent: ...

    @overload
    async def create(
        self,
        *,
        vault_name: str,
        vault_id: None = None,
        name: str | None = None,
        runtime: AgentRuntime | None = None,
        host: str | None = None,
        provider: str | None = None,
        kind: str | None = None,
        ttl_seconds: int | None = None,
        expires_at: datetime | str | None = None,
        no_expiry: bool = False,
        home: str | None = None,
        held_credential: None = None,
        replace: None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncConnectedAgent: ...

    @overload
    async def create(
        self,
        *,
        vault_id: str,
        vault_name: None = None,
        name: str | None = None,
        runtime: AgentRuntime | None = None,
        host: str | None = None,
        provider: str | None = None,
        kind: str | None = None,
        ttl_seconds: int | None = None,
        expires_at: datetime | str | None = None,
        no_expiry: bool = False,
        home: str | None = None,
        held_credential: str,
        replace: bool | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncConnectedAgent | KeptAgent: ...

    @overload
    async def create(
        self,
        *,
        vault_name: str,
        vault_id: None = None,
        name: str | None = None,
        runtime: AgentRuntime | None = None,
        host: str | None = None,
        provider: str | None = None,
        kind: str | None = None,
        ttl_seconds: int | None = None,
        expires_at: datetime | str | None = None,
        no_expiry: bool = False,
        home: str | None = None,
        held_credential: str,
        replace: bool | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncConnectedAgent | KeptAgent: ...

    async def create(
        self,
        *,
        vault_id: str | None = None,
        vault_name: str | None = None,
        name: str | None = None,
        runtime: AgentRuntime | None = None,
        host: str | None = None,
        provider: str | None = None,
        kind: str | None = None,
        ttl_seconds: int | None = None,
        expires_at: datetime | str | None = None,
        no_expiry: bool = False,
        home: str | None = None,
        held_credential: str | None = None,
        replace: bool | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncConnectedAgent | KeptAgent:
        """Connect a new agent to a vault, for a sandbox your script starts.

        The answer has everything the sandbox needs: pass ``agent.env`` when you
        create the sandbox, allow ``agent.allow_hosts`` if you lock its network,
        run ``agent.setup_command`` in it once, and call ``agent.disconnect()``
        when the work is done (or hold the agent with ``async with``).

        Give the vault by ``vault_id`` or by its exact ``vault_name``. ``name``,
        ``runtime``, ``host``, ``provider`` and ``kind`` describe the agent; none
        of them decides what it may do: its vault does. The agent stops by
        itself after one hour unless you give ``ttl_seconds`` (300 to 7776000)
        or ``expires_at``. It lives until it is disconnected only with
        ``no_expiry=True``. ``home`` is the folder in the sandbox for the
        certificate files (default ``/tmp/onecli``).

        This call is never sent twice by itself: a second send could make a
        second agent. With ``held_credential`` the server may answer the agent
        the place already holds, which comes with no credential; ``replace``
        then moves it from another vault.
        """
        by_id = isinstance(vault_id, str) and vault_id != ""
        by_name = isinstance(vault_name, str) and vault_name != ""
        if by_id == by_name:
            msg = "agents.create needs a vault_id or a vault_name, and not both."
            raise OneCLIError(msg)
        # Everything that can be refused here is refused before anything is made.
        sandbox_home = check_home(DEFAULT_AGENT_HOME if home is None else home)
        expiry = resolve_expiry(ttl_seconds=ttl_seconds, expires_at=expires_at, no_expiry=no_expiry)

        if vault_id is not None and by_id:
            vault = vault_id
        else:
            found = await _vault_by_name(
                self._http, vault_name, timeout=timeout, max_retries=max_retries
            )
            vault = found.id
        labels = _body(name=name, runtime=runtime, host=host, provider=provider, kind=kind)
        answer = await async_create_agent(
            self._http,
            body={**labels, "vaultId": vault},
            expires_at=expiry,
            held_credential=held_credential,
            replace=replace,
            timeout=timeout,
            max_retries=max_retries,
        )
        if isinstance(answer, KeptAgent):
            return answer
        return AsyncConnectedAgent(
            answer,
            api_url=self._http.base_url,
            home=sandbox_home,
            disconnect=self.disconnect,
        )

    async def rename(
        self,
        agent_id: str,
        *,
        name: str,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Agent:
        """Give an agent a new name, 1 to 64 characters."""
        data = await self._http.json(
            "PATCH",
            f"/v2/agents/{seg(agent_id)}",
            body={"name": name},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Agent, data)

    async def disconnect(
        self, agent_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> None:
        """Disconnect an agent. Its credential stops working within 60 seconds at most."""
        await self._http.json(
            "DELETE", f"/v2/agents/{seg(agent_id)}", timeout=timeout, max_retries=max_retries
        )


class AsyncKeys:
    """Your own managing keys. A key cannot make a key: make one in the dashboard."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[Key]:
        """One page of your keys. Never the key itself."""
        data = await self._http.json(
            "GET",
            "/v2/keys",
            query={"limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[Key], data)

    def iterate(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AsyncIterator[Key]:
        """Every one of your keys, page by page."""

        async def load(cursor: str | None) -> Page[Key]:
            return await self.list(cursor=cursor, timeout=timeout, max_retries=max_retries)

        return async_paginate(load)

    async def get(
        self, key_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> Key:
        """One of your keys."""
        data = await self._http.json(
            "GET", f"/v2/keys/{seg(key_id)}", timeout=timeout, max_retries=max_retries
        )
        return decode(Key, data)

    async def revoke(
        self, key_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> None:
        """Turn one of your keys off for good. It stops at once."""
        await self._http.json(
            "DELETE", f"/v2/keys/{seg(key_id)}", timeout=timeout, max_retries=max_retries
        )


# The lists of a rule, and the shape each entry is read into.
_RULE_LISTS: Final[dict[str, object]] = {
    "targets": OrgRuleTargetInput,
    "conditions": OrgRuleCondition,
    "identities": OrgRuleIdentityInput,
}
# The fields a rule update takes null for: null clears them.
_RULE_CLEARABLE: Final = frozenset({"conditions", "description", "rateLimit", "rateLimitWindow"})


def _rule_body(fields: Mapping[str, object], *, clearable: frozenset[str]) -> dict[str, object]:
    """The JSON body of a rule.

    NOT_GIVEN is left out, and so is None, except for a field in ``clearable``,
    where it is sent as null.
    """
    body: dict[str, object] = {}
    for key, value in fields.items():
        if isinstance(value, NotGiven) or (value is None and key not in clearable):
            continue
        shape = _RULE_LISTS.get(key)
        if shape is not None and value is not None:
            body[key] = to_wire(list(cast("Sequence[object]", value)), shape)
        else:
            body[key] = value
    return body


class AsyncOrgRules:
    """Rules that hold for every vault of the organization."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> builtins.list[OrgRule]:
        """Every rule, in priority order."""
        data = await self._http.json(
            "GET", "/v2/org/rules", timeout=timeout, max_retries=max_retries
        )
        return decode(builtins.list[OrgRule], _data_of(data))

    async def get(
        self, rule_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> OrgRule:
        """One rule."""
        data = await self._http.json(
            "GET", f"/v2/org/rules/{seg(rule_id)}", timeout=timeout, max_retries=max_retries
        )
        return decode(OrgRule, data)

    async def create(
        self,
        *,
        name: str,
        action: OrgRuleAction,
        targets: Sequence[OrgRuleTargetInput | Mapping[str, object]] | None = None,
        conditions: Sequence[OrgRuleCondition | Mapping[str, object]] | None = None,
        description: str | None = None,
        enabled: bool | None = None,
        identities: Sequence[OrgRuleIdentityInput | Mapping[str, object]] | None = None,
        rate_limit: int | None = None,
        rate_limit_window: RateLimitWindow | None = None,
        require_approval: bool | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> OrgRule:
        """Make a rule. A rule needs at least one target.

        ``targets``, ``conditions`` and ``identities`` take models or mappings
        with Python or API names. Left out or empty ``identities``: every vault.
        """
        fields = {
            "name": name,
            "action": action,
            "targets": targets,
            "conditions": conditions,
            "description": description,
            "enabled": enabled,
            "identities": identities,
            "rateLimit": rate_limit,
            "rateLimitWindow": rate_limit_window,
            "requireApproval": require_approval,
        }
        body = _rule_body(fields, clearable=frozenset())
        data = await self._http.json(
            "POST",
            "/v2/org/rules",
            body=body,
            keyed=True,
            idempotency_key=idempotency_key,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(OrgRule, data)

    async def update(
        self,
        rule_id: str,
        *,
        name: str | None = None,
        action: OrgRuleAction | None = None,
        targets: Sequence[OrgRuleTargetInput | Mapping[str, object]] | None = None,
        conditions: Sequence[OrgRuleCondition | Mapping[str, object]] | NotGiven | None = NOT_GIVEN,
        description: str | NotGiven | None = NOT_GIVEN,
        enabled: bool | None = None,
        identities: Sequence[OrgRuleIdentityInput | Mapping[str, object]] | None = None,
        rate_limit: int | NotGiven | None = NOT_GIVEN,
        rate_limit_window: RateLimitWindow | NotGiven | None = NOT_GIVEN,
        require_approval: bool | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> OrgRule:
        """Change a rule. Only the fields you give are sent.

        ``conditions``, ``description``, ``rate_limit`` and
        ``rate_limit_window`` take None to clear them: leave them out (their
        default, ``NOT_GIVEN``) to keep them as they are.
        """
        fields = {
            "name": name,
            "action": action,
            "targets": targets,
            "conditions": conditions,
            "description": description,
            "enabled": enabled,
            "identities": identities,
            "rateLimit": rate_limit,
            "rateLimitWindow": rate_limit_window,
            "requireApproval": require_approval,
        }
        body = _rule_body(fields, clearable=_RULE_CLEARABLE)
        data = await self._http.json(
            "PATCH",
            f"/v2/org/rules/{seg(rule_id)}",
            body=body,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(OrgRule, data)

    async def delete(
        self, rule_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> None:
        """Delete a rule."""
        await self._http.json(
            "DELETE", f"/v2/org/rules/{seg(rule_id)}", timeout=timeout, max_retries=max_retries
        )


class AsyncActivities:
    """The gateway requests agents made, and their counts."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        *,
        vault: str | None = None,
        agent: str | None = None,
        result: ActivityResult | None = None,
        from_: datetime | str | None = None,
        to: datetime | str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[Activity]:
        """One page of requests, newest first.

        ``from_`` and ``to`` bound them (at or after, at or before): an aware
        datetime or an ISO 8601 string.
        """
        query = {
            "vault": vault,
            "agent": agent,
            "result": result,
            "from": _moment(from_, "from_"),
            "to": _moment(to, "to"),
            "limit": limit,
            "cursor": cursor,
        }
        data = await self._http.json(
            "GET", "/v2/activity", query=query, timeout=timeout, max_retries=max_retries
        )
        return decode(Page[Activity], data)

    def iterate(
        self,
        *,
        vault: str | None = None,
        agent: str | None = None,
        result: ActivityResult | None = None,
        from_: datetime | str | None = None,
        to: datetime | str | None = None,
        limit: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncIterator[Activity]:
        """Every request that fits the filters, page by page."""

        async def load(cursor: str | None) -> Page[Activity]:
            return await self.list(
                vault=vault,
                agent=agent,
                result=result,
                from_=from_,
                to=to,
                limit=limit,
                cursor=cursor,
                timeout=timeout,
                max_retries=max_retries,
            )

        return async_paginate(load)

    async def usage(
        self,
        *,
        days: UsageDays | None = None,
        vault: str | None = None,
        agent: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Usage:
        """Request counts over 4 or 30 days, today included (server default 30)."""
        data = await self._http.json(
            "GET",
            "/v2/usage",
            query={"days": days, "vault": vault, "agent": agent},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Usage, data)


class AsyncApprovals:
    """Requests waiting for a person to approve them."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        *,
        vault: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> ApprovalList:
        """The requests waiting for a person, on every vault you can use or on one."""
        data = await self._http.json(
            "GET", "/v2/approvals", query={"vault": vault}, timeout=timeout, max_retries=max_retries
        )
        # The answer's nextCursor is always null here: only data and truncated are kept.
        fields = cast("dict[str, object]", data) if isinstance(data, dict) else {}
        return decode(ApprovalList, {k: fields[k] for k in ("data", "truncated") if k in fields})

    async def decide(
        self,
        approval_id: str,
        *,
        vault: str,
        decision: ApprovalDecision,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> ApprovalDecided:
        """Answer one waiting request. ``vault`` is the request's ``vault_id``."""
        data = await self._http.json(
            "PATCH",
            f"/v2/approvals/{seg(approval_id)}",
            body={"vault": vault, "decision": decision},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(ApprovalDecided, data)
