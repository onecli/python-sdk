"""The errors the SDK raises, and the redaction every message goes through."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from onecli._js import JS_SPACE_CLASS

if TYPE_CHECKING:
    from onecli.types import ApiErrorDetail

__all__ = ["OneCLIApiError", "OneCLIError", "OneCLIRequestError", "redact"]

# Every token family the server issues, and any user:password in a URL, is
# replaced before a message is stored on an error. The families: managing key
# `oc_key_`, agent credential `oc_agent_`, connect token `oc_connect_`, sign-up
# poll token `oc_poll_`, directory-sync token `oc_scim_`, old keys `oc_` /
# `oc_org_`, and old agent tokens `aoc_` / `oat_`. `oc_` covers the `oc_*_`
# families. Six characters at least, so a hint like `oc_key_...` stays readable.
_SECRET_RE = re.compile(r"(?<![A-Za-z0-9])(?:a?oc|oat)_[A-Za-z0-9_-]{6,}")
# A scheme starts after a character that is not an ASCII letter, digit or
# underscore, as JavaScript's \b sees it.
_URL_USERINFO_RE = re.compile(
    rf"((?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9+.-]*://)[^{JS_SPACE_CLASS}/@]*@"
)


def redact(text: str) -> str:
    """Replace every token and every user:password in a URL with ``[redacted]``."""
    return _SECRET_RE.sub("[redacted]", _URL_USERINFO_RE.sub(r"\1[redacted]@", text))


class OneCLIError(Exception):
    """Anything the SDK raises: a refused input, no answer, or a failed call.

    The message never holds a key, a credential or a token.
    """

    message: str
    """The message, redacted."""

    def __init__(self, message: str) -> None:
        self.message = redact(message)
        super().__init__(self.message)

    def __reduce__(self) -> tuple[Any, ...]:
        return (_rebuild, (type(self), self.__dict__.copy()))


def _rebuild(cls: type[OneCLIError], state: dict[str, Any]) -> OneCLIError:
    error = cls.__new__(cls)
    error.__dict__.update(state)
    Exception.__init__(error, state.get("message", ""))
    return error


class OneCLIRequestError(OneCLIError):
    """A call that got an answer the SDK could not use: a failed status or a body it cannot read.

    The message starts with ``[URL=...] [StatusCode=...]``.
    """

    url: str
    """The URL of the call, redacted."""
    status_code: int
    """The HTTP status of the answer."""

    def __init__(self, message: str, *, url: str, status_code: int) -> None:
        safe_url = redact(url)
        super().__init__(f"[URL={safe_url}] [StatusCode={status_code}] {redact(message)}")
        self.url = safe_url
        self.status_code = status_code


class OneCLIApiError(OneCLIRequestError):
    """A failed /v2 call, with the server's error shape."""

    code: str
    """The server's error code, for example ``not_found`` or ``forbidden``."""
    reason: str
    """The server's message alone, without the URL and status prefix."""
    details: list[ApiErrorDetail]
    """What was wrong with each field, when the server said."""
    request_id: str | None
    """The X-Request-Id of the call, to quote when asking for help."""
    retry_after: float | None
    """Seconds to wait before trying again, from Retry-After."""

    def __init__(
        self,
        message: str,
        *,
        url: str,
        status_code: int,
        code: str,
        details: list[ApiErrorDetail],
        request_id: str | None,
        retry_after: float | None,
    ) -> None:
        super().__init__(message, url=url, status_code=status_code)
        self.code = code
        self.reason = redact(message)
        self.details = [d.model_copy(update={"message": redact(d.message)}) for d in details]
        self.request_id = request_id
        self.retry_after = retry_after
