"""Redaction, and the token families. The port of node-sdk's test/redact.test.ts."""

from __future__ import annotations

import pickle

import pytest

from onecli import AsyncOneCLI, OneCLIApiError, OneCLIError, OneCLIRequestError
from onecli._errors import redact
from onecli._keys import key_kind
from onecli.types import ApiErrorDetail
from tests._async.recording import record
from tests.stubs import in_order, json_answer


class TestRedact:
    def test_keeps_the_sdks_own_prefix_hints_readable(self) -> None:
        with pytest.raises(OneCLIError, match=r"managing key \(oc_key_\.\.\.\)"):
            AsyncOneCLI(key="oc_agent_abcdefghijkl")

    @pytest.mark.parametrize(
        "token",
        [
            "oc_key_abcdefghijkl_0123456789",
            "oc_agent_abcdefghijkl_0123456789",
            "oc_connect_abcdefghijkl_0123456789",
            "oc_poll_0123456789abcdef",
            "oc_scim_0123456789abcdef",
            "oc_org_0123456789abcdef",
            "oc_0123456789abcdef",
            "aoc_0123456789abcdef",
            "oat_0123456789abcdef",
        ],
    )
    def test_removes_every_token_family_the_server_issues(self, token: str) -> None:
        assert redact(f"a {token} b") == "a [redacted] b"
        assert redact(f"Bearer={token}") == "Bearer=[redacted]"

    def test_removes_url_user_info_and_leaves_plain_words(self) -> None:
        assert redact("http://x:oc_agent_abcdefgh123@gw:1") == "http://[redacted]@gw:1"
        assert redact("the process_id oc_ is fine") == "the process_id oc_ is fine"
        assert redact("doc_string and taco_tuesday") == "doc_string and taco_tuesday"

    @pytest.mark.parametrize(
        ("text", "redacted"),
        [
            # A scheme starts where JavaScript's \b would see a word start.
            ("xhttps://u:p@h", "xhttps://[redacted]@h"),
            ("_https://u:p@h", "_https://u:p@h"),
            ("git+ssh://u:p@h", "git+ssh://[redacted]@h"),
            # User info ends at a space, a slash or the first @.
            ("https://u:p@h/a@b", "https://[redacted]@h/a@b"),
            ("https://u p@h", "https://u p@h"),
            ("https://u\u2028p@h", "https://u\u2028p@h"),
            ("https://u\x85p@h", "https://[redacted]@h"),
            # A token needs six characters after oc_, aoc_ or oat_.
            ("oc_abcde", "oc_abcde"),
            ("oc_key_abcde", "[redacted]"),
            ("xoc_key_abcdef", "xoc_key_abcdef"),
            ("-oc_key_abcdef", "-[redacted]"),
            ("ÉOC_KEY_abcdef", "ÉOC_KEY_abcdef"),
            ("Éoc_key_abcdef", "É[redacted]"),
            ("HTTPS://u:p@h", "HTTPS://[redacted]@h"),
        ],
    )
    def test_reads_word_edges_as_javascript_does(self, text: str, redacted: str) -> None:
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

    @pytest.mark.parametrize("key", ["oat_abc", "oc_poll_abc", "oc_scim_abc"])
    def test_the_owner_part_refuses(self, key: str) -> None:
        with pytest.raises(OneCLIError, match="managing key"):
            AsyncOneCLI(key=key)


@pytest.mark.parametrize(
    ("key", "kind"),
    [
        ("", "none"),
        ("oc_agent_x", "agent"),
        ("oc_connect_x", "connect"),
        ("aoc_x", "old-agent"),
        ("oat_x", "old-agent"),
        ("oc_poll_x", "other"),
        ("oc_scim_x", "other"),
        ("oc_key_x", "managing"),
        ("oc_x", "managing"),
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
