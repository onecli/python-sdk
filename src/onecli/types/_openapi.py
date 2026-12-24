# Made by scripts/gen_types.py from openapi/v2.json. Do not edit: run
# `uv run python scripts/gen_types.py` after the spec changes.

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, RootModel

from onecli.types._base import Model, OpenEnum


class Activity(Model):
    answered_by: Annotated[ActivityAnsweredBy | None, Field(alias="answeredBy")]
    """
    Who approved or denied a request held for a person. An answer given with an API key names the key's owner, and a request let through by an approved command names who approved the command. null: approval is neither approved nor denied, or who answered is not known. Never a person's id.
    """
    approval: Annotated[Literal["approved", "denied", "expired", "cancelled"], OpenEnum] | None
    """
    How a request held for a person ended: approved (a person approved it: `status` says what came of the request), denied (a person denied it), expired (nobody answered in time) or cancelled (the agent cancelled the request, replaced it, or closed its connection while it waited: nothing was sent). null: the request was not held, it still waits, or how it ended is not known.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    host: str
    id: str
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
    service_ids: Annotated[list[str], Field(alias="serviceIds")]
    """
    The services the request used. Ids only.
    """
    services: list[ActivityService]
    """
    The names of the request's services you can use now. A service you cannot use, or a deleted one, is left out.
    """
    session_id: Annotated[str, Field(alias="sessionId")]
    session_name: Annotated[str | None, Field(alias="sessionName")]
    """
    null: the session was deleted since.
    """
    status: int
    """
    The HTTP status the agent received.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]


class ActivityAnsweredBy(Model):
    """
    Who approved or denied a request held for a person. An answer given with an API key names the key's owner, and a request let through by an approved command names who approved the command. null: approval is neither approved nor denied, or who answered is not known. Never a person's id.
    """

    left: bool
    """
    true: the person who answered is no longer an active member.
    """
    person: str | None
    """
    The name of who answered, or their email. null: they were removed from the organization, or their account is gone.
    """


class ActivityService(Model):
    id: str
    name: str


class AddedBy(Model):
    """
    Who added the key. null: an app, not known, or that person is no longer in the organization.
    """

    name: str


class AgentSessionCallAnswer(Model):
    """
    Set only when state is answered: the service's answer to your call, or OneCLI's own refusal when the call was refused as it was sent. null otherwise.
    """

    body: str
    """
    The answer's body, as bodyEncoding says. Empty when bodyKept is false.
    """
    body_encoding: Annotated[
        Annotated[Literal["utf8", "base64"], OpenEnum], Field(alias="bodyEncoding")
    ]
    body_kept: Annotated[bool, Field(alias="bodyKept")]
    """
    false: the answer's body was not kept. Either it was larger than 1 MiB, and its status and headers were kept. Or the organization's kept calls already held as much as they may, and only its status was kept.
    """
    headers: dict[str, str]
    """
    The answer's headers, their names in lower case. Several values of one header are joined with a comma and a space.
    """
    status: int
    """
    The HTTP status.
    """


class AgentSessionCallOutcome(Model):
    answer: AgentSessionCallAnswer | None
    approve_url: Annotated[str, Field(alias="approveUrl")]
    """
    The page where a person approves or denies the call, the same address as approveUrl on GET /v2/agent-sessions/me.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601. When the call was made.
    """
    expires_at: Annotated[str, Field(alias="expiresAt")]
    """
    ISO 8601. While waiting or sending: when it can no longer be approved. Otherwise: when this record is dropped.
    """
    host: str
    id: str
    method: str
    path: str
    """
    The path you asked for, as you sent it.
    """
    read_again: Annotated[bool, Field(alias="readAgain")]
    """
    true: the call was a GET or HEAD that its service answered with a status under 400, and the answer's body was kept. The same call sent again gets this same answer every time until expiresAt, and no person is asked. DELETE on this call drops the answer, and the same call sent again is then a new call. false for every other state and answer.
    """
    state: Annotated[
        Literal[
            "waiting",
            "sending",
            "answered",
            "denied",
            "expired",
            "cancelled",
            "command_approved",
            "unknown",
        ],
        OpenEnum,
    ]
    """
    waiting: a person has not answered yet. sending: approved and on its way. answered: answer holds what came back. denied: a person refused it. expired: nobody answered in time. cancelled: you cancelled it. command_approved: your person approved the whole command, and nothing was sent. Run the command again. unknown: it was approved and sent and no answer came back, so it may have run. Check before you send it again.
    """


class AgentSessionDetails(Model):
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    ended_at: Annotated[str | None, Field(alias="endedAt")]
    """
    ISO 8601. When it was ended. null: it was not.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. When the session stops by itself. null: it runs until someone ends it.
    """
    id: str
    kind: str | None
    """
    Which agent this is, as it said itself: a short lowercase label such as claude, codex or cursor. It never decides access. null: not known.
    """
    last_used_at: Annotated[str | None, Field(alias="lastUsedAt")]
    """
    ISO 8601. When the gateway last checked its token, to the minute. null: never used.
    """
    name: str
    """
    A label for a person to read. Another session may have the same name: a session is found by its id.
    """
    provider: str | None
    """
    Where the agent runs: a short lowercase label. It never decides access. null: not known.
    """
    request_count: Annotated[int, Field(alias="requestCount")]
    """
    How many requests the session has sent through the gateway since it started, whatever was decided: allowed, blocked, held for approval or rate limited. Counted up to 1000: see requestCountCapped.
    """
    request_count_capped: Annotated[bool, Field(alias="requestCountCapped")]
    """
    true: the session sent more than requestCount (1000), and a person reads it as 1,000+.
    """
    runtime: str | None
    """
    What the agent runs on, for example docker or macos. A label. null: not known.
    """
    service_count: Annotated[int, Field(alias="serviceCount")]
    """
    How many services the session may use: the length of services.
    """
    services: list[AgentSessionService]
    """
    What the session may use, by name. Never a value.
    """
    started_by: Annotated[AgentSessionStartedBy, Field(alias="startedBy")]
    status: Annotated[Literal["live", "paused", "expired", "ended"], OpenEnum]
    """
    live: its token works. paused: it is not over, but its token does not work now, because what started it cannot use this vault now: the person can no longer use it, or the identity is paused (startedBy.identity.paused). It works again by itself when that changes, and until then it can still be renamed, changed and ended. In words for a person: "Paused: <name> can no longer use this vault. It works again when they can." expired: its end date has passed. ended: someone ended it, its key was revoked, or its identity was deleted. An expired or ended session stays listed for 30 days.
    """
    vault: AgentSessionVault
    vault_id: Annotated[str, Field(alias="vaultId")]


class AgentSessionGatewayCa(Model):
    fingerprint: str
    """
    Names the list: sha256: and the hex SHA-256 of its certificates' DER bytes, in order.
    """
    pem: str
    """
    The certificates, PEM, one after the other.
    """


class AgentSessionHeldCall(Model):
    command_only: Annotated[bool, Field(alias="commandOnly")]
    """
    true: OneCLI could not keep this call, and nothing waits for it, so OneCLI will not send it. Your person approves the whole command, or denies it. Once they approved, run the same command again.
    """
    created_at: Annotated[str | None, Field(alias="createdAt")]
    """
    ISO 8601. When the call was made.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. After this the call is refused unanswered.
    """
    has_command: Annotated[bool, Field(alias="hasCommand")]
    """
    true: this call came from a command run with onecli exec, so your person can approve the whole command instead of the one call.
    """
    host: str
    id: str
    kept: bool
    """
    true: nothing waits on a connection. OneCLI kept the call and sends it itself when a person approves, unless commandOnly is true: then nothing of the call is kept and OneCLI will not send it. Collect its answer with GET /v2/agent-sessions/me/approvals/{id}. false: your open connection waits for the answer, and the call ends with that connection.
    """
    method: str
    path: str
    """
    The path you asked for, as you sent it.
    """
    state: Annotated[Literal["waiting", "sending"], OpenEnum]
    """
    waiting: a person has not answered yet. sending: it was approved and is on its way to the service.
    """


class AgentSessionHeldCallList(Model):
    approve_url: Annotated[str, Field(alias="approveUrl")]
    """
    The page where a person approves or denies these calls, the same address as approveUrl on GET /v2/agent-sessions/me. Always there, also when nothing waits.
    """
    data: list[AgentSessionHeldCall]
    next_cursor: Annotated[None, Field(alias="nextCursor")]
    """
    Always null: the waiting calls come in one page.
    """


class AgentSessionSelf(Model):
    approve_url: Annotated[str, Field(alias="approveUrl")]
    """
    The page where a person approves or denies a call of yours that the gateway holds. Show it to your person unchanged. It holds no credential and opens only for a signed-in person who can use the vault.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. When this session stops by itself. null: it runs until someone ends it.
    """
    gateway: SessionGateway
    id: str
    name: str
    vault: AgentSessionSelfVault
    """
    The one vault this session draws from.
    """


class AgentSessionSelfVault(Model):
    """
    The one vault this session draws from.
    """

    id: str
    name: str


class AgentSessionService(Model):
    app: str | None
    """
    The app or LLM provider, for example github or anthropic. null for a plain API key.
    """
    id: str
    kind: Annotated[Literal["app", "api_key", "llm_key"], OpenEnum]
    """
    app, api_key and llm_key: a service of the vault.
    """
    name: str
    shared: bool
    """
    true: a service of the organization that is shared with this vault. It is not the vault's own, so it is not in GET /v2/vaults/{id}/services and has no page under the vault. false: the vault's own service.
    """


class AgentSessionStartedBy(Model):
    identity: AgentSessionStartingIdentity | None
    key_name: Annotated[str | None, Field(alias="keyName")]
    """
    The API key's name, for key. null otherwise.
    """
    mcp_app: Annotated[McpApp | None, Field(alias="mcpApp")]
    """
    For mcp: the chat app the person connected. null otherwise.
    """
    person: str | None
    """
    The member's name, else their email: who started it, or who approved its request. For a device: its person. null: a machine identity started it, or that account is gone and the session works no more.
    """
    via: Annotated[Literal["dashboard", "key", "request", "identity", "mcp"], OpenEnum]
    """
    dashboard: a person in the dashboard. key: an API key. request: a person approved the agent's own request. identity: a machine identity's auth key, or a device key (onecli run on a signed-in device). mcp: a person connected a chat app over MCP.
    """
    your_key: Annotated[AgentSessionStartingKey | None, Field(alias="yourKey")]


class AgentSessionStartingIdentity(Model):
    """
    For identity: the identity that started it. null otherwise.
    """

    deleted: bool
    """
    true: the identity was deleted (a machine) or signed out (a device), and this session ended.
    """
    id: str
    kind: Annotated[Literal["machine", "device"], OpenEnum]
    """
    machine: a machine identity of the vault. device: a person's device, signed in by onecli login.
    """
    name: str
    paused: bool
    """
    true: the identity is paused, so this session is paused until it is turned on.
    """


class AgentSessionStartingKey(Model):
    """
    For key, when that key is your own. null otherwise, so another person's key id is never told.
    """

    id: str
    live: bool
    """
    true: the key still works, not revoked and not expired. Revoking it (DELETE /v2/keys/{id}) ends the sessions it started.
    """


class AgentSessionSummary(Model):
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    ended_at: Annotated[str | None, Field(alias="endedAt")]
    """
    ISO 8601. When it was ended. null: it was not.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. When the session stops by itself. null: it runs until someone ends it.
    """
    id: str
    kind: str | None
    """
    Which agent this is, as it said itself: a short lowercase label such as claude, codex or cursor. It never decides access. null: not known.
    """
    last_used_at: Annotated[str | None, Field(alias="lastUsedAt")]
    """
    ISO 8601. When the gateway last checked its token, to the minute. null: never used.
    """
    name: str
    """
    A label for a person to read. Another session may have the same name: a session is found by its id.
    """
    provider: str | None
    """
    Where the agent runs: a short lowercase label. It never decides access. null: not known.
    """
    request_count: Annotated[int, Field(alias="requestCount")]
    """
    How many requests the session has sent through the gateway since it started, whatever was decided: allowed, blocked, held for approval or rate limited. Counted up to 1000: see requestCountCapped.
    """
    request_count_capped: Annotated[bool, Field(alias="requestCountCapped")]
    """
    true: the session sent more than requestCount (1000), and a person reads it as 1,000+.
    """
    runtime: str | None
    """
    What the agent runs on, for example docker or macos. A label. null: not known.
    """
    service_count: Annotated[int, Field(alias="serviceCount")]
    """
    How many services the session may use: the length of services.
    """
    services: list[AgentSessionService]
    """
    What the session may use, by name. Never a value.
    """
    started_by: Annotated[AgentSessionStartedBy, Field(alias="startedBy")]
    status: Annotated[Literal["live", "paused", "expired", "ended"], OpenEnum]
    """
    live: its token works. paused: it is not over, but its token does not work now, because what started it cannot use this vault now: the person can no longer use it, or the identity is paused (startedBy.identity.paused). It works again by itself when that changes, and until then it can still be renamed, changed and ended. In words for a person: "Paused: <name> can no longer use this vault. It works again when they can." expired: its end date has passed. ended: someone ended it, its key was revoked, or its identity was deleted. An expired or ended session stays listed for 30 days.
    """
    vault: AgentSessionVault
    vault_id: Annotated[str, Field(alias="vaultId")]


class AgentSessionVault(Model):
    """
    The session's vault: its vaultId, with the name the vault list shows.
    """

    color: Annotated[Literal["navy", "steel", "plum", "wine", "clay", "ink"], OpenEnum]
    """
    The colour of the vault's default tile, as the vault's own answer gives it.
    """
    id: str
    logo_url: Annotated[str | None, Field(alias="logoUrl")]
    """
    The URL of the vault's image, as the vault's own answer gives it. null: it has none.
    """
    name: str


class ApiKeyCreate(Model):
    host_pattern: Annotated[str, Field(alias="hostPattern")]
    """
    The host the gateway sends the key to, for example `api.example.com`, or a wildcard such as `*.example.com`. Never a URL, a path, or a wildcard over a public suffix such as `*.com`.
    """
    injection_config: Annotated[
        HeaderInjection | QueryParamInjection | PathTemplateInjection | PathRegexInjection,
        Field(alias="injectionConfig"),
    ]
    """
    Where the gateway puts the key in a call. Exactly one form:

    - `headerName`, with an optional `valueFormat`: a header. `valueFormat` is the header's value with `{value}` where the key goes (`{value}` when left out). For a bearer token: `{"headerName": "Authorization", "valueFormat": "Bearer {value}"}`.
    - `paramName`, with an optional `paramFormat`: a query parameter, formatted the same way.
    - `pathTemplate`: the URL path. It starts with `/` and holds `{value}` once, for example `/bot{value}`. The agent sends any filler in that place.
    - `pathRegex` and `pathReplacement`: the path rewritten by a regular expression. `pathReplacement` uses `$1` for a capture and `{value}` for the key.
    """
    kind: Literal["api_key"] = "api_key"
    name: str
    path_pattern: Annotated[str | None, Field(alias="pathPattern")] = None
    """
    Only calls whose path matches, for example `/v1/*` (that path and everything under it). Left out: every path on the host.
    """
    source: KeySourceWrite | None = None
    value: str | None = None
    """
    The key itself. Stored encrypted. No answer ever carries it back. Send this or source.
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
    The app's id, for example github. A service names it.
    """
    name: str
    setup: Annotated[Literal["ready", "needs_setup"], OpenEnum]
    """
    needs_setup: the app signs in with OAuth and this organization has no OAuth app for it yet. Otherwise ready.
    """


class AppServiceCreate(Model):
    """
    Not made here: answers 422. Connect an app in its flow.
    """

    kind: Literal["app"] = "app"


class AppTarget(Model):
    connection_scope: Annotated[
        Annotated[Literal["organization", "vault"], OpenEnum] | None, Field(alias="connectionScope")
    ] = None
    """
    The level the target reaches: the organization's services, or the vault's.
    """
    kind: Literal["app"] = "app"
    provider: str
    tools: list[str] | None = None


class Approval(Model):
    app: str | None
    """
    The app the request is for. null: not a known app.
    """
    command: str | None
    """
    The command line the request came from, when the agent ran it with onecli exec: text the agent wrote, to read before answering. Set: approve_command can answer this request. null: the request carries no command.
    """
    command_only: Annotated[bool, Field(alias="commandOnly")]
    """
    true: OneCLI could not keep this call, and nothing waits for it. approve is refused (409) and always_allow is not offered (422): approve its command, or deny it. Always false when command is null.
    """
    command_reads_only: Annotated[bool, Field(alias="commandReadsOnly")]
    """
    true: this request only reads, so approving its command covers that command's reads only, and its first change asks again. false: approving its command covers every call of it to the same service, or the request has no command.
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
    kept: bool
    """
    true: nothing waits on a connection. OneCLI kept the call and sends it itself when it is approved, unless commandOnly is true: then nothing of the call is kept and OneCLI will not send it. false: the agent's open connection waits for the answer, and the request ends with that connection.
    """
    request: ApprovalRequest
    send_failure: Annotated[Literal["unreachable"] | None, Field(alias="sendFailure")]
    """
    unreachable: the last approval could not reach the service. Nothing was sent, and approving again tries again. null: no approval of it failed.
    """
    service_id: Annotated[str | None, Field(alias="serviceId")]
    """
    The service an Always allow would change. Set only when the held call uses a tool of an app. null: the call is held by a key service's own level or by a rule, and always_allow is then refused.
    """
    session_id: Annotated[str | None, Field(alias="sessionId")]
    session_name: Annotated[str | None, Field(alias="sessionName")]
    state: Annotated[Literal["waiting", "sending"], OpenEnum]
    """
    waiting: it can be approved or denied. sending: it was approved and is on its way to the service, so it can no longer be answered.
    """
    status: Literal["pending"] = "pending"
    tool: str | None
    """
    The tool an Always allow would set to allow: the tool of that app the held call uses. Set with serviceId, and null with it.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]


class ApprovalDecided(Model):
    id: str
    status: Annotated[Literal["approved", "denied"], OpenEnum]
    vault_id: Annotated[str, Field(alias="vaultId")]


class ApprovalDecision(Model):
    decision: Annotated[Literal["approve", "deny", "always_allow", "approve_command"], OpenEnum]
    """
    approve: let this request through. deny: refuse it. always_allow: let it through and stop asking for this tool on this service (admins and the owner only). Not offered for a request with commandOnly true: 422, and nothing is changed. approve_command: approve the whole command this request came from, for one run of it (whoever may approve). That run's calls to the same service go through without asking, for 15 minutes at most. Approved on a request that only reads (commandReadsOnly true), it covers reads only: the first change asks again. Another run, or another command, asks again.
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
    What the request would do, as rows to read before answering: for a change to records, a row per record with each value it sets. Never a header, and never the body as it was sent. A value whose name names a secret, and a credential inside a URL, read `***`.
    """
    host: str
    method: str
    path: str
    """
    The path the agent asked for, with its query. The value of a query parameter whose name marks a credential (a key, a token, a signature) reads `***`.
    """


class ApprovalRequestDetail(Model):
    label: str
    text: str


class AuditEntry(Model):
    action: str
    actor: AuditEntryActor | None
    """
    The person who acted. null unless actorKind is user.
    """
    actor_kind: Annotated[
        Annotated[Literal["user", "system", "identity"], OpenEnum], Field(alias="actorKind")
    ]
    """
    user: a person acted. system: the platform acted on its own, named by systemActor. identity: an identity acted, named by identity.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    id: str
    identity: AuditEntryIdentity | None
    """
    The identity that acted. null unless actorKind is identity.
    """
    metadata: Any | None = None
    """
    What the action was about: ids and names, never a value.
    """
    resource: str
    source: str
    status: str
    system_actor: Annotated[str | None, Field(alias="systemActor")]
    vault_id: Annotated[str | None, Field(alias="vaultId")]


class AuditEntryActor(Model):
    """
    The person who acted. null unless actorKind is user.
    """

    email: str
    user_id: Annotated[str, Field(alias="userId")]


class AuditEntryIdentity(Model):
    """
    The identity that acted. null unless actorKind is identity.
    """

    id: str
    name: str


class AuthKey(Model):
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. null: no end. Such a key stops by itself after 90 days unused (lastUsedAt, else createdAt). Keys made before keys could go without an end keep theirs.
    """
    id: str
    last_used_at: Annotated[str | None, Field(alias="lastUsedAt")]
    """
    ISO 8601, to the minute. null: never used.
    """
    name: str


class ChangeAgentSession(Model):
    """
    A new name, a new end, or both. Send at most one of expiresIn, expiresAt and noExpiry.
    """

    expires_at: Annotated[str | None, Field(alias="expiresAt")] = None
    """
    ISO 8601. When the session stops. 5 minutes to 90 days ahead.
    """
    expires_in: Annotated[int | None, Field(alias="expiresIn")] = None
    """
    How long the session runs, in seconds from now. 5 minutes to 90 days.
    """
    name: str | None = None
    """
    The new name. 1 to 64 characters. Another session may have the same name.
    """
    no_expiry: Annotated[Literal[True] | None, Field(alias="noExpiry")] = None
    """
    true: the session runs until someone ends it.
    """


class ChangeSignup(Model):
    email: str | None = None
    """
    A new address gets the one mail. null: the claim is bound to no address.
    """
    services: list[str] | None = None
    """
    What you need your person to connect: app ids of the catalogue, or hosts. At most 20. A name that is neither comes back under unknownServices and never fails the call.
    """


class ChangedSignup(Model):
    claimed_as: Annotated[
        Annotated[Literal["machine", "device"], OpenEnum] | None, Field(alias="claimedAs")
    ]
    """
    What the claim made of you: device or machine. null before the claim.
    """
    claimed_at: Annotated[str | None, Field(alias="claimedAt")]
    """
    ISO 8601.
    """
    claimed_by: Annotated[str | None, Field(alias="claimedBy")]
    """
    Who claimed, masked (g***@example.com). Tell your person if it is not them.
    """
    computer: Annotated[Literal["person", "agent"], OpenEnum]
    """
    Whose computer you run on. person: your person's (their laptop): you become their device, with a device key. agent: your own (a chat app's machine, a server, CI): you become a machine on one vault, with an auth key that has no end while it is used and stops after 90 days unused.
    """
    email: str | None
    """
    The address the claim is bound to, masked. null: any signed-in person may claim, and after the claim.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. While unclaimed: when the account is deleted. null once claimed.
    """
    id: str
    identity: SignupIdentity
    mail: Annotated[Literal["sent", "not_sent", "none"], OpenEnum]
    """
    sent: OneCLI mailed your person a link, and the page behind it asks for the code, so always show the code. not_sent: no mail went out (this server sends none, a limit was reached, or the address takes none): hand the link over yourself. none: you gave no address.
    """
    manages: bool
    """
    true: your key may manage OneCLI as the person who claimed. false: it only starts agent sessions. Always false for a machine.
    """
    opened_at: Annotated[str | None, Field(alias="openedAt")]
    """
    ISO 8601. When the claim page was first opened. null: never.
    """
    organization_id: Annotated[str, Field(alias="organizationId")]
    """
    The organization your key works in now.
    """
    replace_key: Annotated[bool, Field(alias="replaceKey")]
    """
    true: your person picked the other kind on the claim page. Call POST /v2/signups/me/key, store the key it answers and drop this one (onecli does it by itself). Until then this key reads your sign-up and fetches that key, and nothing else.
    """
    services: list[SignupService]
    """
    What you asked for, each asked or connected.
    """
    status: Annotated[Literal["unclaimed", "claimed"], OpenEnum]
    """
    unclaimed: no person has claimed it. Your key starts agent sessions that reach the Test key's host only. claimed: a person approved you into their organization, and your key works there.
    """
    unknown_services: Annotated[list[SignupUnknownService], Field(alias="unknownServices")]
    """
    The names that are no app of the catalogue and no host. They are not kept.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]
    """
    The vault to start agent sessions on now. It changes at the claim: never keep it in a script.
    """


class CheckSourceBody(Model):
    ref: str
    """
    The reference to check, for example op://vault/item/field.
    """


class ClaimExistingVault(Model):
    id: str


class ClaimNewVault(Model):
    new: Literal[True] = True


class ClaimSignup(Model):
    """
    Send exactly one of claimToken (you opened the agent's link) and code (you came by the mailed link).
    """

    as_: Annotated[Annotated[Literal["machine", "device"], OpenEnum], Field(alias="as")]
    """
    What the agent becomes. device: your device, as onecli login makes, reaching what you can use. machine: a machine on the vault, reaching that vault only, which works on if you leave. The agent said which it is (computer): the other one makes it swap its key once.
    """
    claim_token: Annotated[str | None, Field(alias="claimToken")] = None
    """
    The token in the fragment of the link the agent handed over.
    """
    code: str | None = None
    """
    The code the agent showed, with or without its dash.
    """
    manage: bool | None = None
    """
    A device only. true: the agent's key may manage OneCLI as you, as a key from onecli login may. Unset, false, or a sign-up that asked for use only: it only starts agent sessions.
    """
    name: str | None = None
    """
    A machine's name. Unset: the agent's. A name the vault has gets the next free number.
    """
    vault: ClaimExistingVault | ClaimNewVault
    """
    { id }: a vault you can use, and for a machine one you manage. { new: true }: a new vault named after the agent, which you manage.
    """


class ClaimedSignup(Model):
    claimed_as: Annotated[
        Annotated[Literal["machine", "device"], OpenEnum], Field(alias="claimedAs")
    ]
    id: str
    identity: SignupIdentity
    manages: bool
    organization_id: Annotated[str, Field(alias="organizationId")]
    replace_key: Annotated[bool, Field(alias="replaceKey")]
    """
    true: you picked the other kind than the agent said. It swaps its key by itself the next time it looks.
    """
    services: list[SignupService]
    """
    What the agent asked for, each asked or connected.
    """
    status: Literal["claimed"] = "claimed"
    vault_id: Annotated[str, Field(alias="vaultId")]


class ConnectBitwarden(Model):
    pairing_code: Annotated[str, Field(alias="pairingCode", repr=False, exclude=True)]
    """
    The code `aac listen --psk` prints on the machine that runs the Bitwarden listener.
    """
    provider: Literal["bitwarden"] = "bitwarden"


class ConnectFields(Model):
    fields: dict[str, str]
    """
    The form's field names with what the connection holds for them, for example accessKeyId and region. Only fields the app fills in again, and never a secret one. Empty for a key, and for an app with no such field.
    """


class ConnectOnePassword(Model):
    provider: Literal["onepassword"] = "onepassword"
    service_account_token: Annotated[
        str, Field(alias="serviceAccountToken", repr=False, exclude=True)
    ]
    """
    A 1Password service account token. Never shown again.
    """


class ConnectSourceBody(RootModel[ConnectOnePassword | ConnectBitwarden]):
    root: ConnectOnePassword | ConnectBitwarden


class ConnectionTarget(Model):
    connection_id: Annotated[str, Field(alias="connectionId")]
    kind: Literal["connection"] = "connection"
    tools: list[str] | None = None


class Counts(Model):
    service_vaults: Annotated[int, Field(alias="serviceVaults")]
    """
    How many of those vaults hold at least one live service.
    """
    services: int
    """
    Live services in those vaults. Deleted services are not counted.
    """
    sessions: int
    """
    The agent sessions on those vaults that are not over (live or paused).
    """
    shared_vaults: Annotated[int, Field(alias="sharedVaults")]
    """
    Of those, the ones more than one person, or a group, can use.
    """
    vaults: int
    """
    The vaults you can use.
    """


class CreateAuthKey(Model):
    name: str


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


class CreateMachine(Model):
    description: str | None = None
    name: str


class CreatedOrganization(Model):
    organization: Organization
    vault_id: Annotated[str, Field(alias="vaultId")]
    """
    The new organization's first vault.
    """


class Device(Model):
    agent_kind: Annotated[str | None, Field(alias="agentKind")]
    """
    Which agent ran onecli login or onecli signup (claude, codex, ...), as the CLI said. A label only. null when signed out, or unknown.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    current: bool
    """
    true: this call is made with this device's key.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. When its key ends. null when signed out.
    """
    id: str
    last_used_at: Annotated[str | None, Field(alias="lastUsedAt")]
    """
    ISO 8601, to the minute. null: never used.
    """
    live_session_count: Annotated[int, Field(alias="liveSessionCount")]
    """
    The agent sessions it started that are not over.
    """
    manages: bool | None
    """
    true: its key may manage, as its person. false: it only starts agent sessions (onecli login --use-only). null when signed out.
    """
    name: str
    organization: DeviceOrganization
    signed_in_at: Annotated[str | None, Field(alias="signedInAt")]
    """
    ISO 8601. When its key was made. null when signed out.
    """
    status: Annotated[Literal["signed_in", "signed_out", "paused"], OpenEnum]
    """
    signed_in: it holds a live device key. signed_out: its key ran out or was replaced; the agent sessions it started run until they end or the device is signed out, and onecli login on it signs it in again. paused: paused before devices could no longer be paused; sign it out.
    """


class DeviceOrganization(Model):
    id: str
    name: str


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
        ],
        OpenEnum,
    ]
    details: list[ErrorDetail]
    doc_url: Annotated[str | None, Field(alias="docUrl")] = None
    """
    A page that says what to do next. On a 401: how an agent gets an agent session.
    """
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


class IdentitySelf(Model):
    identity: IdentitySelfIdentity
    key: IdentitySelfKey
    """
    The key this call was made with: a machine's auth key, or a device key.
    """
    organization: IdentitySelfOrganization


class IdentitySelfIdentity(Model):
    id: str
    kind: Annotated[Literal["machine", "device"], OpenEnum]
    """
    machine: a machine identity, which belongs to one vault. device: a person's device, signed in by onecli login, which reaches what its person can use.
    """
    name: str
    vault_id: Annotated[str | None, Field(alias="vaultId")]
    """
    A machine's vault. null for a device.
    """


class IdentitySelfKey(Model):
    """
    The key this call was made with: a machine's auth key, or a device key.
    """

    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. null: a machine's key with no end, which stops after 90 days unused.
    """
    id: str
    name: str


class IdentitySelfOrganization(Model):
    id: str
    name: str
    slug: str | None


class Key(Model):
    auth_key_count: Annotated[int, Field(alias="authKeyCount")]
    """
    The live auth keys of machine identities this key made. Revoking the key leaves them working, unless revokeAuthKeys=true.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    created_via: Annotated[
        Annotated[Literal["dashboard", "api", "migrated"], OpenEnum], Field(alias="createdVia")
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
    key: Annotated[str, Field(repr=False, exclude=True)]
    """
    The key itself (oc_key_...). Shown here once. Store it now: it cannot be read again.
    """


class KeySource(Model):
    """
    Where the key reads its value. null: a value kept here, or an app.
    """

    label: list[str] | None
    """
    The names it was picked by, for display, for example ["Engineering", "OpenAI", "credential"]. null: none kept.
    """
    provider: str
    """
    The secret manager: onepassword or bitwarden.
    """
    ref: str
    """
    The item's reference, for example op://Engineering/OpenAI/credential or bw://<item id>/password. Never the value.
    """


class KeySourceWrite(Model):
    """
    Where the gateway reads the value instead of one kept here: an item in a secret manager connected to this vault. Needs vault manage.

    - `provider`: `onepassword` or `bitwarden`.
    - `ref`: for onepassword `op://vault/item/field` or `op://vault/item/section/field`; for bitwarden `bw://<item id>/password` or `bw://<item id>/username`. `GET /v2/sources/{id}/entries` lists them.
    - `label`: up to 4 names to show for it, for example the vault, item and field. Each is kept trimmed and cut to 200 characters (ending in …), and an empty one is left out.
    """

    label: list[str] | None = None
    provider: Annotated[Literal["onepassword", "bitwarden"], OpenEnum]
    ref: str


class LlmKeyCreate(Model):
    kind: Literal["llm_key"] = "llm_key"
    name: str | None = None
    """
    Left out, the API names the key by its kind and what its provider says of it: "Claude account (ada@example.com)" for a Claude subscription, "ChatGPT account (ada@example.com)" for a ChatGPT one, "Anthropic API key (Acme)" for an Anthropic API key (its organization), and "OpenAI API key" for an OpenAI one. When the provider says nothing, the kind alone ("Claude account"). When that name is taken, "Claude account (ada@example.com) 2" and so on. A name you send must be free.
    """
    provider: Annotated[Literal["anthropic", "openai"], OpenEnum]
    source: KeySourceWrite | None = None
    value: str | None = None
    """
    The key itself. Stored encrypted. No answer ever carries it back. Send this or source.
    """


class LlmKeyOrder(Model):
    custom: bool
    """
    true: the vault has a saved order. false: the default order (subscriptions first, then API keys, the vault's own before shared ones).
    """
    provider: Literal["anthropic"] = "anthropic"
    """
    The provider. anthropic only for now.
    """
    services: list[LlmKeyOrderService]
    """
    The provider's keys in this vault, first tried first.
    """


class LlmKeyOrderService(Model):
    enabled: bool
    """
    false: turned off. It keeps its place, and is skipped.
    """
    id: str
    """
    The service's id.
    """
    name: str
    plan: Annotated[Literal["subscription", "api_key"], OpenEnum]
    """
    subscription: a Claude plan signed in with OAuth. api_key: a paid API key.
    """
    shared: bool
    """
    true: an organization key shared with this vault.
    """


class LlmKeyOrderWrite(Model):
    service_ids: Annotated[list[str], Field(alias="serviceIds")]
    """
    Every key of the provider in this vault, each once, first tried first.
    """


class LlmKeyRest(Model):
    provider: Literal["anthropic"] = "anthropic"
    """
    The provider. anthropic only for now.
    """
    reason: (
        Annotated[
            Literal["plan_limit_reached", "rate_limited", "key_refused", "no_credit"], OpenEnum
        ]
        | None
    )
    """
    Why it rests. plan_limit_reached: a subscription's usage limit was reached, until the time the provider gave. rate_limited: an API key hit its rate limit. key_refused: the provider refused the key or its sign-in (expired or revoked). no_credit: an API key is out of credit. null: not known.
    """
    service_id: Annotated[str, Field(alias="serviceId")]
    """
    The service's id.
    """
    until: str
    """
    ISO 8601. When it wakes by itself and requests get it again.
    """


class LookUpSignup(Model):
    claim_token: Annotated[str, Field(alias="claimToken")]
    """
    The token in the fragment of the link the agent handed over.
    """


class Machine(Model):
    auth_key_count: Annotated[int, Field(alias="authKeyCount")]
    """
    Its auth keys that still work: not revoked, and not stopped by their end or by 90 days unused.
    """
    can_change: Annotated[bool, Field(alias="canChange")]
    """
    Whether you may rename, pause, turn on and delete it, and make and revoke its auth keys.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    created_by: Annotated[MachineCreatedBy, Field(alias="createdBy")]
    """
    Names only: never a key's id.
    """
    description: str | None
    id: str
    last_used_at: Annotated[str | None, Field(alias="lastUsedAt")]
    """
    ISO 8601, to the minute. null: never used.
    """
    live_session_count: Annotated[int, Field(alias="liveSessionCount")]
    """
    The agent sessions it started that are not over.
    """
    name: str
    paused: bool
    """
    true: a person paused it. Its auth keys are refused and its agent sessions are paused, until it is turned on again.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]
    """
    The vault it belongs to.
    """


class MachineCreatedBy(Model):
    """
    Names only: never a key's id.
    """

    key_name: Annotated[str | None, Field(alias="keyName")]
    """
    The name of the API key that made it. null: a person made it in the dashboard.
    """
    left: bool
    """
    true: the person who made it is no longer an active member. The machine works on: it belongs to its vault, not to them.
    """
    person: str | None
    """
    The name of who made it, or their email. null: the account is gone.
    """


class McpApp(Model):
    id: Annotated[Literal["chatgpt", "claude", "claude-code", "codex", "vscode", "other"], OpenEnum]
    """
    Which chat app. other: an app OneCLI does not know, named by the host of its client id.
    """
    name: str
    """
    The app's name. For other: the host of its client id, the one thing about it that is proved.
    """


class McpAuthorization(Model):
    app: McpApp
    claimed_name: Annotated[str | None, Field(alias="claimedName")]
    """
    The name an app OneCLI does not know gives itself. Its own claim: show it as plain text beside app.name. null for an app OneCLI knows.
    """
    expires_at: Annotated[str, Field(alias="expiresAt")]
    """
    ISO 8601. After this the request cannot be decided.
    """
    id: str
    return_host: Annotated[str, Field(alias="returnHost")]
    """
    The host the person is sent back to once they decide.
    """
    vault_id: Annotated[str | None, Field(alias="vaultId")]
    """
    Set when the app connected to one vault's own address: it can be approved for that vault only. null: the person picks a vault.
    """


class McpAuthorizationApprove(Model):
    decision: Literal["approve"] = "approve"
    expires_at: Annotated[str | None, Field(alias="expiresAt")] = None
    """
    ISO 8601. When the session stops. 5 minutes to 90 days ahead.
    """
    expires_in: Annotated[int | None, Field(alias="expiresIn")] = None
    """
    How long the session runs, in seconds from now. 5 minutes to 90 days.
    """
    no_expiry: Annotated[Literal[True] | None, Field(alias="noExpiry")] = None
    """
    true: the session runs until someone ends it.
    """
    services: Literal["all"] | list[str]
    """
    The services the session may use: their ids, or "all" for every service the vault has now, its own and the ones shared with it. A service added to the vault later is not in the session. An id that is not a live service of the vault: 404, and nothing is started.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]
    """
    The vault the app may use. One you can use, in the organization of this call.
    """


class McpAuthorizationDecided(Model):
    redirect_to: Annotated[str, Field(alias="redirectTo")]
    """
    Where to send the person's browser now: the app's own return address, with the answer on it. After an approval it carries a code that works once, for a minute.
    """


class McpAuthorizationDeny(Model):
    decision: Literal["deny"] = "deny"


class McpAuthorizationDecision(RootModel[McpAuthorizationApprove | McpAuthorizationDeny]):
    root: McpAuthorizationApprove | McpAuthorizationDeny
    """
    approve: let the app use one vault, for the services and until the end you choose. Send at most one of expiresIn, expiresAt and noExpiry. None: 30 days. deny: refuse the app.
    """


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


class NewAuthKey(AuthKey):
    key: Annotated[str, Field(repr=False, exclude=True)]
    """
    The auth key itself (oc_auth_...). Shown here once. Store it now: it cannot be read again.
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
    vault_connections: Annotated[int, Field(alias="vaultConnections")]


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


class OrgMcpApp(Model):
    allowed: bool
    """
    Whether the app may connect to this organization's vaults.
    """
    id: Annotated[Literal["chatgpt", "claude", "claude-code", "codex", "vscode", "other"], OpenEnum]
    """
    Which chat app. other: an app OneCLI does not know, named by the host of its client id.
    """
    name: str
    """
    The app's name. For other: Other apps.
    """


class OrgMcpAppChange(OrgMcpApp):
    ended_session_count: Annotated[int, Field(alias="endedSessionCount")]
    """
    Agent sessions the app had started that this change ended. 0 when the app was turned on, or was off already.
    """


class OrgMcpAppSwitch(Model):
    allowed: bool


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
        Annotated[Literal["organization", "vault"], OpenEnum] | None, Field(alias="connectionScope")
    ]
    """
    The level the target reaches: the organization's services, or the vault's.
    """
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
    type: Annotated[Literal["user", "group", "vault"], OpenEnum]


class OrgRuleNetworkTarget(Model):
    host_pattern: Annotated[str, Field(alias="hostPattern")]
    kind: Literal["network"] = "network"
    method: str | None
    path_pattern: Annotated[str | None, Field(alias="pathPattern")]


class OrgRuleSecretTarget(Model):
    kind: Literal["secret"] = "secret"
    secret_id: Annotated[str | None, Field(alias="secretId")]
    secret_scope: Annotated[
        Annotated[Literal["organization", "vault"], OpenEnum] | None, Field(alias="secretScope")
    ]
    """
    The level the target reaches: the organization's services, or the vault's.
    """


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


class OwnService(Model):
    allows: list[Annotated[Literal["read", "write"], OpenEnum]]
    """
    What you may do with the service: read, write, both, or nothing (empty).
    """
    app: str | None
    """
    The app or LLM provider, for example github or anthropic. null for a plain API key.
    """
    example: str | None
    """
    A ready call through the gateway, with your token named by its variable. null when the service names no single host.
    """
    hosts: list[str]
    """
    The hosts the gateway uses this service for.
    """
    id: str
    kind: Annotated[Literal["app", "api_key", "llm_key"], OpenEnum]
    name: str
    needs_approval: Annotated[bool, Field(alias="needsApproval")]
    """
    Some of what it allows waits for a person to approve the call.
    """
    state: Annotated[Literal["working", "needs_reconnecting"], OpenEnum]
    """
    working, or needs_reconnecting: a person must sign in to the app again, or connect it again.
    """


class PathRegexInjection(Model):
    path_regex: Annotated[str, Field(alias="pathRegex")]
    path_replacement: Annotated[str, Field(alias="pathReplacement")]


class PathTemplateInjection(Model):
    path_template: Annotated[str, Field(alias="pathTemplate")]


class PermissionLevelCounts(Model):
    """
    The app's tools that read, or those that write, counted by level. All zero for a key, which has no tools: its level is service.
    """

    allow: int
    """
    Tools always allowed.
    """
    ask: int
    """
    Tools that need approval.
    """
    never: int
    """
    Tools refused.
    """


class PermissionSummary(Model):
    allow: int
    """
    Tools always allowed.
    """
    ask: int
    """
    Tools that need approval.
    """
    exhaustive: bool
    """
    true: the app's tools are every request it can make (a database), so otherReads and otherWrites decide no request. false: a request outside the tools gets one of those two levels.
    """
    never: int
    """
    Tools refused.
    """
    other_reads: Annotated[
        Annotated[Literal["allow", "ask", "never"], OpenEnum] | None, Field(alias="otherReads")
    ]
    """
    The level of a GET or HEAD request that is none of the app's tools. On a key it is the same as service. On an app that takes one level it is too, from its next save: permissions stored before can still hold two. null: not set.
    """
    other_writes: Annotated[
        Annotated[Literal["allow", "ask", "never"], OpenEnum] | None, Field(alias="otherWrites")
    ]
    """
    The level of any other request that is none of the app's tools: create, update, delete. On a key, and on an app that takes one level, as for otherReads. null: not set.
    """
    read: PermissionLevelCounts
    service: Annotated[Literal["allow", "ask", "never"], OpenEnum] | None
    """
    allow: always allowed. ask: a person approves each call first. never, on a service: the service's credential is not given to the agent session's calls, and they are sent without it. never, on a tool: the tool is refused. A service at never with a tool above never: that tool works and every other call to the service is refused. null: not set. The gateway gives agent sessions nothing from the service until a level is set, and tells the agent permission_not_set.
    """
    write: PermissionLevelCounts


class QueryParamInjection(Model):
    param_format: Annotated[str | None, Field(alias="paramFormat")] = None
    param_name: Annotated[str, Field(alias="paramName")]


class RenameDevice(Model):
    name: str


class ReplaceServiceValue(Model):
    """
    Exactly one of value (a value kept here) and source (an item the gateway reads from a secret manager connected to the vault).
    """

    source: KeySourceWrite | None = None
    value: str | None = None
    """
    The key's new value. Stored encrypted. No answer ever carries it back. Send this or source.
    """


class SecretTarget(Model):
    kind: Literal["secret"] = "secret"
    secret_id: Annotated[str | None, Field(alias="secretId")] = None
    secret_scope: Annotated[
        Annotated[Literal["organization", "vault"], OpenEnum] | None, Field(alias="secretScope")
    ] = None
    """
    The level the target reaches: the organization's services, or the vault's.
    """


class Service(Model):
    allow_plain_http: Annotated[bool, Field(alias="allowPlainHttp")]
    """
    The gateway may send this service over plain http://. Off unless a person turns it on.
    """
    app: str | None
    """
    The app or LLM provider, for example github or anthropic. null for a plain API key.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    deleted_at: Annotated[str | None, Field(alias="deletedAt")]
    """
    ISO 8601. When it was deleted. null: a live service. A deleted service is listed only with deleted=true.
    """
    enabled: bool
    """
    Off: the gateway does not use the service for any agent session, whatever its permissions say. Requests to its hosts go out with no credential.
    """
    hosts: list[str]
    """
    The hosts the gateway uses this service for.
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
    ISO 8601. When a deleted service is destroyed for good, unless restored first. null: a live service.
    """
    rotated_at: Annotated[str, Field(alias="rotatedAt")]
    """
    ISO 8601. When the value was last set: made, given a new value, or refreshed by the gateway.
    """
    source: KeySource | None
    state: Annotated[Literal["ready", "reauth_required", "disconnected"], OpenEnum]
    """
    ready, reauth_required (the app must be signed in again) or disconnected.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]
    version: int
    """
    A key's current version, for If-Match on a change. 0 for an app, which has no versions.
    """


class ServiceCreate(RootModel[ApiKeyCreate | LlmKeyCreate | AppServiceCreate]):
    root: ApiKeyCreate | LlmKeyCreate | AppServiceCreate


class ServiceDetails(Service):
    added_by: Annotated[AddedBy | None, Field(alias="addedBy")]
    """
    Who added the key. null: an app, not known, or that person is no longer in the organization.
    """
    connected_with: Annotated[
        Annotated[Literal["api_key", "credentials_import"], OpenEnum] | None,
        Field(alias="connectedWith"),
    ]
    """
    The form an app was connected in: a pasted key (api_key) or account details (credentials_import). null: a key, an app that signed in, or one connected before this was recorded.
    """
    key_account: Annotated[str | None, Field(alias="keyAccount")]
    """
    The provider account an app's key belongs to, for AWS the account id. null: a key, or an app that records none.
    """
    key_id: Annotated[str | None, Field(alias="keyId")]
    """
    Which key an app holds, masked, for example AKIA...MPLE. Never the key. null: a key, or an app that records none.
    """
    key_user: Annotated[str | None, Field(alias="keyUser")]
    """
    The provider user an app's key belongs to, for AWS the IAM user's name. null: a key, or an app that records none.
    """
    sent_as: Annotated[str | None, Field(alias="sentAs")]
    """
    How the gateway sends a key, the value as dots: a header, a query parameter or a path. Built from the stored config, never from the value. null: an app, or not known.
    """


class ServiceMove(Model):
    vault_id: Annotated[str, Field(alias="vaultId")]


class ServiceOnOff(Model):
    enabled: bool


class ServicePermissions(Model):
    other_reads: Annotated[
        Annotated[Literal["allow", "ask", "never"], OpenEnum] | None, Field(alias="otherReads")
    ]
    """
    The level of a GET or HEAD request that is none of the app's tools. On a key it is the same as service. On an app that takes one level it is too, from its next save: permissions stored before can still hold two. null: not set.
    """
    other_split: Annotated[bool, Field(alias="otherSplit")]
    """
    Whether a save can set otherReads and otherWrites apart on this service. false: a key, an app with no tools, and an app where the method does not say what a request does (AWS, Salesforce, Vertex AI, a database).
    """
    other_writes: Annotated[
        Annotated[Literal["allow", "ask", "never"], OpenEnum] | None, Field(alias="otherWrites")
    ]
    """
    The level of any other request that is none of the app's tools: create, update, delete. On a key, and on an app that takes one level, as for otherReads. null: not set.
    """
    service: Annotated[Literal["allow", "ask", "never"], OpenEnum] | None
    """
    The service's own level. For an app whose otherReads and otherWrites differ, the stricter of the two.
    """
    tools: list[ToolPermission]
    """
    One row per tool of the app. Empty for a key.
    """


class ServicePermissionsWrite(Model):
    other_reads: Annotated[
        Annotated[Literal["allow", "ask", "never"], OpenEnum] | None, Field(alias="otherReads")
    ] = None
    """
    An app's level for a GET or HEAD request that is none of its tools. Left out: the same as service. 422 on a key, with service null, and when it differs from otherWrites on a service whose otherSplit is false.
    """
    other_writes: Annotated[
        Annotated[Literal["allow", "ask", "never"], OpenEnum] | None, Field(alias="otherWrites")
    ] = None
    """
    An app's level for any other request that is none of its tools. Left out: the same as service. 422 as for otherReads.
    """
    service: Annotated[Literal["allow", "ask", "never"], OpenEnum] | None
    """
    The service's own level, and the level of every tool the body does not name. null with no tools clears the permissions.
    """
    tools: list[ToolPermissionWrite] | None = None


class ServicePlainHttp(Model):
    allow_plain_http: Annotated[bool, Field(alias="allowPlainHttp")]


class ServiceRename(Model):
    name: str


class ServiceUpdate(RootModel[ServiceRename | ServiceMove | ServicePlainHttp | ServiceOnOff]):
    root: ServiceRename | ServiceMove | ServicePlainHttp | ServiceOnOff
    """
    Exactly one of name (rename), vaultId (move a key to another vault), allowPlainHttp (let the gateway send the service over plain http://) or enabled (turn the service on or off for agents).
    """


class ServiceVersion(Model):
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
    source: Annotated[Literal["inline", "onepassword", "bitwarden"], OpenEnum]
    """
    inline: a value kept here. Otherwise the secret manager whose item it read, when used.
    """
    version: int


class ServiceVersionRestored(Model):
    from_version: Annotated[int, Field(alias="fromVersion")]
    restored_created_at: Annotated[str, Field(alias="restoredCreatedAt")]
    """
    ISO 8601. When the restored version was first set. Older than the service's rotatedAt: an old value is back.
    """
    service: Service
    version: int
    """
    The new version.
    """


class SessionCheck(Model):
    app: SessionCheckApp | None
    """
    The app the call is for. null: no app is known for it.
    """
    approve_url: Annotated[str | None, Field(alias="approveUrl")]
    """
    With needs_approval: the page where a person approves or denies the call once you make it, the same address as approveUrl on GET /v2/agent-sessions/me. null for every other decision.
    """
    code: str | None
    """
    The error code the call itself would be answered with, when there is one. Three come with no_service, and service names the one they are about. not_in_session: the vault has the service and this session was not given it. Only a person can add it to the session, and then the same call works. permission_not_set: this session has the service, but what agents may do with it is not set on the vault. permission_never: this session has the service, and the vault is set to never give it to agents. For those two, only a person can change the permission, and then the same call works. A blocked call may carry a usage limit's code, or service_not_found when serviceId names none of your services for the call. null: none.
    """
    decision: Annotated[
        Literal["allowed", "blocked", "needs_approval", "no_service", "destination_refused"],
        OpenEnum,
    ]
    """
    allowed: it would be sent with your service. blocked: it would be refused, by a rule, by no rule allowing it, by a usage limit, because the app is not available to your vault, or because it is plain http and would carry a credential. reason says which. needs_approval: a person must approve it first. no_service: it would be sent with no credential, and code says why when the vault has a service for it (see code). With no code, the vault has nothing for it. destination_refused: the gateway does not send there.
    """
    reason: str
    """
    The decision in words, with what it could not take into account.
    """
    rule: SessionCheckRule | None
    """
    The rule that decided. null: no rule did, or the rule is set above your vault and does not block.
    """
    service: SessionCheckServiceId | None
    url: str | None
    """
    The link a person opens to fix it: add the app or a key to the vault, add the service to this session, set its permission, or review the rule that blocks. The same link the call's own error carries. Show it to your person as it is. null: nothing is for a person to fix. With needs_approval, approveUrl is where a person answers.
    """


class SessionCheckApp(Model):
    """
    The app the call is for. null: no app is known for it.
    """

    id: str
    name: str


class SessionCheckCall(Model):
    method: str
    """
    The HTTP method of the call you plan.
    """
    service_id: Annotated[str | None, Field(alias="serviceId")] = None
    """
    The service the call would name with its x-onecli-service-id header. Where more than one of your services could serve the call, the check uses this one. Leave it out for a call that names none.
    """
    url: str
    """
    The full address of the call you plan.
    """


class SessionCheckRule(Model):
    """
    The rule that decided. null: no rule did, or the rule is set above your vault and does not block.
    """

    id: str | None
    """
    null for a rule set above your vault.
    """
    name: str


class SessionCheckService(Model):
    service: str
    """
    An app id of the catalogue (gmail) or a host (api.stripe.com), instead of a call. The check asks about a call of that app's own, or about https://<host>/. Never a display name.
    """


class SessionCheckRequest(RootModel[SessionCheckCall | SessionCheckService]):
    root: SessionCheckCall | SessionCheckService
    """
    A call you plan ({ method, url, serviceId? }), or a service you need ({ service }).
    """


class SessionCheckServiceId(Model):
    """
    The service the call would use, by its id. With a code of not_in_session, permission_not_set or permission_never: the service that code is about. null: none.
    """

    id: str


class SessionCheckUnknown(Model):
    decision: Literal["unknown"] = "unknown"
    reason: str


class SessionGateway(Model):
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


class Signup(Model):
    claimed_as: Annotated[
        Annotated[Literal["machine", "device"], OpenEnum] | None, Field(alias="claimedAs")
    ]
    """
    What the claim made of you: device or machine. null before the claim.
    """
    claimed_at: Annotated[str | None, Field(alias="claimedAt")]
    """
    ISO 8601.
    """
    claimed_by: Annotated[str | None, Field(alias="claimedBy")]
    """
    Who claimed, masked (g***@example.com). Tell your person if it is not them.
    """
    computer: Annotated[Literal["person", "agent"], OpenEnum]
    """
    Whose computer you run on. person: your person's (their laptop): you become their device, with a device key. agent: your own (a chat app's machine, a server, CI): you become a machine on one vault, with an auth key that has no end while it is used and stops after 90 days unused.
    """
    email: str | None
    """
    The address the claim is bound to, masked. null: any signed-in person may claim, and after the claim.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. While unclaimed: when the account is deleted. null once claimed.
    """
    id: str
    identity: SignupIdentity
    manages: bool
    """
    true: your key may manage OneCLI as the person who claimed. false: it only starts agent sessions. Always false for a machine.
    """
    opened_at: Annotated[str | None, Field(alias="openedAt")]
    """
    ISO 8601. When the claim page was first opened. null: never.
    """
    organization_id: Annotated[str, Field(alias="organizationId")]
    """
    The organization your key works in now.
    """
    replace_key: Annotated[bool, Field(alias="replaceKey")]
    """
    true: your person picked the other kind on the claim page. Call POST /v2/signups/me/key, store the key it answers and drop this one (onecli does it by itself). Until then this key reads your sign-up and fetches that key, and nothing else.
    """
    services: list[SignupService]
    """
    What you asked for, each asked or connected.
    """
    status: Annotated[Literal["unclaimed", "claimed"], OpenEnum]
    """
    unclaimed: no person has claimed it. Your key starts agent sessions that reach the Test key's host only. claimed: a person approved you into their organization, and your key works there.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]
    """
    The vault to start agent sessions on now. It changes at the claim: never keep it in a script.
    """


class SignupAskedService(Model):
    kind: Annotated[Literal["app", "host"], OpenEnum]
    """
    app: an app of the catalogue. host: a bare host, to be shown as that host.
    """
    name: str
    """
    The app id of the catalogue, or the host.
    """


class SignupClaim(Model):
    claimed_at: Annotated[str | None, Field(alias="claimedAt")]
    """
    ISO 8601.
    """
    claimed_by: Annotated[str | None, Field(alias="claimedBy")]
    """
    Who claimed, masked. null: not claimed.
    """
    code: str
    """
    The code to compare with the one the agent printed. 8 letters in two groups of four.
    """
    computer: Annotated[Literal["person", "agent"], OpenEnum]
    """
    Whose computer you run on. person: your person's (their laptop): you become their device, with a device key. agent: your own (a chat app's machine, a server, CI): you become a machine on one vault, with an auth key that has no end while it is used and stops after 90 days unused.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    email: str | None
    """
    The address the claim is bound to, masked. null: any signed-in person may claim.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. When the link stops. null once claimed.
    """
    id: str
    kind: str | None
    """
    Which agent it says it is, in its own words. null: it did not say.
    """
    name: str | None
    """
    What the agent calls itself, in its own words: nothing checked it. null: it gave none.
    """
    services: list[SignupAskedService]
    """
    What the agent asked for.
    """
    status: Annotated[Literal["unclaimed", "claimed"], OpenEnum]
    use_only: Annotated[bool, Field(alias="useOnly")]
    """
    true: the agent asked for a key that only uses.
    """


class SignupIdentity(Model):
    """
    What your key belongs to now. It changes at the claim: never keep it in a script.
    """

    id: str
    kind: Annotated[Literal["machine", "device"], OpenEnum]
    """
    device: a person's device. machine: a vault's machine.
    """
    name: str


class SignupKey(Model):
    key: Annotated[str, Field(repr=False, exclude=True)]
    """
    Your key: oc_device_... on your person's computer, oc_auth_... on your own. Shown here once. Store it now (onecli does) and never print it: it cannot be read again.
    """


class SignupService(Model):
    kind: Annotated[Literal["app", "host"], OpenEnum]
    """
    app: an app of the catalogue. host: a bare host, to be shown as that host.
    """
    label: str
    """
    What a person calls it: the app's name (Gmail), or the host. Use it in a message to your person.
    """
    name: str
    """
    The app id of the catalogue, or the host.
    """
    state: Annotated[Literal["asked", "connected"], OpenEnum]
    """
    connected: the vault this sign-up works in has it now. asked: not yet.
    """


class SignupUnknownService(Model):
    closest: list[str]
    """
    Up to 3 app ids of the catalogue that are close to it.
    """
    name: str
    """
    The name as you gave it.
    """


class Source(Model):
    capabilities: SourceCapabilities
    """
    How a person finds an item in it.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    id: str
    last_connected_at: Annotated[str | None, Field(alias="lastConnectedAt")]
    """
    ISO 8601. null: not recorded.
    """
    name: str | None
    """
    The name the secret manager gave, when it gave one.
    """
    provider: str
    """
    The secret manager, for example onepassword.
    """
    sessions_can_list: Annotated[bool, Field(alias="sessionsCanList", deprecated=True)]
    """
    Deprecated, always false: secret managers are no longer added to sessions. A key points at an item instead.
    """
    status: str
    """
    The connection's state, as the gateway wrote it. Usually "paired": disconnecting removes the row.
    """
    used_by: Annotated[int, Field(alias="usedBy")]
    """
    How many keys of this vault read their value from this provider.
    """


class SourceCapabilities(Model):
    """
    How a person finds an item in it.
    """

    browse: bool
    """
    true: its entries can be listed level by level.
    """
    search: bool
    """
    true: an item is found by a website.
    """


class SourceCheck(Model):
    found: Literal[True] = True


class SourceDetails(Source):
    live: SourceLive


class SourceEntry(Model):
    detail: str | None
    """
    More about it: an item's category, a field's type, or the username and site Bitwarden found.
    """
    id: str
    """
    Pass as ?parent= to list what is under it.
    """
    kind: Annotated[Literal["folder", "item", "field"], OpenEnum]
    name: str
    ref: str | None
    """
    For a field: the reference a key points at. null for a folder or an item.
    """


class SourceLive(Model):
    connected: bool
    problem: Annotated[Literal["unavailable", "listener_offline", "rejected"], OpenEnum] | None
    """
    Why it does not work now. unavailable: the secret manager or the gateway cannot be reached. listener_offline: the paired listener is not running. rejected: the secret manager refused the stored connection. null: no problem.
    """


class StartAgentSession(Model):
    """
    Send exactly one of vaultId and vaultName (a machine may send neither). Send at most one of expiresIn, expiresAt and noExpiry. None: the session runs for 1 hour.
    """

    expires_at: Annotated[str | None, Field(alias="expiresAt")] = None
    """
    ISO 8601. When the session stops. 5 minutes to 90 days ahead.
    """
    expires_in: Annotated[int | None, Field(alias="expiresIn")] = None
    """
    How long the session runs, in seconds from now. 5 minutes to 90 days.
    """
    kind: str | None = None
    """
    Which agent this is: a short lowercase label such as claude, codex or cursor. It never decides access.
    """
    name: str | None = None
    """
    1 to 64 characters. Another session may have the same name. Unset: the server names it from its kind or runtime and 4 hex characters.
    """
    no_expiry: Annotated[Literal[True] | None, Field(alias="noExpiry")] = None
    """
    true: the session runs until someone ends it.
    """
    provider: str | None = None
    """
    Where the agent runs: a short lowercase label. It never decides access.
    """
    runtime: str | None = None
    """
    What the agent runs on, for example docker or macos. A label.
    """
    services: Literal["all"] | list[str]
    """
    The services the session may use: their ids, or "all" for every service the vault has now, its own and the ones shared with it. A service added to the vault later is not in the session. An id that is not a live service of the vault: 404, and nothing is started.
    """
    source_ids: Annotated[list[str] | None, Field(alias="sourceIds", deprecated=True)] = None
    """
    Deprecated: secret managers are no longer added to sessions. Point a key at an item instead. Unset or an empty list only: any id answers 422 with details[0].issue source_not_listable.
    """
    vault_id: Annotated[str | None, Field(alias="vaultId")] = None
    """
    The vault the session is on, by id. One you can use. Send this or vaultName. Only a machine may leave both out: the session is then on its own vault.
    """
    vault_name: Annotated[str | None, Field(alias="vaultName")] = None
    """
    The vault by its name, any case, among the vaults you can use. Send this or vaultId. Two vaults of that name: 409. A name that none of the vaults you can use has: 404, whether or not another vault has it.
    """


class StartSignup(Model):
    computer: Annotated[Literal["person", "agent"], OpenEnum]
    """
    Whose computer you run on. person: your person's (their laptop): you become their device, with a device key. agent: your own (a chat app's machine, a server, CI): you become a machine on one vault, with an auth key that has no end while it is used and stops after 90 days unused.
    """
    email: str | None = None
    """
    Your person's address, only if they gave it to you. Then only a sign-in with this address can claim, and OneCLI sends it one mail. Never guess it.
    """
    kind: str | None = None
    """
    Which agent you are: a short lowercase label such as claude, codex or cursor. It never decides access.
    """
    name: str | None = None
    """
    What you are called, 1 to 64 characters, with no control or invisible characters. Your person sees it as your own words. Unset: the server picks one.
    """
    services: list[str] | None = None
    """
    What you need your person to connect: app ids of the catalogue, or hosts. At most 20. A name that is neither comes back under unknownServices and never fails the call.
    """
    use_only: Annotated[bool | None, Field(alias="useOnly")] = None
    """
    Only with computer person. true: after the claim your key still only starts agent sessions. Unset or false: your person may let it manage OneCLI as them, which is their choice on the claim page.
    """


class StartedAgentSession(Model):
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    ended_at: Annotated[str | None, Field(alias="endedAt")]
    """
    ISO 8601. When it was ended. null: it was not.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. When the session stops by itself. null: it runs until someone ends it.
    """
    gateway: SessionGateway
    id: str
    kind: str | None
    """
    Which agent this is, as it said itself: a short lowercase label such as claude, codex or cursor. It never decides access. null: not known.
    """
    last_used_at: Annotated[str | None, Field(alias="lastUsedAt")]
    """
    ISO 8601. When the gateway last checked its token, to the minute. null: never used.
    """
    name: str
    """
    A label for a person to read. Another session may have the same name: a session is found by its id.
    """
    provider: str | None
    """
    Where the agent runs: a short lowercase label. It never decides access. null: not known.
    """
    request_count: Annotated[int, Field(alias="requestCount")]
    """
    How many requests the session has sent through the gateway since it started, whatever was decided: allowed, blocked, held for approval or rate limited. Counted up to 1000: see requestCountCapped.
    """
    request_count_capped: Annotated[bool, Field(alias="requestCountCapped")]
    """
    true: the session sent more than requestCount (1000), and a person reads it as 1,000+.
    """
    runtime: str | None
    """
    What the agent runs on, for example docker or macos. A label. null: not known.
    """
    service_count: Annotated[int, Field(alias="serviceCount")]
    """
    How many services the session may use: the length of services.
    """
    services: list[AgentSessionService]
    """
    What the session may use, by name. Never a value.
    """
    started_by: Annotated[AgentSessionStartedBy, Field(alias="startedBy")]
    status: Annotated[Literal["live", "paused", "expired", "ended"], OpenEnum]
    """
    live: its token works. paused: it is not over, but its token does not work now, because what started it cannot use this vault now: the person can no longer use it, or the identity is paused (startedBy.identity.paused). It works again by itself when that changes, and until then it can still be renamed, changed and ended. In words for a person: "Paused: <name> can no longer use this vault. It works again when they can." expired: its end date has passed. ended: someone ended it, its key was revoked, or its identity was deleted. An expired or ended session stays listed for 30 days.
    """
    token: Annotated[str, Field(repr=False, exclude=True)]
    """
    The session's token (oc_agent_...). Shown here once. Store it now: it cannot be read again.
    """
    vault: AgentSessionVault
    vault_id: Annotated[str, Field(alias="vaultId")]


class StartedSignup(Model):
    claim_url: Annotated[str, Field(alias="claimUrl", repr=False, exclude=True)]
    """
    The link for your person. Shown here once. Whoever opens it and signs in can approve you into their own organization, so give it to your person only, and never put it in a log.
    """
    claimed_as: Annotated[
        Annotated[Literal["machine", "device"], OpenEnum] | None, Field(alias="claimedAs")
    ]
    """
    What the claim made of you: device or machine. null before the claim.
    """
    claimed_at: Annotated[str | None, Field(alias="claimedAt")]
    """
    ISO 8601.
    """
    claimed_by: Annotated[str | None, Field(alias="claimedBy")]
    """
    Who claimed, masked (g***@example.com). Tell your person if it is not them.
    """
    code: Annotated[str, Field(repr=False, exclude=True)]
    """
    Always show this to your person, next to the link. The page shows it for them to compare, and asks for it when they came by mail. 8 letters in two groups of four.
    """
    computer: Annotated[Literal["person", "agent"], OpenEnum]
    """
    Whose computer you run on. person: your person's (their laptop): you become their device, with a device key. agent: your own (a chat app's machine, a server, CI): you become a machine on one vault, with an auth key that has no end while it is used and stops after 90 days unused.
    """
    email: str | None
    """
    The address the claim is bound to, masked. null: any signed-in person may claim, and after the claim.
    """
    expires_at: Annotated[str | None, Field(alias="expiresAt")]
    """
    ISO 8601. While unclaimed: when the account is deleted. null once claimed.
    """
    id: str
    identity: SignupIdentity
    key: Annotated[str, Field(repr=False, exclude=True)]
    """
    Your key: oc_device_... on your person's computer, oc_auth_... on your own. Shown here once. Store it now (onecli does) and never print it: it cannot be read again.
    """
    mail: Annotated[Literal["sent", "not_sent", "none"], OpenEnum]
    """
    sent: OneCLI mailed your person a link, and the page behind it asks for the code, so always show the code. not_sent: no mail went out (this server sends none, a limit was reached, or the address takes none): hand the link over yourself. none: you gave no address.
    """
    manages: bool
    """
    true: your key may manage OneCLI as the person who claimed. false: it only starts agent sessions. Always false for a machine.
    """
    opened_at: Annotated[str | None, Field(alias="openedAt")]
    """
    ISO 8601. When the claim page was first opened. null: never.
    """
    organization_id: Annotated[str, Field(alias="organizationId")]
    """
    The organization your key works in now.
    """
    replace_key: Annotated[bool, Field(alias="replaceKey")]
    """
    true: your person picked the other kind on the claim page. Call POST /v2/signups/me/key, store the key it answers and drop this one (onecli does it by itself). Until then this key reads your sign-up and fetches that key, and nothing else.
    """
    services: list[SignupService]
    """
    What you asked for, each asked or connected.
    """
    status: Annotated[Literal["unclaimed", "claimed"], OpenEnum]
    """
    unclaimed: no person has claimed it. Your key starts agent sessions that reach the Test key's host only. claimed: a person approved you into their organization, and your key works there.
    """
    unknown_services: Annotated[list[SignupUnknownService], Field(alias="unknownServices")]
    """
    The names that are no app of the catalogue and no host. They are not kept.
    """
    vault_id: Annotated[str, Field(alias="vaultId")]
    """
    The vault to start agent sessions on now. It changes at the claim: never keep it in a script.
    """


class ToolPermission(Model):
    class_: Annotated[Annotated[Literal["read", "write"], OpenEnum], Field(alias="class")]
    description: str
    """
    What the tool does, from the app's catalog. Empty when the catalog has none.
    """
    level: Annotated[Literal["allow", "ask", "never"], OpenEnum] | None
    """
    allow: always allowed. ask: a person approves each call first. never, on a service: the service's credential is not given to the agent session's calls, and they are sent without it. never, on a tool: the tool is refused. A service at never with a tool above never: that tool works and every other call to the service is refused. null: not set. The gateway gives agent sessions nothing from the service until a level is set, and tells the agent permission_not_set.
    """
    name: str
    """
    Human label from the app's catalog, e.g. "Search messages". The tool id when the catalog has none.
    """
    tool: str


class ToolPermissionWrite(Model):
    level: Annotated[Literal["allow", "ask", "never"], OpenEnum]
    tool: str


class UpdateMachine(Model):
    description: str | None = None
    """
    null or empty: no description.
    """
    name: str | None = None
    paused: bool | None = None
    """
    true: pause it. false: turn it on again.
    """


class Usage(Model):
    by_day: Annotated[list[UsageByDayItem], Field(alias="byDay")]
    """
    One entry per day, oldest first, today last. A day with no request is there with 0.
    """
    by_result: Annotated[list[UsageByResultItem], Field(alias="byResult")]
    by_service: Annotated[list[UsageByServiceItem], Field(alias="byService")]
    """
    Today's (UTC) most used services, at most 5, most first. Only live services in vaults you can use now. A request counts once for each service it used.
    """
    by_session: Annotated[list[UsageBySessionItem], Field(alias="bySession")]
    """
    The busiest agent sessions of the span, at most 50, busiest first, ties by id. A session past the 50 is not listed: its requests are still in total and in the other counts.
    """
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


class UsageByResultItem(Model):
    count: int
    result: Annotated[Literal["allowed", "blocked", "approval", "rate_limited"], OpenEnum] | None
    """
    null: older rows, written before this was kept.
    """


class UsageByServiceItem(Model):
    count: int
    name: str
    service_id: Annotated[str, Field(alias="serviceId")]


class UsageBySessionItem(Model):
    count: int
    session_id: Annotated[str, Field(alias="sessionId")]
    session_name: Annotated[str | None, Field(alias="sessionName")]
    """
    null: the session was deleted since.
    """


class UsageByVaultItem(Model):
    count: int
    vault_id: Annotated[str, Field(alias="vaultId")]


class UserRuleIdentity(Model):
    id: str
    type: Literal["user"] = "user"


class Vault(Model):
    can_manage: Annotated[bool, Field(alias="canManage")]
    """
    Whether you may rename, delete and share this vault. false: you can use it and its services, and a person who manages it makes the changes.
    """
    color: Annotated[Literal["navy", "steel", "plum", "wine", "clay", "ink"], OpenEnum]
    """
    The colour of the vault's default tile, drawn with its first letter when it has no image. Picked when the vault is made: the one this organization's vaults use least. It does not change when the vault is renamed.
    """
    created_at: Annotated[str, Field(alias="createdAt")]
    """
    ISO 8601.
    """
    created_by_you: Annotated[bool, Field(alias="createdByYou")]
    """
    Whether you made this vault. false for an identity.
    """
    id: str
    last_used_at: Annotated[str | None, Field(alias="lastUsedAt")]
    """
    ISO 8601. The newest use of any service in the vault that is not deleted. null: never used.
    """
    logo_url: Annotated[str | None, Field(alias="logoUrl")]
    """
    The URL of the vault's image, drawn in place of its lock or initials. It needs no credential, and changes on every upload. null: it has none.
    """
    mcp_url: Annotated[str, Field(alias="mcpUrl")]
    """
    The vault's own MCP address. A chat app that connects to it is approved for this vault and no other.
    """
    member_count: Annotated[int, Field(alias="memberCount")]
    """
    How many people can use the vault, counting past the 5 listed.
    """
    members: list[VaultMember]
    """
    The first few people who can use the vault, oldest access first: the people it is shared with and the members of groups it is shared with. At most 5.
    """
    name: str
    needs_attention: Annotated[bool, Field(alias="needsAttention")]
    """
    true when one of the vault's apps must be signed in to again: agent sessions cannot use that service until a person reconnects it.
    """
    needs_attention_since: Annotated[str | None, Field(alias="needsAttentionSince")]
    """
    ISO 8601. When the newest of those apps stopped accepting its sign-in. null while needsAttention is false.
    """
    service_count: Annotated[int, Field(alias="serviceCount")]
    session_count: Annotated[int, Field(alias="sessionCount")]
    """
    The vault's agent sessions that are not over (live or paused).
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


class VaultRequestedServices(Model):
    services: list[VaultRequestedServicesService]
    """
    Newest first, each name once, at most 100. What the vault has by now is left out.
    """


class VaultRequestedServicesService(Model):
    kind: Annotated[Literal["app", "host"], OpenEnum]
    """
    app: an app of the catalogue. host: a bare host, to be shown as that host.
    """
    name: str
    """
    The app id of the catalogue, or the host.
    """
    requested_at: Annotated[str, Field(alias="requestedAt")]
    """
    ISO 8601. When the agent's sign-up was claimed.
    """


class VaultRuleIdentity(Model):
    id: str
    """
    A vault's id.
    """
    type: Literal["vault"] = "vault"


class VerifySignup(Model):
    code: str
    """
    The code the agent showed, with or without its dash.
    """


def _rebuild_all() -> None:
    for value in list(globals().values()):
        if isinstance(value, type) and issubclass(value, Model) and value is not Model:
            value.model_rebuild()


_rebuild_all()
