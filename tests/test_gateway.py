"""The gateway's own error bodies. The port of node-sdk's test/gateway/types.test.ts.

parse_gateway_error narrows a parsed proxied-response body. The negative arms
matter as much as the positive ones: a management-API envelope and an
ordinary provider error must not be mistaken for a gateway error.
"""

from __future__ import annotations

import typing

import pytest

from onecli.gateway import (
    CONNECTION_ID_HEADER,
    CONNECTIONS_HEADER,
    GATEWAY_ERROR_CODES,
    GatewayError,
    parse_gateway_error,
)

CHOICE = {"id": "conn_1", "label": "Work", "provider": "gmail", "display_name": "Gmail"}
# Bodies with the fields the gateway's response.rs writes (dashboard
# https://app.onecli.sh, workspace ws1, agent ag-1).
DASH = "https://app.onecli.sh"


class TestParseGatewayError:
    def test_narrows_multiple_connections_and_keeps_the_retry_fields(self) -> None:
        body = {
            "error": "multiple_connections",
            "message": "Multiple Google Mail accounts are connected.",
            "connections": [CHOICE],
            "header": "x-onecli-connection-id",
            "example": "x-onecli-connection-id: conn_1",
        }
        parsed = parse_gateway_error(body)
        assert parsed is not None
        assert parsed["error"] == "multiple_connections"
        if parsed["error"] == "multiple_connections":
            assert parsed["connections"][0]["id"] == "conn_1"
            assert parsed["header"] == CONNECTION_ID_HEADER

    def test_narrows_multiple_providers_the_same_way(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "multiple_providers",
                "message": "Accounts from more than one app match this request.",
                "connections": [CHOICE],
                "header": "x-onecli-connection-id",
                "example": "x-onecli-connection-id: conn_1",
            }
        )
        assert parsed is not None
        assert parsed["error"] == "multiple_providers"

    def test_narrows_connection_not_found_with_no_example_field(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "connection_not_found",
                "message": "No available connection matches that id.",
                "connections": [CHOICE],
                "header": "x-onecli-connection-id",
            }
        )
        assert parsed is not None
        assert parsed["error"] == "connection_not_found"

    def test_narrows_access_restricted_with_its_manage_url(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "access_restricted",
                "message": "This agent has no grant for the Gmail connection.",
                "provider": "gmail",
                "manage_url": "https://app.onecli.sh/connections/apps/gmail",
            }
        )
        assert parsed is not None
        assert parsed["error"] == "access_restricted"
        if parsed["error"] == "access_restricted":
            assert "/connections/apps/gmail" in parsed["manage_url"]

    def test_narrows_both_policy_blocks(self) -> None:
        named = parse_gateway_error(
            {
                "error": "blocked_by_policy",
                "message": "Blocked by rule.",
                "rule_name": "No deletes",
                "method": "DELETE",
                "path": "/gmail/v1/users/me/messages/abc",
                "dashboard_url": "https://app.onecli.sh/agents",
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
                "dashboard_url": "https://app.onecli.sh/agents",
            }
        )
        assert unnamed is not None
        assert unnamed["error"] == "blocked_by_default_policy"

    def test_narrows_credential_not_found(self) -> None:
        parsed = parse_gateway_error(
            {
                "error": "credential_not_found",
                "message": "No credential exists for this host.",
                "hostname": "api.stripe.com",
                "path": "/v1/charges",
                "secret_url": "https://app.onecli.sh/secrets/new?hostname=api.stripe.com",
            }
        )
        assert parsed is not None
        assert parsed["error"] == "credential_not_found"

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

    def test_exports_the_two_protocol_header_names(self) -> None:
        assert CONNECTION_ID_HEADER == "x-onecli-connection-id"
        assert CONNECTIONS_HEADER == "x-onecli-connections"

    def test_returns_the_body_itself(self) -> None:
        body = {"error": "bad_gateway", "message": "OneCLI gateway internal error.", "extra": 1}
        assert parse_gateway_error(body) is body


REST: list[dict[str, object]] = [
    {
        "error": "connection_host_mismatch",
        "message": "Your Salesforce connection is bound to acme.my.salesforce.com, "
        "but this request went to login.salesforce.com.",
        "requested_host": "login.salesforce.com",
        "provider": "salesforce",
        "connections": [{**CHOICE, "host": "acme.my.salesforce.com"}],
        "header": "x-onecli-connection-id",
    },
    {
        "error": "connection_needs_reconnect",
        "message": "The Gmail connection (Work) has expired and must be reconnected.",
        "provider": "gmail",
        "connection_id": "conn_1",
        "connect_url": f"{DASH}/w/ws1/connections/apps/gmail?reconnect=conn_1",
    },
    {
        "error": "app_not_connected",
        "message": "Gmail is not connected in OneCLI.",
        "provider": "gmail",
        "connect_url": f"{DASH}/w/ws1/connections?connect=gmail",
    },
    {
        "error": "app_not_connected",
        "message": "No app is connected for this API on api.example.com.",
        "hostname": "api.example.com",
        "connect_url": f"{DASH}/w/ws1/connections?request=api%2Eexample%2Ecom",
    },
    {
        "error": "github_org_access_required",
        "message": "The GitHub organization acme has not approved OneCLI yet.",
        "provider": "github",
        "org": "acme",
        "reason": "approval_required",
        "connect_url": f"{DASH}/w/ws1/connections/apps/github",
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
    {"error": "invalid_proxy_target", "message": "The proxy target must be a plain host[:port]."},
    {
        "error": "proxy_not_served",
        "message": "This port serves the gateway's own routes, not proxy requests.",
    },
    {
        "error": "use_tls",
        "message": "This gateway takes agent credentials over TLS only. "
        "Use the https:// proxy URL.",
    },
    {
        "error": "unauthenticated",
        "message": "Send the agent credential as Authorization: Bearer oc_agent_...",
    },
    {"error": "throttled", "message": "Too many refused proxy credentials from this address."},
]


class TestTheRestOfTheGatewaysCodes:
    def test_narrows_credential_unavailable(self) -> None:
        manage = f"{DASH}/w/ws1/agents/ag-1/models"
        parsed = parse_gateway_error(
            {
                "error": "credential_unavailable",
                "message": "This agent has a api.example.com key in OneCLI, but its stored "
                "value could not be read, so the request was sent without it. "
                f"Ask the user to re-enter the key: {manage}",
                "provider": "api.example.com",
                "manage_url": manage,
            }
        )
        assert parsed is not None
        assert parsed["error"] == "credential_unavailable"
        if parsed["error"] == "credential_unavailable":
            assert parsed["manage_url"] == manage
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


def test_every_code_is_one_body_type_and_every_body_type_one_code() -> None:
    codes: list[str] = []
    for member in typing.get_args(GatewayError):
        (code,) = typing.get_args(typing.get_type_hints(member)["error"])
        codes.append(code)
    assert len(codes) == len(set(codes))
    assert set(codes) == GATEWAY_ERROR_CODES
    tested = {"multiple_connections", "multiple_providers", "connection_not_found"}
    tested |= {"access_restricted", "blocked_by_policy", "blocked_by_default_policy"}
    tested |= {"credential_not_found", "credential_unavailable"}
    tested |= {str(body["error"]) for body in REST}
    assert tested == GATEWAY_ERROR_CODES
