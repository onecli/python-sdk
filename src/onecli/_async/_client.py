"""The three parts of the client: the owner part, the identity part and a session's own part."""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING, ClassVar, Final, Literal, NoReturn, Self, overload

from onecli._async._agent_session import (
    AsyncSandboxSession,
    async_end_own_session,
    async_own_ender,
)
from onecli._async._http import AsyncHttp
from onecli._async._io import Lock
from onecli._async._resources import (
    AsyncActivities,
    AsyncAgentSessions,
    AsyncApprovals,
    AsyncAuthKeys,
    AsyncKeys,
    AsyncMachines,
    AsyncOrgMcpApps,
    AsyncOrgRules,
    AsyncServiceReads,
    AsyncServices,
    AsyncSources,
    AsyncVaultReads,
    AsyncVaults,
    async_paginate,
)
from onecli._async._signups import AsyncSignups, Computer, async_start_signup
from onecli._errors import OneCLIApiError, OneCLIError
from onecli._js import JS_SPACE_CLASS, js_length
from onecli._keys import (
    assert_auth_key,
    assert_owner_key,
    assert_session_token,
    blank_is_empty,
    is_text,
)
from onecli._retry import DEFAULT_MAX_RETRIES
from onecli._session_env import DEFAULT_HOME, check_home
from onecli._wire import (
    DEFAULT_TIMEOUT,
    DEFAULT_URL,
    ResponseHook,
    Secret,
    decode,
)
from onecli.types import (
    AgentSessionSelf,
    Health,
    IdentitySelf,
    OwnService,
    Page,
    ServiceRequest,
    SessionCheck,
    SessionCheckApp,
    SessionCheckUnknown,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Sequence
    from types import TracebackType

    import httpx2

    from onecli._signup import StartedSignup

__all__ = ["AsyncOneCLI", "AsyncOneCLIAgentSession", "AsyncOneCLIIdentity"]

_METHOD_RE: Final = re.compile(r"[A-Za-z]{1,16}")
# JavaScript's /^https?:\/\/[^\s/?#]+/i: ASCII letters in either case, its own spaces.
_CHECK_URL_RE: Final = re.compile(rf"[Hh][Tt][Tt][Pp][Ss]?://[^{JS_SPACE_CLASS}/?#]+")
_MAX_CHECK_URL: Final = 8192
_MAX_SERVICE_ID: Final = 64
_UNAVAILABLE: Final = 503
_MAX_SERVICE_NAME: Final = 253
# The session has the service: the call goes out with it, at once or after a person approves.
_READY: Final = frozenset({"allowed", "needs_approval"})


def _check_service(service: str) -> str:
    """An app id or a host, as the check takes it."""
    if not is_text(service) or not 0 < js_length(service) <= _MAX_SERVICE_NAME:
        msg = "check: service must be an app id or a host, from 1 to 253 characters."
        raise OneCLIError(msg)
    return service


def _env(name: str) -> str | None:
    value = os.environ.get(name)
    return None if value is None or value == "" else value


def _setting(*values: str | None, default: str) -> str:
    """The first value given, as node-sdk's ``??`` picks it: an empty string counts."""
    return next((v for v in values if v is not None), default)


def _held(given: str | None, variable: str) -> tuple[Secret, str | None]:
    """A key or token a part was given, or the one in ``variable``, in a Secret.

    With it, the name of the type of a value that is not a str (bytes, say):
    such a value is never read, and the part refuses it. It never raises, so
    its frame, which holds the plain value, is in no traceback.
    """
    if given is not None and not is_text(given):
        return Secret(""), type(given).__name__
    return Secret(blank_is_empty(_setting(given, _env(variable), default=""))), None


class _AsyncPart:
    """What every part shares: its transport, how it closes and how it prints."""

    _http: AsyncHttp
    _holds: ClassVar[str] = "key"
    """What the part was made with, for the words of a refused pickle."""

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
        # Read with a default: a traceback can print a client whose making was refused.
        http: AsyncHttp | None = getattr(self, "_http", None)
        return f"{type(self).__name__}(url={None if http is None else http.base_url!r})"

    def __reduce__(self) -> NoReturn:
        msg = f"A OneCLI client cannot be pickled: it holds a {self._holds}."
        raise TypeError(msg)


class AsyncOneCLIAgentSession(_AsyncPart):
    """An agent session's own part: what an agent can do with its session's token.

    It sees the services the session was given, never a value, checks a
    call, asks for a service, and can end itself. It can never start, change
    or extend a session: when it asks for a service, a person adds it. Close it with ``aclose()``
    or ``async with`` when done: closing does not end the session.
    """

    _holds: ClassVar[str] = "token"

    def __init__(
        self,
        *,
        token: str | None = None,
        url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        on_response: ResponseHook | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        """The session's own part.

        ``token`` falls back to ``ONECLI_AGENT_TOKEN``. ``url`` falls back to
        ``ONECLI_URL``, ``ONECLI_API_HOST``, then ``https://api.onecli.sh``.
        The other settings are the owner part's (see :class:`AsyncOneCLI`).
        """
        # The token goes into a Secret at once and its plain name is dropped: a
        # traceback can show a frame's values. One that is not a str (bytes,
        # say) is refused here, after its name is dropped, and never read.
        secret, wrong = _held(token, "ONECLI_AGENT_TOKEN")
        del token
        if wrong is not None:
            msg = f"token must be a str, not {wrong}."
            raise OneCLIError(msg)
        assert_session_token(secret)
        base = _setting(url, _env("ONECLI_URL"), _env("ONECLI_API_HOST"), default=DEFAULT_URL)
        self._http = AsyncHttp(
            base,
            secret,
            timeout=DEFAULT_TIMEOUT if timeout is None else timeout,
            max_retries=DEFAULT_MAX_RETRIES if max_retries is None else max_retries,
            on_response=on_response,
            http_client=http_client,
        )
        self._token = secret
        self._ended = False
        self._lock = Lock()

    async def status(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AgentSessionSelf:
        """Which session this is, its vault, its end date and its gateway (``onecli status``)."""
        data = await self._http.json(
            "GET", "/v2/agent-sessions/me", timeout=timeout, max_retries=max_retries
        )
        return decode(AgentSessionSelf, data)

    async def sandbox(
        self,
        *,
        home: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AsyncSandboxSession:
        """This session, ready for a sandbox: ``env``, ``setup_command`` and ``allow_hosts``.

        The same as ``agent_sessions.create`` gives a new session, ``base_url``
        too, for a token you already hold. One call
        (``GET /v2/agent-sessions/me``), and everything the server sent is
        checked before it answers. ``home`` is the folder in the sandbox for
        the certificate files, default ``/tmp/onecli``.
        """
        sandbox_home = check_home(DEFAULT_HOME if home is None else home)
        me = await self.status(timeout=timeout, max_retries=max_retries)
        session = AsyncSandboxSession(
            session_id=getattr(me, "id", ""),
            name=getattr(me, "name", ""),
            vault_id=getattr(getattr(me, "vault", None), "id", ""),
            expires_at=getattr(me, "expires_at", None),
            gateway=getattr(me, "gateway", None),
            token=self._token,
            api_url=self._http.base_url,
            home=sandbox_home,
            end=async_own_ender(self._http, self._token),
        )
        # The token is yours already, so nothing is lost by checking now: a
        # bad answer fails here, not when the sandbox starts.
        _ = session.env
        return session

    async def services(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> Page[OwnService]:
        """One page of what this session can use (``onecli services``). Never a value."""
        data = await self._http.json(
            "GET",
            "/v2/agent-sessions/me/services",
            query={"limit": limit, "cursor": cursor},
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(Page[OwnService], data)

    def iterate_services(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AsyncIterator[OwnService]:
        """Every service this session can use, page by page."""

        async def load(cursor: str | None) -> Page[OwnService]:
            return await self.services(cursor=cursor, timeout=timeout, max_retries=max_retries)

        return async_paginate(load)

    @overload
    async def check(
        self,
        method: str,
        url: str,
        *,
        service_id: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> SessionCheck | SessionCheckUnknown: ...

    @overload
    async def check(
        self,
        *,
        service: str,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> SessionCheck | SessionCheckUnknown: ...

    async def check(
        self,
        method: str | None = None,
        url: str | None = None,
        *,
        service_id: str | None = None,
        service: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> SessionCheck | SessionCheckUnknown:
        """Ask what would happen to one call, without sending it (``onecli check``).

        Ask about a call with ``check(method, url)``, or about a service with
        ``check(service="gmail")``: an app id of the catalogue or a host
        (``api.stripe.com``).

        ``decision`` is ``no_service`` when the call would go out with no
        credential, and ``code`` then says why. ``not_in_session``: the vault
        has a service for it that the session was not given, and ``service.id``
        names it. ``permission_not_set`` or ``permission_never``: the session
        has the service, and only a person can change what agents may do with
        it. ``url`` is the link a person opens to fix it, and None when
        nothing is for a person to do. ``app`` is the app the call is for,
        when known. When the server cannot tell (503), the answer is
        ``decision="unknown"``. ``service_id`` asks about one service, as the
        call's ``x-onecli-service-id`` header would pick it. Where several of
        the session's services serve the call, the answer is for that one. An
        id the session does not have answers ``blocked`` with code
        ``service_not_found``.
        """
        body: dict[str, str]
        if service is not None:
            if method is not None or url is not None or service_id is not None:
                msg = "check: pass either a method and a url, or a service, not both."
                raise OneCLIError(msg)
            body = {"service": _check_service(service)}
        else:
            if method is None or not _METHOD_RE.fullmatch(method):
                msg = "check: the method must be letters only, like GET."
                raise OneCLIError(msg)
            if url is None or not _CHECK_URL_RE.match(url) or js_length(url) > _MAX_CHECK_URL:
                msg = "check: the url must be a full http or https address."
                raise OneCLIError(msg)
            body = {"method": method.upper(), "url": url}
            if service_id is not None:
                if not 0 < js_length(service_id) <= _MAX_SERVICE_ID:
                    msg = "check: serviceId must be a service's id, from 1 to 64 characters."
                    raise OneCLIError(msg)
                body["serviceId"] = service_id
        try:
            data = await self._http.json(
                "POST",
                "/v2/agent-sessions/me/check",
                body=body,
                timeout=timeout,
                max_retries=max_retries,
            )
        except OneCLIApiError as error:
            if error.status_code != _UNAVAILABLE:
                raise
            return SessionCheckUnknown(decision="unknown", reason=error.reason)
        return decode(SessionCheck, data)

    async def request_service(
        self, name: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> ServiceRequest:
        """Ask for a service this session needs (``onecli request``).

        ``name`` is an app id of the catalogue (``gmail``) or a host
        (``api.stripe.com``). The answer is ``ready`` when the session has
        it. If not, ``line`` is the one line to send your person as it is,
        ``Tap to add Gmail: <url>``: they open it, add the service, and the
        same calls then work. Nothing waits here: check again later, or just
        make the call.
        """
        checked = await self.check(service=name, timeout=timeout, max_retries=max_retries)
        if isinstance(checked, SessionCheckUnknown):
            return ServiceRequest(ready=False, url=None, app=None, line=None)
        # Read with defaults: an answer read loosely can lack a field.
        ready = getattr(checked, "decision", None) in _READY
        found = getattr(checked, "app", None)
        app = found.model_copy(deep=True) if isinstance(found, SessionCheckApp) else None
        url = getattr(checked, "url", None)
        line = None
        if not ready and url is not None:
            line = f"Tap to add {name if app is None else app.name}: {url}"
        return ServiceRequest(ready=ready, url=url, app=app, line=line)

    async def end(self, *, timeout: float | None = None, max_retries: int | None = None) -> None:
        """End this session.

        Its token stops working at once for new requests. A connection already
        open stops on its next request. Everything else the session has open
        is closed: a response still streaming, a WebSocket, a tunnel, a
        database connection. Closing starts within 10 seconds, or within 70
        seconds if the gateway could not be told. A response still streaming
        arrives broken, not whole. One that ends within a second of starting
        may still arrive whole. A database statement in flight is cancelled.

        Safe to call twice, and a session that is already over counts as done.
        A paused session is not over: this raises its 401 ``session_paused``.
        A server that does not know the token raises too: it cannot say the
        session ended.
        """
        async with self._lock:
            if self._ended:
                return
            await async_end_own_session(self._http, timeout=timeout, max_retries=max_retries)
            self._ended = True


class AsyncOneCLIIdentity(_AsyncPart):
    """The identity part: what code can do with a machine's auth key or a device key.

    It starts agent sessions on the vaults its identity reaches, and reads,
    changes and ends the ones it started. It reads those vaults, their
    services and their sources, never a value. It can manage nothing: no
    vault, no service, no key, and nothing that waits on a person.

    Keep the key beside your own code. It never goes into a sandbox: the
    sandbox gets the session's ``env``, which holds the session's token only.
    Close it with ``aclose()`` or ``async with`` when done.
    """

    vaults: AsyncVaultReads
    services: AsyncServiceReads
    agent_sessions: AsyncAgentSessions[Literal[True]]
    signups: AsyncSignups
    """The sign-up this key was made by, for a key ``OneCLI.signup`` answered."""

    def __init__(
        self,
        *,
        auth_key: str | None = None,
        url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        on_response: ResponseHook | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        """The identity part.

        ``auth_key`` is a machine's auth key (``oc_auth_...``) or a device
        key (``oc_device_...``, made by ``onecli login``) and falls back to
        ``ONECLI_AUTH_KEY``. A device key that may manage acts as its person
        on these calls, and a use-only one as its device. ``url`` falls back
        to ``ONECLI_URL``, ``ONECLI_API_HOST``, then ``https://api.onecli.sh``.
        The other settings are the owner part's (see :class:`AsyncOneCLI`).
        """
        # As the other parts do: into a Secret at once, and the plain name is dropped.
        secret, wrong = _held(auth_key, "ONECLI_AUTH_KEY")
        del auth_key
        if wrong is not None:
            msg = f"auth_key must be a str, not {wrong}."
            raise OneCLIError(msg)
        assert_auth_key(secret)
        base = _setting(url, _env("ONECLI_URL"), _env("ONECLI_API_HOST"), default=DEFAULT_URL)
        self._http = AsyncHttp(
            base,
            secret,
            timeout=DEFAULT_TIMEOUT if timeout is None else timeout,
            max_retries=DEFAULT_MAX_RETRIES if max_retries is None else max_retries,
            on_response=on_response,
            http_client=http_client,
        )
        self.vaults = AsyncVaultReads(self._http)
        self.services = AsyncServiceReads(self._http)
        self.agent_sessions = AsyncAgentSessions(self._http, vault_optional=True)
        self.signups = AsyncSignups(self._http)

    async def me(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> IdentitySelf:
        """This identity (a machine or a device), its organization and its key.

        With the key's end date, never the key itself. The vaults it reaches
        are listed by ``vaults.list()``.
        """
        data = await self._http.json(
            "GET", "/v2/identity", timeout=timeout, max_retries=max_retries
        )
        return decode(IdentitySelf, data)


class AsyncOneCLI(_AsyncPart):
    """The owner part: made with a managing key.

    It manages vaults, their services and secret managers, machines and
    their auth keys, agent sessions and approvals on ``/v2``.
    ``AsyncOneCLI.identity()`` makes the identity part, and
    ``AsyncOneCLI.agent_session()`` a session's own part. Close it with
    ``aclose()`` or ``async with`` when done.
    """

    vaults: AsyncVaults
    services: AsyncServices
    sources: AsyncSources
    agent_sessions: AsyncAgentSessions
    approvals: AsyncApprovals
    keys: AsyncKeys
    machines: AsyncMachines
    auth_keys: AsyncAuthKeys
    org_rules: AsyncOrgRules
    org_mcp_apps: AsyncOrgMcpApps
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
            key: A managing key (``oc_key_...``), a device key
                (``oc_device_...``) or an older API key (``oc_...``). Falls
                back to ``ONECLI_API_KEY``. An agent session's token and a
                machine's auth key are refused.
            url: The API's base URL. Falls back to ``ONECLI_URL``, then
                ``https://api.onecli.sh``.
            timeout: Seconds one try of a call may take. Default 10.
            max_retries: How often a call that failed is tried again, when
                trying again is safe. Default 2; 0 turns it off. A call that
                could do its work twice, such as ``agent_sessions.create`` or
                ``auth_keys.create``, is tried again only when the server was
                too busy to start it (429).
            on_response: Called after every try with a :class:`ResponseInfo`:
                the method, the path, the status (None when no answer came),
                the request id, the try's number and how long it took. Never a
                header or a body, so no secret passes through it. What it
                raises is ignored.
            http_client: An ``httpx2.AsyncClient`` of your own, for proxies or
                certificates. It stays yours to close.
        """
        # The key goes into a Secret at once and its plain name is dropped: a
        # traceback can show a frame's values. One that is not a str (bytes,
        # say) is refused here, after its name is dropped, and never read.
        secret, wrong = _held(key, "ONECLI_API_KEY")
        del key
        if wrong is not None:
            msg = f"key must be a str, not {wrong}."
            raise OneCLIError(msg)
        assert_owner_key(secret)
        base = _setting(url, _env("ONECLI_URL"), default=DEFAULT_URL)
        self._http = AsyncHttp(
            base,
            secret,
            timeout=DEFAULT_TIMEOUT if timeout is None else timeout,
            max_retries=DEFAULT_MAX_RETRIES if max_retries is None else max_retries,
            on_response=on_response,
            http_client=http_client,
        )
        self.vaults = AsyncVaults(self._http)
        self.services = AsyncServices(self._http)
        self.sources = AsyncSources(self._http)
        self.agent_sessions = AsyncAgentSessions(self._http)
        self.approvals = AsyncApprovals(self._http)
        self.keys = AsyncKeys(self._http)
        self.machines = AsyncMachines(self._http)
        self.auth_keys = AsyncAuthKeys(self._http)
        self.org_rules = AsyncOrgRules(self._http)
        self.org_mcp_apps = AsyncOrgMcpApps(self._http)
        self.activity = AsyncActivities(self._http)

    identity: ClassVar[type[AsyncOneCLIIdentity]] = AsyncOneCLIIdentity
    """The identity part, with a machine's auth key, a device key or ONECLI_AUTH_KEY.

    The class itself, so no frame of the SDK holds the auth key under a plain
    name while it is checked.
    """

    agent_session: ClassVar[type[AsyncOneCLIAgentSession]] = AsyncOneCLIAgentSession
    """An agent session's own part, with the session's token or ONECLI_AGENT_TOKEN.

    The class itself, so no frame of the SDK holds the token under a plain
    name while it is checked.
    """

    @staticmethod
    async def signup(
        *,
        computer: Computer,
        name: str | None = None,
        kind: str | None = None,
        services: Sequence[str] | None = None,
        email: str | None = None,
        use_only: bool = False,
        url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        on_response: ResponseHook | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> StartedSignup:
        """Start a sign-up, with no key: for an agent that has no account and no key.

        As ``onecli signup`` does. ``computer`` says what you run on:
        ``"person"`` (a person's computer: the key is a device key,
        ``oc_device_...``) or ``"agent"`` (a computer of your own: the key
        is a machine's auth key, ``oc_auth_...``). The answer holds the key,
        shown once: store it first. Then give your person ``claim_url`` and
        ``code`` together. When they claim, the same key works in their
        organization. Read the sign-up with
        ``OneCLI.identity(auth_key=key).signups.me()``. When its
        ``replace_key`` is true, the person chose the other kind of key: call
        ``signups.replace_key()``, store the new key and drop the old one.

        ``name`` is what this computer is called, ``kind`` which agent you
        are (claude, codex), ``services`` the app ids or hosts you need your
        person to connect, and ``email`` your person's address, only if they
        gave it to you. ``use_only=True`` asks that the key never manage
        OneCLI. ``url`` falls back to ``ONECLI_URL``, ``ONECLI_API_HOST``,
        then ``https://api.onecli.sh``.

        Sent once, or again only when the server was too busy to start it
        (429): a second try could make a second sign-up.
        """
        base = _setting(url, _env("ONECLI_URL"), _env("ONECLI_API_HOST"), default=DEFAULT_URL)
        return await async_start_signup(
            computer=computer,
            name=name,
            kind=kind,
            services=services,
            email=email,
            use_only=use_only,
            base_url=base,
            timeout=DEFAULT_TIMEOUT if timeout is None else timeout,
            max_retries=DEFAULT_MAX_RETRIES if max_retries is None else max_retries,
            on_response=on_response,
            http_client=http_client,
        )

    async def skill(self, *, timeout: float | None = None, max_retries: int | None = None) -> str:
        """The OneCLI skill for agents, as markdown.

        A short page that tells an agent what OneCLI is, how to call an API
        through the gateway, and what to do when a call is held. The same text
        for every caller. Needs no key.
        """
        return await self._http.text(
            "GET", "/v2/skill", anonymous=True, timeout=timeout, max_retries=max_retries
        )

    async def health(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> Health:
        """Whether the API is up, and its version. Needs no key."""
        data = await self._http.json(
            "GET", "/v2/health", anonymous=True, timeout=timeout, max_retries=max_retries
        )
        return decode(Health, data)
