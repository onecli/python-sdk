"""The three parts of the client: the owner part, the identity part and a session's own part."""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING, ClassVar, Final, Literal, NoReturn, Self, cast, overload

from onecli._async import _io
from onecli._async._agent_session import (
    AsyncSandboxSession,
    async_end_own_session,
    async_own_ender,
)
from onecli._async._http import AsyncHttp
from onecli._async._io import Lock
from onecli._async._resources import (
    AsyncAccessRequests,
    AsyncActivities,
    AsyncAgentSessions,
    AsyncApprovals,
    AsyncAuthKeys,
    AsyncIdentities,
    AsyncKeys,
    AsyncOrgRules,
    AsyncServiceReads,
    AsyncServices,
    AsyncVaultReads,
    AsyncVaults,
    async_paginate,
)
from onecli._async._session_request import AsyncAgentSessionRequest, async_start_session_request
from onecli._errors import OneCLIApiError, OneCLIError
from onecli._js import JS_SPACE_CLASS, js_length, js_trim
from onecli._keys import (
    assert_auth_key,
    assert_owner_key,
    assert_session_token,
    blank_is_empty,
    is_text,
)
from onecli._lifetime import MAX_TTL_SECONDS
from onecli._retry import DEFAULT_MAX_RETRIES
from onecli._session_env import DEFAULT_HOME, check_home
from onecli._wire import (
    DEFAULT_TIMEOUT,
    DEFAULT_URL,
    ResponseHook,
    Secret,
    check_wait,
    decode,
    seg,
)
from onecli.types import (
    AccessRequest,
    AgentSessionSelf,
    Health,
    IdentitySelf,
    OwnService,
    Page,
    SessionCheck,
    SessionCheckUnknown,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from types import TracebackType

    import httpx2

__all__ = ["AsyncOneCLI", "AsyncOneCLIAgentSession", "AsyncOneCLIIdentity"]

_METHOD_RE: Final = re.compile(r"[A-Za-z]{1,16}")
# JavaScript's /^https?:\/\/[^\s/?#]+/i: ASCII letters in either case, its own spaces.
_CHECK_URL_RE: Final = re.compile(rf"[Hh][Tt][Tt][Pp][Ss]?://[^{JS_SPACE_CLASS}/?#]+")
_MAX_CHECK_URL: Final = 8192
_UNAVAILABLE: Final = 503
_TOO_MANY: Final = 429
# How often wait_for_request reads the request, and how long it waits unless
# told otherwise: 15 minutes, as `onecli request` does.
_REQUEST_POLL_MS: Final = 3_000
_REQUEST_WAIT_SECONDS: Final = 900.0
_SERVICE_MAX: Final = 255
_MORE_SECONDS_MIN: Final = 60
_REASON_MAX: Final = 500
_PENDING: Final = "pending"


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


class AsyncOneCLIAgentSession:
    """An agent session's own part: what an agent can do with its session's token.

    It sees the services the session was given, never a value. It can ask a
    person for one more service or for more time, and it can end itself. It
    can never start, change or extend a session. Close it with ``aclose()``
    or ``async with`` when done: closing does not end the session.
    """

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

    async def check(
        self,
        method: str,
        url: str,
        *,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> SessionCheck | SessionCheckUnknown:
        """Ask what would happen to one call, without sending it (``onecli check``).

        ``decision`` is ``no_service`` when the call would go out with no
        credential, and ``code`` then says why. ``not_in_session``: the vault
        has a service for it that the session was not given, ``service.id``
        names it, and ``request(service=...)`` asks for it.
        ``permission_not_set`` or ``permission_never``: the session has the
        service, and only a person can change what agents may do with it.
        When the server cannot tell (503), the answer is
        ``decision="unknown"``.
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
                "/v2/agent-sessions/me/check",
                body={"method": method.upper(), "url": url},
                timeout=timeout,
                max_retries=max_retries,
            )
        except OneCLIApiError as error:
            if error.status_code != _UNAVAILABLE:
                raise
            return SessionCheckUnknown(decision="unknown", reason=error.reason)
        return decode(SessionCheck, data)

    @overload
    async def request(
        self,
        *,
        service: str,
        more_seconds: None = None,
        reason: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AccessRequest: ...

    @overload
    async def request(
        self,
        *,
        more_seconds: int,
        service: None = None,
        reason: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AccessRequest: ...

    async def request(
        self,
        *,
        service: str | None = None,
        more_seconds: int | None = None,
        reason: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> AccessRequest:
        """Ask this session's person for one more service, or for more time.

        Give exactly one: ``service`` is a service's id, an app's id (like
        ``github``) or a host, and ``more_seconds`` is how much longer the
        session should run, 60 seconds to 90 days. ``reason`` is shown to
        the person as plain text, 500 characters at most. Show them the
        answer's ``url``, then follow it with ``wait_for_request``. Asking
        for the same thing again while the first request waits answers the
        first one. It never asks for a key, and a person answers it: the
        session cannot.

        Sent once, or again only when the server was too busy to start it
        (429): the server takes no Idempotency-Key here.
        """
        wanted = js_trim(service) if isinstance(service, str) else None
        if (wanted is None) == (more_seconds is None):
            msg = "request: ask for a service or for more_seconds, and not both."
            raise OneCLIError(msg)
        if wanted is not None and not 0 < js_length(wanted) <= _SERVICE_MAX:
            msg = (
                "request: name a service by its id, an app like github or a host "
                "like api.example.com."
            )
            raise OneCLIError(msg)
        if more_seconds is not None and (
            type(more_seconds) is not int
            or not _MORE_SECONDS_MIN <= more_seconds <= MAX_TTL_SECONDS
        ):
            msg = (
                "request: more_seconds must be a whole number of seconds from "
                f"{_MORE_SECONDS_MIN} to {MAX_TTL_SECONDS} (90 days)."
            )
            raise OneCLIError(msg)
        said = cast("object", reason)
        if said is not None and not (isinstance(said, str) and 0 < js_length(said) <= _REASON_MAX):
            msg = "request: the reason must be 1 to 500 characters, or left out."
            raise OneCLIError(msg)
        body: dict[str, object] = (
            {"moreSeconds": more_seconds} if wanted is None else {"service": wanted}
        )
        if reason is not None:
            body["reason"] = reason
        data = await self._http.json(
            "POST", "/v2/access-requests", body=body, timeout=timeout, max_retries=max_retries
        )
        return decode(AccessRequest, data)

    async def get_request(
        self, request_id: str, *, timeout: float | None = None, max_retries: int | None = None
    ) -> AccessRequest:
        """One of this session's own access requests, with its state."""
        data = await self._http.json(
            "GET",
            f"/v2/access-requests/{seg(request_id)}",
            timeout=timeout,
            max_retries=max_retries,
        )
        return decode(AccessRequest, data)

    async def wait_for_request(
        self,
        request_id: str,
        *,
        timeout_seconds: float | None = None,
    ) -> AccessRequest:
        """Read an access request every 3 seconds until a person has answered it.

        Answers the request once its ``status`` is no longer ``pending``, or
        as it is, still ``pending``, when ``timeout_seconds`` (default 900, as
        ``onecli request``) has passed. It never raises for ``denied`` or
        ``expired``: read ``status``. A read the server was too busy for
        (429) waits as long as the server says and goes on, and any other
        failure is raised. Each read uses the client's own ``timeout`` and
        ``max_retries``.
        Cancel the call to stop waiting sooner.
        """
        seconds = check_wait(
            _REQUEST_WAIT_SECONDS if timeout_seconds is None else timeout_seconds,
            "wait_for_request: timeout_seconds",
        )
        # Read here, not bound at import, so a test can hand in its own clock.
        clock = _io.REAL_CLOCK
        deadline = clock.now() + seconds * 1000
        poll_every_ms = float(_REQUEST_POLL_MS)
        while True:
            found: AccessRequest | None = None
            try:
                found = await self.get_request(request_id)
            except OneCLIApiError as error:
                # Too many reads: wait as long as the server says, and go on.
                if error.status_code != _TOO_MANY:
                    raise
                poll_every_ms = max(poll_every_ms, (error.retry_after or 0) * 1000.0)
            else:
                if getattr(found, "status", None) != _PENDING:
                    return found
            left = deadline - clock.now()
            if left <= 0:
                if found is not None:
                    return found
                msg = "The wait for the access request ended before the server answered a read."
                raise OneCLIError(msg)
            await clock.sleep(min(poll_every_ms, left))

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

    async def aclose(self) -> None:
        """Close the connection pool, unless you gave it. The session is not ended."""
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
        msg = "A OneCLI client cannot be pickled: it holds a token."
        raise TypeError(msg)


class AsyncOneCLIIdentity:
    """The identity part: what code can do with an identity's auth key.

    It starts agent sessions on the vaults its identity reaches, and reads,
    changes and ends the ones it started. It reads those vaults, their
    services and their sources, never a value. It can manage nothing: no
    vault, no service, no key, and nothing that waits on a person.

    Keep the auth key beside your own code. It never goes into a sandbox: the
    sandbox gets the session's ``env``, which holds the session's token only.
    Close it with ``aclose()`` or ``async with`` when done.
    """

    vaults: AsyncVaultReads
    services: AsyncServiceReads
    agent_sessions: AsyncAgentSessions[Literal[True]]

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

        ``auth_key`` is the identity's auth key (``oc_auth_...``) and falls
        back to ``ONECLI_AUTH_KEY``. ``url`` falls back to ``ONECLI_URL``,
        ``ONECLI_API_HOST``, then ``https://api.onecli.sh``. The other
        settings are the owner part's (see :class:`AsyncOneCLI`).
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

    async def me(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> IdentitySelf:
        """This identity, its organization and the auth key that called.

        With the key's end date, never the key itself. The vaults it reaches
        are listed by ``vaults.list()``.
        """
        data = await self._http.json(
            "GET", "/v2/identity", timeout=timeout, max_retries=max_retries
        )
        return decode(IdentitySelf, data)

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
        msg = "A OneCLI client cannot be pickled: it holds a key."
        raise TypeError(msg)


class AsyncOneCLI:
    """The owner part: made with a managing key.

    It manages vaults, their services, identities and their auth keys, agent
    sessions, access requests and approvals on ``/v2``.
    ``AsyncOneCLI.identity()`` makes the identity part, and
    ``AsyncOneCLI.agent_session()`` a session's own part. Close it with
    ``aclose()`` or ``async with`` when done.
    """

    vaults: AsyncVaults
    services: AsyncServices
    agent_sessions: AsyncAgentSessions
    access_requests: AsyncAccessRequests
    approvals: AsyncApprovals
    keys: AsyncKeys
    identities: AsyncIdentities
    auth_keys: AsyncAuthKeys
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
            key: A managing key (``oc_key_...``) or an older API key
                (``oc_...``). Falls back to ``ONECLI_API_KEY``. An agent session's
                token and an identity's auth key are refused.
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
        self.agent_sessions = AsyncAgentSessions(self._http)
        self.access_requests = AsyncAccessRequests(self._http)
        self.approvals = AsyncApprovals(self._http)
        self.keys = AsyncKeys(self._http)
        self.identities = AsyncIdentities(self._http)
        self.auth_keys = AsyncAuthKeys(self._http)
        self.org_rules = AsyncOrgRules(self._http)
        self.activity = AsyncActivities(self._http)

    identity: ClassVar[type[AsyncOneCLIIdentity]] = AsyncOneCLIIdentity
    """The identity part, with the identity's auth key or ONECLI_AUTH_KEY.

    The class itself, so no frame of the SDK holds the auth key under a plain
    name while it is checked.
    """

    agent_session: ClassVar[type[AsyncOneCLIAgentSession]] = AsyncOneCLIAgentSession
    """An agent session's own part, with the session's token or ONECLI_AGENT_TOKEN.

    The class itself, so no frame of the SDK holds the token under a plain
    name while it is checked.
    """

    @staticmethod
    async def request_session(
        *,
        name: str | None = None,
        runtime: str | None = None,
        kind: str | None = None,
        home: str | None = None,
        url: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        on_response: ResponseHook | None = None,
        http_client: httpx2.AsyncClient | None = None,
    ) -> AsyncAgentSessionRequest:
        """Ask a person to start an agent session, with no key.

        As ``onecli connect`` with no token does. Show your person
        ``verification_url`` and ``user_code`` together. They sign in, check
        that the page shows the code (or type it, if they opened the page
        without the link), pick a vault and its services, and approve. Then
        ``wait()`` answers the session with its token, once. Nothing here
        decides what the session may use: the person does. ``name``,
        ``runtime`` and ``kind`` are labels only. ``home`` is the folder in
        the sandbox for the certificate files, default ``/tmp/onecli``.
        ``url`` falls back to ``ONECLI_URL``, ``ONECLI_API_HOST``, then
        ``https://api.onecli.sh``.

        Sent once, or again only when the server was too busy to start it
        (429): a second try could start a second request.
        """
        sandbox_home = check_home(DEFAULT_HOME if home is None else home)
        base = _setting(url, _env("ONECLI_URL"), _env("ONECLI_API_HOST"), default=DEFAULT_URL)
        return await async_start_session_request(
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
        msg = "A OneCLI client cannot be pickled: it holds a key."
        raise TypeError(msg)
