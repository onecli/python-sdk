"""Two disconnects of one agent at the same moment.

The port of node-sdk's "called twice sends one call", which runs two
disconnects at once with ``Promise.all``. Tasks and threads overlap in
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
import pytest

import onecli._async._connected_agent
import onecli._sync._connected_agent
from onecli import AsyncConnectedAgent, ConnectedAgent, OneCLIApiError
from onecli._wire import decode
from onecli.types import CreatedAgent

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
