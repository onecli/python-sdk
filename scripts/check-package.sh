#!/usr/bin/env bash
# Prove that the built package works for a real user.
#
#   bash scripts/check-package.sh
#
# It builds the sdist and the wheel (the wheel from the sdist, as pip would),
# checks what each holds and what the wheel says about itself, installs the
# wheel with the locked dependency versions into an empty virtualenv outside
# the repo, imports it there and makes one call through a stub transport,
# type-checks a small consumer file with pyright and mypy, both strict, at the
# oldest Python the package supports and at this one, and asks pyright whether
# every public name has a known type. Everything it makes is in a temp folder
# that is removed at the end.
set -euo pipefail

cd "$(dirname "$0")/.."
root=$PWD
# The PyPI name, and the import name. The file names write the PyPI name with _ for -.
name=onecli-sdk
module=onecli
stem=${name//-/_}

tmp=$(mktemp -d "${TMPDIR:-/tmp}/onecli-check-package.XXXXXX")
cleanup() {
  # Only the folder mktemp made above, never a path that lost its value.
  case "$tmp" in
    */onecli-check-package.??????) rm -rf -- "$tmp" ;;
  esac
}
trap cleanup EXIT

fail() {
  echo "check-package: $1" >&2
  exit 1
}

# Run a step quietly, and show what it said only when it fails.
quiet() {
  local what=$1
  shift
  "$@" > "$tmp/step.log" 2>&1 || {
    cat "$tmp/step.log" >&2
    fail "$what failed"
  }
}

version=$(uv version --short)
oldest=$(sed -n 's/^requires-python = ">=\([0-9.]*\)"$/\1/p' pyproject.toml)
[ -n "$oldest" ] || fail "pyproject.toml has no requires-python of the form >=X.Y"

# 1. Build, with nothing from tool.uv.sources, as a build from PyPI would be.
quiet "uv build" uv build --no-sources --out-dir "$tmp/dist"
sdist=$tmp/dist/$stem-$version.tar.gz
wheel=$tmp/dist/$stem-$version-py3-none-any.whl
[ -f "$sdist" ] || fail "uv build made no $(basename "$sdist")"
[ -f "$wheel" ] || fail "uv build made no $(basename "$wheel")"
# uv also writes a .gitignore there.
[ "$(find "$tmp/dist" -name '*.whl' -o -name '*.tar.gz' | wc -l | tr -d ' ')" = 2 ] \
  || fail "uv build made more than the sdist and the wheel"

# An empty virtualenv outside the repo, with the Python of the project's own
# environment (the one `uv sync` made, so UV_PYTHON and UV_PROJECT_ENVIRONMENT count).
project_python=$(uv run --locked python -c 'import sys; print(sys.executable)')
quiet "uv venv" uv venv --no-project --python "$project_python" "$tmp/venv"
python=$tmp/venv/bin/python

# 2. Each file holds the package's tracked files and its own metadata, nothing else.
git ls-files src/onecli | sed 's|^src/||' | sort > "$tmp/tracked.txt"
[ -s "$tmp/tracked.txt" ] || fail "git lists no file under src/onecli"
"$python" - "$sdist" "$wheel" "$stem" "$version" "$tmp/tracked.txt" << 'EOF'
import sys
import tarfile
import zipfile

sdist, wheel, stem, version, tracked_list = sys.argv[1:]
tracked = set(open(tracked_list, encoding="utf-8").read().split())


def check(kind, files, expected):
    extra = sorted(files - expected)
    missing = sorted(expected - files)
    if extra or missing:
        sys.exit(f"check-package: the {kind} holds {extra or 'nothing extra'} and lacks {missing or 'nothing'}")


top = f"{stem}-{version}"
with tarfile.open(sdist) as archive:
    sdist_files = {m.name for m in archive.getmembers() if not m.isdir()}
# uv_build writes the pyproject.toml it read as pyproject.toml.orig.
meta = {"PKG-INFO", "pyproject.toml", "pyproject.toml.orig", "LICENSE", "README.md"}
check("sdist", sdist_files, {f"{top}/{f}" for f in meta} | {f"{top}/src/{f}" for f in tracked})

with zipfile.ZipFile(wheel) as archive:
    wheel_files = {n for n in archive.namelist() if not n.endswith("/")}
info = f"{top}.dist-info"
meta = {"METADATA", "WHEEL", "RECORD", "licenses/LICENSE"}
check("wheel", wheel_files, {f"{info}/{f}" for f in meta} | tracked)
if not any(f.endswith("/py.typed") for f in wheel_files):
    sys.exit("check-package: the wheel lacks py.typed")
print(f"files: the sdist holds {len(sdist_files)} and the wheel {len(wheel_files)}, all of them expected")
EOF

# 3. The wheel's metadata says what pyproject.toml says, and the README is its description.
"$python" - "$wheel" "$name" "$stem" "$version" "$oldest" "$root" << 'EOF'
import email.parser
import email.policy
import pathlib
import sys
import tomllib
import zipfile

wheel, name, stem, version, oldest, root = sys.argv[1:]
with zipfile.ZipFile(wheel) as archive:
    text = archive.read(f"{stem}-{version}.dist-info/METADATA").decode()
    tags = archive.read(f"{stem}-{version}.dist-info/WHEEL").decode()
meta = email.parser.Parser(policy=email.policy.compat32).parsestr(text)
project = tomllib.loads((pathlib.Path(root) / "pyproject.toml").read_text(encoding="utf-8"))["project"]
readme = (pathlib.Path(root) / "README.md").read_text(encoding="utf-8")


def want(field, value):
    if meta[field] != value:
        sys.exit(f"check-package: the wheel's {field} is {meta[field]!r}, not {value!r}")


want("Name", name)
want("Version", version)
want("Requires-Python", f">={oldest}")
want("License-Expression", project["license"])
want("Description-Content-Type", "text/markdown")
if sorted(meta.get_all("Requires-Dist") or []) != sorted(project["dependencies"]):
    sys.exit("check-package: the wheel's Requires-Dist is not pyproject.toml's dependencies")
if meta.get_payload().strip() != readme.strip():
    sys.exit("check-package: the wheel's description is not README.md")
urls = {line.split(",", 1)[0] for line in meta.get_all("Project-URL") or []}
if urls != set(project["urls"]):
    sys.exit(f"check-package: the wheel's Project-URL names {sorted(urls)}")
if "Tag: py3-none-any" not in tags.splitlines():
    sys.exit("check-package: the wheel is not py3-none-any")
print(f"metadata: {name} {version}, Python >={oldest}, {len(project['dependencies'])} dependencies, the README")
EOF

# 4. Install the wheel with the versions uv.lock holds, and the checkers this repo uses.
quiet "uv export" uv export --locked --all-groups --no-emit-project --no-hashes --format requirements.txt -o "$tmp/locked.txt"
quiet "installing the wheel" uv pip install --python "$python" --constraints "$tmp/locked.txt" "$wheel" "pyright[nodejs]" mypy
mkdir "$tmp/consumer"

# Run a command in the consumer folder with the virtualenv active. pyright
# finds packages through the active environment (--verifytypes reads nothing else).
in_consumer() {
  (cd "$tmp/consumer" && VIRTUAL_ENV="$tmp/venv" PATH="$tmp/venv/bin:$PATH" "$@")
}

# 5. Load it from outside the repo: every public name, the version, one call.
(
  cd "$tmp/consumer"
  "$python" - "$version" << 'EOF'
import asyncio
import pathlib
import sys

import httpx2

import onecli
import onecli.gateway
import onecli.types
from onecli import TOKEN_PREFIXES, AsyncOneCLI, OneCLI

version = sys.argv[1]
package = pathlib.Path(onecli.__file__).parent
if not package.is_relative_to(sys.prefix):
    sys.exit(f"check-package: onecli was imported from {package}, not from the virtualenv")
if onecli.__version__ != version or onecli.SDK_VERSION != version:
    sys.exit(f"check-package: onecli says it is {onecli.__version__}, not {version}")
if not (package / "py.typed").is_file():
    sys.exit("check-package: the installed package lacks py.typed")
for module in (onecli, onecli.types, onecli.gateway):
    for public in module.__all__:
        getattr(module, public)

key = TOKEN_PREFIXES["managing"] + "check" + "package"
health = {"status": "ok", "timestamp": "2026-01-01T00:00:00.000Z", "version": "check"}
seen = []


def answer(request):
    seen.append(request.headers["onecli-client"])
    return httpx2.Response(200, json=health)


with httpx2.Client(transport=httpx2.MockTransport(answer)) as http:
    with OneCLI(key=key, url="https://api.test", http_client=http) as client:
        if client.health().version != "check":
            sys.exit("check-package: the sync client read the answer wrong")


async def run():
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(answer)) as http:
        async with AsyncOneCLI(key=key, url="https://api.test", http_client=http) as client:
            return (await client.health()).version


if asyncio.run(run()) != "check":
    sys.exit("check-package: the async client read the answer wrong")
if seen != [f"python-sdk/{version}"] * 2:
    sys.exit(f"check-package: the client named itself {seen}")
print(f"load: every public name imports, onecli {version}, both clients answer")
EOF
)

# 6. Type-check a consumer file, strict, with the library's own types checked too.
cat > "$tmp/consumer/consumer.py" << 'EOF'
"""Code a user writes against the SDK. Every line must type-check, strict."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Literal

from onecli import (
    AgentSession,
    AgentSessionRequest,
    AgentSessions,
    AsyncAgentSession,
    AsyncOneCLI,
    CreatedAuthKey,
    OneCLI,
    OneCLIAgentSession,
    OneCLIApiError,
    OneCLIError,
    OneCLIIdentity,
    ResponseInfo,
    SandboxSession,
)
from onecli.gateway import SERVICE_ID_HEADER, GatewayError, parse_gateway_error
from onecli.types import AccessRequest, AgentSessionDetails, Identity, Page, Service, Vault


def log(info: ResponseInfo) -> None:
    print(info.method, info.path, info.status, info.request_id, info.attempt, info.duration_ms)


def run(key: str, token: str) -> list[str]:
    with OneCLI(key=key, timeout=5.0, max_retries=2, on_response=log) as onecli:
        page: Page[Vault] = onecli.vaults.list(limit=1, timeout=2.5, max_retries=0)
        every: Iterator[Vault] = onecli.vaults.iterate(q="prod")
        services: Page[Service] = onecli.services.list("v1")
        me: OneCLIAgentSession = OneCLI.agent_session(token=token)
        with me:
            vault_id = me.status().vault.id
            asked: AccessRequest = me.request(service="github", reason="to open a pull request")
            answered: AccessRequest = me.wait_for_request(asked.id, timeout_seconds=60)
        try:
            onecli.health()
        except OneCLIApiError as error:
            return [error.code, str(error.status_code), error.request_id or ""]
        except OneCLIError as error:
            return [error.message]
        names = [vault.name for vault in page.data] + [vault.id for vault in every]
        ids = [service.id for service in services.data]
        return [*names, *ids, page.next_cursor or "", answered.status, vault_id]


def sandbox(key: str) -> list[str]:
    with (
        OneCLI(key=key) as onecli,
        onecli.agent_sessions.create(
            vault_name="Production", services=["svc_1"], ttl_seconds=900
        ) as session,
    ):
        same: AgentSession = session
        held: SandboxSession = session
        env: dict[str, str] = same.env
        hosts = held.allow_hosts
        return [session.setup_command, *hosts, session.base_url("api.example.com"), str(len(env))]


def manage(key: str) -> str:
    with OneCLI(key=key) as onecli:
        details: AgentSessionDetails = onecli.agent_sessions.extend("s1", ttl_seconds=3600)
        onecli.agent_sessions.add_service(details.id, "svc_2")
        for request in onecli.access_requests.iterate(vault=details.vault_id, status="pending"):
            onecli.access_requests.allow(request.id)
        onecli.agent_sessions.end(details.id)
        return details.status


def make_auth_key(key: str) -> str:
    with OneCLI(key=key) as onecli:
        # The bare name is the owner part's: a start there names a vault.
        sessions: AgentSessions = onecli.agent_sessions
        sessions.list(identity="idn_1")
        identity: Identity = onecli.identities.create("v1", name="nightly-ci")
        made: CreatedAuthKey = onecli.auth_keys.create(identity.id, name="runner", expires_in_days=30)
        onecli.auth_keys.revoke(identity.id, made.id, end_sessions=True)
        onecli.keys.revoke("k1", revoke_auth_keys=True)
        return made.key


def start_as_identity(auth_key: str) -> list[str]:
    me: OneCLIIdentity = OneCLI.identity(auth_key=auth_key)
    # A vault's identity may name no vault: the type in the brackets says so.
    sessions: AgentSessions[Literal[True]] = me.agent_sessions
    with me, sessions.create(services="all", ttl_seconds=900) as session:
        same: AgentSession = session
        named = me.agent_sessions.create(vault_name="Production", services=["svc_1"])
        named.end()
        own = me.me()
        vaults = [vault.id for vault in me.vaults.iterate()]
        services = [service.id for service in me.services.list(vaults[0]).data]
        return [same.id, own.identity.id, own.auth_key.expires_at, *vaults, *services]


async def start_as_identity_async(auth_key: str) -> str:
    async with (
        AsyncOneCLI.identity(auth_key=auth_key) as me,
        await me.agent_sessions.create(services="all") as session,
    ):
        return session.id + (await me.me()).organization.id


def ask() -> str:
    request: AgentSessionRequest = OneCLI.request_session(name="ci", runtime="docker")
    session: AgentSession = request.wait()
    session.end()
    return session.id


async def run_async(key: str) -> str:
    async with (
        AsyncOneCLI(key=key) as onecli,
        await onecli.agent_sessions.create(
            vault_id="v1", services="all", no_expiry=True
        ) as session,
    ):
        same: AsyncAgentSession = session
        rows = [vault.id async for vault in onecli.vaults.iterate()]
        return same.id + ",".join(rows)


def gateway(body: object) -> str | None:
    error: GatewayError | None = parse_gateway_error(body)
    if error is None:
        return None
    if error["error"] == "multiple_services":
        return f"{SERVICE_ID_HEADER}: {error['services'][0]['id']}"
    if error["error"] == "not_in_session":
        return error["request_command"]
    return error["message"]
EOF

# typecheck <checker> <python version>
typecheck() {
  local checker=$1 at=$2
  case "$checker" in
    pyright)
      printf '{ "typeCheckingMode": "strict", "pythonVersion": "%s", "reportMissingTypeStubs": "error" }\n' "$at" \
        > "$tmp/consumer/pyrightconfig.json"
      in_consumer pyright consumer.py > "$tmp/step.log" 2>&1
      ;;
    mypy)
      in_consumer python -m mypy --strict --no-incremental --python-version "$at" consumer.py > "$tmp/step.log" 2>&1
      ;;
  esac || {
    cat "$tmp/step.log" >&2
    fail "types: $checker at Python $at does not accept the consumer file"
  }
  echo "types: $checker strict at Python $at: ok"
}

here=$("$python" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
for at in $(printf '%s\n' "$oldest" "$here" | sort -u); do
  typecheck pyright "$at"
  typecheck mypy "$at"
done

# 7. Every public name has a known type (pydantic's own types aside).
in_consumer pyright --verifytypes "$module" --ignoreexternal > "$tmp/step.log" 2>&1 || true
grep -qF "Package directory: \"$tmp/venv/" "$tmp/step.log" || {
  cat "$tmp/step.log" >&2
  fail "pyright --verifytypes did not find $module in the virtualenv"
}
grep -qxF 'Type completeness score: 100%' "$tmp/step.log" || {
  cat "$tmp/step.log" >&2
  fail "pyright --verifytypes $module finds public names with an unknown or ambiguous type"
}
echo "types: pyright --verifytypes $module: 100% known"

echo "check-package: ok ($name $version, checked in $root)"
