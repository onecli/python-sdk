"""Live test against a real OneCLI API.

The port of node-sdk's test/live/live.test.ts: the same cases in the same
order, with the same assertions. Skipped unless ONECLI_LIVE_URL and
ONECLI_LIVE_KEY are set. ONECLI_LIVE_KEY is a key with ``manage`` and without
``approve``: the test proves such a key cannot see or answer an access
request, and it stops before its first case when the key has approve. Two
more keys are optional: ONECLI_LIVE_KEY_APPROVE, a key with
``approve`` of the same organization, to answer an access request, and
ONECLI_LIVE_KEY_OTHER, a managing key of another organization, to prove it
cannot see what this test makes. A case that needs a key that is not set is
skipped, never run with another key.

It makes one vault, two API key services, two agent sessions and one identity
with one auth key, and ends or deletes them all. The identity part has cases
of its own in ``test_live_identity.py``, for an auth key you hold. Run::

    ONECLI_LIVE_URL=... ONECLI_LIVE_KEY=... uv run pytest tests/live --no-cov

Nothing has to exist first. The tests run in file order and share what the
first ones make. The sync client is used: the async one runs the same code
over another transport.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Literal

import httpx2
import pytest
from pydantic_core import to_jsonable_python

from onecli import (
    AgentSession,
    CreatedAuthKey,
    OneCLI,
    OneCLIApiError,
    OneCLIError,
    SandboxSession,
)
from onecli.types import (
    AccessRequest,
    AccessRequestStatus,
    HeaderInjection,
    Identity,
    Service,
    SessionCheck,
    Vault,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

URL = os.environ.get("ONECLI_LIVE_URL", "")
KEY = os.environ.get("ONECLI_LIVE_KEY", "")
APPROVE_KEY = os.environ.get("ONECLI_LIVE_KEY_APPROVE", "")
OTHER_KEY = os.environ.get("ONECLI_LIVE_KEY_OTHER", "")
OK = 200
FORBIDDEN = 403
NOT_FOUND = 404
CONFLICT = 409
UNPROCESSABLE = 422
UNAUTHENTICATED = 401

pytestmark = pytest.mark.skipif(
    not (URL and KEY), reason="set ONECLI_LIVE_URL and ONECLI_LIVE_KEY to run the live test"
)


@dataclass
class Made:
    """What the tests make, for the later tests and the cleanup."""

    tag: str
    vault: Vault | None = None
    given: Service | None = None
    held: Service | None = None
    session: AgentSession | None = None
    sandbox_session: AgentSession | None = None
    asked: AccessRequest | None = None
    more: AccessRequest | None = None
    cleanup: list[str] = field(default_factory=list[str])


def status_of(call: Callable[[], object]) -> int:
    """200 when the call answers, else the status of its OneCLIApiError."""
    try:
        call()
    except OneCLIApiError as error:
        return error.status_code
    return OK


def as_json(value: object) -> str:
    """The value as JSON, the way node-sdk's test reads it with JSON.stringify."""
    return json.dumps(to_jsonable_python(value, by_alias=True))


def quietly(call: Callable[[], object]) -> None:
    """Run a cleanup step whose failure the check after it will show."""
    with contextlib.suppress(OneCLIError):
        call()


def check_key(name: str, client: OneCLI, *, may_list: bool, wrong: str) -> None:
    """Stop the run when a key is not the one the cases assume.

    A right answer would read as a bug otherwise. ``may_list`` is what the key
    should be able to do with the access request list.
    """
    try:
        status = status_of(lambda: client.access_requests.list(limit=1))
    except OneCLIError as error:
        pytest.fail(f"Could not check {name}: {error.message}", pytrace=False)
    if status == (OK if may_list else FORBIDDEN):
        return
    if status == (FORBIDDEN if may_list else OK):
        pytest.fail(wrong, pytrace=False)
    pytest.fail(
        f"Could not check {name}: the server answered {status} to the access request list.",
        pytrace=False,
    )


@pytest.fixture(scope="module")
def oc() -> Iterator[OneCLI]:
    with OneCLI(key=KEY, url=URL) as client:
        # Before anything is made.
        check_key(
            "ONECLI_LIVE_KEY",
            client,
            may_list=False,
            wrong="ONECLI_LIVE_KEY has approve. Give a key with manage only, and put a key "
            "with approve in ONECLI_LIVE_KEY_APPROVE.",
        )
        if APPROVE_KEY:
            with OneCLI(key=APPROVE_KEY, url=URL) as approver:
                check_key(
                    "ONECLI_LIVE_KEY_APPROVE",
                    approver,
                    may_list=True,
                    wrong="ONECLI_LIVE_KEY_APPROVE cannot list access requests. "
                    "Give a key with approve.",
                )
        yield client


@pytest.fixture(scope="module")
def raw() -> Iterator[httpx2.Client]:
    """A plain HTTP client, for the calls the SDK does not make."""
    with httpx2.Client(timeout=30.0) as client:
        yield client


@pytest.fixture(scope="module")
def made(oc: OneCLI) -> Iterator[Made]:
    made = Made(tag=f"sdk-live-py-{int(time.time() * 1000):x}")
    yield made
    for session in (made.sandbox_session, made.session):
        if session is None:
            continue
        ended = session
        quietly(ended.end)
        # An ended session stays, as an ended session.
        assert oc.agent_sessions.get(ended.id).status == "ended"
        made.cleanup.append(f"agent session {ended.id}: ended")
    for service in (made.given, made.held):
        if service is None:
            continue
        gone = service
        quietly(lambda gone=gone: oc.services.delete(gone.id))
        quietly(lambda gone=gone: oc.services.delete(gone.id, destroy=True))
        assert status_of(lambda gone=gone: oc.services.get(gone.id)) == NOT_FOUND
        made.cleanup.append(f"service {gone.id}: 404")
    if made.vault is not None:
        vault = made.vault
        quietly(lambda: oc.vaults.delete(vault.id))
        assert status_of(lambda: oc.vaults.get(vault.id)) == NOT_FOUND
        assert [v.id for v in oc.vaults.iterate(q=made.tag)] == []
        made.cleanup.append(f"vault {vault.id}: 404, none named {made.tag} left")
    print("live cleanup:\n  " + "\n  ".join(made.cleanup))  # noqa: T201 - the report of the run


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


def key_service(oc: OneCLI, made: Made, name: str, host: str) -> Service:
    assert made.vault is not None, "setup failed"
    return oc.services.create(
        made.vault.id,
        kind="api_key",
        name=name,
        value=f"live-test-value-{made.tag}",
        host_pattern=host,
        injection_config=HeaderInjection(header_name="X-Live-Test"),
    )


def test_health_answers(oc: OneCLI) -> None:
    assert oc.health().status == "ok"


def test_the_skill_is_markdown_about_agent_sessions_and_holds_no_token(oc: OneCLI) -> None:
    page = oc.skill()
    assert "agent session" in page
    # A token's shape may be named (the prefix and three dots), never a token itself.
    assert re.findall(r"oc_agent_[A-Za-z0-9_-]+", page) == []
    # It needs no key: a client without one reads the same page.
    with OneCLI(key="", url=URL) as nobody:
        assert nobody.skill() == page


def test_makes_a_vault_and_two_key_services_and_starts_a_session_for_one_of_them(
    oc: OneCLI, made: Made
) -> None:
    vault = made.vault = oc.vaults.create(name=made.tag)
    assert oc.vaults.get(vault.id).session_count == 0
    assert vault.name == made.tag

    given = made.given = key_service(oc, made, f"{made.tag}-given", "httpbin.org")
    held = made.held = key_service(oc, made, f"{made.tag}-held", "example.org")
    assert given.kind == "api_key"
    assert "live-test-value" not in as_json(oc.services.get(given.id))
    assert sorted(s.id for s in oc.services.list(vault.id).data) == sorted([given.id, held.id])

    assert oc.services.set_permissions(given.id, service="allow").service == "allow"
    oc.services.set_permissions(held.id, service="allow")

    session = made.session = oc.agent_sessions.create(
        vault_id=vault.id,
        services=[given.id],
        name=f"{made.tag}-session",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    assert isinstance(session, AgentSession)
    assert session.token.startswith("oc_agent_")
    assert session.status == "live"
    assert session.vault_id == vault.id
    assert [s.id for s in session.services] == [given.id]
    assert session.started_by is not None
    assert session.started_by.via == "key"
    assert isinstance(session.gateway.address, str)
    assert session.id in [s.id for s in oc.agent_sessions.list(vault=vault.id, status="live").data]
    assert oc.vaults.get(vault.id).session_count == 1


def test_a_start_with_no_services_is_refused_with_422_and_starts_nothing(
    oc: OneCLI, made: Made, raw: httpx2.Client
) -> None:
    vault = made.vault
    assert vault is not None, "setup failed"
    # The client's own signature needs `services`, so the bare call is made by hand.
    answer = raw.post(
        f"{URL}/v2/agent-sessions",
        headers={"Authorization": f"Bearer {KEY}"},
        json={"vaultId": vault.id},
    )
    assert answer.status_code == UNPROCESSABLE
    assert oc.vaults.get(vault.id).session_count == 1


def test_the_sessions_own_part_sees_its_vault_and_the_one_service_it_was_given_never_a_value(
    made: Made,
) -> None:
    session, vault, given, held = made.session, made.vault, made.given, made.held
    assert session is not None, "setup failed"
    assert vault is not None, "setup failed"
    assert given is not None, "setup failed"
    assert held is not None, "setup failed"
    with OneCLI.agent_session(token=session.token, url=URL) as me:
        status = me.status()
        assert status.id == session.id
        assert status.vault.id == vault.id
        assert status.gateway == session.gateway

        services = me.services().data
        assert [s.id for s in services] == [given.id]
        assert "live-test-value" not in as_json(services)

        assert me.check("GET", "https://httpbin.org/get").decision in {"allowed", "unknown"}
        # The vault has a service for this host, and the session was not given it.
        outside = me.check("GET", "https://example.org/")
        if isinstance(outside, SessionCheck):
            assert outside.decision == "no_service"
            assert outside.code == "not_in_session"
            assert outside.service is not None
            assert outside.service.id == held.id
        none = me.check("GET", "https://api.github.com/user")
        assert none.decision in {"no_service", "unknown"}


def test_the_session_asks_for_the_other_service_and_asking_again_answers_the_same_request(
    made: Made, raw: httpx2.Client
) -> None:
    session, vault, held = made.session, made.vault, made.held
    assert session is not None, "setup failed"
    assert vault is not None, "setup failed"
    assert held is not None, "setup failed"
    with OneCLI.agent_session(token=session.token, url=URL) as me:
        asked = made.asked = me.request(service=held.id, reason="live test")
        assert (asked.kind, asked.status, asked.session_id, asked.vault_id) == (
            "service",
            "pending",
            session.id,
            vault.id,
        )
        assert asked.service is not None
        assert asked.service.id == held.id
        assert f"/v/{vault.id}?request={asked.id}" in asked.url
        assert me.request(service=held.id).id == asked.id
        assert me.get_request(asked.id).status == "pending"
        assert me.wait_for_request(asked.id, timeout_seconds=0).status == "pending"
    # The session cannot give itself the service.
    answer = raw.put(
        f"{URL}/v2/agent-sessions/{session.id}/services/{held.id}",
        headers={"Authorization": f"Bearer {session.token}"},
    )
    assert answer.status_code in {UNAUTHENTICATED, FORBIDDEN}


def test_a_key_with_manage_cannot_see_or_answer_the_request(oc: OneCLI, made: Made) -> None:
    asked = made.asked
    assert asked is not None, "setup failed"
    assert status_of(oc.access_requests.list) == FORBIDDEN
    assert status_of(lambda: oc.access_requests.allow(asked.id)) == FORBIDDEN


@pytest.mark.skipif(not APPROVE_KEY, reason="set ONECLI_LIVE_KEY_APPROVE to run it")
def test_a_key_with_approve_allows_it_and_the_session_can_use_the_service(made: Made) -> None:
    session, asked, held, vault = made.session, made.asked, made.held, made.vault
    assert session is not None, "setup failed"
    assert asked is not None, "setup failed"
    assert held is not None, "setup failed"
    assert vault is not None, "setup failed"
    with OneCLI(key=APPROVE_KEY, url=URL) as approver:
        assert asked.id in [r.id for r in approver.access_requests.list(vault=vault.id).data]
        assert approver.access_requests.allow(asked.id).status == "allowed"
        assert status_of(lambda: approver.access_requests.deny(asked.id)) == CONFLICT
    with OneCLI.agent_session(token=session.token, url=URL) as me:
        assert me.wait_for_request(asked.id, timeout_seconds=30).status == "allowed"
        assert sorted(s.id for s in me.services().data) == sorted([session.services[0].id, held.id])


@pytest.mark.skipif(not APPROVE_KEY, reason="set ONECLI_LIVE_KEY_APPROVE to run it")
def test_a_session_asks_for_more_time_and_a_key_with_approve_denies_it(
    oc: OneCLI, made: Made
) -> None:
    session = made.session
    assert session is not None, "setup failed"
    before = oc.agent_sessions.get(session.id).expires_at
    assert before is not None
    with OneCLI.agent_session(token=session.token, url=URL) as me:
        more = made.more = me.request(more_seconds=600, reason="live test")
        assert (more.kind, more.status, more.more_seconds, more.session_id) == (
            "time",
            "pending",
            600,
            session.id,
        )
        assert more.service is None
        with OneCLI(key=APPROVE_KEY, url=URL) as approver:
            assert approver.access_requests.deny(more.id).status == "denied"
            assert status_of(lambda: approver.access_requests.allow(more.id)) == CONFLICT
        assert me.wait_for_request(more.id, timeout_seconds=30).status == "denied"
    # Its end did not move.
    assert oc.agent_sessions.get(session.id).expires_at == before


def test_the_owner_adds_and_removes_a_service_renames_the_session_and_moves_its_end(
    oc: OneCLI, made: Made
) -> None:
    session, held, given = made.session, made.held, made.given
    assert session is not None, "setup failed"
    assert held is not None, "setup failed"
    assert given is not None, "setup failed"
    oc.agent_sessions.add_service(session.id, held.id)
    oc.agent_sessions.add_service(session.id, held.id)
    both = sorted(s.id for s in oc.agent_sessions.get(session.id).services)
    assert both == sorted([given.id, held.id])
    oc.agent_sessions.remove_service(session.id, held.id)
    assert [s.id for s in oc.agent_sessions.get(session.id).services] == [given.id]
    renamed = oc.agent_sessions.rename(session.id, name=f"{made.tag}-renamed")
    assert renamed.name == f"{made.tag}-renamed"
    extended = oc.agent_sessions.extend(session.id, ttl_seconds=7200)
    assert extended.expires_at is not None
    lives_for = (datetime.fromisoformat(extended.expires_at) - datetime.now(UTC)).total_seconds()
    assert 7100 < lives_for < 7300
    # And with no end at all.
    assert oc.agent_sessions.extend(session.id, no_expiry=True).expires_at is None
    assert oc.agent_sessions.get(session.id).expires_at is None


def test_the_sessions_token_cannot_reach_an_owner_call(made: Made, raw: httpx2.Client) -> None:
    session = made.session
    assert session is not None, "setup failed"
    # The client refuses it before any call. Prove the server refuses it too.
    signed = {"Authorization": f"Bearer {session.token}"}
    for path in ("/v2/vaults", "/v2/agent-sessions", "/v2/access-requests"):
        assert raw.get(f"{URL}{path}", headers=signed).status_code in {UNAUTHENTICATED, FORBIDDEN}


def test_finds_a_vault_by_its_exact_name_and_says_so_when_no_vault_has_the_name(
    oc: OneCLI, made: Made
) -> None:
    vault = made.vault
    assert vault is not None, "setup failed"
    assert oc.vaults.get_by_name(made.tag).id == vault.id
    with pytest.raises(OneCLIError):
        oc.vaults.get_by_name(f"{made.tag}-no-such-vault")


def test_a_session_for_a_sandbox_has_everything_the_sandbox_needs(
    oc: OneCLI, made: Made, raw: httpx2.Client
) -> None:
    # A vault by name, all services, a lifetime.
    vault = made.vault
    assert vault is not None, "setup failed"
    sandbox_session = oc.agent_sessions.create(
        vault_name=made.tag, services="all", ttl_seconds=300, provider="sdk-live", kind="test"
    )
    made.sandbox_session = sandbox_session
    assert sandbox_session.vault_id == vault.id
    assert sandbox_session.service_count == 2
    assert sandbox_session.expires_at is not None
    ends = datetime.fromisoformat(sandbox_session.expires_at)
    lives_for = (ends - datetime.now(UTC)).total_seconds()
    assert 270 < lives_for < 330

    # What can be printed holds no token.
    token = sandbox_session.token
    for shown in (repr(sandbox_session), str(sandbox_session), repr(vars(sandbox_session))):
        assert token not in shown
    assert token not in sandbox_session.setup_command
    assert sandbox_session.env["ONECLI_AGENT_TOKEN"] == token
    assert sandbox_session.env["ONECLI_API_HOST"] == URL

    # The SDK builds the environment itself. The served connect script writes
    # its own copy: every name it exports must be one the SDK gives too.
    script = raw.get(f"{URL}/v1/install/connect").text
    script_names = set(re.findall(r'say "export ([A-Za-z_]+)=', script))
    assert len(script_names) >= 15
    assert script_names <= set(sandbox_session.env)
    # The script reads these from the environment, so the files land where the environment points.
    assert "ONECLI_AGENT_TOKEN" in script
    assert "ONECLI_HOME" in script
    assert "ONECLI_PROFILE" in script
    assert "ONECLI_AGENT_CREDENTIAL" not in script


def test_a_token_you_hold_gives_the_same_sandbox_settings_as_the_session_that_was_started(
    made: Made,
) -> None:
    sandbox_session = made.sandbox_session
    assert sandbox_session is not None, "setup failed"
    with OneCLI.agent_session(token=sandbox_session.token, url=URL) as me:
        mine = me.sandbox()
    assert isinstance(mine, SandboxSession)
    assert not isinstance(mine, AgentSession)
    assert mine.id == sandbox_session.id
    assert mine.vault_id == sandbox_session.vault_id
    assert mine.env == sandbox_session.env
    assert mine.allow_hosts == sandbox_session.allow_hosts
    assert mine.setup_command == sandbox_session.setup_command
    assert mine.base_url("httpbin.org") == sandbox_session.base_url("httpbin.org")
    for shown in (repr(mine), str(mine), repr(vars(mine))):
        assert sandbox_session.token not in shown


def test_the_gateway_takes_the_address_form_with_the_sessions_token_and_refuses_it_without(
    made: Made, raw: httpx2.Client
) -> None:
    sandbox_session = made.sandbox_session
    assert sandbox_session is not None, "setup failed"
    base = sandbox_session.base_url("httpbin.org")
    bare = raw.get(f"{base}/headers")
    assert bare.status_code == UNAUTHENTICATED
    assert bare.headers.get("x-onecli-decision") == "unauthenticated"

    signed = {"Authorization": f"Bearer {sandbox_session.token}"}
    answer = raw.get(f"{base}/headers", headers=signed)
    # A new session can take a moment to reach the gateway.
    for _ in range(5):
        if answer.status_code != UNAUTHENTICATED:
            break
        time.sleep(2)
        answer = raw.get(f"{base}/headers", headers=signed)
    # The gateway let the call through: it adds this header only when it refuses one.
    assert answer.headers.get("x-onecli-decision") is None
    # httpbin.org echoes the headers it got. It is not ours, so only a good answer is read.
    if answer.status_code == OK:
        assert f"live-test-value-{made.tag}" in answer.text
        assert sandbox_session.token not in answer.text


def test_a_session_ends_itself_with_its_own_token_end_is_safe_to_call_twice_and_the_token_stops(
    oc: OneCLI, made: Made
) -> None:
    sandbox_session = made.sandbox_session
    assert sandbox_session is not None, "setup failed"
    with OneCLI.agent_session(token=sandbox_session.token, url=URL) as me:
        me.end()
        me.end()
    sandbox_session.end()
    sandbox_session.end()
    assert oc.agent_sessions.get(sandbox_session.id).status == "ended"
    with OneCLI.agent_session(token=sandbox_session.token, url=URL) as again:
        assert status_of(again.status) == UNAUTHENTICATED
    # An ended session takes no change.
    assert (
        status_of(lambda: oc.agent_sessions.extend(sandbox_session.id, ttl_seconds=600)) == CONFLICT
    )
    ended = oc.agent_sessions.list(vault=sandbox_session.vault_id, status="ended").data
    assert sandbox_session.id in [s.id for s in ended]


def test_the_lists_filter(oc: OneCLI, made: Made) -> None:
    # By now the vault has one live session, renamed and given one service,
    # and one ended session that was given both.
    vault, given, held = made.vault, made.given, made.held
    live, ended = made.session, made.sandbox_session
    assert vault is not None, "setup failed"
    assert given is not None, "setup failed"
    assert held is not None, "setup failed"
    assert live is not None, "setup failed"
    assert ended is not None, "setup failed"

    def ids(
        *,
        q: str | None = None,
        service: str | None = None,
        status: Literal["live", "ended"] | None = None,
    ) -> list[str]:
        page = oc.agent_sessions.list(vault=vault.id, q=q, service=service, status=status)
        return sorted(s.id for s in page.data)

    assert ids() == sorted([live.id, ended.id])
    # The name contains it, in any case.
    assert ids(q=f"{made.tag}-RENAMED".upper()) == [live.id]
    assert ids(q=f"{made.tag}-no-such-session") == []
    assert ids(status="live") == [live.id]
    assert ids(status="ended") == [ended.id]
    assert ids(service=given.id) == sorted([live.id, ended.id])
    assert ids(service=held.id) == [ended.id]
    assert ids(service=held.id, status="live") == []
    # An id that names nothing you can see: an empty list.
    assert ids(service=f"no-such-service-{made.tag}") == []
    # Page by page.
    paged = [s.id for s in oc.agent_sessions.iterate(vault=vault.id, limit=1)]
    assert sorted(paged) == sorted([live.id, ended.id])

    asked, more = made.asked, made.more
    if APPROVE_KEY and asked is not None and more is not None:
        with OneCLI(key=APPROVE_KEY, url=URL) as approver:

            def requests(status: AccessRequestStatus | None = None) -> list[str]:
                page = approver.access_requests.list(session=live.id, status=status)
                return sorted(r.id for r in page.data)

            assert requests() == sorted([asked.id, more.id])
            assert requests("allowed") == [asked.id]
            assert requests("denied") == [more.id]
            assert requests("pending") == []
            every = [r.id for r in approver.access_requests.iterate(session=live.id, limit=1)]
            assert sorted(every) == sorted([asked.id, more.id])


def use_auth_key(
    oc: OneCLI, made: Made, raw: httpx2.Client, identity: Identity, auth_key: CreatedAuthKey
) -> None:
    """What the identity part does with a new auth key, until the key is revoked."""
    vault, given, session = made.vault, made.given, made.session
    assert vault is not None, "setup failed"
    assert given is not None, "setup failed"
    assert session is not None, "setup failed"
    with OneCLI.identity(auth_key=auth_key.key, url=URL) as own:
        me = own.me()
        assert (me.identity.id, me.identity.kind) == (identity.id, "vault")
        assert (me.identity.vault_id, me.identity.can_change) == (vault.id, False)
        assert (me.auth_key.id, me.auth_key.expires_at) == (auth_key.id, auth_key.expires_at)
        # It reaches its one vault, and sees names, never a value.
        assert [v.id for v in own.vaults.list().data] == [vault.id]
        assert f"live-test-value-{made.tag}" not in as_json(own.services.list(vault.id).data)
        # A managing call answers 403 and says why.
        refused = make_vault_with(raw, auth_key.key)
        assert refused.status_code == FORBIDDEN
        assert "identity_not_allowed" in refused.text

        # No vault named: the identity has one.
        started = own.agent_sessions.create(
            services=[given.id], name=f"{made.tag}-by-identity", ttl_seconds=600
        )
        try:
            assert started.vault_id == vault.id
            starter = started.started_by
            assert starter is not None
            assert (starter.via, starter.person) == ("identity", None)
            assert starter.identity is not None
            assert (starter.identity.id, starter.identity.kind) == (identity.id, "vault")
            # It lists only what it started, and the owner finds those by the identity.
            assert [s.id for s in own.agent_sessions.list().data] == [started.id]
            found = oc.agent_sessions.list(identity=identity.id).data
            assert [s.id for s in found] == [started.id]
            assert status_of(lambda: own.agent_sessions.get(session.id)) == NOT_FOUND

            # Revoked: the key answers 401 at once, and the session it started keeps running.
            oc.auth_keys.revoke(identity.id, auth_key.id)
            assert status_of(own.me) == UNAUTHENTICATED
            assert oc.agent_sessions.get(started.id).status == "live"
            assert oc.auth_keys.list(identity.id).data == []
        finally:
            quietly(lambda: oc.agent_sessions.end(started.id))


def test_makes_an_identity_and_an_auth_key_starts_a_session_with_it_and_a_revoked_key_is_401(
    oc: OneCLI, made: Made, raw: httpx2.Client
) -> None:
    vault = made.vault
    assert vault is not None, "setup failed"
    identity = oc.identities.create(
        vault.id, name=f"{made.tag}-identity", description="Made by the SDK's live test."
    )
    try:
        assert (identity.kind, identity.vault_id, identity.owner) == ("vault", vault.id, None)
        assert (identity.paused, identity.auth_key_count) == (False, 0)
        assert [i.id for i in oc.identities.list(vault.id).data] == [identity.id]
        computers = oc.identities.list(vault.id, kind="computer").data
        assert identity.id not in [i.id for i in computers]

        auth_key = oc.auth_keys.create(identity.id, name=f"{made.tag}-key", expires_in_days=1)
        assert type(auth_key) is CreatedAuthKey
        assert auth_key.key not in f"{auth_key!r} {auth_key}"
        # The list never shows the key itself.
        listed = oc.auth_keys.list(identity.id).data
        assert [k.id for k in listed] == [auth_key.id]
        assert auth_key.key not in as_json(listed)
        # A second key of the same name is refused while the first one lives.
        with pytest.raises(OneCLIApiError) as taken:
            oc.auth_keys.create(identity.id, name=f"{made.tag}-key")
        assert taken.value.status_code == CONFLICT
        assert taken.value.details[0].issue == "name_taken"

        # The owner part refuses the auth key before any call.
        with pytest.raises(OneCLIError, match=r"OneCLI\.identity\(\)"):
            OneCLI(key=auth_key.key, url=URL)

        use_auth_key(oc, made, raw, identity, auth_key)
    finally:
        # Deleting the identity revokes its keys and ends its sessions.
        # No check in here: one that fails would hide the error of the lines above.
        quietly(lambda: oc.identities.delete(identity.id))
    assert status_of(lambda: oc.identities.get(identity.id)) == NOT_FOUND
    made.cleanup.append(f"identity {identity.id}: 404")


@pytest.mark.skipif(not OTHER_KEY, reason="set ONECLI_LIVE_KEY_OTHER to run it")
def test_another_organizations_key_cannot_see_what_this_test_made(made: Made) -> None:
    vault, given, session = made.vault, made.given, made.session
    assert vault is not None, "setup failed"
    assert given is not None, "setup failed"
    assert session is not None, "setup failed"
    with OneCLI(key=OTHER_KEY, url=URL) as other:
        assert status_of(lambda: other.vaults.get(vault.id)) == NOT_FOUND
        assert status_of(lambda: other.services.get(given.id)) == NOT_FOUND
        assert status_of(lambda: other.agent_sessions.get(session.id)) == NOT_FOUND
        assert status_of(lambda: other.agent_sessions.end(session.id)) == NOT_FOUND
        start = status_of(lambda: other.agent_sessions.create(vault_id=vault.id, services="all"))
        assert start == NOT_FOUND
