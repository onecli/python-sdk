"""The OneCLI SDK for Python.

``OneCLI`` (and ``AsyncOneCLI``) is the owner part, made with a managing key:
it manages vaults, their services, machines and their auth keys, agent
sessions and approvals. ``OneCLI.identity()`` is the identity
part, made with a machine's auth key or a device key: it starts agent
sessions and can manage nothing. ``OneCLI.agent_session()`` is an agent
session's own part, made with the session's token: it sees the services the
session was given, never a value.
``OneCLI.signup()`` starts a sign-up with no key at all: a person claims it.

The API's shapes are in :mod:`onecli.types`. The gateway's error bodies are in
:mod:`onecli.gateway`.
"""

from onecli import gateway, types
from onecli._async._agent_session import AsyncAgentSession, AsyncSandboxSession
from onecli._async._client import AsyncOneCLI, AsyncOneCLIAgentSession, AsyncOneCLIIdentity
from onecli._async._resources import (
    AsyncActivities,
    AsyncAgentSessions,
    AsyncApprovals,
    AsyncAuthKeys,
    AsyncKeys,
    AsyncMachines,
    AsyncOrgMcpApps,
    AsyncOrgRules,
    AsyncServiceReads,
    AsyncServices,
    AsyncSources,
    AsyncVaultReads,
    AsyncVaults,
)
from onecli._async._signups import AsyncSignups
from onecli._auth_key import CreatedAuthKey
from onecli._errors import OneCLIApiError, OneCLIError, OneCLIRequestError
from onecli._signup import SignupKey, StartedSignup
from onecli._sync._agent_session import AgentSession, SandboxSession
from onecli._sync._client import OneCLI, OneCLIAgentSession, OneCLIIdentity
from onecli._sync._resources import (
    Activities,
    AgentSessions,
    Approvals,
    AuthKeys,
    Keys,
    Machines,
    OrgMcpApps,
    OrgRules,
    ServiceReads,
    Services,
    Sources,
    VaultReads,
    Vaults,
)
from onecli._sync._signups import Signups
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
    "Activities",
    "AgentSession",
    "AgentSessions",
    "Approvals",
    "AsyncActivities",
    "AsyncAgentSession",
    "AsyncAgentSessions",
    "AsyncApprovals",
    "AsyncAuthKeys",
    "AsyncKeys",
    "AsyncMachines",
    "AsyncOneCLI",
    "AsyncOneCLIAgentSession",
    "AsyncOneCLIIdentity",
    "AsyncOrgMcpApps",
    "AsyncOrgRules",
    "AsyncSandboxSession",
    "AsyncServiceReads",
    "AsyncServices",
    "AsyncSignups",
    "AsyncSources",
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
    "OrgMcpApps",
    "OrgRules",
    "ResponseHook",
    "ResponseInfo",
    "SandboxSession",
    "ServiceReads",
    "Services",
    "SignupKey",
    "Signups",
    "Sources",
    "StartedSignup",
    "VaultReads",
    "Vaults",
    "__version__",
    "gateway",
    "parse_gateway_error",
    "types",
]
