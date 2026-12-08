"""The async side of the one seam between the async and the sync client.

Everything else in ``_async`` is turned into ``_sync`` by scripts/gen_sync.py.
This file is not: ``_sync/_io.py`` is its hand-written twin, with the same
names doing the same things without an event loop.
"""

from __future__ import annotations

import contextlib
import random
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Protocol, TypeVar

import anyio
import anyio.lowlevel
import httpx2

from onecli._proxy import direct_mounts

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator
    from contextlib import AbstractContextManager
    from http.cookiejar import CookieJar

__all__ = [
    "REAL_CLOCK",
    "Clock",
    "Lock",
    "PageLoader",
    "checkpoint",
    "new_client",
    "read_chunks",
    "shielded",
    "try_deadline",
]

_P = TypeVar("_P")

PageLoader = Callable[[str | None], Awaitable[_P]]
"""Loads one page of a list for a cursor (None for the first page)."""

Lock = anyio.Lock
"""A lock for a task to hold across an await."""


class Clock(Protocol):
    """What the retry loop needs from the world. Tests pass their own."""

    def now(self) -> float:
        """Milliseconds on a clock that only goes forward."""
        ...

    async def sleep(self, ms: float) -> None:
        """Wait ``ms`` milliseconds. Cancelling the call stops the wait at once."""
        ...

    def random(self) -> float:
        """A number from 0 up to 1, for the spread of the waits."""
        ...


class _RealClock:
    def now(self) -> float:
        return time.monotonic() * 1000

    async def sleep(self, ms: float) -> None:
        await anyio.sleep(ms / 1000)

    def random(self) -> float:
        return random.random()  # noqa: S311 - spreads retries, not a secret


REAL_CLOCK: Clock = _RealClock()


async def checkpoint() -> None:
    """Let a cancelled call stop here, before anything is sent."""
    await anyio.lowlevel.checkpoint()


def shielded() -> AbstractContextManager[object]:
    """Run a cleanup to its end even when the task around it is being cancelled.

    Only for a call that has its own deadline, so it cannot hang.
    """
    return anyio.CancelScope(shield=True)


def try_deadline(seconds: float) -> AbstractContextManager[object]:
    """Stop one try after ``seconds``, whatever it is waiting on. Raises TimeoutError."""
    return anyio.fail_after(seconds)


def new_client(cookies: CookieJar) -> httpx2.AsyncClient:
    """The connection pool a client makes for itself, and closes with itself.

    It takes the environment's proxy and certificate settings, but for one
    proxy: the OneCLI gateway. The SDK's own calls go straight to the API.
    """
    return httpx2.AsyncClient(cookies=cookies, follow_redirects=False, mounts=direct_mounts())


@contextlib.asynccontextmanager
async def read_chunks(response: httpx2.Response) -> AsyncGenerator[AsyncIterator[bytes]]:
    """The body in pieces. Every layer under it has ended when the block ends.

    httpx2 closes its own generators when a read stops early, but not the
    transport's one under them, which the event loop then finalizes later
    (trio warns that it was not exhausted). So on leaving the block, the
    response is closed first, which closes the connection under a body not
    read to its end, and the pieces are then read on: the next read from the
    closed connection fails inside the lowest layer, which ends every layer
    on its way up. Pieces already received are dropped.
    """
    body = response.aiter_bytes()
    try:
        yield body
    finally:
        await response.aclose()
        with contextlib.suppress(httpx2.HTTPError):
            async for _ in body:
                pass
