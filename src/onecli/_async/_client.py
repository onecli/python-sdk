"""The two parts of the client: the owner part and the agent part."""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING, Final, NoReturn, Self, cast

from onecli._agent_env import DEFAULT_AGENT_HOME, check_home
from onecli._async._http import AsyncHttp
from onecli._async._resources import (
    AsyncActivities,
    AsyncAgents,
    AsyncApprovals,
    AsyncItems,
    AsyncKeys,
    AsyncOrgRules,
    AsyncVaults,
    async_create_agent,
    async_paginate,
)
from onecli._async._signup import AsyncAgentSignup, async_start_signup
from onecli._errors import OneCLIApiError, OneCLIError
from onecli._js import JS_SPACE_CLASS, js_length, js_trim
from onecli._keys import assert_agent_credential, assert_connect_token, assert_owner_key
from onecli._retry import DEFAULT_MAX_RETRIES
from onecli._sandbox_agent import SandboxAgent
from onecli._url import parse_http_url
from onecli._wire import (
    DEFAULT_TIMEOUT,
    DEFAULT_URL,
    ResponseHook,
    Secret,
    decode,
    form_query,
    seg,
)
from onecli.types import (
    AgentCheck,
    AgentCheckUnknown,
    AgentItem,
    AgentItemRequest,
    AgentRuntime,
    AgentSelf,
    CreatedAgent,
    Health,
    KeptAgent,
    Page,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from datetime import datetime
    from types import TracebackType

    import httpx2

__all__ = ["AsyncOneCLI", "AsyncOneCLIAgent"]

# A service name or host, as `onecli request` takes it.
_SERVICE_RE: Final = re.compile(r"[a-z0-9][a-z0-9._-]{0,99}")
# An app id as the registry writes it (github, google-calendar): no dot.
_APP_ID_RE: Final = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_ID_RE: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")
_METHOD_RE: Final = re.compile(r"[A-Za-z]{1,16}")
# JavaScript's /^https?:\/\/[^\s/?#]+/i: ASCII letters in either case, its own spaces.
_CHECK_URL_RE: Final = re.compile(rf"[Hh][Tt][Tt][Pp][Ss]?://[^{JS_SPACE_CLASS}/?#]+")
_MAX_CHECK_URL: Final = 8192
_UNAVAILABLE: Final = 503


def _env(name: str) -> str | None:
    value = os.environ.get(name)
    return None if value is None or value == "" else value


def _field(value: object, name: str) -> object:
    """A key of a JSON object, or None when the value is not an object."""
    return cast("dict[str, object]", value).get(name) if isinstance(value, dict) else None


def _setting(*values: str | None, default: str) -> str:
    """The first value given, as node-sdk's ``??`` picks it: an empty string counts."""
    return next((v for v in values if v is not None), default)


class AsyncOneCLIAgent:
    """The agent part: what an agent can do with its own credential.

    It sees the items of its own vault, never a value, and nothing else. Close
    it with ``aclose()`` or ``async with`` when done.
    """

    def __init__(
        self,
        *,
        credential: str | None = None,
        url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        on_response: ResponseHook | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        """The agent part.

        ``credential`` falls back to ``ONECLI_AGENT_CREDENTIAL``; ``url`` to
        ``ONECLI_URL``, ``ONECLI_API_HOST``, then ``https://api.onecli.sh``.
        The other settings are the owner part's (see :class:`AsyncOneCLI`).
        """
        given = _setting(credential, _env("ONECLI_AGENT_CREDENTIAL"), default="")
        assert_agent_credential(given)
        base = _setting(url, _env("ONECLI_URL"), _env("ONECLI_API_HOST"), default=DEFAULT_URL)
        self._http = AsyncHttp(
            base,
            given,
            timeout=DEFAULT_TIMEOUT if timeout is None else timeout,
            max_retries=DEFAULT_MAX_RETRIES if max_retries is None else max_retries,
            on_response=on_response,
            http_client=http_client,
        )
        self._credential = Secret(given)

    async def status(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AgentSelf:
        """Which agent this is, its vault, and where its gateway is (``onecli status``)."""
        data = await self._http.json(
            "GET", "/v2/agents/me", timeout=timeout, max_retries=max_retries
        )
        return decode(AgentSelf, data)

    async def sandbox(
        self,
        *,
        home: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> SandboxAgent:
        """This agent, ready for a sandbox: ``env``, ``setup_command`` and ``allow_hosts``.

        The same as ``agents.create`` gives a new agent, ``base_url`` too, for a
        credential you already hold: from a sign-up, or stored earlier. One call
        (``GET /v2/agents/me``), and everything the server sent is checked
        before it answers. ``home`` is the folder in the sandbox for the
        certificate files, default ``/tmp/onecli``.
        """
        sandbox_home = check_home(DEFAULT_AGENT_HOME if home is None else home)
        me = await self.status(timeout=timeout, max_retries=max_retries)
        agent = SandboxAgent(
            agent_id=getattr(me, "id", ""),
            name=getattr(me, "name", ""),
            vault_id=getattr(getattr(me, "vault", None), "id", ""),
            runtime=getattr(me, "runtime", None),
            provider=getattr(me, "provider", None),
            expires_at=getattr(me, "expires_at", None),
            gateway=getattr(me, "gateway", None),
            credential=self._credential.reveal(),
            api_url=self._http.base_url,
            home=sandbox_home,
        )
        # The credential is yours already, so nothing is lost by checking now:
        # a bad answer fails here, not when the sandbox starts.
        _ = agent.env
        return agent

    async def items(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[AgentItem]:
        """One page of what this agent can use (``onecli items``). Never a value."""
        data = await self._http.json(
            "GET",
            "/v2/agents/me/items",
            query={"limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[AgentItem], data)

    def iterate_items(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AsyncIterator[AgentItem]:
        """Every item this agent can use, page by page."""

        async def load(cursor: str | None) -> Page[AgentItem]:
            return await self.items(cursor=cursor, timeout=timeout, max_retries=max_retries)

        return async_paginate(load)

    async def check(
        self,
        method: str,
        url: str,
        *,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AgentCheck | AgentCheckUnknown:
        """Ask what would happen to one call, without sending it (``onecli check``).

        When the server cannot tell (503), the answer is ``decision="unknown"``.
        """
        if not _METHOD_RE.fullmatch(method):
            msg = "check: the method must be letters only, like GET."
            raise OneCLIError(msg)
        if not _CHECK_URL_RE.match(url) or js_length(url) > _MAX_CHECK_URL:
            msg = "check: the url must be a full http or https address."
            raise OneCLIError(msg)
        try:
            data = await self._http.json(
                "POST",
                "/v2/agents/me/check",
                body={"method": method.upper(), "url": url},
                timeout=timeout,
                max_retries=max_retries,
            )
        except OneCLIApiError as error:
            if error.status_code != _UNAVAILABLE:
                raise
            return AgentCheckUnknown(decision="unknown", reason=error.reason)
        return decode(AgentCheck, data)

    async def request(
        self, service: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AgentItemRequest:
        """A link for this agent's person to add an item for ``service`` to its vault.

        The same link ``onecli request`` prints. For an app id (no dot, like
        ``github``) it opens that app's connect step, and names this agent so
        the account connected there is switched on for it, as the gateway's
        ``connect_url`` does. For a host it opens the vault. It never asks for
        a key.
        """
        name = js_trim(service).lower()
        if not _SERVICE_RE.fullmatch(name):
            msg = "request: use a service name like github or a host like api.example.com."
            raise OneCLIError(msg)
        me = await self.status(timeout=timeout, max_retries=max_retries)
        vault = getattr(me, "vault", None)
        vault_id = getattr(vault, "id", None)
        if not isinstance(vault_id, str) or not _ID_RE.fullmatch(vault_id):
            msg = "The server's vault id is not safe to use."
            raise OneCLIError(msg)
        path = f"/w/{seg(vault_id)}"
        if _APP_ID_RE.fullmatch(name):
            pairs = [("connect", name), ("source", "agent")]
            agent_name = getattr(me, "name", None)
            agent_id = getattr(me, "id", None)
            if isinstance(agent_name, str) and agent_name:
                pairs.append(("agent_name", agent_name))
            if isinstance(agent_id, str) and agent_id:
                pairs.append(("agent_id", agent_id))
            path += f"/connections?{form_query(pairs)}"
        origin = await self._app_origin(timeout=timeout, max_retries=max_retries)
        vault_name = getattr(vault, "name", None)
        return AgentItemRequest(
            service=name,
            vaultId=vault_id,
            path=path,
            url=None if origin is None else origin + path,
            message=(
                f"Ask your person to add an item for {name} to the vault {vault_name}. "
                "Do not ask for a key."
            ),
        )

    async def _app_origin(self, *, timeout: float | None, max_retries: int | None) -> str | None:
        """The dashboard's address, from the server's public instance answer. None when unknown."""
        try:
            data = await self._http.json(
                "GET", "/v1/instance", anonymous=True, timeout=timeout, max_retries=max_retries
            )
        except OneCLIError:
            return None
        raw = _field(_field(data, "origins"), "external")
        if not isinstance(raw, str):
            return None
        url = parse_http_url(raw.rstrip("/"))
        if url is None or url.has_userinfo or url.has_query or url.has_fragment:
            return None
        if url.path != "/":
            return None
        return url.origin

    async def aclose(self) -> None:
        """Close the connection pool, unless you gave it."""
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    def __repr__(self) -> str:
        return f"{type(self).__name__}(url={self._http.base_url!r})"

    def __reduce__(self) -> NoReturn:
        msg = "A OneCLI client cannot be pickled: it holds a credential."
        raise TypeError(msg)


class AsyncOneCLI:
    """The owner part: made with a managing key.

    It manages vaults, their items, agents and approvals on ``/v2``.
    ``AsyncOneCLI.agent()`` makes the agent part. Close it with ``aclose()``
    or ``async with`` when done.
    """

    vaults: AsyncVaults
    items: AsyncItems
    agents: AsyncAgents
    approvals: AsyncApprovals
    keys: AsyncKeys
    org_rules: AsyncOrgRules
    activity: AsyncActivities

    def __init__(
        self,
        *,
        key: str | None = None,
        url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        on_response: ResponseHook | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        """The owner part.

        Args:
            key: A managing key (``oc_key_...``) or an older API key. Falls back
                to ``ONECLI_API_KEY``. An agent credential or a connect token is
                refused.
            url: The API's base URL. Falls back to ``ONECLI_URL``, then
                ``https://api.onecli.sh``.
            timeout: Seconds one try of a call may take. Default 10.
            max_retries: How often a call that failed is tried again, when
                trying again is safe. Default 2; 0 turns it off. A call that
                could do its work twice, such as ``agents.create``, is tried
                again only when the server was too busy to start it (429).
            on_response: Called after every answer, a retried one too, with a
                :class:`ResponseInfo`: the method, the path, the status, the
                request id, the try's number and how long it took. Never a
                header or a body, so no secret passes through it. What it
                raises is ignored.
            http_client: An ``httpx2.AsyncClient`` of your own, for proxies or
                certificates. It stays yours to close.
        """
        given = _setting(key, _env("ONECLI_API_KEY"), default="")
        assert_owner_key(given)
        base = _setting(url, _env("ONECLI_URL"), default=DEFAULT_URL)
        self._http = AsyncHttp(
            base,
            given,
            timeout=DEFAULT_TIMEOUT if timeout is None else timeout,
            max_retries=DEFAULT_MAX_RETRIES if max_retries is None else max_retries,
            on_response=on_response,
            http_client=http_client,
        )
        self.vaults = AsyncVaults(self._http)
        self.items = AsyncItems(self._http)
        self.agents = AsyncAgents(self._http)
        self.approvals = AsyncApprovals(self._http)
        self.keys = AsyncKeys(self._http)
        self.org_rules = AsyncOrgRules(self._http)
        self.activity = AsyncActivities(self._http)

    @staticmethod
    def agent(
        *,
        credential: str | None = None,
        url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        on_response: ResponseHook | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> AsyncOneCLIAgent:
        """The agent part, with the agent's credential or ONECLI_AGENT_CREDENTIAL."""
        return AsyncOneCLIAgent(
            credential=credential,
            url=url,
            timeout=timeout,
            max_retries=max_retries,
            on_response=on_response,
            http_client=http_client,
        )

    @staticmethod
    async def connect(
        connect_token: str,
        *,
        name: str | None = None,
        runtime: AgentRuntime | None = None,
        expires_at: datetime | str | None = None,
        held_credential: str | None = None,
        replace: bool | None = None,
        url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        on_response: ResponseHook | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> CreatedAgent | KeptAgent:
        """Connect an agent with a vault's connect token, as ``onecli connect`` does.

        The vault is the token's. A new agent comes with its credential once.
        With ``held_credential`` for an agent on the same vault, that agent
        comes back with no credential; ``replace`` moves one from another vault.
        ``url`` falls back to ``ONECLI_URL``, ``ONECLI_API_HOST``, then
        ``https://api.onecli.sh``.
        """
        assert_connect_token(connect_token)
        base = _setting(url, _env("ONECLI_URL"), _env("ONECLI_API_HOST"), default=DEFAULT_URL)
        http = AsyncHttp(
            base,
            connect_token,
            timeout=DEFAULT_TIMEOUT if timeout is None else timeout,
            max_retries=DEFAULT_MAX_RETRIES if max_retries is None else max_retries,
            on_response=on_response,
            http_client=http_client,
        )
        body: dict[str, object] = {}
        if name is not None:
            body["name"] = name
        if runtime is not None:
            body["runtime"] = runtime
        try:
            return await async_create_agent(
                http,
                body=body,
                expires_at=expires_at,
                held_credential=held_credential,
                replace=replace,
                timeout=None,
                max_retries=None,
            )
        finally:
            await http.aclose()

    @staticmethod
    async def sign_up(
        *,
        name: str | None = None,
        runtime: AgentRuntime | None = None,
        kind: str | None = None,
        home: str | None = None,
        url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        on_response: ResponseHook | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> AsyncAgentSignup:
        """Start an agent sign-up, with no key, as ``onecli connect`` with no token does.

        Show your person ``verification_url`` and ``user_code``. They sign in,
        type the code, pick a vault and approve, and ``wait()`` answers the
        agent with its credential, once. Nothing here decides what the agent
        may use: the person picks the vault. ``home`` is the folder in the
        sandbox for the certificate files, default ``/tmp/onecli``. ``url``
        falls back to ``ONECLI_URL``, ``ONECLI_API_HOST``, then
        ``https://api.onecli.sh``.

        Sent once, or again only when the server was too busy to start it
        (429): a second try could start a second sign-up.
        """
        sandbox_home = check_home(DEFAULT_AGENT_HOME if home is None else home)
        base = _setting(url, _env("ONECLI_URL"), _env("ONECLI_API_HOST"), default=DEFAULT_URL)
        return await async_start_signup(
            name=name,
            runtime=runtime,
            kind=kind,
            home=sandbox_home,
            base_url=base,
            timeout=DEFAULT_TIMEOUT if timeout is None else timeout,
            max_retries=DEFAULT_MAX_RETRIES if max_retries is None else max_retries,
            on_response=on_response,
            http_client=http_client,
        )

    async def health(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> Health:
        """Whether the API is up, and its version. Needs no key."""
        data = await self._http.json(
            "GET", "/v2/health", anonymous=True, timeout=timeout, max_retries=max_retries
        )
        return decode(Health, data)

    async def aclose(self) -> None:
        """Close the connection pool, unless you gave it."""
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    def __repr__(self) -> str:
        return f"{type(self).__name__}(url={self._http.base_url!r})"

    def __reduce__(self) -> NoReturn:
        msg = "A OneCLI client cannot be pickled: it holds a key."
        raise TypeError(msg)
