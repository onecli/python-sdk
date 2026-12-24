"""The enums the SDK names by hand are the spec's, value for value.

``onecli.types`` writes them out so a caller can name them. The spec is the
source: a value the API adds (``paused``, a fourth session status) has to be
added here too, and this test fails until it is.
"""

from __future__ import annotations

import json
import typing
from pathlib import Path
from typing import Any, cast

import pytest

from onecli import types
from onecli.types import _openapi

SPEC = Path(__file__).resolve().parents[1] / "openapi" / "v2.json"

# The SDK's name, and where the spec states the same enum.
PINNED: dict[str, list[tuple[str, ...]]] = {
    "ServiceKind": [("Service", "kind")],
    "ServiceState": [("Service", "state")],
    "AgentSessionStatus": [
        ("AgentSession", "status"),
        ("AgentSessionSummary", "status"),
        ("StartedAgentSession", "status"),
    ],
    "AgentSessionServiceKind": [("AgentSessionService", "kind")],
    "IdentityKind": [("OwnIdentity", "identity", "kind"), ("AgentSessionStartingIdentity", "kind")],
    "ApprovalDecision": [("ApprovalDecision", "decision")],
    "OrgMcpAppId": [("OrgMcpApp", "id"), ("McpApp", "id")],
    "OrgRuleAction": [("OrgRuleCreate", "action"), ("OrgRuleUpdate", "action")],
    "RateLimitWindow": [("OrgRuleCreate", "rateLimitWindow")],
}


def spec_enum(schema: str, *fields: str) -> list[str]:
    schemas = cast(
        "dict[str, Any]", json.loads(SPEC.read_text(encoding="utf-8"))["components"]["schemas"]
    )
    node = schemas[schema]
    for field in fields:
        node = node["properties"][field]
    return cast("list[str]", node["enum"])


@pytest.mark.parametrize("name", sorted(PINNED))
def test_a_named_enum_has_the_specs_values(name: str) -> None:
    ours = list(typing.get_args(getattr(types, name)))
    for schema, *fields in PINNED[name]:
        where = ".".join([schema, *fields])
        assert ours == spec_enum(schema, *fields), f"{name} against {where}"


def test_the_error_codes_are_the_specs() -> None:
    spec = cast("dict[str, Any]", json.loads(SPEC.read_text(encoding="utf-8")))
    error = spec["components"]["schemas"]["Error"]["properties"]["error"]
    assert list(typing.get_args(types.ApiErrorCode)) == error["properties"]["code"]["enum"]


def test_a_person_can_approve_a_whole_command() -> None:
    assert typing.get_args(types.ApprovalDecision) == (
        "approve",
        "deny",
        "always_allow",
        "approve_command",
    )
    # A waiting request names the command it came from, or None.
    command = typing.get_type_hints(_openapi.Approval)["command"]
    assert set(typing.get_args(command)) == {str, type(None)}


def test_a_calls_outcome_can_say_that_its_command_was_approved() -> None:
    assert "command_approved" in spec_enum("AgentSessionCallOutcome", "state")
    outcome = _openapi.AgentSessionCallOutcome.model_validate(
        {
            "id": "3f9a1c52-7b0e-4d6a-9c1f-5e2b8a7d4c10",
            "state": "command_approved",
            "method": "HEAD",
            "host": "acme-reports.s3.amazonaws.com:443",
            "path": "/2026/q4.csv",
            "createdAt": "2026-12-22T10:00:00.000Z",
            "expiresAt": "2026-12-22T10:17:42.000Z",
            "approveUrl": "https://app.onecli.sh/approve/krhfdidgdklvzgkh/8d2f6b1e-4c7a-4e3b-a915-62f0d8c3b7e4",
            "answer": None,
            "readAgain": False,
        }
    )
    # Nothing was sent, so there is no answer and nothing to read again.
    assert outcome.state == "command_approved"
    assert outcome.answer is None
    assert outcome.read_again is False


def test_a_sessions_waiting_call_says_whether_it_has_a_command() -> None:
    call = {
        "id": "3f9a1c52-7b0e-4d6a-9c1f-5e2b8a7d4c10",
        "method": "POST",
        "host": "api.example.com:443",
        "path": "/v1/refunds",
        "createdAt": "2026-12-22T10:00:00.000Z",
        "expiresAt": "2026-12-22T10:15:00.000Z",
        "kept": True,
        "state": "waiting",
        "commandOnly": False,
        "hasCommand": True,
    }
    listed = _openapi.AgentSessionHeldCallList.model_validate(
        {
            "data": [call, {**call, "id": "c2", "hasCommand": False}],
            "nextCursor": None,
            "approveUrl": "https://app.onecli.sh/approve/krhfdidgdklvzgkh/8d2f6b1e-4c7a-4e3b-a915-62f0d8c3b7e4",
        }
    )
    # Its person can approve the whole command of the first, and only the call of the second.
    assert [held.has_command for held in listed.data] == [True, False]
    assert [held.command_only for held in listed.data] == [False, False]


def test_a_session_has_four_statuses_and_paused_is_one() -> None:
    assert typing.get_args(types.AgentSessionStatus) == ("live", "paused", "expired", "ended")


def test_an_activity_row_says_how_a_held_request_ended_cancelled_too() -> None:
    approval = typing.get_type_hints(types.Activity)["approval"]
    ended = [value for part in typing.get_args(approval) for value in typing.get_args(part)]
    assert ended == ["approved", "denied", "expired", "cancelled"]
    assert ended == [value for value in spec_enum("Activity", "approval") if value is not None]


def test_an_activity_row_says_who_answered() -> None:
    row: dict[str, Any] = {
        "id": "r1",
        "createdAt": "2026-12-22T10:00:00.000Z",
        "vaultId": "v1",
        "sessionId": "s1",
        "sessionName": "nightly",
        "method": "POST",
        "host": "api.example.com",
        "path": "/v1/refunds",
        "provider": "",
        "status": 200,
        "latencyMs": 120,
        "result": "approval",
        "approval": "approved",
        "answeredBy": {"person": "Jane Doe", "left": False},
        "serviceIds": [],
        "services": [],
    }
    answered = types.Activity.model_validate(row).answered_by
    assert answered is not None
    assert (answered.person, answered.left) == ("Jane Doe", False)
    # Somebody removed from the organization has no name to give.
    gone = types.Activity.model_validate(
        {**row, "answeredBy": {"person": None, "left": True}}
    ).answered_by
    assert gone is not None
    assert (gone.person, gone.left) == (None, True)
    assert types.Activity.model_validate({**row, "answeredBy": None}).answered_by is None
    # Always there: a row without it is not one the API sends.
    del row["answeredBy"]
    with pytest.raises(ValueError, match="answeredBy"):
        types.Activity.model_validate(row)
