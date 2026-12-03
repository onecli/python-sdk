"""The sync side of the one seam between the async and the sync client.

The hand-written twin of ``_async/_io.py``: the same names, doing the same
things without an event loop. Everything else in ``_sync`` is made from
``_async`` by scripts/gen_sync.py.
"""

from __future__ import annotations

import contextlib
import random
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Protocol, TypeVar

import httpx2

if TYPE_CHECKING:
    from http.cookiejar import CookieJar

__all__ = [
    "REAL_CLOCK",
    "Clock",
    "Lock",
    "PageLoader",
    "checkpoint",
    "new_client",
    "try_deadline",
]

_P = TypeVar("_P")

PageLoader = Callable[[str | None], _P]
"""Loads one page of a list for a cursor (None for the first page)."""

Lock = threading.Lock
"""A lock for a thread to hold across a call."""


class Clock(Protocol):
    """What the retry loop needs from the world. Tests pass their own."""

    def now(self) -> float:
        """Milliseconds on a clock that only goes forward."""
        ...

    def sleep(self, ms: float) -> None:
        """Wait ``ms`` milliseconds."""
        ...

    def random(self) -> float:
        """A number from 0 up to 1, for the spread of the waits."""
        ...


class _RealClock:
    def now(self) -> float:
        return time.monotonic() * 1000

    def sleep(self, ms: float) -> None:
        time.sleep(ms / 1000)

    def random(self) -> float:
        return random.random()  # noqa: S311 - spreads retries, not a secret


REAL_CLOCK: Clock = _RealClock()


def checkpoint() -> None:
    """Nothing to do without an event loop."""


def try_deadline(seconds: float) -> AbstractContextManager[object]:
    """No timer without an event loop: the transport checks its clock between reads instead."""
    del seconds
    return contextlib.nullcontext()


def new_client(cookies: CookieJar) -> httpx2.Client:
    """The connection pool a client makes for itself, and closes with itself."""
    return httpx2.Client(cookies=cookies, follow_redirects=False)
