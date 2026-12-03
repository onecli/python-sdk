# Made from src/onecli/_async/_connected_agent.py by scripts/gen_sync.py. Do not edit.
"""The agent ``agents.create`` answers: the server's answer, plus what a sandbox needs."""

from __future__ import annotations

from typing import TYPE_CHECKING, NoReturn, Self

from onecli._agent_env import SETUP_COMMAND, allow_hosts_for, build_agent_env, gateway_base_url
from onecli._errors import OneCLIApiError
from onecli._sync._io import Lock, shielded
from onecli._wire import Secret
from onecli.types import AgentGateway

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import TracebackType

    from onecli.types import AgentRuntime, CreatedAgent

__all__ = ["ConnectedAgent"]

_NOT_FOUND = 404


class ConnectedAgent:
    """A new agent with its credential.

    The credential is shown once, here. It never shows in ``repr()``, ``str()``
    or ``vars()``: read ``credential`` or ``env`` to hand it to the sandbox, and
    do not log them. Hold the agent with ``with`` to disconnect it when
    the work is done.
    """

    id: str
    name: str
    vault_id: str
    runtime: AgentRuntime | str | None
    provider: str | None
    kind: str | None
    created_at: str
    expires_at: str | None
    """When the credential stops by itself. None: only when the agent is disconnected."""

    def __init__(
        self,
        created: CreatedAgent,
        *,
        api_url: str,
        home: str,
        disconnect: Callable[[str], None],
    ) -> None:
        self.id = getattr(created, "id", "")
        self.name = getattr(created, "name", "")
        self.vault_id = getattr(created, "vault_id", "")
        self.runtime = getattr(created, "runtime", None)
        self.provider = getattr(created, "provider", None)
        self.kind = getattr(created, "kind", None)
        self.created_at = getattr(created, "created_at", "")
        self.expires_at = getattr(created, "expires_at", None)
        # A copy no one else holds. An answer with no gateway makes an empty one
        # here, so the agent can still be disconnected: `env` then says why.
        gateway = getattr(created, "gateway", None)
        self._gateway = (
            gateway.model_copy(deep=True)
            if isinstance(gateway, AgentGateway)
            else AgentGateway.model_construct()
        )
        self._credential = Secret(getattr(created, "credential", ""))
        self._api_url = api_url
        self._home = home
        self._disconnect = disconnect
        self._disconnected = False
        self._lock = Lock()

    @property
    def gateway(self) -> AgentGateway:
        """Where the sandbox sends its calls. A copy: changing it changes nothing here."""
        return self._gateway.model_copy(deep=True)

    @property
    def credential(self) -> str:
        """The agent's credential (``oc_agent_...``). Do not log it.

        The server never shows it again: this is the one place to read it.
        """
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

    def disconnect(self) -> None:
        """Disconnect the agent. Its credential stops working within 60 seconds at most.

        Safe to call twice, and an agent that is already gone counts as done.
        After a failure, calling it again tries again.
        """
        with self._lock:
            if self._disconnected:
                return
            try:
                self._disconnect(self.id)
            except OneCLIApiError as error:
                if error.status_code != _NOT_FOUND:
                    raise
            self._disconnected = True

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        # Runs to its end when the block was cancelled too: a credential left
        # behind works until it expires. The call has its own deadline.
        with shielded():
            try:
                self.disconnect()
            except Exception as error:
                # A failure replaces the block's own error, as in node-sdk, with
                # the block's error as its context. Never a cancel or an interrupt.
                if exc is None or isinstance(exc, Exception):
                    raise
                exc.add_note(f"Disconnecting agent {self.id} failed too: {error}")

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(id={self.id!r}, name={self.name!r}, "
            f"vault_id={self.vault_id!r}, runtime={self.runtime!r}, "
            f"provider={self.provider!r}, kind={self.kind!r}, "
            f"created_at={self.created_at!r}, expires_at={self.expires_at!r}, "
            f"gateway={self._gateway!r}, credential='[redacted]')"
        )

    def __str__(self) -> str:
        return f"{type(self).__name__}({self.id})"

    def __reduce__(self) -> NoReturn:
        msg = "A connected agent cannot be pickled: it holds a credential."
        raise TypeError(msg)
