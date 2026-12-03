# Made by scripts/gen_types.py from openapi/v2.json. Do not edit: run
# `uv run python scripts/gen_types.py` after the spec changes.

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, RootModel

from onecli.types._base import Model, OpenEnum


class Activity(Model):
    agent_id: Annotated[str, Field(alias="agentId")]
    agent_name: Annotated[str | None, Field(alias="agentName")]
    """
    null: the agent was removed since.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    host: str
    id: str
    item_ids: Annotated[list[str], Field(alias="itemIds")]
    """
    The items the request used. Ids only.
    """
    items: list[ActivityItem]
    """
    The names of the request's items you can use now. An item you cannot use, or a deleted one, is left out.
    """
    latency_ms: Annotated[int, Field(alias="latencyMs")]
    method: str
    path: str
    """
    The request path, without its query string.
    """
    provider: str
    """
    The app the request was for, else the host.
    """
    result: Annotated[Literal["allowed", "blocked", "approval", "rate_limited"], OpenEnum] | None
    """
    What the rules did with the request. null: an older row, written before this was kept.
    """
    status: int
    """
    The HTTP status the agent received.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]


class ActivityItem(Model):
    id: str
    name: str


class AddedBy(Model):
    """
    Who added the key. null: an app, not known, or that person is no longer in the organization.
    """

    name: str


class Agent(Model):
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    created_by: Annotated[AgentCreatedBy | None, Field(alias="createdBy")]
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. When the agent's credential stops by itself. null: it stops only when the agent is disconnected.
    """
    id: str
    kind: str | None
    """
    Which agent this is, as it said itself when it connected: a short lowercase label such as claude, codex or cursor. It never decides access. null: not known.
    """
    last_seen_at: Annotated[str | None, Field(alias="lastSeenAt")]
    """
    ISO 8601. The agent's newest request through the gateway in the last 30 days. null: none in that time.
    """
    name: str
    provider: str | None
    """
    The agent's provider: a short lowercase label. It never decides access. null: not known.
    """
    runtime: str | None
    """
    What the agent runs on. null: not known yet.
    """
    status: Annotated[Literal["active", "expired"], OpenEnum]
    """
    expired: the credential's expiry has passed. The agent stays listed.
    """
    vault: AgentVault
    vault_id: Annotated[str, Field(alias="vaultId")]


class AgentCheck(Model):
    code: str | None
    """
    Set when a usage limit refuses the call: the error code the call itself would be answered with. null: no usage limit refuses it.
    """
    decision: Annotated[
        Literal["allowed", "blocked", "needs_approval", "no_item", "destination_refused"], OpenEnum
    ]
    """
    allowed: it would be sent with your item. blocked: a rule or a usage limit refuses it. needs_approval: a person must approve it first. no_item: nothing of yours serves it, so it would be sent with no credential. destination_refused: the gateway does not send there.
    """
    item: AgentCheckItem | None
    """
    The item the call would use, by its id in your list of items. null: none.
    """
    reason: str
    """
    The decision in words, with what it could not take into account.
    """
    rule: AgentCheckRule | None
    """
    The rule that decided. null: no rule did, or the rule is set above your vault and does not block.
    """


class AgentCheckItem(Model):
    """
    The item the call would use, by its id in your list of items. null: none.
    """

    id: str


class AgentCheckRequest(Model):
    method: str
    """
    The HTTP method of the call you plan.
    """
    url: str
    """
    The full address of the call you plan.
    """


class AgentCheckRule(Model):
    """
    The rule that decided. null: no rule did, or the rule is set above your vault and does not block.
    """

    id: str | None
    """
    null for a rule set above your vault.
    """
    name: str


class AgentCheckUnknown(Model):
    decision: Literal["unknown"] = "unknown"
    reason: str


class AgentCreatedBy(Model):
    """
    Who made the agent. null: an agent from before 3.0.
    """

    key_name: Annotated[str | None, Field(alias="keyName")]
    """
    The API key's name: for key, and for connect when a key made the token. null otherwise.
    """
    person: str | None
    """
    The member's name, else their email. For connect: the person who made the token. null: not known.
    """
    via: Annotated[Literal["key", "session", "connect", "signup"], OpenEnum]
    """
    key: an API key. session: a person in the dashboard. connect: a connect token. signup: a sign-up the agent started.
    """
    your_key: Annotated[AgentCreatedByYourKey | None, Field(alias="yourKey")]
    """
    For key, when that key is your own. null otherwise, so another person's key id is never told.
    """


class AgentCreatedByYourKey(Model):
    """
    For key, when that key is your own. null otherwise, so another person's key id is never told.
    """

    agent_kind: Annotated[str | None, Field(alias="agentKind")]
    """
    For a key `onecli login` made: which agent signed in (claude, codex, ...), as the CLI said. A label only. null: unknown.
    """
    id: str
    live: bool
    """
    true: the key still works, not revoked and not expired. Its holder can connect the agent again until you revoke it (DELETE /v2/keys/{id}).
    """
    login: bool
    """
    true: the key was made by `onecli login`.
    """


class AgentGateway(Model):
    """
    Where the agent reaches the gateway. Build the proxy URL from this and decide nothing yourself.
    """

    address: str
    """
    The gateway's host and port, with no scheme.
    """
    scheme: Annotated[Literal["http", "https"], OpenEnum]
    """
    The scheme of the proxy URL the agent uses: https where the gateway ends TLS for agents, else http. Use it as given.
    """


class AgentItem(Model):
    allows: list[Annotated[Literal["read", "write"], OpenEnum]]
    """
    What you may do with the item: read, write, both, or nothing (empty).
    """
    example: str | None
    """
    A ready call through the gateway, with your access named by its variable. null when the item names no single host.
    """
    hosts: list[str]
    """
    The hosts the gateway uses this item for.
    """
    id: str
    kind: Annotated[Literal["app", "api_key", "llm_key"], OpenEnum]
    name: str
    needs_approval: Annotated[bool, Field(alias="needsApproval")]
    """
    Some of what it allows waits for a person to approve the call.
    """
    service: str | None
    """
    The app or LLM provider, for example github or anthropic. null for a plain API key.
    """
    state: Annotated[Literal["working", "needs_reconnecting", "expired"], OpenEnum]
    """
    working, needs_reconnecting (a person must connect it again) or expired.
    """


class AgentSelf(Model):
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. When this access stops by itself. null: it stops only when the agent is disconnected.
    """
    gateway: AgentGateway
    id: str
    name: str
    provider: str | None
    """
    The agent's provider: a short lowercase label. It never decides access. null: not known.
    """
    runtime: str | None
    """
    What the agent runs on. null: not known.
    """
    vault: AgentSelfVault
    """
    The one vault this agent draws from.
    """


class AgentSelfVault(Model):
    """
    The one vault this agent draws from.
    """

    id: str
    name: str


class AgentSignup(Model):
    expires_at: Annotated[str, Field(alias="expiresAt")]
    """
    ISO 8601.
    """
    id: str
    name: str | None
    """
    The name the agent asked for. null: the server picks one.
    """
    runtime: str
    """
    What the agent runs on.
    """


class AgentVault(Model):
    """
    The agent's vault: its vaultId, with the name the vault list shows.
    """

    id: str
    logo_url: Annotated[str | None, Field(alias="logoUrl")]
    """
    The URL of the vault's image, as the vault's own answer gives it. null: it has none.
    """
    name: str
    personal: bool
    """
    Whether it is your personal vault. Nobody sees another person's.
    """


class ApiKeyCreate(Model):
    host_pattern: Annotated[str, Field(alias="hostPattern")]
    injection_config: Annotated[
        HeaderInjection | QueryParamInjection | PathTemplateInjection | PathRegexInjection | None,
        Field(alias="injectionConfig"),
    ] = None
    kind: Literal["api_key"] = "api_key"
    name: str
    path_pattern: Annotated[str | None, Field(alias="pathPattern")] = None
    value: str
    """
    The key itself. Stored encrypted. No answer ever carries it back.
    """


class App(Model):
    available: bool
    """
    Whether the organization lets this vault connect the app. Always true without ?vault=, and in an organization that limits no app.
    """
    connection: Annotated[Literal["oauth", "api_key", "credentials_import"], OpenEnum]
    """
    How it connects: a sign-in with the app (oauth), a pasted key (api_key) or pasted account details (credentials_import).
    """
    dark_icon: Annotated[str | None, Field(alias="darkIcon")]
    """
    The icon for a dark background. null: use icon.
    """
    database: bool
    """
    A database. Agents reach it with a database client through the gateway, not over HTTP.
    """
    description: str
    icon: str
    """
    A path on the dashboard's own site, for example /icons/github.svg.
    """
    id: str
    """
    The app's id, for example github. An item names it.
    """
    name: str
    setup: Annotated[Literal["ready", "needs_setup"], OpenEnum]
    """
    needs_setup: the app signs in with OAuth and this organization has no OAuth app for it yet. Otherwise ready.
    """


class AppItemCreate(Model):
    """
    Not made here: answers 422. Connect an app in its flow.
    """

    kind: Literal["app"] = "app"


class AppTarget(Model):
    connection_scope: Annotated[
        Annotated[Literal["organization", "workspace"], OpenEnum] | None,
        Field(alias="connectionScope"),
    ] = None
    kind: Literal["app"] = "app"
    provider: str
    tools: list[str] | None = None


class Approval(Model):
    agent_id: Annotated[str | None, Field(alias="agentId")]
    agent_name: Annotated[str | None, Field(alias="agentName")]
    app: str | None
    """
    The app the request is for. null: not a known app.
    """
    created_at: Annotated[str | None, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. After this the request is refused unanswered.
    """
    id: str
    item_id: Annotated[str | None, Field(alias="itemId")]
    """
    The item whose permission held the request. null: no single permission did, and always_allow is refused.
    """
    request: ApprovalRequest
    status: Literal["pending"] = "pending"
    tool: str | None
    """
    The tool of that item the request uses. null with itemId.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]


class ApprovalDecided(Model):
    id: str
    status: Annotated[Literal["approved", "denied"], OpenEnum]
    vault_id: Annotated[str, Field(alias="vaultId")]


class ApprovalDecision(Model):
    decision: Annotated[Literal["approve", "deny", "always_allow"], OpenEnum]
    """
    approve: let this request through. deny: refuse it. always_allow: let it through and stop asking for this tool on this item.
    """
    vault: str
    """
    The vault the request waits on: its vaultId in the list.
    """


class ApprovalRequest(Model):
    action: str | None
    """
    One line for what the request does.
    """
    details: list[ApprovalRequestDetail]
    """
    What the request would do, as rows to read before answering. Never a header, and never the body as it was sent.
    """
    host: str
    method: str
    path: str
    """
    The path the agent asked for, as it sent it.
    """


class ApprovalRequestDetail(Model):
    label: str
    text: str


class ApproveAgentSignup(Model):
    user_code: Annotated[str, Field(alias="userCode")]
    """
    The code the agent showed, with or without its dash.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]
    """
    The vault to connect the agent to. One you can use.
    """


class AuditEntry(Model):
    action: str
    actor: AuditEntryActor | None
    """
    The person who acted. null on a service row.
    """
    actor_kind: Annotated[Annotated[Literal["user", "service"], OpenEnum], Field(alias="actorKind")]
    """
    user: a person acted. service: the platform acted on its own, named by serviceActor.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    id: str
    metadata: Any | None = None
    """
    What the action was about: ids and names, never a value.
    """
    service: str
    service_actor: Annotated[str | None, Field(alias="serviceActor")]
    source: str
    status: str
    vault_id: Annotated[str | None, Field(alias="vaultId")]


class AuditEntryActor(Model):
    """
    The person who acted. null on a service row.
    """

    email: str
    user_id: Annotated[str, Field(alias="userId")]


class CollectedAgentSignup(Model):
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    credential: Annotated[str, Field(repr=False)]
    """
    The agent's credential (oc_agent_...). Shown here once. Store it now: it cannot be read again.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. When the agent's credential stops by itself. null: it stops only when the agent is disconnected.
    """
    gateway: AgentGateway
    id: str
    kind: str | None
    """
    Which agent this is, as it said itself when it connected: a short lowercase label such as claude, codex or cursor. It never decides access. null: not known.
    """
    name: str
    provider: str | None
    """
    The agent's provider: a short lowercase label. It never decides access. null: not known.
    """
    runtime: str | None
    """
    What the agent runs on. null: not known yet.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]


class ConfirmIdentity(Model):
    password: str


class ConnectToken(Model):
    created_at: Annotated[str | None, Field(alias="createdAt")]
    """
    ISO 8601. When it was made. null: it is off.
    """
    enabled: bool
    """
    Whether the vault's connect command works.
    """
    last_used_at: Annotated[str | None, Field(alias="lastUsedAt")]
    """
    ISO 8601, to the minute. When it last connected an agent. null: never, or it is off.
    """


class ConnectionTarget(Model):
    connection_id: Annotated[str, Field(alias="connectionId")]
    kind: Literal["connection"] = "connection"
    tools: list[str] | None = None


class Counts(Model):
    agents: int
    """
    The agents on those vaults.
    """
    agents_never_seen: Annotated[int, Field(alias="agentsNeverSeen")]
    """
    Of those, the ones /v2/agents lists with no lastSeenAt: not connected yet.
    """
    item_vaults: Annotated[int, Field(alias="itemVaults")]
    """
    How many of those vaults hold at least one live item.
    """
    items: int
    """
    Live items in those vaults. Deleted items are not counted.
    """
    shared_vaults: Annotated[int, Field(alias="sharedVaults")]
    """
    Of those, the ones more than one person, or a group, can use.
    """
    vaults: int
    """
    The vaults you can use.
    """


class CreateAgent(Model):
    expires_at: Annotated[str | None, Field(alias="expiresAt")] = None
    """
    ISO 8601, at least 5 minutes and at most 90 days ahead. Unset: no expiry.
    """
    host: str | None = None
    """
    The machine's host name. With no name, the agent is named after it (with 4 hex characters added when that name is taken on the vault).
    """
    kind: str | None = None
    """
    Which agent this is: a short lowercase label such as claude, codex or cursor. It never decides access.
    """
    name: str | None = None
    """
    1 to 64 characters. Unset: the server names the agent after host, or from the runtime and 4 hex characters. With a one-use connect token that fixes a name, the token's is used.
    """
    provider: str | None = None
    """
    The agent's provider: a short lowercase label that never decides access. With a one-use connect token that fixes a provider, the token's is used.
    """
    replace: bool | None = None
    """
    Used only when the OneCLI-Agent-Credential header names an agent on another vault. true: disconnect that agent and connect a new one here.
    """
    runtime: Annotated[Literal["docker", "linux", "macos", "windows"], OpenEnum] | None = None
    """
    What the agent runs on: docker for a container, else the machine's system. Default: linux.
    """
    vault_id: Annotated[str | None, Field(alias="vaultId")] = None
    """
    The vault to connect to. Required with a key or a session. Not taken with a connect token, whose vault is fixed.
    """


class CreateKey(Model):
    expires_in_days: Annotated[int | None, Field(alias="expiresInDays")] = None
    """
    1 to 365. Unset: 90 days. null: no expiry.
    """
    name: str
    permissions: list[Annotated[Literal["manage", "approve"], OpenEnum]] | None = None
    """
    Default: manage only.
    """


class CreateOneUseConnectToken(Model):
    expires_in_minutes: Annotated[int | None, Field(alias="expiresInMinutes")] = None
    """
    How long the token works. 1 to 60. Default: 15.
    """
    name: str | None = None
    """
    The name the agent gets, 1 to 64 characters. It wins over a name the connecting place sends. Unset: that place names the agent.
    """
    provider: str | None = None
    """
    The provider the agent gets: a short lowercase label that never decides access. It wins over one the connecting place sends.
    """


class CreatedAgent(Model):
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    credential: Annotated[str, Field(repr=False)]
    """
    The agent's credential (oc_agent_...). Shown here once. Store it now: it cannot be read again.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. When the agent's credential stops by itself. null: it stops only when the agent is disconnected.
    """
    gateway: AgentGateway
    id: str
    kind: str | None
    """
    Which agent this is, as it said itself when it connected: a short lowercase label such as claude, codex or cursor. It never decides access. null: not known.
    """
    name: str
    provider: str | None
    """
    The agent's provider: a short lowercase label. It never decides access. null: not known.
    """
    runtime: str | None
    """
    What the agent runs on. null: not known yet.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]


class CreatedConnectToken(ConnectToken):
    connect_token: Annotated[str, Field(alias="connectToken", repr=False)]
    """
    The connect token itself (oc_connect_...). Shown here once. Put it in the connect command now: it cannot be read again.
    """


class CreatedOrganization(Model):
    organization: Organization
    vault_id: Annotated[str, Field(alias="vaultId")]
    """
    The new organization's first vault.
    """


class Error(Model):
    error: ErrorError


class ErrorDetail(Model):
    field: str
    """
    Where the problem is.
    """
    issue: str
    """
    What kind of problem.
    """
    message: str
    """
    The problem in words.
    """


class ErrorError(Model):
    code: Annotated[
        Literal[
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
        ],
        OpenEnum,
    ]
    details: list[ErrorDetail]
    message: str
    request_id: Annotated[str | None, Field(alias="requestId")]
    """
    The X-Request-Id of this call, to quote when asking.
    """


class GroupRuleIdentity(Model):
    id: str
    type: Literal["group"] = "group"


class HeaderInjection(Model):
    header_name: Annotated[str, Field(alias="headerName")]
    value_format: Annotated[str | None, Field(alias="valueFormat")] = None


class Health(Model):
    status: Literal["ok"] = "ok"
    timestamp: str
    """
    Server time, ISO 8601.
    """
    version: str
    """
    The server's version.
    """


class Item(Model):
    allow_plain_http: Annotated[bool, Field(alias="allowPlainHttp")]
    """
    The gateway may send this item over plain http://. Off unless a person turns it on.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    deleted_at: Annotated[str | None, Field(alias="deletedAt")]
    """
    ISO 8601. When it was deleted. null: a live item. A deleted item is listed only with deleted=true.
    """
    enabled: bool
    """
    Off: the gateway does not use the item for any agent, whatever its permissions say. Requests to its hosts go out with no credential.
    """
    hosts: list[str]
    """
    The hosts the gateway uses this item for.
    """
    id: str
    kind: Annotated[Literal["app", "api_key", "llm_key"], OpenEnum]
    last_used_at: Annotated[str | None, Field(alias="lastUsedAt")]
    """
    ISO 8601. When the gateway last used it for a request, to the hour. null: never used.
    """
    name: str
    permission_summary: Annotated[PermissionSummary, Field(alias="permissionSummary")]
    purge_at: Annotated[str | None, Field(alias="purgeAt")]
    """
    ISO 8601. When a deleted item is destroyed for good, unless restored first. null: a live item.
    """
    rotated_at: Annotated[str, Field(alias="rotatedAt")]
    """
    ISO 8601. When the value was last set: made, given a new value, or refreshed by the gateway.
    """
    service: str | None
    """
    The app or LLM provider, for example github or anthropic. null for a plain API key.
    """
    state: Annotated[Literal["ready", "reauth_required", "disconnected"], OpenEnum]
    """
    ready, reauth_required (the app must be signed in again) or disconnected.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]
    version: int
    """
    A key's current version, for If-Match on a change. 0 for an app, which has no versions.
    """


class ItemDetails(Item):
    added_by: Annotated[AddedBy | None, Field(alias="addedBy")]
    """
    Who added the key. null: an app, not known, or that person is no longer in the organization.
    """
    sent_as: Annotated[str | None, Field(alias="sentAs")]
    """
    How the gateway sends a key, the value as dots: a header, a query parameter or a path. Built from the stored config, never from the value. null: an app, or not known.
    """


class ItemMove(Model):
    vault_id: Annotated[str, Field(alias="vaultId")]


class ItemOnOff(Model):
    enabled: bool


class ItemPermissions(Model):
    item: Annotated[Literal["allow", "ask", "never"], OpenEnum] | None
    """
    allow: always allowed. ask: needs approval. never: refused. null: not set on this vault yet (until the move to vaults, an agent's own access still decides).
    """
    tools: list[ToolPermission]
    """
    One row per tool of the app. Empty for a key.
    """


class ItemPermissionsWrite(Model):
    item: Annotated[Literal["allow", "ask", "never"], OpenEnum] | None
    tools: list[ToolPermissionWrite] | None = None


class ItemPlainHttp(Model):
    allow_plain_http: Annotated[bool, Field(alias="allowPlainHttp")]


class ItemRename(Model):
    name: str


class ItemUpdate(RootModel[ItemRename | ItemMove | ItemPlainHttp | ItemOnOff]):
    root: ItemRename | ItemMove | ItemPlainHttp | ItemOnOff
    """
    Exactly one of name (rename), vaultId (move a key to another vault), allowPlainHttp (let the gateway send the item over plain http://) or enabled (turn the item on or off for agents).
    """


class ItemVersion(Model):
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    created_by_user_id: Annotated[str | None, Field(alias="createdByUserId")]
    """
    Who set it. null: that person was removed.
    """
    current: bool
    hosts: list[str]
    source: Annotated[Literal["inline", "onepassword"], OpenEnum]
    """
    inline: a value kept here. onepassword: a 1Password reference, read when used.
    """
    version: int


class ItemVersionRestored(Model):
    from_version: Annotated[int, Field(alias="fromVersion")]
    item: Item
    restored_created_at: Annotated[str, Field(alias="restoredCreatedAt")]
    """
    ISO 8601. When the restored version was first set. Older than the item's rotatedAt: an old value is back.
    """
    version: int
    """
    The new version.
    """


class KeptAgent(Model):
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. When the agent's credential stops by itself. null: it stops only when the agent is disconnected.
    """
    gateway: AgentGateway
    id: str
    kind: str | None
    """
    Which agent this is, as it said itself when it connected: a short lowercase label such as claude, codex or cursor. It never decides access. null: not known.
    """
    name: str
    provider: str | None
    """
    The agent's provider: a short lowercase label. It never decides access. null: not known.
    """
    runtime: str | None
    """
    What the agent runs on. null: not known yet.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]


class Key(Model):
    agent_kind: Annotated[str | None, Field(alias="agentKind")]
    """
    For a key `onecli login` made: which agent signed in (claude, codex, ...), as the CLI said. A label only. null: unknown.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    created_via: Annotated[
        Annotated[Literal["dashboard", "api", "cli_login", "migrated"], OpenEnum],
        Field(alias="createdVia"),
    ]
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. null: no expiry.
    """
    id: str
    last_used_at: Annotated[str | None, Field(alias="lastUsedAt")]
    """
    ISO 8601, to the minute. null: never used.
    """
    name: str
    permissions: list[Annotated[Literal["manage", "approve"], OpenEnum]]


class CreatedKey(Key):
    key: Annotated[str, Field(repr=False)]
    """
    The key itself (oc_key_...). Shown here once. Store it now: it cannot be read again.
    """


class LlmKeyCreate(Model):
    kind: Literal["llm_key"] = "llm_key"
    name: str | None = None
    """
    Left out, the API names the key by its kind: "Anthropic API key" for an API key, "Claude account" or "ChatGPT account" for a subscription's credential, or "Anthropic API key 2" and so on when that name is taken. A name you send must be free.
    """
    provider: Annotated[Literal["anthropic", "openai"], OpenEnum]
    value: str
    """
    The key itself. Stored encrypted. No answer ever carries it back.
    """


class ItemCreate(RootModel[ApiKeyCreate | LlmKeyCreate | AppItemCreate]):
    root: ApiKeyCreate | LlmKeyCreate | AppItemCreate


class Me(Model):
    active_organization_id: Annotated[str | None, Field(alias="activeOrganizationId")]
    """
    The organization this call is scoped to. Null when the call named none: a signed-in person with no X-Organization-Id or X-Workspace-Id.
    """
    organizations: list[MeOrganization]
    """
    Your active memberships, oldest first.
    """
    user: MeAccount


class MeAccount(Model):
    email: str
    id: str
    name: str | None
    signs_in_with_email: Annotated[bool, Field(alias="signsInWithEmail")]
    """
    Whether you sign in with an email and a password of your own (self-hosted). False for an account that only ever used another sign-in.
    """


class MeName(Model):
    name: str


class MeOrganization(Model):
    id: str
    logo_url: Annotated[str | None, Field(alias="logoUrl")]
    """
    The organization's logo, an image URL that needs no credential. Null when it has none.
    """
    name: str
    role: Annotated[Literal["owner", "admin", "member"], OpenEnum]
    slug: str


class MeUser(Model):
    email: str
    id: str
    name: str | None


class NetworkTarget(Model):
    host_pattern: Annotated[str, Field(alias="hostPattern")]
    kind: Literal["network"] = "network"
    method: Annotated[Literal["GET", "POST", "PUT", "PATCH", "DELETE"], OpenEnum] | None = None
    path_pattern: Annotated[str | None, Field(alias="pathPattern")] = None


class OneUseConnectToken(Model):
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    expires_at: Annotated[str, Field(alias="expiresAt")]
    """
    ISO 8601. When the token stops by itself.
    """
    id: str
    """
    The token's id. Use it to turn the token off.
    """
    name: str | None
    """
    The name the agent gets. null: the connecting place names it.
    """
    provider: str | None
    """
    The provider the agent gets: a short lowercase label. null: the connecting place may send one.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]


class CreatedOneUseConnectToken(OneUseConnectToken):
    connect_token: Annotated[str, Field(alias="connectToken", repr=False)]
    """
    The connect token itself (oc_connect_...). Shown here once. It connects one agent and then stops.
    """


class OrgApp(Model):
    configured: bool
    """
    Whether the organization saved settings for this app.
    """
    dependents: OrgAppDependents
    """
    The connected accounts a change or a removal would disconnect.
    """
    enabled: bool
    has_client_secret: Annotated[bool, Field(alias="hasClientSecret")]
    """
    Whether a secret is stored. The secret is never answered.
    """
    provider: str
    settings: dict[str, str]
    """
    The settings that are not secret, by field name. For example the client id.
    """


class OrgAppBody(Model):
    fields: dict[str, str]
    """
    The app's settings by field name, as the app declares them. A secret field left out or empty keeps the stored secret.
    """


class OrgAppDependents(Model):
    """
    The connected accounts a change or a removal would disconnect.
    """

    org_connections: Annotated[int, Field(alias="orgConnections")]
    workspace_connections: Annotated[int, Field(alias="workspaceConnections")]


class OrgAppField(Model):
    default_value: Annotated[str | None, Field(alias="defaultValue")]
    """
    The id of the choice to start from, for a field with options.
    """
    description: str | None
    is_secret: Annotated[bool, Field(alias="isSecret")]
    """
    Whether the field is written and never answered, like a client secret.
    """
    label: str
    name: str
    """
    The key of this field in a saved body's fields.
    """
    options: list[OrgAppFieldOption] | None
    """
    The only choices this field takes. null: the field takes text.
    """
    placeholder: str | None


class OrgAppFieldOption(Model):
    id: str
    """
    What to send for this choice when saving.
    """
    label: str
    warning: str | None


class OrgAppSummary(Model):
    configured: bool
    """
    Whether the organization saved settings for this app.
    """
    dark_icon: Annotated[str | None, Field(alias="darkIcon")]
    """
    The icon for a dark background. null: use icon.
    """
    enabled: bool
    fields: list[OrgAppField]
    """
    The settings the app takes. Never what was saved in them.
    """
    group: OrgAppSummaryGroup | None
    """
    Apps of one group share one OAuth app: saving it for one saves it for all of them. null: the app has its own.
    """
    has_client_secret: Annotated[bool, Field(alias="hasClientSecret")]
    """
    Whether a secret is stored. The secret is never answered.
    """
    hint: str | None
    """
    Where to make the OAuth app, in a sentence.
    """
    icon: str
    """
    A path on the dashboard's own site, for example /icons/github.svg.
    """
    name: str
    provider: str
    """
    The app's id, for example github.
    """
    server_app: Annotated[bool, Field(alias="serverApp")]
    """
    Whether this server has an OAuth app of its own for the app, used when the organization saved none.
    """


class OrgAppSummaryGroup(Model):
    """
    Apps of one group share one OAuth app: saving it for one saves it for all of them. null: the app has its own.
    """

    id: str
    name: str


class OrgRule(Model):
    action: str
    conditions: list[OrgRuleCondition] | dict[str, list[str]] | None
    created_at: Annotated[str, Field(alias="createdAt")]
    description: str | None
    enabled: bool
    id: str
    identities: list[OrgRuleIdentity]
    name: str
    priority: int
    """
    The rule's place in the order. The lowest is read first.
    """
    rate_limit: Annotated[int | None, Field(alias="rateLimit")]
    rate_limit_window: Annotated[str | None, Field(alias="rateLimitWindow")]
    require_approval: Annotated[bool, Field(alias="requireApproval")]
    source: str
    """
    Where the rule came from. A rule made here is custom.
    """
    targets: list[
        OrgRuleAppTarget | OrgRuleConnectionTarget | OrgRuleSecretTarget | OrgRuleNetworkTarget
    ]


class OrgRuleAppTarget(Model):
    connection_scope: Annotated[
        Annotated[Literal["organization", "workspace"], OpenEnum] | None,
        Field(alias="connectionScope"),
    ]
    kind: Literal["app"] = "app"
    provider: str
    tools: list[str]


class OrgRuleCondition(Model):
    key: str | None = None
    operator: Literal["contains"] = "contains"
    target: Literal["body"] = "body"
    text: str


class OrgRuleConnectionTarget(Model):
    connection_id: Annotated[str, Field(alias="connectionId")]
    kind: Literal["connection"] = "connection"
    tools: list[str]


class OrgRuleCreate(Model):
    action: Annotated[Literal["allow", "block"], OpenEnum]
    conditions: list[OrgRuleCondition] | None = None
    description: str | None = None
    enabled: bool | None = None
    identities: list[UserRuleIdentity | GroupRuleIdentity | VaultRuleIdentity] | None = None
    """
    Who the rule is for: people, groups or vaults of the organization. Left out or empty: every vault.
    """
    name: str
    rate_limit: Annotated[int | None, Field(alias="rateLimit")] = None
    rate_limit_window: Annotated[
        Annotated[Literal["minute", "hour", "day"], OpenEnum] | None, Field(alias="rateLimitWindow")
    ] = None
    require_approval: Annotated[bool | None, Field(alias="requireApproval")] = None
    targets: list[AppTarget | ConnectionTarget | SecretTarget | NetworkTarget] | None = None
    """
    What the rule is about. A rule needs at least one.
    """


class OrgRuleIdentity(Model):
    id: str
    type: Annotated[Literal["user", "group", "vault", "agent"], OpenEnum]


class OrgRuleNetworkTarget(Model):
    host_pattern: Annotated[str, Field(alias="hostPattern")]
    kind: Literal["network"] = "network"
    method: str | None
    path_pattern: Annotated[str | None, Field(alias="pathPattern")]


class OrgRuleSecretTarget(Model):
    kind: Literal["secret"] = "secret"
    secret_id: Annotated[str | None, Field(alias="secretId")]
    secret_scope: Annotated[
        Annotated[Literal["organization", "workspace"], OpenEnum] | None, Field(alias="secretScope")
    ]


class OrgRuleUpdate(Model):
    action: Annotated[Literal["allow", "block"], OpenEnum] | None = None
    conditions: list[OrgRuleCondition] | None = None
    description: str | None = None
    enabled: bool | None = None
    identities: list[UserRuleIdentity | GroupRuleIdentity | VaultRuleIdentity] | None = None
    """
    Who the rule is for: people, groups or vaults of the organization. Left out or empty: every vault.
    """
    name: str | None = None
    rate_limit: Annotated[int | None, Field(alias="rateLimit")] = None
    rate_limit_window: Annotated[
        Annotated[Literal["minute", "hour", "day"], OpenEnum] | None, Field(alias="rateLimitWindow")
    ] = None
    require_approval: Annotated[bool | None, Field(alias="requireApproval")] = None
    targets: list[AppTarget | ConnectionTarget | SecretTarget | NetworkTarget] | None = None
    """
    What the rule is about. A rule needs at least one.
    """


class Organization(Model):
    id: str
    name: str
    slug: str


class OrganizationLogo(Model):
    logo_url: Annotated[str, Field(alias="logoUrl")]
    """
    The logo's URL, which needs no credential. It changes on every upload.
    """


class OrganizationName(Model):
    name: str


class PathRegexInjection(Model):
    path_regex: Annotated[str, Field(alias="pathRegex")]
    path_replacement: Annotated[str, Field(alias="pathReplacement")]


class PathTemplateInjection(Model):
    path_template: Annotated[str, Field(alias="pathTemplate")]


class PermissionSummary(Model):
    allow: int
    """
    Tools always allowed.
    """
    ask: int
    """
    Tools that need approval.
    """
    item: Annotated[Literal["allow", "ask", "never"], OpenEnum] | None
    """
    allow: always allowed. ask: needs approval. never: refused. null: not set on this vault yet (until the move to vaults, an agent's own access still decides).
    """
    never: int
    """
    Tools refused.
    """


class PollAgentSignup(Model):
    poll_token: Annotated[str, Field(alias="pollToken")]


class QueryParamInjection(Model):
    param_format: Annotated[str | None, Field(alias="paramFormat")] = None
    param_name: Annotated[str, Field(alias="paramName")]


class RenameAgent(Model):
    name: str
    """
    The new name. 1 to 64 characters.
    """


class ReplaceItemValue(Model):
    value: str
    """
    The key's new value. Stored encrypted. No answer ever carries it back.
    """


class SecretTarget(Model):
    kind: Literal["secret"] = "secret"
    secret_id: Annotated[str | None, Field(alias="secretId")] = None
    secret_scope: Annotated[
        Annotated[Literal["organization", "workspace"], OpenEnum] | None, Field(alias="secretScope")
    ] = None


class Source(Model):
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    id: str
    last_connected_at: Annotated[str | None, Field(alias="lastConnectedAt")]
    """
    ISO 8601. null: not recorded. Nothing records it today.
    """
    name: str | None
    """
    The name the password manager gave, when it gave one.
    """
    provider: str
    """
    The password manager, for example bitwarden.
    """
    status: str
    """
    The pairing's state, as the gateway wrote it. Today always "paired": unpairing removes the row.
    """


class StartAgentSignup(Model):
    kind: str | None = None
    """
    Which agent this is: a short lowercase label such as claude, codex or cursor. It never decides access.
    """
    name: str | None = None
    """
    1 to 64 characters. Unset: the server picks one from the runtime and 4 hex characters.
    """
    runtime: Annotated[Literal["docker", "linux", "macos", "windows"], OpenEnum] | None = None
    """
    What the agent runs on: docker for a container, else the machine's system. Default: linux.
    """


class StartedAgentSignup(Model):
    expires_at: Annotated[str, Field(alias="expiresAt")]
    """
    ISO 8601. The sign-up ends then, approved or not.
    """
    id: str
    interval: int
    """
    Seconds to leave between two polls.
    """
    poll_token: Annotated[str, Field(alias="pollToken", repr=False)]
    """
    Yours alone: send it when you poll. Shown here once. Never show it to anyone.
    """
    user_code: Annotated[str, Field(alias="userCode")]
    """
    Show this to your person. They type it at verificationUrl. 8 letters in two groups of four.
    """
    verification_url: Annotated[str, Field(alias="verificationUrl")]
    """
    Where your person signs in and types the code.
    """


class ToolPermission(Model):
    class_: Annotated[Annotated[Literal["read", "write"], OpenEnum], Field(alias="class")]
    description: str
    """
    What the tool does, from the app's catalog. Empty when the catalog has none.
    """
    level: Annotated[Literal["allow", "ask", "never"], OpenEnum] | None
    """
    allow: always allowed. ask: needs approval. never: refused. null: not set on this vault yet (until the move to vaults, an agent's own access still decides).
    """
    name: str
    """
    Human label from the app's catalog, e.g. "Search messages". The tool id when the catalog has none.
    """
    tool: str


class ToolPermissionWrite(Model):
    level: Annotated[Literal["allow", "ask", "never"], OpenEnum]
    tool: str


class Usage(Model):
    by_agent: Annotated[list[UsageByAgentItem], Field(alias="byAgent")]
    by_day: Annotated[list[UsageByDayItem], Field(alias="byDay")]
    """
    One entry per day, oldest first, today last. A day with no request is there with 0.
    """
    by_item: Annotated[list[UsageByItemItem], Field(alias="byItem")]
    """
    Today's (UTC) most used items, at most 5, most first. Only live items in vaults you can use now. A request counts once for each item it used.
    """
    by_result: Annotated[list[UsageByResultItem], Field(alias="byResult")]
    by_vault: Annotated[list[UsageByVaultItem], Field(alias="byVault")]
    days: int
    """
    4, 14 or 30.
    """
    extra: dict[str, int]
    """
    More counts by name, when the server has any to add. Empty otherwise.
    """
    total: int


class UsageByAgentItem(Model):
    agent_id: Annotated[str, Field(alias="agentId")]
    agent_name: Annotated[str | None, Field(alias="agentName")]
    """
    null: the agent was removed since.
    """
    count: int


class UsageByDayItem(Model):
    by_result: Annotated[UsageByDayItemByResult, Field(alias="byResult")]
    """
    The day's requests by result. approval: asked first. blocked includes rate_limited. Older rows with no result are in count only.
    """
    count: int
    date: str
    """
    A UTC day, YYYY-MM-DD.
    """


class UsageByDayItemByResult(Model):
    """
    The day's requests by result. approval: asked first. blocked includes rate_limited. Older rows with no result are in count only.
    """

    allowed: int
    approval: int
    blocked: int


class UsageByItemItem(Model):
    count: int
    item_id: Annotated[str, Field(alias="itemId")]
    name: str


class UsageByResultItem(Model):
    count: int
    result: Annotated[Literal["allowed", "blocked", "approval", "rate_limited"], OpenEnum] | None
    """
    null: older rows, written before this was kept.
    """


class UsageByVaultItem(Model):
    count: int
    vault_id: Annotated[str, Field(alias="vaultId")]


class UserRuleIdentity(Model):
    id: str
    type: Literal["user"] = "user"


class Vault(Model):
    agent_count: Annotated[int, Field(alias="agentCount")]
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    id: str
    item_count: Annotated[int, Field(alias="itemCount")]
    last_used_at: Annotated[str | None, Field(alias="lastUsedAt")]
    """
    ISO 8601. The newest use of any item in the vault that is not deleted. null: never used.
    """
    logo_url: Annotated[str | None, Field(alias="logoUrl")]
    """
    The URL of the vault's image, drawn in place of its lock or initials. It needs no credential, and changes on every upload. null: it has none.
    """
    member_count: Annotated[int, Field(alias="memberCount")]
    """
    How many people can use the vault, counting past the 5 listed.
    """
    members: list[VaultMember]
    """
    The first few people who can use the vault, oldest access first: the people it is shared with and the members of groups it is shared with. At most 5. A personal vault lists its person only.
    """
    name: str
    personal: bool
    """
    Whether the vault is your personal vault: only you and your agents use it. It cannot be renamed, deleted or shared, and it goes when you leave the organization. Nobody sees another person's personal vault.
    """
    slug: str | None


class VaultLogo(Model):
    logo_url: Annotated[str, Field(alias="logoUrl")]
    """
    The image's URL, which needs no credential. It changes on every upload.
    """


class VaultMember(Model):
    email: str
    id: str
    image: str | None
    """
    Avatar URL.
    """
    name: str
    """
    The person's name, or their email when they have none.
    """


class VaultName(Model):
    name: str


class VaultRuleIdentity(Model):
    id: str
    """
    A vault's id. Never a personal vault.
    """
    type: Literal["vault"] = "vault"


class VerifyAgentSignup(Model):
    user_code: Annotated[str, Field(alias="userCode")]
    """
    The code the agent showed, with or without its dash.
    """


def _rebuild_all() -> None:
    for value in list(globals().values()):
        if isinstance(value, type) and issubclass(value, Model) and value is not Model:
            value.model_rebuild()


_rebuild_all()
