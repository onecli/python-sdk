# Made from src/onecli/_async/_connected_agent.py by scripts/gen_sync.py. Do not edit.
"""The agent ``agents.create`` answers: the server's answer, plus what a sandbox needs."""

from __future__ import annotations

from typing import TYPE_CHECKING, NoReturn, Self

from onecli._errors import OneCLIApiError
from onecli._sandbox_agent import SandboxAgent
from onecli._sync._io import Lock, shielded

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import TracebackType

    from onecli.types import CreatedAgent

__all__ = ["ConnectedAgent"]

_NOT_FOUND = 404


class ConnectedAgent(SandboxAgent):
    """A new agent with its credential, and the one call that ends it.

    The credential is shown once, here. It never shows in ``repr()``, ``str()``
    or ``vars()``: read ``credential`` or ``env`` to hand it to the sandbox, and
    do not log them. Hold the agent with ``with`` to disconnect it when
    the work is done.
    """

    kind: str | None
    created_at: str

    def __init__(
        self,
        created: CreatedAgent,
        *,
        api_url: str,
        home: str,
        disconnect: Callable[[str], None],
    ) -> None:
        # Read with defaults: an answer read loosely can lack a field. An answer
        # with no gateway still makes an agent that can be disconnected.
        super().__init__(
            agent_id=getattr(created, "id", ""),
            name=getattr(created, "name", ""),
            vault_id=getattr(created, "vault_id", ""),
            runtime=getattr(created, "runtime", None),
            provider=getattr(created, "provider", None),
            expires_at=getattr(created, "expires_at", None),
            gateway=getattr(created, "gateway", None),
            credential=getattr(created, "credential", ""),
            api_url=api_url,
            home=home,
        )
        self.kind = getattr(created, "kind", None)
        self.created_at = getattr(created, "created_at", "")
        self._disconnect = disconnect
        self._disconnected = False
        self._lock = Lock()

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

    def __reduce__(self) -> NoReturn:
        msg = "A connected agent cannot be pickled: it holds a credential."
        raise TypeError(msg)
