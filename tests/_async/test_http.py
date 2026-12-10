"""The transport's retry loop, with a clock the test owns: no real waiting.

The port of node-sdk's test/http.test.ts. Cancelling a call is tested in
tests/test_cancel.py.
"""

from __future__ import annotations

import json
import pickle
import re
from typing import Any, cast

import httpx2
import pytest

from onecli import OneCLIApiError, OneCLIError, OneCLIRequestError, ResponseInfo
from onecli._async._http import AsyncHttp
from onecli._wire import MAX_BODY, Method, Secret
from tests._async.recording import FakeClock, record, stub_client
from tests.stubs import (
    Answer,
    Chunks,
    RecordedCall,
    fail,
    in_order,
    json_answer,
    lost,
)

pytestmark = pytest.mark.anyio

URL = "https://api.test"
# Made from parts, so no key-shaped text is in this file.
BEARER = "_".join(["oc", "key", "transport0123456789"])
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


def make(
    *steps: httpx2.Response | Answer,
    clock: FakeClock,
    timeout: float = 10.0,
    max_retries: int = 2,
    seen: list[ResponseInfo] | None = None,
) -> tuple[AsyncHttp, list[RecordedCall]]:
    """A transport whose calls take the steps in order, and the list of calls made."""
    calls: list[RecordedCall] = []
    answer = in_order(*steps)
    http = AsyncHttp(
        URL,
        Secret(BEARER),
        timeout=timeout,
        max_retries=max_retries,
        on_response=None if seen is None else seen.append,
        http_client=stub_client(answer, calls),
        clock=clock,
    )
    return http, calls


class TestTryingACallAgain:
    async def test_tries_a_get_again_when_the_server_says_not_now(self) -> None:
        clock = FakeClock()
        http, calls = make(fail(503), json_answer(200, {"ok": True}), clock=clock)
        assert await http.json("GET", "/v2/vaults") == {"ok": True}
        assert len(calls) == 2
        # Half of the first cap of 0.5 s.
        assert clock.sleeps == [250]

    async def test_tries_a_get_again_when_no_answer_came(self) -> None:
        clock = FakeClock()
        http, calls = make(lost, lost, json_answer(200, {"ok": True}), clock=clock)
        assert await http.json("GET", "/v2/vaults") == {"ok": True}
        assert len(calls) == 3
        assert clock.sleeps == [250, 500]

    async def test_gives_up_after_max_retries_more_tries_with_the_last_error(self) -> None:
        http, calls = make(fail(503), fail(502), fail(504), clock=FakeClock())
        with pytest.raises(OneCLIApiError) as caught:
            await http.json("DELETE", "/v2/vaults/v1")
        assert caught.value.status_code == 504
        assert len(calls) == 3

    @pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422, 500])
    async def test_never_tries_a_final_answer_again(self, status: int) -> None:
        clock = FakeClock()
        http, calls = make(fail(status), clock=clock)
        with pytest.raises(OneCLIApiError) as caught:
            await http.json("GET", "/v2/vaults")
        assert caught.value.status_code == status
        assert len(calls) == 1
        assert clock.sleeps == []

    async def test_sends_a_post_with_no_key_once_after_a_lost_answer(self) -> None:
        clock = FakeClock()
        http, calls = make(lost, clock=clock)
        with pytest.raises(OneCLIError) as caught:
            await http.json("POST", "/v2/agent-sessions", body={"vaultId": "v1"})
        assert not isinstance(caught.value, OneCLIRequestError)
        assert str(caught.value) == "Could not reach api.test."
        assert len(calls) == 1
        assert clock.sleeps == []

    @pytest.mark.parametrize("status", [502, 503, 504])
    async def test_sends_a_post_with_no_key_once_on_not_now_too(self, status: int) -> None:
        http, calls = make(fail(status), clock=FakeClock())
        with pytest.raises(OneCLIApiError) as caught:
            await http.json("POST", "/v2/agent-sessions", body={})
        assert caught.value.status_code == status
        assert len(calls) == 1

    async def test_sends_a_patch_once_when_no_answer_came(self) -> None:
        http, calls = make(lost, clock=FakeClock())
        with pytest.raises(OneCLIError):
            await http.json("PATCH", "/v2/vaults/v1", body={})
        assert len(calls) == 1

    @pytest.mark.parametrize("method", ["POST", "PATCH"])
    async def test_tries_any_call_again_on_429(self, method: Method) -> None:
        http, calls = make(fail(429), json_answer(200, {"ok": True}), clock=FakeClock())
        assert await http.json(method, "/v2/agent-sessions", body={}) == {"ok": True}
        assert len(calls) == 2


class TestADeleteThatIsSentAgain:
    """Its 404 is "done" when an earlier try of the same call may have run."""

    @pytest.mark.parametrize("first", [lost, fail(502), fail(503), fail(504)])
    async def test_a_404_after_a_try_that_may_have_run_counts_as_done(
        self, first: httpx2.Response | Answer
    ) -> None:
        seen: list[ResponseInfo] = []
        http, calls = make(first, fail(404), clock=FakeClock(), seen=seen)
        assert await http.json("DELETE", "/v2/vaults/v1") is None
        assert len(calls) == 2
        # The hook is told about every try, with the real status.
        assert [info.status for info in seen][1] == 404

    async def test_a_404_stays_done_however_many_tries_came_before(self) -> None:
        http, calls = make(lost, fail(429), fail(404), clock=FakeClock())
        assert await http.json("DELETE", "/v2/vaults/v1") is None
        assert len(calls) == 3

    async def test_a_404_on_the_first_try_is_still_an_error(self) -> None:
        http, calls = make(fail(404), clock=FakeClock())
        with pytest.raises(OneCLIApiError) as caught:
            await http.json("DELETE", "/v2/vaults/v1")
        assert caught.value.status_code == 404
        assert len(calls) == 1

    async def test_a_404_after_a_429_is_an_error_the_limiter_answered_before_the_call_ran(
        self,
    ) -> None:
        http, calls = make(fail(429), fail(404), clock=FakeClock())
        with pytest.raises(OneCLIApiError) as caught:
            await http.json("DELETE", "/v2/vaults/v1")
        assert caught.value.status_code == 404
        assert len(calls) == 2

    async def test_the_rule_is_for_delete_only(self) -> None:
        http, calls = make(lost, fail(404), clock=FakeClock())
        with pytest.raises(OneCLIApiError) as caught:
            await http.json("GET", "/v2/vaults/v1")
        assert caught.value.status_code == 404
        assert len(calls) == 2


class TestTheIdempotencyKey:
    async def test_is_made_once_for_a_call_and_sent_again_on_every_try(self) -> None:
        http, calls = make(lost, fail(503), json_answer(201, {"id": "v1"}), clock=FakeClock())
        answer = await http.json("POST", "/v2/vaults", body={"name": "Prod"}, keyed=True)
        assert answer == {"id": "v1"}
        keys = [call.headers.get("idempotency-key") for call in calls]
        assert len(keys) == 3
        assert UUID.fullmatch(keys[0] or "")
        assert len(set(keys)) == 1
        # The same body on every try, or the server would refuse the key.
        assert len({json.dumps(call.body) for call in calls}) == 1

    async def test_is_a_new_one_for_each_call(self) -> None:
        http, calls = make(json_answer(201, {}), json_answer(201, {}), clock=FakeClock())
        await http.json("POST", "/v2/vaults", body={}, keyed=True)
        await http.json("POST", "/v2/vaults", body={}, keyed=True)
        assert calls[0].headers["idempotency-key"] != calls[1].headers["idempotency-key"]

    async def test_is_the_callers_own_when_one_is_given_and_tried_again_too(self) -> None:
        http, calls = make(lost, json_answer(201, {}), clock=FakeClock())
        await http.json("POST", "/v2/vaults", body={}, keyed=True, idempotency_key="mine")
        assert [call.headers.get("idempotency-key") for call in calls] == ["mine", "mine"]

    async def test_is_never_added_to_a_post_whose_route_refuses_one(self) -> None:
        http, calls = make(json_answer(201, {}), clock=FakeClock())
        await http.json("POST", "/v2/agent-sessions", body={})
        assert "idempotency-key" not in calls[0].headers

    async def test_is_never_added_to_a_call_that_is_not_a_post(self) -> None:
        steps = (json_answer(200, {}), json_answer(200, {}), json_answer(204))
        http, calls = make(*steps, clock=FakeClock())
        await http.json("GET", "/v2/vaults", keyed=True)
        await http.json("PUT", "/v2/services/s1/value", body={}, keyed=True)
        await http.json("DELETE", "/v2/vaults/v1", keyed=True)
        for call in calls:
            assert "idempotency-key" not in call.headers

    async def test_is_not_added_when_retries_are_off(self) -> None:
        http, calls = make(json_answer(201, {}), clock=FakeClock(), max_retries=0)
        await http.json("POST", "/v2/vaults", body={}, keyed=True)
        assert "idempotency-key" not in calls[0].headers

    async def test_a_409_on_a_later_try_means_the_first_try_still_runs(self) -> None:
        http, calls = make(lost, fail(409), json_answer(201, {"id": "v1"}), clock=FakeClock())
        assert await http.json("POST", "/v2/vaults", body={}, keyed=True) == {"id": "v1"}
        assert len(calls) == 3

    async def test_a_409_marked_as_a_replay_is_the_first_tries_own_answer(self) -> None:
        replay = fail(409, {"idempotent-replayed": "true"})
        http, calls = make(lost, replay, clock=FakeClock())
        with pytest.raises(OneCLIApiError) as caught:
            await http.json("POST", "/v2/vaults", body={}, keyed=True)
        assert caught.value.status_code == 409
        assert len(calls) == 2

    async def test_a_409_on_the_first_try_is_final(self) -> None:
        http, calls = make(fail(409), clock=FakeClock())
        with pytest.raises(OneCLIApiError) as caught:
            await http.json("POST", "/v2/vaults", body={}, keyed=True)
        assert caught.value.status_code == 409
        assert len(calls) == 1

    @pytest.mark.parametrize("key", ["", "two words", "a\nb", "clé", "k" * 256, 7], ids=repr)
    async def test_refuses_a_key_the_server_would_refuse_before_any_call(self, key: str) -> None:
        http, calls = make(clock=FakeClock())
        with pytest.raises(OneCLIError) as caught:
            await http.json("POST", "/v2/vaults", body={}, keyed=True, idempotency_key=key)
        assert str(caught.value) == (
            "idempotency_key must be 1 to 255 letters, digits or signs, with no space."
        )
        assert calls == []

    async def test_takes_a_key_of_255_visible_characters(self) -> None:
        http, calls = make(json_answer(201, {}), clock=FakeClock())
        await http.json("POST", "/v2/vaults", body={}, keyed=True, idempotency_key="k" * 255)
        assert calls[0].headers["idempotency-key"] == "k" * 255


class TestHowLongACallMayTake:
    async def test_waits_as_long_as_the_servers_retry_after_says(self) -> None:
        clock = FakeClock()
        http, calls = make(fail(429, {"retry-after": "2"}), json_answer(200, {}), clock=clock)
        await http.json("GET", "/v2/vaults")
        assert len(calls) == 2
        assert clock.sleeps == [2125]

    async def test_stops_when_retry_after_is_past_the_calls_time(self) -> None:
        clock = FakeClock()
        http, calls = make(fail(429, {"retry-after": "60"}), clock=clock)
        with pytest.raises(OneCLIApiError) as caught:
            await http.json("GET", "/v2/vaults")
        assert caught.value.status_code == 429
        assert caught.value.retry_after == 60
        assert len(calls) == 1
        assert clock.sleeps == []

    async def test_gives_every_try_the_timeout_and_one_limit_for_all(self) -> None:
        clock = FakeClock()

        def slow(ms: float) -> Answer:
            def step(call: RecordedCall) -> httpx2.Response:
                clock.advance(ms)
                return lost(call)

            return step

        # Three tries that each run out of time: 900 ms, 1000 ms, 350 ms.
        http, calls = make(slow(900), slow(1000), slow(350), clock=clock, timeout=1.0)
        with pytest.raises(OneCLIError):
            await http.json("GET", "/v2/vaults")
        assert len(calls) == 3
        assert clock.sleeps == [250, 500]
        # 3000 ms in all: 900 + 250 + 1000 + 500 leave 350 for the last try.
        assert [call.timeout for call in calls] == [1.0, 1.0, 0.35]

    async def test_makes_no_later_try_when_the_wait_would_end_after_the_limit(self) -> None:
        clock = FakeClock()

        def slow(call: RecordedCall) -> httpx2.Response:
            clock.advance(300)
            return lost(call)

        # 900 ms in all. Two tries and one wait take 850, and the next wait is 500.
        http, calls = make(slow, slow, slow, clock=clock, timeout=0.3)
        with pytest.raises(OneCLIError):
            await http.json("GET", "/v2/vaults")
        assert len(calls) == 2
        assert clock.sleeps == [250]

    async def test_max_retries_0_on_the_client_means_one_try(self) -> None:
        http, calls = make(fail(503), clock=FakeClock(), max_retries=0)
        with pytest.raises(OneCLIApiError) as caught:
            await http.json("GET", "/v2/vaults")
        assert caught.value.status_code == 503
        assert len(calls) == 1

    async def test_a_calls_own_max_retries_and_timeout_win(self) -> None:
        steps = (fail(503), fail(503), fail(503), fail(503))
        http, calls = make(*steps, clock=FakeClock(), max_retries=0)
        with pytest.raises(OneCLIApiError):
            await http.json("GET", "/v2/vaults", max_retries=3, timeout=2.0)
        assert len(calls) == 4
        assert calls[0].timeout == 2.0

    @pytest.mark.parametrize(
        ("options", "message"),
        [
            ({"max_retries": -1}, "max_retries must be a whole number from 0 to 10."),
            ({"max_retries": 1.5}, "max_retries must be a whole number from 0 to 10."),
            ({"max_retries": 11}, "max_retries must be a whole number from 0 to 10."),
            ({"max_retries": True}, "max_retries must be a whole number from 0 to 10."),
            ({"timeout": 0}, "The timeout must be a number of seconds above 0."),
            ({"timeout": -1}, "The timeout must be a number of seconds above 0."),
            ({"timeout": float("nan")}, "The timeout must be a number of seconds above 0."),
            ({"timeout": float("inf")}, "The timeout must be a number of seconds above 0."),
            ({"timeout": "5"}, "The timeout must be a number of seconds above 0."),
        ],
        ids=repr,
    )
    async def test_refuses_the_call_options_before_any_call(
        self, options: dict[str, Any], message: str
    ) -> None:
        http, calls = make(clock=FakeClock())
        with pytest.raises(OneCLIError, match=re.escape(message)):
            await http.json("GET", "/v2/vaults", **options)
        assert calls == []

    def test_refuses_bad_client_settings_when_the_client_is_made(self) -> None:
        with pytest.raises(OneCLIError, match="max_retries"):
            AsyncHttp(URL, Secret(BEARER), timeout=10.0, max_retries=-1)
        with pytest.raises(OneCLIError, match="timeout"):
            AsyncHttp(URL, Secret(BEARER), timeout=0, max_retries=2)


class TestOnResponse:
    async def test_is_told_about_every_answer_and_nothing_secret(self) -> None:
        clock = FakeClock()
        seen: list[ResponseInfo] = []

        def first(call: RecordedCall) -> httpx2.Response:
            del call
            clock.advance(40)
            return fail(503, {"x-request-id": "req_1"})

        def second(call: RecordedCall) -> httpx2.Response:
            del call
            clock.advance(25)
            return json_answer(200, {"ok": True}, {"x-request-id": "req_2"})

        http, _ = make(first, second, clock=clock, seen=seen)
        await http.json("GET", "/v2/vaults", query={"q": "private words"})
        assert seen == [
            ResponseInfo("GET", "/v2/vaults", 503, "req_1", 1, 40),
            ResponseInfo("GET", "/v2/vaults", 200, "req_2", 2, 25),
        ]
        assert BEARER not in repr(seen)
        assert "private words" not in repr(seen)

    async def test_is_told_about_a_try_that_got_no_answer_so_no_retry_is_silent(self) -> None:
        clock = FakeClock()
        seen: list[ResponseInfo] = []

        def lost(call: RecordedCall) -> httpx2.Response:
            del call
            clock.advance(30)
            msg = "refused"
            raise httpx2.ConnectError(msg)

        def found(call: RecordedCall) -> httpx2.Response:
            del call
            clock.advance(5)
            return json_answer(200, {}, {"x-request-id": "req_2"})

        http, _ = make(lost, found, clock=clock, seen=seen)
        await http.json("GET", "/v2/vaults")
        assert seen == [
            ResponseInfo("GET", "/v2/vaults", None, None, 1, 30),
            ResponseInfo("GET", "/v2/vaults", 200, "req_2", 2, 5),
        ]

    async def test_is_told_about_the_last_try_too_when_no_answer_ever_came(self) -> None:
        seen: list[ResponseInfo] = []
        http, _ = make(lost, lost, clock=FakeClock(), seen=seen, max_retries=1)
        with pytest.raises(OneCLIError, match="Could not reach"):
            await http.json("GET", "/v2/vaults")
        assert [(info.attempt, info.status, info.request_id) for info in seen] == [
            (1, None, None),
            (2, None, None),
        ]

    async def test_cannot_fail_a_call_by_raising(self) -> None:
        def broken(info: ResponseInfo) -> None:
            del info
            msg = "the logger broke"
            raise RuntimeError(msg)

        calls: list[RecordedCall] = []
        http = AsyncHttp(
            URL,
            Secret(BEARER),
            timeout=10.0,
            max_retries=2,
            on_response=broken,
            http_client=stub_client(in_order(json_answer(200, {"ok": True})), calls),
            clock=FakeClock(),
        )
        assert await http.json("GET", "/v2/vaults") == {"ok": True}

    def test_refuses_an_on_response_that_cannot_be_called(self) -> None:
        with pytest.raises(OneCLIError, match=r"on_response must be callable\."):
            AsyncHttp(
                URL, Secret(BEARER), timeout=10.0, max_retries=2, on_response=cast("Any", "log")
            )


class TestWhatIsSent:
    async def test_the_headers_of_a_call(self) -> None:
        http, calls = make(json_answer(200, {}), json_answer(200, {}), clock=FakeClock())
        await http.json("PATCH", "/v2/vaults/v1", body={"name": "née"})
        await http.json("GET", "/v2/health", anonymous=True)
        sent, public = calls
        assert sent.headers["accept"] == "application/json"
        assert sent.headers["content-type"] == "application/json"
        assert sent.headers["authorization"] == f"Bearer {BEARER}"
        assert sent.headers["onecli-client"].startswith("python-sdk/")
        # JSON as JSON.stringify writes it: no spaces, text as it is.
        assert sent.body == {"name": "née"}
        assert "content-type" not in public.headers
        assert "authorization" not in public.headers

    async def test_no_bearer_refuses_a_call_that_needs_one_before_it_is_sent(self) -> None:
        calls: list[RecordedCall] = []
        http = AsyncHttp(
            URL,
            Secret(""),
            timeout=10.0,
            max_retries=0,
            http_client=stub_client(in_order(json_answer(200, {})), calls),
        )
        with pytest.raises(OneCLIError) as caught:
            await http.json("GET", "/v2/vaults")
        assert str(caught.value) == "No key: pass one to OneCLI(key=...) or set ONECLI_API_KEY."
        assert calls == []
        # A call that needs none still goes out, with no Authorization.
        await http.json("GET", "/v2/health", anonymous=True)
        assert "authorization" not in calls[0].headers

    async def test_the_query_is_written_as_url_search_params_writes_it(self) -> None:
        http, calls = make(json_answer(200, {}), clock=FakeClock())
        query = {"q": "a b&c=d/é~*", "limit": 5, "deleted": True, "cursor": None, "off": False}
        await http.json("GET", "/v2/vaults", query=query)
        assert calls[0].target == (
            "/v2/vaults?q=a+b%26c%3Dd%2F%C3%A9%7E*&limit=5&deleted=true&off=false"
        )

    async def test_the_sdks_own_client_keeps_no_cookie(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        set_cookie = json_answer(200, {}, {"set-cookie": "session=abc; Path=/"})
        calls = record(monkeypatch, in_order(set_cookie, json_answer(200, {})))
        http = AsyncHttp(URL, Secret(BEARER), timeout=10.0, max_retries=0)
        await http.json("GET", "/v2/vaults")
        await http.json("GET", "/v2/vaults")
        assert "cookie" not in calls[1].headers
        await http.aclose()


class TestWhatIsRead:
    @pytest.mark.parametrize("answer", [json_answer(204), httpx2.Response(200, content=b"")])
    async def test_an_empty_answer_is_none(self, answer: httpx2.Response) -> None:
        http, _ = make(answer, clock=FakeClock())
        assert await http.json("DELETE", "/v2/vaults/v1") is None

    @pytest.mark.parametrize("text", [b"<html>", b'{"a": NaN}', b"Infinity", b"{"])
    async def test_a_body_that_is_not_json_fails(self, text: bytes) -> None:
        http, _ = make(httpx2.Response(200, content=text), clock=FakeClock())
        with pytest.raises(OneCLIRequestError) as caught:
            await http.json("GET", "/v2/vaults")
        assert not isinstance(caught.value, OneCLIApiError)
        assert caught.value.status_code == 200
        assert str(caught.value) == (
            f"[URL={URL}/v2/vaults] [StatusCode=200] OneCLI answered with a body that is not JSON."
        )

    @pytest.mark.parametrize(
        ("answer", "said"),
        [
            (
                httpx2.Response(201, content=b"<html>"),
                "OneCLI answered with a body that is not JSON.",
            ),
            (httpx2.Response(201, content=b""), "OneCLI answered with no body."),
            (httpx2.Response(204), "OneCLI answered with no body."),
        ],
    )
    async def test_an_answer_that_cannot_be_read_says_the_call_may_have_run(
        self, answer: httpx2.Response, said: str
    ) -> None:
        # A call with ``if_lost`` shows something once: it ran, so the error says so.
        http, calls = make(answer, clock=FakeClock())
        with pytest.raises(OneCLIRequestError) as caught:
            await http.json("POST", "/v2/agent-sessions", body={}, if_lost="It may have run.")
        assert str(caught.value) == (
            f"[URL={URL}/v2/agent-sessions] [StatusCode={answer.status_code}] "
            f"{said} It may have run."
        )
        assert len(calls) == 1

    async def test_reads_text_as_text_decoder_does(self) -> None:
        body = b'\xef\xbb\xbf{"name": "caf\xc3\xa9 \xff"}'
        http, _ = make(httpx2.Response(200, content=body), clock=FakeClock())
        assert await http.json("GET", "/v2/vaults/v1") == {"name": "café \ufffd"}

    async def test_a_body_over_4_mib_is_final(self) -> None:
        clock = FakeClock()
        big = Chunks([b"x" * MAX_BODY, b"x"])
        http, calls = make(httpx2.Response(200, stream=big), clock=clock)
        with pytest.raises(OneCLIError) as caught:
            await http.json("GET", "/v2/vaults")
        assert str(caught.value) == "OneCLI answered with a body that is too large."
        assert len(calls) == 1
        assert clock.sleeps == []

    async def test_a_body_left_unread_is_ended_before_the_call_fails(self) -> None:
        # The pieces after the limit are read on and dropped once the response
        # is closed, so no layer under the body is left for the garbage collector.
        big = Chunks([b"x" * (MAX_BODY + 1), b"rest"])
        http, _ = make(httpx2.Response(200, stream=big), clock=FakeClock())
        with pytest.raises(OneCLIError, match=r"body that is too large"):
            await http.json("GET", "/v2/vaults")
        assert big.ended

    async def test_a_body_of_4_mib_is_read(self) -> None:
        body = json.dumps({"pad": "x" * (MAX_BODY - 20)}).encode()
        assert len(body) <= MAX_BODY
        http, _ = make(httpx2.Response(200, content=body), clock=FakeClock())
        answer = await http.json("GET", "/v2/vaults")
        assert isinstance(answer, dict)

    async def test_a_read_that_runs_past_the_try_is_a_timeout_and_tried_again(self) -> None:
        clock = FakeClock()
        slow = Chunks([b"{", b"}"], between=lambda: clock.advance(600))
        steps = (httpx2.Response(200, stream=slow), json_answer(200, {"ok": True}))
        http, calls = make(*steps, clock=clock, timeout=1.0)
        assert await http.json("GET", "/v2/vaults") == {"ok": True}
        assert len(calls) == 2

    async def test_a_read_that_runs_past_the_try_says_it_timed_out(self) -> None:
        clock = FakeClock()
        slow = Chunks([b"{", b"}"], between=lambda: clock.advance(600))
        http, _ = make(httpx2.Response(200, stream=slow), clock=clock, timeout=1.0, max_retries=0)
        with pytest.raises(OneCLIError, match=r"^The request to api\.test timed out\.$"):
            await http.json("GET", "/v2/vaults")

    async def test_a_broken_read_is_no_answer(self) -> None:
        def broken() -> None:
            msg = "connection reset"
            raise httpx2.ReadError(msg)

        steps = (
            httpx2.Response(200, stream=Chunks([b"{"], between=broken)),
            json_answer(200, {"ok": True}),
        )
        http, calls = make(*steps, clock=FakeClock())
        assert await http.json("GET", "/v2/vaults") == {"ok": True}
        assert len(calls) == 2
        http, _ = make(
            httpx2.Response(200, stream=Chunks([b"{"], between=broken)),
            clock=FakeClock(),
            max_retries=0,
        )
        with pytest.raises(OneCLIError, match=r"^Reading the answer from api\.test failed\.$"):
            await http.json("GET", "/v2/vaults")

    async def test_a_timeout_from_the_network_says_so(self) -> None:
        def slow(call: RecordedCall) -> httpx2.Response:
            del call
            msg = "timed out"
            raise httpx2.ConnectTimeout(msg)

        http, calls = make(slow, clock=FakeClock(), max_retries=0)
        with pytest.raises(OneCLIError, match=r"^The request to api\.test timed out\.$"):
            await http.json("GET", "/v2/vaults")
        assert len(calls) == 1

    @pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
    async def test_a_redirect_is_no_answer_and_never_followed(self, status: int) -> None:
        moved = httpx2.Response(status, headers={"location": "https://elsewhere.test/steal"})
        http, calls = make(moved, moved, moved, clock=FakeClock())
        with pytest.raises(OneCLIError) as caught:
            await http.json("GET", "/v2/vaults")
        assert str(caught.value) == "Could not reach api.test."
        assert [call.target for call in calls] == ["/v2/vaults"] * 3

    async def test_a_failure_keeps_no_trace_of_the_network_error(self) -> None:
        http, _ = make(lost, clock=FakeClock(), max_retries=0)
        with pytest.raises(OneCLIError) as caught:
            await http.json("GET", "/v2/vaults")
        assert caught.value.__cause__ is None
        assert caught.value.__context__ is None


class TestTheTransportItself:
    def test_refuses_a_client_of_the_wrong_kind(self) -> None:
        with pytest.raises(OneCLIError, match="http_client must be an httpx2"):
            AsyncHttp(
                URL, Secret(BEARER), timeout=1.0, max_retries=0, http_client=cast("Any", object())
            )

    async def test_closes_its_own_client_but_never_one_it_was_given(self) -> None:
        own = AsyncHttp(URL, Secret(BEARER), timeout=1.0, max_retries=0)
        await own.aclose()
        assert own._client.is_closed  # pyright: ignore[reportPrivateUsage]
        given = stub_client(in_order(), [])
        http = AsyncHttp(URL, Secret(BEARER), timeout=1.0, max_retries=0, http_client=given)
        await http.aclose()
        assert not given.is_closed
        await given.aclose()

    def test_shows_no_bearer_and_cannot_be_pickled(self) -> None:
        http = AsyncHttp(URL, Secret(BEARER), timeout=1.0, max_retries=0)
        assert BEARER not in repr(http)
        assert BEARER not in repr(vars(http))
        with pytest.raises(TypeError, match="cannot be pickled"):
            pickle.dumps(http)
