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

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from contextlib import AbstractAsyncContextManager, AbstractContextManager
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
    """The connection pool a client makes for itself, and closes with itself."""
    return httpx2.AsyncClient(cookies=cookies, follow_redirects=False)


def read_chunks(response: httpx2.Response) -> AbstractAsyncContextManager[AsyncIterator[bytes]]:
    """The body in pieces, closed on leaving the block, not by the garbage collector.

    A read that stops early would otherwise leave the body's generator open
    until the event loop finalizes it.
    """
    return contextlib.aclosing(response.aiter_bytes())
