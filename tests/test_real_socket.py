"""The transport over real sockets, on asyncio, trio and threads.

Every other transport test answers from httpx2's MockTransport, which never
opens a socket. node-sdk needs no such test: its one fetch is the platform's.
Here the I/O stack is the SDK's own choice (httpx2 over anyio, or over plain
sockets), so these tests run each client against a small HTTP server on
127.0.0.1: an answer, a retry, a body that trickles past the timeout, a body
that is too large, and a port nobody listens on.

A read that stops early must leave nothing behind: on trio a body generator
left open is reported when it is collected, and pytest turns that report into
a failure here. The same client then answers its next call.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, ClassVar

import pytest

from onecli import AsyncOneCLI, OneCLI, OneCLIError

if TYPE_CHECKING:
    from collections.abc import Iterator

# Made from parts, so no key-shaped text is in this file.
KEY = "_".join(["oc", "key", "realsocket0123456789"])
PAGE = {"data": [{"id": "v1", "name": "Prod"}], "nextCursor": None}
TIMEOUT = 0.5
# Past MAX_BODY (4 MiB).
HUGE = (4 << 20) + 1024
# How long a trickling body would go on if nobody stopped reading it.
TRICKLE_SECONDS = 5.0


class Handler(BaseHTTPRequestHandler):
    """The routes: /v2/vaults, /v2/vaults/flaky-*, /v2/vaults/trickle and /v2/vaults/huge."""

    tries: ClassVar[dict[str, int]] = {}
    lock: ClassVar[threading.Lock] = threading.Lock()
    stop: ClassVar[threading.Event] = threading.Event()

    def do_GET(self) -> None:
        # The client stops reading a trickle or a huge body, as it should.
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            self._route()

    def _route(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/v2/vaults":
            self._json(200, PAGE)
        elif path.startswith("/v2/vaults/flaky-"):
            with self.lock:
                self.tries[path] = self.tries.get(path, 0) + 1
                first = self.tries[path] == 1
            if first:
                self._json(503, {"error": {"code": "unavailable", "message": "Not now."}})
            else:
                self._json(200, {"id": "v1", "name": "Prod"})
        elif path == "/v2/vaults/trickle":
            self._start(200)
            ends = time.monotonic() + TRICKLE_SECONDS
            while time.monotonic() < ends and not self.stop.is_set():
                self.wfile.write(b" ")
                self.wfile.flush()
                time.sleep(0.05)
        elif path == "/v2/vaults/huge":
            self._start(200, length=HUGE)
            chunk = b" " * (64 << 10)
            for _ in range(HUGE // len(chunk) + 1):
                self.wfile.write(chunk)
        else:
            self._json(404, {"error": {"code": "not_found", "message": "No such route."}})

    def _start(self, status: int, length: int | None = None) -> None:
        self.send_response(status)
        self.send_header("content-type", "application/json")
        if length is not None:
            self.send_header("content-length", str(length))
        self.end_headers()

    def _json(self, status: int, body: object) -> None:
        content = json.dumps(body).encode()
        self._start(status, length=len(content))
        self.wfile.write(content)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - the base's name
        del format, args


@pytest.fixture(scope="module")
def url() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        Handler.stop.set()
        server.shutdown()
        server.server_close()
        thread.join(TRICKLE_SECONDS)


@pytest.fixture
def closed_port() -> int:
    """A port with nothing listening on it."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


FLAKY = itertools.count()


def flaky_id() -> str:
    """A route that fails once, new for each test, so the tests share one server."""
    return f"flaky-{next(FLAKY)}"


class TestTheAsyncClient:
    pytestmark = pytest.mark.anyio

    async def test_reads_an_answer(self, url: str) -> None:
        async with AsyncOneCLI(key=KEY, url=url) as oc:
            page = await oc.vaults.list()
        assert [v.id for v in page.data] == ["v1"]

    async def test_tries_again_after_a_503(self, url: str) -> None:
        async with AsyncOneCLI(key=KEY, url=url, max_retries=2) as oc:
            assert (await oc.vaults.get(flaky_id())).id == "v1"

    async def test_stops_a_body_that_trickles_past_the_timeout(self, url: str) -> None:
        started = time.monotonic()
        async with AsyncOneCLI(key=KEY, url=url, timeout=TIMEOUT, max_retries=0) as oc:
            with pytest.raises(OneCLIError, match=r"^The request to 127\.0\.0\.1:\d+ timed out\.$"):
                await oc.vaults.get("trickle")
            assert time.monotonic() - started < TRICKLE_SECONDS / 2
            assert len((await oc.vaults.list()).data) == 1

    async def test_stops_reading_a_body_that_is_too_large(self, url: str) -> None:
        async with AsyncOneCLI(key=KEY, url=url, max_retries=0) as oc:
            with pytest.raises(OneCLIError, match=r"body that is too large"):
                await oc.vaults.get("huge")
            assert len((await oc.vaults.list()).data) == 1

    async def test_says_when_nothing_listens(self, closed_port: int) -> None:
        url = f"http://127.0.0.1:{closed_port}"
        async with AsyncOneCLI(key=KEY, url=url, max_retries=0) as oc:
            with pytest.raises(OneCLIError, match=r"^Could not reach 127\.0\.0\.1:\d+\.$"):
                await oc.vaults.list()


class TestTheSyncClient:
    def test_reads_an_answer(self, url: str) -> None:
        with OneCLI(key=KEY, url=url) as oc:
            page = oc.vaults.list()
        assert [v.id for v in page.data] == ["v1"]

    def test_tries_again_after_a_503(self, url: str) -> None:
        with OneCLI(key=KEY, url=url, max_retries=2) as oc:
            assert oc.vaults.get(flaky_id()).id == "v1"

    def test_stops_a_body_that_trickles_past_the_timeout(self, url: str) -> None:
        # No event loop sets a timer here: the transport checks its clock between reads.
        started = time.monotonic()
        with OneCLI(key=KEY, url=url, timeout=TIMEOUT, max_retries=0) as oc:
            with pytest.raises(OneCLIError, match=r"^The request to 127\.0\.0\.1:\d+ timed out\.$"):
                oc.vaults.get("trickle")
            assert time.monotonic() - started < TRICKLE_SECONDS / 2
            assert len(oc.vaults.list().data) == 1

    def test_stops_reading_a_body_that_is_too_large(self, url: str) -> None:
        with OneCLI(key=KEY, url=url, max_retries=0) as oc:
            with pytest.raises(OneCLIError, match=r"body that is too large"):
                oc.vaults.get("huge")
            assert len(oc.vaults.list().data) == 1

    def test_says_when_nothing_listens(self, closed_port: int) -> None:
        url = f"http://127.0.0.1:{closed_port}"
        with (
            OneCLI(key=KEY, url=url, max_retries=0) as oc,
            pytest.raises(OneCLIError, match=r"^Could not reach 127\.0\.0\.1:\d+\.$"),
        ):
            oc.vaults.list()
