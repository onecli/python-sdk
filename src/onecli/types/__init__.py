"""The shapes of the OneCLI API: what calls answer and what nested inputs take.

Every model here is made from the server's API description (openapi/v2.json),
the way node-sdk's ``v2/types.ts`` is. Attributes have Python names
(``vault.service_count``); ``model_dump(by_alias=True)`` gives the API's names.
A field or enum value the SDK does not know yet is kept, never refused.
"""

from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import Field

from onecli.types._base import Model
from onecli.types._openapi import (
    Activity,
    AgentSessionDetails,
    AgentSessionSelf,
    AgentSessionSelfVault,
    AgentSessionService,
    AgentSessionStartedBy,
    AgentSessionStartingIdentity,
    AgentSessionStartingKey,
    AgentSessionSummary,
    AgentSessionVault,
    ApiKeyCreate,
    Approval,
    ApprovalDecided,
    AppTarget,
    AuthKey,
    ConnectionTarget,
    Error,
    ErrorDetail,
    GroupRuleIdentity,
    HeaderInjection,
    Health,
    IdentitySelf,
    IdentitySelfIdentity,
    IdentitySelfKey,
    IdentitySelfOrganization,
    Key,
    KeySource,
    KeySourceWrite,
    LlmKeyCreate,
    Machine,
    MachineCreatedBy,
    McpApp,
    NetworkTarget,
    NewAuthKey,
    OrgMcpApp,
    OrgMcpAppChange,
    OrgRule,
    OrgRuleAppTarget,
    OrgRuleCondition,
    OrgRuleConnectionTarget,
    OrgRuleIdentity,
    OrgRuleNetworkTarget,
    OrgRuleSecretTarget,
    OwnService,
    PathRegexInjection,
    PathTemplateInjection,
    PermissionSummary,
    QueryParamInjection,
    SecretTarget,
    Service,
    ServiceDetails,
    ServicePermissions,
    ServiceVersion,
    ServiceVersionRestored,
    SessionCheck,
    SessionCheckApp,
    SessionCheckCall,
    SessionCheckRequest,
    SessionCheckService,
    SessionCheckServiceId,
    SessionCheckUnknown,
    SessionGateway,
    Signup,
    SignupIdentity,
    SignupService,
    SignupUnknownService,
    Source,
    SourceCheck,
    SourceDetails,
    SourceEntry,
    SourceLive,
    StartedAgentSession,
    ToolPermission,
    ToolPermissionWrite,
    Usage,
    UserRuleIdentity,
    Vault,
    VaultMember,
    VaultRuleIdentity,
)

__all__ = [
    "Activity",
    "ActivityResult",
    "AgentSessionDetails",
    "AgentSessionSelf",
    "AgentSessionSelfVault",
    "AgentSessionService",
    "AgentSessionServiceKind",
    "AgentSessionStartedBy",
    "AgentSessionStartingIdentity",
    "AgentSessionStartingKey",
    "AgentSessionStatus",
    "AgentSessionSummary",
    "AgentSessionVault",
    "ApiErrorBody",
    "ApiErrorCode",
    "ApiErrorDetail",
    "ApiKeyCreate",
    "AppTarget",
    "Approval",
    "ApprovalDecided",
    "ApprovalDecision",
    "ApprovalList",
    "AuthKey",
    "ConnectionTarget",
    "Error",
    "ErrorDetail",
    "GroupRuleIdentity",
    "HeaderInjection",
    "Health",
    "IdentityKind",
    "IdentitySelf",
    "IdentitySelfIdentity",
    "IdentitySelfKey",
    "IdentitySelfOrganization",
    "InjectionConfig",
    "Key",
    "KeySource",
    "KeySourceWrite",
    "LlmKeyCreate",
    "LlmProvider",
    "Machine",
    "MachineCreatedBy",
    "McpApp",
    "Model",
    "NetworkTarget",
    "NewAuthKey",
    "OrgMcpApp",
    "OrgMcpAppChange",
    "OrgMcpAppId",
    "OrgRule",
    "OrgRuleAction",
    "OrgRuleAppTarget",
    "OrgRuleCondition",
    "OrgRuleConnectionTarget",
    "OrgRuleIdentity",
    "OrgRuleIdentityInput",
    "OrgRuleNetworkTarget",
    "OrgRuleSecretTarget",
    "OrgRuleTarget",
    "OrgRuleTargetInput",
    "OwnService",
    "Page",
    "PathRegexInjection",
    "PathTemplateInjection",
    "PermissionLevel",
    "PermissionSummary",
    "QueryParamInjection",
    "RateLimitWindow",
    "SecretTarget",
    "Service",
    "ServiceDetails",
    "ServiceKind",
    "ServicePermissions",
    "ServiceRequest",
    "ServiceState",
    "ServiceVersion",
    "ServiceVersionRestored",
    "SessionCheck",
    "SessionCheckApp",
    "SessionCheckCall",
    "SessionCheckDecision",
    "SessionCheckRequest",
    "SessionCheckService",
    "SessionCheckServiceId",
    "SessionCheckUnknown",
    "SessionGateway",
    "Signup",
    "SignupIdentity",
    "SignupService",
    "SignupUnknownService",
    "Source",
    "SourceCheck",
    "SourceDetails",
    "SourceEntry",
    "SourceLive",
    "StartedAgentSession",
    "ToolPermission",
    "ToolPermissionWrite",
    "Usage",
    "UsageDays",
    "UserRuleIdentity",
    "Vault",
    "VaultMember",
    "VaultRuleIdentity",
]

_T = TypeVar("_T")


class Page(Model, Generic[_T]):
    """One page of a list. Pass ``next_cursor`` as ``cursor`` for the next page."""

    data: list[_T]
    next_cursor: str | None = Field(alias="nextCursor")


class ApprovalList(Model):
    """The requests waiting for a person."""

    data: list[Approval]
    truncated: bool
    """True: you can use more vaults than one call reads. Name a vault to read it."""


class ServiceRequest(Model):
    """What ``request_service`` answers: ready, or the one line to send your person."""

    ready: bool
    """True: the session has the service. A call may still wait for a person's approval."""
    url: str | None
    """The link a person opens to add it. None when nothing is for a person to do."""
    app: SessionCheckApp | None
    """The app the service is for, when known."""
    line: str | None
    """``Tap to add <app>: <url>``, to send your person as is. None when ready or with no link."""


# Names for the server's own error shape, as node-sdk has them.
ApiErrorBody = Error
ApiErrorDetail = ErrorDetail
ApiErrorCode = Literal[
    "bad_request",
    "validation_failed",
    "unauthenticated",
    "session_over",
    "session_paused",
    "forbidden",
    "not_found",
    "conflict",
    "gone",
    "idempotency_conflict",
    "precondition_required",
    "rate_limited",
    "internal",
    "unavailable",
]

# The enums of the API, by name. A test keeps each one equal to the spec's.
ServiceKind = Literal["app", "api_key", "llm_key"]
ServiceState = Literal["ready", "reauth_required", "disconnected"]
PermissionLevel = Literal["allow", "ask", "never"]
AgentSessionStatus = Literal["live", "paused", "expired", "ended"]
"""``live``: its token works. ``paused``: not over, but its token does not work
now, because its starter can no longer use the vault: a person taken off it,
or a machine that is paused. It works again by itself when the starter can.
``expired``: its end date passed. ``ended``: someone ended it, its key was
revoked, its machine was deleted, or its device was signed out. Only a
``live`` session can make a call.
"""
AgentSessionServiceKind = Literal["app", "api_key", "llm_key"]
"""What a session lists: the services of its vault."""
IdentityKind = Literal["machine", "device"]
"""``machine``: a machine identity, which belongs to one vault and reaches that
vault. ``device``: a person's device, made by ``onecli login``, which reaches
the vaults its person can use."""
ApprovalDecision = Literal["approve", "deny", "always_allow", "approve_command"]
ActivityResult = Literal["allowed", "blocked", "approval", "rate_limited"]
SessionCheckDecision = Literal[
    "allowed", "blocked", "needs_approval", "no_service", "destination_refused", "unknown"
]
LlmProvider = Literal["anthropic", "openai"]
OrgMcpAppId = Literal["chatgpt", "claude", "claude-code", "codex", "vscode", "other"]
"""The known chat apps, and ``other`` for every app OneCLI does not know."""
OrgRuleAction = Literal["allow", "block"]
RateLimitWindow = Literal["minute", "hour", "day"]
UsageDays = Literal[4, 14, 30]

InjectionConfig = HeaderInjection | QueryParamInjection | PathTemplateInjection | PathRegexInjection
"""How an API key goes into a request: a header, a query parameter, or the path."""
OrgRuleTarget = (
    OrgRuleAppTarget | OrgRuleConnectionTarget | OrgRuleSecretTarget | OrgRuleNetworkTarget
)
"""What a rule is about, as the server answers it."""
OrgRuleTargetInput = AppTarget | ConnectionTarget | SecretTarget | NetworkTarget
"""What a rule is about, as you write it."""
OrgRuleIdentityInput = UserRuleIdentity | GroupRuleIdentity | VaultRuleIdentity
"""Who a rule is for, as you write it."""
