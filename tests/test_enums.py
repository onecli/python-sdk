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

SPEC = Path(__file__).resolve().parents[1] / "openapi" / "v2.json"

# The SDK's name, and where the spec states the same enum.
PINNED: dict[str, list[tuple[str, ...]]] = {
    "ServiceKind": [("Service", "kind"), ("AccessRequestService", "kind")],
    "ServiceState": [("Service", "state")],
    "AgentSessionStatus": [
        ("AgentSession", "status"),
        ("AgentSessionSummary", "status"),
        ("StartedAgentSession", "status"),
        ("CollectedAgentSessionRequest", "status"),
    ],
    "AgentSessionServiceKind": [("AgentSessionService", "kind")],
    "IdentityKind": [("OwnIdentity", "identity", "kind"), ("AgentSessionStartingIdentity", "kind")],
    "AccessRequestKind": [("AccessRequest", "kind")],
    "AccessRequestStatus": [("AccessRequest", "status")],
    "ApprovalDecision": [("ApprovalDecision", "decision")],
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


def test_a_session_has_four_statuses_and_paused_is_one() -> None:
    assert typing.get_args(types.AgentSessionStatus) == ("live", "paused", "expired", "ended")
