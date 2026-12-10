"""The OneCLI SDK for Python.

``OneCLI`` (and ``AsyncOneCLI``) is the owner part, made with a managing key:
it manages vaults, their services, machines and their auth keys, agent
sessions, access requests and approvals. ``OneCLI.identity()`` is the identity
part, made with a machine's auth key or a device key: it starts agent
sessions and can manage nothing. ``OneCLI.agent_session()`` is an agent
session's own part, made with the session's token: it sees the services the
session was given, never a value, and asks a person for more.
``OneCLI.request_session()`` asks a person to start a session, with no key at
all.

The API's shapes are in :mod:`onecli.types`. The gateway's error bodies are in
:mod:`onecli.gateway`.
"""

from onecli import gateway, types
from onecli._async._agent_session import AsyncAgentSession, AsyncSandboxSession
from onecli._async._client import AsyncOneCLI, AsyncOneCLIAgentSession, AsyncOneCLIIdentity
from onecli._async._resources import (
    AsyncAccessRequests,
    AsyncActivities,
    AsyncAgentSessions,
    AsyncApprovals,
    AsyncAuthKeys,
    AsyncKeys,
    AsyncMachines,
    AsyncOrgRules,
    AsyncServiceReads,
    AsyncServices,
    AsyncVaultReads,
    AsyncVaults,
)
from onecli._async._session_request import AsyncAgentSessionRequest
from onecli._auth_key import CreatedAuthKey
from onecli._errors import OneCLIApiError, OneCLIError, OneCLIRequestError
from onecli._sync._agent_session import AgentSession, SandboxSession
from onecli._sync._client import OneCLI, OneCLIAgentSession, OneCLIIdentity
from onecli._sync._resources import (
    AccessRequests,
    Activities,
    AgentSessions,
    Approvals,
    AuthKeys,
    Keys,
    Machines,
    OrgRules,
    ServiceReads,
    Services,
    VaultReads,
    Vaults,
)
from onecli._sync._session_request import AgentSessionRequest
from onecli._tokens import TOKEN_PREFIXES
from onecli._version import SDK_VERSION
from onecli._wire import CLIENT_HEADER, NOT_GIVEN, NotGiven, ResponseHook, ResponseInfo
from onecli.gateway import (
    SERVICE_ID_HEADER,
    SERVICES_HEADER,
    GatewayError,
    parse_gateway_error,
)

__version__ = SDK_VERSION

__all__ = [
    "CLIENT_HEADER",
    "NOT_GIVEN",
    "SDK_VERSION",
    "SERVICES_HEADER",
    "SERVICE_ID_HEADER",
    "TOKEN_PREFIXES",
    "AccessRequests",
    "Activities",
    "AgentSession",
    "AgentSessionRequest",
    "AgentSessions",
    "Approvals",
    "AsyncAccessRequests",
    "AsyncActivities",
    "AsyncAgentSession",
    "AsyncAgentSessionRequest",
    "AsyncAgentSessions",
    "AsyncApprovals",
    "AsyncAuthKeys",
    "AsyncKeys",
    "AsyncMachines",
    "AsyncOneCLI",
    "AsyncOneCLIAgentSession",
    "AsyncOneCLIIdentity",
    "AsyncOrgRules",
    "AsyncSandboxSession",
    "AsyncServiceReads",
    "AsyncServices",
    "AsyncVaultReads",
    "AsyncVaults",
    "AuthKeys",
    "CreatedAuthKey",
    "GatewayError",
    "Keys",
    "Machines",
    "NotGiven",
    "OneCLI",
    "OneCLIAgentSession",
    "OneCLIApiError",
    "OneCLIError",
    "OneCLIIdentity",
    "OneCLIRequestError",
    "OrgRules",
    "ResponseHook",
    "ResponseInfo",
    "SandboxSession",
    "ServiceReads",
    "Services",
    "VaultReads",
    "Vaults",
    "__version__",
    "gateway",
    "parse_gateway_error",
    "types",
]
