"""Stopping an async call: the Python twin of node-sdk's ``signal`` option.

node-sdk takes an AbortSignal on each call and answers "The request to ... was
cancelled." An async Python call is stopped the way every other one is, by
cancelling its task (an anyio or trio cancel scope, ``asyncio.timeout``,
``task.cancel()``). The SDK never turns that into an error of its own: the
cancel goes on up, so the scope that asked for it can catch it. The sync
client has no cancelling, so these tests are not made into sync ones.
"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

import anyio
import anyio.lowlevel
import httpx2
import pytest

import onecli._async._io
from onecli import AsyncAgentSession, AsyncOneCLI, OneCLIError
from tests._async.recording import FakeClock, record
from tests.stubs import RecordedCall, call_of, json_answer, v2_error

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable

pytestmark = pytest.mark.anyio

URL = "https://api.test"
# Made from parts, so no key-shaped text is in this file.
KEY = "_".join(["oc", "key", "canceltest0123456789"])
TOKEN = "_".join(["oc", "agent", "canceltest0123456789"])
STARTED: dict[str, object] = {
    "id": "ses_1",
    "name": "box",
    "vaultId": "vlt_1",
    "status": "live",
    "services": [],
    "serviceCount": 0,
    "createdAt": "2026-12-02T12:00:00.000Z",
    "expiresAt": None,
    "gateway": {"address": "gw.test:443", "scheme": "https"},
    "token": TOKEN,
}


def owner(transport: httpx2.AsyncBaseTransport) -> AsyncOneCLI:
    return AsyncOneCLI(key=KEY, url=URL, http_client=httpx2.AsyncClient(transport=transport))


def busy(retry_after: str = "0") -> httpx2.Response:
    body = v2_error("unavailable", "Not now.")
    return json_answer(503, body, {"retry-after": retry_after})


class Stalls(httpx2.AsyncBaseTransport):
    """Answers from a list; a step of None waits until the call is cancelled."""

    def __init__(self, *steps: httpx2.Response | None) -> None:
        self.calls: list[RecordedCall] = []
        self.started = anyio.Event()
        self._steps = list(steps)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(call_of(request))
        step = self._steps.pop(0)
        if step is None:
            self.started.set()
            await anyio.sleep_forever()
        assert step is not None
        return step


class SlowBody(httpx2.AsyncByteStream):
    """A body that sends one piece, then nothing until the call is cancelled."""

    def __init__(self) -> None:
        self.reading = anyio.Event()
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b'{"data": ['
        self.reading.set()
        await anyio.sleep_forever()

    async def aclose(self) -> None:
        self.closed = True


async def stopped_once_started(started: anyio.Event, call: Callable[[], Awaitable[object]]) -> bool:
    """Run ``call``, cancel it once ``started`` is set, and say whether the cancel came back up."""
    scope = anyio.CancelScope()
    async with anyio.create_task_group() as group:
        with scope:

            async def stop() -> None:
                await started.wait()
                scope.cancel()

            group.start_soon(stop)
            await call()
    return scope.cancelled_caught


class TestACancelledScope:
    async def test_stops_a_call_before_anything_is_sent(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        oc = AsyncOneCLI(key=KEY, url=URL)
        with anyio.CancelScope() as scope:
            scope.cancel()
            await oc.vaults.list()
        with anyio.CancelScope() as again:
            again.cancel()
            await oc.agent_sessions.create(vault_id="vlt_1", services="all")
        assert scope.cancelled_caught
        assert again.cancelled_caught
        assert calls == []

    async def test_makes_no_later_try_when_it_cancels_during_a_try(self) -> None:
        stalls = Stalls(None, busy(), json_answer(200, {"data": [], "nextCursor": None}))
        oc = owner(stalls)
        assert await stopped_once_started(stalls.started, oc.vaults.list)
        assert len(stalls.calls) == 1

    async def test_stops_at_once_when_it_cancels_during_a_wait(self) -> None:
        stalls = Stalls(busy("5"), json_answer(200, {"data": [], "nextCursor": None}))
        oc = owner(stalls)
        began = time.monotonic()
        with anyio.move_on_after(0.05) as scope:
            await oc.vaults.list()
        assert scope.cancelled_caught
        # Retry-After asked for a wait of 5 seconds and more.
        assert time.monotonic() - began < 2
        assert len(stalls.calls) == 1

    async def test_stops_a_body_being_read_and_closes_it(self) -> None:
        body = SlowBody()
        stalls = Stalls(httpx2.Response(200, stream=body))
        oc = owner(stalls)
        assert await stopped_once_started(body.reading, oc.vaults.list)
        assert body.closed
        assert len(stalls.calls) == 1

    async def test_is_never_turned_into_a_onecli_error(self) -> None:
        stalls = Stalls(None)
        oc = owner(stalls)
        caught: list[BaseException] = []

        async def list_and_keep_the_error() -> None:
            try:
                await oc.vaults.list()
            except BaseException as error:
                caught.append(error)
                raise

        assert await stopped_once_started(stalls.started, list_and_keep_the_error)
        assert len(caught) == 1
        assert isinstance(caught[0], anyio.get_cancelled_exc_class())
        assert not isinstance(caught[0], OneCLIError)

    async def test_fail_after_is_the_callers_timeout_and_the_sdks_own_is_separate(self) -> None:
        stalls = Stalls(None)
        oc = owner(stalls)
        with pytest.raises(TimeoutError):
            with anyio.fail_after(0.05):
                await oc.vaults.list()
        # The SDK's own timeout says so in its own words.
        slow = owner(Stalls(None))
        with pytest.raises(OneCLIError, match=r"^The request to api\.test timed out\.$"):
            await slow.vaults.list(timeout=0.05, max_retries=0)


class TestAsyncioWays:
    @pytest.fixture
    def anyio_backend(self) -> str:
        return "asyncio"

    async def test_asyncio_timeout_stops_a_call(self) -> None:
        stalls = Stalls(None)
        oc = owner(stalls)
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.05):
                await oc.vaults.list()
        assert len(stalls.calls) == 1

    async def test_task_cancel_stops_a_call(self) -> None:
        stalls = Stalls(None)
        oc = owner(stalls)
        task = asyncio.ensure_future(oc.vaults.list())
        await stalls.started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(stalls.calls) == 1


class TestLeavingASessionsBlock:
    async def test_ends_the_session_when_the_block_is_cancelled(self) -> None:
        stalls = Stalls(json_answer(201, STARTED), json_answer(204))
        oc = owner(stalls)
        with anyio.CancelScope() as scope:
            async with await oc.agent_sessions.create(
                vault_id="vlt_1", services="all", no_expiry=True
            ):
                scope.cancel()
                await anyio.sleep_forever()
        assert scope.cancelled_caught
        assert [call.line for call in stalls.calls] == [
            "POST /v2/agent-sessions",
            "DELETE /v2/agent-sessions/ses_1",
        ]

    async def test_a_failed_end_does_not_hide_the_cancel(self) -> None:
        down = json_answer(400, {"error": "no"})
        stalls = Stalls(json_answer(201, STARTED), down)
        oc = owner(stalls)
        with anyio.CancelScope() as scope:
            async with await oc.agent_sessions.create(
                vault_id="vlt_1", services="all", no_expiry=True
            ):
                scope.cancel()
                await anyio.sleep_forever()
        # The failed end is dropped. The cancel goes on as a cancel.
        assert scope.cancelled_caught
        assert stalls.calls[-1].line == "DELETE /v2/agent-sessions/ses_1"

    async def test_a_failed_end_does_not_hide_the_blocks_own_error(self) -> None:
        stalls = Stalls(json_answer(201, STARTED), json_answer(400, {"error": "no"}))
        oc = owner(stalls)
        msg = "the work failed"
        with pytest.raises(RuntimeError, match=msg) as caught:
            async with await oc.agent_sessions.create(
                vault_id="vlt_1", services="all", no_expiry=True
            ):
                raise RuntimeError(msg)
        assert not hasattr(caught.value, "__notes__")
        assert stalls.calls[-1].line == "DELETE /v2/agent-sessions/ses_1"


REQUEST_STARTED = {
    "id": "asr_1",
    "userCode": "BCDF-GHJK",
    "verificationUrl": "https://app.test/connect",
    "pollToken": "_".join(["oc", "poll", "canceltest0123456789"]),
    "expiresAt": "2099-01-01T00:00:00.000Z",
    "interval": 5,
}


class QuickClock(FakeClock):
    """A fake clock whose waits can still be cancelled: each one is a checkpoint."""

    async def sleep(self, ms: float) -> None:
        await anyio.lowlevel.checkpoint()
        await super().sleep(ms)


class TestCancellingASessionRequestsWait:
    async def test_stops_at_once_during_the_wait_between_polls(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, lambda _: json_answer(201, REQUEST_STARTED))
        request = await AsyncOneCLI.request_session(url=URL)
        began = time.monotonic()
        with anyio.move_on_after(0.05) as scope:
            await request.wait()
        assert scope.cancelled_caught
        # The first poll waits the interval, 5 seconds.
        assert time.monotonic() - began < 2
        assert [call.path for call in calls] == ["/v2/agent-session-requests"]

    async def test_stops_during_a_poll_and_can_wait_again(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(onecli._async._io, "REAL_CLOCK", QuickClock())
        collected = {**STARTED, "runtime": "linux", "provider": None, "kind": None}
        stalls = Stalls(json_answer(201, REQUEST_STARTED), None, json_answer(200, collected))
        client = httpx2.AsyncClient(transport=stalls)
        request = await AsyncOneCLI.request_session(url=URL, http_client=client)
        assert await stopped_once_started(stalls.started, request.wait)
        session = await request.wait()
        assert isinstance(session, AsyncAgentSession)
        assert [call.path for call in stalls.calls] == [
            "/v2/agent-session-requests",
            "/v2/agent-session-requests/asr_1/token",
            "/v2/agent-session-requests/asr_1/token",
        ]
        await client.aclose()
