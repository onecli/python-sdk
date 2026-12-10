"""The wire helpers both clients share: answers read, bodies built, URLs and inputs checked."""

from __future__ import annotations

import pickle
from typing import NoReturn

import pytest

from onecli import NOT_GIVEN, OneCLIApiError, OneCLIError, OneCLIRequestError
from onecli._wire import (
    NotGiven,
    Secret,
    api_error,
    check_idempotency_key,
    check_timeout,
    decode,
    json_body,
    normalize_base_url,
    parse_json,
    retry_after_of,
    safe_origin,
    seg,
    to_wire,
    unread,
    url_with_query,
)
from onecli.types import (
    HeaderInjection,
    InjectionConfig,
    NetworkTarget,
    OrgRuleTargetInput,
    OwnService,
    Page,
    Usage,
    Vault,
)
from onecli.types._openapi import UsageByResultItem

VAULT: dict[str, object] = {
    "id": "v1",
    "name": "Prod",
    "slug": None,
    "serviceCount": 3,
    "lastUsedAt": None,
    "createdAt": "2026-11-28T00:00:00Z",
    "logoUrl": None,
    "memberCount": 2,
    "members": [],
}


class TestReadingAnAnswer:
    def test_reads_a_whole_answer_into_python_names(self) -> None:
        vault = decode(Vault, VAULT)
        assert (vault.id, vault.member_count, vault.last_used_at) == ("v1", 2, None)
        assert vault.model_dump(mode="json", by_alias=True, exclude_unset=True) == VAULT

    def test_keeps_a_field_the_sdk_does_not_know(self) -> None:
        vault = decode(Vault, {**VAULT, "color": "green"})
        assert vault.model_dump(by_alias=True)["color"] == "green"

    def test_keeps_an_enum_value_a_newer_server_adds(self) -> None:
        row = decode(UsageByResultItem, {"count": 1, "result": "teleported"})
        assert row.result == "teleported"

    def test_never_fails_on_a_field_left_out_and_leaves_it_unset(self) -> None:
        vault = decode(Vault, {"id": "v1", "name": "Prod"})
        assert (vault.id, vault.name) == ("v1", "Prod")
        assert vault.model_fields_set == {"id", "name"}
        assert not hasattr(vault, "member_count")

    def test_keeps_a_value_of_another_type_as_the_server_sent_it(self) -> None:
        vault = decode(Vault, {**VAULT, "memberCount": "two"})
        assert vault.member_count == "two"
        assert vault.service_count == 3

    def test_reads_a_field_given_by_its_python_name_too(self) -> None:
        vault = decode(Vault, {"id": "v1", "member_count": "two"})
        assert vault.member_count == "two"

    def test_walks_lists_dicts_and_annotated_values(self) -> None:
        usage = decode(Usage, {"days": 4, "extra": {"a": 1, "b": "many"}, "byResult": []})
        assert usage.extra == {"a": 1, "b": "many"}
        service = decode(OwnService, {"id": "i1", "allows": ["read", 7, "fly"]})
        assert service.allows == ["read", 7, "fly"]

    def test_reads_a_page_and_keeps_a_row_it_cannot_type(self) -> None:
        page = decode(Page[Vault], {"data": [VAULT, "odd"], "nextCursor": None})
        assert page.data[0].id == "v1"
        assert page.data[1] == "odd"
        assert page.next_cursor is None

    @pytest.mark.parametrize("answer", [None, "text", 7, [VAULT]])
    def test_keeps_an_answer_that_is_not_an_object_as_it_is(self, answer: object) -> None:
        assert decode(Vault, answer) == answer

    def test_types_the_member_of_a_union_that_fits_and_keeps_the_rest(self) -> None:
        typed: object = decode(InjectionConfig, {"headerName": "X-Key"})
        assert typed == HeaderInjection(header_name="X-Key")
        loose: object = decode(InjectionConfig | None, None)
        assert loose is None
        assert decode(InjectionConfig, 7) == 7


class TestBuildingABody:
    def test_sends_a_model_by_its_api_names_with_only_what_was_set(self) -> None:
        assert to_wire(NetworkTarget(host_pattern="x.test")) == {
            "kind": "network",
            "hostPattern": "x.test",
        }

    def test_reads_a_mapping_into_its_shape_by_python_or_api_names(self) -> None:
        for given in (
            {"kind": "network", "host_pattern": "x"},
            {"kind": "network", "hostPattern": "x"},
        ):
            assert to_wire(given, OrgRuleTargetInput) == {"kind": "network", "hostPattern": "x"}

    def test_sends_a_mapping_that_fits_no_shape_as_written(self) -> None:
        odd = {"kind": "galaxy", "a_b": [{"c_d": 1}]}
        assert to_wire(odd, OrgRuleTargetInput) == odd
        assert to_wire({"x": (1, 2)}) == {"x": [1, 2]}

    def test_walks_lists(self) -> None:
        targets = [NetworkTarget(host_pattern="a"), {"kind": "network", "host_pattern": "b"}]
        assert to_wire(targets, OrgRuleTargetInput) == [
            {"kind": "network", "hostPattern": "a"},
            {"kind": "network", "hostPattern": "b"},
        ]
        assert to_wire("plain") == "plain"

    def test_lets_a_value_error_of_the_callers_own_go_on_as_it_came(self) -> None:
        # Only pydantic's own errors are read as the SDK's. A mapping of the
        # caller's that raises while it is walked raises as it did before.
        class Mine(dict[str, object]):
            def items(self) -> NoReturn:
                msg = "mine"
                raise ValueError(msg)

        with pytest.raises(ValueError, match="mine") as caught:
            to_wire(Mine(a=1))
        assert type(caught.value) is ValueError

    def test_writes_json_as_json_stringify_does(self) -> None:
        # The bytes node's JSON.stringify gives for the same values.
        body = {"b": "é", "d": "\u2028", "e": "\x7f", "f": "</", "n": [1, True, None]}
        assert (
            json_body(body)
            == '{"b":"é","d":"\u2028","e":"\x7f","f":"</","n":[1,true,null]}'.encode()
        )

    def test_escapes_a_lone_surrogate_as_json_stringify_does(self) -> None:
        # JSON.stringify({a: "\ud800", b: "é"}) is {"a":"\ud800","b":"é"}: the same JSON.
        written = json_body({"a": "\ud800", "b": "é"})
        assert written == b'{"a":"\\ud800","b":"\\u00e9"}'
        assert parse_json(written.decode()) == {"a": "\ud800", "b": "é"}


class TestAPathSegment:
    @pytest.mark.parametrize(
        ("value", "encoded"),
        [
            ("v1", "v1"),
            ("v/1", "v%2F1"),
            ("a b", "a%20b"),
            ("a?b#c", "a%3Fb%23c"),
            ("!'()*-._~", "!'()*-._~"),
            ("%", "%25"),
            ("...", "..."),
            ("é", "%C3%A9"),
            ("\U0001f600", "%F0%9F%98%80"),
            # encodeURIComponent reads a pair as its character.
            ("\ud83d\ude00", "%F0%9F%98%80"),
        ],
    )
    def test_encodes_as_encode_uri_component_does(self, value: str, encoded: str) -> None:
        assert seg(value) == encoded

    @pytest.mark.parametrize(
        ("value", "message"),
        [
            ("", r"^An id is required\.$"),
            (None, r"^An id is required\.$"),
            (7, r"^An id is required\.$"),
            (".", r"^An id cannot be \. or \.\.$"),
            ("..", r"^An id cannot be \. or \.\.$"),
            ("\ud800", r"^An id must be text that UTF-8 can carry\.$"),
            ("a\udc00b", r"^An id must be text that UTF-8 can carry\.$"),
        ],
    )
    def test_refuses(self, value: object, message: str) -> None:
        with pytest.raises(OneCLIError, match=message):
            seg(value)


class TestAQuery:
    def test_is_written_as_url_search_params_writes_it(self) -> None:
        url = url_with_query(
            "https://api.test",
            "/v2/x",
            {"q": "a b&c=d", "on": True, "off": False, "n": 5, "skip": None, "t": "~*'!"},
        )
        assert url == "https://api.test/v2/x?q=a+b%26c%3Dd&on=true&off=false&n=5&t=%7E*%27%21"

    def test_leaves_the_question_mark_out_when_nothing_is_sent(self) -> None:
        assert (
            url_with_query("https://api.test", "/v2/x", {"skip": None}) == "https://api.test/v2/x"
        )
        assert url_with_query("https://api.test", "/v2/x") == "https://api.test/v2/x"

    @pytest.mark.parametrize(
        ("value", "written"),
        [
            # What node's URLSearchParams writes for each.
            ("\ud800", "%EF%BF%BD"),
            ("a\udc00b", "a%EF%BF%BDb"),
            ("\ud83d\ude00", "%F0%9F%98%80"),
            ("\ude00\ud83d", "%EF%BF%BD%EF%BF%BD"),
        ],
    )
    def test_writes_a_lone_surrogate_as_url_search_params_does(
        self, value: str, written: str
    ) -> None:
        assert url_with_query("https://api.test", "/v2/x", {"q": value}).endswith(f"?q={written}")


class TestTheBaseUrl:
    @pytest.mark.parametrize(
        ("raw", "normalized"),
        [
            ("https://api.test", "https://api.test"),
            ("https://api.test/", "https://api.test"),
            ("https://api.test/base//", "https://api.test/base"),
            ("http://localhost:10254", "http://localhost:10254"),
            ("https://[::1]:8443/", "https://[::1]:8443"),
        ],
    )
    def test_takes(self, raw: str, normalized: str) -> None:
        assert normalize_base_url(raw) == normalized

    @pytest.mark.parametrize(
        ("raw", "message"),
        [
            ("not a url", "not a valid URL"),
            ("", "not a valid URL"),
            (None, "not a valid URL"),
            ("ftp://api.test", r"http:// or https://"),
            ("javascript:alert(1)", r"http:// or https://"),
            ("https://", "not a valid URL"),
            ("https://u:p@api.test", "user or password"),
            ("https://api.test/?x=1", "query or a fragment"),
            ("https://api.test/?", "query or a fragment"),
            ("https://api.test/#", "query or a fragment"),
        ],
    )
    def test_refuses(self, raw: object, message: str) -> None:
        with pytest.raises(OneCLIError, match=message):
            normalize_base_url(raw)

    @pytest.mark.parametrize(
        ("url", "origin"),
        [
            ("https://api.test/v2/x?q=1", "api.test"),
            ("https://api.test:8443/x", "api.test:8443"),
            ("https://u:p@api.test/x", "api.test"),
            ("not a url", "the OneCLI API"),
        ],
    )
    def test_safe_origin_is_the_host_and_never_a_path_or_a_user(
        self, url: str, origin: str
    ) -> None:
        assert safe_origin(url) == origin


class TestInputChecks:
    @pytest.mark.parametrize("timeout", [0.001, 1, 10.0, 1e9])
    def test_takes_a_timeout(self, timeout: float) -> None:
        assert check_timeout(timeout) == float(timeout)

    @pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), True, "10", None])
    def test_refuses_a_timeout(self, timeout: object) -> None:
        with pytest.raises(
            OneCLIError, match=r"^The timeout must be a number of seconds above 0\.$"
        ):
            check_timeout(timeout)

    @pytest.mark.parametrize("key", ["a", "k" * 255, "!~", "550e8400-e29b-41d4-a716-446655440000"])
    def test_takes_an_idempotency_key(self, key: str) -> None:
        assert check_idempotency_key(key) == key


class TestReadingAFailedAnswer:
    def make(self, text: str, status: int = 400, **headers: str | None) -> OneCLIApiError:
        return api_error(
            status=status,
            url="https://api.test/v2/x",
            text=text,
            request_id=headers.get("request_id"),
            retry_after=headers.get("retry_after"),
        )

    def test_reads_the_v2_shape(self) -> None:
        error = self.make(
            '{"error":{"code":"validation_failed","message":"Bad.","details":'
            '[{"field":"name","issue":"too_long","message":"Too long."}],"requestId":"r1"}}',
            422,
            request_id="header-id",
            retry_after="2",
        )
        assert (error.code, error.reason, error.request_id, error.retry_after) == (
            "validation_failed",
            "Bad.",
            "r1",
            2,
        )
        assert [d.field for d in error.details] == ["name"]

    def test_keeps_the_headers_request_id_when_the_body_has_none(self) -> None:
        error = self.make('{"error":{"code":"x","message":"m","requestId":null}}', request_id="h1")
        assert error.request_id == "h1"

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "<html>",
            "NaN",
            '{"error":NaN}',
            "[]",
            '{"error":7}',
            '{"error":"Flat."}',
            '{"error":{"message":7}}',
            "null",
        ],
    )
    def test_keeps_the_status_line_for_any_other_body(self, text: str) -> None:
        error = self.make(text, 503)
        assert (error.code, error.reason, error.details) == ("unknown", "OneCLI returned 503", [])
        assert str(error) == "[URL=https://api.test/v2/x] [StatusCode=503] OneCLI returned 503"

    @pytest.mark.parametrize(
        ("if_lost", "ending"),
        [(None, "No body."), ("It may have run.", "No body. It may have run.")],
    )
    def test_the_error_for_a_body_that_cannot_be_read(
        self, if_lost: str | None, ending: str
    ) -> None:
        error = unread("No body.", url="https://api.test/v2/x", status=200, if_lost=if_lost)
        assert type(error) is OneCLIRequestError
        assert str(error) == f"[URL=https://api.test/v2/x] [StatusCode=200] {ending}"

    def test_parse_json_refuses_what_json_parse_refuses(self) -> None:
        assert parse_json('{"a":[1,2.5,"x",null,true]}') == {"a": [1, 2.5, "x", None, True]}
        for text in ("NaN", "Infinity", "-Infinity", '{"a":NaN}', ""):
            with pytest.raises(ValueError, match=r"JSON|Expecting"):
                parse_json(text)

    def test_parse_json_reads_text_nested_too_deep_as_not_json(self) -> None:
        deep = 200_000
        with pytest.raises(ValueError, match=r"^The text is nested too deep to read\.$") as caught:
            parse_json("[" * deep + "]" * deep)
        # Not chained to json's own error: its frames hold the text.
        assert caught.value.__context__ is None
        assert caught.value.__cause__ is None


@pytest.mark.parametrize(
    ("header", "seconds"),
    [
        (None, None),
        ("", None),
        ("0", None),
        ("-1", None),
        ("7", 7),
        (" 1.5 ", 1.5),
        ("0x10", 16),
        ("1_0", None),
        ("Infinity", None),
        ("Wed, 21 Oct 2015 07:28:00 GMT", None),
        ("1, 2", None),
    ],
)
def test_retry_after_is_read_as_number_reads_it(header: str | None, seconds: float | None) -> None:
    assert retry_after_of(header) == seconds


class TestNotGiven:
    def test_is_falsy_with_a_plain_repr_and_one_instance(self) -> None:
        assert bool(NOT_GIVEN) is False
        assert repr(NOT_GIVEN) == "NOT_GIVEN"
        assert isinstance(NOT_GIVEN, NotGiven)
        assert pickle.loads(pickle.dumps(NOT_GIVEN)) is NOT_GIVEN  # noqa: S301 - our own bytes


class TestSecret:
    def test_shows_only_when_revealed(self) -> None:
        secret = Secret("oc_key_abcdefghij")
        assert secret.reveal() == "oc_key_abcdefghij"
        assert repr(secret) == "[redacted]"
        assert "abcdefghij" not in str(secret)
        assert secret
        assert not Secret("")
        with pytest.raises(TypeError, match="cannot be pickled"):
            pickle.dumps(secret)
