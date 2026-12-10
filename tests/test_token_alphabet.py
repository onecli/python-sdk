"""One alphabet for a token. The port of node-sdk's test/token-alphabet.test.ts."""

from __future__ import annotations

import re

import pytest

from onecli import OneCLI, OneCLIError
from onecli._errors import redact
from onecli._keys import assert_auth_key, assert_session_token
from onecli._session_env import DEFAULT_HOME, build_session_env
from onecli._tokens import TOKEN_CHARS
from onecli._wire import Secret

# A token as the server makes one: the prefix, a 12 character id of small
# letters and 2 to 7, an underscore, and a 43 character secret of letters and
# digits. Made from parts, so no token-shaped text is in this file.
ID = "abcdefgh2345"
SECRET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefg"
TOKEN = "_".join(["oc", "agent", ID, SECRET])
AUTH_KEY = "_".join(["oc", "auth", ID, SECRET])


def env_of(token: str) -> dict[str, str]:
    return build_session_env(
        token=Secret(token),
        session_id="ses_0123",
        vault_id="vlt_4567",
        gateway={"address": "gateway.onecli.sh:443", "scheme": "https"},
        api_url="https://api.onecli.sh",
        home=DEFAULT_HOME,
    )


class TestOneAlphabetForAToken:
    def test_is_the_servers_letters_digits_and_the_underscore(self) -> None:
        assert len(ID) == 12
        assert len(SECRET) == 43
        assert re.fullmatch(f"[{TOKEN_CHARS}]+", TOKEN)
        assert TOKEN_CHARS == "A-Za-z0-9_"

    def test_a_token_of_the_real_shape_passes_both_checks_and_is_hidden_whole(self) -> None:
        assert_session_token(Secret(TOKEN))
        assert env_of(TOKEN)["ONECLI_AGENT_TOKEN"] == TOKEN
        assert redact(f"before {TOKEN} after") == "before [redacted] after"

    def test_an_auth_key_of_the_real_shape_passes_its_check_and_is_hidden_whole(self) -> None:
        assert_auth_key(Secret(AUTH_KEY))
        assert repr(OneCLI.identity(auth_key=AUTH_KEY, url="https://api.test")) == (
            "OneCLIIdentity(url='https://api.test')"
        )
        assert redact(f"before {AUTH_KEY} after") == "before [redacted] after"
        assert redact(f"https://api.test/v2/identity?key={AUTH_KEY}") == (
            "https://api.test/v2/identity?key=[redacted]"
        )

    @pytest.mark.parametrize("extra", [".", "-"])
    def test_refuses_an_auth_key_with_another_character(self, extra: str) -> None:
        # What the check lets through is hidden whole.
        bad = f"{AUTH_KEY}{extra}tail"
        with pytest.raises(OneCLIError, match="The auth key has characters a key never has"):
            assert_auth_key(Secret(bad))
        with pytest.raises(OneCLIError, match="The auth key has characters a key never has"):
            OneCLI.identity(auth_key=bad, url="https://api.test")
        assert redact(bad) == f"[redacted]{extra}tail"

    # What a check lets through, redact hides whole: a character redact stops
    # at is a character both checks refuse.
    @pytest.mark.parametrize("extra", [".", "-"])
    def test_refuses_a_token_with_another_character_in_both_checks(self, extra: str) -> None:
        bad = f"{TOKEN}{extra}tail"
        with pytest.raises(OneCLIError, match="characters a token never has"):
            assert_session_token(Secret(bad))
        with pytest.raises(OneCLIError, match="characters a token never has"):
            OneCLI.agent_session(token=bad, url="https://api.test")
        with pytest.raises(OneCLIError, match="no agent session token that is safe to use"):
            env_of(bad)
        assert redact(bad) == f"[redacted]{extra}tail"
