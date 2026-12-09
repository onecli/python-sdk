"""The transport every part shares: one call, tried again when that is safe."""

from __future__ import annotations

import contextlib
import uuid
from dataclasses import dataclass, field
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import TYPE_CHECKING, Final, cast

import httpx2

from onecli._async._io import (
    REAL_CLOCK,
    Clock,
    checkpoint,
    new_client,
    read_chunks,
    try_deadline,
)
from onecli._errors import OneCLIError
from onecli._retry import (
    NoAnswer,
    Outcome,
    StatusAnswer,
    check_max_retries,
    deleted_by_earlier_try,
    may_have_run,
    should_retry,
    wait_ms,
)
from onecli._wire import (
    CLIENT_HEADER,
    CLIENT_VALUE,
    IDEMPOTENCY_HEADER,
    MAX_BODY,
    Method,
    Query,
    ResponseHook,
    ResponseInfo,
    Secret,
    api_error,
    check_idempotency_key,
    check_timeout,
    json_body,
    normalize_base_url,
    parse_json,
    retry_after_of,
    safe_origin,
    unread,
    url_with_query,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["AsyncHttp"]

# Set by the server on the stored answer of an earlier try.
_REPLAYED_HEADER: Final = "idempotent-replayed"
# Fetch's `redirect: "error"`: an answer that sends the call elsewhere is no answer.
_REDIRECTS: Final = frozenset({301, 302, 303, 307, 308})
_NO_CONTENT: Final = 204
_OK_LOW: Final = 200
_OK_HIGH: Final = 299


class _TooLargeError(Exception):
    pass


class _ReadTimeoutError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class _Answer:
    status: int
    headers: httpx2.Headers
    # An answer can hold a token that is shown once: never in a repr.
    text: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class _Body:
    """A request body as bytes. It can hold a secret: never in a repr."""

    data: bytes = field(repr=False)


@dataclass(frozen=True, slots=True)
class _Failed:
    """No answer came, or none the SDK can use. ``final``: no later try can change it."""

    message: str
    final: bool = False


def _lost(message: str, if_lost: str | None) -> str:
    # No answer says nothing about whether the server did the work.
    return message if if_lost is None else f"{message} {if_lost}"


def _no_cookies() -> CookieJar:
    # Like fetch, the client keeps no cookie from one call to the next.
    return CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))


def _with_key(
    headers: Mapping[str, str] | None, idempotency_key: str | None, *, own: bool
) -> dict[str, str]:
    """The call's extra headers, with its Idempotency-Key.

    One key for every try of the call. A key the caller gave wins. ``own``:
    the SDK sends one of its own when the caller gave none.
    """
    extra = dict(headers or {})
    if idempotency_key is not None:
        extra[IDEMPOTENCY_HEADER] = check_idempotency_key(idempotency_key)
    if own and IDEMPOTENCY_HEADER not in extra:
        extra[IDEMPOTENCY_HEADER] = str(uuid.uuid4())
    return extra


class AsyncHttp:
    """The transport shared by every part.

    It holds the bearer in a private slot, so the key or token never shows in
    repr, vars or an error message.
    """

    def __init__(
        self,
        base_url: str,
        bearer: Secret,
        *,
        timeout: float,
        max_retries: int,
        on_response: ResponseHook | None = None,
        http_client: httpx2.AsyncClient | None = None,
        clock: Clock = REAL_CLOCK,
    ) -> None:
        self.base_url: Final = normalize_base_url(base_url)
        self.timeout: Final = check_timeout(timeout)
        self.max_retries: Final = check_max_retries(max_retries)
        if on_response is not None and not callable(on_response):
            msg = "on_response must be callable."
            raise OneCLIError(msg)
        # A client of the old httpx package, or one of the other kind, is a common slip.
        if http_client is not None and not isinstance(
            cast("object", http_client), httpx2.AsyncClient
        ):
            msg = "http_client must be an httpx2.AsyncClient."
            raise OneCLIError(msg)
        self._bearer: Final = bearer
        self._on_response: Final = on_response
        self._clock: Final = clock
        self._owns_client: Final = http_client is None
        self._client: Final = new_client(_no_cookies()) if http_client is None else http_client

    def with_bearer(self, bearer: Secret) -> AsyncHttp:
        """A transport with the same settings and another bearer.

        It works after this one was closed: it uses the caller's client when
        they gave one, and makes its own otherwise. Close it when done.
        """
        return AsyncHttp(
            self.base_url,
            bearer,
            timeout=self.timeout,
            max_retries=self.max_retries,
            on_response=self._on_response,
            http_client=None if self._owns_client else self._client,
            clock=self._clock,
        )

    def reopened(self) -> AsyncHttp:
        """A transport with the same settings and the same bearer.

        It works after this one was closed. Close it when done.
        """
        return self.with_bearer(self._bearer)

    async def aclose(self) -> None:
        """Close the connection pool, unless the caller gave it."""
        if self._owns_client:
            await self._client.aclose()

    def __repr__(self) -> str:
        # Read with a default: a traceback can print a transport whose making was refused.
        return f"AsyncHttp({getattr(self, 'base_url', None)!r})"

    def __reduce__(self) -> tuple[object, ...]:
        msg = "A OneCLI client cannot be pickled: it holds a key."
        raise TypeError(msg)

    @staticmethod
    def _headers(extra: Mapping[str, str] | None, *, has_body: bool) -> dict[str, str]:
        """Every header but the bearer, which ``_once`` adds to the request itself."""
        headers = {"Accept": "application/json", CLIENT_HEADER: CLIENT_VALUE, **(extra or {})}
        if has_body:
            headers["Content-Type"] = "application/json"
        return headers

    async def json(
        self,
        method: Method,
        path: str,
        *,
        query: Query | None = None,
        body: object = None,
        headers: Mapping[str, str] | None = None,
        anonymous: bool = False,
        keyed: bool = False,
        idempotency_key: str | None = None,
        if_lost: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> object:
        """A /v2 call: JSON in, JSON out, the v2 error shape on failure.

        Tried again when that is safe. ``body`` None sends no body. ``keyed``:
        the route takes an Idempotency-Key, so the SDK sends one and the call
        can be tried again without doing its work twice. ``if_lost``: what to
        add to the error when no answer came or the answer cannot be read, for
        a call that is never sent again and may have run. Returns the parsed
        answer, or None for an empty one.
        """
        status, url, text = await self._send(
            method,
            path,
            query=query,
            body=body,
            headers=headers,
            anonymous=anonymous,
            keyed=keyed,
            idempotency_key=idempotency_key,
            if_lost=if_lost,
            timeout=timeout,
            max_retries=max_retries,
        )
        if status == _NO_CONTENT or text == "":
            if if_lost is None:
                return None
            said = "OneCLI answered with no body."
        else:
            try:
                return parse_json(text)
            except ValueError:
                said = "OneCLI answered with a body that is not JSON."
        error = unread(said, url=url, status=status, if_lost=if_lost)
        # The body is not kept in this frame: a traceback can show a frame's values.
        del text
        raise error

    async def text(
        self,
        method: Method,
        path: str,
        *,
        anonymous: bool = False,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> str:
        """A /v2 call that answers text, not JSON. The retries and the errors of ``json``."""
        _, _, text = await self._send(
            method,
            path,
            query=None,
            body=None,
            headers=None,
            anonymous=anonymous,
            keyed=False,
            idempotency_key=None,
            if_lost=None,
            timeout=timeout,
            max_retries=max_retries,
        )
        return text

    async def _send(
        self,
        method: Method,
        path: str,
        *,
        query: Query | None,
        body: object,
        headers: Mapping[str, str] | None,
        anonymous: bool,
        keyed: bool,
        idempotency_key: str | None,
        if_lost: str | None,
        timeout: float | None,
        max_retries: int | None,
    ) -> tuple[int, str, str]:
        """The retry loop.

        One deadline is set at the start, ``timeout`` for each try the call may
        make, and the waits between tries come out of it: a call never takes
        longer than ``timeout x (max_retries + 1)``.

        A DELETE that is sent again and answers 404 is done: see
        ``deleted_by_earlier_try``.
        """
        try_ms = check_timeout(self.timeout if timeout is None else timeout) * 1000
        retries = check_max_retries(self.max_retries if max_retries is None else max_retries)
        # A call that needs a key and has none is refused here: sent, it would
        # come back as a 401 that says nothing about where the key was lost.
        if not anonymous and not self._bearer:
            msg = "No key: pass one to OneCLI(key=...) or set ONECLI_API_KEY."
            raise OneCLIError(msg)
        extra = _with_key(headers, idempotency_key, own=keyed and method == "POST" and retries > 0)
        is_keyed = method == "POST" and IDEMPOTENCY_HEADER in extra
        url = url_with_query(self.base_url, path, query)
        # Nothing that holds a secret stays under a plain name in this frame: a
        # traceback can show a frame's values. A body with a secret comes in a
        # HiddenBody that only `json_body` opens, its bytes go into a _Body, and
        # the bearer is added in `_once`.
        content = None if body is None else _Body(json_body(body))
        sent = self._headers(extra, has_body=content is not None)

        deadline = self._clock.now() + try_ms * (retries + 1)
        attempt = 1
        earlier_try_may_have_run = False
        while True:
            started = self._clock.now()
            limit = max(1.0, min(try_ms, deadline - started))
            result = await self._once(method, url, sent, content, limit, signed=not anonymous)
            if isinstance(result, _Failed) and result.final:
                raise OneCLIError(_lost(result.message, if_lost))
            self._tell(method, path, result, attempt, started)
            if isinstance(result, _Answer):
                outcome: Outcome = StatusAnswer(
                    result.status, result.headers.get(_REPLAYED_HEADER) == "true"
                )
                retry_after = retry_after_of(result.headers.get("retry-after"))
            else:
                outcome = NoAnswer()
                retry_after = None
            # What a DELETE promises is that the thing is gone. So this 404 is
            # the call's success, and it answers as a 204 does.
            if deleted_by_earlier_try(
                method, outcome, earlier_try_may_have_run=earlier_try_may_have_run
            ):
                return _NO_CONTENT, url, ""
            earlier_try_may_have_run = earlier_try_may_have_run or may_have_run(outcome)
            if attempt <= retries and should_retry(
                method=method, keyed=is_keyed, attempt=attempt, outcome=outcome
            ):
                wait = wait_ms(attempt, retry_after, self._clock.random)
                if self._clock.now() + wait < deadline:
                    await self._clock.sleep(wait)
                    attempt += 1
                    continue
            if isinstance(result, _Failed):
                raise OneCLIError(_lost(result.message, if_lost))
            if not _OK_LOW <= result.status <= _OK_HIGH:
                raise api_error(
                    status=result.status,
                    url=url,
                    text=result.text,
                    request_id=result.headers.get("x-request-id"),
                    retry_after=result.headers.get("retry-after"),
                )
            return result.status, url, result.text

    async def _once(
        self,
        method: Method,
        url: str,
        headers: dict[str, str],
        content: _Body | None,
        limit_ms: float,
        *,
        signed: bool,
    ) -> _Answer | _Failed:
        """One try: send, and read the whole body within ``limit_ms``."""
        await checkpoint()
        host = safe_origin(url)
        ends = self._clock.now() + limit_ms
        request = self._client.build_request(
            method,
            url,
            headers=headers,
            content=None if content is None else content.data,
            timeout=limit_ms / 1000,
        )
        if signed:
            request.headers["Authorization"] = f"Bearer {self._bearer.reveal()}"
        reading = False
        try:
            with try_deadline(limit_ms / 1000):
                response = await self._client.send(
                    request, stream=True, auth=None, follow_redirects=False
                )
                try:
                    if response.status_code in _REDIRECTS:
                        return _Failed(f"Could not reach {host}.")
                    reading = True
                    text = await self._read(response, ends)
                    return _Answer(response.status_code, response.headers, text)
                finally:
                    await response.aclose()
        except _TooLargeError:
            return _Failed("OneCLI answered with a body that is too large.", final=True)
        except (TimeoutError, httpx2.TimeoutException, _ReadTimeoutError):
            return _Failed(f"The request to {host} timed out.")
        except httpx2.RequestError:
            if reading:
                return _Failed(f"Reading the answer from {host} failed.")
            return _Failed(f"Could not reach {host}.")

    async def _read(self, response: httpx2.Response, ends: float) -> str:
        """The whole body, at most MAX_BODY bytes, read before the try's time ends."""
        chunks: list[bytes] = []
        size = 0
        async with read_chunks(response) as body:
            async for chunk in body:
                size += len(chunk)
                if size > MAX_BODY:
                    raise _TooLargeError
                chunks.append(chunk)
                # Without an event loop no timer stops a slow read: the clock does.
                if self._clock.now() > ends:
                    raise _ReadTimeoutError
        # As TextDecoder reads it: a BOM is dropped, broken bytes become U+FFFD.
        return b"".join(chunks).decode("utf-8-sig", errors="replace")

    def _tell(
        self, method: Method, path: str, result: _Answer | _Failed, attempt: int, started: float
    ) -> None:
        """Tell ``on_response`` about one try. What it raises is dropped."""
        if self._on_response is None:
            return
        answer = result if isinstance(result, _Answer) else None
        info = ResponseInfo(
            method=method,
            path=path,
            status=None if answer is None else answer.status,
            request_id=None if answer is None else answer.headers.get("x-request-id"),
            attempt=attempt,
            duration_ms=max(0, round(self._clock.now() - started)),
        )
        with contextlib.suppress(Exception):  # A logger must not fail a call.
            self._on_response(info)
