"""The gateway's own error bodies. The port of node-sdk's test/gateway/types.test.ts.

parse_gateway_error narrows a parsed proxied-response body. The negative arms
matter as much as the positive ones: a management-API envelope and an
ordinary provider error must not be mistaken for a gateway error.
"""

from __future__ import annotations

import os
import re
import typing
from pathlib import Path

import pytest

from onecli.gateway import (
    GATEWAY_ERROR_CODES,
    SERVICE_ID_HEADER,
    SERVICES_HEADER,
    GatewayError,
    PermissionNeverError,
    PermissionNotSetError,
    parse_gateway_error,
)

CHOICE = {"id": "svc_1", "label": "Work", "provider": "gmail", "display_name": "Gmail"}
# Bodies with the fields the gateway's response.rs writes (dashboard
# https://app.onecli.sh, vault vlt_1, session ses_1).
DASH = "https://app.onecli.sh"


class TestParseGatewayError:
    def test_narrows_multiple_services_and_keeps_the_retry_fields(self) -> None:
        body = {
            "error": "multiple_services",
            "message": "Multiple Google Mail accounts are connected.",
            "services": [CHOICE],
            "header": "x-onecli-service-id",
            "example": "x-onecli-service-id: svc_1",
        }
        parsed = parse_gateway_error(body)
        assert parsed is not None
        assert parsed["error"] == "multiple_services"
        if parsed["error"] == "multiple_services":
            assert parsed["services"][0]["id"] == "svc_1"
            assert parsed["header"] == SERVICE_ID_HEADER

    def test_the_old_codes_are_no_longer_gateway_errors(self) -> None:
        for code in (
            "multiple_connections",
            "multiple_providers",
            "connection_not_found",
            "connection_host_mismatch",
            "connection_needs_reconnect",
            "access_restricted",
            "credential_not_found",
            "app_not_connected",
        ):
            assert parse_gateway_error({"error": code, "message": "x"}) is None

    def test_narrows_service_not_found_with_no_example_field(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "service_not_found",
                "message": "Service 'svc_9' is not in this agent session, or has been removed.",
                "services": [CHOICE],
                "header": "x-onecli-service-id",
            }
        )
        assert parsed is not None
        assert parsed["error"] == "service_not_found"

    def test_narrows_not_in_session_with_the_service_and_the_line_to_run(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "not_in_session",
                "message": "The vault has a Gmail service, but this agent session "
                "does not include it.",
                "provider": "gmail",
                "service_id": "svc_1",
                "url": f"{DASH}/v/vlt_1?session=ses_1",
            }
        )
        assert parsed is not None
        assert parsed["error"] == "not_in_session"
        if parsed["error"] == "not_in_session":
            assert parsed["service_id"] == "svc_1"
            assert parsed["url"].endswith("?session=ses_1")

    def test_narrows_permission_not_set_with_the_page_where_it_is_set(self) -> None:
        manage = f"{DASH}/v/vlt_1?service=svc_1"
        parsed = parse_gateway_error(
            {
                "error": "permission_not_set",
                "message": "Gmail is in this agent session, but what agents may do with it "
                f"is not set. Ask your person to set it: {manage}",
                "provider": "gmail",
                "service_id": "svc_1",
                "url": manage,
            }
        )
        assert parsed is not None
        assert parsed["error"] == "permission_not_set"
        if parsed["error"] == "permission_not_set":
            assert (parsed["service_id"], parsed["url"]) == ("svc_1", manage)

    def test_narrows_permission_never_which_is_not_a_block(self) -> None:
        manage = f"{DASH}/v/vlt_1?service=svc_1"
        body = {
            "error": "permission_never",
            "message": "Gmail is in this agent session, but this vault is set to never "
            "give it to agents, so the call went out without it. Only your person can "
            f"change that: {manage}",
            "provider": "gmail",
            "service_id": "svc_1",
            "url": manage,
        }
        parsed = parse_gateway_error(body)
        assert parsed is not None
        assert parsed["error"] == "permission_never"
        if parsed["error"] == "permission_never":
            assert (parsed["service_id"], parsed["url"]) == ("svc_1", manage)
        assert dict(parsed) == body

    def test_the_two_withheld_codes_have_the_same_five_fields(self) -> None:
        fields = {"error", "message", "provider", "service_id", "url"}
        assert set(typing.get_type_hints(PermissionNotSetError)) == fields
        assert set(typing.get_type_hints(PermissionNeverError)) == fields

    def test_narrows_both_policy_blocks(self) -> None:
        named = parse_gateway_error(
            {
                "error": "blocked_by_policy",
                "message": "Blocked by rule.",
                "rule_name": "No deletes",
                "method": "DELETE",
                "path": "/gmail/v1/users/me/messages/abc",
                "url": "https://app.onecli.sh/v/vlt_1?session=ses_1",
            }
        )
        assert named is not None
        assert named["error"] == "blocked_by_policy"
        unnamed = parse_gateway_error(
            {
                "error": "blocked_by_default_policy",
                "message": "Nothing allows this request.",
                "method": "POST",
                "host": "api.stripe.com",
                "path": "/v1/charges",
                "url": "https://app.onecli.sh/v/vlt_1?session=ses_1",
            }
        )
        assert unnamed is not None
        assert unnamed["error"] == "blocked_by_default_policy"

    def test_narrows_no_service_for_an_app_and_for_any_other_host(self) -> None:
        app = parse_gateway_error(
            {
                "error": "no_service",
                "message": "Gmail is not in this agent session's vault.",
                "provider": "gmail",
                "hostname": "gmail.googleapis.com",
                "url": f"{DASH}/v/vlt_1?add=gmail",
            }
        )
        host = parse_gateway_error(
            {
                "error": "no_service",
                "message": "Nothing in this agent session's vault serves api.stripe.com.",
                "hostname": "api.stripe.com",
                "path": "/v1/charges",
                "url": f"{DASH}/v/vlt_1?add=api%2Estripe%2Ecom",
            }
        )
        assert app is not None
        assert host is not None
        assert app["error"] == "no_service"
        if app["error"] == "no_service" and host["error"] == "no_service":
            assert app.get("url") == f"{DASH}/v/vlt_1?add=gmail"
            assert "provider" not in host

    def test_rejects_the_management_api_error_envelope(self) -> None:
        envelope = {"error": {"message": "Agent not found", "type": "invalid_request_error"}}
        assert parse_gateway_error(envelope) is None

    @pytest.mark.parametrize(
        "body",
        [
            {"error": "invalid_grant"},
            # A provider body that shares a code name but has no message string.
            {"error": "rate_limited"},
            {"error": "rate_limited", "message": 7},
            {"error": "toString", "message": "x"},
            {"error": "__class__", "message": "x"},
            {"message": "rate limited"},
            "upstream text body",
            None,
            42,
            [{"error": "rate_limited", "message": "x"}],
        ],
    )
    def test_rejects_ordinary_provider_errors_and_non_objects(self, body: object) -> None:
        assert parse_gateway_error(body) is None

    def test_returns_the_gateways_own_error_out_of_a_providers_format(self) -> None:
        own = {
            "error": "approval_pending",
            "message": f"A person must approve this call. {DASH}/approve/v1/s1",
            "approval_id": "ap-1",
            "url": f"{DASH}/approve/v1/s1",
            "expires_at": "2026-01-01T00:15:00Z",
        }
        google = {"error": {"code": 403, "message": own["message"]}, "onecli": own}
        assert parse_gateway_error(google) is own
        # Slack's own ``error`` is a code of the gateway's, with no message beside it.
        assert parse_gateway_error({"ok": False, "error": own["error"], "onecli": own}) is own

    @pytest.mark.parametrize(
        "body",
        [
            {"onecli": None, "error": "bad_gateway", "message": "x"},
            {"onecli": "bad_gateway"},
            {"onecli": {"error": "nope", "message": "x"}},
        ],
    )
    def test_rejects_a_providers_own_onecli_field(self, body: object) -> None:
        assert parse_gateway_error(body) is None

    def test_exports_the_two_protocol_header_names(self) -> None:
        assert SERVICE_ID_HEADER == "x-onecli-service-id"
        assert SERVICES_HEADER == "x-onecli-services"

    def test_returns_the_body_itself(self) -> None:
        body = {"error": "bad_gateway", "message": "OneCLI gateway internal error.", "extra": 1}
        assert parse_gateway_error(body) is body


REST: list[dict[str, object]] = [
    {
        "error": "service_host_mismatch",
        "message": "Your Salesforce service is bound to acme.my.salesforce.com, "
        "but this request went to login.salesforce.com.",
        "requested_host": "login.salesforce.com",
        "provider": "salesforce",
        "services": [{**CHOICE, "host": "acme.my.salesforce.com"}],
        "header": "x-onecli-service-id",
    },
    {
        "error": "service_needs_reconnect",
        "message": "The Gmail service (Work) has expired and must be reconnected.",
        "provider": "gmail",
        "service_id": "svc_1",
        "url": f"{DASH}/v/vlt_1?reconnect=svc_1",
    },
    {
        "error": "github_org_access_required",
        "message": "The GitHub organization acme has not approved OneCLI yet.",
        "provider": "github",
        "org": "acme",
        "reason": "approval_required",
        "url": f"{DASH}/v/vlt_1?add=github&org_access=acme",
    },
    {
        "error": "cleartext_refused",
        "message": "OneCLI does not send credentials over plain HTTP.",
        "host": "api.example.com",
        "https_url": "https://api.example.com/v1/items",
    },
    {
        "error": "method_override_refused",
        "message": "OneCLI refused POST /v1/items.",
        "method": "POST",
        "path": "/v1/items",
        "override": "DELETE",
    },
    {
        "error": "unclear_path_refused",
        "message": "OneCLI refused GET /v1/x%2F..%2Fitems.",
        "method": "GET",
        "path": "/v1/x%2F..%2Fitems",
    },
    {
        "error": "rate_limited",
        "message": "This request was rate-limited by an OneCLI policy rule.",
        "limit": 10,
        "window": "minute",
    },
    {
        "error": "manual_approval_denied",
        "message": "The reviewer declined this approval request.",
        "reason": "declined",
        "approval_id": "apr_1",
    },
    {
        "error": "approval_pending",
        "message": "This request waits for your person's approval. Nothing was sent yet.",
        "approval_id": "apr_1",
        "url": "https://app.onecli.sh/v/v1?session=s1",
        "expires_at": "2026-12-22T10:15:00Z",
    },
    {
        "error": "approval_answer_too_large",
        "message": "This request was approved and sent, and the answer was too large.",
        "approval_id": "apr_1",
        "status": 200,
    },
    {
        "error": "too_many_pending_approvals",
        "message": "This agent session has 50 requests waiting for approval. "
        "This one was not kept.",
        "url": "https://app.onecli.sh/v/v1?session=s1",
    },
    {
        "error": "approval_result_unknown",
        "message": "This request was approved and sent, and no answer came back. It may have run.",
        "approval_id": "apr_1",
    },
    {
        "error": "approval_cancelled",
        "message": "This request was cancelled before a person answered. Nothing was sent.",
        "approval_id": "apr_1",
    },
    {
        "error": "gateway_restarting",
        "message": "OneCLI gateway is restarting.",
        "approval_id": "apr_1",
    },
    {
        "error": "approval_store_unavailable",
        "message": "OneCLI manual approval service is temporarily unavailable.",
    },
    {
        "error": "destination_not_allowed",
        "message": "OneCLI gateway refused to connect to 10.0.0.1.",
        "host": "10.0.0.1",
    },
    {
        "error": "destination_lookup_timeout",
        "message": "OneCLI gateway could not look up api.example.com in time.",
        "host": "api.example.com",
    },
    {
        "error": "upstream_unreachable",
        "message": "Could not reach api.example.com.",
        "host": "api.example.com",
    },
    {
        "error": "upstream_timeout",
        "message": "OneCLI gateway timed out waiting for upstream response headers.",
    },
    {
        "error": "resolution_failed",
        "message": "OneCLI gateway failed to resolve rules for this request.",
    },
    {"error": "bad_gateway", "message": "OneCLI gateway internal error."},
    {
        "error": "commit_trailer_failed",
        "message": "OneCLI could not read this commit's body to add the agent's trailer, "
        "so the request was not sent. Bodies over 10 MB are not supported.",
    },
    {"error": "invalid_proxy_target", "message": "The proxy target must be a plain host[:port]."},
    {
        "error": "proxy_not_served",
        "message": "This port serves the gateway's own routes, not proxy requests.",
    },
    {
        "error": "use_tls",
        "message": "This gateway takes agent session tokens over TLS only. "
        "Use the https:// proxy URL.",
    },
    {
        "error": "unauthenticated",
        "message": "Send the agent session's token as Authorization: Bearer oc_agent_...",
    },
    {"error": "throttled", "message": "Too many refused proxy credentials from this address."},
    {
        "error": "approval_no_longer_valid",
        "message": (
            "This request was approved, but while it waited the agent session "
            "lost the service it uses."
        ),
        "approval_id": "apr_1",
    },
    {
        "error": "session_over",
        "message": "This agent session has ended or run out. Nothing was sent.",
    },
    {
        "error": "session_paused",
        "message": "This agent session is paused: the person who started it cannot use its "
        "vault now. Nothing was sent. It works again when they can. Tell your person.",
    },
    {
        "error": "credits_exhausted",
        "message": "This organization has used its 5,000 credits for this month, so OneCLI sent "
        "nothing. Credits refill on 2027-01-01. Tell your person: they can upgrade at "
        f"{DASH}/org/org_1/billing",
        "limit": 5000,
        "refills_on": "2027-01-01",
        "upgrade_url": f"{DASH}/org/org_1/billing",
    },
    # The two below come with words only from a gateway built without the hosted part.
    {"error": "app_unavailable", "message": 'The "github" app is not available to this vault.'},
    {
        "error": "resource_access_denied",
        "message": "This request is outside the agent session's scope.",
    },
]


class TestTheRestOfTheGatewaysCodes:
    def test_narrows_credential_unavailable(self) -> None:
        manage = f"{DASH}/v/vlt_1?service=svc_1"
        parsed = parse_gateway_error(
            {
                "error": "credential_unavailable",
                "message": "This agent has a api.example.com key in OneCLI, but its stored "
                "value could not be read, so the request was sent without it. "
                f"Ask the user to re-enter the key: {manage}",
                "provider": "api.example.com",
                "service_id": "svc_1",
                "url": manage,
            }
        )
        assert parsed is not None
        assert parsed["error"] == "credential_unavailable"
        if parsed["error"] == "credential_unavailable":
            assert parsed["url"] == manage
            assert parsed["service_id"] == "svc_1"
            assert parsed["provider"] == "api.example.com"

    @pytest.mark.parametrize("body", REST, ids=[str(body["error"]) for body in REST])
    def test_narrows(self, body: dict[str, object]) -> None:
        parsed = parse_gateway_error(body)
        assert parsed is not None
        assert parsed["error"] == body["error"]

    def test_narrows_manual_approval_denied_to_its_reason(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "manual_approval_denied",
                "message": "This approval request expired without approval.",
                "reason": "expired",
                "approval_id": "apr_2",
            }
        )
        assert parsed is not None
        assert parsed["error"] == "manual_approval_denied"
        if parsed["error"] == "manual_approval_denied":
            assert parsed["reason"] == "expired"
            assert parsed["approval_id"] == "apr_2"
            assert "url" not in parsed

    def test_narrows_manual_approval_denied_to_the_link_of_a_request_that_waited(self) -> None:
        link = "https://app.onecli.sh/v/v1?session=s1"
        parsed = parse_gateway_error(
            {
                "error": "manual_approval_denied",
                "message": "Nobody answered this request in time. Nothing was sent.",
                "reason": "expired",
                "approval_id": "apr_5",
                "url": link,
            }
        )
        assert parsed is not None
        assert parsed["error"] == "manual_approval_denied"
        if parsed["error"] == "manual_approval_denied":
            assert parsed["reason"] == "expired"
            assert parsed["approval_id"] == "apr_5"
            assert parsed.get("url") == link

    def test_narrows_approval_pending_to_the_id_the_link_and_the_end_of_the_wait(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "approval_pending",
                "message": "This request waits for your person's approval. Nothing was sent yet.",
                "approval_id": "apr_3",
                "url": "https://app.onecli.sh/v/v1?session=s1",
                "expires_at": "2026-12-22T10:15:00Z",
            }
        )
        assert parsed is not None
        assert parsed["error"] == "approval_pending"
        if parsed["error"] == "approval_pending":
            assert parsed["approval_id"] == "apr_3"
            assert parsed["url"] == "https://app.onecli.sh/v/v1?session=s1"
            assert parsed["expires_at"] == "2026-12-22T10:15:00Z"

    def test_narrows_approval_answer_too_large_to_the_services_own_status(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "approval_answer_too_large",
                "message": "This request was approved and sent, and the answer was too large.",
                "approval_id": "apr_4",
                "status": 200,
            }
        )
        assert parsed is not None
        assert parsed["error"] == "approval_answer_too_large"
        if parsed["error"] == "approval_answer_too_large":
            assert parsed["approval_id"] == "apr_4"
            assert parsed["status"] == 200

    def test_narrows_too_many_pending_approvals_to_the_link_for_a_person(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "too_many_pending_approvals",
                "message": "This agent session has 50 requests waiting for approval. "
                "This one was not kept.",
                "url": "https://app.onecli.sh/v/v1?session=s1",
            }
        )
        assert parsed is not None
        assert parsed["error"] == "too_many_pending_approvals"
        if parsed["error"] == "too_many_pending_approvals":
            assert parsed["url"] == "https://app.onecli.sh/v/v1?session=s1"

    def test_narrows_approval_result_unknown_to_the_id_of_the_call(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "approval_result_unknown",
                "message": "This request was approved and sent, and no answer came back. "
                "It may have run.",
                "approval_id": "apr_5",
            }
        )
        assert parsed is not None
        assert parsed["error"] == "approval_result_unknown"
        if parsed["error"] == "approval_result_unknown":
            assert parsed["approval_id"] == "apr_5"

    def test_narrows_approval_cancelled_to_the_id_of_the_call(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "approval_cancelled",
                "message": "This request was cancelled before a person answered. Nothing was sent.",
                "approval_id": "apr_6",
            }
        )
        assert parsed is not None
        assert parsed["error"] == "approval_cancelled"
        if parsed["error"] == "approval_cancelled":
            assert parsed["approval_id"] == "apr_6"


GATEWAY_SRC = os.environ.get("ONECLI_GATEWAY_SRC", "")
# Codes only the hosted gateway answers: its source is not in a public checkout.
HOSTED_ONLY = ["credits_exhausted"]


@pytest.mark.skipif(not GATEWAY_SRC, reason="set ONECLI_GATEWAY_SRC to the proxy crate's src")
def test_the_codes_are_the_ones_the_gateways_source_answers() -> None:
    # The gateway lives in another repository, so this runs only when
    # ONECLI_GATEWAY_SRC names apps/gateway/crates/proxy/src. As node-sdk's.
    folder = Path(GATEWAY_SRC)
    written = re.findall(r'"error": "([a-z_]+)"', (folder / "response.rs").read_text("utf-8"))
    named = [
        code
        for file in folder.glob("*.rs")
        for code in re.findall(
            r'pub const ERROR_[A-Z_]*: &str = "([a-z_]+)"', file.read_text("utf-8")
        )
    ]
    # The refusals every build can answer. A missing file fails: it does not skip.
    hooks = folder / ".." / ".." / "context" / "src" / "hooks.rs"
    refused = re.findall(r'forbidden\(\s*"([a-z_]+)"', hooks.read_text("utf-8"))
    assert sorted(refused) == ["app_unavailable", "resource_access_denied"]
    # The hosted part's own answers, when this checkout has it.
    hosted = folder / "../../../private/crates/gateway-private/src/response.rs"
    expected = set(GATEWAY_ERROR_CODES)
    if hosted.is_file():
        written += re.findall(r'"error": "([a-z_]+)"', hosted.read_text("utf-8"))
    else:
        expected -= set(HOSTED_ONLY)
    assert sorted({*written, *named, *refused}) == sorted(expected)


def test_every_hosted_only_code_is_a_code_of_the_sdk() -> None:
    assert [code for code in HOSTED_ONLY if code not in GATEWAY_ERROR_CODES] == []


def test_narrows_the_three_refusals_of_an_organization() -> None:
    spent = parse_gateway_error(REST[-3])
    assert spent is not None
    assert spent["error"] == "credits_exhausted"
    if spent["error"] == "credits_exhausted":
        assert (spent["limit"], spent["refills_on"]) == (5000, "2027-01-01")
        assert spent["upgrade_url"] == f"{DASH}/org/org_1/billing"
    app = parse_gateway_error(
        {
            "error": "app_unavailable",
            "message": "blocked",
            "provider": "github",
            "method": "GET",
            "host": "api.github.com",
            "path": "/user",
        }
    )
    assert app is not None
    assert app["error"] == "app_unavailable"
    if app["error"] == "app_unavailable":
        assert (app.get("provider"), app.get("method")) == ("github", "GET")
        assert (app.get("host"), app.get("path")) == ("api.github.com", "/user")
    outside = parse_gateway_error(
        {
            "error": "resource_access_denied",
            "message": "outside",
            "allowed": ["/Reports"],
            "detail": "path outside the allowed folders",
        }
    )
    assert outside is not None
    assert outside["error"] == "resource_access_denied"
    if outside["error"] == "resource_access_denied":
        assert outside.get("allowed") == ["/Reports"]
        assert outside.get("detail") == "path outside the allowed folders"
    # The words-only form of the last two, from a gateway without the hosted part.
    bare = parse_gateway_error(REST[-1])
    assert bare is not None
    assert "allowed" not in bare


def test_every_code_is_one_body_type_and_every_body_type_one_code() -> None:
    codes: list[str] = []
    for member in typing.get_args(GatewayError):
        (code,) = typing.get_args(typing.get_type_hints(member)["error"])
        codes.append(code)
    assert len(codes) == len(set(codes))
    assert set(codes) == GATEWAY_ERROR_CODES
    tested = {"multiple_services", "service_not_found", "not_in_session", "no_service"}
    tested |= {"permission_not_set", "permission_never"}
    tested |= {"blocked_by_policy", "blocked_by_default_policy", "credential_unavailable"}
    tested |= {str(body["error"]) for body in REST}
    assert tested == GATEWAY_ERROR_CODES
