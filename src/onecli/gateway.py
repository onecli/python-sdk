"""Typed bodies of the errors the OneCLI gateway returns on proxied agent traffic.

The management API's errors use the ``{"error": {"code", "message"}}`` envelope
instead and are raised as :class:`onecli.OneCLIApiError`.

Agent requests reach providers through the gateway, so these bodies arrive on
ordinary HTTP responses inside agent code. Most carry ``x-should-retry:
false``: an unchanged retry will not succeed, and the fix is the one the body
names (add the connection header, attach the credential, open the URL).
"""

from __future__ import annotations

from typing import Final, Literal, NotRequired, TypedDict, cast

__all__ = [
    "CONNECTIONS_HEADER",
    "CONNECTION_ID_HEADER",
    "GATEWAY_ERROR_CODES",
    "AccessRestrictedError",
    "AppNotConnectedError",
    "ApprovalStoreUnavailableError",
    "BadGatewayError",
    "BlockedByDefaultPolicyError",
    "BlockedByPolicyError",
    "CleartextRefusedError",
    "ConnectionHostMismatchError",
    "ConnectionNeedsReconnectError",
    "ConnectionNotFoundError",
    "CredentialNotFoundError",
    "CredentialUnavailableError",
    "DestinationLookupTimeoutError",
    "DestinationNotAllowedError",
    "GatewayConnectionChoice",
    "GatewayError",
    "GatewayRestartingError",
    "GithubOrgAccessRequiredError",
    "InvalidProxyTargetError",
    "ManualApprovalDeniedError",
    "MethodOverrideRefusedError",
    "MultipleConnectionsError",
    "MultipleProvidersError",
    "ProxyNotServedError",
    "RateLimitedError",
    "ResolutionFailedError",
    "ThrottledError",
    "UnauthenticatedError",
    "UpstreamTimeoutError",
    "UpstreamUnreachableError",
    "UseTlsError",
    "parse_gateway_error",
]


class GatewayConnectionChoice(TypedDict):
    """One connectable account, as listed in disambiguation answers and ``x-onecli-connections``."""

    id: str
    label: str | None
    provider: str
    display_name: str | None
    host: NotRequired[str]
    """The host the account's credential is bound to. Only for providers that bind one."""


CONNECTION_ID_HEADER: Final = "x-onecli-connection-id"
"""Request header naming which account a proxied request should use."""

CONNECTIONS_HEADER: Final = "x-onecli-connections"
"""Response header listing the available accounts on forwarded answers.

A JSON array of :class:`GatewayConnectionChoice`.
"""


class MultipleConnectionsError(TypedDict):
    """409: two or more accounts of the same app could serve the request.

    Send the same request again with :data:`CONNECTION_ID_HEADER` set to one
    of the listed ``connections[].id``.
    """

    error: Literal["multiple_connections"]
    message: str
    connections: list[GatewayConnectionChoice]
    header: str
    example: str


class MultipleProvidersError(TypedDict):
    """409: accounts of different apps both match the request. Retry as for multiple_connections."""

    error: Literal["multiple_providers"]
    message: str
    connections: list[GatewayConnectionChoice]
    header: str
    example: str


class ConnectionNotFoundError(TypedDict):
    """404: the id sent in :data:`CONNECTION_ID_HEADER` names no available connection.

    It is stale or removed. Pick again from ``connections``.
    """

    error: Literal["connection_not_found"]
    message: str
    connections: list[GatewayConnectionChoice]
    header: str


class ConnectionHostMismatchError(TypedDict):
    """421: the request went to a host none of the agent's accounts is bound to.

    Send it to the bound host instead.
    """

    error: Literal["connection_host_mismatch"]
    message: str
    requested_host: str
    provider: str
    connections: list[GatewayConnectionChoice]
    header: str


class ConnectionNeedsReconnectError(TypedDict):
    """401: the provider rejected the connection's saved login. ``connect_url`` reconnects it."""

    error: Literal["connection_needs_reconnect"]
    message: str
    provider: str
    connection_id: str
    connect_url: str


class AccessRestrictedError(TypedDict):
    """401/403 (the upstream status is kept): the agent cannot use the credential for this host.

    ``manage_url`` opens the page that turns it on for the agent.
    ``connect_url`` is set for apps, to connect another account.
    """

    error: Literal["access_restricted"]
    message: str
    provider: str
    manage_url: str
    connect_url: NotRequired[str]


class CredentialUnavailableError(TypedDict):
    """401/403 (the upstream status is kept): the stored value could not be read.

    The request went out without it. ``manage_url`` is where the value is entered again.
    """

    error: Literal["credential_unavailable"]
    message: str
    provider: str
    manage_url: str


class CredentialNotFoundError(TypedDict):
    """401/403 (the upstream status is kept): no credential exists for the host.

    ``secret_url`` is a ready-made create link.
    """

    error: Literal["credential_not_found"]
    message: str
    hostname: str
    path: str
    secret_url: str


class AppNotConnectedError(TypedDict):
    """401/403 (the upstream status is kept): no app is connected for this host.

    ``provider`` is set for a known app, ``hostname`` for an unknown one.
    """

    error: Literal["app_not_connected"]
    message: str
    provider: NotRequired[str]
    hostname: NotRequired[str]
    connect_url: str


class GithubOrgAccessRequiredError(TypedDict):
    """403: a GitHub organization refused the connection's token."""

    error: Literal["github_org_access_required"]
    message: str
    provider: str
    org: str
    reason: Literal["approval_required", "sso_required"]
    connect_url: str


class CleartextRefusedError(TypedDict):
    """403: the gateway does not send a credential over plain HTTP."""

    error: Literal["cleartext_refused"]
    message: str
    host: str
    https_url: str


class BlockedByPolicyError(TypedDict):
    """403: a policy rule blocked the request."""

    error: Literal["blocked_by_policy"]
    message: str
    rule_name: str
    method: str
    path: str
    dashboard_url: str


class BlockedByDefaultPolicyError(TypedDict):
    """403: nothing allowed the request under a deny-by-default posture."""

    error: Literal["blocked_by_default_policy"]
    message: str
    method: str
    host: str
    path: str
    dashboard_url: str


class MethodOverrideRefusedError(TypedDict):
    """403: the request asks the service to run it as another method.

    A method override header or parameter. Send the real method instead.
    """

    error: Literal["method_override_refused"]
    message: str
    method: str
    path: str
    override: str


class RateLimitedError(TypedDict):
    """429: a policy rule's rate limit was reached. Retry-After says when to retry."""

    error: Literal["rate_limited"]
    message: str
    limit: int
    window: str


class ManualApprovalDeniedError(TypedDict):
    """403: a person declined the request, or its approval expired."""

    error: Literal["manual_approval_denied"]
    message: str
    reason: Literal["declined", "expired"]
    approval_id: str


class GatewayRestartingError(TypedDict):
    """503: the gateway restarted while the request waited for approval."""

    error: Literal["gateway_restarting"]
    message: str
    approval_id: str


class ApprovalStoreUnavailableError(TypedDict):
    """502: the approval service could not be reached. Do not retry on your own."""

    error: Literal["approval_store_unavailable"]
    message: str
    approval_id: NotRequired[str]


class DestinationNotAllowedError(TypedDict):
    """403: the destination resolves to a private, loopback or link-local address."""

    error: Literal["destination_not_allowed"]
    message: str
    host: str


class DestinationLookupTimeoutError(TypedDict):
    """504: the destination could not be looked up in time. Safe to send again."""

    error: Literal["destination_lookup_timeout"]
    message: str
    host: str


class UpstreamUnreachableError(TypedDict):
    """502: the destination could not be reached (DNS, connection or TLS)."""

    error: Literal["upstream_unreachable"]
    message: str
    host: str


class UpstreamTimeoutError(TypedDict):
    """504: the destination took too long to answer. It may have run the request."""

    error: Literal["upstream_timeout"]
    message: str


class ResolutionFailedError(TypedDict):
    """502: the gateway could not work out the rules for this request."""

    error: Literal["resolution_failed"]
    message: str


class BadGatewayError(TypedDict):
    """502: an error inside the gateway."""

    error: Literal["bad_gateway"]
    message: str


class InvalidProxyTargetError(TypedDict):
    """400: the proxy target is not a plain host[:port]."""

    error: Literal["invalid_proxy_target"]
    message: str


class ProxyNotServedError(TypedDict):
    """400: this gateway port does not serve proxy requests."""

    error: Literal["proxy_not_served"]
    message: str


class UseTlsError(TypedDict):
    """401/407: the agent credential was sent in plain text to a gateway that takes TLS only.

    Use the https proxy URL.
    """

    error: Literal["use_tls"]
    message: str


class UnauthenticatedError(TypedDict):
    """401: no agent credential, or one that did not check out."""

    error: Literal["unauthenticated"]
    message: str


class ThrottledError(TypedDict):
    """429: too many refused credentials from this address. Retry-After says when."""

    error: Literal["throttled"]
    message: str


GatewayError = (
    MultipleConnectionsError
    | MultipleProvidersError
    | ConnectionNotFoundError
    | ConnectionHostMismatchError
    | ConnectionNeedsReconnectError
    | AccessRestrictedError
    | CredentialUnavailableError
    | CredentialNotFoundError
    | AppNotConnectedError
    | GithubOrgAccessRequiredError
    | CleartextRefusedError
    | BlockedByPolicyError
    | BlockedByDefaultPolicyError
    | MethodOverrideRefusedError
    | RateLimitedError
    | ManualApprovalDeniedError
    | GatewayRestartingError
    | ApprovalStoreUnavailableError
    | DestinationNotAllowedError
    | DestinationLookupTimeoutError
    | UpstreamUnreachableError
    | UpstreamTimeoutError
    | ResolutionFailedError
    | BadGatewayError
    | InvalidProxyTargetError
    | ProxyNotServedError
    | UseTlsError
    | UnauthenticatedError
    | ThrottledError
)
"""Any error body the gateway writes. Narrow it on ``error``."""

GATEWAY_ERROR_CODES: Final = frozenset(
    {
        "multiple_connections",
        "multiple_providers",
        "connection_not_found",
        "connection_host_mismatch",
        "connection_needs_reconnect",
        "access_restricted",
        "credential_unavailable",
        "credential_not_found",
        "app_not_connected",
        "github_org_access_required",
        "cleartext_refused",
        "blocked_by_policy",
        "blocked_by_default_policy",
        "method_override_refused",
        "rate_limited",
        "manual_approval_denied",
        "gateway_restarting",
        "approval_store_unavailable",
        "destination_not_allowed",
        "destination_lookup_timeout",
        "upstream_unreachable",
        "upstream_timeout",
        "resolution_failed",
        "bad_gateway",
        "invalid_proxy_target",
        "proxy_not_served",
        "use_tls",
        "unauthenticated",
        "throttled",
    }
)
"""Every ``error`` code of :data:`GatewayError`. A test keeps the two the same."""


def parse_gateway_error(body: object) -> GatewayError | None:
    """Narrow an already-parsed answer body to a typed gateway error.

    None when the body is not one: an ordinary provider error, a management
    API envelope, or not an object. A gateway body always has a string
    ``message``, so a provider body that only shares a code name, like
    ``{"error": "rate_limited"}``, is not taken for one.

    ```python
    response = httpx.get("https://gmail.googleapis.com/gmail/v1/users/me")
    if response.is_error:
        error = parse_gateway_error(response.json())
        if error is not None and error["error"] == "multiple_connections":
            # Send again with {CONNECTION_ID_HEADER: error["connections"][0]["id"]}.
            ...
    ```
    """
    if not isinstance(body, dict):
        return None
    fields = cast("dict[str, object]", body)
    code = fields.get("error")
    if not isinstance(code, str) or not isinstance(fields.get("message"), str):
        return None
    if code not in GATEWAY_ERROR_CODES:
        return None
    return cast("GatewayError", body)
