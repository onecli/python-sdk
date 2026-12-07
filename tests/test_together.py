"""Two disconnects of one agent, or two waits of one sign-up, at the same moment.

The port of node-sdk's "called twice sends one call" and "shares one poll
between two waits", which run two calls at once with ``Promise.all``. Tasks and threads overlap in
different ways, so both clients are tested here by hand and no sync copy is
made. Each test holds the first call open until the second caller is waiting
on the agent's lock, so the two always overlap.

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

import onecli._async._connected_agent
import onecli._async._signup
import onecli._sync._connected_agent
import onecli._sync._signup
from onecli import AsyncConnectedAgent, AsyncOneCLI, ConnectedAgent, OneCLI, OneCLIApiError
from onecli._wire import decode
from onecli.types import CreatedAgent
from tests._async import recording as async_recording
from tests._sync import recording as sync_recording
from tests.stubs import json_answer

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from types import TracebackType

# Made from parts, so no key-shaped text is in this file.
CREATED = {
    "id": "agt_1",
    "name": "box",
    "vaultId": "vlt_1",
    "createdAt": "2026-12-02T12:00:00.000Z",
    "expiresAt": None,
    "gateway": {"address": "gw.test:443", "scheme": "https"},
    "credential": "_".join(["oc", "agent", "together0123456789"]),
}
# Long enough never to end a passing test, short enough to end a broken one.
PATIENCE = 5.0

URL = "https://api.test"
STARTED = {
    "id": "sgn_1",
    "userCode": "BCDF-GHJK",
    "verificationUrl": "https://app.test/connect",
    "pollToken": "_".join(["oc", "poll", "together0123456789"]),
    "expiresAt": "2099-01-01T00:00:00.000Z",
    "interval": 5,
}
COLLECTED = {**CREATED, "runtime": "linux", "provider": None, "kind": None}


def unavailable() -> OneCLIApiError:
    return OneCLIApiError(
        "Not now.",
        url="https://api.test/v2/agents/agt_1",
        status_code=503,
        code="unavailable",
        details=[],
        request_id=None,
        retry_after=None,
    )


class WatchedAsyncLock:
    """The agent's lock, saying when a second caller starts to wait on it."""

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
    """The sync agent's lock, saying when a second thread starts to wait on it."""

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
        monkeypatch.setattr(onecli._async._connected_agent, "Lock", lambda: watched)
        return watched

    async def test_send_one_call(self, lock: WatchedAsyncLock) -> None:
        ids: list[str] = []

        async def disconnect(agent_id: str) -> None:
            ids.append(agent_id)
            with anyio.fail_after(PATIENCE):
                await lock.waiting.wait()

        agent = make_async(disconnect)
        async with anyio.create_task_group() as group:
            group.start_soon(agent.disconnect)
            group.start_soon(agent.disconnect)
        await agent.disconnect()
        assert ids == ["agt_1"]

    async def test_after_a_failure_the_waiting_one_tries_again(
        self, lock: WatchedAsyncLock
    ) -> None:
        ids: list[str] = []
        failures: list[BaseException] = []

        async def disconnect(agent_id: str) -> None:
            ids.append(agent_id)
            if len(ids) == 1:
                with anyio.fail_after(PATIENCE):
                    await lock.waiting.wait()
                raise unavailable()

        agent = make_async(disconnect)

        async def disconnect_noting_a_failure() -> None:
            try:
                await agent.disconnect()
            except OneCLIApiError as error:
                failures.append(error)

        async with anyio.create_task_group() as group:
            group.start_soon(disconnect_noting_a_failure)
            group.start_soon(disconnect_noting_a_failure)
        assert ids == ["agt_1", "agt_1"]
        assert [getattr(error, "status_code", None) for error in failures] == [503]
        await agent.disconnect()
        assert len(ids) == 2


class TestTwoThreads:
    @pytest.fixture
    def lock(self, monkeypatch: pytest.MonkeyPatch) -> WatchedLock:
        watched = WatchedLock()
        monkeypatch.setattr(onecli._sync._connected_agent, "Lock", lambda: watched)
        return watched

    def test_send_one_call(self, lock: WatchedLock) -> None:
        ids: list[str] = []

        def disconnect(agent_id: str) -> None:
            ids.append(agent_id)
            assert lock.waiting.wait(PATIENCE)

        agent = make_sync(disconnect)
        run_together(agent.disconnect, agent.disconnect)
        agent.disconnect()
        assert ids == ["agt_1"]

    def test_after_a_failure_the_waiting_one_tries_again(self, lock: WatchedLock) -> None:
        ids: list[str] = []
        failures: list[BaseException] = []

        def disconnect(agent_id: str) -> None:
            ids.append(agent_id)
            if len(ids) == 1:
                assert lock.waiting.wait(PATIENCE)
                raise unavailable()

        agent = make_sync(disconnect)

        def disconnect_noting_a_failure() -> None:
            try:
                agent.disconnect()
            except OneCLIApiError as error:
                failures.append(error)

        run_together(disconnect_noting_a_failure, disconnect_noting_a_failure)
        assert ids == ["agt_1", "agt_1"]
        assert [getattr(error, "status_code", None) for error in failures] == [503]
        agent.disconnect()
        assert len(ids) == 2


def make_async(disconnect: Callable[[str], Awaitable[None]]) -> AsyncConnectedAgent:
    return AsyncConnectedAgent(
        decode(CreatedAgent, CREATED),
        api_url="https://api.test",
        home="/tmp/onecli",
        disconnect=disconnect,
    )


def make_sync(disconnect: Callable[[str], None]) -> ConnectedAgent:
    return ConnectedAgent(
        decode(CreatedAgent, CREATED),
        api_url="https://api.test",
        home="/tmp/onecli",
        disconnect=disconnect,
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


class AsyncSignUpAnswers(httpx2.AsyncBaseTransport):
    """Starts a sign-up, then holds each poll until a second waiter waits on the lock."""

    def __init__(self, lock: WatchedAsyncLock) -> None:
        self.polls = 0
        self._lock = lock

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v2/agent-signups":
            return json_answer(201, STARTED)
        self.polls += 1
        with anyio.fail_after(PATIENCE):
            await self._lock.waiting.wait()
        return json_answer(200, COLLECTED)


class SignUpAnswers(httpx2.BaseTransport):
    """The sync twin of AsyncSignUpAnswers, for threads."""

    def __init__(self, lock: WatchedLock) -> None:
        self.polls = 0
        self._lock = lock

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v2/agent-signups":
            return json_answer(201, STARTED)
        self.polls += 1
        assert self._lock.waiting.wait(PATIENCE)
        return json_answer(200, COLLECTED)


class TestTwoWaitsOfOneSignUp:
    """The second waiter waits for the first, then answers its agent with no call."""

    @pytest.mark.anyio
    async def test_in_two_tasks_make_one_poll(self, monkeypatch: pytest.MonkeyPatch) -> None:
        lock = WatchedAsyncLock()
        monkeypatch.setattr(onecli._async._signup, "Lock", lambda: lock)
        async_recording.fake_clock(monkeypatch)
        answers = AsyncSignUpAnswers(lock)
        client = httpx2.AsyncClient(transport=answers)
        signup = await AsyncOneCLI.sign_up(url=URL, http_client=client)
        agents: list[object] = []

        async def wait() -> None:
            agents.append(await signup.wait())

        async with anyio.create_task_group() as group:
            group.start_soon(wait)
            group.start_soon(wait)
        assert answers.polls == 1
        assert agents[0] is agents[1]
        await client.aclose()

    def test_in_two_threads_make_one_poll(self, monkeypatch: pytest.MonkeyPatch) -> None:
        lock = WatchedLock()
        monkeypatch.setattr(onecli._sync._signup, "Lock", lambda: lock)
        sync_recording.fake_clock(monkeypatch)
        answers = SignUpAnswers(lock)
        with httpx2.Client(transport=answers) as client:
            signup = OneCLI.sign_up(url=URL, http_client=client)
            agents: list[object] = []

            def wait() -> None:
                agents.append(signup.wait())

            run_together(wait, wait)
        assert answers.polls == 1
        assert agents[0] is agents[1]
