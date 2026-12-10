"""Every token shape the server issues: one list, for telling tokens apart and for hiding them."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING, Final, Literal

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["TOKEN_CHARS", "TOKEN_FAMILY", "TOKEN_PREFIXES", "TokenKind"]

TokenKind = Literal["managing", "auth_key", "device", "session", "poll", "directory_sync"]

TOKEN_FAMILY: Final = "oc_"  # noqa: S105 - the start of a token, not one
"""Every token and key of the server starts with this: each prefix below, and
an older API key (``oc_`` or ``oc_org_`` and 64 hex characters), which the
server still takes. ``redact`` hides anything of this shape."""

TOKEN_CHARS: Final = "A-Za-z0-9_"  # noqa: S105 - a set of characters, not a token
"""What a token is made of after its prefix, as the inside of a character
class: letters, digits and the underscore. The server makes a session's token
as its prefix, a 12 character id, an underscore and a 43 character secret of
letters and digits. The connect script and the CLI check one with this set.

The one set: the check of a token given to ``OneCLI.agent_session``, the check
of a key given to ``OneCLI.identity``, the check before a token goes
into a sandbox's environment, and ``redact`` all read it, so what a check lets
through is hidden whole.
"""

TOKEN_PREFIXES: Final[Mapping[TokenKind, str]] = MappingProxyType(
    {
        # A managing key.
        "managing": "oc_key_",
        # A machine's auth key.
        "auth_key": "oc_auth_",
        # A device key, made by ``onecli login``.
        "device": "oc_device_",
        # An agent session's token.
        "session": "oc_agent_",
        # The token an agent session request is read with.
        "poll": "oc_poll_",
        # A directory sync token.
        "directory_sync": "oc_scim_",
    }
)
"""The kinds of token the three parts tell apart, and how each starts.

The one list: ``key_kind`` reads it to tell tokens apart. Each starts with
TOKEN_FAMILY, so ``redact`` hides them all. A test holds the list against the
prefixes the API's description names, so a new one cannot be forgotten. A key
with another shape is none of them and goes to the server as a managing key.
"""
