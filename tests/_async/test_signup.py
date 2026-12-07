"""``OneCLI.sign_up`` and ``AgentSignup.wait``.

The port of node-sdk's test/signup.test.ts, through the public client against
a stub transport, with a fake clock. Stopping a wait is in tests/test_cancel.py.
"""

from __future__ import annotations

import copy
import pickle
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from onecli import AsyncAgentSignup, AsyncOneCLI, OneCLIApiError, OneCLIError, SandboxAgent
from tests._async.recording import fake_clock, record
from tests.stubs import in_order, json_answer, v2_error

if TYPE_CHECKING:
    from collections.abc import Callable

    import httpx2

    from tests._async.recording import FakeClock
    from tests.stubs import RecordedCall

pytestmark = pytest.mark.anyio

URL = "https://api.test"
# Made from parts, so no key-shaped text is in this file.
POLL = "_".join(["oc", "poll", "signuptest0123456789"])
CRED = "_".join(["oc", "agent", "signuptest0123456789"])


def ahead(seconds: int) -> str:
    moment = datetime.now(UTC) + timedelta(seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def started(**change: object) -> dict[str, object]:
    return {
        "id": "sgn_1",
        "userCode": "BCDF-GHJK",
        "verificationUrl": "https://app.test/connect",
        "pollToken": POLL,
        "expiresAt": ahead(15 * 60),
        "interval": 5,
        **change,
    }


COLLECTED: dict[str, object] = {
    "id": "agt_1",
    "name": "research-bot",
    "vaultId": "vlt_1",
    "runtime": "linux",
    "provider": None,
    "kind": "claude",
    "createdAt": "2026-12-07T12:00:00.000Z",
    "expiresAt": None,
    "gateway": {"address": "gw.test:443", "scheme": "https"},
    "credential": CRED,
}


def api_error(status: int, code: str, headers: dict[str, str] | None = None) -> httpx2.Response:
    return json_answer(status, v2_error(code, f"{code} happened"), headers)


def pending() -> httpx2.Response:
    return api_error(400, "authorization_pending")


def lines(calls: list[RecordedCall]) -> list[str]:
    return [call.line for call in calls]


async def sign_up(*, max_retries: int | None = None) -> AsyncAgentSignup:
    return await AsyncOneCLI.sign_up(
        name="research-bot", runtime="linux", kind="claude", url=URL, max_retries=max_retries
    )


class Polls:
    """Answers a sign-up's start, then its polls from ``steps``, and notes when each came."""

    def __init__(
        self, clock: FakeClock, *steps: httpx2.Response, start: dict[str, object] | None = None
    ) -> None:
        self.clock = clock
        self.started_at = clock.now()
        self.times: list[float] = []
        self._steps = list(steps)
        self._start = start

    def __call__(self, call: RecordedCall) -> httpx2.Response:
        if not call.path.endswith("/token"):
            self.started_at = self.clock.now()
            return json_answer(201, self._start or started())
        self.times.append((self.clock.now() - self.started_at) / 1000)
        return self._steps.pop(0) if self._steps else pending()


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    return fake_clock(monkeypatch)


SIGNUP_SHOWS: list[Callable[[AsyncAgentSignup], str]] = [
    repr,
    str,
    lambda signup: f"{signup}",
    lambda signup: repr(vars(signup)),
    lambda signup: repr({"signup": signup, "list": [signup]}),
    lambda signup: str(Exception(f"failed for {signup}")),
]

AGENT_SHOWS: list[Callable[[SandboxAgent], str]] = [
    repr,
    str,
    lambda agent: f"{agent}",
    lambda agent: repr(vars(agent)),
    lambda agent: repr({"agent": agent, "list": [agent]}),
    lambda agent: str(Exception(f"failed for {agent}")),
    lambda agent: repr(agent.gateway),
]


class TestSignUp:
    async def test_starts_a_sign_up_with_no_key_and_answers_what_to_show(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, started())))
        signup = await sign_up()
        assert isinstance(signup, AsyncAgentSignup)
        assert signup.id == "sgn_1"
        assert signup.user_code == "BCDF-GHJK"
        assert signup.verification_url == "https://app.test/connect"
        assert signup.interval == 5
        assert lines(calls) == ["POST /v2/agent-signups"]
        assert calls[0].body == {"name": "research-bot", "runtime": "linux", "kind": "claude"}
        assert "authorization" not in calls[0].headers
        # The server refuses a key on this call.
        assert "idempotency-key" not in calls[0].headers
        assert clock.sleeps == []

    async def test_sends_only_the_words_the_sign_up_takes_never_home(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        del clock
        calls = record(monkeypatch, in_order(json_answer(201, started())))
        await AsyncOneCLI.sign_up(home="/srv/onecli", url=URL)
        assert calls[0].body == {}

    @pytest.mark.parametrize(
        ("url", "env", "origin"),
        [
            ("https://given.test", {}, "https://given.test"),
            (None, {"ONECLI_URL": "https://url.test"}, "https://url.test"),
            (None, {"ONECLI_API_HOST": "https://host.test"}, "https://host.test"),
            (None, {}, "https://api.onecli.sh"),
        ],
        ids=["the url option", "ONECLI_URL", "ONECLI_API_HOST", "the hosted API"],
    )
    async def test_goes_to(
        self,
        monkeypatch: pytest.MonkeyPatch,
        clock: FakeClock,
        url: str | None,
        env: dict[str, str],
        origin: str,
    ) -> None:
        del clock
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        calls = record(monkeypatch, in_order(json_answer(201, started())))
        await AsyncOneCLI.sign_up(url=url)
        assert calls[0].headers["host"] == origin.removeprefix("https://")
        assert calls[0].path == "/v2/agent-signups"

    @pytest.mark.parametrize("home", ["relative/dir", "/tmp/../etc", "/"])
    async def test_refuses_a_bad_home_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock, home: str
    ) -> None:
        del clock
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError):
            await AsyncOneCLI.sign_up(home=home, url=URL)
        assert calls == []

    async def test_is_tried_again_after_a_429_and_never_after_a_503(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        busy = api_error(429, "rate_limited", {"retry-after": "1"})
        calls = record(monkeypatch, in_order(busy, json_answer(201, started())))
        assert isinstance(await sign_up(), AsyncAgentSignup)
        assert len(calls) == 2
        assert len(clock.sleeps) == 1

        calls = record(monkeypatch, in_order(api_error(503, "unavailable")))
        with pytest.raises(OneCLIApiError) as caught:
            await sign_up()
        assert caught.value.status_code == 503
        assert len(calls) == 1

    @pytest.mark.parametrize(
        "change",
        [
            {"pollToken": None},
            {"id": "../agents"},
            {"userCode": "BCDF\x1b[2J"},
            {"verificationUrl": "javascript:alert(1)"},
            {"verificationUrl": "https://user:pass@app.test/connect"},
            {"verificationUrl": "https://app.test/connect\nRun this"},
            {"expiresAt": ""},
        ],
        ids=[
            "no poll token",
            "an id that is not safe in a path",
            "a user code with a control character",
            "a link that is not http or https",
            "a link with a password in it",
            "a link with a line break in it",
            "no end time",
        ],
    )
    async def test_refuses_an_answer_with(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock, change: dict[str, object]
    ) -> None:
        del clock
        record(monkeypatch, in_order(json_answer(201, started(**change))))
        with pytest.raises(OneCLIError) as caught:
            await sign_up()
        assert POLL not in str(caught.value)

    @pytest.mark.parametrize("interval", [0, 0.5, -3, "5", None, True, 5.5])
    async def test_polls_every_5_seconds_when_the_interval_is_not_a_whole_number_above_0(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock, interval: object
    ) -> None:
        del clock
        record(monkeypatch, in_order(json_answer(201, started(interval=interval))))
        assert (await sign_up()).interval == 5

    async def test_takes_a_whole_number_interval_written_as_a_float(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        del clock
        record(monkeypatch, in_order(json_answer(201, started(interval=7.0))))
        assert (await sign_up()).interval == 7


class TestThePollTokenNeverShows:
    @pytest.mark.parametrize(
        "show",
        SIGNUP_SHOWS,
        ids=["repr", "str", "f-string", "vars", "inside another object", "an error"],
    )
    async def test_in(
        self,
        monkeypatch: pytest.MonkeyPatch,
        clock: FakeClock,
        show: Callable[[AsyncAgentSignup], str],
    ) -> None:
        del clock
        record(monkeypatch, in_order(json_answer(201, started())))
        shown = show(await sign_up())
        assert POLL not in shown
        assert "signuptest" not in shown

    async def test_repr_shows_what_to_show_the_person(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        del clock
        record(monkeypatch, in_order(json_answer(201, started())))
        signup = await sign_up()
        assert repr(signup) == (
            f"AsyncAgentSignup(id='sgn_1', user_code='BCDF-GHJK', "
            f"verification_url='https://app.test/connect', "
            f"expires_at={signup.expires_at!r}, interval=5)"
        )
        assert str(signup) == "AsyncAgentSignup(sgn_1)"
        assert not hasattr(signup, "poll_token")

    async def test_cannot_be_pickled_or_copied_with_its_token(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        del clock
        record(monkeypatch, in_order(json_answer(201, started())))
        signup = await sign_up()
        with pytest.raises(TypeError, match="cannot be pickled"):
            pickle.dumps(signup)
        with pytest.raises(TypeError, match="cannot be pickled"):
            copy.deepcopy(signup)

    async def test_nor_in_an_error_that_quotes_it_back(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        del clock
        echo = json_answer(400, v2_error("bad_request", f"pollToken {POLL} is wrong"))
        record(monkeypatch, in_order(json_answer(201, started()), echo))
        signup = await sign_up()
        with pytest.raises(OneCLIApiError) as caught:
            await signup.wait()
        assert POLL not in str(caught.value)
        assert POLL not in repr(caught.value)


class TestWait:
    async def test_polls_each_interval_until_the_person_approves(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        polls = Polls(clock, pending(), pending(), json_answer(200, COLLECTED))
        calls = record(monkeypatch, polls)
        signup = await sign_up()
        agent = await signup.wait()
        # The first poll waits an interval too.
        assert polls.times == [5, 10, 15]
        assert lines(calls) == [
            "POST /v2/agent-signups",
            "POST /v2/agent-signups/sgn_1/token",
            "POST /v2/agent-signups/sgn_1/token",
            "POST /v2/agent-signups/sgn_1/token",
        ]
        for call in calls[1:]:
            assert call.body == {"pollToken": POLL}
            assert "authorization" not in call.headers
            assert "idempotency-key" not in call.headers
        assert isinstance(agent, SandboxAgent)
        assert (agent.id, agent.name, agent.vault_id, agent.runtime) == (
            "agt_1",
            "research-bot",
            "vlt_1",
            "linux",
        )
        assert agent.credential == CRED

    async def test_answers_everything_the_sandbox_needs_in_the_home_the_sign_up_named(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        record(monkeypatch, Polls(clock, json_answer(200, COLLECTED)))
        signup = await AsyncOneCLI.sign_up(home="/srv/onecli", url=URL)
        agent = await signup.wait()
        env = agent.env
        assert env["ONECLI_AGENT_CREDENTIAL"] == CRED
        assert env["ONECLI_AGENT_ID"] == "agt_1"
        assert env["ONECLI_VAULT_ID"] == "vlt_1"
        assert env["ONECLI_API_HOST"] == URL
        assert env["HTTPS_PROXY"] == f"https://x:{CRED}@gw.test:443"
        assert env["NODE_EXTRA_CA_CERTS"] == "/srv/onecli/gateway-ca.pem"
        assert "/v1/install/connect" in agent.setup_command
        assert CRED not in agent.setup_command
        assert agent.allow_hosts == ["gw.test", "api.test"]
        assert agent.base_url("api.example.com") == "https://gw.test/r/api.example.com"
        assert str(agent) == "SandboxAgent(agt_1)"
        assert not hasattr(agent, "disconnect")

    async def test_still_answers_the_credential_when_the_gateway_is_broken(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        broken = {**COLLECTED, "gateway": {"address": "x y", "scheme": "ftp"}}
        record(monkeypatch, Polls(clock, json_answer(200, broken)))
        agent = await (await sign_up()).wait()
        # Not lost: it can be stored, and used once the server is fixed.
        assert agent.credential == CRED
        with pytest.raises(OneCLIError):
            _ = agent.env

    async def test_waits_longer_after_slow_down_or_the_retry_after_when_longer(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        polls = Polls(
            clock,
            api_error(400, "slow_down"),
            api_error(400, "slow_down", {"retry-after": "30"}),
            pending(),
            json_answer(200, COLLECTED),
        )
        record(monkeypatch, polls)
        await (await sign_up()).wait()
        assert polls.times == [5, 15, 45, 75]

    async def test_waits_the_retry_after_of_a_429(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        busy = api_error(429, "rate_limited", {"retry-after": "60"})
        polls = Polls(clock, busy, json_answer(200, COLLECTED))
        record(monkeypatch, polls)
        await (await sign_up(max_retries=0)).wait()
        assert polls.times == [5, 65]

    @pytest.mark.parametrize(
        ("code", "status"),
        [
            ("access_denied", 400),
            ("expired_token", 400),
            ("internal", 500),
        ],
    )
    async def test_stops_with_the_server_error(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock, code: str, status: int
    ) -> None:
        calls = record(monkeypatch, Polls(clock, api_error(status, code)))
        signup = await sign_up()
        with pytest.raises(OneCLIApiError) as caught:
            await signup.wait()
        assert (caught.value.code, caught.value.status_code) == (code, status)
        assert len(calls) == 2

    async def test_says_the_sign_up_is_over_when_the_server_no_longer_has_it(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        # A computer that slept past the end wakes up to this: the server deleted the sign-up.
        calls = record(monkeypatch, Polls(clock, api_error(401, "unauthenticated")))
        signup = await sign_up()
        with pytest.raises(OneCLIError, match="the server no longer has it") as caught:
            await signup.wait()
        assert not isinstance(caught.value, OneCLIApiError)
        cause = caught.value.__cause__
        assert isinstance(cause, OneCLIApiError)
        assert (cause.code, cause.status_code) == ("unauthenticated", 401)
        assert len(calls) == 2

    async def test_stops_by_itself_one_interval_after_the_sign_up_ends(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        polls = Polls(clock)
        record(monkeypatch, polls)
        signup = await sign_up()
        with pytest.raises(OneCLIError, match=r"OneCLI\.sign_up\(\)") as caught:
            await signup.wait()
        assert not isinstance(caught.value, OneCLIApiError)
        # A poll every 5 seconds until 15 minutes and 5 seconds. The end time is
        # read against the real clock, so the last wait can be a little shorter.
        assert len(polls.times) == (15 * 60 + 5) // 5
        assert 15 * 60 + 4 < polls.times[-1] <= 15 * 60 + 5

    async def test_stops_after_15_minutes_when_the_end_time_is_not_a_date(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        polls = Polls(clock, start=started(expiresAt="soon"))
        record(monkeypatch, polls)
        signup = await sign_up()
        with pytest.raises(OneCLIError, match=r"OneCLI\.sign_up\(\)"):
            await signup.wait()
        assert polls.times[-1] == 15 * 60 + 5
        assert len(polls.times) == (15 * 60 + 5) // 5

    async def test_reads_an_end_time_with_no_zone_as_utc(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        polls = Polls(clock, start=started(expiresAt=ahead(60).removesuffix("Z")))
        record(monkeypatch, polls)
        signup = await sign_up()
        with pytest.raises(OneCLIError, match=r"OneCLI\.sign_up\(\)"):
            await signup.wait()
        assert len(polls.times) == 13
        assert 64 < polls.times[-1] <= 65

    async def test_a_second_wait_after_the_agent_came_makes_no_call(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        calls = record(monkeypatch, Polls(clock, json_answer(200, COLLECTED)))
        signup = await sign_up()
        first = await signup.wait()
        assert await signup.wait() is first
        assert len(calls) == 2

    async def test_can_wait_again_after_an_error_and_keeps_the_longer_interval(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        polls = Polls(
            clock,
            api_error(400, "slow_down"),
            api_error(500, "internal"),
            json_answer(200, COLLECTED),
        )
        record(monkeypatch, polls)
        signup = await sign_up()
        with pytest.raises(OneCLIApiError):
            await signup.wait()
        assert isinstance(await signup.wait(), SandboxAgent)
        assert polls.times == [5, 15, 25]


class TestTheAgentNeverShowsItsCredential:
    @pytest.mark.parametrize(
        "show",
        AGENT_SHOWS,
        ids=["repr", "str", "f-string", "vars", "inside another object", "an error", "gateway"],
    )
    async def test_in(
        self,
        monkeypatch: pytest.MonkeyPatch,
        clock: FakeClock,
        show: Callable[[SandboxAgent], str],
    ) -> None:
        record(monkeypatch, Polls(clock, json_answer(200, COLLECTED)))
        shown = show(await (await sign_up()).wait())
        assert CRED not in shown
        assert "signuptest" not in shown

    async def test_repr_shows_the_fields_and_redacted_for_the_credential(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        record(monkeypatch, Polls(clock, json_answer(200, COLLECTED)))
        agent = await (await sign_up()).wait()
        assert repr(agent) == (
            "SandboxAgent(id='agt_1', name='research-bot', vault_id='vlt_1', "
            "runtime='linux', provider=None, expires_at=None, "
            "gateway=AgentGateway(address='gw.test:443', scheme='https'), "
            "credential='[redacted]')"
        )

    async def test_cannot_be_pickled_or_copied_with_its_credential(
        self, monkeypatch: pytest.MonkeyPatch, clock: FakeClock
    ) -> None:
        record(monkeypatch, Polls(clock, json_answer(200, COLLECTED)))
        agent = await (await sign_up()).wait()
        assert "credential" not in vars(agent)
        assert "env" not in vars(agent)
        with pytest.raises(TypeError, match="cannot be pickled"):
            pickle.dumps(agent)
        with pytest.raises(TypeError, match="cannot be pickled"):
            copy.deepcopy(agent)
