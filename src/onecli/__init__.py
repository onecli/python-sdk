"""The OneCLI SDK for Python.

``OneCLI`` (and ``AsyncOneCLI``) is the owner part, made with a managing key:
it manages vaults, their items, agents and approvals. ``OneCLI.agent()`` is
the agent part, made with an agent's credential: it sees the items of its own
vault, never a value. ``OneCLI.connect()`` connects an agent with a vault's
connect token, and ``OneCLI.sign_up()`` asks a person to connect one, with no
key at all.

The API's shapes are in :mod:`onecli.types`; the gateway's error bodies are in
:mod:`onecli.gateway`.
"""

from onecli import gateway, types
from onecli._async._client import AsyncOneCLI, AsyncOneCLIAgent
from onecli._async._connected_agent import AsyncConnectedAgent
from onecli._async._resources import (
    AsyncActivities,
    AsyncAgents,
    AsyncApprovals,
    AsyncConnectTokens,
    AsyncItems,
    AsyncKeys,
    AsyncOneUseConnectTokens,
    AsyncOrgRules,
    AsyncVaults,
)
from onecli._async._signup import AsyncAgentSignup
from onecli._errors import OneCLIApiError, OneCLIError, OneCLIRequestError
from onecli._keys import AGENT_PREFIX, CONNECT_PREFIX, MANAGING_PREFIX
from onecli._sandbox_agent import SandboxAgent
from onecli._sync._client import OneCLI, OneCLIAgent
from onecli._sync._connected_agent import ConnectedAgent
from onecli._sync._resources import (
    Activities,
    Agents,
    Approvals,
    ConnectTokens,
    Items,
    Keys,
    OneUseConnectTokens,
    OrgRules,
    Vaults,
)
from onecli._sync._signup import AgentSignup
from onecli._version import SDK_VERSION
from onecli._wire import CLIENT_HEADER, NOT_GIVEN, NotGiven, ResponseHook, ResponseInfo
from onecli.gateway import (
    CONNECTION_ID_HEADER,
    CONNECTIONS_HEADER,
    GatewayError,
    parse_gateway_error,
)

__version__ = SDK_VERSION

__all__ = [
    "AGENT_PREFIX",
    "CLIENT_HEADER",
    "CONNECTIONS_HEADER",
    "CONNECTION_ID_HEADER",
    "CONNECT_PREFIX",
    "MANAGING_PREFIX",
    "NOT_GIVEN",
    "SDK_VERSION",
    "Activities",
    "AgentSignup",
    "Agents",
    "Approvals",
    "AsyncActivities",
    "AsyncAgentSignup",
    "AsyncAgents",
    "AsyncApprovals",
    "AsyncConnectTokens",
    "AsyncConnectedAgent",
    "AsyncItems",
    "AsyncKeys",
    "AsyncOneCLI",
    "AsyncOneCLIAgent",
    "AsyncOneUseConnectTokens",
    "AsyncOrgRules",
    "AsyncVaults",
    "ConnectTokens",
    "ConnectedAgent",
    "GatewayError",
    "Items",
    "Keys",
    "NotGiven",
    "OneCLI",
    "OneCLIAgent",
    "OneCLIApiError",
    "OneCLIError",
    "OneCLIRequestError",
    "OneUseConnectTokens",
    "OrgRules",
    "ResponseHook",
    "ResponseInfo",
    "SandboxAgent",
    "Vaults",
    "__version__",
    "gateway",
    "parse_gateway_error",
    "types",
]
