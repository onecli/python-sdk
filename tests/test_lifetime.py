"""How long an agent lives. The port of node-sdk's test/lifetime.test.ts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from onecli import OneCLIError
from onecli._lifetime import (
    DEFAULT_TTL_SECONDS,
    MAX_TTL_SECONDS,
    MIN_TTL_SECONDS,
    iso_datetime,
    iso_ms,
    now_ms,
    resolve_expiry,
)

NOW_MOMENT = datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC)
NOW = int(NOW_MOMENT.timestamp() * 1000)
CUSHION = 15_000


def at(ms: int) -> str:
    return iso_ms(NOW + ms)


class TestAnAgentsLifetime:
    def test_is_one_hour_when_nothing_is_given(self) -> None:
        assert DEFAULT_TTL_SECONDS == 3600
        assert resolve_expiry(now=NOW) == at(3600_000 + CUSHION)

    def test_is_one_hour_too_when_no_expiry_is_false(self) -> None:
        assert resolve_expiry(no_expiry=False, now=NOW) == at(3600_000 + CUSHION)

    def test_never_expires_only_when_no_expiry_true_is_written(self) -> None:
        assert resolve_expiry(no_expiry=True, now=NOW) is None

    def test_turns_ttl_seconds_into_a_moment_a_little_long(self) -> None:
        assert resolve_expiry(ttl_seconds=MIN_TTL_SECONDS, now=NOW) == at(300_000 + CUSHION)
        assert resolve_expiry(ttl_seconds=7200, now=NOW) == at(7200_000 + CUSHION)
        # A whole number written as a float counts, as Number.isInteger says.
        assert resolve_expiry(ttl_seconds=7200.0, now=NOW) == at(7200_000 + CUSHION)

    def test_sends_the_longest_lifetime_a_little_short(self) -> None:
        assert resolve_expiry(ttl_seconds=MAX_TTL_SECONDS, now=NOW) == at(
            MAX_TTL_SECONDS * 1000 - CUSHION
        )

    @pytest.mark.parametrize(
        "ttl_seconds",
        [0, -1, 299, 300.5, MAX_TTL_SECONDS + 1, float("nan"), float("inf"), True, "600"],
    )
    def test_refuses_ttl_seconds_and_0_never_means_forever(self, ttl_seconds: object) -> None:
        with pytest.raises(OneCLIError, match=r"^ttl_seconds must be a whole number from 300 "):
            resolve_expiry(ttl_seconds=ttl_seconds, now=NOW)

    def test_passes_expires_at_on_a_datetime_as_iso_8601_a_string_as_it_is(self) -> None:
        assert resolve_expiry(expires_at=NOW_MOMENT + timedelta(minutes=1), now=NOW) == at(60_000)
        assert resolve_expiry(expires_at="2026-12-24T00:00:00Z", now=NOW) == "2026-12-24T00:00:00Z"

    def test_writes_a_datetime_in_utc_with_milliseconds(self) -> None:
        moment = datetime(2026, 12, 24, 9, 30, 0, 123_999, tzinfo=timezone(timedelta(hours=2)))
        assert resolve_expiry(expires_at=moment) == "2026-12-24T07:30:00.123Z"

    def test_refuses_a_date_that_is_not_one(self) -> None:
        with pytest.raises(OneCLIError, match=r"^expires_at is not a valid date\.$"):
            resolve_expiry(expires_at=1_700_000_000, now=NOW)
        with pytest.raises(OneCLIError, match=r"^expires_at is empty\.$"):
            resolve_expiry(expires_at=" ", now=NOW)
        with pytest.raises(OneCLIError, match=r"^expires_at is empty\.$"):
            resolve_expiry(expires_at="\ufeff", now=NOW)

    def test_refuses_a_datetime_with_no_timezone(self) -> None:
        naive = datetime(2026, 12, 24)  # noqa: DTZ001 - the point of the test
        with pytest.raises(
            OneCLIError,
            match=r"^expires_at has no timezone\. Give one, like datetime\.now\(UTC\)\.$",
        ):
            resolve_expiry(expires_at=naive, now=NOW)

    @pytest.mark.parametrize(
        "given",
        [
            {"ttl_seconds": 600, "expires_at": NOW_MOMENT + timedelta(minutes=10)},
            {"ttl_seconds": 600, "no_expiry": True},
            {"expires_at": "2026-12-24T00:00:00Z", "no_expiry": True},
        ],
    )
    def test_refuses_two_lifetimes_at_once(self, given: dict[str, object]) -> None:
        with pytest.raises(
            OneCLIError, match=r"^Give only one of ttl_seconds, expires_at and no_expiry\.$"
        ):
            resolve_expiry(**given, now=NOW)

    @pytest.mark.parametrize("no_expiry", ["yes", None, 1])
    def test_refuses_a_no_expiry_that_is_not_true_or_false(self, no_expiry: object) -> None:
        with pytest.raises(OneCLIError, match=r"^no_expiry must be True, or left out\.$"):
            resolve_expiry(no_expiry=no_expiry, now=NOW)


def test_now_ms_is_the_clock_in_milliseconds() -> None:
    before = int(datetime.now(UTC).timestamp() * 1000)
    now = now_ms()
    assert before - 1 <= now <= before + 1000
    # The real clock is used when no moment is given.
    assert resolve_expiry() is not None


@pytest.mark.parametrize(
    ("ms", "text"),
    [
        (0, "1970-01-01T00:00:00.000Z"),
        (1, "1970-01-01T00:00:00.001Z"),
        (NOW + 999, "2026-12-02T12:00:00.999Z"),
        (253_402_300_799_999, "9999-12-31T23:59:59.999Z"),
    ],
)
def test_iso_ms_writes_as_to_iso_string_does(ms: int, text: str) -> None:
    assert iso_ms(ms) == text


def test_iso_datetime_names_the_argument_in_its_error() -> None:
    with pytest.raises(OneCLIError, match=r"^to has no timezone"):
        iso_datetime(datetime(2026, 1, 1), "to")  # noqa: DTZ001 - the point of the test
    assert iso_datetime(datetime(1, 1, 1, tzinfo=UTC), "x") == "0001-01-01T00:00:00.000Z"
