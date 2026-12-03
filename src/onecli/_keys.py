"""Which kind of token a string is, and the checks each part makes before any call."""

from __future__ import annotations

import re
from typing import Final, Literal

from onecli._errors import OneCLIError

__all__ = [
    "AGENT_PREFIX",
    "CONNECT_PREFIX",
    "MANAGING_PREFIX",
    "OLD_AGENT_PREFIXES",
    "KeyKind",
    "assert_agent_credential",
    "assert_connect_token",
    "assert_owner_key",
    "key_kind",
]

AGENT_PREFIX: Final = "oc_agent_"
"""An agent credential starts with this."""
CONNECT_PREFIX: Final = "oc_connect_"
"""A vault's connect token starts with this."""
MANAGING_PREFIX: Final = "oc_key_"
"""A managing key starts with this."""
OLD_AGENT_PREFIXES: Final = ("aoc_", "oat_")
"""The old agent tokens from before 3.0. OneCLI 3.0 no longer accepts them."""
# One-purpose tokens that are never a key: a sign-up poll and directory sync.
_OTHER_PREFIXES: Final = ("oc_poll_", "oc_scim_")
_TOKEN_RE: Final = re.compile(r"[A-Za-z0-9_\-.]+")

KeyKind = Literal["managing", "agent", "connect", "old-agent", "other", "none"]


def key_kind(key: str) -> KeyKind:
    """Which kind of token ``key`` is, from its prefix."""
    if key == "":
        return "none"
    if key.startswith(AGENT_PREFIX):
        return "agent"
    if key.startswith(CONNECT_PREFIX):
        return "connect"
    if key.startswith(OLD_AGENT_PREFIXES):
        return "old-agent"
    if key.startswith(_OTHER_PREFIXES):
        return "other"
    return "managing"


def assert_owner_key(key: str) -> None:
    """The owner part takes a managing key (or an older API key). Fails before any call."""
    kind = key_kind(key)
    if kind == "agent":
        msg = (
            "This is an agent credential. Use OneCLI.agent() for the agent part. "
            "OneCLI(key=...) needs a managing key (oc_key_...)."
        )
        raise OneCLIError(msg)
    if kind == "connect":
        msg = (
            "This is a vault's connect token. It is for the connect command in a sandbox. "
            "OneCLI(key=...) needs a managing key (oc_key_...)."
        )
        raise OneCLIError(msg)
    if kind == "old-agent":
        msg = (
            "This is an old agent token. OneCLI 3.0 no longer accepts it. "
            "OneCLI(key=...) needs a managing key (oc_key_...)."
        )
        raise OneCLIError(msg)
    if kind == "other":
        msg = "This token is not a key. OneCLI(key=...) needs a managing key (oc_key_...)."
        raise OneCLIError(msg)


def assert_connect_token(token: str) -> None:
    """OneCLI.connect takes a vault's connect token only. Fails before any call."""
    if key_kind(token) != "connect" or not _TOKEN_RE.fullmatch(token):
        msg = "OneCLI.connect needs a vault's connect token (oc_connect_...)."
        raise OneCLIError(msg)


def assert_agent_credential(credential: str) -> None:
    """The agent part takes an agent credential only. Fails before any call."""
    if credential == "":
        msg = (
            "No agent credential: pass one to OneCLI.agent(credential=...) "
            "or set ONECLI_AGENT_CREDENTIAL."
        )
        raise OneCLIError(msg)
    if key_kind(credential) != "agent":
        msg = (
            "OneCLI.agent() needs an agent credential (oc_agent_...). "
            "For a managing key use OneCLI(key=...)."
        )
        raise OneCLIError(msg)
    if not _TOKEN_RE.fullmatch(credential):
        msg = "The agent credential has characters a credential never has."
        raise OneCLIError(msg)
