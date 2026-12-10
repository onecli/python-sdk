"""What both live test files share: the server, the owner key and a managing call sent by hand."""

from __future__ import annotations

import contextlib
import os
from typing import TYPE_CHECKING

from onecli import OneCLI, OneCLIError
from onecli.types import Vault

if TYPE_CHECKING:
    import httpx2

URL = os.environ.get("ONECLI_LIVE_URL", "")
KEY = os.environ.get("ONECLI_LIVE_KEY", "")


def make_vault_with(raw: httpx2.Client, bearer: str) -> httpx2.Response:
    """A managing call sent by hand with any bearer: the SDK's identity part has no such call.

    The server should refuse it. One that makes the vault does not keep it:
    the vault is deleted with the owner key when there is one, and the
    caller's check of the answer still fails.
    """
    answer = raw.post(
        f"{URL}/v2/vaults",
        headers={"Authorization": f"Bearer {bearer}"},
        json={"name": "sdk-live-never-made"},
    )
    if answer.is_success and KEY:
        with OneCLI(key=KEY, url=URL) as owner, contextlib.suppress(OneCLIError, ValueError):
            owner.vaults.delete(Vault.model_validate(answer.json()).id)
    return answer
