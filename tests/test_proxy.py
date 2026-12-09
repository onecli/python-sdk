"""The proxy rule: the SDK's own API calls never go through the OneCLI gateway.

The vectors are the CLI's (``TestIsGatewayProxy``), so the CLI and both SDKs
decide the same way. The behaviour tests use a real stand-in proxy on
127.0.0.1, as the CLI's ``TestAPIClientSkipsTheGatewayProxyOnly`` does: it
answers 407, as the gateway does for a session that is paused or over.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, ClassVar

import pytest

from onecli import AsyncOneCLI, OneCLI, OneCLIApiError
from onecli._proxy import direct_mounts, is_gateway_proxy

if TYPE_CHECKING:
    from collections.abc import Iterator

# Made from parts, so no key-shaped text is in this file.
TOKEN = "_".join(["oc", "agent", "abcdefghijkl", "S" * 43])
KEY = "_".join(["oc", "key", "abcdefghijkl", "K" * 43])
PROXY_NAMES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")


def _join(*parts: str) -> str:
    return "".join(parts)


# The CLI's ten, in its order. The token-shaped ones are joined from parts.
VECTORS = [
    (_join("http://x:", "oc_agent_", "abc_DEF@gw.example.com:10255"), True),
    (_join("https://x:", "oc_agent_", "abc@gw.example.com:443"), True),
    ("http://corp-proxy:3128", False),
    ("http://user:pass@corp-proxy:3128", False),
    (_join("http://", "oc_key_", "x:@corp-proxy:3128"), False),
    ("http://onecli:RUNPASS@127.0.0.1:52011", True),
    ("http://onecli:RUNPASS@localhost:52011", True),
    ("http://onecli:pass@corp-proxy:3128", False),
    # Inside `onecli exec --service-id <id>` the forwarder's user is `service-<id>`.
    ("http://service-svc_1:RUNPASS@127.0.0.1:52011", True),
    ("http://service-svc_1:RUNPASS@corp-proxy:3128", False),
]


@pytest.mark.parametrize(("proxy", "gateway"), VECTORS)
def test_tells_the_gateway_from_any_other_proxy_as_the_cli_does(proxy: str, gateway: bool) -> None:
    assert is_gateway_proxy(proxy) is gateway


@pytest.mark.parametrize(
    ("proxy", "gateway"),
    [
        # The token as the user, and a proxy written with no scheme.
        (_join("http://", "oc_agent_", "abc@gw.example.com:10255"), True),
        (_join("x:", "oc_agent_", "abc@gw.example.com:10255"), True),
        # The forwarder of `onecli run` on the other loopback addresses.
        ("http://onecli:RUNPASS@127.8.9.10:52011", True),
        ("http://onecli:RUNPASS@[::1]:52011", True),
        ("http://onecli:RUNPASS@LOCALHOST:52011", True),
        ("http://onecli:RUNPASS@10.0.0.1:52011", False),
        ("http://service-svc_1:RUNPASS@[::1]:52011", True),
        ("http://service-svc_1:RUNPASS@localhost:52011", True),
        # Only the whole shape counts: `service` alone, or with other letters, is someone's user.
        ("http://service:RUNPASS@127.0.0.1:52011", False),
        ("http://services-1:RUNPASS@127.0.0.1:52011", False),
        # The id is the CLI's: 1 to 128 letters, digits, underscores or hyphens.
        ("http://service-:RUNPASS@127.0.0.1:52011", False),
        ("http://service-a.b:RUNPASS@127.0.0.1:52011", False),
        (f"http://service-{'a' * 128}:RUNPASS@127.0.0.1:52011", True),
        (f"http://service-{'a' * 129}:RUNPASS@127.0.0.1:52011", False),
        ("", False),
        ("http://[broken", False),
    ],
)
def test_reads_the_other_spellings_of_a_proxy(proxy: str, gateway: bool) -> None:
    assert is_gateway_proxy(proxy) is gateway


def clear_proxies(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in PROXY_NAMES:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)


def test_names_only_the_schemes_whose_proxy_is_the_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_proxies(monkeypatch)
    monkeypatch.setenv("NO_PROXY", "localhost")
    assert direct_mounts() is None
    monkeypatch.setenv("HTTP_PROXY", "http://corp-proxy:3128")
    assert direct_mounts() is None
    monkeypatch.setenv("HTTPS_PROXY", VECTORS[0][0])
    assert direct_mounts() == {"https://": None}
    monkeypatch.setenv("ALL_PROXY", VECTORS[5][0])
    assert direct_mounts() == {"https://": None, "all://": None}


class Seen:
    """What the two stand-ins saw: one line for each request."""

    proxy: ClassVar[list[str]] = []
    api: ClassVar[list[str]] = []
    # Headers the API stand-in received, lower case.
    headers: ClassVar[list[dict[str, str]]] = []


def _answer(handler: BaseHTTPRequestHandler, status: int, body: object) -> None:
    content = json.dumps(body).encode()
    handler.send_response(status)
    handler.send_header("content-type", "application/json")
    handler.send_header("content-length", str(len(content)))
    handler.end_headers()
    handler.wfile.write(content)


class Proxy(BaseHTTPRequestHandler):
    """Answers 407 to everything, as the gateway does for a session that is paused or over."""

    def _refuse(self) -> None:
        Seen.proxy.append(f"{self.command} {self.path}")
        _answer(self, 407, {"error": "unauthenticated", "message": "No."})

    def do_GET(self) -> None:
        self._refuse()

    def do_DELETE(self) -> None:
        self._refuse()

    def do_CONNECT(self) -> None:
        self._refuse()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - the base's name
        del format, args


class Api(BaseHTTPRequestHandler):
    """The API for a paused session (401 session_paused), and a vault list for a key."""

    def _route(self) -> None:
        Seen.api.append(f"{self.command} {self.path}")
        Seen.headers.append({name.lower(): value for name, value in self.headers.items()})
        if self.path.startswith("/v2/vaults"):
            _answer(self, 200, {"data": [], "nextCursor": None})
            return
        details: list[object] = []
        error = {"code": "session_paused", "message": "Paused.", "details": details}
        _answer(self, 401, {"error": {**error, "requestId": None}})

    def do_GET(self) -> None:
        self._route()

    def do_DELETE(self) -> None:
        self._route()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - the base's name
        del format, args


def _serve(handler: type[BaseHTTPRequestHandler]) -> Iterator[int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


@pytest.fixture(scope="module")
def proxy_port() -> Iterator[int]:
    yield from _serve(Proxy)


@pytest.fixture(scope="module")
def api_url() -> Iterator[str]:
    for port in _serve(Api):
        yield f"http://127.0.0.1:{port}"


@pytest.fixture
def behind(monkeypatch: pytest.MonkeyPatch, proxy_port: int) -> None:
    """A shell that `onecli connect` set up: the gateway is the proxy, the API is not exempt."""
    clear_proxies(monkeypatch)
    gateway = f"http://x:{TOKEN}@127.0.0.1:{proxy_port}"
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.setenv(name, gateway)
    monkeypatch.setenv("NO_PROXY", "example.invalid")
    Seen.proxy.clear()
    Seen.api.clear()
    Seen.headers.clear()


@pytest.fixture
def company(monkeypatch: pytest.MonkeyPatch, proxy_port: int) -> None:
    """A company proxy with a user and a password. It must still be used."""
    clear_proxies(monkeypatch)
    for name in ("HTTP_PROXY", "http_proxy"):
        monkeypatch.setenv(name, f"http://user:pass@127.0.0.1:{proxy_port}")
    monkeypatch.setenv("NO_PROXY", "example.invalid")
    Seen.proxy.clear()
    Seen.api.clear()
    Seen.headers.clear()


class TestTheSyncClient:
    @pytest.mark.usefixtures("behind")
    def test_a_session_reads_the_apis_own_401_behind_the_gateway(self, api_url: str) -> None:
        with OneCLI.agent_session(url=api_url, token=TOKEN, max_retries=0) as me:
            with pytest.raises(OneCLIApiError) as status:
                me.status()
            with pytest.raises(OneCLIApiError) as end:
                me.end()
        for caught in (status, end):
            assert (caught.value.status_code, caught.value.code) == (401, "session_paused")
        assert Seen.api == ["GET /v2/agent-sessions/me", "DELETE /v2/agent-sessions/me"]
        assert Seen.proxy == []

    @pytest.mark.usefixtures("behind")
    def test_a_managing_key_never_rides_through_the_gateway(self, api_url: str) -> None:
        with OneCLI(key=KEY, url=api_url, max_retries=0) as oc:
            assert oc.vaults.list().data == []
        assert Seen.proxy == []
        assert [sent["authorization"] for sent in Seen.headers] == [f"Bearer {KEY}"]

    @pytest.mark.usefixtures("company")
    def test_a_company_proxy_is_still_used(self, api_url: str) -> None:
        with OneCLI(key=KEY, url=api_url, max_retries=0) as oc, pytest.raises(OneCLIApiError):
            oc.vaults.list()
        assert Seen.proxy == [f"GET {api_url}/v2/vaults"]
        assert Seen.api == []


class TestTheAsyncClient:
    pytestmark = pytest.mark.anyio

    @pytest.mark.usefixtures("behind")
    async def test_a_session_reads_the_apis_own_401_behind_the_gateway(self, api_url: str) -> None:
        async with AsyncOneCLI.agent_session(url=api_url, token=TOKEN, max_retries=0) as me:
            with pytest.raises(OneCLIApiError) as status:
                await me.status()
            with pytest.raises(OneCLIApiError) as end:
                await me.end()
        for caught in (status, end):
            assert (caught.value.status_code, caught.value.code) == (401, "session_paused")
        assert Seen.api == ["GET /v2/agent-sessions/me", "DELETE /v2/agent-sessions/me"]
        assert Seen.proxy == []

    @pytest.mark.usefixtures("behind")
    async def test_a_managing_key_never_rides_through_the_gateway(self, api_url: str) -> None:
        async with AsyncOneCLI(key=KEY, url=api_url, max_retries=0) as oc:
            assert (await oc.vaults.list()).data == []
        assert Seen.proxy == []
        assert [sent["authorization"] for sent in Seen.headers] == [f"Bearer {KEY}"]

    @pytest.mark.usefixtures("company")
    async def test_a_company_proxy_is_still_used(self, api_url: str) -> None:
        async with AsyncOneCLI(key=KEY, url=api_url, max_retries=0) as oc:
            with pytest.raises(OneCLIApiError):
                await oc.vaults.list()
        assert Seen.proxy == [f"GET {api_url}/v2/vaults"]
        assert Seen.api == []
