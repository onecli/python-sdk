"""When a failed call is tried again. These are the rules only, with no I/O.

The transport runs the loop. A call is tried again only when sending it twice
cannot do the work twice:

- GET, PUT and DELETE, and a POST that carries an Idempotency-Key, are tried
  again when no answer came or the server said "not now".
- Every other call is tried again only on 429: the limiter answered before
  the call ran.

A DELETE that is tried again can find its work done by the try before:
``deleted_by_earlier_try`` says when its 404 means "done".
"""

from __future__ import annotations

import math
import random as _random
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal

from onecli._errors import OneCLIError
from onecli._js import js_integer

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = [
    "DEFAULT_MAX_RETRIES",
    "MAX_RETRIES_LIMIT",
    "NoAnswer",
    "Outcome",
    "RetryMethod",
    "StatusAnswer",
    "backoff_ms",
    "check_max_retries",
    "deleted_by_earlier_try",
    "is_repeatable",
    "may_have_run",
    "should_retry",
    "wait_ms",
]

DEFAULT_MAX_RETRIES: Final = 2
"""Tries after the first one, unless the client or the call says otherwise."""
MAX_RETRIES_LIMIT: Final = 10
"""The most ``max_retries`` may be. More than this hammers a server that is already down."""

_BASE_MS: Final = 500
_CAP_MS: Final = 8_000
# A little spread on top of the server's Retry-After, so many clients do not come back at once.
_RETRY_AFTER_SPREAD_MS: Final = 250
_TOO_MANY: Final = 429
_CONFLICT: Final = 409
_NOT_FOUND: Final = 404
# Answers that mean "not now" and say nothing about the call itself.
_NOT_NOW: Final = frozenset({502, 503, 504})

RetryMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]


@dataclass(frozen=True, slots=True)
class NoAnswer:
    """The network failed or the try timed out, so the call may have run."""


@dataclass(frozen=True, slots=True)
class StatusAnswer:
    """The server answered with ``status``. ``replayed``: the stored answer of an earlier try."""

    status: int
    replayed: bool = False


Outcome = NoAnswer | StatusAnswer
"""How one try ended."""


def is_repeatable(method: RetryMethod, *, keyed: bool) -> bool:
    """Whether the server does the work once however often the call is sent."""
    return method in {"GET", "PUT", "DELETE"} or (method == "POST" and keyed)


def should_retry(*, method: RetryMethod, keyed: bool, attempt: int, outcome: Outcome) -> bool:
    """Whether to try again after try number ``attempt`` (1 after the first) ended so."""
    repeatable = is_repeatable(method, keyed=keyed)
    if isinstance(outcome, NoAnswer):
        return repeatable
    if outcome.status == _TOO_MANY:
        return True
    if outcome.status in _NOT_NOW:
        return repeatable
    # A keyed POST that is sent again while its first try still runs gets a
    # 409. A 409 marked as a replay is the first try's own answer.
    if outcome.status == _CONFLICT:
        return method == "POST" and keyed and attempt > 1 and not outcome.replayed
    return False


def may_have_run(outcome: Outcome) -> bool:
    """Whether a try that ended this way may have done the call's work.

    No answer came, or a "not now" came, which a proxy also sends after the
    server ran the call. A 429 never did: the limiter answered before the call
    ran.
    """
    return isinstance(outcome, NoAnswer) or outcome.status in _NOT_NOW


def deleted_by_earlier_try(
    method: RetryMethod, outcome: Outcome, *, earlier_try_may_have_run: bool
) -> bool:
    """Whether a DELETE is done although this try answered 404.

    An earlier try of the same call may have run, so it deleted the thing and
    this try found nothing left. A 404 with no such earlier try is the
    caller's to see.
    """
    return (
        method == "DELETE"
        and earlier_try_may_have_run
        and isinstance(outcome, StatusAnswer)
        and outcome.status == _NOT_FOUND
    )


def backoff_ms(attempt: int, random: Callable[[], float] = _random.random) -> int:
    """Full jitter: a random wait from 0 up to 0.5 s, 1 s, 2 s, ... and 8 s at most."""
    return math.floor(random() * min(_CAP_MS, _BASE_MS * 2 ** (attempt - 1)))


def wait_ms(
    attempt: int,
    retry_after_seconds: float | None,
    random: Callable[[], float] = _random.random,
) -> int:
    """The wait before the next try: the server's Retry-After when it sent one, else the backoff."""
    if retry_after_seconds is None:
        return backoff_ms(attempt, random)
    return math.ceil(retry_after_seconds * 1000) + math.floor(random() * _RETRY_AFTER_SPREAD_MS)


def check_max_retries(value: object) -> int:
    """Refuse a ``max_retries`` that is not a whole number from 0 to 10."""
    whole = js_integer(value)
    if whole is None or not 0 <= whole <= MAX_RETRIES_LIMIT:
        msg = f"max_retries must be a whole number from 0 to {MAX_RETRIES_LIMIT}."
        raise OneCLIError(msg)
    return whole
