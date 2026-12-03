"""The parts of an http(s) URL, read the way a browser or Node reads them.

Node's SDK checks addresses with the WHATWG URL parser. This module reads the
same hosts the same way for the forms that matter here: host names are put in
lower case, IPv4 addresses written as numbers in other bases become the
dotted form, IPv6 addresses take their short form, and a port is 0 to 65535.

Where it cannot read a URL exactly as WHATWG does, it refuses it instead of
guessing: spaces, tabs or backslashes anywhere, ``https:`` without ``//``, a
percent sign in a host, and a host with letters outside ASCII (write its
``xn--`` form). WHATWG repairs or converts these.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass

__all__ = ["HttpUrl", "parse_http_url", "scheme_of"]

_SCHEME_RE = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*):")
_DEFAULT_PORTS = {"http": 80, "https": 443}
# Code points WHATWG never allows in a host name.
_FORBIDDEN_HOST = re.compile(r"[\x00-\x20#%/:<>?@\[\\\]^|\x7f]")
_DIGITS = re.compile(r"[0-9]+")
_HEX = re.compile(r"[0-9A-Fa-f]*")
_OCTAL = re.compile(r"[0-7]+")
_IPV4_PARTS = 4
_IPV4_PART_MAX = 255
_PORT_MAX = 65535
_IPV6_GROUPS = 8
# Path segments WHATWG reads as `.` and `..`, with a dot written as %2e too.
_SINGLE_DOT = frozenset({".", "%2e"})
_DOUBLE_DOT = frozenset({"..", ".%2e", "%2e.", "%2e%2e"})


@dataclass(frozen=True, slots=True)
class HttpUrl:
    """An http or https URL, read.

    ``raw`` is the text as given. ``host`` is as WHATWG writes it: an IPv6
    address keeps its brackets. ``port`` is None when the URL names none, or
    names the scheme's own. ``path`` has its ``.`` and ``..`` segments resolved,
    as WHATWG's ``pathname``. ``has_userinfo``, ``has_query`` and
    ``has_fragment`` are true when a user or password, a query or a fragment
    is there and not empty (WHATWG's ``username``, ``search`` and ``hash``).
    """

    raw: str
    scheme: str
    host: str
    port: int | None
    path: str
    has_userinfo: bool
    has_query: bool
    has_fragment: bool

    @property
    def authority(self) -> str:
        """The host and a port that is not the scheme's own (Node's ``url.host``)."""
        return self.host if self.port is None else f"{self.host}:{self.port}"

    @property
    def origin(self) -> str:
        """The scheme, the host and a port that is not the scheme's own."""
        return f"{self.scheme}://{self.authority}"

    @property
    def bare_host(self) -> str:
        """The host with no IPv6 brackets."""
        return self.host[1:-1] if self.host.startswith("[") else self.host


def scheme_of(raw: str) -> str | None:
    """The scheme in lower case, or None when the text does not start with one."""
    match = _SCHEME_RE.match(raw)
    return match.group(1).lower() if match else None


def _ipv4_number(part: str) -> int | None:
    if part[:2] in {"0x", "0X"}:
        digits = part[2:]
        # WHATWG reads a bare 0x as 0.
        return int(digits or "0", 16) if _HEX.fullmatch(digits) else None
    if len(part) > 1 and part[0] == "0":
        return int(part[1:], 8) if _OCTAL.fullmatch(part[1:]) else None
    return int(part) if _DIGITS.fullmatch(part) else None


def _ends_in_number(host: str) -> bool:
    parts = host.split(".")
    if parts[-1] == "" and len(parts) > 1:
        parts.pop()
    last = parts[-1]
    if last and _DIGITS.fullmatch(last):
        return True
    return last[:2] in {"0x", "0X"} and _HEX.fullmatch(last[2:]) is not None


def _ipv4(host: str) -> str | None:
    """The dotted form of an IPv4 host, or None when it is not a valid one."""
    parts = host.split(".")
    if parts[-1] == "" and len(parts) > 1:
        parts.pop()
    if len(parts) > _IPV4_PARTS or "" in parts:
        return None
    numbers = [_ipv4_number(p) for p in parts]
    if any(n is None for n in numbers):
        return None
    values = [n for n in numbers if n is not None]
    if any(n > _IPV4_PART_MAX for n in values[:-1]):
        return None
    if values[-1] >= 256 ** (5 - len(values)):
        return None
    address = values[-1]
    for i, n in enumerate(values[:-1]):
        address += n * 256 ** (3 - i)
    return str(ipaddress.IPv4Address(address))


def _ipv6(inside: str) -> str | None:
    """The WHATWG form of an IPv6 address, or None when it is not a valid one."""
    if "%" in inside:  # A zone id, which Python reads and WHATWG refuses.
        return None
    try:
        packed = ipaddress.IPv6Address(inside).packed
    except ValueError:
        return None
    groups = [int.from_bytes(packed[i : i + 2], "big") for i in range(0, 16, 2)]
    # The longest run of two or more zero groups is written as "::"; the first one on a tie.
    best_start, best_len, start = -1, 1, -1
    for i in range(_IPV6_GROUPS + 1):
        if i < _IPV6_GROUPS and groups[i] == 0:
            start = i if start == -1 else start
            continue
        if start != -1 and i - start > best_len:
            best_start, best_len = start, i - start
        start = -1
    if best_start == -1:
        return ":".join(f"{g:x}" for g in groups)
    head = ":".join(f"{g:x}" for g in groups[:best_start])
    tail = ":".join(f"{g:x}" for g in groups[best_start + best_len :])
    return f"{head}::{tail}"


def _domain(host: str) -> str | None:
    # Python's IDNA rules are older than WHATWG's and give another host for a
    # few letters (faß.de), so a host outside ASCII is refused, not converted.
    if not host.isascii():
        return None
    ascii_host = host.lower()
    for label in ascii_host.split("."):
        if label.startswith("xn--") and not _valid_xn_label(label):
            return None
    if _FORBIDDEN_HOST.search(ascii_host):
        return None
    if _ends_in_number(ascii_host):
        return _ipv4(ascii_host)
    return ascii_host


def _valid_xn_label(label: str) -> bool:
    """Whether an ``xn--`` label decodes to a name with letters outside ASCII.

    WHATWG also checks which letters, with rules Python does not ship, so it
    refuses some labels taken here. It takes none that are refused here.
    """
    try:
        name = label[4:].encode("ascii").decode("punycode")
    except UnicodeError:
        return False
    return not name.isascii()


def _host(raw_host: str) -> str | None:
    if raw_host.startswith("["):
        if not raw_host.endswith("]"):
            return None
        short = _ipv6(raw_host[1:-1])
        return None if short is None else f"[{short}]"
    if raw_host == "":
        return None
    return _domain(raw_host)


def _split_authority(authority: str) -> tuple[bool, str, str | None]:
    """Whether a user is named, the host, and the port text (None when there is no colon)."""
    userinfo, at, hostport = authority.rpartition("@")
    named_user = bool(at) and userinfo not in {"", ":"}
    if hostport.startswith("["):
        close = hostport.find("]")
        if close == -1:
            return named_user, hostport, None
        host, rest = hostport[: close + 1], hostport[close + 1 :]
        if rest == "":
            return named_user, host, None
        if not rest.startswith(":"):
            return named_user, "", None
        return named_user, host, rest[1:]
    host, colon, port = hostport.partition(":")
    return named_user, host, port if colon else None


def _resolve_dots(raw_path: str) -> str:
    """The path with its dot segments resolved, as WHATWG's path state does for http(s)."""
    if raw_path == "":
        return "/"
    segments = raw_path[1:].split("/")
    kept: list[str] = []
    for index, segment in enumerate(segments):
        last = index == len(segments) - 1
        lowered = segment.lower()
        if lowered in _DOUBLE_DOT:
            if kept:
                kept.pop()
            if last:
                kept.append("")
        elif lowered in _SINGLE_DOT:
            if last:
                kept.append("")
        else:
            kept.append(segment)
    return "/" + "/".join(kept)


def parse_http_url(raw: str) -> HttpUrl | None:
    """Read an http or https URL. None when it is not a valid one."""
    scheme = scheme_of(raw)
    if scheme not in _DEFAULT_PORTS:
        return None
    rest = raw[len(scheme) + 1 :]
    if not rest.startswith("//") or re.search(r"[\x00-\x20\x7f\\]", raw):
        return None
    rest = rest[2:]
    end = len(rest)
    for mark in "/?#":
        at = rest.find(mark)
        if at != -1:
            end = min(end, at)
    authority, tail = rest[:end], rest[end:]
    named_user, raw_host, port_text = _split_authority(authority)
    host = _host(raw_host)
    if host is None:
        return None
    port: int | None = None
    if port_text:
        if not _DIGITS.fullmatch(port_text) or int(port_text) > _PORT_MAX:
            return None
        port = int(port_text)
    if port == _DEFAULT_PORTS[scheme]:
        port = None
    before_hash, _, fragment = tail.partition("#")
    raw_path, _, query = before_hash.partition("?")
    return HttpUrl(
        raw=raw,
        scheme=scheme,
        host=host,
        port=port,
        path=_resolve_dots(raw_path),
        has_userinfo=named_user,
        has_query=query != "",
        has_fragment=fragment != "",
    )
