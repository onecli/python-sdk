"""Typed bodies of the errors the OneCLI gateway returns on proxied agent traffic.

The management API's errors use the ``{"error": {"code", "message"}}`` envelope
instead and are raised as :class:`onecli.OneCLIApiError`.

Agent requests reach providers through the gateway, so these bodies arrive on
ordinary HTTP responses inside agent code. Most carry ``x-should-retry:
false``: an unchanged retry will not succeed, and the fix is the one the body
names (add the service header, ask for the service, open the URL).

Where a body says the request went out without a credential, that is the
proxy. A call by address (``<gateway>/r/<host>/<path>``) is not sent: it
answers 403 with the same fields.
"""

from __future__ import annotations

from typing import Final, Literal, NotRequired, TypedDict, cast

__all__ = [
    "GATEWAY_ERROR_CODES",
    "SERVICES_HEADER",
    "SERVICE_ID_HEADER",
    "AppUnavailableError",
    "ApprovalAnswerTooLargeError",
    "ApprovalCancelledError",
    "ApprovalNoLongerValidError",
    "ApprovalPendingError",
    "ApprovalResultUnknownError",
    "ApprovalStoreUnavailableError",
    "BadGatewayError",
    "BlockedByDefaultPolicyError",
    "BlockedByPolicyError",
    "CleartextRefusedError",
    "CommitTrailerFailedError",
    "CredentialUnavailableError",
    "CreditsExhaustedError",
    "DestinationLookupTimeoutError",
    "DestinationNotAllowedError",
    "GatewayError",
    "GatewayRestartingError",
    "GatewayServiceChoice",
    "GithubOrgAccessRequiredError",
    "InvalidProxyTargetError",
    "ManualApprovalDeniedError",
    "MethodOverrideRefusedError",
    "MultipleServicesError",
    "NoServiceError",
    "NotInSessionError",
    "PermissionNeverError",
    "PermissionNotSetError",
    "ProxyNotServedError",
    "RateLimitedError",
    "ResolutionFailedError",
    "ResourceAccessDeniedError",
    "ServiceHostMismatchError",
    "ServiceNeedsReconnectError",
    "ServiceNotFoundError",
    "SessionOverError",
    "SessionPausedError",
    "ThrottledError",
    "TooManyPendingApprovalsError",
    "UnauthenticatedError",
    "UnclearPathRefusedError",
    "UpstreamTimeoutError",
    "UpstreamUnreachableError",
    "UseTlsError",
    "parse_gateway_error",
]


class GatewayServiceChoice(TypedDict):
    """One service of the session, as listed in disambiguation answers and ``x-onecli-services``."""

    id: str
    label: str | None
    provider: str
    """The service's app."""
    display_name: str | None
    host: NotRequired[str]
    """The host the service's credential is bound to. Only for apps that bind one."""


SERVICE_ID_HEADER: Final = "x-onecli-service-id"
"""Request header naming which service a proxied request should use."""

SERVICES_HEADER: Final = "x-onecli-services"
"""Response header listing the session's services for the host, on forwarded answers.

A JSON array of :class:`GatewayServiceChoice`.
"""


class MultipleServicesError(TypedDict):
    """409: two or more of the session's services could serve the request.

    Several accounts of one app, or several apps on one path. Send the same
    request again with :data:`SERVICE_ID_HEADER` set to one of the listed
    ``services[].id``.
    """

    error: Literal["multiple_services"]
    message: str
    services: list[GatewayServiceChoice]
    header: str
    example: str


class ServiceNotFoundError(TypedDict):
    """404: the id sent in :data:`SERVICE_ID_HEADER` names no service of the session.

    It is stale or removed. Pick again from ``services``. An empty list means
    the session has no service for this host: send the request without the
    header.
    """

    error: Literal["service_not_found"]
    message: str
    services: list[GatewayServiceChoice]
    header: str


class ServiceHostMismatchError(TypedDict):
    """421: the request went to a host none of the session's services is bound to.

    Send it to the bound host instead.
    """

    error: Literal["service_host_mismatch"]
    message: str
    requested_host: str
    provider: str
    services: list[GatewayServiceChoice]
    header: str


class ServiceNeedsReconnectError(TypedDict):
    """401: the provider rejected the service's saved login. ``url`` reconnects it."""

    error: Literal["service_needs_reconnect"]
    message: str
    provider: str
    service_id: str
    url: str


class NotInSessionError(TypedDict):
    """401/403 (the upstream status is kept): the vault has a service for this host.

    The session does not include it. ``url`` opens the session's
    page, where a person can add it.
    """

    error: Literal["not_in_session"]
    message: str
    provider: str
    service_id: str
    url: str


class PermissionNotSetError(TypedDict):
    """401/403 (the upstream status is kept): the session has the service, with no permission set.

    The vault has not said what agents may do with it, so the request went
    out without it. Asking for the service again changes nothing:
    ``url`` opens the service's page, where a person sets it.
    """

    error: Literal["permission_not_set"]
    message: str
    provider: str
    service_id: str
    url: str


class PermissionNeverError(TypedDict):
    """401/403 (the upstream status is kept): the vault never gives this service to agents.

    The session has the service, but the vault is set to never give it to
    agents, so the request went out without it. It was not blocked. Only a
    person can change that, at ``url``.
    """

    error: Literal["permission_never"]
    message: str
    provider: str
    service_id: str
    url: str


class NoServiceError(TypedDict):
    """401/403 (the upstream status is kept): the vault has nothing for this host.

    A person can add it, at ``url``: where they connect a known app, or add a
    key for any other host. For a known app, ``provider`` is set. For any
    other host, ``path`` is.
    """

    error: Literal["no_service"]
    message: str
    hostname: str
    provider: NotRequired[str]
    path: NotRequired[str]
    url: NotRequired[str]


class CredentialUnavailableError(TypedDict):
    """401/403 (the upstream status is kept): the stored value could not be read.

    The request went out without it. ``url`` is where the value is entered again.
    """

    error: Literal["credential_unavailable"]
    message: str
    provider: str
    service_id: str
    url: str


class GithubOrgAccessRequiredError(TypedDict):
    """403: a GitHub organization refused the connection's token."""

    error: Literal["github_org_access_required"]
    message: str
    provider: str
    org: str
    reason: Literal["approval_required", "sso_required"]
    url: str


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
    url: str


class BlockedByDefaultPolicyError(TypedDict):
    """403: nothing allowed the request under a deny-by-default posture."""

    error: Literal["blocked_by_default_policy"]
    message: str
    method: str
    host: str
    path: str
    url: str


class MethodOverrideRefusedError(TypedDict):
    """403: the request asks the service to run it as another method.

    A method override header or parameter. Send the real method instead.
    """

    error: Literal["method_override_refused"]
    message: str
    method: str
    path: str
    override: str


class UnclearPathRefusedError(TypedDict):
    """403: the path hides a ``.`` or ``..``, so services read it as different addresses.

    It is next to an encoded slash, encoded twice, or before a ``;``. Nothing
    was sent. Send it again with the full path written out.
    """

    error: Literal["unclear_path_refused"]
    message: str
    method: str
    path: str


class RateLimitedError(TypedDict):
    """429: a policy rule's rate limit was reached. Retry-After says when to retry.

    The limit is counted for the vault, across its sessions, not for one session.
    """

    error: Literal["rate_limited"]
    message: str
    limit: int
    window: str


class ManualApprovalDeniedError(TypedDict):
    """403: a person declined the request, or its approval expired.

    ``url`` is set on one answer only: a request that could not be kept waited
    on its connection, and nobody answered in time. It was not refused, and
    nothing was sent. Give your person ``url``, the page where they answer,
    and send the request again when they are ready: they answer while it
    waits.
    """

    error: Literal["manual_approval_denied"]
    message: str
    reason: Literal["declined", "expired"]
    approval_id: str
    url: NotRequired[str]


class ApprovalPendingError(TypedDict):
    """403: the request needs a person's approval, and the gateway kept it.

    Nothing was sent yet. Give your person ``url``. They approve the request,
    or the whole command it came from. Then collect the answer: send the very
    same request again once they have approved, as an agent does by running
    the same command again, or read the request's outcome by its id
    (``GET /v2/agent-sessions/me/approvals/{id}``, which
    ``onecli approvals wait <approval_id>`` calls). Do one or the other. Sent
    before a person answers, the same request answers ``approval_pending``
    again at once, with the same ``approval_id``: do not send it in a loop to
    wait. A person can approve until ``expires_at`` (RFC 3339).

    An outcome with the state ``command_approved`` means a person approved the
    whole command. Nothing was sent: the agent runs the command again, and
    that one run's requests to the service go through.

    A request the gateway could not keep (a body over 1 MiB, git, a model
    provider) answers this too when a command run with ``onecli exec`` made
    it, and ``message`` says so. Nothing of it is stored, so the gateway never
    sends it and it has no answer to collect: a person approves the whole
    command or denies, and the agent runs the command again. A request whose
    answer carries a secret (GitHub's secret scanning alerts) does not: it
    still waits on its connection.

    Once the request has its outcome, a read its service answered with a
    status under 400, and whose answer's body was kept, gets that same answer
    each time it is sent again, until the outcome is dropped: its outcome has
    ``readAgain: true``. A read is a GET or HEAD that only reads: the gateway
    does not treat a GET that runs code or changes data as one. An answer
    larger than 1 MiB, or one dropped because the organization's kept requests
    were at their size limit, has no kept body: its outcome has
    ``readAgain: false``. Every other outcome is told once, and the request
    sent again is then a new one.
    """

    error: Literal["approval_pending"]
    message: str
    approval_id: str
    url: str
    expires_at: str


class TooManyPendingApprovalsError(TypedDict):
    """429: the session, or its vault, has as many requests waiting as it may have.

    This one was not kept and nothing was sent. A person answers the waiting
    ones at ``url``.
    """

    error: Literal["too_many_pending_approvals"]
    message: str
    url: str


class ApprovalResultUnknownError(TypedDict):
    """403: a kept request was approved and sent, and no answer came back.

    It may have run: check before sending it again.
    """

    error: Literal["approval_result_unknown"]
    message: str
    approval_id: str


class ApprovalAnswerTooLargeError(TypedDict):
    """403: a kept request was approved and sent, and its answer's body was not kept.

    The body was larger than 1 MiB, or the organization's kept requests were
    at their size limit. It ran: ``status`` is the service's own status. To
    read an answer that was not kept, send the read with the request header
    ``X-OneCLI-Keep: false``: it is not kept, it waits on its connection, and
    its answer comes back whole. For a request of a command run with
    ``onecli exec``, run the command again and ask the person to approve the
    command.
    """

    error: Literal["approval_answer_too_large"]
    message: str
    approval_id: str
    status: int


class ApprovalCancelledError(TypedDict):
    """403: the agent cancelled the kept request as this connection was answered.

    Or it sent a call that replaced it (``X-OneCLI-Replaces``). Nothing was
    sent. Rare: at any other time a cancelled request sent again
    is a new request, with a new ``approval_id``.
    """

    error: Literal["approval_cancelled"]
    message: str
    approval_id: str


class ApprovalNoLongerValidError(TypedDict):
    """403: the request was approved, but it can no longer go out.

    While it waited the session lost the service it uses, or the vault's
    permissions changed to refuse it. Nothing was sent. Do not send it again
    on your own: run ``onecli check`` to see what the call would do now, and
    tell your person.
    """

    error: Literal["approval_no_longer_valid"]
    message: str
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


class CommitTrailerFailedError(TypedDict):
    """502: the commit could not be read to add the agent's trailer, so nothing was sent."""

    error: Literal["commit_trailer_failed"]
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
    """401/407: the session's token was sent in plain text to a gateway that takes TLS only.

    Use the https proxy URL.
    """

    error: Literal["use_tls"]
    message: str


class UnauthenticatedError(TypedDict):
    """401: no session token, or one that did not check out.

    Also a paused, ended or expired session.
    """

    error: Literal["unauthenticated"]
    message: str


class SessionOverError(TypedDict):
    """401: a call inside a connection that was accepted, whose session is over since.

    The session ended or ran out. Nothing was sent, and the gateway closes the
    connection. Do not retry with this token: start a new session.
    """

    error: Literal["session_over"]
    message: str


class SessionPausedError(TypedDict):
    """401: a paused session's call that waited for approval, or on an open connection.

    The person who started the session cannot use its vault now. Nobody ended
    it. Nothing was sent, and the gateway closes the connection. Do not start
    a new session: the same token works again when the person who started it
    can use the vault again. A new connection of a paused session is refused
    as any token that does not work (``unauthenticated``, or 407 from the
    proxy).
    """

    error: Literal["session_paused"]
    message: str


class ThrottledError(TypedDict):
    """429: too many refused tokens from this address. Retry-After says when."""

    error: Literal["throttled"]
    message: str


class CreditsExhaustedError(TypedDict):
    """429: the organization has used its credits for this period. Nothing was sent.

    ``refills_on`` is the day they refill, and a person can upgrade at
    ``upgrade_url``. Only the hosted gateway answers this.
    """

    error: Literal["credits_exhausted"]
    message: str
    limit: int
    refills_on: str
    upgrade_url: str


class AppUnavailableError(TypedDict):
    """403: the organization does not allow this app. Only an admin can change that.

    The hosted gateway also says which call it refused.
    """

    error: Literal["app_unavailable"]
    message: str
    provider: NotRequired[str]
    method: NotRequired[str]
    host: NotRequired[str]
    path: NotRequired[str]


class ResourceAccessDeniedError(TypedDict):
    """403: the call is outside what the session may reach on this service.

    ``allowed`` lists what it may reach, when the gateway says.
    """

    error: Literal["resource_access_denied"]
    message: str
    allowed: NotRequired[list[str]]
    detail: NotRequired[str]


GatewayError = (
    MultipleServicesError
    | ServiceNotFoundError
    | ServiceHostMismatchError
    | ServiceNeedsReconnectError
    | NotInSessionError
    | PermissionNotSetError
    | PermissionNeverError
    | NoServiceError
    | CredentialUnavailableError
    | GithubOrgAccessRequiredError
    | CleartextRefusedError
    | BlockedByPolicyError
    | BlockedByDefaultPolicyError
    | MethodOverrideRefusedError
    | UnclearPathRefusedError
    | RateLimitedError
    | ManualApprovalDeniedError
    | ApprovalPendingError
    | TooManyPendingApprovalsError
    | ApprovalResultUnknownError
    | ApprovalAnswerTooLargeError
    | ApprovalCancelledError
    | ApprovalNoLongerValidError
    | GatewayRestartingError
    | ApprovalStoreUnavailableError
    | DestinationNotAllowedError
    | DestinationLookupTimeoutError
    | UpstreamUnreachableError
    | UpstreamTimeoutError
    | ResolutionFailedError
    | BadGatewayError
    | CommitTrailerFailedError
    | InvalidProxyTargetError
    | ProxyNotServedError
    | UseTlsError
    | UnauthenticatedError
    | SessionOverError
    | SessionPausedError
    | ThrottledError
    | CreditsExhaustedError
    | AppUnavailableError
    | ResourceAccessDeniedError
)
"""Any error body the gateway writes. Narrow it on ``error``."""

GATEWAY_ERROR_CODES: Final = frozenset(
    {
        "multiple_services",
        "service_not_found",
        "service_host_mismatch",
        "service_needs_reconnect",
        "not_in_session",
        "permission_not_set",
        "permission_never",
        "no_service",
        "credential_unavailable",
        "github_org_access_required",
        "cleartext_refused",
        "blocked_by_policy",
        "blocked_by_default_policy",
        "method_override_refused",
        "unclear_path_refused",
        "rate_limited",
        "manual_approval_denied",
        "approval_pending",
        "too_many_pending_approvals",
        "approval_result_unknown",
        "approval_answer_too_large",
        "approval_cancelled",
        "approval_no_longer_valid",
        "gateway_restarting",
        "approval_store_unavailable",
        "destination_not_allowed",
        "destination_lookup_timeout",
        "upstream_unreachable",
        "upstream_timeout",
        "resolution_failed",
        "bad_gateway",
        "commit_trailer_failed",
        "invalid_proxy_target",
        "proxy_not_served",
        "use_tls",
        "unauthenticated",
        "session_over",
        "session_paused",
        "throttled",
        "credits_exhausted",
        "app_unavailable",
        "resource_access_denied",
    }
)
"""Every ``error`` code of :data:`GatewayError`. A test keeps the two the same."""


def parse_gateway_error(body: object) -> GatewayError | None:
    """Narrow an already-parsed answer body to a typed gateway error.

    None when the body is not one: an ordinary provider error, a management
    API envelope, or not an object. A gateway body always has a string
    ``message``, so a provider body that only shares a code name, like
    ``{"error": "rate_limited"}``, is not taken for one.

    For a provider whose clients read errors in a format of their own (Google,
    Stripe, Slack and others), the gateway answers in that format and puts its
    own error under ``onecli``. That is the one returned here. Slack's comes
    with status 200, as every error of Slack's does, so there read the body
    whatever the status.

    ```python
    response = httpx.get("https://gmail.googleapis.com/gmail/v1/users/me")
    if response.is_error:
        error = parse_gateway_error(response.json())
        if error is not None and error["error"] == "multiple_services":
            # Send again with {SERVICE_ID_HEADER: error["services"][0]["id"]}.
            ...
    ```
    """
    if not isinstance(body, dict):
        return None
    fields = cast("dict[str, object]", body)
    if "onecli" in fields:
        own = fields["onecli"]
        if not isinstance(own, dict):
            return None
        fields = cast("dict[str, object]", own)
    code = fields.get("error")
    if not isinstance(code, str) or not isinstance(fields.get("message"), str):
        return None
    if code not in GATEWAY_ERROR_CODES:
        return None
    return cast("GatewayError", fields)
