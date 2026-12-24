# python-sdk agent instructions

`onecli-sdk` on PyPI, imported as `onecli` (PyPI refuses the name `onecli` as
too close to the `one-cli` project): the official Python SDK for OneCLI. It is
the Python twin of the Node SDK ([`onecli/node-sdk`](https://github.com/onecli/node-sdk),
`@onecli-sh/sdk`): the same calls, checks, messages, retries and errors, with
Python names. Read the Node code before changing behavior here.

- **Parity first.** A behavior change belongs in both SDKs. A difference from
  node-sdk is allowed only when Python needs it (cancelling instead of
  `signal`, a timeout in seconds), and it is written down where it lives and in
  the README.
- **Public.** Every release puts this source on PyPI. Nothing cloud-private
  (internal service names, unreleased features, customer data) goes into code,
  commits or PR text.
- **Never merge, tag or publish by hand.** release-please and `publish.yml` do
  that, after a person merges.

## Layout

```
src/onecli/
  __init__.py          the public names (mirrors node-sdk's index.ts)
  _async/              the clients, written by hand: _http, _resources, _client, _agent_session, _session_request, _io
  _sync/               MADE from _async by scripts/gen_sync.py: never edit it
  types/_openapi.py    MADE from openapi/v2.json by scripts/gen_types.py: never edit it
  types/__init__.py    the public type names (mirrors node-sdk's v2/types.ts)
  gateway.py           the gateway's error bodies and parse_gateway_error
  _wire.py _retry.py _lifetime.py _session_env.py _keys.py _auth_key.py _errors.py _url.py _js.py   no I/O
tests/
  _async/              written by hand; tests/_sync is MADE from it
  fixtures/session-env.json   node-sdk's file, byte for byte (scripts/sync-fixtures.sh)
  live/                skipped unless ONECLI_LIVE_URL and ONECLI_LIVE_KEY are set. The same
                       cases as node-sdk's test/live/live.test.ts, in its order. The identity
                       part's block is test_live_identity.py (ONECLI_LIVE_AUTH_KEY)
openapi/v2.json        the API description, the same copy node-sdk has
scripts/               gen_sync.py, gen_types.py, sync-spec.sh, sync-fixtures.sh, check-package.sh
```

## Rules

- **Edit `_async`, then generate.** Change `src/onecli/_async` and
  `tests/_async` only, then run `uv run python scripts/gen_sync.py`. Only
  `_io.py` (sleep, locks, the connection pool, deadlines), `__init__.py` and
  the tests' `conftest.py` are written by hand on each side.
- **The spec moves with node-sdk.** `openapi/v2.json` is the copy node-sdk
  has. Update both SDKs together: `scripts/sync-spec.sh` copies it and
  regenerates the types.
- **JavaScript's rules where node-sdk leans on them.** Trimming, `Number()`,
  UTF-16 lengths, URL parsing, `URLSearchParams` and `JSON.stringify` differ in
  Python. Use `_js.py` and `_url.py`, and check a new case against Node itself.
- **Secrets stay hidden.** A key or token lives in a `Secret`. It never
  shows in `repr`, `str`, `vars`, pickling, an error message or `on_response`.
  It is under no plain name in a frame of the SDK either, because a traceback
  can print a frame's values: a constructor wraps it at once and drops the
  plain name with `del`, a request body that holds one goes in a `HiddenBody`,
  and `tests/_async/test_frame_locals.py` fails when one shows.
  An error raised for a network failure never chains the underlying one (a
  proxy URL can hold a token). Tests build key-shaped strings from parts.
- **Types are part of the API.** ruff with every rule, pyright strict and ty
  all pass. `pyright --verifytypes onecli --ignoreexternal` stays at 100%
  (`check-package.sh` checks it). No `Any` in a public signature. An expected
  type error in a test carries both `# pyright: ignore[rule]` and
  `# ty: ignore[rule]`.
- **Every line and branch is tested.** The coverage gate is 100%.
- **Three runtime dependencies**: httpx2, anyio and pydantic. Adding one is a
  decision for a person. The CI job `lowest` runs the tests at the lowest
  versions `pyproject.toml` allows.
- **Plain words.** Comments, docstrings and messages use short, plain
  sentences. No em dashes.

## Gates

The same as CI (`.github/workflows/ci.yml`), in this order:

```bash
uv sync --locked
uv run ruff format --check && uv run ruff check
uv run ty check && uv run pyright
uv run python scripts/gen_sync.py --check && uv run python scripts/gen_types.py --check
bash scripts/sync-fixtures.sh CHECK       # needs ../node-sdk; CI checks it out
uv run pytest
uv build && bash scripts/check-package.sh
uvx zizmor==1.33.1 .github/workflows      # when a workflow changed
uv export --locked --no-default-groups --no-emit-project --format requirements.txt -o /tmp/runtime.txt \
  && uvx pip-audit==2.10.1 --strict --disable-pip --require-hashes -r /tmp/runtime.txt   # when uv.lock changed
```

CI runs them on Python 3.11 to 3.15. Development uses 3.14 (`.python-version`).

## Commits and releases

- Conventional Commits. A pull request is squashed, so its title is the commit
  release-please reads.
- release-please (manifest mode, `release-please-config.json`) opens the
  release pull request. It bumps `pyproject.toml` and the project's entry in
  `uv.lock` together. Below 1.0 a breaking change (`!`) moves the minor
  version, as a `feat` does. `always-update` makes it rebuild that pull
  request on every push to `main`, so it stays up to date with `main`, as the
  branch ruleset requires, even when the new commits add no release notes.
- Greptile does not review the release pull request, so
  `release-pr-check.yml` writes the required `Greptile Review` check on it,
  and only when it changes nothing but the changelog and the version. A new
  file in `extra-files` goes on that workflow's list too. Never name a job
  `Greptile Review`: it would count as the review.
- Merging the release pull request tags `vX.Y.Z`. `publish.yml` then builds
  and tests with no rights, and a second job publishes to PyPI by trusted
  publishing (environment `pypi`), with attestations.

## With onecli-cloud

Changes here are usually made through onecli-cloud's `/ship` and `/ship-pr`,
with `python-sdk` named as a companion repo. They read this file and run the
gates above from a worktree of this repo.
