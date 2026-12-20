"""Sign-ups: how an agent with no key gets one, and the calls made with the key it got.

``OneCLI.signup`` starts one with no credential at all. The answer holds the
key, shown once, and the link and code a person claims it with.
``signups.me()`` and ``signups.replace_key()`` are made with that key.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Literal

from onecli._async._http import AsyncHttp
from onecli._errors import OneCLIError
from onecli._keys import key_kind
from onecli._signup import SignupKey, StartedSignup
from onecli._wire import Secret, decode
from onecli.types import Signup
from onecli.types._openapi import SignupKey as SignupKeyAnswer
from onecli.types._openapi import StartedSignup as StartedSignupAnswer

if TYPE_CHECKING:
    from collections.abc import Sequence

    import httpx2

    from onecli._wire import ResponseHook

__all__ = ["AsyncSignups", "async_start_signup"]

Computer = Literal["person", "agent"]

# Neither call is ever sent again once it may have run: a second send could
# make a second sign-up, or find the first key already replaced.
_SIGNUP_LOST: Final = (
    "The call may have run: a sign-up may have been made that nobody holds the key of. "
    "Nobody can claim it without the link, and it is deleted by itself after 7 days. "
    "Start a new one."
)
_REPLACE_LOST: Final = (
    "The call may have run: the key may have been replaced, and the new one is in the "
    "answer that was lost. Read signups.me() with this key: if it still answers with "
    "replace_key true, call replace_key() again. If the key is refused, the new one "
    "was lost: start a new sign-up."
)


def _holds_key(answer: object) -> bool:
    """Whether an answer holds a key of a family the sign-up gives.

    It never raises, so its frame is in no traceback.
    """
    return key_kind(getattr(answer, "key", "")) in {"device", "auth_key"}


async def async_start_signup(
    *,
    computer: Computer,
    name: str | None,
    kind: str | None,
    services: Sequence[str] | None,
    email: str | None,
    use_only: bool,
    base_url: str,
    timeout: float,
    max_retries: int,
    on_response: ResponseHook | None,
    http_client: httpx2.AsyncClient | None,
) -> StartedSignup:
    """POST /v2/signups, with no credential.

    Sent once, or again only on 429: the server takes no Idempotency-Key here,
    and a second send could make a second sign-up.
    """
    if computer not in {"person", "agent"}:
        msg = 'signup: computer must be "person" or "agent".'
        raise OneCLIError(msg)
    # A string is a sequence of letters: "gmail" would go out as five names.
    if isinstance(services, str):
        msg = "signup: services must be a list of names, not one string."
        raise OneCLIError(msg)
    http = AsyncHttp(
        base_url,
        Secret(""),
        timeout=timeout,
        max_retries=max_retries,
        on_response=on_response,
        http_client=http_client,
    )
    body: dict[str, object] = {"computer": computer}
    if name is not None:
        body["name"] = name
    if kind is not None:
        body["kind"] = kind
    if services is not None:
        body["services"] = list(services)
    if email is not None:
        body["email"] = email
    if use_only:
        body["useOnly"] = True
    try:
        data = await http.json(
            "POST", "/v2/signups", body=body, anonymous=True, if_lost=_SIGNUP_LOST
        )
    finally:
        await http.aclose()
    started = decode(StartedSignupAnswer, data)
    # The plain answer leaves this frame first: a traceback can show a frame's values.
    del data
    if not _holds_key(started):
        msg = f"OneCLI answered without the sign-up's key. {_SIGNUP_LOST}"
        raise OneCLIError(msg)
    return StartedSignup(started)


class AsyncSignups:
    """The sign-up this part's key was made by.

    Made with the key ``OneCLI.signup`` answered, before and after the claim.
    """

    def __init__(self, http: AsyncHttp) -> None:
        self._http = http

    async def me(self, *, timeout: float | None = None, max_retries: int | None = None) -> Signup:
        """The sign-up: whether a person opened the link or claimed, and where the key works.

        When ``replace_key`` is true, the person chose the other kind of
        key: call ``replace_key()``.
        """
        data = await self._http.json(
            "GET", "/v2/signups/me", timeout=timeout, max_retries=max_retries
        )
        return decode(Signup, data)

    async def replace_key(
        self, *, timeout: float | None = None, max_retries: int | None = None
    ) -> SignupKey:
        """Swap this key for one of the kind the person chose, once.

        Only while ``me().replace_key`` is true, else 409. Store the new key
        and drop this one: the server refuses it from then on, and this part
        with it. Make a new part with the new key.

        The answer shows the key once, so this call is never sent again after
        it may have run. It is tried again only when the server was too busy
        to start it (429). When it fails with no answer, read ``me()`` with
        this key to learn whether it was replaced.
        """
        data = await self._http.json(
            "POST",
            "/v2/signups/me/key",
            if_lost=_REPLACE_LOST,
            timeout=timeout,
            max_retries=max_retries,
        )
        answer = decode(SignupKeyAnswer, data)
        del data
        if not _holds_key(answer):
            msg = f"OneCLI answered without the new key. {_REPLACE_LOST}"
            raise OneCLIError(msg)
        return SignupKey(answer)
