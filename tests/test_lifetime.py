"""How long an agent session lives. The port of node-sdk's lifetime tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest

from onecli import OneCLIError
from onecli._lifetime import MAX_TTL_SECONDS, MIN_TTL_SECONDS, iso_datetime, lifetime_fields

MOMENT = datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC)


class TestASessionsLifetime:
    def test_says_nothing_when_nothing_is_given_so_the_server_gives_one_hour(self) -> None:
        assert lifetime_fields() == {}
        assert lifetime_fields(no_expiry=False) == {}

    def test_has_no_end_only_when_no_expiry_true_is_written(self) -> None:
        assert lifetime_fields(no_expiry=True) == {"noExpiry": True}

    def test_sends_ttl_seconds_as_the_seconds_they_are(self) -> None:
        assert lifetime_fields(ttl_seconds=MIN_TTL_SECONDS) == {"expiresIn": 300}
        assert lifetime_fields(ttl_seconds=7200) == {"expiresIn": 7200}
        # A whole number written as a float is a whole number, as in JavaScript.
        assert lifetime_fields(ttl_seconds=7200.0) == {"expiresIn": 7200}
        assert lifetime_fields(ttl_seconds=MAX_TTL_SECONDS) == {"expiresIn": 7_776_000}

    @pytest.mark.parametrize(
        "ttl_seconds", [0, -1, 299, MAX_TTL_SECONDS + 1, 600.5, float("nan"), "600", True]
    )
    def test_refuses_a_ttl_seconds_the_server_would_refuse(self, ttl_seconds: object) -> None:
        # The words are node-sdk's, with Python's spelling of the argument.
        message = (
            r"^ttl_seconds must be a whole number from 300 \(5 minutes\) to 7776000 \(90 days\)\. "
            r"For a session that runs until someone ends it, write no_expiry=True\.$"
        )
        with pytest.raises(OneCLIError, match=message):
            lifetime_fields(ttl_seconds=ttl_seconds)

    def test_sends_a_moment_in_iso_and_a_string_as_it_is(self) -> None:
        assert lifetime_fields(expires_at=MOMENT + timedelta(minutes=1)) == {
            "expiresAt": "2026-12-02T12:01:00.000Z"
        }
        assert lifetime_fields(expires_at="2026-12-24T00:00:00Z") == {
            "expiresAt": "2026-12-24T00:00:00Z"
        }
        moment = datetime(2026, 12, 24, 9, 30, 0, 123_456, tzinfo=timezone(timedelta(hours=2)))
        assert lifetime_fields(expires_at=moment) == {"expiresAt": "2026-12-24T07:30:00.123Z"}

    def test_refuses_an_end_that_is_no_moment(self) -> None:
        with pytest.raises(OneCLIError, match=r"^expires_at is not a valid date\.$"):
            lifetime_fields(expires_at=1_700_000_000)
        with pytest.raises(OneCLIError, match=r"^expires_at is empty\.$"):
            lifetime_fields(expires_at=" ")
        with pytest.raises(OneCLIError, match=r"^expires_at is empty\.$"):
            lifetime_fields(expires_at="\ufeff")

    def test_refuses_a_moment_with_no_timezone(self) -> None:
        naive = datetime(2026, 12, 24)  # noqa: DTZ001 - the point of the test
        with pytest.raises(OneCLIError, match="expires_at has no timezone"):
            lifetime_fields(expires_at=naive)
        with pytest.raises(OneCLIError, match="from_ has no timezone"):
            iso_datetime(naive, "from_")

    @pytest.mark.parametrize(
        "given",
        [
            {"ttl_seconds": 600, "expires_at": MOMENT},
            {"ttl_seconds": 600, "no_expiry": True},
            {"expires_at": MOMENT, "no_expiry": True},
            {"ttl_seconds": 600, "expires_at": MOMENT, "no_expiry": True},
        ],
    )
    def test_refuses_more_than_one_end(self, given: dict[str, Any]) -> None:
        with pytest.raises(OneCLIError, match=r"^Give only one of"):
            lifetime_fields(**given)

    @pytest.mark.parametrize("no_expiry", ["yes", 1, None, "true"])
    def test_refuses_a_no_expiry_that_is_not_a_boolean(self, no_expiry: object) -> None:
        with pytest.raises(OneCLIError, match=r"^no_expiry must be True, or left out\.$"):
            lifetime_fields(no_expiry=no_expiry)

    def test_a_change_of_the_end_needs_exactly_one(self) -> None:
        needs = r"^agent_sessions\.extend needs one of ttl_seconds, expires_at and no_expiry\.$"
        with pytest.raises(OneCLIError, match=needs):
            lifetime_fields(required=True)
        with pytest.raises(OneCLIError, match=needs):
            lifetime_fields(no_expiry=False, required=True)
        assert lifetime_fields(ttl_seconds=600, required=True) == {"expiresIn": 600}
        assert lifetime_fields(no_expiry=True, required=True) == {"noExpiry": True}
