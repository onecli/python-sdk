"""The errors the SDK raises, and the redaction every message goes through."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from onecli._js import JS_SPACE_CLASS
from onecli._tokens import TOKEN_CHARS, TOKEN_FAMILY, TOKEN_PREFIXES

if TYPE_CHECKING:
    from onecli.types import ApiErrorDetail

__all__ = ["OneCLIApiError", "OneCLIError", "OneCLIRequestError", "redact"]

# Every token and key the server issues, and any user:password in a URL, is
# replaced before a message is stored on an error. A token is TOKEN_FAMILY and
# six or more characters: every prefix in TOKEN_PREFIXES and an older API key.
# Hiding too much is the safe side. Two shapes are hidden, the same as in
# node-sdk: a prefix of TOKEN_PREFIXES and one or more characters, and
# TOKEN_FAMILY and six or more. A listed prefix with nothing after it is no
# secret and stays, so a hint like `oc_agent_...` is readable.
_PREFIXES = "(?:" + "|".join(map(re.escape, TOKEN_PREFIXES.values())) + ")"
_CHAR = f"[{TOKEN_CHARS}]"
_SECRET_RE = re.compile(
    rf"(?<![A-Za-z0-9])(?:{_PREFIXES}{_CHAR}+"
    rf"|(?!{_PREFIXES}(?!{_CHAR})){re.escape(TOKEN_FAMILY)}{_CHAR}{{6,}})"
)
# A user:password is what stands between `://` and the next `@`, whatever
# stands before the `://`. No scheme is matched, the same as in node-sdk: a
# scheme glued to another word (`see_postgres://`) or a very long one hides
# its password too, and a long text is read once.
_URL_USERINFO_RE = re.compile(rf"(://)[^{JS_SPACE_CLASS}/@]*@")
# The secrets vaults.connect_source sends, the same as in node-sdk: a
# 1Password service account token (`ops_` and base64url) and a Bitwarden
# pairing code (the key and the fingerprint, 64 hex characters each, joined by
# `_`). A server that echoes one in a message must not put it in an error.
_SOURCE_SECRET_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:ops_[A-Za-z0-9_\-+/=.]{8,}|[0-9a-fA-F]{64}_[0-9a-fA-F]{64})(?![A-Za-z0-9])"
)


def redact(text: str) -> str:
    """Replace every token, key and secret manager credential, and every user:password in a URL."""
    text = _URL_USERINFO_RE.sub(r"\1[redacted]@", text)
    return _SECRET_RE.sub("[redacted]", _SOURCE_SECRET_RE.sub("[redacted]", text))


class OneCLIError(Exception):
    """Anything the SDK raises: a refused input, no answer, or a failed call.

    The message never holds a key or a token.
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
