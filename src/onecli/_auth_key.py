"""The auth key ``auth_keys.create`` answers, with the key kept out of every print."""

from __future__ import annotations

from typing import NoReturn

from onecli._wire import Secret

__all__ = ["CreatedAuthKey"]


class CreatedAuthKey:
    """A new auth key, with the key itself.

    The key is shown once, here. It never shows in ``repr()``, ``str()``,
    ``vars()`` or a pickle: read ``key`` to store it where the identity's code
    will read it, and do not log it.
    """

    id: str
    name: str
    created_at: str
    """ISO 8601."""
    expires_at: str | None
    """ISO 8601. When the key stops working. None: no end, but it stops after 90 days unused."""
    last_used_at: str | None

    def __init__(self, created: object) -> None:
        """Made by the SDK from the server's answer."""
        # Read with defaults: an answer read loosely can lack a field.
        self.id = getattr(created, "id", "")
        self.name = getattr(created, "name", "")
        self.created_at = getattr(created, "created_at", "")
        self.expires_at = getattr(created, "expires_at", None)
        self.last_used_at = getattr(created, "last_used_at", None)
        self._key = Secret(getattr(created, "key", ""))

    @property
    def key(self) -> str:
        """The auth key (``oc_auth_...``). Do not log it."""
        return self._key.reveal()

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(id={self.id!r}, name={self.name!r}, "
            f"created_at={self.created_at!r}, expires_at={self.expires_at!r}, "
            f"last_used_at={self.last_used_at!r}, key='[redacted]')"
        )

    def __str__(self) -> str:
        return f"{type(self).__name__}({self.id})"

    def __reduce__(self) -> NoReturn:
        msg = "A new auth key cannot be pickled: it holds the key."
        raise TypeError(msg)
