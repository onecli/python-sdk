"""The shapes of the OneCLI API: what calls answer and what nested inputs take.

Every model here is made from the server's API description (openapi/v2.json),
the way node-sdk's ``v2/types.ts`` is. Attributes have Python names
(``vault.agent_count``); ``model_dump(by_alias=True)`` gives the API's names.
A field or enum value the SDK does not know yet is kept, never refused.
"""

from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import Field

from onecli.types._base import Model
from onecli.types._openapi import (
    Activity,
    Agent,
    AgentCheck,
    AgentCheckUnknown,
    AgentCreatedBy,
    AgentGateway,
    AgentItem,
    AgentSelf,
    AgentVault,
    ApiKeyCreate,
    Approval,
    ApprovalDecided,
    AppTarget,
    ConnectionTarget,
    ConnectToken,
    CreatedAgent,
    CreatedConnectToken,
    CreatedOneUseConnectToken,
    Error,
    ErrorDetail,
    GroupRuleIdentity,
    HeaderInjection,
    Health,
    Item,
    ItemDetails,
    ItemPermissions,
    ItemVersion,
    ItemVersionRestored,
    KeptAgent,
    Key,
    LlmKeyCreate,
    NetworkTarget,
    OneUseConnectToken,
    OrgRule,
    OrgRuleAppTarget,
    OrgRuleCondition,
    OrgRuleConnectionTarget,
    OrgRuleIdentity,
    OrgRuleNetworkTarget,
    OrgRuleSecretTarget,
    PathRegexInjection,
    PathTemplateInjection,
    PermissionSummary,
    QueryParamInjection,
    SecretTarget,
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
    "Agent",
    "AgentCheck",
    "AgentCheckDecision",
    "AgentCheckUnknown",
    "AgentCreatedBy",
    "AgentGateway",
    "AgentItem",
    "AgentItemRequest",
    "AgentRuntime",
    "AgentSelf",
    "AgentStatus",
    "AgentVault",
    "ApiErrorBody",
    "ApiErrorCode",
    "ApiErrorDetail",
    "ApiKeyCreate",
    "AppTarget",
    "Approval",
    "ApprovalDecided",
    "ApprovalDecision",
    "ApprovalList",
    "ConnectToken",
    "ConnectionTarget",
    "CreatedAgent",
    "CreatedConnectToken",
    "CreatedOneUseConnectToken",
    "GroupRuleIdentity",
    "HeaderInjection",
    "Health",
    "InjectionConfig",
    "Item",
    "ItemDetails",
    "ItemKind",
    "ItemPermissions",
    "ItemState",
    "ItemVersion",
    "ItemVersionRestored",
    "KeptAgent",
    "Key",
    "LlmKeyCreate",
    "LlmProvider",
    "Model",
    "NetworkTarget",
    "OneUseConnectToken",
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
    "Page",
    "PathRegexInjection",
    "PathTemplateInjection",
    "PermissionLevel",
    "PermissionSummary",
    "QueryParamInjection",
    "RateLimitWindow",
    "SecretTarget",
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


class AgentItemRequest(Model):
    """What ``agent.request(service)`` gives: a link for the agent's person."""

    service: str
    vault_id: str = Field(alias="vaultId")
    path: str
    """The dashboard path.

    For an app id (no dot, like ``github``): the app's connect step in the
    agent's vault, naming the agent. For a host: the vault.
    """
    url: str | None
    """The full link, or None when the dashboard's address is not known."""
    message: str
    """A line to show the person."""


# Names for the server's own error shape, as node-sdk has them.
ApiErrorBody = Error
ApiErrorDetail = ErrorDetail
ApiErrorCode = Literal[
    "bad_request",
    "validation_failed",
    "unauthenticated",
    "forbidden",
    "not_found",
    "conflict",
    "gone",
    "idempotency_conflict",
    "precondition_required",
    "rate_limited",
    "authorization_pending",
    "slow_down",
    "access_denied",
    "expired_token",
    "internal",
    "unavailable",
]

# The enums of the API, by name. A test keeps each one equal to the spec's.
ItemKind = Literal["app", "api_key", "llm_key"]
ItemState = Literal["ready", "reauth_required", "disconnected"]
PermissionLevel = Literal["allow", "ask", "never"]
AgentStatus = Literal["active", "expired"]
AgentRuntime = Literal["docker", "linux", "macos", "windows"]
ApprovalDecision = Literal["approve", "deny", "always_allow"]
ActivityResult = Literal["allowed", "blocked", "approval", "rate_limited"]
AgentCheckDecision = Literal[
    "allowed", "blocked", "needs_approval", "no_item", "destination_refused", "unknown"
]
LlmProvider = Literal["anthropic", "openai"]
OrgRuleAction = Literal["allow", "block"]
RateLimitWindow = Literal["minute", "hour", "day"]
UsageDays = Literal[4, 30]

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
