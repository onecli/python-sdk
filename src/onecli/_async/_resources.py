"""The resources of the owner part and of the identity part.

Vaults, services, agent sessions, access requests, approvals, keys, identities
and their auth keys, rules and activity. The identity part has the reads of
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
    AccessRequest,
    AccessRequestStatus,
    Activity,
    ActivityResult,
    AgentSessionDetails,
    AgentSessionSummary,
    ApprovalDecided,
    ApprovalDecision,
    ApprovalList,
    AuthKey,
    Identity,
    IdentityKind,
    InjectionConfig,
    Key,
    LlmProvider,
    NewAuthKey,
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
    "AsyncAccessRequests",
    "AsyncActivities",
    "AsyncAgentSessions",
    "AsyncApprovals",
    "AsyncAuthKeys",
    "AsyncIdentities",
    "AsyncKeys",
    "AsyncOrgRules",
    "AsyncServiceReads",
    "AsyncServices",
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
# The identity part's rule for a vault that was given and names nothing.
_EMPTY_VAULT: Final = (
    "agent_sessions.create: a vault_id or a vault_name that is given must be text "
    "that is not empty. Leave both out to start on the identity's own vault."
)
# For a new auth key whose answer never came: the key may exist with nobody holding it.
_AUTH_KEY_LOST: Final = (
    "The call may have run: an auth key may have been made. List the identity's "
    "auth keys with auth_keys.list(identity_id) and revoke the one with your name "
    "with auth_keys.revoke(identity_id, key_id)."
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
        """One page of the password managers paired with a vault.

        Their ids are what ``agent_sessions.create`` takes as ``source_ids``.
        ``sessions_can_list`` says whether a session can list the source in
        ``source_ids``.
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
        """Every password manager paired with a vault, page by page."""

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


class AsyncServiceReads:
    """The list of a vault's services. An identity may call these."""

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
    ) -> Page[Service]:
        """One page of a vault's services.

        Never a value. Their ids are what ``agent_sessions.create`` takes.
        ``deleted=True`` lists deleted services (restorable for 30 days) instead of
        live ones. With ``deleted=True`` an identity gets 403.
        """
        data = await self._http.json(
            "GET",
            f"/v2/vaults/{seg(vault_id)}/services",
            query={"deleted": deleted, "limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[Service], data)

    def iterate(
        self,
        vault_id: str,
        *,
        deleted: bool | None = None,
        limit: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncIterator[Service]:
        """Every service of a vault, page by page."""

        async def load(cursor: str | None) -> Page[Service]:
            return await self.list(
                vault_id,
                deleted=deleted,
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
        value: str,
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

        An API key needs ``name``, ``value`` and ``host_pattern``; an LLM key
        needs ``provider`` and ``value``. ``injection_config`` takes a model or
        a mapping with Python or API names. Safe to try again: the SDK sends an
        Idempotency-Key (see ``vaults.create``).
        """
        # The value is a secret of yours. It goes into a holder that no repr
        # shows and its plain name is dropped, before anything else that can
        # raise: a traceback can show a frame's values.
        held = Secret(value)
        del value
        config = None if injection_config is None else to_wire(injection_config, InjectionConfig)
        body = HiddenBody(
            _body(
                kind=kind,
                name=name,
                value=held.reveal(),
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
        value: str,
        *,
        if_match: int,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> ServiceDetails:
        """Give a key a new value. ``if_match`` is required: the version you read."""
        # As in `create`: the value is not kept under a plain name in this frame.
        body = HiddenBody({"value": value})
        del value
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
        # The identity part: a vault's identity has one vault, so a start may name none.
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
        work together. A row has ``service_count`` and no ``services``:
        ``get`` gives them.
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
        source_ids: Sequence[str] | None = None,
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
        source_ids: Sequence[str] | None = None,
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
        source_ids: Sequence[str] | None = None,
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
        source_ids: Sequence[str] | None = None,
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
        identity part a vault's identity may leave both out: it has one vault.
        A computer names one of its person's vaults.
        ``services`` is required: ``"all"`` for every service the vault has
        now, or the ids of the ones the session may use. Nothing is ever given
        by default. ``source_ids`` adds password managers paired with the
        vault (``vaults.sources`` lists them). ``name``, ``kind``,
        ``provider`` and ``runtime`` are labels only. A name that a live
        session on the vault has is refused (409, ``details[0].issue`` is
        ``name_taken``). The name of a session that ended or ran out is free
        at once.

        The session ends by itself after one hour unless you give
        ``ttl_seconds`` (300 to 7776000) or ``expires_at``. It lives until it
        is ended only with ``no_expiry=True``. With a managing key, a session
        never ends after the key does: ``expires_at`` in the answer says when
        it ends. With an identity's auth key the session is not tied to the
        key: the key's end or revoke does not end it. ``home`` is the folder in the
        sandbox for the certificate files (default ``/tmp/onecli``).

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
            # Only both left out means the identity's own vault. An empty one is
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
            sourceIds=None if source_ids is None else builtins.list(source_ids),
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
        """Give a live session a new name, 1 to 64 characters."""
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
        """Add a service of its vault to a session. Adding it twice is fine.

        ``service_id`` is a service's id, or a source's. A source whose
        ``sessions_can_list`` is false answers 422.
        """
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


class AsyncAccessRequests:
    """Access requests: a live session asks a person for one more service, or more time."""

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        *,
        vault: str | None = None,
        session: str | None = None,
        status: AccessRequestStatus | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[AccessRequest]:
        """One page of what agent sessions asked for, on the vaults you can use.

        ``vault``: only requests on this vault. ``session``: only what this
        session asked for. ``status``: only requests in this state, and
        ``"pending"`` gives the ones that wait for an answer. Left out: every
        state. A key needs the ``approve`` permission: one with ``manage``
        alone gets 403, and so does an identity's auth key. What an agent can
        reach never sees or answers what waits on a person.
        """
        data = await self._http.json(
            "GET",
            "/v2/access-requests",
            query={
                "vault": vault,
                "session": session,
                "status": status,
                "limit": limit,
                "cursor": cursor,
            },
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[AccessRequest], data)

    def iterate(
        self,
        *,
        vault: str | None = None,
        session: str | None = None,
        status: AccessRequestStatus | None = None,
        limit: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncIterator[AccessRequest]:
        """Every request, page by page. The filters are ``list``'s."""

        async def load(cursor: str | None) -> Page[AccessRequest]:
            return await self.list(
                vault=vault,
                session=session,
                status=status,
                limit=limit,
                cursor=cursor,
                timeout=timeout,
                max_retries=max_retries,
            )

        return async_paginate(load)

    async def get(
        self, request_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AccessRequest:
        """One access request, with its state."""
        data = await self._http.json(
            "GET",
            f"/v2/access-requests/{seg(request_id)}",
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(AccessRequest, data)

    async def allow(
        self,
        request_id: str,
        *,
        service_id: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AccessRequest:
        """Allow a request: the service joins the session, or its end date moves.

        ``service_id`` names the service to give, for a request that asked for
        an app or a host the vault had nothing for. A key needs the
        ``approve`` permission. A session that is over answers 409, and so does a
        request that was already answered or expired. One case is not a 409:
        the same decision sent again by the same person (a call whose answer
        was lost) answers the request as it is, and nothing is decided twice.
        """
        data = await self._http.json(
            "PATCH",
            f"/v2/access-requests/{seg(request_id)}",
            body=_body(decision="allow", serviceId=service_id),
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(AccessRequest, data)

    async def deny(
        self, request_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AccessRequest:
        """Deny a request. A key needs the ``approve`` permission.

        A request that was already answered or expired answers 409. The same
        decision sent again by the same person answers the request as it is.
        """
        data = await self._http.json(
            "PATCH",
            f"/v2/access-requests/{seg(request_id)}",
            body={"decision": "deny"},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(AccessRequest, data)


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


class AsyncIdentities:
    """The identities of a vault, and a person's computers as a vault shows them.

    An identity starts agent sessions with an auth key and can do nothing else.
    """

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        vault_id: str,
        *,
        kind: IdentityKind | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[Identity]:
        """One page of a vault's identities, newest first. Never an auth key.

        ``kind="computer"`` lists the computers of the people who can use the
        vault instead. Left out, the server lists the vault's own identities.
        """
        data = await self._http.json(
            "GET",
            f"/v2/vaults/{seg(vault_id)}/identities",
            query={"kind": kind, "limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[Identity], data)

    def iterate(
        self,
        vault_id: str,
        *,
        kind: IdentityKind | None = None,
        limit: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncIterator[Identity]:
        """Every identity of a vault, page by page. ``kind`` is ``list``'s."""

        async def load(cursor: str | None) -> Page[Identity]:
            return await self.list(
                vault_id,
                kind=kind,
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
    ) -> Identity:
        """Make an identity that belongs to a vault and reaches it.

        It has no auth key yet: ``auth_keys.create`` makes one. A computer is
        never made here: ``onecli login`` makes it. Safe to try again: the SDK
        sends an Idempotency-Key (see ``vaults.create``).
        """
        data = await self._http.json(
            "POST",
            f"/v2/vaults/{seg(vault_id)}/identities",
            body=_body(name=name, description=description),
            keyed=True,
            idempotency_key=idempotency_key,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Identity, data)

    async def get(
        self, identity_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> Identity:
        """One identity."""
        data = await self._http.json(
            "GET", f"/v2/identities/{seg(identity_id)}", timeout=timeout, max_retries=max_retries
        )
        return decode(Identity, data)

    async def update(
        self,
        identity_id: str,
        *,
        name: str | None = None,
        description: str | NotGiven | None = NOT_GIVEN,
        paused: bool | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Identity:
        """Rename, describe, pause or turn on an identity. Only what you give is sent.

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
            f"/v2/identities/{seg(identity_id)}",
            body=body,
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Identity, data)

    async def delete(
        self, identity_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> None:
        """Delete an identity for good.

        Its auth keys are revoked and the agent sessions it started end, at once.
        """
        await self._http.json(
            "DELETE", f"/v2/identities/{seg(identity_id)}", timeout=timeout, max_retries=max_retries
        )


class AsyncAuthKeys:
    """The auth keys of an identity.

    An identity may hold several live ones, so one can replace another with no gap.
    """

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def list(
        self,
        identity_id: str,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[AuthKey]:
        """One page of an identity's auth keys, newest first. Never the key itself.

        The live keys and the ones that ran out. A revoked key is not listed.
        """
        data = await self._http.json(
            "GET",
            f"/v2/identities/{seg(identity_id)}/auth-keys",
            query={"limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[AuthKey], data)

    def iterate(
        self, identity_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AsyncIterator[AuthKey]:
        """Every auth key of an identity, page by page."""

        async def load(cursor: str | None) -> Page[AuthKey]:
            return await self.list(
                identity_id, cursor=cursor, timeout=timeout, max_retries=max_retries
            )

        return async_paginate(load)

    async def create(
        self,
        identity_id: str,
        *,
        name: str,
        expires_in_days: int | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> CreatedAuthKey:
        """Make an auth key for a vault's identity.

        It ends after ``expires_in_days`` (1 to 365, 90 when left out): there
        is no key that never ends. A computer's auth key is made only by
        ``onecli login``: 409 here.

        The answer shows the key once, so this call is never sent again after
        it may have run: a second send could make a second key. It is tried
        again only when the server was too busy to start it (429). It sends no
        Idempotency-Key: the server refuses one here. Do not put a retry of
        your own around it either. When it fails with no answer, a key may
        have been made that nobody holds: list the identity's auth keys,
        revoke the one with your name, and only then make another. The same
        error comes when the server's answer cannot be read.

        Two live auth keys of one identity cannot have the same name: 409, and
        ``details[0].issue`` is ``name_taken``.
        """
        data = await self._http.json(
            "POST",
            f"/v2/identities/{seg(identity_id)}/auth-keys",
            body=_body(name=name, expiresInDays=expires_in_days),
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
        identity_id: str,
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
            f"/v2/identities/{seg(identity_id)}/auth-keys/{seg(key_id)}",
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
