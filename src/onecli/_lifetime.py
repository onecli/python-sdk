"""How long an agent session lives, as the fields of a request body.

With nothing given the body says nothing, and the server gives one hour.
Forever only when ``no_expiry=True`` is written.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final

from onecli._errors import OneCLIError
from onecli._js import js_integer, js_trim

__all__ = [
    "MAX_TTL_SECONDS",
    "MIN_TTL_SECONDS",
    "iso_datetime",
    "lifetime_fields",
]

MIN_TTL_SECONDS: Final = 5 * 60
"""The shortest lifetime the server takes: 5 minutes."""
MAX_TTL_SECONDS: Final = 90 * 24 * 60 * 60
"""The longest lifetime the server takes: 90 days."""


def iso_datetime(value: datetime, name: str) -> str:
    """An aware datetime in ISO 8601 (UTC, with milliseconds), as JavaScript's ``toISOString()``.

    A datetime with no timezone is refused: it could be any of 24 moments.
    """
    if value.utcoffset() is None:
        msg = f"{name} has no timezone. Give one, like datetime.now(UTC)."
        raise OneCLIError(msg)
    moment = value.astimezone(UTC)
    return (
        f"{moment.year:04d}-{moment.month:02d}-{moment.day:02d}"
        f"T{moment.hour:02d}:{moment.minute:02d}:{moment.second:02d}"
        f".{moment.microsecond // 1000:03d}Z"
    )


def lifetime_fields(
    *,
    ttl_seconds: object = None,
    expires_at: object = None,
    no_expiry: object = False,
    required: bool = False,
) -> dict[str, object]:
    """The body fields for a session's end: ``expiresIn``, ``expiresAt`` or ``noExpiry``.

    At most one of the three may be given. With ``required``, exactly one.
    Raises on a bad value, before any call is made.
    """
    if not isinstance(no_expiry, bool):
        msg = "no_expiry must be True, or left out."
        raise OneCLIError(msg)
    given = sum([ttl_seconds is not None, expires_at is not None, no_expiry])
    if given > 1:
        msg = "Give only one of ttl_seconds, expires_at and no_expiry."
        raise OneCLIError(msg)
    if required and given == 0:
        msg = "agent_sessions.extend needs one of ttl_seconds, expires_at and no_expiry."
        raise OneCLIError(msg)
    if no_expiry:
        return {"noExpiry": True}
    if expires_at is not None:
        return {"expiresAt": _moment(expires_at)}
    if ttl_seconds is None:
        return {}
    ttl = js_integer(ttl_seconds)
    if ttl is None or not MIN_TTL_SECONDS <= ttl <= MAX_TTL_SECONDS:
        msg = (
            f"ttl_seconds must be a whole number from {MIN_TTL_SECONDS} (5 minutes) to "
            f"{MAX_TTL_SECONDS} (90 days). For a session that runs until someone ends it, "
            "write no_expiry=True."
        )
        raise OneCLIError(msg)
    return {"expiresIn": ttl}


def _moment(expires_at: object) -> str:
    """``expires_at`` for a body: a string as it is, an aware datetime as ISO 8601."""
    if isinstance(expires_at, str):
        if js_trim(expires_at) == "":
            msg = "expires_at is empty."
            raise OneCLIError(msg)
        return expires_at
    if isinstance(expires_at, datetime):
        return iso_datetime(expires_at, "expires_at")
    msg = "expires_at is not a valid date."
    raise OneCLIError(msg)
