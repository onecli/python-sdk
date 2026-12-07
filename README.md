<h1 align="center">
  <code>onecli-sdk</code>
</h1>

<p align="center">
  Official Python SDK for <a href="https://onecli.sh">OneCLI</a>. Keep credentials in vaults, connect agents to them, and let agents call APIs through the OneCLI gateway without ever seeing a secret.
</p>

<p align="center">
  <a href="https://onecli.sh/docs">Documentation</a> &nbsp;|&nbsp;
  <a href="https://onecli.sh">Website</a> &nbsp;|&nbsp;
  <a href="https://github.com/onecli/python-sdk">GitHub</a>
</p>

<p align="center">
  <a href="https://pypi.org/project/onecli-sdk/">
    <img src="https://img.shields.io/pypi/v/onecli-sdk.svg" alt="PyPI version" />
  </a>
  <a href="https://github.com/onecli/python-sdk/blob/main/LICENSE">
    <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT License" />
  </a>
  <a href="https://pypi.org/project/onecli-sdk/">
    <img src="https://img.shields.io/pypi/pyversions/onecli-sdk.svg" alt="Python versions" />
  </a>
</p>

---

## Installation

```bash
pip install onecli-sdk
```

You install `onecli-sdk` and import `onecli` (`from onecli import OneCLI`). Python 3.11 or later. It needs `httpx2`, `anyio` and `pydantic` 2. Every call is there twice: `OneCLI` blocks, `AsyncOneCLI` is the same with `await`, on asyncio or trio. This is the Python twin of the Node SDK, [`@onecli-sh/sdk`](https://github.com/onecli/node-sdk) 4.1: the same calls, checks, retries and errors, with Python names.

## Two parts, one package

The SDK has an **owner part** and an **agent part**. The key you hold picks the part.

| Part | Made with | Key | Can |
| --- | --- | --- | --- |
| Owner | `OneCLI(key=...)` | a managing key (`oc_key_...`) | manage vaults, items, agents and approvals |
| Agent | `OneCLI.agent()` | the agent's credential (`oc_agent_...`) | see its own vault's items, check a call, ask for an item, set up a sandbox |

A key of the wrong kind raises at once, before any network call, and the message names the right part. The server checks every call anyway: an agent credential never reaches an owner call.

No key at all? [`OneCLI.sign_up()`](#an-agent-that-signs-up-with-no-key) asks a person to connect your agent, and they pick its vault.

## Owner part

```python
import os

from onecli import OneCLI

with OneCLI(key=os.environ["ONECLI_API_KEY"]) as onecli:
    vault = onecli.vaults.create(name="ci")

    onecli.items.create(
        vault.id,
        kind="api_key",
        name="Stripe test key",
        value=os.environ["STRIPE_TEST_KEY"],
        host_pattern="api.stripe.com",
        injection_config={"header_name": "Authorization", "value_format": "Bearer {value}"},
    )
```

No answer ever carries an item's value. Answers are pydantic models with Python names (`vault.created_at`). `model_dump(by_alias=True)` gives the API's own names, and a field this version does not know yet is kept in `model_extra`. A nested input, such as `injection_config` or a rule's `targets`, takes a model from `onecli.types` or a plain dict, with Python or API names. Every owner call is in the [table below](#owner-calls).

`with` closes the client's connections at the end (or call `close()`, `aclose()` for `AsyncOneCLI`).

The same with `AsyncOneCLI`:

```python
import asyncio

from onecli import AsyncOneCLI


async def main() -> None:
    async with AsyncOneCLI() as onecli:  # the key from ONECLI_API_KEY
        vault = await onecli.vaults.create(name="ci")
        async for item in onecli.items.iterate(vault.id):
            print(item.name)


asyncio.run(main())
```

## An agent for a sandbox

`agents.create` answers everything a sandbox needs to call APIs through the gateway. `Sandbox` below stands for your sandbox provider's own SDK. Each one has its own names for the two options.

```python
with onecli.agents.create(vault_name="ci", ttl_seconds=3600) as agent:
    sandbox = Sandbox.create(
        env=agent.env,  # proxy settings, certificate paths and the agent's credential
        allowed_hosts=agent.allow_hosts,  # the gateway and the API, nothing else
    )
    sandbox.run(agent.setup_command)  # once, before the first call
    sandbox.run("curl https://api.stripe.com/v1/balance")  # the gateway adds the key

# Leaving the block disconnects the agent.
```

With `AsyncOneCLI`: `async with await onecli.agents.create(...) as agent:`. Without a `with` block, call `agent.disconnect()` in a `finally`.

| Member | What it is |
| --- | --- |
| `agent.env` | The environment variables for the sandbox, as a new `dict` on each read. It holds the credential: do not log it. |
| `agent.setup_command` | One shell line to run once in the sandbox. It writes the certificate files that `env` points at. It holds no secret, and running it again is safe. Where a command is a list of arguments: `["sh", "-c", agent.setup_command]`. |
| `agent.allow_hosts` | The hosts the sandbox must reach: the gateway and the API. Enough for an allow list. |
| `agent.base_url(host)` | A base URL on the gateway for one API, for a client that cannot use the proxy settings. See [below](#a-client-that-cannot-use-a-proxy). |
| `agent.disconnect()` | Disconnects the agent, and its credential stops working. Safe to call twice, and from two threads or tasks at once. An agent already gone counts as disconnected. |
| `agent.credential` | The credential itself (`oc_agent_...`). It cannot be read again later. |

Good to know:

- Give `agent.env` when the sandbox is made, so every command in it has the settings.
- Until `setup_command` has run, HTTPS calls in the sandbox fail with a certificate error.
- The sandbox needs `sh`, `curl` and the system's root certificates (the `ca-certificates` package).
- `repr(agent)` shows `'[redacted]'` for the credential and leaves `env` out. `str(agent)` is `ConnectedAgent(<id>)`. An agent, like a client, cannot be pickled.
- When disconnecting fails as the `with` block ends, that error is raised, with the block's own error as its context. When the block was cancelled or interrupted, the cancel goes on and the failure is added to it as a note.
- The certificate files go to `/tmp/onecli` in the sandbox. For another folder, pass `home="/an/absolute/path"` to `agents.create`.
- The sandbox must be able to reach the API address your client uses. `agent.env` passes it on as `ONECLI_API_HOST`.

### What works through the gateway

Checked with the hosted gateway, in a sandbox that allows only `agent.allow_hosts`:

| Client | Works |
| --- | --- |
| `curl`, `git`, `pip`, `uv`, Python `requests`, `httpx2` | Yes |
| `wget`, Python `urllib` | No. They cannot use an HTTPS proxy. Use `agent.base_url(host)`. |

The SDK itself goes straight to the API: `agent.env` names the API in `NO_PROXY`. The Node SDK's README covers the clients of other languages.

Call `https://` addresses. The gateway refuses a plain `http://` call to a host that has an item (403 `cleartext_refused`), so a key never travels in clear text.

### How long the agent lives

```python
onecli.agents.create(vault_id=vault_id)  # stops by itself after 1 hour
onecli.agents.create(vault_id=vault_id, ttl_seconds=4 * 3600)  # 5 minutes to 90 days
onecli.agents.create(vault_id=vault_id, expires_at=run_ends)  # an aware datetime, or ISO 8601
onecli.agents.create(vault_id=vault_id, no_expiry=True)  # until it is disconnected
```

Give at most one of the three. Set the lifetime above your longest run: when it ends, the sandbox's calls start to fail. With `ttl_seconds` the agent lives at least that long, and a few seconds more. A `datetime` with no timezone is refused: it could be any of 24 moments.

An agent that has ended (its lifetime ran out, or it was disconnected) fails the same way everywhere, from the next call on:

- Through the proxy, the gateway refuses the tunnel with 407. `curl` exits with code 56 (`CONNECT tunnel failed, response 407`).
- `agent.base_url(host)` and the API answer 401 `unauthenticated`.
- `onecli.agents.get(agent_id)` shows `status="expired"` for one that ran out, until it is disconnected.

Make a new agent to go on.

### A vault by name

`vault_name` takes the vault's exact name, capital letters too. `onecli.vaults.get_by_name(name)` is the same lookup on its own. Both raise when no vault has the name, and when more than one has it: names are not unique, ids are. Give `vault_id` or `vault_name`, never both.

### Words that describe an agent

These show in the dashboard and in the activity list. None of them decides what the agent may do: its vault does.

| Field | What it is |
| --- | --- |
| `name` | The agent's name. Left out: the agent is named after `host`, or the server picks a name. |
| `runtime` | What the agent runs on: `docker`, `linux`, `macos` or `windows`. |
| `host` | The machine's host name. |
| `provider` | Where it runs: a short label in small letters, such as `e2b`. |
| `kind` | Which agent it is: a short label in small letters, such as `claude` or `codex`. |

### A client that cannot use a proxy

`agent.base_url("api.example.com")` gives `https://<gateway>/r/api.example.com`. Set it as the client's base URL and send the agent's credential as `Authorization: Bearer`. The gateway takes the credential off and adds the real key, as it does through the proxy. No certificate and no setup command are needed, and `agent.env` lets a call to the gateway skip the proxy.

- The client must be able to send `Authorization: Bearer`. One that can only send its key in another header, such as `x-api-key`, cannot use this.
- A host with no item in the agent's vault answers 403. The body's error is `credential_not_found`, with a `secret_url` for adding the item, and `parse_gateway_error(body)` reads it. The `X-OneCLI-Decision` header says `no_credential`.

## An agent that signs up, with no key

Your code holds no managing key here. It asks to be connected, and a person approves it in the dashboard and picks the vault. It is what `onecli connect` does with no token.

```python
from onecli import OneCLI

signup = OneCLI.sign_up(name="research-bot", runtime="linux", kind="claude")
print(f"Open {signup.verification_url} and type {signup.user_code}")

agent = signup.wait()  # polls until your person decides
save_credential(agent.credential)  # shown once: keep it now, somewhere safe

sandbox = Sandbox.create(env=agent.env, allowed_hosts=agent.allow_hosts)
sandbox.exec(agent.setup_command)
```

- Your person opens `verification_url`, signs in, types `user_code`, picks a vault and approves. What the agent may use is their choice.
- A sign-up lasts 15 minutes (`expires_at`). `wait()` polls every `interval` seconds, as the server asks, slows down when the server says so, and stops by itself after the sign-up ends.
- `wait()` raises `OneCLIApiError` with `code` `access_denied` when your person says no, and `expired_token` when the sign-up is over: start a new one. When the server no longer has the sign-up (a computer that slept past its end), it raises a `OneCLIError` that says so, from the server's answer. After any other error, call `wait()` again. With `AsyncOneCLI`, `await AsyncOneCLI.sign_up(...)` and `await signup.wait()`, and cancel the task to stop waiting.
- The answer is a `SandboxAgent`: `env`, `setup_command`, `allow_hosts`, `base_url(host)` and `credential`, as [above](#an-agent-for-a-sandbox). It has no `disconnect()`: your person disconnects it in the dashboard, or a managing key does with `agents.disconnect(agent.id)`.
- `sign_up` is sent once, and again only when the server was too busy to start it (429): a second try could start a second sign-up. The server limits how many sign-ups one address can start, and its 429 says when to try again.
- Neither `repr()`, `str()`, `vars()` nor a pickle shows the poll token of a sign-up or the credential of the agent.
- Two `wait()` calls at once make one poll: the second waits for the first. After a failure it tries again itself, as the agent's `disconnect()` does. The Node SDK's second call shares the first one's failure.
- Next time, start from the saved credential, as below.

## A credential you already hold

For an agent credential you have already, from a sign-up, `agents.create` or `onecli connect`:

```python
with OneCLI.agent(credential=saved_credential) as me:
    agent = me.sandbox()

sandbox = Sandbox.create(env=agent.env, allowed_hosts=agent.allow_hosts)
sandbox.exec(agent.setup_command)
```

- One call, `GET /v2/agents/me`. Everything the server sent is checked before `sandbox()` answers, so a bad answer fails here and not when the sandbox starts.
- The answer is a `SandboxAgent`, the same as `wait()` gives. For the certificate files in another folder, pass `sandbox(home="/an/absolute/path")`.
- An agent that has ended (disconnected, or its lifetime ran out) fails with 401 `unauthenticated`. Make a new one or sign up again.

## Owner calls

Ids, and the one value a call is about (a key's new value, a version), come first. Every other argument is keyword-only.

| Call | Route |
| --- | --- |
| `vaults.list(q=, limit=, cursor=)`, `vaults.iterate(q=)` | `GET /v2/vaults` |
| `vaults.get(id)`, `vaults.create(name=)`, `vaults.rename(id, name=)`, `vaults.delete(id)` | `/v2/vaults/:id` |
| `vaults.get_by_name(name)` (the one vault with exactly this name) | `GET /v2/vaults?q=` |
| `vaults.connect_token.get(id)`, `.create(id)`, `.disable(id)` | `/v2/vaults/:id/connect-token` |
| `vaults.connect_tokens.list(id, limit=, cursor=)`, `.iterate(id)` (one-use tokens, never a token itself) | `GET /v2/vaults/:id/connect-tokens` |
| `vaults.connect_tokens.create(id, name=, provider=, expires_in_minutes=)` (connects one agent, shown once) | `POST /v2/vaults/:id/connect-tokens` |
| `vaults.connect_tokens.revoke(id, token_id)` | `DELETE /v2/vaults/:id/connect-tokens/:tokenId` |
| `items.list(vault_id, deleted=)`, `items.iterate(vault_id)` | `GET /v2/vaults/:id/items` |
| `items.create(vault_id, kind=, ...)` (an API key or an LLM key) | `POST /v2/vaults/:id/items` |
| `items.get(id)`, `items.update(id, ..., if_match=)`, `items.delete(id, destroy=)`, `items.restore(id)` | `/v2/items/:id` |
| `items.set_value(id, value, if_match=)` | `PUT /v2/items/:id/value` |
| `items.versions(id)`, `items.restore_version(id, version)` | `/v2/items/:id/versions` |
| `items.get_permissions(id)`, `items.set_permissions(id, item=, tools=)` | `/v2/items/:id/permissions` |
| `agents.list(vault=, q=)`, `agents.iterate()` | `GET /v2/agents` |
| `agents.create(vault_id= or vault_name=, name=, runtime=, host=, provider=, kind=, ttl_seconds= or expires_at= or no_expiry=, home=)` | `POST /v2/agents` |
| `agents.get(id)`, `agents.rename(id, name=)`, `agents.disconnect(id)` | `/v2/agents/:id` |
| `agents.create(..., held_credential=, replace=)` | `POST /v2/agents` with `OneCLI-Agent-Credential` |
| `OneCLI.connect(connect_token, name=, runtime=, expires_at=, held_credential=, replace=)` | `POST /v2/agents` with a vault's connect token |
| `approvals.list(vault=)`, `approvals.decide(id, vault=, decision=)` (a key needs the `approve` permission) | `/v2/approvals` |
| `keys.list()`, `keys.iterate()`, `keys.get(id)`, `keys.revoke(id)` (a key cannot make a key) | `/v2/keys` |
| `org_rules.list()`, `.get(id)`, `.create(name=, action=, ...)`, `.update(id, ...)`, `.delete(id)` | `/v2/org/rules` |
| `activity.list(vault=, agent=, result=, from_=, to=)`, `activity.iterate()` | `GET /v2/activity` |
| `activity.usage(days=, vault=, agent=)` | `GET /v2/usage` |
| `health()` | `GET /v2/health` |

`list` gives one page (`page.data`, `page.next_cursor`). `iterate` walks every page: a `for` loop, or `async for` with `AsyncOneCLI`. In `org_rules.update`, `None` clears `conditions`, `description`, `rate_limit` and `rate_limit_window`. Leave one out to keep it.

## Retries, timeouts and request ids

A call that failed is tried again only when that cannot do its work twice.

| Call | Tried again on |
| --- | --- |
| Reads, `PUT` and `DELETE` | no answer (network, timeout), 429, 502, 503, 504 |
| Creates that take an `Idempotency-Key`: `vaults.create`, `items.create`, `items.restore`, `items.restore_version`, `org_rules.create` | The same. The SDK sends the key itself, one key for every try of a call. |
| Every other call: `agents.create`, a new connect token, a rename or another `PATCH`, the agent part's `check` | 429 only. After a lost answer the call may have run, and a second run could make a second agent. |

```python
from onecli import OneCLI, ResponseInfo


def log(info: ResponseInfo) -> None:
    print(info.method, info.path, info.status, info.request_id, info.attempt)


with OneCLI(max_retries=3, on_response=log) as onecli:
    onecli.vaults.list(timeout=5.0, max_retries=0)  # this call: 5 seconds, one try
```

- `max_retries` (default 2, at most 10) is how many more tries a call gets. `0` turns retries off.
- `timeout` (default 10) is the seconds one try may take. A whole call never takes longer than `timeout` times `max_retries + 1`, the waits between tries included.
- The wait before the next try is random: up to half a second, then up to 1, 2, 4 and at most 8 seconds. When the server sends `Retry-After`, the SDK waits that long if it fits in the call's time. If it does not fit, the call fails at once and the error carries `retry_after`.
- Every method of both parts takes `timeout=` and `max_retries=` (`OneCLI.connect` takes them as settings, as a client does).
- To stop an `AsyncOneCLI` call at once, cancel it the usual way: cancel its task, or run it in `asyncio.timeout()` or an anyio cancel scope. It stops during a wait too, and nothing is left open. This is the Node SDK's `signal`.
- `idempotency_key=` on a create makes two calls count as one: `vaults.create(name=..., idempotency_key=...)` with the same key gives the first answer again for 24 hours. A key is 1 to 255 letters, digits or signs, with no space.
- `on_response` is called after every answer with a `ResponseInfo`: `method`, `path`, `status`, `request_id`, `attempt` and `duration_ms`, never a header or a body. Use it to log request ids. Errors carry `request_id` too. What it raises is ignored.
- A write that is tried again after a lost answer can fail when its first try did the work: a `DELETE` with 404, a write with `if_match` with a version conflict.
- `http_client=` takes an `httpx2.Client` (an `httpx2.AsyncClient` for `AsyncOneCLI`) of your own, for a proxy or certificates. It stays yours to close.

## Agent part

Inside a sandbox that has `ONECLI_AGENT_CREDENTIAL` and `ONECLI_API_HOST` (`agent.env` holds both, and the `onecli connect` command writes them):

```python
from onecli import OneCLI

with OneCLI.agent() as me:
    me_now = me.status()  # onecli status: me_now.vault, me_now.gateway
    for item in me.iterate_items():  # onecli items
        print(item.name, item.hosts, item.allows, item.state)
    verdict = me.check("POST", "https://api.stripe.com/v1/charges")  # onecli check
    # verdict.decision: allowed | blocked | needs_approval | no_item | destination_refused | unknown

    ask = me.request("github")  # onecli request
    print(ask.message, ask.url)  # a link for the agent's person: GitHub's connect step in the vault

    settings = me.sandbox()  # env, setup_command and allow_hosts, for a sandbox you start
```

The agent part has these five calls and nothing else. It sees the items of its own vault, never a value. `AsyncOneCLI.agent()` gives the same with `await`. `sandbox()` is described in [A credential you already hold](#a-credential-you-already-hold).

## Environment variables

| Variable | Used by |
| --- | --- |
| `ONECLI_API_KEY` | owner part, when `key` is not given |
| `ONECLI_AGENT_CREDENTIAL` | agent part, when `credential` is not given |
| `ONECLI_URL` | both (default `https://api.onecli.sh`) |
| `ONECLI_API_HOST` | agent part, `OneCLI.connect` and `OneCLI.sign_up`, when `url` and `ONECLI_URL` are not given |

A setting given as an argument wins, an empty string too, as in the Node SDK. An empty environment variable counts as not set.

## Errors

A failed call raises `OneCLIApiError` (a `OneCLIRequestError`) with `status_code`, `code` (for example `not_found`), `reason`, `details`, `request_id`, `retry_after` and `url`. A network failure or a wrong key raises `OneCLIError`. Both of the others are `OneCLIError` too, so one `except OneCLIError` catches everything the SDK raises. Messages never contain a key, a credential or a proxy address with a credential in it, and an error from a network failure does not chain the underlying error, which could show one.

```python
from onecli import OneCLIApiError

try:
    onecli.vaults.get("vault_1")
except OneCLIApiError as error:
    if error.code != "not_found":
        raise
```

The gateway's own error bodies, on the agent's proxied calls, are typed in `onecli.gateway`: `parse_gateway_error(body)` narrows one, and `error["error"]` tells them apart.

Every call sends `OneCLI-Client: python-sdk/<version>`.

## Not in the Python SDK

What the Node SDK keeps only for its 3.x users: the `apiKey` option, the `VaultDetail` type and the deprecated `/v1` call `v1.getGatewaySkill` (so no `ONECLI_PROJECT_ID`). This SDK has no earlier users.

## Development

```bash
uv sync                                     # Install the dependencies (uv.lock)
uv run ruff format && uv run ruff check     # Format and lint
uv run ty check && uv run pyright           # Type-check, with both checkers
uv run pytest                               # Unit tests, with a 100% coverage gate
uv run python scripts/gen_sync.py           # Write src/onecli/_sync and tests/_sync from the async code
uv run python scripts/gen_types.py          # Write src/onecli/types/_openapi.py from openapi/v2.json
uv build && bash scripts/check-package.sh   # Build, install the wheel in an empty virtualenv, load and type-check it
bash scripts/sync-spec.sh                   # Copy openapi/v2.json from ../onecli-cloud (origin/main) and regenerate
CHECK=1 bash scripts/sync-spec.sh           # Exit 1 when the copy is out of date
bash scripts/sync-fixtures.sh [CHECK]       # Copy (or check) node-sdk's agent-env cases from ../node-sdk
ONECLI_LIVE_URL=... ONECLI_LIVE_KEY=... uv run pytest tests/live --no-cov  # Live test, deletes what it makes
```

The async code in `src/onecli/_async` is written by hand. The sync code is made from it, so the two cannot drift: edit `_async`, then run `gen_sync.py`. `openapi/v2.json` is the server's API description, and the public types are made from it, so a change there shows up as a type error.

## License

MIT. See [LICENSE](LICENSE).
