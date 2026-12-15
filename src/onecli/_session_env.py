"""What a sandbox needs to send its calls through the gateway as one agent session.

The environment, the one setup command, the hosts to allow, and the address
form: pure functions of the server's answer.

The environment has the names the connect script writes into ``agent.env``,
with the same values, so a sandbox started with it and a sandbox that ran the
script behave the same. One value says more: ``NO_PROXY`` always names the API
and the gateway. Two more names (``ONECLI_HOME``, ``ONECLI_PROFILE``) tell the
script where to put its files, so the paths below are known before it runs.

Git and gh get a few fixed names too (``_GH_AND_GIT_ENV``). gh refuses to run
without a token, so ``GH_TOKEN`` is a placeholder the gateway replaces with
the session's credential. SSH never reaches the gateway and an agent holds no
SSH key, so git rewrites GitHub's SSH remotes to https (git 2.31 and later
read ``GIT_CONFIG_COUNT``, ``_KEY_n`` and ``_VALUE_n``). These are the values
``agent.env`` gives a shell that passed git no settings of its own. A sandbox
whose image passes git settings this way loses them to these: put them first
and move the rewrites after them, as ``agent.env`` does.

Every value is checked against a strict set of characters first: they come
from a server and end up in a shell's environment.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal, cast

from onecli._errors import OneCLIError
from onecli._js import js_trim
from onecli._tokens import TOKEN_CHARS, TOKEN_PREFIXES
from onecli._url import HttpUrl, parse_http_url
from onecli._wire import Secret

__all__ = [
    "DEFAULT_HOME",
    "SETUP_COMMAND",
    "allow_hosts_for",
    "build_session_env",
    "check_home",
    "gateway_base_url",
]

DEFAULT_HOME: Final = "/tmp/onecli"  # noqa: S108 - a folder in the sandbox, not here
"""Where the setup command puts its files in the sandbox, unless ``home`` says otherwise."""

# The connect script's own rules for the same values.
_TOKEN_RE: Final = re.compile(re.escape(TOKEN_PREFIXES["session"]) + f"[{TOKEN_CHARS}]+")
_ID_RE: Final = re.compile(r"[A-Za-z0-9_-]+")
_ADDRESS_RE: Final = re.compile(r"[A-Za-z0-9.-]+:[0-9]{1,5}")
# The API's address: http or https, a plain host name or an IPv6 address in brackets, a plain path.
_API_URL_RE: Final = re.compile(
    r"https?://(?:[A-Za-z0-9._-]+|\[[0-9A-Fa-f:.]+\])(:[0-9]+)?(/[A-Za-z0-9._/-]*)?"
)
_HOME_RE: Final = re.compile(r"/[A-Za-z0-9._/-]+")
# A host for the address form: a name or an IPv4 address, with a port if it has one.
_UPSTREAM_RE: Final = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::([0-9]{1,5}))?")
_PORT_MAX: Final = 65535
# The names for gh and git, in the order agent.env sets them, after DENO_CERT.
# ONECLI_GIT_CONFIG_AT says where the rewrites start, so a shell that reads
# agent.env as well adds them no second time.
_GH_AND_GIT_ENV: Final[tuple[tuple[str, str], ...]] = (
    ("GH_TOKEN", "onecli-gateway-placeholder"),
    ("ONECLI_GIT_CONFIG_AT", "0"),
    ("GIT_CONFIG_KEY_0", "url.https://github.com/.insteadOf"),
    ("GIT_CONFIG_VALUE_0", "git@github.com:"),
    ("GIT_CONFIG_KEY_1", "url.https://github.com/.insteadOf"),
    ("GIT_CONFIG_VALUE_1", "ssh://git@github.com/"),
    ("GIT_CONFIG_KEY_2", "url.https://gist.github.com/.insteadOf"),
    ("GIT_CONFIG_VALUE_2", "git@gist.github.com:"),
    ("GIT_CONFIG_KEY_3", "url.https://gist.github.com/.insteadOf"),
    ("GIT_CONFIG_VALUE_3", "ssh://git@gist.github.com/"),
    ("GIT_CONFIG_COUNT", "4"),
)

SETUP_COMMAND: Final = (
    "s=$(env -u CURL_CA_BUNDLE -u SSL_CERT_FILE curl --noproxy '*' -fsSL "
    '"$ONECLI_API_HOST/v1/install/connect")'
    ' && printf %s "$s" | sh'
)
"""The one line to run once in the sandbox, in a shell.

It fetches the connect script from the API and runs it with no argument. The
script reads the session's token from ``ONECLI_AGENT_TOKEN``, which is already
in the environment, so the line itself holds no secret. It writes the two
certificate files the environment points at. Running it again is safe.

The fetch must not go through the gateway and must not use the certificate
files, which do not exist yet. The script is read whole before it runs, so a
download that was cut off runs nothing.
"""


@dataclass(frozen=True, slots=True)
class _Gateway:
    scheme: Literal["http", "https"]
    address: str


def _part(value: object, name: str) -> object:
    """A field of the server's gateway: a model's attribute or a mapping's key."""
    if isinstance(value, Mapping):
        return cast("Mapping[str, object]", value).get(name)
    return getattr(value, name, None)


def check_home(home: object) -> str:
    """Refuse a folder that is not a plain absolute path. Returns it with no slash at the end."""
    if not isinstance(home, str) or not _HOME_RE.fullmatch(home) or ".." in home.split("/"):
        msg = (
            "home must be an absolute path in the sandbox made of letters, digits, dots, dashes, "
            "underscores and slashes, like /tmp/onecli."
        )
        raise OneCLIError(msg)
    trimmed = home.rstrip("/")
    if trimmed == "":
        msg = "home cannot be the root folder."
        raise OneCLIError(msg)
    return trimmed


def _host_of_address(address: str) -> str:
    return address[: address.rindex(":")]


def _check_gateway(gateway: object) -> _Gateway:
    if gateway is None or isinstance(gateway, str | int | float):
        msg = "The server's answer had no gateway."
        raise OneCLIError(msg)
    scheme = _part(gateway, "scheme")
    address = _part(gateway, "address")
    if scheme not in {"http", "https"}:
        msg = "The server's gateway scheme is not http or https."
        raise OneCLIError(msg)
    if not isinstance(address, str) or not _ADDRESS_RE.fullmatch(address):
        msg = "The server's gateway address is not a plain host and port."
        raise OneCLIError(msg)
    return _Gateway(scheme="https" if scheme == "https" else "http", address=address)


def _check_api_url(api_url: object) -> HttpUrl:
    if not isinstance(api_url, str) or not _API_URL_RE.fullmatch(api_url):
        msg = (
            "The API address cannot go into a sandbox's environment: it must be http or https, "
            "a plain host name, and a plain path."
        )
        raise OneCLIError(msg)
    parsed = parse_http_url(api_url)
    if parsed is None:
        msg = "The API address is not a valid URL."
        raise OneCLIError(msg)
    return parsed


def _no_proxy_for(api: HttpUrl, gateway: _Gateway) -> str:
    """NO_PROXY: calls to the API and to the gateway's own address go straight there.

    Both hosts are in ``allow_hosts``, so the direct call is always open. The
    gateway is named for the address form (``base_url``): that call already
    goes to the gateway, and sent through the proxy as well it fails from
    Node's http and https modules in a sandbox that allows hosts by name,
    because they give an HTTPS proxy no server name (nodejs/node#66718).

    An IPv6 address is left out, as the connect script does: clients do not
    agree on how to spell one here.
    """
    hosts = ["localhost", "127.0.0.1"]
    for host in (api.host, _host_of_address(gateway.address)):
        if host and ":" not in host and not host.startswith("[") and host not in hosts:
            hosts.append(host)
    return ",".join(hosts)


def build_session_env(
    *,
    token: object,
    session_id: object,
    vault_id: object,
    gateway: object,
    api_url: object,
    home: object,
) -> dict[str, str]:
    """The environment for the sandbox. It holds the session's token.

    ``gateway`` is the server's answer; ``api_url`` is the API's address as the
    sandbox reaches it; ``home`` is the folder in the sandbox for the
    certificate files. Every value is checked first.
    """
    # The token stays in its Secret until the last line: a traceback can show
    # a frame's values, and every check here can raise.
    if not isinstance(token, Secret) or not _TOKEN_RE.fullmatch(token.reveal()):
        msg = "The server's answer had no agent session token that is safe to use."
        raise OneCLIError(msg)
    if not (
        isinstance(session_id, str)
        and isinstance(vault_id, str)
        and _ID_RE.fullmatch(session_id)
        and _ID_RE.fullmatch(vault_id)
    ):
        msg = "The server's agent session id or vault id is not safe to use."
        raise OneCLIError(msg)
    checked = _check_gateway(gateway)
    api = _check_api_url(api_url)
    folder = check_home(home)

    no_proxy = _no_proxy_for(api, checked)
    # The gateway's certificate alone, for a setting that ADDS to a trust store.
    ca_file = f"{folder}/gateway-ca.pem"
    # The system's roots and the gateway's certificate, for a setting that REPLACES one.
    bundle_file = f"{folder}/ca-bundle.pem"

    proxy = f"{checked.scheme}://x:{token.reveal()}@{checked.address}"
    return {
        "ONECLI_AGENT_SESSION_ID": session_id,
        "ONECLI_VAULT_ID": vault_id,
        "ONECLI_AGENT_TOKEN": token.reveal(),
        "ONECLI_API_HOST": api.raw,
        "ONECLI_HOME": folder,
        # The script adds one line to a shell profile. A sandbox whose
        # environment is already set needs none.
        "ONECLI_PROFILE": "/dev/null",
        "HTTPS_PROXY": proxy,
        "HTTP_PROXY": proxy,
        "https_proxy": proxy,
        "http_proxy": proxy,
        "NO_PROXY": no_proxy,
        "no_proxy": no_proxy,
        "NODE_EXTRA_CA_CERTS": ca_file,
        "NODE_USE_ENV_PROXY": "1",
        "SSL_CERT_FILE": bundle_file,
        "CURL_CA_BUNDLE": bundle_file,
        "REQUESTS_CA_BUNDLE": bundle_file,
        "GIT_SSL_CAINFO": bundle_file,
        "PGSSLROOTCERT": bundle_file,
        "AWS_CA_BUNDLE": bundle_file,
        "DENO_CERT": bundle_file,
        **dict(_GH_AND_GIT_ENV),
    }


def allow_hosts_for(api_url: object, gateway: object) -> list[str]:
    """The hosts a sandbox must reach, for an egress allow list: the gateway and the API."""
    hosts = [
        _host_of_address(_check_gateway(gateway).address),
        _check_api_url(api_url).bare_host,
    ]
    return list(dict.fromkeys(hosts))


def gateway_base_url(gateway: object, host: object) -> str:
    """The address form of one API's host: a base URL on the gateway.

    For a client that cannot use a proxy. The client must send the session's
    token as ``Authorization: Bearer``.
    """
    upstream = js_trim(host).lower() if isinstance(host, str) else ""
    match = _UPSTREAM_RE.fullmatch(upstream)
    if not match or (match.group(1) is not None and int(match.group(1)) > _PORT_MAX):
        msg = "base_url: give the API's host, like api.example.com, with no scheme and no path."
        raise OneCLIError(msg)
    checked = _check_gateway(gateway)
    standard_port = ":443" if checked.scheme == "https" else ":80"
    address = checked.address
    authority = address.removesuffix(standard_port)
    return f"{checked.scheme}://{authority}/r/{upstream}"
