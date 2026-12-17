"""No frame of the SDK holds a key or a token under a plain name when it raises.

A traceback can show the values of every frame it passed: a crash reporter
does, and so does ``traceback.TracebackException(capture_locals=True)``. So on
every failure path the SDK's own frames keep its credentials in a ``Secret``,
whose repr is redacted. What the caller passed stays in the caller's frames:
that is theirs to guard.
"""

from __future__ import annotations

import functools
import traceback
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import httpx2
import pytest

from onecli import (
    AsyncAgentSessionRequest,
    AsyncOneCLI,
    AsyncOneCLIAgentSession,
    AsyncOneCLIIdentity,
    OneCLIApiError,
    OneCLIError,
)
from onecli._async._http import AsyncHttp
from onecli._keys import assert_auth_key, assert_owner_key, assert_session_token, key_kind
from onecli._session_env import build_session_env
from onecli._wire import HiddenBody, Secret
from onecli.types import HeaderInjection
from tests._async.recording import fake_clock, record
from tests.stubs import in_order, json_answer, lost, v2_error

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from tests.stubs import Answer, RecordedCall

pytestmark = pytest.mark.anyio

URL = "https://api.test"
KEY = "_".join(["oc", "key", "framelocals0123456789"])
TOKEN = "_".join(["oc", "agent", "framelocals0123456789"])
POLL = "_".join(["oc", "poll", "framelocals0123456789"])
AUTH_KEY = "_".join(["oc", "auth", "framelocals0123456789"])
# A key of the caller's own, with no shape redact could know.
VALUE = "-".join(["sk", "live", "framelocals0123456789"])
# A password manager's own secrets: a 1Password service account token and a
# Bitwarden pairing code.
OP_TOKEN = "_".join(["ops", "framelocals0123456789"])
PAIRING = "_".join(["a1" * 32, "b2" * 32])
SECRETS = (KEY, TOKEN, POLL, AUTH_KEY, VALUE, OP_TOKEN, PAIRING)

BAD_GATEWAY = {"address": "not an address", "scheme": "ftp"}
STARTED = {"id": "ses_1", "name": "box", "vaultId": "vlt_1", "token": TOKEN, "expiresAt": None}
SELF = {"id": "ses_1", "name": "box", "vault": {"id": "vlt_1", "name": "ci"}, "expiresAt": None}
REQUEST = {
    "id": "asr_1",
    "userCode": "BCDF-GHJK",
    "verificationUrl": "https://app.test/connect",
    "pollToken": POLL,
    "expiresAt": (datetime.now(UTC) + timedelta(minutes=15)).isoformat(),
    "interval": 5,
}


def _repr(value: object) -> str:
    """``repr(value)``, or nothing for a value that has none (it holds itself, or is too deep).

    Such a value cannot be printed by a crash reporter either: it asks for the same repr.
    """
    try:
        return repr(value)
    except RecursionError:
        return ""


def shown(error: BaseException) -> list[str]:
    """Every local of an SDK frame on the error's way whose repr shows a secret."""
    found: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        trace = current.__traceback__
        while trace is not None:
            code = trace.tb_frame.f_code
            if "/src/onecli/" in code.co_filename:
                found.extend(
                    f"{code.co_name}: {name}"
                    for name, value in trace.tb_frame.f_locals.items()
                    if any(secret in _repr(value) for secret in SECRETS)
                )
            trace = trace.tb_next
        current = current.__cause__ or current.__context__
    # And as a crash reporter prints it: every frame with its values, the
    # test's own frames too. The error itself must be there, or nothing was read.
    # Python 3.11's traceback calls repr() on every local with no guard (3.12
    # and later guard it), so a value that has no repr makes the capture
    # itself raise there. A capture that cannot be made shows nothing: the
    # error is then printed without its values.
    try:
        summary = traceback.TracebackException.from_exception(error, capture_locals=True)
    except RecursionError:
        summary = traceback.TracebackException.from_exception(error)
    printed = "".join(summary.format())
    assert type(error).__name__ in printed
    found.extend(f"printed: {secret[:9]}" for secret in SECRETS if secret in printed)
    return found


async def failure(call: Callable[[], Awaitable[object]]) -> OneCLIError:
    with pytest.raises(OneCLIError) as caught:
        await call()
    return caught.value


def _not_text(secret: str) -> Any:
    """The secret as bytes, typed so a checker lets it through to the run-time check."""
    return secret.encode()


def owner() -> AsyncOneCLI:
    return AsyncOneCLI(key=KEY, url=URL, max_retries=0)


def identity() -> AsyncOneCLIIdentity:
    return AsyncOneCLI.identity(auth_key=AUTH_KEY, url=URL, max_retries=0)


def down(_call: RecordedCall) -> httpx2.Response:
    return json_answer(500, v2_error("internal", "Down."))


def not_json(_call: RecordedCall) -> httpx2.Response:
    # A body that is not JSON and holds a token and an auth key all the same.
    return httpx2.Response(200, content=f"<html>{TOKEN} {AUTH_KEY}</html>".encode())


@pytest.mark.parametrize("answer", [lost, down, not_json], ids=["no answer", "500", "not JSON"])
class TestACallThatFails:
    async def test_with_a_key_shows_no_key(
        self, monkeypatch: pytest.MonkeyPatch, answer: Answer
    ) -> None:
        record(monkeypatch, answer)
        assert shown(await failure(owner().vaults.list)) == []

    async def test_that_sends_a_services_value_shows_no_value(
        self, monkeypatch: pytest.MonkeyPatch, answer: Answer
    ) -> None:
        record(monkeypatch, answer)
        services = owner().services

        async def create() -> object:
            return await services.create(
                "vlt_1", kind="api_key", name="Stripe", value=VALUE, host_pattern="api.stripe.com"
            )

        async def set_value() -> object:
            return await services.set_value("svc_1", VALUE, if_match=1)

        assert shown(await failure(create)) == []
        assert shown(await failure(set_value)) == []

    async def test_that_connects_a_password_manager_shows_no_token_or_code(
        self, monkeypatch: pytest.MonkeyPatch, answer: Answer
    ) -> None:
        record(monkeypatch, answer)
        vaults = owner().vaults

        async def onepassword() -> object:
            return await vaults.connect_source(
                "vlt_1", provider="onepassword", service_account_token=OP_TOKEN
            )

        async def bitwarden() -> object:
            return await vaults.connect_source("vlt_1", provider="bitwarden", pairing_code=PAIRING)

        assert shown(await failure(onepassword)) == []
        assert shown(await failure(bitwarden)) == []

    async def test_with_a_sessions_token_shows_no_token(
        self, monkeypatch: pytest.MonkeyPatch, answer: Answer
    ) -> None:
        record(monkeypatch, answer)
        me = AsyncOneCLI.agent_session(token=TOKEN, url=URL, max_retries=0)
        assert shown(await failure(me.status)) == []
        # A 500 fails the end. No answer and a body that is not JSON do too.
        assert shown(await failure(me.end)) == []

    async def test_with_an_auth_key_shows_no_auth_key(
        self, monkeypatch: pytest.MonkeyPatch, answer: Answer
    ) -> None:
        record(monkeypatch, answer)
        own = identity()

        async def start() -> object:
            return await own.agent_sessions.create(services="all")

        assert shown(await failure(own.me)) == []
        assert shown(await failure(own.vaults.list)) == []
        assert shown(await failure(start)) == []

    async def test_that_makes_an_auth_key_shows_no_key(
        self, monkeypatch: pytest.MonkeyPatch, answer: Answer
    ) -> None:
        record(monkeypatch, answer)
        keys = owner().auth_keys

        async def create() -> object:
            return await keys.create("idn_1", name="runner")

        assert shown(await failure(create)) == []


def nested(status: int) -> Answer:
    # More brackets than Python reads, under the size limit, with a token inside.
    deep = 200_000
    content = ("[" * deep + f'"{TOKEN}"' + "]" * deep).encode()

    def answer(_call: RecordedCall) -> httpx2.Response:
        return httpx2.Response(status, content=content)

    return answer


class TestABodyThatJsonCannotCarry:
    """Nothing is sent, and the error is the SDK's own: no frame of json's is on its way."""

    async def test_shows_no_value_when_another_field_is_not_json(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        services = owner().services

        async def create() -> object:
            return await services.create(
                "vlt_1",
                kind="api_key",
                name="Stripe",
                value=VALUE,
                host_pattern="api.stripe.com",
                injection_config=object(),  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
            )

        error = await failure(create)
        assert str(error) == "The request body cannot be written as JSON."
        assert shown(error) == []
        assert error.__cause__ is None
        assert error.__context__ is None
        assert calls == []

    async def test_shows_no_value_when_the_value_is_bytes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        services = owner().services

        async def create() -> object:
            return await services.create(
                "vlt_1",
                kind="api_key",
                name="Stripe",
                value=VALUE.encode(),  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
                host_pattern="api.stripe.com",
            )

        async def set_value() -> object:
            return await services.set_value(
                "svc_1",
                VALUE.encode(),  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
                if_match=1,
            )

        for call in (create, set_value):
            error = await failure(call)
            assert str(error) == "The request body cannot be written as JSON."
            assert shown(error) == []
            assert error.__context__ is None
        assert calls == []


def dict_cycle() -> object:
    held: dict[str, object] = {}
    held["again"] = held
    return held


def list_cycle() -> object:
    held: list[object] = []
    held.append(held)
    return {"headers": held}


class TestAFieldThatHoldsItself:
    @pytest.mark.parametrize("make", [dict_cycle, list_cycle], ids=["a dict", "a list"])
    async def test_is_refused_and_shows_no_value(
        self, monkeypatch: pytest.MonkeyPatch, make: Callable[[], object]
    ) -> None:
        calls = record(monkeypatch)
        services = owner().services

        async def create() -> object:
            return await services.create(
                "vlt_1",
                kind="api_key",
                name="Stripe",
                value=VALUE,
                host_pattern="api.stripe.com",
                injection_config=make(),  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
            )

        error = await failure(create)
        assert str(error) == "A value that holds itself cannot be sent."
        assert shown(error) == []
        assert error.__context__ is None
        assert calls == []


def model_cycle() -> object:
    held = HeaderInjection(header_name="x-api-key")
    held.again = held  # ty: ignore[missing-attribute]  # pyright: ignore[reportAttributeAccessIssue]
    return held


def model_cycle_in_a_dict() -> object:
    return {"inner": model_cycle()}


def model_with_a_field_that_is_not_json() -> object:
    odd = HeaderInjection(header_name="x-api-key")
    odd.more = object()  # ty: ignore[missing-attribute]  # pyright: ignore[reportAttributeAccessIssue]
    return odd


def nested_too_deep() -> object:
    top: dict[str, object] = {}
    inner = top
    for _ in range(100_000):
        deeper: dict[str, object] = {}
        inner["a"] = deeper
        inner = deeper
    return top


class TestAFieldThatCannotBeWalked:
    """Each of these raised an error that is not a OneCLIError out of ``to_wire``."""

    @pytest.mark.parametrize(
        ("make", "words"),
        [
            (model_cycle, "A value that holds itself cannot be sent."),
            (model_cycle_in_a_dict, "A value that holds itself cannot be sent."),
            (nested_too_deep, "A value nested too deep cannot be sent."),
            (model_with_a_field_that_is_not_json, "The request body cannot be written as JSON."),
        ],
        ids=[
            "a model that holds itself",
            "the same inside a dict",
            "nested too deep",
            "a model with a field that is not JSON",
        ],
    )
    async def test_is_refused_with_a_onecli_error_and_shows_no_value(
        self, monkeypatch: pytest.MonkeyPatch, make: Callable[[], object], words: str
    ) -> None:
        calls = record(monkeypatch)
        services = owner().services

        async def create() -> object:
            return await services.create(
                "vlt_1",
                kind="api_key",
                name="Stripe",
                value=VALUE,
                host_pattern="api.stripe.com",
                injection_config=make(),  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
            )

        error = await failure(create)
        assert type(error) is OneCLIError
        assert str(error) == words
        # The chain is asked first. A chained error would hold a frame for
        # every level of the walk, each with the whole value, and the frame
        # scan below would then run for minutes before it could fail.
        assert error.__context__ is None
        assert error.__cause__ is None
        assert shown(error) == []
        assert calls == []


class TestAnAnswerNestedTooDeep:
    async def test_is_not_json_and_shows_no_part_of_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, nested(200))
        error = await failure(owner().vaults.list)
        assert str(error) == (
            f"[URL={URL}/v2/vaults] [StatusCode=200] OneCLI answered with a body that is not JSON."
        )
        assert shown(error) == []
        assert error.__context__ is None

    async def test_as_a_failed_answer_keeps_the_status_and_shows_no_part_of_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, nested(500))
        error = await failure(owner().vaults.list)
        assert isinstance(error, OneCLIApiError)
        assert str(error) == f"[URL={URL}/v2/vaults] [StatusCode=500] OneCLI returned 500"
        assert shown(error) == []
        assert error.__context__ is None


class TestAClientThatIsRefused:
    @pytest.mark.parametrize(
        "make",
        [
            lambda: AsyncOneCLI(key=TOKEN, url=URL),
            lambda: AsyncOneCLI(key=KEY, url="ftp://api.test"),
            lambda: AsyncOneCLI(key=KEY, url=URL, timeout=0),
            lambda: AsyncOneCLI.agent_session(token=KEY, url=URL),
            lambda: AsyncOneCLI.agent_session(token=TOKEN + " x", url=URL),
            lambda: AsyncOneCLI.agent_session(token=TOKEN, url="ftp://api.test"),
            lambda: AsyncOneCLI.agent_session(token=TOKEN, url=URL, max_retries=-1),
            lambda: AsyncOneCLI(key=AUTH_KEY, url=URL),
            lambda: AsyncOneCLI.agent_session(token=AUTH_KEY, url=URL),
            lambda: AsyncOneCLI.identity(auth_key=KEY, url=URL),
            lambda: AsyncOneCLI.identity(auth_key=TOKEN, url=URL),
            lambda: AsyncOneCLI.identity(auth_key=AUTH_KEY + "-x", url=URL),
            lambda: AsyncOneCLI.identity(auth_key=AUTH_KEY, url="ftp://api.test"),
            lambda: AsyncOneCLI.identity(auth_key=AUTH_KEY, url=URL, timeout=0),
        ],
        ids=[
            "a token as the key",
            "a key and a bad address",
            "a key and a bad timeout",
            "a key as the token",
            "a token with a space",
            "a token and a bad address",
            "a token and a bad retry count",
            "an auth key as the key",
            "an auth key as the token",
            "a key as the auth key",
            "a token as the auth key",
            "an auth key with a dash",
            "an auth key and a bad address",
            "an auth key and a bad timeout",
        ],
    )
    def test_shows_no_key_token_or_auth_key(self, make: Callable[[], object]) -> None:
        with pytest.raises(OneCLIError) as caught:
            make()
        assert shown(caught.value) == []

    @pytest.mark.parametrize(
        ("make", "words"),
        [
            (lambda: AsyncOneCLI(key=_not_text(KEY), url=URL), "key must be a str, not bytes"),
            (
                lambda: AsyncOneCLI.agent_session(token=_not_text(TOKEN), url=URL),
                "token must be a str, not bytes",
            ),
            (
                lambda: AsyncOneCLI.identity(auth_key=_not_text(AUTH_KEY), url=URL),
                "auth_key must be a str, not bytes",
            ),
        ],
        ids=["a key as bytes", "a token as bytes", "an auth key as bytes"],
    )
    def test_refuses_bytes_and_shows_no_part_of_them(
        self, make: Callable[[], object], words: str
    ) -> None:
        # Refused as every other bad setting is, never with a bare TypeError
        # from a frame that holds the value.
        with pytest.raises(OneCLIError, match=words) as caught:
            make()
        assert shown(caught.value) == []
        printed = "".join(
            traceback.TracebackException.from_exception(caught.value, capture_locals=True).format()
        )
        # No part of the value: not its start either.
        assert "framelocals" not in printed
        assert "oc_key_fr" not in printed
        assert "oc_agent_fr" not in printed
        assert "oc_auth_fr" not in printed


class TestASessionWhoseAnswerCannotBeUsed:
    async def test_shows_no_token_when_env_refuses_the_gateway(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(json_answer(201, {**STARTED, "gateway": BAD_GATEWAY})))
        session = await owner().agent_sessions.create(vault_id="vlt_1", services="all")
        assert session.token == TOKEN
        for read in (
            lambda: session.env,
            lambda: session.allow_hosts,
            lambda: session.base_url("h"),
        ):
            with pytest.raises(OneCLIError) as caught:
                read()
            assert shown(caught.value) == []

    async def test_shows_no_token_when_sandbox_refuses_the_gateway(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(json_answer(200, {**SELF, "gateway": BAD_GATEWAY})))
        me = AsyncOneCLI.agent_session(token=TOKEN, url=URL)
        assert shown(await failure(me.sandbox)) == []

    async def test_shows_no_token_when_its_own_end_fails(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        good = {"address": "gw.test:443", "scheme": "https"}
        record(monkeypatch, in_order(json_answer(200, {**SELF, "gateway": good}), down))
        session = await AsyncOneCLI.agent_session(token=TOKEN, url=URL, max_retries=0).sandbox()
        error = await failure(session.end)
        assert isinstance(error, OneCLIApiError)
        assert shown(error) == []


class TestANewAuthKey:
    async def test_shows_no_key_where_a_traceback_prints_the_answer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        created = {
            "id": "ak_1",
            "name": "runner",
            "createdAt": "2026-12-07T12:00:00.000Z",
            "expiresAt": "2027-03-07T12:00:00.000Z",
            "lastUsedAt": None,
            "key": AUTH_KEY,
        }
        record(monkeypatch, in_order(json_answer(201, created), down))
        keys = owner().auth_keys
        made = await keys.create("idn_1", name="runner")
        assert made.key == AUTH_KEY

        # A caller's own frame that holds the answer, as a crash reporter prints it.
        async def use() -> object:
            held = made
            await keys.list("idn_1")
            return held

        error = await failure(use)
        assert shown(error) == []
        printed = "".join(
            traceback.TracebackException.from_exception(error, capture_locals=True).format()
        )
        assert "held = CreatedAuthKey(id='ak_1'" in printed
        assert "oc_auth_fr" not in printed

    @pytest.mark.parametrize("secret", [KEY, TOKEN], ids=["a managing key", "a token"])
    async def test_shows_no_part_of_an_answer_that_is_refused_for_holding_no_auth_key(
        self, monkeypatch: pytest.MonkeyPatch, secret: str
    ) -> None:
        # Another kind of secret where the auth key should be: refused, and never shown.
        record(monkeypatch, in_order(json_answer(201, {"id": "ak_1", "key": secret})))
        keys = owner().auth_keys

        async def create() -> object:
            return await keys.create("idn_1", name="runner")

        error = await failure(create)
        assert "OneCLI answered without the auth key." in str(error)
        assert shown(error) == []


class TestAnAgentSessionRequest:
    async def test_shows_no_poll_token_when_the_servers_start_cannot_be_used(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(json_answer(201, {**REQUEST, "userCode": "not a code!"})))
        error = await failure(functools.partial(AsyncOneCLI.request_session, url=URL))
        assert "not safe to use" in str(error)
        assert shown(error) == []

    @pytest.mark.parametrize("answer", [lost, down], ids=["no answer", "500"])
    async def test_shows_no_poll_token_when_a_poll_fails(
        self, monkeypatch: pytest.MonkeyPatch, answer: Answer
    ) -> None:
        fake_clock(monkeypatch)
        calls = record(monkeypatch, in_order(json_answer(201, REQUEST), answer))
        request = await AsyncOneCLI.request_session(url=URL, max_retries=0)
        assert shown(await failure(request.wait)) == []
        # The poll did carry the token: the check above is not about an empty body.
        assert calls[-1].body == {"pollToken": POLL}


def test_the_holders_of_a_secret_never_show_it() -> None:
    assert repr(Secret(TOKEN)) == "[redacted]"
    hidden = HiddenBody({"pollToken": POLL})
    assert repr(hidden) == "[redacted]"
    assert hidden.reveal() == {"pollToken": POLL}


def test_the_checks_of_a_key_never_raise_from_a_frame_that_holds_it() -> None:
    # key_kind holds the plain value, so it never raises: what is not a str is no token.
    assert key_kind(_not_text(KEY)) == "none"
    # The checks read a Secret, and one that holds bytes is refused with no part shown.
    assert_owner_key(Secret(_not_text(KEY)))
    with pytest.raises(OneCLIError, match="needs an agent session's token") as caught:
        assert_session_token(Secret(_not_text(TOKEN)))
    assert shown(caught.value) == []
    with pytest.raises(OneCLIError, match="needs a machine's auth key") as caught:
        assert_auth_key(Secret(_not_text(AUTH_KEY)))
    assert shown(caught.value) == []


def test_the_check_itself_sees_a_secret_in_a_frame_of_the_sdk() -> None:
    # The test of the test: a key under a plain name in an SDK frame is found.
    with pytest.raises(OneCLIError) as caught:
        build_session_env(
            token=Secret(TOKEN),
            session_id=f"{KEY}!",
            vault_id="vlt_1",
            gateway=None,
            api_url=URL,
            home="/tmp/onecli",
        )
    assert shown(caught.value) == ["build_session_env: session_id", "printed: oc_key_fr"]


@pytest.mark.parametrize(
    "made",
    [
        AsyncOneCLI,
        AsyncOneCLIAgentSession,
        AsyncOneCLIIdentity,
        AsyncAgentSessionRequest,
        AsyncHttp,
    ],
)
def test_an_object_whose_making_was_refused_still_prints(made: type[object]) -> None:
    # A traceback prints the half-made object. Python 3.11 does not guard a repr that raises.
    half = object.__new__(made)
    assert repr(half).startswith(f"{made.__name__}(")
    assert str(half).startswith(f"{made.__name__}(")
