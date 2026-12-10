"""Which kind of token a string is, and the checks each part makes before any call."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final, Literal

from onecli._errors import OneCLIError
from onecli._js import js_trim
from onecli._tokens import TOKEN_CHARS, TOKEN_PREFIXES, TokenKind

if TYPE_CHECKING:
    from onecli._wire import Secret

__all__ = [
    "KeyKind",
    "assert_auth_key",
    "assert_owner_key",
    "assert_session_token",
    "blank_is_empty",
    "is_text",
    "key_kind",
]

_TOKEN_RE: Final = re.compile(f"[{TOKEN_CHARS}]+")

KeyKind = TokenKind | Literal["none"]


def is_text(value: object) -> bool:
    """Whether a key or token a caller gave is a str. The types say so, a caller may not.

    It never raises, so its frame is in no traceback.
    """
    return isinstance(value, str)


def blank_is_empty(value: str) -> str:
    """A key or token of only whitespace, read as no key at all (``""``).

    Sent, it would be a bare ``Bearer``, and the 401 names no cause. It never
    raises, so its frame, which holds the plain value, is in no traceback.
    """
    return "" if is_text(value) and js_trim(value) == "" else value


def key_kind(key: str) -> KeyKind:
    """Which kind of token ``key`` is, from its prefix.

    It never raises, so its frame, which holds the plain value, is in no
    traceback: what is not a str is no token (``"none"``). The checks below
    do not call it. They read a ``Secret`` with ``_kind_of``.
    """
    if not is_text(key) or key == "":
        return "none"
    for kind, prefix in TOKEN_PREFIXES.items():
        if key.startswith(prefix):
            return kind
    # Anything else is sent as a key, an older API key too: the server says what it is.
    return "managing"


def _kind_of(secret: Secret) -> KeyKind:
    """``key_kind`` of a ``Secret``, with the value under no plain name in any frame."""
    if not secret or not is_text(secret.reveal()):
        return "none"
    for kind, prefix in TOKEN_PREFIXES.items():
        if secret.reveal().startswith(prefix):
            return kind
    return "managing"


def assert_owner_key(key: Secret) -> None:
    """The owner part takes a managing key, a device key or an older API key.

    Fails before any call.
    """
    kind = _kind_of(key)
    if kind == "session":
        msg = (
            "This is an agent session's token. Use OneCLI.agent_session() for the "
            "session's own part. OneCLI(key=...) needs a managing key (oc_key_...)."
        )
        raise OneCLIError(msg)
    if kind == "auth_key":
        msg = (
            "This is a machine's auth key. Use OneCLI.identity() for the identity "
            "part. OneCLI(key=...) needs a managing key (oc_key_...)."
        )
        raise OneCLIError(msg)
    if kind in {"poll", "directory_sync"}:
        msg = "This token is not a key. OneCLI(key=...) needs a managing key (oc_key_...)."
        raise OneCLIError(msg)


def assert_session_token(token: Secret) -> None:
    """The session's own part takes an agent session's token only. Fails before any call."""
    if not token:
        msg = (
            "No agent session token: pass one to OneCLI.agent_session(token=...) "
            "or set ONECLI_AGENT_TOKEN."
        )
        raise OneCLIError(msg)
    if _kind_of(token) != "session":
        msg = (
            "OneCLI.agent_session() needs an agent session's token (oc_agent_...). "
            "For a managing key use OneCLI(key=...)."
        )
        raise OneCLIError(msg)
    # The value is under no name here: the pattern reads it straight from the Secret.
    if not _TOKEN_RE.fullmatch(token.reveal()):
        msg = "The agent session token has characters a token never has."
        raise OneCLIError(msg)


def assert_auth_key(auth_key: Secret) -> None:
    """The identity part takes a machine's auth key or a device key. Fails before any call."""
    if not auth_key:
        msg = "No auth key: pass one to OneCLI.identity(auth_key=...) or set ONECLI_AUTH_KEY."
        raise OneCLIError(msg)
    kind = _kind_of(auth_key)
    if kind == "session":
        msg = (
            "This is an agent session's token. Use OneCLI.agent_session() for the "
            "session's own part. OneCLI.identity(auth_key=...) needs a machine's "
            "auth key (oc_auth_...) or a device key (oc_device_...)."
        )
        raise OneCLIError(msg)
    if kind not in {"auth_key", "device"}:
        msg = (
            "OneCLI.identity() needs a machine's auth key (oc_auth_...) "
            "or a device key (oc_device_...). "
            "For a managing key use OneCLI(key=...)."
        )
        raise OneCLIError(msg)
    # As for a session's token: the pattern reads the value straight from the Secret.
    if not _TOKEN_RE.fullmatch(auth_key.reveal()):
        msg = "The key has characters a key never has."
        raise OneCLIError(msg)
