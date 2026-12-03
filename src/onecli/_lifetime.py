"""How long an agent made by ``agents.create`` lives.

One hour unless the caller says otherwise, and forever only when
``no_expiry=True`` is written.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Final

from onecli._errors import OneCLIError
from onecli._js import js_trim

__all__ = [
    "DEFAULT_TTL_SECONDS",
    "MAX_TTL_SECONDS",
    "MIN_TTL_SECONDS",
    "iso_datetime",
    "iso_ms",
    "now_ms",
    "resolve_expiry",
]

DEFAULT_TTL_SECONDS: Final = 60 * 60
"""The lifetime of an agent when none is given."""
MIN_TTL_SECONDS: Final = 5 * 60
"""The shortest lifetime the server takes: 5 minutes ahead."""
MAX_TTL_SECONDS: Final = 90 * 24 * 60 * 60
"""The longest lifetime the server takes: 90 days ahead."""

# The server has no `ttlSeconds`: it takes a moment in time and refuses one
# that is under 5 minutes or over 90 days ahead of its own clock. The request
# takes a moment to arrive, so a short lifetime is sent a little long and the
# longest one a little short.
_CUSHION_MS: Final = 15_000


def now_ms() -> int:
    """The time now, in whole milliseconds since 1970 (JavaScript's ``Date.now()``)."""
    return time.time_ns() // 1_000_000


def _iso(moment: datetime) -> str:
    """ISO 8601 in UTC with milliseconds, as JavaScript's ``toISOString()`` writes it."""
    return (
        f"{moment.year:04d}-{moment.month:02d}-{moment.day:02d}"
        f"T{moment.hour:02d}:{moment.minute:02d}:{moment.second:02d}"
        f".{moment.microsecond // 1000:03d}Z"
    )


def iso_ms(ms: int) -> str:
    """A moment in milliseconds since 1970, in ISO 8601 (UTC, with milliseconds)."""
    seconds, millis = divmod(ms, 1000)
    return _iso(datetime.fromtimestamp(seconds, tz=UTC).replace(microsecond=millis * 1000))


def iso_datetime(value: datetime, name: str) -> str:
    """An aware datetime in ISO 8601 (UTC, with milliseconds).

    A datetime with no timezone is refused: it could be any of 24 moments.
    """
    if value.utcoffset() is None:
        msg = f"{name} has no timezone. Give one, like datetime.now(UTC)."
        raise OneCLIError(msg)
    return _iso(value.astimezone(UTC))


def resolve_expiry(
    *,
    ttl_seconds: object = None,
    expires_at: object = None,
    no_expiry: object = False,
    now: int | None = None,
) -> str | None:
    """The ``expiresAt`` to send, or None for an agent that never expires.

    Raises on a bad value, before any call is made. ``now`` is in milliseconds.
    """
    if not isinstance(no_expiry, bool):
        msg = "no_expiry must be True, or left out."
        raise OneCLIError(msg)
    given = [ttl_seconds is not None, expires_at is not None, no_expiry]
    if sum(given) > 1:
        msg = "Give only one of ttl_seconds, expires_at and no_expiry."
        raise OneCLIError(msg)
    if no_expiry:
        return None
    if isinstance(expires_at, str):
        if js_trim(expires_at) == "":
            msg = "expires_at is empty."
            raise OneCLIError(msg)
        return expires_at
    if isinstance(expires_at, datetime):
        return iso_datetime(expires_at, "expires_at")
    if expires_at is not None:
        msg = "expires_at is not a valid date."
        raise OneCLIError(msg)

    ttl = DEFAULT_TTL_SECONDS if ttl_seconds is None else ttl_seconds
    if (
        isinstance(ttl, bool)
        or not isinstance(ttl, int)
        or not MIN_TTL_SECONDS <= ttl <= MAX_TTL_SECONDS
    ):
        msg = (
            f"ttl_seconds must be a whole number from {MIN_TTL_SECONDS} (5 minutes) to "
            f"{MAX_TTL_SECONDS} (90 days). For an agent that never expires, write no_expiry=True."
        )
        raise OneCLIError(msg)
    ahead = min(ttl * 1000 + _CUSHION_MS, MAX_TTL_SECONDS * 1000 - _CUSHION_MS)
    return iso_ms((now_ms() if now is None else now) + ahead)
