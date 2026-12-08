"""The proxy rule: the SDK's own API calls never go through the OneCLI gateway.

A shell that ``onecli connect`` set up names the gateway as its proxy, with
the session's token in the proxy URL. An agent's calls to other APIs must go
that way. The SDK's own calls to the OneCLI API must not: behind the gateway
a session that is paused or over reads as a network failure and not as the
API's 401, and a managing key would ride through the gateway.

The rule is the CLI's (``internal/api/client.go``), so the CLI and both SDKs
decide the same way:

1. Take the proxy the environment names.
2. None: go direct.
3. It is the gateway: go direct.
4. Else use it. A company proxy keeps working.
5. The certificate variables are still read.
"""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit
from urllib.request import getproxies

from onecli._tokens import TOKEN_PREFIXES

__all__ = ["direct_mounts", "is_gateway_proxy"]

# The user of the forwarder that `onecli run` starts on this machine. It leads to the gateway.
_RUN_USER = "onecli"
# Inside `onecli exec --service-id <id>` the same forwarder's user is `service-<id>`.
# The id is the CLI's: 1 to 128 letters, digits, underscores or hyphens.
_SERVICE_USER = re.compile(r"service-[A-Za-z0-9_-]{1,128}")
_SCHEMES = ("http", "https", "all")


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def is_gateway_proxy(url: str) -> bool:
    """Whether a proxy URL is the OneCLI gateway, or leads to it.

    It is when its user or password starts with a session token's prefix,
    or when the host is this machine and the user is ``onecli`` or
    ``service-`` and a service id.
    """
    try:
        parts = urlsplit(url if "://" in url else f"http://{url}")
        user, password, host = parts.username or "", parts.password or "", parts.hostname or ""
    except ValueError:
        return False
    session = TOKEN_PREFIXES["session"]
    if user.startswith(session) or password.startswith(session):
        return True
    return (user == _RUN_USER or bool(_SERVICE_USER.fullmatch(user))) and _is_loopback(host)


def direct_mounts() -> dict[str, None] | None:
    """The mounts that send a client straight to its server where the proxy is the gateway.

    None when no proxy of the environment is the gateway: the client then
    takes the environment as it is. Read when a client is made, as the
    proxy variables themselves are.
    """
    named = getproxies()
    mounts = {
        f"{scheme}://": None for scheme in _SCHEMES if is_gateway_proxy(named.get(scheme) or "")
    }
    return mounts or None
