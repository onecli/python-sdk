"""When a failed call is tried again, and how long to wait.

The port of node-sdk's test/retry.test.ts.
"""

from __future__ import annotations

import pytest

from onecli import OneCLIError
from onecli._retry import (
    DEFAULT_MAX_RETRIES,
    MAX_RETRIES_LIMIT,
    NoAnswer,
    Outcome,
    RetryMethod,
    StatusAnswer,
    backoff_ms,
    check_max_retries,
    deleted_by_earlier_try,
    is_repeatable,
    may_have_run,
    should_retry,
    wait_ms,
)

NO_ANSWER = NoAnswer()


def status(code: int, *, replayed: bool = False) -> StatusAnswer:
    return StatusAnswer(code, replayed)


@pytest.mark.parametrize(
    ("method", "keyed", "expected"),
    [
        ("GET", False, True),
        ("PUT", False, True),
        ("DELETE", False, True),
        ("POST", True, True),
        ("POST", False, False),
        ("PATCH", False, False),
        ("PATCH", True, False),
    ],
)
def test_which_calls_are_safe_to_send_twice(
    method: RetryMethod, keyed: bool, expected: bool
) -> None:
    assert is_repeatable(method, keyed=keyed) is expected


# method, keyed, attempt, outcome, tried again?
@pytest.mark.parametrize(
    ("method", "keyed", "attempt", "outcome", "expected"),
    [
        # No answer: only a call that is safe to send twice.
        ("GET", False, 1, NO_ANSWER, True),
        ("PUT", False, 1, NO_ANSWER, True),
        ("DELETE", False, 1, NO_ANSWER, True),
        ("POST", True, 1, NO_ANSWER, True),
        ("POST", False, 1, NO_ANSWER, False),
        ("PATCH", False, 1, NO_ANSWER, False),
        # "Not now" answers follow the same rule.
        ("GET", False, 1, status(502), True),
        ("GET", False, 1, status(503), True),
        ("GET", False, 1, status(504), True),
        ("POST", True, 1, status(503), True),
        ("POST", False, 1, status(502), False),
        ("POST", False, 1, status(503), False),
        ("POST", False, 1, status(504), False),
        ("PATCH", False, 1, status(503), False),
        # The limiter answered before the call ran: every method.
        ("GET", False, 1, status(429), True),
        ("POST", False, 1, status(429), True),
        ("PATCH", False, 1, status(429), True),
        ("DELETE", False, 2, status(429), True),
        # Answers about the call itself are final.
        ("GET", False, 1, status(400), False),
        ("GET", False, 1, status(401), False),
        ("GET", False, 1, status(403), False),
        ("GET", False, 1, status(404), False),
        ("GET", False, 1, status(422), False),
        ("GET", False, 1, status(500), False),
        ("POST", True, 1, status(500), False),
        ("GET", False, 1, status(200), False),
        # 409: only a keyed POST, on a later try, when it is not a replay.
        ("POST", True, 2, status(409), True),
        ("POST", True, 3, status(409), True),
        ("POST", True, 1, status(409), False),
        ("POST", True, 2, status(409, replayed=True), False),
        ("POST", False, 2, status(409), False),
        ("PUT", False, 2, status(409), False),
        ("PATCH", False, 2, status(409), False),
    ],
)
def test_should_retry(
    method: RetryMethod, keyed: bool, attempt: int, outcome: Outcome, expected: bool
) -> None:
    assert should_retry(method=method, keyed=keyed, attempt=attempt, outcome=outcome) is expected


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        (NO_ANSWER, True),
        (status(502), True),
        (status(503), True),
        (status(504), True),
        # The limiter answered before the call ran.
        (status(429), False),
        (status(404), False),
        (status(500), False),
        (status(204), False),
    ],
)
def test_may_have_run(outcome: Outcome, expected: bool) -> None:
    assert may_have_run(outcome) is expected


@pytest.mark.parametrize(
    ("method", "outcome", "earlier", "expected"),
    [
        ("DELETE", status(404), True, True),
        # A 404 with no earlier try that may have run is the caller's to see.
        ("DELETE", status(404), False, False),
        ("DELETE", status(403), True, False),
        ("DELETE", NO_ANSWER, True, False),
        # The rule is for DELETE only.
        ("GET", status(404), True, False),
        ("PUT", status(404), True, False),
        ("POST", status(404), True, False),
    ],
)
def test_deleted_by_earlier_try(
    method: RetryMethod, outcome: Outcome, earlier: bool, expected: bool
) -> None:
    done = deleted_by_earlier_try(method, outcome, earlier_try_may_have_run=earlier)
    assert done is expected


class TestTheWaitBetweenTries:
    def test_is_random_between_0_and_a_cap_that_doubles_then_8_s_at_most(self) -> None:
        def almost_one() -> float:
            return 0.999999

        assert backoff_ms(1, lambda: 0) == 0
        assert backoff_ms(1, almost_one) == 499
        assert backoff_ms(2, almost_one) == 999
        assert backoff_ms(3, almost_one) == 1999
        assert backoff_ms(5, almost_one) == 7999
        assert backoff_ms(9, almost_one) == 7999
        assert backoff_ms(3, lambda: 0.5) == 1000

    def test_follows_the_servers_retry_after_with_a_little_spread_on_top(self) -> None:
        assert wait_ms(1, 2, lambda: 0) == 2000
        assert wait_ms(1, 2, lambda: 0.999999) == 2249
        assert wait_ms(4, 0.5, lambda: 0) == 500
        assert wait_ms(1, 0.0001, lambda: 0) == 1

    def test_uses_the_backoff_when_the_server_named_no_wait(self) -> None:
        assert wait_ms(2, None, lambda: 0.5) == 500

    def test_uses_the_real_random_by_default(self) -> None:
        assert 0 <= backoff_ms(1) < 500
        assert 1000 <= wait_ms(1, 1) < 1250


class TestMaxRetries:
    def test_is_2_by_default_and_10_at_most(self) -> None:
        assert DEFAULT_MAX_RETRIES == 2
        assert MAX_RETRIES_LIMIT == 10

    @pytest.mark.parametrize("value", [0, 1, 2, 10, 2.0])
    def test_takes(self, value: float) -> None:
        taken = check_max_retries(value)
        assert taken == value
        assert type(taken) is int

    @pytest.mark.parametrize(
        "value", [-1, 1.5, 11, float("nan"), float("inf"), True, False, "2", None]
    )
    def test_refuses(self, value: object) -> None:
        with pytest.raises(
            OneCLIError, match=r"^max_retries must be a whole number from 0 to 10\.$"
        ):
            check_max_retries(value)
