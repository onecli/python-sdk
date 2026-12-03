"""The URL reader, against what the WHATWG parser of Node 24 answers.

Every expected value below was read from ``new URL()`` in Node 24. Where the
reader refuses what WHATWG repairs, or takes an ``xn--`` label WHATWG refuses,
the test says so: those are the documented differences, and none of them
gives another host, port or path.
"""

from __future__ import annotations

import pytest

from onecli._url import parse_http_url, scheme_of

# The URL, then WHATWG's hostname, port ("" for none or the scheme's own), pathname,
# and whether a user or password, a query and a fragment are there and not empty.
SAME_AS_WHATWG: list[tuple[str, str, str, str, bool, bool, bool]] = [
    ("https://api.onecli.sh", "api.onecli.sh", "", "/", False, False, False),
    ("https://API.OneCLI.sh/", "api.onecli.sh", "", "/", False, False, False),
    ("HTTPS://api.test", "api.test", "", "/", False, False, False),
    ("http://127.1", "127.0.0.1", "", "/", False, False, False),
    ("http://0x7f.1", "127.0.0.1", "", "/", False, False, False),
    ("http://0x7f.0.0.1", "127.0.0.1", "", "/", False, False, False),
    ("http://017700000001", "127.0.0.1", "", "/", False, False, False),
    ("http://4294967295", "255.255.255.255", "", "/", False, False, False),
    ("http://1.2.3.4.", "1.2.3.4", "", "/", False, False, False),
    ("http://0x", "0.0.0.0", "", "/", False, False, False),  # noqa: S104 - a host read, not bound
    ("http://1e2", "1e2", "", "/", False, False, False),
    ("http://1.a", "1.a", "", "/", False, False, False),
    ("https://0x10.a", "0x10.a", "", "/", False, False, False),
    ("https://[::1]", "[::1]", "", "/", False, False, False),
    ("https://[::1]:8443/x", "[::1]", "8443", "/x", False, False, False),
    ("https://[0:0:0:0:0:0:0:1]", "[::1]", "", "/", False, False, False),
    ("https://[2001:db8:0:0:1:0:0:1]", "[2001:db8::1:0:0:1]", "", "/", False, False, False),
    ("https://[2001:DB8::1]", "[2001:db8::1]", "", "/", False, False, False),
    ("https://[::ffff:1.2.3.4]", "[::ffff:102:304]", "", "/", False, False, False),
    ("https://[1:0:0:2:0:0:0:3]", "[1:0:0:2::3]", "", "/", False, False, False),
    ("https://[1::2:0:0:3]", "[1::2:0:0:3]", "", "/", False, False, False),
    ("https://[::]", "[::]", "", "/", False, False, False),
    ("https://[1:2:3:4:5:6:7:8]", "[1:2:3:4:5:6:7:8]", "", "/", False, False, False),
    ("https://[1:0:2:3:4:5:6:7]", "[1:0:2:3:4:5:6:7]", "", "/", False, False, False),
    ("https://[0:0:1:0:0:1:0:0]", "[::1:0:0:1:0:0]", "", "/", False, False, False),
    ("https://[1:0:0:2:0:0:3:4]", "[1::2:0:0:3:4]", "", "/", False, False, False),
    ("https://api.test:443", "api.test", "", "/", False, False, False),
    ("https://api.test:0443", "api.test", "", "/", False, False, False),
    ("https://api.test:80", "api.test", "80", "/", False, False, False),
    ("http://api.test:80", "api.test", "", "/", False, False, False),
    ("http://api.test:", "api.test", "", "/", False, False, False),
    ("https://api.test:65535", "api.test", "65535", "/", False, False, False),
    ("https://u:p@api.test", "api.test", "", "/", True, False, False),
    ("https://u@api.test", "api.test", "", "/", True, False, False),
    ("https://:p@api.test", "api.test", "", "/", True, False, False),
    ("https://:@api.test", "api.test", "", "/", False, False, False),
    ("https://@api.test", "api.test", "", "/", False, False, False),
    ("https://a@b@api.test", "api.test", "", "/", True, False, False),
    ("https://api.test/a/./b/../c", "api.test", "", "/a/c", False, False, False),
    ("https://api.test/a/%2e/b/%2E%2e/c", "api.test", "", "/a/c", False, False, False),
    ("https://api.test/..", "api.test", "", "/", False, False, False),
    ("https://api.test/a/..", "api.test", "", "/", False, False, False),
    ("https://api.test/a/.", "api.test", "", "/a/", False, False, False),
    ("https://api.test/./", "api.test", "", "/", False, False, False),
    ("https://api.test", "api.test", "", "/", False, False, False),
    ("https://api.test/?", "api.test", "", "/", False, False, False),
    ("https://api.test/#", "api.test", "", "/", False, False, False),
    ("https://api.test/?x#y", "api.test", "", "/", False, True, True),
    ("https://api.test?x", "api.test", "", "/", False, True, False),
    ("https://xn--bcher-kva.example", "xn--bcher-kva.example", "", "/", False, False, False),
    ("https://xn--zca.de", "xn--zca.de", "", "/", False, False, False),
    ("https://EXAMPLE.com.", "example.com.", "", "/", False, False, False),
    ("https://exa_mple.com", "exa_mple.com", "", "/", False, False, False),
    ("http://.", ".", "", "/", False, False, False),
    ("http://..", "..", "", "/", False, False, False),
    ("http://a..b", "a..b", "", "/", False, False, False),
]

REFUSED_BY_BOTH = [
    "http://4294967296",
    "http://1.2.3.256",
    "http://256.1.1.1",
    "http://1.2.3.4.5",
    "http://1..2",
    "http://0xg.1",
    "http://08.1",
    "http://09",
    "http://a.1",
    "http://a.0x1",
    "https://a.b.c.0x10",
    "https://[fe80::1%25en0]",
    "https://[::1",
    "https://[::1]x",
    "https://[1:2:3:4:5:6:7:8:9]",
    "https://api.test:65536",
    "https://api.test:-1",
    "https://api.test:1a",
    "https://xn--.example",
    "https://a b.com",
    "https://",
    "ftp://api.test",
    "file:///etc",
    "javascript:alert(1)",
    "api.test",
    "",
]

# WHATWG repairs or converts these; the reader refuses them instead of guessing.
REFUSED_HERE_ONLY = [
    "https://a%41.com",
    "https://ex%61mple.com",
    "https://a\\b.com",
    "https:/api.test",
    "https:api.test",
    "https://api.test\t",
    "https://bücher.example",
    "https://faß.de",
    "https://\uff41\uff50\uff49.test",  # full-width letters
    "https://\u2167.com",  # the Roman numeral eight
]


@pytest.mark.parametrize(
    ("raw", "host", "port", "path", "user", "query", "fragment"), SAME_AS_WHATWG
)
def test_reads_a_url_as_whatwg_does(
    raw: str, host: str, port: str, path: str, user: bool, query: bool, fragment: bool
) -> None:
    url = parse_http_url(raw)
    assert url is not None
    assert url.raw == raw
    assert (url.host, "" if url.port is None else str(url.port), url.path) == (host, port, path)
    assert (url.has_userinfo, url.has_query, url.has_fragment) == (user, query, fragment)


@pytest.mark.parametrize("raw", REFUSED_BY_BOTH)
def test_refuses_what_whatwg_refuses(raw: str) -> None:
    assert parse_http_url(raw) is None


@pytest.mark.parametrize("raw", REFUSED_HERE_ONLY)
def test_refuses_what_whatwg_would_repair(raw: str) -> None:
    assert parse_http_url(raw) is None


def test_takes_an_xn_label_whatwg_refuses_but_never_reads_another_host() -> None:
    # xn--a decodes to U+0080, which WHATWG does not allow in a name.
    url = parse_http_url("https://xn--a.example")
    assert url is not None
    assert url.host == "xn--a.example"


@pytest.mark.parametrize("label", ["xn--abc-", "xn--0", "xn--"])
def test_refuses_an_xn_label_that_holds_no_letters_outside_ascii(label: str) -> None:
    assert parse_http_url(f"https://{label}.example") is None


class TestTheParts:
    def test_authority_names_a_port_only_when_it_is_not_the_schemes_own(self) -> None:
        url = parse_http_url("https://api.test:8443/x")
        assert url is not None
        assert (url.authority, url.origin, url.scheme) == (
            "api.test:8443",
            "https://api.test:8443",
            "https",
        )
        plain = parse_http_url("HTTP://API.test:80/x")
        assert plain is not None
        assert (plain.authority, plain.origin) == ("api.test", "http://api.test")

    def test_bare_host_drops_the_brackets_of_an_ipv6_address(self) -> None:
        url = parse_http_url("https://[2001:DB8::1]:9/")
        assert url is not None
        assert (url.host, url.bare_host, url.authority) == (
            "[2001:db8::1]",
            "2001:db8::1",
            "[2001:db8::1]:9",
        )
        named = parse_http_url("https://api.test")
        assert named is not None
        assert named.bare_host == "api.test"


@pytest.mark.parametrize(
    ("raw", "scheme"),
    [
        ("https://x", "https"),
        ("HTTP://x", "http"),
        ("git+ssh://x", "git+ssh"),
        ("mailto:x", "mailto"),
        ("1http://x", None),
        ("://x", None),
        ("x", None),
        ("", None),
    ],
)
def test_scheme_of(raw: str, scheme: str | None) -> None:
    assert scheme_of(raw) == scheme
