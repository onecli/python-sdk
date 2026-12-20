"""What ``OneCLI.signup`` and ``signups.replace_key`` answer, the key kept out of every print."""

from __future__ import annotations

from typing import NoReturn, TypeVar, cast

from onecli._wire import Secret
from onecli.types import SignupIdentity, SignupService, SignupUnknownService

__all__ = ["SignupKey", "StartedSignup"]

_Row = TypeVar("_Row", SignupService, SignupUnknownService)


def _copies(value: object, model: type[_Row]) -> list[_Row]:
    """Deep copies of the rows of a loosely read list that were read into ``model``."""
    if not isinstance(value, list):
        return []
    rows = cast("list[object]", value)
    return [row.model_copy(deep=True) for row in rows if isinstance(row, model)]


class StartedSignup:
    """A sign-up that just started, with its key.

    The key is shown once, here: store it before anything else, then give
    your person ``claim_url`` and ``code`` together. The key, the claim link
    and the code never show in ``repr()``, ``str()``, ``vars()`` or a pickle.
    Read ``key``, ``claim_url`` and ``code`` to use them, and do not log them.
    """

    id: str
    status: str
    """``unclaimed`` until a person claims it, then ``claimed``."""
    computer: str
    """What you said: ``person`` (a person's computer) or ``agent`` (a computer of its own)."""
    claimed_as: str | None
    """``device`` or ``machine``: what the person made the key. None until claimed."""
    replace_key: bool
    """True: the person chose the other kind. Call ``signups.replace_key()``."""
    identity: SignupIdentity | None
    """What the key belongs to now. It changes at the claim."""
    mail: str
    """``sent``, ``not_sent`` or ``none``: whether OneCLI mailed your person a link."""
    email: str | None
    """The address the claim is bound to, masked. None: any signed-in person may claim."""
    services: list[SignupService]
    """What you asked for, each asked or connected."""
    unknown_services: list[SignupUnknownService]
    """The names that are no app of the catalogue and no host. They are not kept."""
    manages: bool
    organization_id: str
    vault_id: str
    """The vault to start agent sessions on now. It changes at the claim."""
    expires_at: str | None
    """ISO 8601. While unclaimed: when the account is deleted. None once claimed."""
    opened_at: str | None
    claimed_at: str | None
    claimed_by: str | None

    def __init__(self, started: object) -> None:
        """Made by the SDK from the server's answer."""
        # Read with defaults: an answer read loosely can lack a field.
        identity = getattr(started, "identity", None)
        self.id = getattr(started, "id", "")
        self.status = getattr(started, "status", "unclaimed")
        self.computer = getattr(started, "computer", "")
        self.claimed_as = getattr(started, "claimed_as", None)
        self.replace_key = getattr(started, "replace_key", False)
        self.identity = (
            identity.model_copy(deep=True) if isinstance(identity, SignupIdentity) else None
        )
        self.mail = getattr(started, "mail", "none")
        self.email = getattr(started, "email", None)
        self.services = _copies(getattr(started, "services", None), SignupService)
        self.unknown_services = _copies(
            getattr(started, "unknown_services", None), SignupUnknownService
        )
        self.manages = getattr(started, "manages", False)
        self.organization_id = getattr(started, "organization_id", "")
        self.vault_id = getattr(started, "vault_id", "")
        self.expires_at = getattr(started, "expires_at", None)
        self.opened_at = getattr(started, "opened_at", None)
        self.claimed_at = getattr(started, "claimed_at", None)
        self.claimed_by = getattr(started, "claimed_by", None)
        self._key = Secret(getattr(started, "key", ""))
        self._claim_url = Secret(getattr(started, "claim_url", ""))
        self._code = Secret(getattr(started, "code", ""))

    @property
    def key(self) -> str:
        """The key: ``oc_device_...`` for a person's computer, ``oc_auth_...`` for an agent's.

        Do not log it.
        """
        return self._key.reveal()

    @property
    def claim_url(self) -> str:
        """The link for your person. Whoever opens it and signs in can claim. Do not log it."""
        return self._claim_url.reveal()

    @property
    def code(self) -> str:
        """Show it to your person next to the link. 8 letters in two groups of four.

        A signed-in person can claim with it in place of the link. Do not log it.
        """
        return self._code.reveal()

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(id={self.id!r}, status={self.status!r}, "
            f"computer={self.computer!r}, mail={self.mail!r}, "
            f"expires_at={self.expires_at!r}, key='[redacted]', claim_url='[redacted]', "
            "code='[redacted]')"
        )

    def __str__(self) -> str:
        return f"{type(self).__name__}({self.id})"

    def __reduce__(self) -> NoReturn:
        msg = "A new sign-up cannot be pickled: it holds the key."
        raise TypeError(msg)


class SignupKey:
    """The new key ``signups.replace_key()`` answers, of the kind the person chose.

    It is shown once, here. Store it, and drop the old key: the server no
    longer takes it. It never shows in ``repr()``, ``str()``, ``vars()`` or a
    pickle.
    """

    def __init__(self, answer: object) -> None:
        """Made by the SDK from the server's answer."""
        self._key = Secret(getattr(answer, "key", ""))

    @property
    def key(self) -> str:
        """The new key (``oc_device_...`` or ``oc_auth_...``). Do not log it."""
        return self._key.reveal()

    def __repr__(self) -> str:
        return f"{type(self).__name__}(key='[redacted]')"

    def __reduce__(self) -> NoReturn:
        msg = "A new key cannot be pickled."
        raise TypeError(msg)
