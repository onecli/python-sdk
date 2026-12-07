"""An agent whose credential you hold, with what a sandbox needs to use it.

``OneCLIAgent.sandbox()`` and ``AgentSignup.wait()`` answer one, on both the
sync and the async side: it does no I/O. ``ConnectedAgent``, which
``agents.create`` answers, is one that can also be disconnected.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NoReturn

from onecli._agent_env import SETUP_COMMAND, allow_hosts_for, build_agent_env, gateway_base_url
from onecli._wire import Secret
from onecli.types import AgentGateway

if TYPE_CHECKING:
    from onecli.types import AgentRuntime

__all__ = ["SandboxAgent"]


class SandboxAgent:
    """An agent and its credential, ready for a sandbox.

    The credential never shows in ``repr()``, ``str()``, ``vars()`` or a
    pickle: read ``credential`` or ``env`` to hand it to the sandbox, and do
    not log them. The server's values are checked when ``env``,
    ``allow_hosts`` or ``base_url`` reads them, so a bad answer never costs you
    a credential that is shown once.
    """

    id: str
    name: str
    vault_id: str
    runtime: AgentRuntime | str | None
    provider: str | None
    expires_at: str | None
    """When the credential stops by itself. None: only when the agent is disconnected."""

    def __init__(
        self,
        *,
        agent_id: str,
        name: str,
        vault_id: str,
        runtime: AgentRuntime | str | None,
        provider: str | None,
        expires_at: str | None,
        gateway: object,
        credential: str,
        api_url: str,
        home: str,
    ) -> None:
        """Made by the SDK. ``home`` must already be checked."""
        self.id = agent_id
        self.name = name
        self.vault_id = vault_id
        self.runtime = runtime
        self.provider = provider
        self.expires_at = expires_at
        # A copy no one else holds. An answer with no gateway makes an empty one
        # here: `env` then says why it cannot be used.
        self._gateway = (
            gateway.model_copy(deep=True)
            if isinstance(gateway, AgentGateway)
            else AgentGateway.model_construct()
        )
        self._credential = Secret(credential)
        self._api_url = api_url
        self._home = home

    @property
    def gateway(self) -> AgentGateway:
        """Where the sandbox sends its calls. A copy: changing it changes nothing here."""
        return self._gateway.model_copy(deep=True)

    @property
    def credential(self) -> str:
        """The agent's credential (``oc_agent_...``). Do not log it."""
        return self._credential.reveal()

    @property
    def env(self) -> dict[str, str]:
        """The environment for the sandbox.

        The proxy settings, where the certificate files will be, and the
        credential. Pass it when you create the sandbox, then run
        ``setup_command`` once. Do not log it. A new copy each time: the
        credential is never kept in it on the agent, so ``vars()`` cannot show it.
        """
        return build_agent_env(
            credential=self._credential.reveal(),
            agent_id=self.id,
            vault_id=self.vault_id,
            gateway=self._gateway,
            api_url=self._api_url,
            home=self._home,
        )

    @property
    def setup_command(self) -> str:
        """One shell line to run once in the sandbox, after it started with ``env``.

        It writes the certificate files. It holds no secret, and running it
        twice is safe. Until it has run, every HTTPS call in the sandbox fails
        with a certificate error. For a call that takes a list of arguments:
        ``["sh", "-c", agent.setup_command]``.
        """
        return SETUP_COMMAND

    @property
    def allow_hosts(self) -> list[str]:
        """The hosts the sandbox must reach: the gateway and the API.

        Enough for an egress allow list.
        """
        return allow_hosts_for(self._api_url, self._gateway)

    def base_url(self, host: str) -> str:
        """A base URL on the gateway for one API's host, for a client that cannot use a proxy.

        ``agent.base_url("api.example.com")``. The client must send the agent's
        credential as ``Authorization: Bearer``. It needs no certificate and no
        setup command, and ``env`` lets a call to it skip the proxy.
        """
        return gateway_base_url(self._gateway, host)

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(id={self.id!r}, name={self.name!r}, "
            f"vault_id={self.vault_id!r}, runtime={self.runtime!r}, "
            f"provider={self.provider!r}, expires_at={self.expires_at!r}, "
            f"gateway={self._gateway!r}, credential='[redacted]')"
        )

    def __str__(self) -> str:
        return f"{type(self).__name__}({self.id})"

    def __reduce__(self) -> NoReturn:
        msg = "A sandbox agent cannot be pickled: it holds a credential."
        raise TypeError(msg)
