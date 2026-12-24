"""The resources of the owner part and of the identity part.

Vaults, services, agent sessions, approvals, keys, machines and their
auth keys, rules and activity. The identity part has the reads of
vaults and services, and agent sessions.
"""

from __future__ import annotations

import builtins
import functools
from collections.abc import Iterable
from datetime import datetime
from typing import TYPE_CHECKING, Final, Generic, Literal, TypeVar, cast, overload

from onecli._async._agent_session import AsyncAgentSession
from onecli._auth_key import CreatedAuthKey
from onecli._errors import OneCLIApiError, OneCLIError
from onecli._js import js_prefix, js_trim
from onecli._keys import key_kind
from onecli._lifetime import iso_datetime, lifetime_fields
from onecli._session_env import DEFAULT_HOME, check_home
from onecli._wire import NOT_GIVEN, HiddenBody, NotGiven, Secret, decode, seg, to_wire
from onecli.types import (
    Activity,
    ActivityResult,
    AgentSessionDetails,
    AgentSessionSummary,
    ApprovalDecided,
    ApprovalDecision,
    ApprovalList,
    AuthKey,
    InjectionConfig,
    Key,
    KeySourceWrite,
    LlmProvider,
    Machine,
    NewAuthKey,
    OrgMcpApp,
    OrgMcpAppChange,
    OrgMcpAppId,
    OrgRule,
    OrgRuleAction,
    OrgRuleCondition,
    OrgRuleIdentityInput,
    OrgRuleTargetInput,
    Page,
    PermissionLevel,
    RateLimitWindow,
    Service,
    ServiceDetails,
    ServicePermissions,
    ServiceVersion,
    ServiceVersionRestored,
    Source,
    SourceCheck,
    SourceDetails,
    SourceEntry,
    StartedAgentSession,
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
    "AsyncAgentSessions",
    "AsyncApprovals",
    "AsyncAuthKeys",
    "AsyncKeys",
    "AsyncMachines",
    "AsyncOrgMcpApps",
    "AsyncOrgRules",
    "AsyncServiceReads",
    "AsyncServices",
    "AsyncSources",
    "AsyncVaultReads",
    "AsyncVaults",
    "async_paginate",
]

_T = TypeVar("_T")
if TYPE_CHECKING:
    # A default for the type in the brackets needs Python 3.13 at run time.
    # A checker reads it from here at every version, so the bare name
    # AsyncAgentSessions keeps its meaning. Nothing is imported when the code runs.
    from typing_extensions import TypeVar as _DefaultedTypeVar

    _VaultOptionalT = _DefaultedTypeVar("_VaultOptionalT", bound=bool, default=Literal[False])
else:
    _VaultOptionalT = TypeVar("_VaultOptionalT", bound=bool)

# The longest text the server's vault search takes.
_MAX_SEARCH: Final = 100
_NOT_FOUND: Final = 404
# A start is never sent again, so a lost answer may leave a session nobody holds.
_START_LOST: Final = (
    "The call may have run: a session may have started. Find it with "
    'agent_sessions.list(q=name, status="live") and end it with agent_sessions.end(id).'
)
# The owner part's rule for the vault of a start.
_NEEDS_ONE_VAULT: Final = "agent_sessions.create needs a vault_id or a vault_name, and not both."
# A key's value is kept here or read from a secret manager, never both.
_NEEDS_ONE_VALUE: Final = "{call} needs a value or a source, and not both."
# The identity part's rule for a vault that was given and names nothing.
_EMPTY_VAULT: Final = (
    "agent_sessions.create: a vault_id or a vault_name that is given must be text "
    "that is not empty. Leave both out to start on the machine's own vault."
)
# For a new auth key whose answer never came: the key may exist with nobody holding it.
_AUTH_KEY_LOST: Final = (
    "The call may have run: an auth key may have been made. List the machine's "
    "auth keys with auth_keys.list(machine_id) and revoke the one with your name "
    "with auth_keys.revoke(machine_id, key_id)."
)


def _data_of(answer: object) -> object:
    """The ``data`` of an answer that lists everything at once."""
    return cast("dict[str, object]", answer).get("data") if isinstance(answer, dict) else None


def _moment(value: datetime | str | None, name: str) -> str | None:
    """A moment for a query or a body: a string as it is, an aware datetime as ISO 8601."""
    if isinstance(value, datetime):
        return iso_datetime(value, name)
    return value


def _destroys(name: str, option: str, value: object) -> dict[str, str | None]:
    """The query of an option that destroys something: sent only for ``True``.

    A value that is not a bool is refused: a caller with no type checker who
    passes the text "false" must not get what ``True`` does. ``name`` is the
    query's, ``option`` the caller's word for it.
    """
    if not isinstance(value, bool):
        msg = f"{option} must be True or False."
        raise OneCLIError(msg)
    return {name: "true" if value else None}


def _holds_auth_key(answer: object) -> bool:
    """Whether an answer of ``auth_keys.create`` holds the auth key it was made to show.

    It never raises, so its frame is in no traceback.
    """
    return key_kind(getattr(answer, "key", "")) == "auth_key"


def _services(services: object) -> object:
    """``services`` for a body: ``"all"`` as it is, ids as a list, anything else left out."""
    if isinstance(services, str):
        return services
    if isinstance(services, Iterable):
        return builtins.list(cast("Iterable[object]", services))
    return None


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


class AsyncVaultReads:
    """What anyone who reaches a vault may read of it. An identity may call these."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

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

    async def sources(
        self,
        vault_id: str,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[Source]:
        """One page of the secret managers connected to a vault.

        Never a token or a pairing code. ``capabilities`` says how an item is
        found in each (``sources.entries``), and ``used_by`` how many keys of
        the vault read their value from it.
        """
        data = await self._http.json(
            "GET",
            f"/v2/vaults/{seg(vault_id)}/sources",
            query={"limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[Source], data)

    def iterate_sources(
        self, vault_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AsyncIterator[Source]:
        """Every secret manager connected to a vault, page by page."""

        async def load(cursor: str | None) -> Page[Source]:
            return await self.sources(
                vault_id, cursor=cursor, timeout=timeout, max_retries=max_retries
            )

        return async_paginate(load)


class AsyncVaults(AsyncVaultReads):
    """Vaults: each holds services, and an agent session uses the ones it was given."""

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
        """Delete a vault with its services. Every agent session on it ends."""
        await self._http.json(
            "DELETE", f"/v2/vaults/{seg(vault_id)}", timeout=timeout, max_retries=max_retries
        )

    @overload
    async def connect_source(
        self,
        vault_id: str,
        *,
        provider: Literal["onepassword"],
        service_account_token: str,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Source: ...

    @overload
    async def connect_source(
        self,
        vault_id: str,
        *,
        provider: Literal["bitwarden"],
        pairing_code: str,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Source: ...

    async def connect_source(
        self,
        vault_id: str,
        *,
        provider: Literal["onepassword", "bitwarden"],
        service_account_token: str | None = None,
        pairing_code: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Source:
        """Connect a secret manager to a vault, so its keys can read items from it.

        1Password takes a ``service_account_token``, Bitwarden the
        ``pairing_code`` that ``aac listen --psk`` prints. A vault has one
        connection of each provider: connecting again replaces it. Needs
        vault manage. No answer ever holds the token or the code. It is not
        tried again after it may have run: the server refuses an
        Idempotency-Key here.
        """
        # As in services.create: the secret is held where no repr shows it,
        # and its plain names are dropped before anything can raise.
        given = service_account_token if provider == "onepassword" else pairing_code
        other = (pairing_code if provider == "onepassword" else service_account_token) is not None
        held = Secret("" if given is None else given)
        del service_account_token, pairing_code, given
        if not held or other:
            needed = "service_account_token" if provider == "onepassword" else "pairing_code"
            msg = f'vaults.connect_source with provider "{provider}" takes {needed} alone.'
            raise OneCLIError(msg)
        field = "serviceAccountToken" if provider == "onepassword" else "pairingCode"
        data = await self._http.json(
            "POST",
            f"/v2/vaults/{seg(vault_id)}/sources",
            body=HiddenBody({"provider": provider, field: held.reveal()}),
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Source, data)


class AsyncServiceReads:
    """The list of a vault's services. An identity may call these."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        vault_id: str,
        *,
        deleted: bool | None = None,
        source: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[Service]:
        """One page of a vault's services.

        Never a value. Their ids are what ``agent_sessions.create`` takes.
        ``deleted=True`` lists deleted services (restorable for 30 days) instead of
        live ones. With ``deleted=True`` an identity gets 403. ``source`` lists
        only the keys that read their value from this secret manager, by its
        provider (``onepassword`` or ``bitwarden``). It is not taken together
        with ``deleted=True``.
        """
        data = await self._http.json(
            "GET",
            f"/v2/vaults/{seg(vault_id)}/services",
            query={"deleted": deleted, "source": source, "limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[Service], data)

    def iterate(
        self,
        vault_id: str,
        *,
        deleted: bool | None = None,
        source: str | None = None,
        limit: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncIterator[Service]:
        """Every service of a vault, page by page."""

        async def load(cursor: str | None) -> Page[Service]:
            return await self.list(
                vault_id,
                deleted=deleted,
                source=source,
                limit=limit,
                cursor=cursor,
                timeout=timeout,
                max_retries=max_retries,
            )

        return async_paginate(load)


class AsyncServices(AsyncServiceReads):
    """Services: the API keys, LLM keys and apps in a vault. No answer ever holds a value."""

    @overload
    async def create(
        self,
        vault_id: str,
        *,
        kind: Literal["api_key"],
        name: str,
        value: str,
        source: None = None,
        host_pattern: str,
        path_pattern: str | None = None,
        injection_config: InjectionConfig | Mapping[str, object] | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Service: ...

    @overload
    async def create(
        self,
        vault_id: str,
        *,
        kind: Literal["llm_key"],
        provider: LlmProvider,
        value: str,
        source: None = None,
        name: str | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Service: ...

    @overload
    async def create(
        self,
        vault_id: str,
        *,
        kind: Literal["api_key"],
        name: str,
        source: KeySourceWrite | Mapping[str, object],
        value: None = None,
        host_pattern: str,
        path_pattern: str | None = None,
        injection_config: InjectionConfig | Mapping[str, object] | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Service: ...

    @overload
    async def create(
        self,
        vault_id: str,
        *,
        kind: Literal["llm_key"],
        provider: LlmProvider,
        source: KeySourceWrite | Mapping[str, object],
        value: None = None,
        name: str | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Service: ...

    async def create(
        self,
        vault_id: str,
        *,
        kind: Literal["api_key", "llm_key"],
        value: str | None = None,
        source: KeySourceWrite | Mapping[str, object] | None = None,
        name: str | None = None,
        host_pattern: str | None = None,
        path_pattern: str | None = None,
        injection_config: InjectionConfig | Mapping[str, object] | None = None,
        provider: LlmProvider | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Service:
        """Add an API key or an LLM key to a vault. Apps are connected in their own flow.

        An API key needs ``name``, ``host_pattern`` and its value; an LLM key
        needs ``provider`` and its value. The value is exactly one of
        ``value`` (kept here, encrypted) or ``source``: an item the gateway
        reads from a secret manager connected to the vault, as a
        ``KeySourceWrite`` or a mapping (``provider``, ``ref``, and an optional
        ``label``). ``sources.entries`` lists the refs, and a key with a
        source needs vault manage. ``injection_config`` takes a model or a
        mapping with Python or API names. Safe to try again: the SDK sends an
        Idempotency-Key (see ``vaults.create``).
        """
        # The value is a secret of yours. It goes into a holder that no repr
        # shows and its plain name is dropped, before anything else that can
        # raise: a traceback can show a frame's values.
        held = None if value is None else Secret(value)
        del value
        if (held is None) == (source is None):
            raise OneCLIError(_NEEDS_ONE_VALUE.format(call="services.create"))
        config = None if injection_config is None else to_wire(injection_config, InjectionConfig)
        body = HiddenBody(
            _body(
                kind=kind,
                name=name,
                value=None if held is None else held.reveal(),
                source=None if source is None else to_wire(source, KeySourceWrite),
                hostPattern=host_pattern,
                pathPattern=path_pattern,
                injectionConfig=config,
                provider=provider,
            )
        )
        data = await self._http.json(
            "POST",
            f"/v2/vaults/{seg(vault_id)}/services",
            body=body,
            keyed=True,
            idempotency_key=idempotency_key,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Service, data)

    async def get(
        self, service_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> ServiceDetails:
        """One service, with what agents may do with it."""
        data = await self._http.json(
            "GET", f"/v2/services/{seg(service_id)}", timeout=timeout, max_retries=max_retries
        )
        return decode(ServiceDetails, data)

    async def update(
        self,
        service_id: str,
        *,
        name: str | None = None,
        vault_id: str | None = None,
        allow_plain_http: bool | None = None,
        enabled: bool | None = None,
        if_match: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Service:
        """Exactly one change: rename, move to another vault, plain http, or on/off.

        ``if_match`` is the service's ``version`` as you read it: a newer one on
        the server answers 409.
        """
        body = _body(name=name, vaultId=vault_id, allowPlainHttp=allow_plain_http, enabled=enabled)
        data = await self._http.json(
            "PATCH",
            f"/v2/services/{seg(service_id)}",
            body=body,
            headers=_if_match(if_match),
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Service, data)

    async def set_value(
        self,
        service_id: str,
        value: str | None = None,
        *,
        source: KeySourceWrite | Mapping[str, object] | None = None,
        if_match: int,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> ServiceDetails:
        """Give a key a new value: exactly one of ``value`` or ``source``.

        ``source`` points the key at an item in a secret manager connected
        to the vault (see ``create``), and needs vault manage. Either way it
        makes a new version. ``if_match`` is required: the version you read.
        """
        # As in `create`: the value is not kept under a plain name in this frame.
        held = None if value is None else Secret(value)
        del value
        if (held is None) == (source is None):
            raise OneCLIError(_NEEDS_ONE_VALUE.format(call="services.set_value"))
        body = HiddenBody(
            {"value": held.reveal()}
            if held is not None
            else {"source": to_wire(source, KeySourceWrite)}
        )
        data = await self._http.json(
            "PUT",
            f"/v2/services/{seg(service_id)}/value",
            body=body,
            headers=_if_match(if_match),
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(ServiceDetails, data)

    async def delete(
        self,
        service_id: str,
        *,
        destroy: bool = False,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        """Delete a service (restorable for 30 days).

        With ``destroy=True``, destroy a service that is already deleted, for good.
        """
        await self._http.json(
            "DELETE",
            f"/v2/services/{seg(service_id)}",
            query=_destroys("destroy", "destroy", destroy),
            timeout=timeout,
            max_retries=max_retries,
        )

    async def restore(
        self,
        service_id: str,
        *,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Service:
        """Bring a deleted service back."""
        data = await self._http.json(
            "POST",
            f"/v2/services/{seg(service_id)}/restore",
            keyed=True,
            idempotency_key=idempotency_key,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Service, data)

    async def versions(
        self, service_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> builtins.list[ServiceVersion]:
        """The earlier values of a key, newest first. Never a value itself."""
        data = await self._http.json(
            "GET",
            f"/v2/services/{seg(service_id)}/versions",
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(builtins.list[ServiceVersion], _data_of(data))

    async def restore_version(
        self,
        service_id: str,
        version: int,
        *,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> ServiceVersionRestored:
        """Make an earlier value of a key its current one again."""
        data = await self._http.json(
            "POST",
            f"/v2/services/{seg(service_id)}/versions/{seg(str(version))}/restore",
            keyed=True,
            idempotency_key=idempotency_key,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(ServiceVersionRestored, data)

    async def get_permissions(
        self, service_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> ServicePermissions:
        """What agents may do with the service."""
        data = await self._http.json(
            "GET",
            f"/v2/services/{seg(service_id)}/permissions",
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(ServicePermissions, data)

    async def set_permissions(
        self,
        service_id: str,
        *,
        service: PermissionLevel | None,
        tools: Sequence[ToolPermissionWrite | Mapping[str, object]] | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> ServicePermissions:
        """Set what agents may do with the service.

        ``service`` is the level for the whole service (None: not set); ``tools`` sets
        one level per tool of an app (server default: none).
        """
        body: dict[str, object] = {"service": service}
        if tools is not None:
            body["tools"] = to_wire(list(tools), ToolPermissionWrite)
        data = await self._http.json(
            "PUT",
            f"/v2/services/{seg(service_id)}/permissions",
            body=body,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(ServicePermissions, data)


class AsyncSources:
    """The secret managers connected to vaults, by the id ``vaults.sources`` gives.

    Each call needs vault manage, except ``get``, which needs vault use.
    ``vaults.connect_source`` connects one. No answer ever holds a value, a
    token or a pairing code.
    """

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def get(
        self, source_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> SourceDetails:
        """One source, with ``live``: whether it works now, and why not."""
        data = await self._http.json(
            "GET", f"/v2/sources/{seg(source_id)}", timeout=timeout, max_retries=max_retries
        )
        return decode(SourceDetails, data)

    async def disconnect(
        self, source_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> None:
        """Disconnect a secret manager from its vault."""
        await self._http.json(
            "DELETE", f"/v2/sources/{seg(source_id)}", timeout=timeout, max_retries=max_retries
        )

    async def entries(
        self,
        source_id: str,
        *,
        parent: str | None = None,
        search: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[SourceEntry]:
        """One page of what a secret manager holds: folders, items and their fields.

        ``parent`` is an entry's ``id`` from an earlier page: list what is
        under it (unset: the top). ``search`` keeps the names that contain it,
        any case, where the source's ``capabilities.browse`` is true. Where
        only ``capabilities.search`` is true it is required: the website to
        find items for. A field's ``ref`` is what a key's source takes. Never
        a value.
        """
        data = await self._http.json(
            "GET",
            f"/v2/sources/{seg(source_id)}/entries",
            query={"parent": parent, "search": search, "limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[SourceEntry], data)

    def iterate_entries(
        self,
        source_id: str,
        *,
        parent: str | None = None,
        search: str | None = None,
        limit: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncIterator[SourceEntry]:
        """Every entry at one level of a secret manager, page by page."""

        async def load(cursor: str | None) -> Page[SourceEntry]:
            return await self.entries(
                source_id,
                parent=parent,
                search=search,
                limit=limit,
                cursor=cursor,
                timeout=timeout,
                max_retries=max_retries,
            )

        return async_paginate(load)

    async def check(
        self,
        source_id: str,
        ref: str,
        *,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> SourceCheck:
        """Check that a ref names an item the gateway can read, without reading its value.

        Answers ``found=True``. Anything else raises ``OneCLIApiError``, with
        the reason in ``error.details[0].issue``: 422 ``not_found``,
        ``not_header_safe`` or ``invalid_ref``, 409 ``not_connected``, 503
        when the secret manager cannot be reached, 429 when it is busy.
        """
        data = await self._http.json(
            "POST",
            f"/v2/sources/{seg(source_id)}/checks",
            body={"ref": ref},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(SourceCheck, data)


class AsyncAgentSessions(Generic[_VaultOptionalT]):
    """Agent sessions: each is a token for chosen services of one vault, with an end date.

    Both the owner part and the identity part have it. The type in the
    brackets says whether ``create`` may name no vault: ``Literal[False]`` on
    the owner part, which is what the bare name means, and ``Literal[True]``
    on the identity part.
    """

    # The type in the brackets and the flag are one fact: a checker refuses
    # the one without the other.
    @overload
    def __init__(
        self: AsyncAgentSessions[Literal[False]],
        http: AsyncHttp,
        *,
        vault_optional: Literal[False] = False,
    ) -> None: ...

    @overload
    def __init__(
        self: AsyncAgentSessions[Literal[True]], http: AsyncHttp, *, vault_optional: Literal[True]
    ) -> None: ...

    def __init__(self, http: AsyncHttp, *, vault_optional: bool = False) -> None:
        self._http = http
        # The identity part: a machine has one vault, so a start may name none.
        self._vault_optional = vault_optional

    async def list(
        self,
        *,
        vault: str | None = None,
        q: str | None = None,
        service: str | None = None,
        status: Literal["live", "ended"] | None = None,
        identity: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[AgentSessionSummary]:
        """One page of the sessions on the vaults you can use, newest first.

        For an identity: only the sessions it started.
        ``vault``: only sessions on this vault. ``q``: only sessions whose
        name contains this, any case. ``service``: only sessions that were
        given this service, by its id (an id that names nothing you can see
        gives an empty list). ``status``: ``"live"`` for the ones that are not
        over (live or paused: read each row's ``status``, a paused one's
        token does not work now), or ``"ended"`` for the ones that are over
        (ended or expired). ``identity``: only the sessions this identity
        started, by its id (one you cannot reach answers 404). The filters
        work together. Each row has its ``services``, by name, and their
        ``service_count``.
        """
        data = await self._http.json(
            "GET",
            "/v2/agent-sessions",
            query={
                "vault": vault,
                "q": q,
                "service": service,
                "status": status,
                "identity": identity,
                "limit": limit,
                "cursor": cursor,
            },
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[AgentSessionSummary], data)

    def iterate(
        self,
        *,
        vault: str | None = None,
        q: str | None = None,
        service: str | None = None,
        status: Literal["live", "ended"] | None = None,
        identity: str | None = None,
        limit: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncIterator[AgentSessionSummary]:
        """Every session, page by page."""

        async def load(cursor: str | None) -> Page[AgentSessionSummary]:
            return await self.list(
                vault=vault,
                q=q,
                service=service,
                status=status,
                identity=identity,
                limit=limit,
                cursor=cursor,
                timeout=timeout,
                max_retries=max_retries,
            )

        return async_paginate(load)

    async def get(
        self, session_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AgentSessionDetails:
        """One session, with its services."""
        data = await self._http.json(
            "GET", f"/v2/agent-sessions/{seg(session_id)}", timeout=timeout, max_retries=max_retries
        )
        return decode(AgentSessionDetails, data)

    @overload
    async def create(
        self,
        *,
        vault_id: str,
        vault_name: None = None,
        services: Literal["all"] | Sequence[str],
        name: str | None = None,
        kind: str | None = None,
        provider: str | None = None,
        runtime: str | None = None,
        ttl_seconds: int | None = None,
        expires_at: datetime | str | None = None,
        no_expiry: bool = False,
        home: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncAgentSession: ...

    @overload
    async def create(
        self,
        *,
        vault_name: str,
        vault_id: None = None,
        services: Literal["all"] | Sequence[str],
        name: str | None = None,
        kind: str | None = None,
        provider: str | None = None,
        runtime: str | None = None,
        ttl_seconds: int | None = None,
        expires_at: datetime | str | None = None,
        no_expiry: bool = False,
        home: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncAgentSession: ...

    @overload
    async def create(
        self: AsyncAgentSessions[Literal[True]],
        *,
        vault_id: None = None,
        vault_name: None = None,
        services: Literal["all"] | Sequence[str],
        name: str | None = None,
        kind: str | None = None,
        provider: str | None = None,
        runtime: str | None = None,
        ttl_seconds: int | None = None,
        expires_at: datetime | str | None = None,
        no_expiry: bool = False,
        home: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncAgentSession: ...

    async def create(
        self,
        *,
        vault_id: str | None = None,
        vault_name: str | None = None,
        services: Literal["all"] | Sequence[str],
        name: str | None = None,
        kind: str | None = None,
        provider: str | None = None,
        runtime: str | None = None,
        ttl_seconds: int | None = None,
        expires_at: datetime | str | None = None,
        no_expiry: bool = False,
        home: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncAgentSession:
        """Start an agent session on a vault, for a sandbox your script starts.

        The answer has everything the sandbox needs: pass ``session.env`` when
        you create the sandbox, allow ``session.allow_hosts`` if you lock its
        network, run ``session.setup_command`` in it once, and call
        ``session.end()`` when the work is done (or hold the session with
        ``async with``). The token is in the answer once.

        Give the vault by ``vault_id`` or by its exact ``vault_name``. On the
        identity part a machine may leave both out: it has one vault.
        A device names one of its person's vaults.
        ``services`` is required: ``"all"`` for every service the vault has
        now, or the ids of the ones the session may use. Nothing is ever given
        by default. A key that reads its value from a secret manager is
        given like any other key. ``name``, ``kind``,
        ``provider`` and ``runtime`` are labels only. Another session on the
        vault may have the same name. A session is found by its id.

        The session ends by itself after one hour unless you give
        ``ttl_seconds`` (300 to 7776000) or ``expires_at``. It lives until it
        is ended only with ``no_expiry=True``. With a managing key, a session
        never ends after the key does: ``expires_at`` in the answer says when
        it ends. With a machine's auth key or a device key the session
        belongs to the machine or the device, not to the key: the key running
        out or being revoked does not end it. Deleting the machine or signing
        the device out does. ``home`` is the folder in the sandbox for the
        certificate files (default ``/tmp/onecli``).

        The answer shows the token once, so this call is never sent again
        after it may have run. It is tried again only when the server was too
        busy to start it (429). It sends no Idempotency-Key: the server
        refuses one here.
        """
        by_id = isinstance(vault_id, str) and vault_id != ""
        by_name = isinstance(vault_name, str) and vault_name != ""
        if by_id and by_name:
            msg = (
                "agent_sessions.create takes a vault_id or a vault_name, not both."
                if self._vault_optional
                else _NEEDS_ONE_VAULT
            )
            raise OneCLIError(msg)
        if not (by_id or by_name):
            if not self._vault_optional:
                raise OneCLIError(_NEEDS_ONE_VAULT)
            # Only both left out means the machine's own vault. An empty one is
            # most often a variable that was never set.
            if vault_id is not None or vault_name is not None:
                raise OneCLIError(_EMPTY_VAULT)
        # Everything that can be refused here is refused before anything is made.
        sandbox_home = check_home(DEFAULT_HOME if home is None else home)
        lifetime = lifetime_fields(
            ttl_seconds=ttl_seconds, expires_at=expires_at, no_expiry=no_expiry
        )
        body = _body(
            vaultId=vault_id if by_id else None,
            vaultName=vault_name if by_name else None,
            # Left out (a caller with no type checker), the body goes without
            # it and the server answers 422. Never a silent "all".
            services=_services(cast("object", services)),
            name=name,
            kind=kind,
            provider=provider,
            runtime=runtime,
            **lifetime,
        )
        data = await self._http.json(
            "POST",
            "/v2/agent-sessions",
            body=body,
            if_lost=_START_LOST,
            timeout=timeout,
            max_retries=max_retries,
        )
        started = decode(StartedAgentSession, data)
        return AsyncAgentSession(
            started,
            api_url=self._http.base_url,
            home=sandbox_home,
            end=functools.partial(self._end_started, getattr(started, "id", "")),
        )

    async def _end_started(self, session_id: str) -> None:
        """End a session this client started. One that is already gone counts as done.

        Sent on a transport of its own, with the client's key, so it works
        after the client was closed: a session must not be left running
        because its client's block ended first.
        """
        own = self._http.reopened()
        try:
            await own.json("DELETE", f"/v2/agent-sessions/{seg(session_id)}")
        except OneCLIApiError as error:
            if error.status_code != _NOT_FOUND:
                raise
        finally:
            await own.aclose()

    async def rename(
        self,
        session_id: str,
        *,
        name: str,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AgentSessionDetails:
        """Give a live session a new name, 1 to 64 characters.

        A name is a label: another session on the vault may have the same
        name. A session is found by its id.
        """
        data = await self._http.json(
            "PATCH",
            f"/v2/agent-sessions/{seg(session_id)}",
            body={"name": name},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(AgentSessionDetails, data)

    @overload
    async def extend(
        self,
        session_id: str,
        *,
        ttl_seconds: int,
        expires_at: None = None,
        no_expiry: Literal[False] = False,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AgentSessionDetails: ...

    @overload
    async def extend(
        self,
        session_id: str,
        *,
        expires_at: datetime | str,
        ttl_seconds: None = None,
        no_expiry: Literal[False] = False,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AgentSessionDetails: ...

    @overload
    async def extend(
        self,
        session_id: str,
        *,
        no_expiry: Literal[True],
        ttl_seconds: None = None,
        expires_at: None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AgentSessionDetails: ...

    async def extend(
        self,
        session_id: str,
        *,
        ttl_seconds: int | None = None,
        expires_at: datetime | str | None = None,
        no_expiry: bool = False,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AgentSessionDetails:
        """Move a live session's end date. Give exactly one of the three.

        ``ttl_seconds`` counts from now (300 to 7776000), ``expires_at`` is a
        moment, and ``no_expiry=True`` lets the session live until it is
        ended. A session that is over answers 409.
        """
        body = lifetime_fields(
            ttl_seconds=ttl_seconds, expires_at=expires_at, no_expiry=no_expiry, required=True
        )
        data = await self._http.json(
            "PATCH",
            f"/v2/agent-sessions/{seg(session_id)}",
            body=body,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(AgentSessionDetails, data)

    async def add_service(
        self,
        session_id: str,
        service_id: str,
        *,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        """Add a service of its vault to a session. Adding it twice is fine."""
        await self._http.json(
            "PUT",
            f"/v2/agent-sessions/{seg(session_id)}/services/{seg(service_id)}",
            timeout=timeout,
            max_retries=max_retries,
        )

    async def remove_service(
        self,
        session_id: str,
        service_id: str,
        *,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        """Take a service away from a session."""
        await self._http.json(
            "DELETE",
            f"/v2/agent-sessions/{seg(session_id)}/services/{seg(service_id)}",
            timeout=timeout,
            max_retries=max_retries,
        )

    async def end(
        self, session_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> None:
        """End a session. Twice is fine.

        Its token stops working at once for new requests. A connection already
        open stops on its next request. Everything else the session has open
        is closed: a response still streaming, a WebSocket, a tunnel, a
        database connection. Closing starts within 10 seconds, or within 70
        seconds if the gateway could not be told. A response still streaming
        arrives broken, not whole. One that ends within a second of starting
        may still arrive whole. A database statement in flight is cancelled.
        """
        await self._http.json(
            "DELETE",
            f"/v2/agent-sessions/{seg(session_id)}",
            timeout=timeout,
            max_retries=max_retries,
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
        self,
        key_id: str,
        *,
        revoke_auth_keys: bool = False,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        """Turn one of your keys off for good.

        It stops at once, and the agent sessions it started end. The auth keys
        it made keep working, unless ``revoke_auth_keys=True``.
        """
        await self._http.json(
            "DELETE",
            f"/v2/keys/{seg(key_id)}",
            query=_destroys("revokeAuthKeys", "revoke_auth_keys", revoke_auth_keys),
            timeout=timeout,
            max_retries=max_retries,
        )


class AsyncMachines:
    """The machine identities of a vault (machines, for short).

    A machine belongs to one vault. It starts agent sessions there with an
    auth key and can do nothing else.
    """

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
    ) -> Page[Machine]:
        """One page of a vault's machines, newest first. Never an auth key."""
        data = await self._http.json(
            "GET",
            f"/v2/vaults/{seg(vault_id)}/machines",
            query={"limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[Machine], data)

    def iterate(
        self,
        vault_id: str,
        *,
        limit: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncIterator[Machine]:
        """Every machine of a vault, page by page."""

        async def load(cursor: str | None) -> Page[Machine]:
            return await self.list(
                vault_id,
                limit=limit,
                cursor=cursor,
                timeout=timeout,
                max_retries=max_retries,
            )

        return async_paginate(load)

    async def create(
        self,
        vault_id: str,
        *,
        name: str,
        description: str | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Machine:
        """Make a machine that belongs to a vault and reaches it.

        It has no auth key yet: ``auth_keys.create`` makes one. Safe to try
        again: the SDK sends an Idempotency-Key (see ``vaults.create``).
        """
        data = await self._http.json(
            "POST",
            f"/v2/vaults/{seg(vault_id)}/machines",
            body=_body(name=name, description=description),
            keyed=True,
            idempotency_key=idempotency_key,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Machine, data)

    async def get(
        self, machine_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> Machine:
        """One machine. A device's id: 404."""
        data = await self._http.json(
            "GET", f"/v2/machines/{seg(machine_id)}", timeout=timeout, max_retries=max_retries
        )
        return decode(Machine, data)

    async def update(
        self,
        machine_id: str,
        *,
        name: str | None = None,
        description: str | NotGiven | None = NOT_GIVEN,
        paused: bool | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Machine:
        """Rename, describe, pause or turn on a machine. Only what you give is sent.

        ``paused=True`` refuses its auth keys and pauses its agent sessions at
        once. ``paused=False`` brings back the same keys and the sessions that
        are not over. ``description`` takes None to clear it: leave it out
        (its default, ``NOT_GIVEN``) to keep it as it is.
        """
        body = _body(name=name, paused=paused)
        if not isinstance(description, NotGiven):
            body["description"] = description
        data = await self._http.json(
            "PATCH",
            f"/v2/machines/{seg(machine_id)}",
            body=body,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Machine, data)

    async def delete(
        self, machine_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> None:
        """Delete a machine for good.

        Its auth keys are revoked and the agent sessions it started end, at once.
        """
        await self._http.json(
            "DELETE", f"/v2/machines/{seg(machine_id)}", timeout=timeout, max_retries=max_retries
        )


class AsyncAuthKeys:
    """The auth keys of a machine.

    A machine may hold several live ones, so one can replace another with no gap.
    """

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        machine_id: str,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[AuthKey]:
        """One page of a machine's auth keys, newest first. Never the key itself.

        The live keys and the ones that ran out. A revoked key is not listed.
        """
        data = await self._http.json(
            "GET",
            f"/v2/machines/{seg(machine_id)}/auth-keys",
            query={"limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[AuthKey], data)

    def iterate(
        self, machine_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AsyncIterator[AuthKey]:
        """Every auth key of a machine, page by page."""

        async def load(cursor: str | None) -> Page[AuthKey]:
            return await self.list(
                machine_id, cursor=cursor, timeout=timeout, max_retries=max_retries
            )

        return async_paginate(load)

    async def create(
        self,
        machine_id: str,
        *,
        name: str,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> CreatedAuthKey:
        """Make an auth key for a machine.

        It has no end date. It stops by itself after 90 days unused: a key
        in use keeps working until it is revoked.

        The answer shows the key once, so this call is never sent again after
        it may have run: a second send could make a second key. It is tried
        again only when the server was too busy to start it (429). It sends no
        Idempotency-Key: the server refuses one here. Do not put a retry of
        your own around it either. When it fails with no answer, a key may
        have been made that nobody holds: list the machine's auth keys,
        revoke the one with your name, and only then make another. The same
        error comes when the server's answer cannot be read.

        Two live auth keys of one machine cannot have the same name: 409, and
        ``details[0].issue`` is ``name_taken``.
        """
        data = await self._http.json(
            "POST",
            f"/v2/machines/{seg(machine_id)}/auth-keys",
            body={"name": name},
            if_lost=_AUTH_KEY_LOST,
            timeout=timeout,
            max_retries=max_retries,
        )
        created = decode(NewAuthKey, data)
        # The call ran, so a key exists. An answer without it is refused here,
        # not later where ``key`` is read. The plain answer leaves this frame
        # first: a traceback can show a frame's values.
        del data
        if not _holds_auth_key(created):
            msg = f"OneCLI answered without the auth key. {_AUTH_KEY_LOST}"
            raise OneCLIError(msg)
        return CreatedAuthKey(created)

    async def revoke(
        self,
        machine_id: str,
        key_id: str,
        *,
        end_sessions: bool = False,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        """Turn one auth key off for good. It stops at once.

        The agent sessions it started keep running, unless ``end_sessions=True``.
        """
        await self._http.json(
            "DELETE",
            f"/v2/machines/{seg(machine_id)}/auth-keys/{seg(key_id)}",
            query=_destroys("endSessions", "end_sessions", end_sessions),
            timeout=timeout,
            max_retries=max_retries,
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


class AsyncOrgMcpApps:
    """The chat apps that may connect to the organization's vaults over MCP."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> builtins.list[OrgMcpApp]:
        """Every known chat app, and ``other`` for the rest, each with whether it may connect."""
        data = await self._http.json(
            "GET", "/v2/org/mcp-apps", timeout=timeout, max_retries=max_retries
        )
        return decode(builtins.list[OrgMcpApp], _data_of(data))

    async def set(
        self,
        app_id: OrgMcpAppId,
        *,
        allowed: bool,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> OrgMcpAppChange:
        """Let a chat app connect, or stop it. Admins only.

        ``allowed=False`` ends every agent session the app started in the
        organization, at once: ``ended_session_count`` says how many.
        """
        data = await self._http.json(
            "PATCH",
            f"/v2/org/mcp-apps/{seg(app_id)}",
            body={"allowed": allowed},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(OrgMcpAppChange, data)


class AsyncActivities:
    """The gateway requests agent sessions made, and their counts."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        *,
        vault: str | None = None,
        session: str | None = None,
        result: ActivityResult | None = None,
        from_: datetime | str | None = None,
        to: datetime | str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[Activity]:
        """One page of requests, newest first.

        ``session``: only the requests of this agent session. ``from_`` and
        ``to`` bound them (at or after, at or before): an aware datetime or an
        ISO 8601 string.
        """
        query = {
            "vault": vault,
            "session": session,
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
        session: str | None = None,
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
                session=session,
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
        session: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Usage:
        """Request counts over 4, 14 or 30 days, today included (server default 30)."""
        data = await self._http.json(
            "GET",
            "/v2/usage",
            query={"days": days, "vault": vault, "session": session},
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
