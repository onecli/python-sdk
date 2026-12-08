#!/usr/bin/env bash
# Copy node-sdk's session-env conformance cases, byte for byte.
#
#   bash scripts/sync-fixtures.sh          # from the node-sdk checkout at origin/main
#   bash scripts/sync-fixtures.sh CHECK    # change nothing, exit 1 when out of date
#                                          # (CHECK=1 in the environment does the same)
#
# The node-sdk checkout is the one next to this repo's main checkout (so a
# worktree finds it too). NODE_SDK=<dir> and NODE_SDK_REF=<ref> name another. With no
# checkout there, CHECK says so and passes, unless REQUIRE_NODE_SDK=1 (CI).
set -euo pipefail

cd "$(dirname "$0")/.."
mode=${1:-}
if [ "${CHECK:-}" = "1" ]; then
  mode=CHECK
fi
case "$mode" in
  "" | CHECK) ;;
  *)
    echo "usage: bash scripts/sync-fixtures.sh [CHECK]" >&2
    exit 2
    ;;
esac

main_checkout=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
node_sdk=${NODE_SDK:-$main_checkout/../node-sdk}
ref=${NODE_SDK_REF:-origin/main}
theirs=test/fixtures/session-env.json
ours=tests/fixtures/session-env.json

if ! git -C "$node_sdk" rev-parse --git-dir > /dev/null 2>&1; then
  if [ "$mode" = "CHECK" ] && [ "${REQUIRE_NODE_SDK:-}" != "1" ]; then
    echo "sync-fixtures: skipped, no node-sdk checkout at $node_sdk"
    exit 0
  fi
  echo "sync-fixtures: no node-sdk checkout at $node_sdk (set NODE_SDK)" >&2
  exit 1
fi

git -C "$node_sdk" fetch --quiet origin
tmp=$(mktemp -d)
cleanup() {
  rm -f "$tmp/session-env.json"
  rmdir "$tmp"
}
trap cleanup EXIT
if ! git -C "$node_sdk" cat-file -e "$ref:$theirs" 2> /dev/null; then
  echo "sync-fixtures: node-sdk $ref has no $theirs (set NODE_SDK_REF to a ref that has it)" >&2
  exit 1
fi
git -C "$node_sdk" show "$ref:$theirs" > "$tmp/session-env.json"

if [ "$mode" = "CHECK" ]; then
  if cmp -s "$tmp/session-env.json" "$ours"; then
    echo "sync-fixtures: $ours matches node-sdk $ref"
    exit 0
  fi
  echo "sync-fixtures: $ours is out of date with node-sdk $ref: run bash scripts/sync-fixtures.sh" >&2
  exit 1
fi

cp "$tmp/session-env.json" "$ours"
git status --short "$ours"
