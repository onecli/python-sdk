"""Two ends of one agent session, or two waits of one session request, at the same moment.

The port of node-sdk's "called twice sends one call" and "shares one poll
between two waits", which run two calls at once with ``Promise.all``. Tasks and threads overlap in
different ways, so both clients are tested here by hand and no sync copy is
made. Each test holds the first call open until the second caller is waiting
on the session's lock, so the two always overlap.

One deliberate difference: node-sdk's second caller shares the first call's
failure. Here it waits for the first call to end and, after a failure, tries
again itself, as any later call would.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Self

import anyio
import httpx2
import pytest

import onecli._async._agent_session
import onecli._async._session_request
import onecli._sync._agent_session
import onecli._sync._session_request
from onecli import AgentSession, AsyncAgentSession, AsyncOneCLI, OneCLI, OneCLIApiError
from onecli._wire import decode
from onecli.types import StartedAgentSession
from tests._async import recording as async_recording
from tests._sync import recording as sync_recording
from tests.stubs import json_answer

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from types import TracebackType

# Made from parts, so no key-shaped text is in this file.
SESSION = {
    "id": "ses_1",
    "name": "box",
    "vaultId": "vlt_1",
    "createdAt": "2026-12-02T12:00:00.000Z",
    "expiresAt": None,
    "gateway": {"address": "gw.test:443", "scheme": "https"},
    "token": "_".join(["oc", "agent", "together0123456789"]),
}
# Long enough never to end a passing test, short enough to end a broken one.
PATIENCE = 5.0

URL = "https://api.test"
STARTED = {
    "id": "asr_1",
    "userCode": "BCDF-GHJK",
    "verificationUrl": "https://app.test/connect",
    "pollToken": "_".join(["oc", "poll", "together0123456789"]),
    "expiresAt": "2099-01-01T00:00:00.000Z",
    "interval": 5,
}
COLLECTED = {**SESSION, "runtime": "linux", "provider": None, "kind": None}


def unavailable() -> OneCLIApiError:
    return OneCLIApiError(
        "Not now.",
        url="https://api.test/v2/agent-sessions/ses_1",
        status_code=503,
        code="unavailable",
        details=[],
        request_id=None,
        retry_after=None,
    )


class WatchedAsyncLock:
    """The session's lock, saying when a second caller starts to wait on it."""

    def __init__(self) -> None:
        self._lock = anyio.Lock()
        self.waiting = anyio.Event()

    async def __aenter__(self) -> Self:
        try:
            self._lock.acquire_nowait()
        except anyio.WouldBlock:
            self.waiting.set()
            await self._lock.acquire()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._lock.release()


class WatchedLock:
    """The sync session's lock, saying when a second thread starts to wait on it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.waiting = threading.Event()

    def __enter__(self) -> Self:
        if not self._lock.acquire(blocking=False):
            self.waiting.set()
            self._lock.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._lock.release()


class TestTwoTasks:
    pytestmark = pytest.mark.anyio

    @pytest.fixture
    def lock(self, monkeypatch: pytest.MonkeyPatch) -> WatchedAsyncLock:
        watched = WatchedAsyncLock()
        monkeypatch.setattr(onecli._async._agent_session, "Lock", lambda: watched)
        return watched

    async def test_send_one_call(self, lock: WatchedAsyncLock) -> None:
        ids: list[str] = []

        async def end_once() -> None:
            ids.append("ses_1")
            with anyio.fail_after(PATIENCE):
                await lock.waiting.wait()

        session = make_async(end_once)
        async with anyio.create_task_group() as group:
            group.start_soon(session.end)
            group.start_soon(session.end)
        await session.end()
        assert ids == ["ses_1"]

    async def test_after_a_failure_the_waiting_one_tries_again(
        self, lock: WatchedAsyncLock
    ) -> None:
        ids: list[str] = []
        failures: list[BaseException] = []

        async def end_once() -> None:
            ids.append("ses_1")
            if len(ids) == 1:
                with anyio.fail_after(PATIENCE):
                    await lock.waiting.wait()
                raise unavailable()

        session = make_async(end_once)

        async def end_noting_a_failure() -> None:
            try:
                await session.end()
            except OneCLIApiError as error:
                failures.append(error)

        async with anyio.create_task_group() as group:
            group.start_soon(end_noting_a_failure)
            group.start_soon(end_noting_a_failure)
        assert ids == ["ses_1", "ses_1"]
        assert [getattr(error, "status_code", None) for error in failures] == [503]
        await session.end()
        assert len(ids) == 2


class TestTwoThreads:
    @pytest.fixture
    def lock(self, monkeypatch: pytest.MonkeyPatch) -> WatchedLock:
        watched = WatchedLock()
        monkeypatch.setattr(onecli._sync._agent_session, "Lock", lambda: watched)
        return watched

    def test_send_one_call(self, lock: WatchedLock) -> None:
        ids: list[str] = []

        def end_once() -> None:
            ids.append("ses_1")
            assert lock.waiting.wait(PATIENCE)

        session = make_sync(end_once)
        run_together(session.end, session.end)
        session.end()
        assert ids == ["ses_1"]

    def test_after_a_failure_the_waiting_one_tries_again(self, lock: WatchedLock) -> None:
        ids: list[str] = []
        failures: list[BaseException] = []

        def end_once() -> None:
            ids.append("ses_1")
            if len(ids) == 1:
                assert lock.waiting.wait(PATIENCE)
                raise unavailable()

        session = make_sync(end_once)

        def end_noting_a_failure() -> None:
            try:
                session.end()
            except OneCLIApiError as error:
                failures.append(error)

        run_together(end_noting_a_failure, end_noting_a_failure)
        assert ids == ["ses_1", "ses_1"]
        assert [getattr(error, "status_code", None) for error in failures] == [503]
        session.end()
        assert len(ids) == 2


def make_async(end_once: Callable[[], Awaitable[None]]) -> AsyncAgentSession:
    return AsyncAgentSession(
        decode(StartedAgentSession, SESSION),
        api_url="https://api.test",
        home="/tmp/onecli",
        end=end_once,
    )


def make_sync(end_once: Callable[[], None]) -> AgentSession:
    return AgentSession(
        decode(StartedAgentSession, SESSION),
        api_url="https://api.test",
        home="/tmp/onecli",
        end=end_once,
    )


def run_together(*calls: Callable[[], None]) -> None:
    """Run each call on a thread of its own, and pass on the first failure."""
    errors: list[BaseException] = []

    def run(call: Callable[[], None]) -> None:
        try:
            call()
        except BaseException as error:  # noqa: BLE001 - handed to the test's thread
            errors.append(error)

    threads = [threading.Thread(target=run, args=(call,)) for call in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(PATIENCE)
        assert not thread.is_alive()
    if errors:
        raise errors[0]


class AsyncRequestAnswers(httpx2.AsyncBaseTransport):
    """Starts a session request, then holds each poll until a second waiter waits on the lock."""

    def __init__(self, lock: WatchedAsyncLock) -> None:
        self.polls = 0
        self._lock = lock

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v2/agent-session-requests":
            return json_answer(201, STARTED)
        self.polls += 1
        with anyio.fail_after(PATIENCE):
            await self._lock.waiting.wait()
        return json_answer(200, COLLECTED)


class RequestAnswers(httpx2.BaseTransport):
    """The sync twin of AsyncRequestAnswers, for threads."""

    def __init__(self, lock: WatchedLock) -> None:
        self.polls = 0
        self._lock = lock

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v2/agent-session-requests":
            return json_answer(201, STARTED)
        self.polls += 1
        assert self._lock.waiting.wait(PATIENCE)
        return json_answer(200, COLLECTED)


class TestTwoWaitsOfOneSessionRequest:
    """The second waiter waits for the first, then answers its session with no call."""

    @pytest.mark.anyio
    async def test_in_two_tasks_make_one_poll(self, monkeypatch: pytest.MonkeyPatch) -> None:
        lock = WatchedAsyncLock()
        monkeypatch.setattr(onecli._async._session_request, "Lock", lambda: lock)
        async_recording.fake_clock(monkeypatch)
        answers = AsyncRequestAnswers(lock)
        client = httpx2.AsyncClient(transport=answers)
        request = await AsyncOneCLI.request_session(url=URL, http_client=client)
        sessions: list[object] = []

        async def wait() -> None:
            sessions.append(await request.wait())

        async with anyio.create_task_group() as group:
            group.start_soon(wait)
            group.start_soon(wait)
        assert answers.polls == 1
        assert sessions[0] is sessions[1]
        await client.aclose()

    def test_in_two_threads_make_one_poll(self, monkeypatch: pytest.MonkeyPatch) -> None:
        lock = WatchedLock()
        monkeypatch.setattr(onecli._sync._session_request, "Lock", lambda: lock)
        sync_recording.fake_clock(monkeypatch)
        answers = RequestAnswers(lock)
        with httpx2.Client(transport=answers) as client:
            request = OneCLI.request_session(url=URL, http_client=client)
            sessions: list[object] = []

            def wait() -> None:
                sessions.append(request.wait())

            run_together(wait, wait)
        assert answers.polls == 1
        assert sessions[0] is sessions[1]
