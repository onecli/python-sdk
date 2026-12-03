#!/usr/bin/env bash
# Copy the v2 API spec from a onecli-cloud checkout and regenerate the types.
#
#   bash scripts/sync-spec.sh                     # from ../onecli-cloud at origin/main
#   bash scripts/sync-spec.sh <cloud dir> <ref>   # another checkout or ref
#   CHECK=1 bash scripts/sync-spec.sh ...         # change nothing, exit 1 when out of date
set -euo pipefail

cd "$(dirname "$0")/.."
cloud=${1:-../onecli-cloud}
ref=${2:-origin/main}
spec=packages/api/openapi/v2.json

git -C "$cloud" fetch --quiet origin
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git -C "$cloud" show "$ref:$spec" > "$tmp/v2.json"

if [ "${CHECK:-}" = "1" ]; then
  if cmp -s "$tmp/v2.json" openapi/v2.json \
    && uv run --locked python scripts/gen_types.py --spec "$tmp/v2.json" --check > /dev/null 2>&1; then
    echo "openapi/v2.json and src/onecli/types/_openapi.py match $ref"
    exit 0
  fi
  echo "out of date with $ref: run bash scripts/sync-spec.sh $cloud $ref"
  exit 1
fi

cp "$tmp/v2.json" openapi/v2.json
uv run --locked python scripts/gen_types.py > /dev/null
git status --short openapi/v2.json src/onecli/types/_openapi.py
