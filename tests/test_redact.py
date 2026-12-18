"""Redaction, and the token families. The port of node-sdk's test/redact.test.ts."""

from __future__ import annotations

import pickle
import re
import time
from pathlib import Path
from typing import Any, cast

import pytest

import onecli
from onecli import AsyncOneCLI, OneCLIApiError, OneCLIError, OneCLIRequestError
from onecli._errors import redact
from onecli._keys import key_kind
from onecli._tokens import TOKEN_FAMILY, TOKEN_PREFIXES
from onecli._wire import MAX_BODY
from onecli.types import ApiErrorDetail
from tests._async.recording import record
from tests.stubs import in_order, json_answer

SPEC = Path(__file__).resolve().parents[1] / "openapi" / "v2.json"


class TestRedact:
    def test_keeps_the_sdks_own_prefix_hints_readable(self) -> None:
        with pytest.raises(OneCLIError, match=r"managing key \(oc_key_\.\.\.\)"):
            AsyncOneCLI(key="oc_agent_abcdefghijkl")

    @pytest.mark.parametrize("prefix", list(TOKEN_PREFIXES.values()))
    def test_removes_every_token_family_the_server_issues(self, prefix: str) -> None:
        # Every listed prefix is of the one shape redact hides.
        assert prefix.startswith(TOKEN_FAMILY)
        token = prefix + "abcdefghijkl_0123456789_x"
        assert redact(f"a {token} b") == "a [redacted] b"
        assert redact(f"Bearer={token}") == "Bearer=[redacted]"
        # The shortest token that is hidden: a listed prefix and one character.
        for last in ("x", "0", "_"):
            assert redact(f"a {prefix}{last} b") == "a [redacted] b"
        # A token ends at a character no token has (TOKEN_CHARS): a dash or a dot.
        for stop in ("-", "."):
            assert redact(f"a {token}{stop}tail b") == f"a [redacted]{stop}tail b"
        # The prefix with nothing after it is a hint, not a secret.
        for hint in (f"a key ({prefix}...)", f"starts with {prefix}", f"{prefix} and more"):
            assert redact(hint) == hint

    def test_the_sdks_own_hints_survive_word_for_word(self) -> None:
        with pytest.raises(OneCLIError) as caught:
            AsyncOneCLI.agent_session(token="x", url="https://api.test")
        assert str(caught.value) == (
            "OneCLI.agent_session() needs an agent session's token (oc_agent_...). "
            "For a managing key use OneCLI(key=...)."
        )
        with pytest.raises(OneCLIError, match=r"needs a managing key \(oc_key_\.\.\.\)\.$"):
            AsyncOneCLI(key="oc_poll_abc", url="https://api.test")
        with pytest.raises(OneCLIError, match=r"needs a managing key \(oc_key_\.\.\.\)\.$"):
            AsyncOneCLI(key="oc_auth_abcdefgh", url="https://api.test")
        for wrong in ("not-a-key", "oc_agent_abcdefgh"):
            with pytest.raises(OneCLIError) as refused:
                AsyncOneCLI.identity(auth_key=wrong, url="https://api.test")
            assert "a machine's auth key (oc_auth_...)" in str(refused.value)
            assert "[redacted]" not in str(refused.value)

    @pytest.mark.parametrize("start", ["oc", "oc_org"])
    def test_removes_an_older_api_key_which_the_server_still_takes(self, start: str) -> None:
        # Built from parts, so no key-shaped text is in this file.
        older = "_".join([start, "0123456789abcdef" * 4])
        assert redact(f"a {older} b") == "a [redacted] b"
        # The SDK sends it as a key and does not refuse it: the server decides.
        assert key_kind(older) == "managing"
        assert repr(AsyncOneCLI(key=older, url="https://api.test")) == (
            "AsyncOneCLI(url='https://api.test')"
        )

    def test_the_list_of_prefixes_is_the_one_key_kind_reads(self) -> None:
        # The same six kinds as node-sdk's TOKEN_PREFIXES, with Python's spelling.
        assert dict(TOKEN_PREFIXES) == {
            "managing": "oc_key_",
            "auth_key": "oc_auth_",
            "device": "oc_device_",
            "session": "oc_agent_",
            "poll": "oc_poll_",
            "directory_sync": "oc_scim_",
        }
        assert all(key_kind(prefix + "x") == kind for kind, prefix in TOKEN_PREFIXES.items())

    def test_the_list_cannot_be_changed(self) -> None:
        with pytest.raises(TypeError):
            cast("Any", TOKEN_PREFIXES)["managing"] = "x"

    def test_the_package_exports_the_list(self) -> None:
        assert onecli.TOKEN_PREFIXES is TOKEN_PREFIXES

    def test_the_list_has_every_prefix_the_api_description_names(self) -> None:
        # The description writes a token's shape as its prefix and three dots.
        named = set(re.findall(r"(?<![A-Za-z0-9_])([a-z]+_[a-z]+_)\.\.\.", SPEC.read_text("utf-8")))
        assert {"oc_key_", "oc_agent_", "oc_auth_"} <= named
        assert sorted(named - set(TOKEN_PREFIXES.values())) == []

    def test_user_info_is_hidden_whatever_stands_before_the_scheme(self) -> None:
        assert redact("a" * 32 + "://u:p@h") == "a" * 32 + "://[redacted]@h"
        assert redact("a.b-" * 20 + "://u:p@h") == "a.b-" * 20 + "://[redacted]@h"
        # No scheme is matched, so a run longer than any scheme hides its password too.
        assert redact("a" * 33 + "://u:p@h") == "a" * 33 + "://[redacted]@h"
        assert redact("a" * 40 + "://user:hunter2@host/x") == "a" * 40 + "://[redacted]@host/x"
        assert redact("a" * 33 + "://oc_agent_abcdefgh123@h") == "a" * 33 + "://[redacted]@h"
        # A scheme glued to a word with an underscore, or to a digit.
        assert redact("see_postgres://user:hunter2@host/x") == "see_postgres://[redacted]@host/x"
        assert redact("1https://user:hunter2@host/x") == "1https://[redacted]@host/x"

    @pytest.mark.parametrize(
        "unit",
        ["word ", "a", "a.", "a+b-", "a://b@c x@y ://@ ", "a://", "oc_-", "x:"],
        ids=repr,
    )
    def test_reads_the_largest_body_the_sdk_takes_in_a_time_that_grows_with_its_size(
        self, unit: str
    ) -> None:
        # 4 MB is the largest answer the SDK reads. When the pattern matched
        # a scheme with no bound, 400 KB of "a." took 37 seconds.
        text = (unit * (MAX_BODY // len(unit) + 1))[:MAX_BODY]
        started = time.perf_counter()
        redact(text)
        assert time.perf_counter() - started < 5

    def test_removes_a_1password_token_and_a_bitwarden_pairing_code(self) -> None:
        assert redact("a ops_eyJhbGciOiJ9.x-y_z+w/v= b") == "a [redacted] b"
        assert redact(f"a {'ab' * 32}_{'CD' * 32} b") == "a [redacted] b"
        # The bare word and one hex hash alone are no secret.
        kept = "the ops_ word and a sha256 " + "ab" * 32
        assert redact(kept) == kept

    def test_removes_url_user_info_and_leaves_plain_words(self) -> None:
        assert redact("http://x:oc_agent_abcdefgh123@gw:1") == "http://[redacted]@gw:1"
        assert redact("the process_id oc_ is fine") == "the process_id oc_ is fine"
        assert redact("doc_string and taco_tuesday") == "doc_string and taco_tuesday"

    @pytest.mark.parametrize(
        ("text", "redacted"),
        [
            # User info is hidden whatever stands before the ://.
            ("xhttps://u:p@h", "xhttps://[redacted]@h"),
            ("_https://u:p@h", "_https://[redacted]@h"),
            ("git+ssh://u:p@h", "git+ssh://[redacted]@h"),
            # User info ends at a space, a slash or the first @.
            ("https://u:p@h/a@b", "https://[redacted]@h/a@b"),
            ("https://u p@h", "https://u p@h"),
            ("https://u\u2028p@h", "https://u\u2028p@h"),
            ("https://u\x85p@h", "https://[redacted]@h"),
            # A shape that is not a listed prefix needs six characters after oc_.
            ("oc_abcde", "oc_abcde"),
            ("oc_abcdef", "[redacted]"),
            ("oc_org_x", "oc_org_x"),
            ("oc_key_", "oc_key_"),
            ("oc_agent_", "oc_agent_"),
            ("oc_agent_.x", "oc_agent_.x"),
            ("oc_agent_x.y", "[redacted].y"),
            ("oc_auth_", "oc_auth_"),
            ("oc_auth_x", "[redacted]"),
            ("oc_auth_abcdefghijkl_0123456789", "[redacted]"),
            ("oc_key_abcde", "[redacted]"),
            ("xoc_key_abcdef", "xoc_key_abcdef"),
            ("-oc_key_abcdef", "-[redacted]"),
            ("ÉOC_KEY_abcdef", "ÉOC_KEY_abcdef"),
            ("Éoc_key_abcdef", "É[redacted]"),
            ("HTTPS://u:p@h", "HTTPS://[redacted]@h"),
        ],
    )
    def test_answers_what_node_sdks_redact_answers(self, text: str, redacted: str) -> None:
        # Each expected value is what node-sdk's own redact() answers.
        assert redact(text) == redacted

    @pytest.mark.anyio
    async def test_covers_error_details_too(self, monkeypatch: pytest.MonkeyPatch) -> None:
        body = {
            "error": {
                "code": "validation_failed",
                "message": "bad",
                "details": [
                    {"field": "x", "issue": "y", "message": "got oc_scim_0123456789abcdef"},
                    {"junk": 1},
                ],
                "requestId": None,
            }
        }
        record(monkeypatch, in_order(json_answer(422, body)))
        with pytest.raises(OneCLIApiError) as caught:
            await AsyncOneCLI(key="oc_key_x", url="https://api.test").vaults.list()
        assert caught.value.details == [
            ApiErrorDetail(field="x", issue="y", message="got [redacted]")
        ]

    @pytest.mark.parametrize("key", ["oc_poll_abc", "oc_scim_abc", "oc_auth_abc"])
    def test_the_owner_part_refuses(self, key: str) -> None:
        with pytest.raises(OneCLIError, match="managing key"):
            AsyncOneCLI(key=key)

    def test_the_owner_part_takes_a_device_key(self) -> None:
        # A device key that may manage acts as its person: the server decides.
        device = "_".join(["oc", "device", "abcdefghijkl", "secret"])
        assert repr(AsyncOneCLI(key=device, url="https://api.test")) == (
            "AsyncOneCLI(url='https://api.test')"
        )


@pytest.mark.parametrize(
    ("key", "kind"),
    [
        ("", "none"),
        ("oc_agent_x", "session"),
        ("oc_auth_x", "auth_key"),
        ("oc_device_x", "device"),
        ("oc_poll_x", "poll"),
        ("oc_scim_x", "directory_sync"),
        ("oc_key_x", "managing"),
        # Anything else is sent as a key, an older API key too: the server says what it is.
        ("oc_x", "managing"),
        ("oc_org_x", "managing"),
        ("anything", "managing"),
    ],
)
def test_key_kind_reads_the_prefix(key: str, kind: str) -> None:
    assert key_kind(key) == kind


class TestTheErrors:
    def test_every_one_is_a_onecli_error_with_its_message_redacted(self) -> None:
        error = OneCLIRequestError(
            "bad oc_key_abcdefghij", url="https://u:p@api.test/x", status_code=502
        )
        assert isinstance(error, OneCLIError)
        assert str(error) == "[URL=https://[redacted]@api.test/x] [StatusCode=502] bad [redacted]"
        assert error.message == str(error)
        assert error.url == "https://[redacted]@api.test/x"

    def test_survive_a_pickle_with_every_field(self) -> None:
        error = OneCLIApiError(
            "No such vault.",
            url="https://api.test/v2/vaults/v9",
            status_code=404,
            code="not_found",
            details=[ApiErrorDetail(field="a", issue="b", message="c")],
            request_id="r1",
            retry_after=2.5,
        )
        again = pickle.loads(pickle.dumps(error))  # noqa: S301 - our own bytes
        assert type(again) is OneCLIApiError
        assert str(again) == str(error)
        assert (again.code, again.reason, again.request_id, again.retry_after) == (
            "not_found",
            "No such vault.",
            "r1",
            2.5,
        )
        assert again.details == error.details
        plain = pickle.loads(pickle.dumps(OneCLIError("x oc_key_abcdefghij")))  # noqa: S301
        assert str(plain) == "x [redacted]"
