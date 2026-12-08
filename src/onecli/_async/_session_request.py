"""An agent session request: a place with no token asks a person to start a session.

The person approves it with a code and picks the vault, the services and the
end date. ``OneCLI.request_session`` starts one, and ``wait()`` polls until
the person has decided, the way ``onecli connect`` with no token does. The
port of node-sdk's agent session request.
"""

from __future__ import annotations

import math
import re
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final, NoReturn, cast

from onecli._async import _io
from onecli._async._agent_session import AsyncAgentSession, async_own_ender
from onecli._async._http import AsyncHttp
from onecli._async._io import Lock
from onecli._errors import OneCLIApiError, OneCLIError
from onecli._url import parse_http_url
from onecli._wire import HiddenBody, Secret, decode, seg
from onecli.types._openapi import CollectedAgentSessionRequest

if TYPE_CHECKING:
    import httpx2

    from onecli._async._io import Clock
    from onecli._wire import ResponseHook

__all__ = ["AsyncAgentSessionRequest", "async_start_session_request"]

# The server's interval when it gives none that can be used, as `onecli connect` does.
_DEFAULT_INTERVAL_SECONDS: Final = 5
# How much longer to wait after slow_down, when the server sends no Retry-After.
_SLOW_DOWN_SECONDS: Final = 5
# How long a request lasts, when the server's expiresAt cannot be read.
_DEFAULT_LIFETIME_MS: Final = 15 * 60_000
_ID_RE: Final = re.compile(r"[A-Za-z0-9_-]{1,64}")
# The code a person types: letters, digits and dashes only, so it is safe to print.
_USER_CODE_RE: Final = re.compile(r"[A-Za-z0-9-]{1,32}")
# Visible ASCII only: no space, no control character, so the link is safe to print.
_PRINTABLE_RE: Final = re.compile(r"[\x21-\x7e]{1,2048}")
_TOO_MANY: Final = 429

_ENDED: Final = (
    "The agent session request ended before anyone approved it. "
    "Start a new one with OneCLI.request_session()."
)
# For a 401: the poll sends the id and token the server gave, so the server
# no longer has the request.
_GONE: Final = (
    "This agent session request is over, and the server no longer has it. "
    "Start a new one with OneCLI.request_session()."
)
_UNAUTHENTICATED: Final = 401
# Neither call is ever sent again, so a lost answer leaves the caller not knowing.
_REQUEST_LOST: Final = (
    "The call may have run: a request may have started. No session starts from it "
    "unless a person approves it, and it ends by itself after 15 minutes."
)
_POLL_LOST: Final = (
    "The call may have run: the session may have started, with its token in the "
    "answer that was lost. Call wait() again. If the session started, a person finds "
    'it with agent_sessions.list(q=name, status="live") and ends it with '
    "agent_sessions.end(id)."
)


def _text(data: object, name: str) -> str | None:
    """A non-empty string field of a JSON object, or None."""
    value = cast("dict[str, object]", data).get(name) if isinstance(data, dict) else None
    return value if isinstance(value, str) and value else None


def _take_secret(data: object, name: str) -> Secret | None:
    """Take a non-empty string field out of a JSON object, into a Secret.

    The object no longer holds it afterwards, so a traceback that shows the
    object does not show the secret.
    """
    value = cast("dict[str, object]", data).pop(name, None) if isinstance(data, dict) else None
    return Secret(value) if isinstance(value, str) and value else None


def _is_link(value: str | None) -> bool:
    """A plain http or https address: the server's link is shown to a person."""
    if value is None or not _PRINTABLE_RE.fullmatch(value):
        return False
    url = parse_http_url(value)
    return url is not None and not url.has_userinfo


def _interval_of(data: object) -> int:
    """The server's interval in whole seconds, as JavaScript's Number.isInteger reads it."""
    value = cast("dict[str, object]", data).get("interval") if isinstance(data, dict) else None
    if (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and float(value).is_integer()
        and value >= 1
    ):
        return int(value)
    return _DEFAULT_INTERVAL_SECONDS


def _lifetime_ms(expires_at: str) -> float:
    """Milliseconds from now until ``expires_at``. A text that is not a date gives 15 minutes."""
    try:
        ends = datetime.fromisoformat(expires_at)
    except ValueError:
        return _DEFAULT_LIFETIME_MS
    if ends.tzinfo is None:
        ends = ends.replace(tzinfo=UTC)
    return ends.timestamp() * 1000 - time.time() * 1000


class AsyncAgentSessionRequest:
    """A started agent session request.

    Show your person ``verification_url`` and ``user_code`` together: they sign
    in there, check that the page shows the code (or type it, if they opened
    the page without the link), pick a vault and its services, and approve.
    Then ``wait()`` answers the session with its token. The poll
    token that proves this is your request never shows in ``repr()``,
    ``str()``, ``vars()`` or a pickle.
    """

    id: str
    user_code: str
    """The code your person checks, or types. 8 letters in two groups of four."""
    verification_url: str
    """Where your person signs in and checks the code. The link carries it."""
    expires_at: str
    """ISO 8601. The request ends then, approved or not."""
    interval: int
    """Seconds between two polls, as the server asked."""

    def __init__(
        self,
        started: object,
        *,
        poll_token: Secret | None,
        home: str,
        base_url: str,
        timeout: float,
        max_retries: int,
        on_response: ResponseHook | None,
        http_client: httpx2.AsyncClient | None,
        clock: Clock,
    ) -> None:
        """Made by ``OneCLI.request_session``. ``home`` must already be checked."""
        request_id = _text(started, "id")
        user_code = _text(started, "userCode")
        verification_url = _text(started, "verificationUrl")
        expires_at = _text(started, "expiresAt")
        if (
            request_id is None
            or not _ID_RE.fullmatch(request_id)
            or poll_token is None
            or user_code is None
            or not _USER_CODE_RE.fullmatch(user_code)
            or verification_url is None
            or not _is_link(verification_url)
            or expires_at is None
        ):
            msg = "The server's agent session request answer is not safe to use."
            raise OneCLIError(msg)
        self.id = request_id
        self.user_code = user_code
        self.verification_url = verification_url
        self.expires_at = expires_at
        self.interval = _interval_of(started)
        self._poll_token = poll_token
        self._home = home
        self._base_url = base_url
        self._timeout = timeout
        self._max_retries = max_retries
        self._on_response = on_response
        self._http_client = http_client
        self._clock = clock
        # Time between two polls. It only grows, and the next `wait()` keeps it.
        self._poll_every_ms = self.interval * 1000.0
        # The server says when the request is over. One more interval leaves room
        # for the poll that hears it, so this stop is only a guard.
        self._deadline = clock.now() + _lifetime_ms(expires_at) + self._poll_every_ms
        self._session: AsyncAgentSession | None = None
        self._lock = Lock()

    async def wait(self) -> AsyncAgentSession:
        """Poll until your person decides, and answer the session with its token.

        The token is shown once: store ``session.token`` before anything
        else. ``session.end()`` ends the session with its own token.

        The poll is never sent again after it may have run: the answer shows
        the token once, so a lost answer is not asked for twice.

        Raises ``OneCLIApiError`` when the server ends the request: ``code`` is
        ``access_denied`` (your person said no) or ``expired_token`` (it is
        over). Raises ``OneCLIError`` when the request is over and the server
        no longer has it, or its time passed. After any other error, call
        ``wait()`` again while the request lasts. A second ``wait()`` waits for
        the one that runs, and after the session came, ``wait()`` answers it
        again with no call.
        """
        async with self._lock:
            if self._session is not None:
                return self._session
            http = AsyncHttp(
                self._base_url,
                Secret(""),
                timeout=self._timeout,
                max_retries=self._max_retries,
                on_response=self._on_response,
                http_client=self._http_client,
                clock=self._clock,
            )
            try:
                self._session = await self._poll(http)
            finally:
                await http.aclose()
            return self._session

    async def _poll(self, http: AsyncHttp) -> AsyncAgentSession:
        path = f"/v2/agent-session-requests/{seg(self.id)}/token"
        while True:
            # The first poll waits too: your person needs the time, and the server
            # answers slow_down to a poll that comes too soon.
            left = self._deadline - self._clock.now()
            await self._clock.sleep(max(0.0, min(self._poll_every_ms, left)))
            try:
                data = await http.json(
                    "POST",
                    path,
                    body=HiddenBody({"pollToken": self._poll_token.reveal()}),
                    anonymous=True,
                    if_lost=_POLL_LOST,
                )
            except OneCLIApiError as error:
                retry_after_ms = (error.retry_after or 0) * 1000.0
                if error.code == "slow_down":
                    self._poll_every_ms = max(
                        self._poll_every_ms + _SLOW_DOWN_SECONDS * 1000, retry_after_ms
                    )
                elif error.status_code == _TOO_MANY:
                    self._poll_every_ms = max(self._poll_every_ms, retry_after_ms)
                elif error.status_code == _UNAUTHENTICATED:
                    # "No such request": the server deletes one some time after it
                    # ends, which a computer that slept through the end wakes up to.
                    raise OneCLIError(_GONE) from error
                elif error.code != "authorization_pending":
                    raise
            else:
                return self._session_of(data, http)
            if self._clock.now() >= self._deadline:
                raise OneCLIError(_ENDED)

    def _session_of(self, data: object, http: AsyncHttp) -> AsyncAgentSession:
        """The session the poll collected. Its values are checked when they are read."""
        collected = decode(CollectedAgentSessionRequest, data)
        return AsyncAgentSession(
            collected,
            api_url=http.base_url,
            home=self._home,
            end=async_own_ender(http, Secret(getattr(collected, "token", ""))),
        )

    def __repr__(self) -> str:
        # Read with a default: a traceback can print a request whose making was refused.
        names = ("id", "user_code", "verification_url", "expires_at", "interval")
        shown = ", ".join(f"{name}={getattr(self, name, None)!r}" for name in names)
        return f"{type(self).__name__}({shown})"

    def __str__(self) -> str:
        return f"{type(self).__name__}({getattr(self, 'id', None)})"

    def __reduce__(self) -> NoReturn:
        msg = "An agent session request cannot be pickled: it holds a poll token."
        raise TypeError(msg)


async def async_start_session_request(
    *,
    name: str | None,
    runtime: str | None,
    kind: str | None,
    home: str,
    base_url: str,
    timeout: float,
    max_retries: int,
    on_response: ResponseHook | None,
    http_client: httpx2.AsyncClient | None,
) -> AsyncAgentSessionRequest:
    """POST /v2/agent-session-requests, with no token.

    Sent once, or again only on 429: the server takes no Idempotency-Key here,
    and a second send could start a second request.
    """
    # Read here, not bound at import, so a test can hand in its own clock.
    clock = _io.REAL_CLOCK
    http = AsyncHttp(
        base_url,
        Secret(""),
        timeout=timeout,
        max_retries=max_retries,
        on_response=on_response,
        http_client=http_client,
        clock=clock,
    )
    body: dict[str, object] = {}
    if name is not None:
        body["name"] = name
    if runtime is not None:
        body["runtime"] = runtime
    if kind is not None:
        body["kind"] = kind
    try:
        started = await http.json(
            "POST",
            "/v2/agent-session-requests",
            body=body,
            anonymous=True,
            if_lost=_REQUEST_LOST,
        )
    finally:
        await http.aclose()
    return AsyncAgentSessionRequest(
        started,
        poll_token=_take_secret(started, "pollToken"),
        home=home,
        base_url=http.base_url,
        timeout=timeout,
        max_retries=max_retries,
        on_response=on_response,
        http_client=http_client,
        clock=clock,
    )
