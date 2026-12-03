"""A stub transport for tests: it answers every call and keeps what the SDK sent.

The twin of node-sdk's ``test/helpers/record.ts``. The parts that differ
between the async and the sync client are in ``tests/_async/recording.py``.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass
from typing import NoReturn, cast

import httpx2


@dataclass(frozen=True, slots=True)
class RecordedCall:
    """One call the SDK made, as the stub saw it."""

    method: str
    target: str
    """The path and query as sent, still encoded."""
    query: dict[str, str]
    headers: dict[str, str]
    """Header names are lower case."""
    body: object
    """The JSON body as sent, or None when the call had none."""
    timeout: float | None
    """The seconds the try was given."""

    @property
    def path(self) -> str:
        """The path as sent (still encoded), with no query."""
        return self.target.split("?", 1)[0]

    @property
    def line(self) -> str:
        """``GET /v2/vaults?q=x``: the method, the path and the query as sent."""
        return f"{self.method} {self.target}"


Answer = Callable[[RecordedCall], httpx2.Response]


def json_answer(
    status: int, body: object = None, headers: dict[str, str] | None = None
) -> httpx2.Response:
    """An answer with a JSON body, or no body for a 204."""
    content = b"" if status == 204 else json.dumps(body).encode()
    return httpx2.Response(
        status, content=content, headers={"content-type": "application/json", **(headers or {})}
    )


def v2_error(code: str, message: str, request_id: str | None = None) -> dict[str, object]:
    """An error body in the /v2 shape, with no details."""
    details: list[object] = []
    return {
        "error": {"code": code, "message": message, "details": details, "requestId": request_id}
    }


def fail(status: int, headers: dict[str, str] | None = None) -> httpx2.Response:
    """An error answer in the /v2 shape."""
    return json_answer(status, v2_error("x", f"status {status}"), headers)


def lost(call: RecordedCall | None = None) -> NoReturn:
    """No answer: the network failed."""
    del call
    msg = "fetch failed"
    raise httpx2.ConnectError(msg)


def ok(call: RecordedCall) -> httpx2.Response:
    """200 and an empty object, to any call."""
    del call
    return json_answer(200, {})


def in_order(*answers: httpx2.Response | Answer) -> Answer:
    """Answer the queued responses in order, then fail the test's call."""
    queue = list(answers)

    def answer(call: RecordedCall) -> httpx2.Response:
        if not queue:
            msg = f"no answer queued for {call.line}"
            raise AssertionError(msg)
        step = queue.pop(0)
        return step if isinstance(step, httpx2.Response) else step(call)

    return answer


def call_of(request: httpx2.Request) -> RecordedCall:
    timeout = request.extensions.get("timeout")
    read = cast("dict[str, object]", timeout).get("read") if isinstance(timeout, dict) else None
    return RecordedCall(
        method=request.method,
        target=request.url.raw_path.decode("ascii"),
        query=dict(request.url.params),
        headers={name.lower(): value for name, value in request.headers.items()},
        body=json.loads(request.content) if request.content else None,
        timeout=read if isinstance(read, float) else None,
    )


def transport(answer: Answer, calls: list[RecordedCall]) -> httpx2.MockTransport:
    """A transport that records every call into ``calls`` and answers with ``answer``."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        call = call_of(request)
        calls.append(call)
        return answer(call)

    return httpx2.MockTransport(handler)


class Chunks(httpx2.SyncByteStream, httpx2.AsyncByteStream):
    """A body sent in pieces, with ``between`` run before each piece.

    ``ended`` turns True once the last piece was read, never on a close.
    """

    def __init__(self, pieces: list[bytes], between: Callable[[], object] = lambda: None) -> None:
        self._pieces = pieces
        self._between = between
        self.ended = False

    def __iter__(self) -> Iterator[bytes]:
        for piece in self._pieces:
            self._between()
            yield piece
        self.ended = True

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for piece in self._pieces:
            self._between()
            yield piece
        self.ended = True
