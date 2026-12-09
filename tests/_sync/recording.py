# Made from tests/_async/recording.py by scripts/gen_sync.py. Do not edit.
"""The parts of the test stub that differ between the two clients."""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx2

import onecli._sync._http
import onecli._sync._io
from tests.stubs import Answer, RecordedCall, ok, transport

if TYPE_CHECKING:
    from http.cookiejar import CookieJar

    import pytest


def stub_client(answer: Answer, calls: list[RecordedCall]) -> httpx2.Client:
    """A client to pass as ``http_client``: it records into ``calls``."""
    return httpx2.Client(transport=transport(answer, calls))


def record(monkeypatch: pytest.MonkeyPatch, answer: Answer = ok) -> list[RecordedCall]:
    """Make every client the SDK builds for itself answer from ``answer``.

    Returns the list that fills with every call made.
    """
    calls: list[RecordedCall] = []

    def new_client(cookies: CookieJar) -> httpx2.Client:
        return httpx2.Client(
            transport=transport(answer, calls), cookies=cookies, follow_redirects=False
        )

    monkeypatch.setattr(onecli._sync._http, "new_client", new_client)
    return calls


class FakeClock:
    """A clock that only moves when the test or a sleep moves it. ``random`` is the middle."""

    def __init__(self) -> None:
        self.ms = 1_000_000.0
        self.sleeps: list[float] = []

    def advance(self, ms: float) -> None:
        self.ms += ms

    def now(self) -> float:
        return self.ms

    def sleep(self, ms: float) -> None:
        self.sleeps.append(ms)
        self.ms += ms

    def random(self) -> float:
        return 0.5


def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    """Make the clocks the SDK reads at call time a fake one, and return it.

    A session request reads one, and so does a wait for an access request.
    """
    clock = FakeClock()
    monkeypatch.setattr(onecli._sync._io, "REAL_CLOCK", clock)
    return clock
