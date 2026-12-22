"""An agent session whose token you hold, with what a sandbox needs to use it.

``AsyncSandboxSession`` is what ``OneCLIAgentSession.sandbox()`` answers.
``AsyncAgentSession`` is a session that was just started, with its token shown
once: what ``agent_sessions.create`` answers.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NoReturn, Self, cast

from onecli._async._io import Lock, shielded
from onecli._errors import OneCLIApiError
from onecli._session_env import SETUP_COMMAND, allow_hosts_for, build_session_env, gateway_base_url
from onecli._wire import Secret
from onecli.types import (
    AgentSessionService,
    AgentSessionStartedBy,
    AgentSessionStatus,
    AgentSessionVault,
    SessionGateway,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from types import TracebackType

    from onecli._async._http import AsyncHttp

__all__ = [
    "AsyncAgentSession",
    "AsyncSandboxSession",
    "async_end_own_session",
    "async_own_ender",
]

_UNAUTHENTICATED = 401
_PAUSED = "session_paused"
_OVER = "session_over"
_NOT_KNOWN = "The server does not know this token, so the SDK cannot tell that the session ended."


async def async_end_own_session(
    http: AsyncHttp, *, timeout: float | None = None, max_retries: int | None = None
) -> None:
    """DELETE /v2/agent-sessions/me, with the session's own token as the bearer.

    Done on the API's 2xx and on its 401 ``session_over``: the API then says
    itself that the session is over. Nothing else is done. A paused session
    (401 ``session_paused``) is not over: the same token works again when the
    person who started it can use the vault again, so that 401 is passed on.
    Any other 401 is raised with what it means: a server that does not know
    the token (a wrong ``ONECLI_URL``, or a proxy answering for it) says
    nothing about the session, which may live on.
    """
    try:
        await http.json("DELETE", "/v2/agent-sessions/me", timeout=timeout, max_retries=max_retries)
    except OneCLIApiError as error:
        if error.status_code != _UNAUTHENTICATED or error.code == _PAUSED:
            raise
        if error.code == _OVER:
            return
        msg = f"{error.reason} {_NOT_KNOWN}"
        raise OneCLIApiError(
            msg,
            url=error.url,
            status_code=error.status_code,
            code=error.code,
            details=error.details,
            request_id=error.request_id,
            retry_after=error.retry_after,
        ) from None


def async_own_ender(http: AsyncHttp, token: Secret) -> Callable[[], Awaitable[None]]:
    """The ``end`` of a session that ends itself with its own token.

    Each call opens a transport with ``http``'s settings and closes it, so it
    works after the client that made the session was closed.
    """

    async def end() -> None:
        own = http.with_bearer(token)
        try:
            await async_end_own_session(own)
        finally:
            await own.aclose()

    return end


class AsyncSandboxSession:
    """An agent session and its token, ready for a sandbox.

    The token never shows in ``repr()``, ``str()``, ``vars()`` or a pickle:
    read ``token`` or ``env`` to hand it to the sandbox, and do not log them.
    The server's values are checked when ``env``, ``allow_hosts`` or
    ``base_url`` reads them, so a bad answer never costs you a token that is
    shown once.
    """

    id: str
    name: str
    vault_id: str
    expires_at: str | None
    """ISO 8601. When the session ends by itself. None: only when it is ended."""

    def __init__(
        self,
        *,
        session_id: str,
        name: str,
        vault_id: str,
        expires_at: str | None,
        gateway: object,
        token: Secret,
        api_url: str,
        home: str,
        end: Callable[[], Awaitable[None]],
    ) -> None:
        """Made by the SDK. ``home`` must already be checked."""
        self.id = session_id
        self.name = name
        self.vault_id = vault_id
        self.expires_at = expires_at
        # A copy no one else holds. An answer with no gateway makes an empty one
        # here: `env` then says why it cannot be used.
        self._gateway = (
            gateway.model_copy(deep=True)
            if isinstance(gateway, SessionGateway)
            else SessionGateway.model_construct()
        )
        self._token = token
        self._api_url = api_url
        self._home = home
        self._end = end
        self._ended = False
        self._lock = Lock()

    @property
    def gateway(self) -> SessionGateway:
        """Where the sandbox sends its calls. A copy: changing it changes nothing here."""
        return self._gateway.model_copy(deep=True)

    @property
    def token(self) -> str:
        """The session's token (``oc_agent_...``). Do not log it."""
        return self._token.reveal()

    @property
    def env(self) -> dict[str, str]:
        """The environment for the sandbox.

        The proxy settings, where the certificate files will be, and the
        token. Pass it when you create the sandbox, then run ``setup_command``
        once. Do not log it. A new copy each time: the token is never kept in
        it on the session, so ``vars()`` cannot show it.
        """
        return build_session_env(
            token=self._token,
            session_id=self.id,
            vault_id=self.vault_id,
            gateway=self._gateway,
            api_url=self._api_url,
            home=self._home,
        )

    @property
    def setup_command(self) -> str:
        """One shell line to run once in the sandbox, after it started with ``env``.

        It writes the certificate files. It holds no secret, and running it
        twice is safe. Until it has run, every HTTPS call in the sandbox fails
        with a certificate error. For a call that takes a list of arguments:
        ``["sh", "-c", session.setup_command]``.
        """
        return SETUP_COMMAND

    @property
    def allow_hosts(self) -> list[str]:
        """The hosts the sandbox must reach: the gateway and the API.

        Enough for an egress allow list.
        """
        return allow_hosts_for(self._api_url, self._gateway)

    def base_url(self, host: str) -> str:
        """A base URL on the gateway for one API's host, for a client that cannot use a proxy.

        ``session.base_url("api.example.com")``. The client must send the
        session's token as ``Authorization: Bearer``. It needs no certificate
        and no setup command, and ``env`` lets a call to it skip the proxy.
        """
        return gateway_base_url(self._gateway, host)

    async def end(self) -> None:
        """End the session.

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
        After a failure, calling it again tries again.
        """
        async with self._lock:
            if self._ended:
                return
            await self._end()
            self._ended = True

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(id={self.id!r}, name={self.name!r}, "
            f"vault_id={self.vault_id!r}, expires_at={self.expires_at!r}, "
            f"gateway={self._gateway!r}, token='[redacted]')"
        )

    def __str__(self) -> str:
        return f"{type(self).__name__}({self.id})"

    def __reduce__(self) -> NoReturn:
        msg = "An agent session cannot be pickled: it holds a token."
        raise TypeError(msg)


def _models(value: object) -> list[AgentSessionService]:
    """The services of a loosely read answer: the ones that were read into the model."""
    if not isinstance(value, list):
        return []
    return [
        row.model_copy(deep=True)
        for row in cast("list[object]", value)
        if isinstance(row, AgentSessionService)
    ]


class AsyncAgentSession(AsyncSandboxSession):
    """A started agent session with its token, and the one call that ends it.

    The token is shown once, here. It never shows in ``repr()``, ``str()`` or
    ``vars()``: read ``token`` or ``env`` to hand it to the sandbox, and do
    not log them. Hold the session with ``async with`` to end it when the
    work is done.
    """

    vault: AgentSessionVault | None
    """The session's vault: its id, name and picture."""
    kind: str | None
    provider: str | None
    runtime: str | None
    status: AgentSessionStatus | str
    started_by: AgentSessionStartedBy | None
    """Who started it and how. None: the server did not say."""
    services: list[AgentSessionService]
    """What the session was given when it started. Never a value."""
    service_count: int
    request_count: int
    """How many requests the session has sent through the gateway, whatever was decided.

    Counted up to 1000.
    """
    request_count_capped: bool
    """True: the session sent more than ``request_count`` says."""
    created_at: str
    ended_at: str | None
    last_used_at: str | None

    def __init__(
        self,
        started: object,
        *,
        api_url: str,
        home: str,
        end: Callable[[], Awaitable[None]],
    ) -> None:
        """Made by the SDK from the server's answer. ``home`` must already be checked."""
        # Read with defaults: an answer read loosely can lack a field. An answer
        # with no gateway still makes a session that can be ended.
        super().__init__(
            session_id=getattr(started, "id", ""),
            name=getattr(started, "name", ""),
            vault_id=getattr(started, "vault_id", ""),
            expires_at=getattr(started, "expires_at", None),
            gateway=getattr(started, "gateway", None),
            token=Secret(getattr(started, "token", "")),
            api_url=api_url,
            home=home,
            end=end,
        )
        vault = getattr(started, "vault", None)
        started_by = getattr(started, "started_by", None)
        self.vault = vault.model_copy(deep=True) if isinstance(vault, AgentSessionVault) else None
        self.kind = getattr(started, "kind", None)
        self.provider = getattr(started, "provider", None)
        self.runtime = getattr(started, "runtime", None)
        self.status = getattr(started, "status", "live")
        self.started_by = (
            started_by.model_copy(deep=True)
            if isinstance(started_by, AgentSessionStartedBy)
            else None
        )
        self.services = _models(getattr(started, "services", None))
        self.service_count = getattr(started, "service_count", len(self.services))
        self.request_count = getattr(started, "request_count", 0)
        self.request_count_capped = getattr(started, "request_count_capped", False)
        self.created_at = getattr(started, "created_at", "")
        self.ended_at = getattr(started, "ended_at", None)
        self.last_used_at = getattr(started, "last_used_at", None)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        # Runs to its end when the block was cancelled too: a session left
        # behind works until it expires. The call has its own deadline.
        with shielded():
            try:
                await self.end()
            except Exception:
                # A failed end is raised only when the block itself did not
                # raise. The block's own error, a cancel too, always wins, and
                # the failed end is dropped. Call end() yourself to hear of it.
                if exc is None:
                    raise

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(id={self.id!r}, name={self.name!r}, "
            f"vault_id={self.vault_id!r}, kind={self.kind!r}, provider={self.provider!r}, "
            f"runtime={self.runtime!r}, status={self.status!r}, "
            f"service_count={self.service_count!r}, created_at={self.created_at!r}, "
            f"expires_at={self.expires_at!r}, gateway={self._gateway!r}, token='[redacted]')"
        )
