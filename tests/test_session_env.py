"""What a sandbox needs, against node-sdk's own cases.

The port of node-sdk's test/session-env.test.ts. tests/fixtures/session-env.json
is node-sdk's file, copied byte for byte
(scripts/sync-fixtures.sh checks it): both SDKs must give the same
environment and the same hosts for every case in it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, TypedDict

import pytest

from onecli import OneCLIError
from onecli._session_env import (
    DEFAULT_HOME,
    SETUP_COMMAND,
    allow_hosts_for,
    build_session_env,
    check_home,
    gateway_base_url,
)
from onecli._wire import Secret
from onecli.types import SessionGateway

# Made from parts, so no key-shaped text is in this file.
TOKEN = "_".join(["oc", "agent", "envtest0123456789_AbC"])
PLACEHOLDER = "<token>"


class FixtureCase(TypedDict):
    name: str
    input: dict[str, Any]
    env: dict[str, str]
    allowHosts: list[str]


FIXTURE: list[FixtureCase] = json.loads(
    (Path(__file__).parent / "fixtures" / "session-env.json").read_text(encoding="utf-8")
)["cases"]

HOSTED: dict[str, Any] = {
    "token": TOKEN,
    "session_id": "ses_0123",
    "vault_id": "vlt_4567",
    "gateway": {"address": "gateway.onecli.sh:443", "scheme": "https"},
    "api_url": "https://api.onecli.sh",
    "home": DEFAULT_HOME,
}


def _secret(token: object) -> object:
    """A token the way the SDK hands it over: in a Secret. Anything else as it is."""
    return Secret(token) if isinstance(token, str) else token


def env_of(case: FixtureCase, **change: object) -> dict[str, str]:
    given = case["input"]
    return build_session_env(
        token=_secret(change.get("token", TOKEN)),
        session_id=given["sessionId"],
        vault_id=given["vaultId"],
        gateway=given["gateway"],
        api_url=given["apiUrl"],
        home=given["home"],
    )


def hosted(**change: object) -> dict[str, str]:
    values = {**HOSTED, **change}
    return build_session_env(**{**values, "token": _secret(values["token"])})


class TestTheSandboxsEnvironment:
    def test_has_cases_to_check(self) -> None:
        assert len(FIXTURE) >= 4

    @pytest.mark.parametrize("case", FIXTURE, ids=[case["name"] for case in FIXTURE])
    def test_is_exactly_the_fixtures(self, case: FixtureCase) -> None:
        expected = {name: value.replace(PLACEHOLDER, TOKEN) for name, value in case["env"].items()}
        assert env_of(case) == expected
        # The same names in the same order, as the connect script writes them.
        assert list(env_of(case)) == list(case["env"])
        given = case["input"]
        assert allow_hosts_for(given["apiUrl"], given["gateway"]) == case["allowHosts"]

    @pytest.mark.parametrize("case", FIXTURE, ids=[case["name"] for case in FIXTURE])
    def test_takes_the_gateway_as_a_model_too(self, case: FixtureCase) -> None:
        given = case["input"]
        model = SessionGateway.model_validate(given["gateway"])
        assert allow_hosts_for(given["apiUrl"], model) == case["allowHosts"]
        assert gateway_base_url(model, "api.example.com") == gateway_base_url(
            given["gateway"], "api.example.com"
        )

    def test_has_21_names_and_every_value_is_plain(self) -> None:
        for case in FIXTURE:
            env = env_of(case)
            assert len(env) == 21
            for value in env.values():
                assert re.fullmatch(r"[A-Za-z0-9_.:/@,\[\]-]+", value)

    def test_carries_the_token_in_the_proxy_settings_and_one_name_and_nowhere_else(
        self,
    ) -> None:
        holders = sorted(name for name, value in hosted().items() if TOKEN in value)
        assert holders == [
            "HTTPS_PROXY",
            "HTTP_PROXY",
            "ONECLI_AGENT_TOKEN",
            "http_proxy",
            "https_proxy",
        ]

    def test_lets_a_call_to_the_api_or_to_the_gateways_own_address_skip_the_proxy(self) -> None:
        env = hosted()
        assert env["NO_PROXY"] == "localhost,127.0.0.1,api.onecli.sh,gateway.onecli.sh"
        assert env["no_proxy"] == env["NO_PROXY"]

    def test_names_in_no_proxy_every_host_of_the_allow_list_not_ipv6_once(self) -> None:
        for case in FIXTURE:
            skipped = env_of(case)["NO_PROXY"].split(",")
            assert len(set(skipped)) == len(skipped)
            given = case["input"]
            for host in allow_hosts_for(given["apiUrl"], given["gateway"]):
                if ":" not in host:
                    assert host in skipped
            # Names only: a port or a token here would be read as part of a host name.
            for entry in skipped:
                assert re.fullmatch(r"[A-Za-z0-9.-]+", entry)

    @pytest.mark.parametrize(
        "change",
        [
            {"token": ""},
            {"token": "_".join(["oc", "key", "abc"])},
            {"token": f"{TOKEN};id"},
            {"token": f"{TOKEN} x"},
            {"token": f"{TOKEN}'"},
            {"token": f"{TOKEN}\nX=1"},
            {"token": f"{TOKEN}\n"},
            {"token": None},
            {"session_id": "agt 1"},
            {"session_id": "$(id)"},
            {"session_id": 7},
            {"vault_id": ""},
            {"vault_id": "v/1"},
            {"vault_id": "v1\n"},
        ],
        ids=[
            "no token",
            "a managing key",
            "a token with a shell character",
            "a token with a space",
            "a token with a quote",
            "a token with a line break",
            "a token that ends in a line break",
            "a token that is not text",
            "a session id with a space",
            "a session id with a command",
            "a session id that is not text",
            "an empty vault id",
            "a vault id with a slash",
            "a vault id that ends in a line break",
        ],
    )
    def test_refuses(self, change: dict[str, object]) -> None:
        # The words are node-sdk's.
        message = (
            r"^The server's answer had no agent session token that is safe to use\.$"
            if "token" in change
            else r"^The server's agent session id or vault id is not safe to use\.$"
        )
        with pytest.raises(OneCLIError, match=message):
            hosted(**change)

    @pytest.mark.parametrize(
        ("gateway", "message"),
        [
            (None, "had no gateway"),
            ("gw.example:443", "had no gateway"),
            (443, "had no gateway"),
            (True, "had no gateway"),
            ({}, "scheme is not http or https"),
            ([], "scheme is not http or https"),
            ({"address": "gw.example:443", "scheme": "ftp"}, "scheme is not http or https"),
            ({"address": "gw.example", "scheme": "https"}, "not a plain host and port"),
            ({"address": "gw.example:443/x", "scheme": "https"}, "not a plain host and port"),
            ({"address": "u@gw.example:443", "scheme": "https"}, "not a plain host and port"),
            ({"address": "gw.example:443 x", "scheme": "https"}, "not a plain host and port"),
            ({"address": "$(id):443", "scheme": "https"}, "not a plain host and port"),
            ({"address": "https://gw.example:443", "scheme": "https"}, "not a plain host and port"),
            ({"address": "gw.example:443\n", "scheme": "https"}, "not a plain host and port"),
            ({"address": 443, "scheme": "https"}, "not a plain host and port"),
        ],
        ids=[
            "no gateway",
            "a gateway that is text",
            "a gateway that is a number",
            "a gateway that is true",
            "an empty gateway",
            "a gateway that is a list",
            "a scheme that is not http or https",
            "an address with no port",
            "an address with a path",
            "an address with a user",
            "an address with a space",
            "an address with a command",
            "an address that is a full URL",
            "an address that ends in a line break",
            "an address that is not text",
        ],
    )
    def test_refuses_a_server_answer_with(self, gateway: object, message: str) -> None:
        with pytest.raises(OneCLIError, match=message):
            hosted(gateway=gateway)
        with pytest.raises(OneCLIError, match=message):
            allow_hosts_for(HOSTED["api_url"], gateway)
        with pytest.raises(OneCLIError, match=message):
            gateway_base_url(gateway, "api.example.com")

    @pytest.mark.parametrize(
        "api_url",
        [
            "api.onecli.sh",
            "ftp://api.onecli.sh",
            "https://user:pass@api.onecli.sh",
            "https://api.onecli.sh/?x=1",
            "https://api.onecli.sh/#f",
            "https://api.onecli.sh/a b",
            "https://api.onecli.sh/$(id)",
            "https://api.onecli.sh'",
            "https://[fd00::5",
            "https://api.onecli.sh\n",
            "",
            None,
        ],
    )
    def test_refuses_the_api_address(self, api_url: object) -> None:
        with pytest.raises(OneCLIError, match="API address"):
            hosted(api_url=api_url)
        with pytest.raises(OneCLIError, match="API address"):
            allow_hosts_for(api_url, HOSTED["gateway"])

    @pytest.mark.parametrize(
        "api_url", ["https://0x1.2.3.4.5", "http://[1::2::3]", "https://a:99999"]
    )
    def test_refuses_an_api_address_whatwg_cannot_read(self, api_url: str) -> None:
        with pytest.raises(OneCLIError, match=r"^The API address is not a valid URL\.$"):
            hosted(api_url=api_url)

    def test_names_an_ipv6_api_address_bare_in_the_allow_list_and_not_in_no_proxy(self) -> None:
        env = hosted(api_url="http://[fd00::5]:10254")
        assert env["NO_PROXY"] == "localhost,127.0.0.1,gateway.onecli.sh"
        assert allow_hosts_for("http://[fd00::5]:10254", HOSTED["gateway"]) == [
            "gateway.onecli.sh",
            "fd00::5",
        ]

    def test_names_a_host_once_when_the_api_and_the_gateway_share_it(self) -> None:
        gateway = {"address": "localhost:10255", "scheme": "http"}
        assert allow_hosts_for("http://localhost:10254", gateway) == ["localhost"]
        env = hosted(api_url="http://localhost:10254", gateway=gateway)
        assert env["NO_PROXY"] == "localhost,127.0.0.1"

    def test_never_puts_the_token_into_an_error(self) -> None:
        tries = [
            {"token": f"{TOKEN};id"},
            {"api_url": f"https://x:{TOKEN}@api.onecli.sh"},
            {"home": f"/tmp/{TOKEN} x"},
        ]
        for change in tries:
            with pytest.raises(OneCLIError) as caught:
                hosted(**change)
            assert TOKEN not in str(caught.value)


class TestHome:
    def test_is_tmp_onecli_unless_the_caller_says_otherwise(self) -> None:
        assert DEFAULT_HOME == "/tmp/onecli"

    @pytest.mark.parametrize(
        ("home", "expected"),
        [
            ("/tmp/onecli", "/tmp/onecli"),
            ("/home/agent/.onecli", "/home/agent/.onecli"),
            ("/opt/one_cli-2/", "/opt/one_cli-2"),
            ("/a//", "/a"),
        ],
    )
    def test_takes(self, home: str, expected: str) -> None:
        assert check_home(home) == expected

    @pytest.mark.parametrize(
        "home",
        [
            "",
            "/",
            "//",
            "tmp/onecli",
            "~/onecli",
            "./onecli",
            "/tmp/../etc",
            "/tmp/onecli/..",
            "/tmp/my folder",
            "/tmp/$HOME",
            "/tmp/`id`",
            "/tmp/a;b",
            "/tmp/a'b",
            '/tmp/a"b',
            "/tmp/a\nb",
            "/tmp/onecli\n",
            "C:\\onecli",
            42,
            None,
        ],
    )
    def test_refuses(self, home: object) -> None:
        with pytest.raises(OneCLIError):
            check_home(home)

    def test_names_the_root_folder_in_its_own_words(self) -> None:
        with pytest.raises(OneCLIError, match=r"^home cannot be the root folder\.$"):
            check_home("//")


class TestTheSetupCommand:
    def test_is_this_exact_line(self) -> None:
        assert SETUP_COMMAND == (
            "s=$(env -u CURL_CA_BUNDLE -u SSL_CERT_FILE curl --noproxy '*' -fsSL "
            '"$ONECLI_API_HOST/v1/install/connect")'
            ' && printf %s "$s" | sh'
        )

    def test_holds_no_secret_and_no_address(self) -> None:
        assert "oc_" not in SETUP_COMMAND
        assert "http" not in SETUP_COMMAND
        # The script reads the token from the environment, never from its arguments.
        assert "ONECLI_AGENT" not in SETUP_COMMAND
        assert SETUP_COMMAND.endswith("| sh")
        assert '"$ONECLI_API_HOST/' in SETUP_COMMAND

    def test_is_one_line(self) -> None:
        assert not re.search(r"[\r\n]", SETUP_COMMAND)


def test_the_hosts_a_sandbox_must_reach_are_host_names_only() -> None:
    for case in FIXTURE:
        given = case["input"]
        for host in allow_hosts_for(given["apiUrl"], given["gateway"]):
            assert re.fullmatch(r"[A-Za-z0-9.:-]+", host)
            assert "//" not in host
            assert TOKEN not in host


HTTPS = {"address": "gateway.onecli.sh:443", "scheme": "https"}
LOCAL = {"address": "localhost:10255", "scheme": "http"}


class TestTheAddressForm:
    @pytest.mark.parametrize(
        ("gateway", "host", "expected"),
        [
            (HTTPS, "api.example.com", "https://gateway.onecli.sh/r/api.example.com"),
            (HTTPS, "API.Example.com", "https://gateway.onecli.sh/r/api.example.com"),
            (HTTPS, "  api.example.com ", "https://gateway.onecli.sh/r/api.example.com"),
            (HTTPS, "\ufeffapi.example.com\u3000", "https://gateway.onecli.sh/r/api.example.com"),
            (HTTPS, "api.example.com\n", "https://gateway.onecli.sh/r/api.example.com"),
            (HTTPS, "api.example.com:8443", "https://gateway.onecli.sh/r/api.example.com:8443"),
            (HTTPS, "api.example.com:65535", "https://gateway.onecli.sh/r/api.example.com:65535"),
            (HTTPS, "10.1.2.3", "https://gateway.onecli.sh/r/10.1.2.3"),
            (HTTPS, "a", "https://gateway.onecli.sh/r/a"),
            (LOCAL, "api.example.com", "http://localhost:10255/r/api.example.com"),
            (
                {"address": "gw.example:80", "scheme": "http"},
                "api.example.com",
                "http://gw.example/r/api.example.com",
            ),
            (
                {"address": "gw.example:443", "scheme": "http"},
                "api.example.com",
                "http://gw.example:443/r/api.example.com",
            ),
            (
                {"address": "gw.example:8443", "scheme": "https"},
                "api.example.com",
                "https://gw.example:8443/r/api.example.com",
            ),
        ],
    )
    def test_on_a_gateway_for_a_host(
        self, gateway: dict[str, str], host: str, expected: str
    ) -> None:
        assert gateway_base_url(gateway, host) == expected

    @pytest.mark.parametrize(
        "host",
        [
            "",
            " ",
            "https://api.example.com",
            "api.example.com/v1",
            "api.example.com/",
            "user@api.example.com",
            "api.example.com?x=1",
            "api.example.com#f",
            "api example.com",
            "api.example.com:99999",
            "api.example.com:65536",
            "api.example.com:",
            ".api.example.com",
            "api.example.com.",
            "-api.example.com",
            "[::1]",
            "../x",
            "a/../b",
            "\u0130.example.com",
            None,
            7,
        ],
    )
    def test_refuses_as_a_host(self, host: object) -> None:
        with pytest.raises(OneCLIError, match="give the API's host"):
            gateway_base_url(HTTPS, host)
