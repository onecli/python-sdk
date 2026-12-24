"""The names the package exports, pinned: a new one or a lost one fails here."""

from __future__ import annotations

import onecli
from onecli import gateway

# The three parts, their sync and async forms, what they return, the errors, and the
# few constants a caller needs.
EXPORTS = [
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
    "AuthKeys",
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


def test_the_package_exports_exactly_these_names() -> None:
    assert sorted(onecli.__all__) == sorted(EXPORTS)
    assert len(set(onecli.__all__)) == len(onecli.__all__)


def test_every_exported_name_is_there() -> None:
    for module in (onecli, onecli.types, gateway):
        assert [name for name in module.__all__ if not hasattr(module, name)] == []


def test_every_sync_class_has_its_async_twin_with_the_same_public_names() -> None:
    twins = [name for name in EXPORTS if f"Async{name}" in EXPORTS]
    assert len(twins) == 19

    def public(cls: object) -> list[str]:
        return sorted(name for name in dir(cls) if not name.startswith("_"))

    # The async form closes with aclose and is held with `async with`.
    renamed = {"aclose": "close"}
    for name in twins:
        sync, twin = getattr(onecli, name), getattr(onecli, f"Async{name}")
        assert public(sync) == sorted(renamed.get(n, n) for n in public(twin)), name


def test_every_error_of_the_package_is_a_onecli_error() -> None:
    assert issubclass(onecli.OneCLIRequestError, onecli.OneCLIError)
    assert issubclass(onecli.OneCLIApiError, onecli.OneCLIRequestError)


def test_every_gateway_body_type_is_exported_from_its_module() -> None:
    bodies = sorted(name for name in vars(gateway) if name.endswith("Error") and name[0].isupper())
    assert [name for name in bodies if name not in gateway.__all__] == []
