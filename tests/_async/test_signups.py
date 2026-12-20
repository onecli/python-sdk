"""``OneCLI.signup`` and the ``signups`` of the identity part.

The port of node-sdk's sign-up tests.
"""

from __future__ import annotations

import pickle

import pytest

from onecli import AsyncOneCLI, OneCLIApiError, OneCLIError, SignupKey, StartedSignup
from onecli.types import SignupIdentity
from tests._async.recording import fake_clock, record
from tests.stubs import fail, in_order, json_answer, lost

pytestmark = pytest.mark.anyio

# Made from parts, so no key-shaped text is in this file.
AUTH_KEY = "_".join(["oc", "auth", "signupsecret0123456789"])
DEVICE_KEY = "_".join(["oc", "device", "signupsecret0123456789"])
CLAIM_URL = "https://app.test/claim#token=claimsecret0123456789"
URL = "https://api.test"

SIGNUP = {
    "id": "sgn_1",
    "status": "unclaimed",
    "computer": "agent",
    "claimedAs": None,
    "replaceKey": False,
    "identity": {"id": "idn_1", "kind": "machine", "name": "build-box"},
    "expiresAt": "2026-12-27T00:00:00.000Z",
    "openedAt": None,
    "claimedAt": None,
    "claimedBy": None,
    "email": None,
    "manages": False,
    "organizationId": "org_1",
    "vaultId": "vlt_1",
    "services": [{"name": "github", "kind": "app", "label": "GitHub", "state": "asked"}],
}
STARTED = {
    **SIGNUP,
    "key": AUTH_KEY,
    "claimUrl": CLAIM_URL,
    "code": "KTRM-DQWX",
    "mail": "none",
    "unknownServices": [{"name": "gmial", "closest": ["gmail"]}],
}


async def start() -> StartedSignup:
    return await AsyncOneCLI.signup(computer="agent", name="build-box", url=URL)


class TestSignup:
    async def test_sends_no_credential_and_only_the_fields_given(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(201, STARTED), json_answer(201, STARTED)))
        await AsyncOneCLI.signup(computer="person", url=URL)
        await AsyncOneCLI.signup(
            computer="agent",
            name="build-box",
            kind="claude",
            services=("github", "gmial"),
            email="person@example.com",
            use_only=True,
            url=URL,
        )
        assert [call.line for call in calls] == ["POST /v2/signups"] * 2
        assert all("authorization" not in call.headers for call in calls)
        assert all("idempotency-key" not in call.headers for call in calls)
        assert calls[0].body == {"computer": "person"}
        assert calls[1].body == {
            "computer": "agent",
            "name": "build-box",
            "kind": "claude",
            "services": ["github", "gmial"],
            "email": "person@example.com",
            "useOnly": True,
        }

    async def test_answers_the_sign_up_with_its_key_link_and_code_hidden(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(json_answer(201, STARTED)))
        started = await start()
        assert (started.key, started.claim_url, started.code) == (AUTH_KEY, CLAIM_URL, "KTRM-DQWX")
        assert started.identity == SignupIdentity(id="idn_1", kind="machine", name="build-box")
        assert [row.closest for row in started.unknown_services] == [["gmail"]]
        assert [row.state for row in started.services] == ["asked"]
        assert (started.computer, started.mail, started.replace_key) == ("agent", "none", False)
        for shown in (repr(started), str(started), repr(vars(started))):
            assert AUTH_KEY not in shown
            assert CLAIM_URL not in shown
            assert "KTRM-DQWX" not in shown
        assert str(started) == "StartedSignup(sgn_1)"
        with pytest.raises(TypeError, match="cannot be pickled"):
            pickle.dumps(started)

    async def test_takes_a_device_key_for_a_persons_computer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(json_answer(201, {**STARTED, "key": DEVICE_KEY})))
        assert (await AsyncOneCLI.signup(computer="person", url=URL)).key == DEVICE_KEY

    @pytest.mark.parametrize("key", [None, "", "_".join(["oc", "agent", "x"])])
    async def test_refuses_an_answer_without_a_sign_up_key(
        self, monkeypatch: pytest.MonkeyPatch, key: str | None
    ) -> None:
        record(monkeypatch, in_order(json_answer(201, {**STARTED, "key": key})))
        with pytest.raises(OneCLIError, match="answered without the sign-up's key") as caught:
            await start()
        assert "Start a new one." in str(caught.value)

    async def test_refuses_one_string_for_services_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=r"^signup: services must be a list of names"):
            await AsyncOneCLI.signup(computer="agent", services="gmail", url=URL)
        assert calls == []

    async def test_refuses_another_computer_before_any_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch)
        with pytest.raises(OneCLIError, match=r'^signup: computer must be "person" or "agent"'):
            await AsyncOneCLI.signup(computer="server", url=URL)  # pyright: ignore[reportArgumentType]  # ty: ignore[invalid-argument-type]
        assert calls == []

    async def test_is_tried_again_only_when_the_server_was_too_busy(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        clock = fake_clock(monkeypatch)
        calls = record(monkeypatch, in_order(fail(429), json_answer(201, STARTED)))
        assert (await start()).id == "sgn_1"
        assert len(calls) == 2
        assert len(clock.sleeps) == 1
        calls = record(monkeypatch, in_order(fail(500)))
        with pytest.raises(OneCLIApiError):
            await start()
        assert len(calls) == 1
        calls = record(monkeypatch, in_order(lost))
        with pytest.raises(OneCLIError, match="a sign-up may have been made"):
            await start()
        assert len(calls) == 1


class TestSignupsOfTheIdentityPart:
    async def test_reads_the_sign_up_with_its_own_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(json_answer(200, {**SIGNUP, "replaceKey": True})))
        me = AsyncOneCLI.identity(auth_key=DEVICE_KEY, url=URL)
        signup = await me.signups.me()
        assert calls[0].line == "GET /v2/signups/me"
        assert calls[0].headers["authorization"] == f"Bearer {DEVICE_KEY}"
        assert signup.replace_key is True

    async def test_replaces_the_key_once_and_hides_the_new_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        clock = fake_clock(monkeypatch)
        calls = record(monkeypatch, in_order(fail(429), json_answer(201, {"key": AUTH_KEY})))
        replaced = await AsyncOneCLI.identity(auth_key=DEVICE_KEY, url=URL).signups.replace_key()
        assert isinstance(replaced, SignupKey)
        assert replaced.key == AUTH_KEY
        assert [call.line for call in calls] == ["POST /v2/signups/me/key"] * 2
        assert "idempotency-key" not in calls[1].headers
        assert len(clock.sleeps) == 1
        for shown in (repr(replaced), str(replaced), repr(vars(replaced))):
            assert AUTH_KEY not in shown
        with pytest.raises(TypeError, match="cannot be pickled"):
            pickle.dumps(replaced)

    async def test_never_sends_the_replace_again_after_it_may_have_run(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = record(monkeypatch, in_order(lost))
        me = AsyncOneCLI.identity(auth_key=DEVICE_KEY, url=URL)
        with pytest.raises(OneCLIError, match=r"Read signups\.me\(\) with this key"):
            await me.signups.replace_key()
        assert len(calls) == 1

    async def test_refuses_a_replace_answer_without_a_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        record(monkeypatch, in_order(json_answer(201, {})))
        me = AsyncOneCLI.identity(auth_key=AUTH_KEY, url=URL)
        with pytest.raises(OneCLIError, match="answered without the new key"):
            await me.signups.replace_key()
