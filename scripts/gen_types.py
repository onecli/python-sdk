"""Make src/onecli/types/_openapi.py from the server's API description.

    uv run python scripts/gen_types.py                 # write the file
    uv run python scripts/gen_types.py --check         # change nothing, exit 1 when out of date
    uv run python scripts/gen_types.py --spec <file>   # read another copy of the spec

The file is made by datamodel-code-generator (a pinned dev dependency) from
openapi/v2.json, the way node-sdk makes src/v2/openapi.ts. Never edit it by
hand. Before the generator runs, this script prepares the description:

- Limits (lengths, patterns, ranges, formats) and defaults are taken out. The
  server judges every value, as it does for node-sdk, so the SDK never refuses
  a value the server would take.
- `additionalProperties: false` is taken out: a field the SDK does not know is
  kept, never refused.
- A schema in RENAMES gets another name: where the SDK's own class has the
  spec's, and where node-sdk has a shorter one.
- Objects written inline in a union are given the names in NAMES, so the
  public types have stable, readable names. A new inline object in a union
  stops this script until it is named here.

After the generator runs, every enum of two or more values is read open (a
value a newer server adds is kept, not refused) and the fields in SECRETS are
left out of repr and of a model dump.
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "openapi" / "v2.json"
OUT = ROOT / "src" / "onecli" / "types" / "_openapi.py"

HEADER = (
    "# Made by scripts/gen_types.py from openapi/v2.json. Do not edit: run\n"
    "# `uv run python scripts/gen_types.py` after the spec changes.\n"
)

# Keys that limit or describe a value. The server checks them; the SDK does not.
LIMITS = frozenset(
    {
        "default",
        "example",
        "examples",
        "exclusiveMaximum",
        "exclusiveMinimum",
        "format",
        "maxItems",
        "maxLength",
        "maximum",
        "minItems",
        "minLength",
        "minimum",
        "pattern",
        "uniqueItems",
    }
)

# Inline objects and the names they get, by their place under
# components/schemas. Places are read in this order, so a place may start at a
# name given above it. Two places may share a name only when their schemas are
# the same.
NAMES: dict[str, str] = {
    "ServiceCreate/oneOf/0": "ApiKeyCreate",
    "ServiceCreate/oneOf/1": "LlmKeyCreate",
    "ServiceCreate/oneOf/2": "AppServiceCreate",
    "ApiKeyCreate/properties/injectionConfig/anyOf/0": "HeaderInjection",
    "ApiKeyCreate/properties/injectionConfig/anyOf/1": "QueryParamInjection",
    "ApiKeyCreate/properties/injectionConfig/anyOf/2": "PathTemplateInjection",
    "ApiKeyCreate/properties/injectionConfig/anyOf/3": "PathRegexInjection",
    "ConnectSourceBody/oneOf/0": "ConnectOnePassword",
    "ConnectSourceBody/oneOf/1": "ConnectBitwarden",
    "ApiKeyCreate/properties/source": "KeySourceWrite",
    "LlmKeyCreate/properties/source": "KeySourceWrite",
    "ReplaceServiceValue/properties/source": "KeySourceWrite",
    "ServiceUpdate/anyOf/0": "ServiceRename",
    "ServiceUpdate/anyOf/1": "ServiceMove",
    "ServiceUpdate/anyOf/2": "ServicePlainHttp",
    "ServiceUpdate/anyOf/3": "ServiceOnOff",
    "ServicePermissionsWrite/properties/tools/items": "ToolPermissionWrite",
    "OrgRule/properties/targets/items/anyOf/0": "OrgRuleAppTarget",
    "OrgRule/properties/targets/items/anyOf/1": "OrgRuleConnectionTarget",
    "OrgRule/properties/targets/items/anyOf/2": "OrgRuleSecretTarget",
    "OrgRule/properties/targets/items/anyOf/3": "OrgRuleNetworkTarget",
    "OrgRule/properties/conditions/anyOf/0/items": "OrgRuleCondition",
    "OrgRuleCreate/properties/targets/items/oneOf/0": "AppTarget",
    "OrgRuleCreate/properties/targets/items/oneOf/1": "ConnectionTarget",
    "OrgRuleCreate/properties/targets/items/oneOf/2": "SecretTarget",
    "OrgRuleCreate/properties/targets/items/oneOf/3": "NetworkTarget",
    "OrgRuleCreate/properties/conditions/items": "OrgRuleCondition",
    "OrgRuleUpdate/properties/targets/items/oneOf/0": "AppTarget",
    "OrgRuleUpdate/properties/targets/items/oneOf/1": "ConnectionTarget",
    "OrgRuleUpdate/properties/targets/items/oneOf/2": "SecretTarget",
    "OrgRuleUpdate/properties/targets/items/oneOf/3": "NetworkTarget",
    "OrgRuleUpdate/properties/conditions/items": "OrgRuleCondition",
    "OrgRuleIdentityWrite/oneOf/0": "UserRuleIdentity",
    "OrgRuleIdentityWrite/oneOf/1": "GroupRuleIdentity",
    "OrgRuleIdentityWrite/oneOf/2": "VaultRuleIdentity",
    "Me/properties/user": "MeAccount",
    "AgentSessionDetails/properties/vault": "AgentSessionVault",
    "AgentSessionSummary/properties/vault": "AgentSessionVault",
    "StartedAgentSession/properties/vault": "AgentSessionVault",
    "Signup/properties/identity": "SignupIdentity",
    "StartedSignup/properties/identity": "SignupIdentity",
    "ChangedSignup/properties/identity": "SignupIdentity",
    "ClaimVault/anyOf/0": "ClaimExistingVault",
    "ClaimVault/anyOf/1": "ClaimNewVault",
    "McpAuthorizationDecision/oneOf/0": "McpAuthorizationApprove",
    "McpAuthorizationDecision/oneOf/1": "McpAuthorizationDeny",
    # The service a check answer names, by its id. SessionCheckService is the
    # check body that asks about a service, as in node-sdk.
    "SessionCheck/properties/service": "SessionCheckServiceId",
}

# Schemas that get another name here, by their name in the spec. The SDK's own
# class AgentSession (a started session with its token) has the spec's name,
# so the plain answer of a read is AgentSessionDetails, as in node-sdk.
RENAMES: dict[str, str] = {
    "AgentSession": "AgentSessionDetails",
    # Short names for what the session's own part answers, as in node-sdk.
    "AgentSessionCheck": "SessionCheck",
    "AgentSessionCheckRequest": "SessionCheckRequest",
    "AgentSessionCheckCall": "SessionCheckCall",
    "AgentSessionCheckService": "SessionCheckService",
    "AgentSessionCheckUnknown": "SessionCheckUnknown",
    "AgentSessionGateway": "SessionGateway",
    "AgentSessionOwnService": "OwnService",
    # The SDK's own class CreatedAuthKey (a new auth key, with the key kept out
    # of every print) has the spec's name, so the plain answer is NewAuthKey,
    # as in node-sdk. IdentitySelf is node-sdk's name too.
    "CreatedAuthKey": "NewAuthKey",
    "OwnIdentity": "IdentitySelf",
}

# Fields that hold a secret the server shows once. They never show in repr()
# and are left out of model_dump() and model_dump_json(): read the attribute.
# A model that only inherits such a field from another one here is fine too.
SECRETS: dict[str, tuple[str, ...]] = {
    "ConnectBitwarden": ("pairing_code",),
    "ConnectOnePassword": ("service_account_token",),
    "CreatedKey": ("key",),
    "NewAuthKey": ("key",),
    "SignupKey": ("key",),
    "StartedAgentSession": ("token",),
    # The claim link holds the claim token, and the code proves the claim.
    "StartedSignup": ("claim_url", "code", "key"),
}

# Every model's fields are resolved at import, so code that reads model_fields
# (the SDK's loose reading of an answer) sees real types, not forward references.
REBUILD = """

def _rebuild_all() -> None:
    for value in list(globals().values()):
        if isinstance(value, type) and issubclass(value, Model) and value is not Model:
            value.model_rebuild()


_rebuild_all()
"""

GENERATOR_ARGS = [
    "--input-file-type",
    "openapi",
    "--output-model-type",
    "pydantic_v2.BaseModel",
    "--target-python-version",
    "3.11",
    "--base-class",
    "onecli.types._base.Model",
    "--snake-case-field",
    "--use-annotated",
    "--use-standard-collections",
    "--use-union-operator",
    "--enum-field-as-literal",
    "all",
    "--use-one-literal-as-default",
    "--use-schema-description",
    "--use-field-description",
    "--disable-timestamp",
    "--use-double-quotes",
    "--collapse-root-models",
    "--strict-nullable",
    "--keep-model-order",
    "--naming-strategy",
    "full-path",
    "--formatters",
    "builtin",
]


class GenError(Exception):
    """The description holds something this script does not handle yet."""


def _dict(node: Any) -> dict[str, Any] | None:
    return cast("dict[str, Any]", node) if isinstance(node, dict) else None


def _list(node: Any) -> list[Any] | None:
    return cast("list[Any]", node) if isinstance(node, list) else None


def _strip(node: Any, *, in_properties: bool = False) -> Any:
    """Drop limits, defaults and `additionalProperties: false`. Property names are kept."""
    items = _list(node)
    if items is not None:
        return [_strip(item) for item in items]
    fields = _dict(node)
    if fields is None:
        return node
    out: dict[str, Any] = {}
    for key, value in fields.items():
        if not in_properties:
            if key in LIMITS:
                continue
            # Unknown fields are always kept, so only a map's value schema matters.
            if key == "additionalProperties" and value in (False, True, {}):
                continue
        out[key] = _strip(value, in_properties=key == "properties" and not in_properties)
    return out


def _at(schemas: dict[str, Any], place: str) -> tuple[Any, str | int, Any]:
    """The parent, the key and the node at a place like `Service/properties/x/anyOf/0`."""
    parts: list[str | int] = [int(p) if p.isdigit() else p for p in place.split("/")]
    parent: Any = schemas
    for part in parts[:-1]:
        parent = parent[part]
    last = parts[-1]
    return parent, last, parent[last]


def _name_inline(schemas: dict[str, Any]) -> None:
    for place, name in NAMES.items():
        try:
            parent, key, node = _at(schemas, place)
        except (KeyError, IndexError, TypeError):
            msg = f"NAMES has {place}, which the spec no longer has."
            raise GenError(msg) from None
        ref = _dict(node)
        if ref is not None and "$ref" in ref:
            if ref["$ref"] != f"#/components/schemas/{name}":
                msg = f"{place} is already a reference to another schema."
                raise GenError(msg)
            continue
        if name in schemas and schemas[name] != node:
            msg = f"{place} would be {name}, but {name} is already another schema."
            raise GenError(msg)
        schemas[name] = node
        parent[key] = {"$ref": f"#/components/schemas/{name}"}


def _inline_object(member: Any) -> str | None:
    """Where a union member holds an object with properties.

    "" when it is one, "/items" when its items are, None when neither.
    """
    fields = _dict(member)
    if fields is None:
        return None
    if "properties" in fields:
        return ""
    items = _dict(fields.get("items"))
    if fields.get("type") == "array" and items is not None and "properties" in items:
        return "/items"
    return None


def _unnamed_union_objects(node: Any, place: str = "") -> list[str]:
    """Inline objects still left in a union. The generator would number their names."""
    found: list[str] = []
    items = _list(node)
    if items is not None:
        for i, item in enumerate(items):
            found.extend(_unnamed_union_objects(item, f"{place}/{i}"))
        return found
    for key, value in (_dict(node) or {}).items():
        here = f"{place}/{key}".lstrip("/")
        members = _list(value) if key in {"oneOf", "anyOf"} else None
        for i, member in enumerate(members or []):
            suffix = _inline_object(member)
            if suffix is not None:
                found.append(f"{here}/{i}{suffix}")
        found.extend(_unnamed_union_objects(value, here))
    return found


def _rename(node: Any) -> Any:
    """Point every reference to a schema in RENAMES at its new name."""
    items = _list(node)
    if items is not None:
        return [_rename(item) for item in items]
    fields = _dict(node)
    if fields is None:
        return node
    out: dict[str, Any] = {}
    for key, value in fields.items():
        if key == "$ref" and isinstance(value, str):
            name = value.removeprefix("#/components/schemas/")
            out[key] = f"#/components/schemas/{RENAMES.get(name, name)}"
        else:
            out[key] = _rename(value)
    return out


def _rename_schemas(schemas: dict[str, Any]) -> dict[str, Any]:
    for old, new in RENAMES.items():
        if old not in schemas:
            msg = f"RENAMES has {old}, which the spec no longer has."
            raise GenError(msg)
        if new in schemas:
            msg = f"RENAMES would make {old} into {new}, but the spec has a {new} already."
            raise GenError(msg)
    return {RENAMES.get(name, name): _rename(schema) for name, schema in schemas.items()}


def prepare(spec: dict[str, Any]) -> dict[str, Any]:
    """The description the generator reads: the schemas only, prepared."""
    schemas = _rename_schemas(_strip(copy.deepcopy(spec["components"]["schemas"])))
    _name_inline(schemas)
    left = _unnamed_union_objects(schemas)
    if left:
        msg = "Name these inline objects in NAMES:\n  " + "\n  ".join(left)
        raise GenError(msg)
    return {
        "openapi": spec["openapi"],
        "info": spec["info"],
        "paths": {},
        "components": {"schemas": schemas},
    }


def _matching_bracket(text: str, start: int) -> int:
    """The index of the `]` that closes the `[` at `start`. Brackets in strings do not count."""
    depth = 0
    quote: str | None = None
    i = start
    while i < len(text):
        ch = text[i]
        if quote is not None:
            if ch == "\\":
                i += 1  # the next character is escaped
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    msg = "Unbalanced brackets in the generated code."
    raise GenError(msg)


def _open_enums(code: str) -> str:
    """Wrap every Literal of two or more values as Annotated[Literal[...], OpenEnum]."""
    out: list[str] = []
    i = 0
    marker = "Literal["
    while True:
        j = code.find(marker, i)
        if j == -1:
            out.append(code[i:])
            return "".join(out)
        end = _matching_bracket(code, j + len(marker) - 1)
        literal = code[j : end + 1]
        values = ast.literal_eval("[" + literal[len(marker) : -1] + "]")
        out.append(code[i:j])
        out.append(f"Annotated[{literal}, OpenEnum]" if len(values) > 1 else literal)
        i = end + 1


def _hide_secrets(code: str) -> str:
    for model, fields in SECRETS.items():
        head = re.search(rf"^class {model}\((.*?)\):\n", code, flags=re.MULTILINE)
        if head is None:
            msg = f"SECRETS names {model}, which the generated code does not have."
            raise GenError(msg)
        base = head.group(1)
        body_start = head.end()
        nxt = re.search(r"^class ", code[body_start:], flags=re.MULTILINE)
        body_end = body_start + nxt.start() if nxt else len(code)
        body = code[body_start:body_end]
        for field in fields:
            plain = re.compile(rf"^(    {field}: )(?!Annotated\[)(.+)$", flags=re.MULTILINE)
            aliased = re.compile(
                rf"^(    {field}: Annotated\[.*Field\()(.*)(\)\])$", flags=re.MULTILINE
            )
            if aliased.search(body):
                body = aliased.sub(r"\1\2, repr=False, exclude=True\3", body, count=1)
            elif plain.search(body):
                body = plain.sub(r"\1Annotated[\2, Field(repr=False, exclude=True)]", body, count=1)
            elif field not in SECRETS.get(base, ()):
                msg = f"SECRETS names {model}.{field}, which the generated code does not have."
                raise GenError(msg)
        code = code[:body_start] + body + code[body_end:]
    return code


def _ruff(args: list[str], code: str) -> str:
    result = subprocess.run(  # noqa: S603 - fixed arguments, run on our own code
        [sys.executable, "-m", "ruff", *args, "--stdin-filename", str(OUT), "-"],
        input=code,
        capture_output=True,
        text=True,
        check=False,
        cwd=ROOT,
    )
    if result.returncode != 0:
        msg = f"ruff {' '.join(args)} failed:\n{result.stderr}"
        raise GenError(msg)
    return result.stdout


def generate(spec_file: Path = SPEC) -> str:
    """The code of src/onecli/types/_openapi.py for a copy of the spec."""
    spec = json.loads(spec_file.read_text(encoding="utf-8"))
    prepared = prepare(spec)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "v2.json"
        dst = Path(tmp) / "out.py"
        src.write_text(json.dumps(prepared), encoding="utf-8")
        result = subprocess.run(  # noqa: S603 - fixed arguments
            [
                sys.executable,
                "-m",
                "datamodel_code_generator",
                "--input",
                str(src),
                "--output",
                str(dst),
                *GENERATOR_ARGS,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            msg = f"datamodel-codegen failed:\n{result.stderr}"
            raise GenError(msg)
        code = dst.read_text(encoding="utf-8")

    numbered = re.findall(r"^class (\w*\d)\(", code, flags=re.MULTILINE)
    if numbered:
        msg = f"The generator numbered these names; name them in NAMES: {numbered}"
        raise GenError(msg)
    # Drop the generator's own header, which names a temp file.
    code = re.sub(r"\A(#[^\n]*\n)+\n*", "", code)
    code = _open_enums(code)
    code = _hide_secrets(code)
    code = code.replace(
        "from onecli.types._base import Model",
        "from onecli.types._base import Model, OpenEnum",
        1,
    )
    code = HEADER + "\n" + code + REBUILD
    code = _ruff(["check", "--fix", "--quiet", "--exit-zero"], code)
    return _ruff(["format", "--quiet"], code)


def main() -> int:
    """Write the file, or with --check say whether it is current."""
    parser = argparse.ArgumentParser(description="Make src/onecli/types/_openapi.py.")
    parser.add_argument("--check", action="store_true", help="exit 1 when the file is out of date")
    parser.add_argument("--spec", type=Path, default=SPEC, help="the spec to read")
    args = parser.parse_args()
    try:
        code = generate(args.spec)
    except GenError as error:
        print(f"gen_types: {error}", file=sys.stderr)
        return 2
    current = OUT.read_text(encoding="utf-8") if OUT.exists() else None
    if args.check:
        if current == code:
            print("src/onecli/types/_openapi.py matches openapi/v2.json")
            return 0
        print(
            "src/onecli/types/_openapi.py is out of date: run uv run python scripts/gen_types.py",
            file=sys.stderr,
        )
        return 1
    if current != code:
        OUT.write_text(code, encoding="utf-8")
        print("wrote src/onecli/types/_openapi.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
