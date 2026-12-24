<h1 align="center">
  <code>onecli-sdk</code>
</h1>

<p align="center">
  Official Python SDK for <a href="https://onecli.sh">OneCLI</a>. Keep keys and app connections in vaults, start agent sessions for the services you choose, and let agents call APIs through the OneCLI gateway without ever seeing a secret.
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

You install `onecli-sdk` and import `onecli` (`from onecli import OneCLI`). Python 3.11 or later. It needs `httpx2`, `anyio` and `pydantic` 2. Every call is there twice: `OneCLI` blocks, `AsyncOneCLI` is the same with `await`, on asyncio or trio. This is the Python twin of the Node SDK, [`@onecli-sh/sdk`](https://github.com/onecli/node-sdk): the same calls, checks, retries and errors, with Python names.

## Three parts, one package

A vault holds **services**: keys and app connections. An **agent session** is a token for chosen services of one vault, with an end date. An **identity** starts agent sessions and can do nothing else: a **machine** (a machine identity, which belongs to one vault and holds **auth keys**) or a **device** (a person's device, signed in with `onecli login`, which holds a **device key**). The SDK has an **owner part**, an **identity part** and a **session's own part**. The key you hold picks the part.

| Part | Made with | Key | Can |
| --- | --- | --- | --- |
| Owner | `OneCLI(key=...)` | a managing key (`oc_key_...`), or a device key that may manage | manage vaults and services, machines and their auth keys, start and end agent sessions, answer requests |
| Identity | `OneCLI.identity()` | a machine's auth key (`oc_auth_...`) or a device key (`oc_device_...`) | start agent sessions on the vaults it reaches, change and end the ones it started, read those vaults and their services. Nothing else |
| The session's own | `OneCLI.agent_session()` | the session's token (`oc_agent_...`) | see the services it was given, check a call, ask for a service, set up a sandbox, end itself |

A key of the wrong kind raises at once, before any network call, and the message names the right part. The server checks every call anyway: a session's token and an auth key never reach a managing call, and a session can never give itself a service or more time.

No key at all? [`OneCLI.signup()`](#an-agent-with-no-key-signs-up) gives your agent a key at once, and a person claims it into their organization.

## Start a session with an auth key

Code that only starts agent sessions, such as a CI job or a server that runs agents in sandboxes, should hold an auth key and not a managing key. An auth key cannot read a value, change a vault, make a key or answer a held call, so a leaked one costs far less.

A person who manages a vault makes a machine for it and an auth key in the dashboard, or with the [owner part](#machines-and-auth-keys). On a person's own device, `onecli login` stores a device key instead. Keep the auth key in `ONECLI_AUTH_KEY`, beside your own code.

```python
from onecli import OneCLI

with (
    OneCLI.identity() as identity,  # reads ONECLI_AUTH_KEY
    identity.agent_sessions.create(
        services="all",  # or a list of service ids
        ttl_seconds=3600,
    ) as session,
):
    sandbox = Sandbox.create(env=session.env, allowed_hosts=session.allow_hosts)
    sandbox.exec(session.setup_command)
```

The session is the same `AgentSession` the owner part answers: see [An agent session for a sandbox](#an-agent-session-for-a-sandbox). The sandbox gets `session.env`, which holds the session's token only. **The auth key never goes into the sandbox.**

- **Which vault.** A machine has one vault, so `vault_id` and `vault_name` can be left out. A device reaches every vault its person can use, so it names one. A vault the identity does not reach answers 404. An empty `vault_id` or `vault_name` is refused: leave both out to mean the machine's own vault.
- **Its own sessions only.** `identity.agent_sessions.list()` shows the sessions this identity started, and another one's session answers 404. A device key that may manage acts as its person here instead, and sees what its person sees. A session a device starts is the device's, and signing the device out ends it.
- **No tie to the key.** An auth key has no end date: it stops by itself after 90 days unused. A device key ends after 90 days. Its end or its revoke does not end the sessions it started: they belong to the identity.
- **Paused or deleted.** A person can pause a machine: its auth keys answer 403 (`error.details[0].issue` is `identity_paused`) and its sessions are paused, until it is turned on again. Deleting it revokes its auth keys and ends its sessions. An auth key that ran out, was revoked or belongs to a deleted machine answers 401, and so does a signed-out device key (run `onecli login` again). A call an identity may not make answers 403 with `identity_not_allowed`.

| Call | Route |
| --- | --- |
| `me()` (the identity, `machine` or `device`, its organization, and the key that called with its end date, `None` for no end) | `GET /v2/identity` |
| `signups.me()`, `signups.replace_key()` (a key from `OneCLI.signup()` only) | `GET /v2/signups/me`, `POST /v2/signups/me/key` |
| `vaults.list(q=, limit=, cursor=)`, `vaults.iterate()`, `vaults.get(id)`, `vaults.get_by_name(name)` | `GET /v2/vaults`, `GET /v2/vaults/:id` |
| `vaults.sources(id)`, `vaults.iterate_sources(id)` | `GET /v2/vaults/:id/sources` |
| `services.list(vault_id)`, `services.iterate(vault_id)` (never a value) | `GET /v2/vaults/:id/services` |
| `agent_sessions.create(services=, vault_id= or vault_name=, ...)` | `POST /v2/agent-sessions` |
| `agent_sessions.list()`, `.iterate()`, `.get(id)`, `.rename(id, name=)`, `.extend(id, ...)`, `.add_service(id, service_id)`, `.remove_service(id, service_id)`, `.end(id)` | `/v2/agent-sessions` |

These are the owner part's own calls, with the same arguments, retries and errors. An identity is not shown people: a vault's `members` is empty for it. `AsyncOneCLI.identity()` gives the same with `await`.

To a type checker, `identity.agent_sessions` is `AgentSessions[Literal[True]]`: the `True` says a start may name no vault. The owner part's is plain `AgentSessions`, where leaving the vault out is a type error. The Node SDK writes the type of `create`'s input in that place. Python has no such type, because the input is keywords.

## Owner part

```python
import os

from onecli import OneCLI

with OneCLI(key=os.environ["ONECLI_API_KEY"]) as onecli:
    vault = onecli.vaults.create(name="ci")

    stripe = onecli.services.create(
        vault.id,
        kind="api_key",
        name="Stripe test key",
        value=os.environ["STRIPE_TEST_KEY"],
        host_pattern="api.stripe.com",
        injection_config={"header_name": "Authorization", "value_format": "Bearer {value}"},
    )
```

No answer ever carries a service's value. Answers are pydantic models with Python names (`vault.created_at`). `model_dump(by_alias=True)` gives the API's own names, and a field this version does not know yet is kept in `model_extra`. A nested input, such as `injection_config` or a rule's `targets`, takes a model from `onecli.types` or a plain dict, with Python or API names. Every owner call is in the [table below](#owner-calls).

`with` closes the client's connections at the end (or call `close()`, `aclose()` for `AsyncOneCLI`).

`AsyncOneCLI` has every call too. Here it reads the vault made above:

```python
import asyncio

from onecli import AsyncOneCLI


async def main() -> None:
    async with AsyncOneCLI() as onecli:  # the key from ONECLI_API_KEY
        vault = await onecli.vaults.get_by_name("ci")
        async for service in onecli.services.iterate(vault.id):
            print(service.name)


asyncio.run(main())
```

## An agent session for a sandbox

`agent_sessions.create` starts a session and answers everything a sandbox needs to call APIs through the gateway. `Sandbox` below stands for your sandbox provider's own SDK. Each one has its own names for the two options.

```python
with onecli.agent_sessions.create(
    vault_name="ci",
    services=[stripe.id],  # or "all"
    ttl_seconds=3600,
) as session:
    sandbox = Sandbox.create(
        env=session.env,  # proxy settings, certificate paths and the session's token
        allowed_hosts=session.allow_hosts,  # the gateway and the API, nothing else
    )
    sandbox.exec(session.setup_command)  # once, before the first call
    sandbox.exec("curl https://api.stripe.com/v1/balance")  # the gateway adds the key

# Leaving the block ends the session.
```

With `AsyncOneCLI`: `async with await onecli.agent_sessions.create(...) as session:`. Without a `with` block, call `session.end()` in a `finally`.

### Which services

`services` is required. There is no default.

- A list of service ids: the session may use those and nothing else. `onecli.services.list(vault.id)` gives the ids. An empty list starts a session with no service.
- `"all"`: every service the vault has now. A service added to the vault later is not in the session.

A session is never given a secret manager. A key points at an item in one instead (see [Keys from a secret manager](#keys-from-a-secret-manager)), and a session that has the key gets the item's value. `source_ids` is gone from `agent_sessions.create`: the server answers 422 with `source_not_listable` for any source.

Leaving `services` out is a type error, and at run time a `TypeError` before any call. The server refuses such a call too (422) and starts nothing. The SDK never reads a missing list as `"all"`.

Each of a session's services says whether it is `shared`: `True` for a service of the organization that is shared with the vault. Such a service is not the vault's own, so `services.list(vault_id)` does not list it. A session's services can change while it runs: `agent_sessions.add_service(id, service_id)` and `agent_sessions.remove_service(id, service_id)`, or a person changes it on the session's page.

### What the session gives you

| Member | What it is |
| --- | --- |
| `session.env` | The environment variables for the sandbox, as a new `dict` on each read. It holds the token: do not log it. |
| `session.setup_command` | One shell line to run once in the sandbox. It writes the certificate files that `env` points at. It holds no secret and takes none as an argument: the script reads the token from the environment. Running it again is safe. Where a command is a list of arguments: `["sh", "-c", session.setup_command]`. |
| `session.allow_hosts` | The hosts the sandbox must reach: the gateway and the API. Enough for an allow list. |
| `session.base_url(host)` | A base URL on the gateway for one API, for a client that cannot use the proxy settings. See [below](#a-client-that-cannot-use-a-proxy). |
| `session.end()` | Ends the session. Its token stops working at once for new requests. A connection already open stops on its next request. Everything else the session has open is closed: a response still streaming, a WebSocket, a tunnel, a database connection. Closing starts within 10 seconds, or within 70 seconds if the gateway could not be told. A response still streaming arrives broken, not whole. One that ends within a second of starting may still arrive whole. A database statement in flight is cancelled. Safe to call twice, and from two threads or tasks at once. A session already over counts as ended. A server that does not know the token does not: `end()` then raises, since the session may live on (check `ONECLI_URL`). |
| `session.token` | The token itself (`oc_agent_...`). It is shown once, here: it cannot be read again later. |
| `session.id`, `name`, `vault`, `services`, `status`, `expires_at`, ... | The session as it started. Read `agent_sessions.get(session.id)` for how it is now. |

Good to know:

- Give `session.env` when the sandbox is made, so every command in it has the settings.
- Until `setup_command` has run, HTTPS calls in the sandbox fail with a certificate error.
- The sandbox needs `sh`, `curl` and the system's root certificates (the `ca-certificates` package).
- `repr(session)` shows `'[redacted]'` for the token and leaves `env` out. `str(session)` is `AgentSession(<id>)`. A session, like a client, cannot be pickled.
- The certificate files go to `/tmp/onecli` in the sandbox. For another folder, pass `home="/an/absolute/path"` to `agent_sessions.create`.
- The sandbox must be able to reach the API address your client uses. `session.env` passes it on as `ONECLI_API_HOST`.
- When the end fails as the `with` block leaves, that error is raised. When the block raised an error of its own, or was cancelled or interrupted, that one goes on and the failed end is dropped: call `session.end()` yourself to hear of it. The end runs even when the block was cancelled. The Node SDK always drops a failed end on the way out of a scope.
- `agent_sessions.create` is never sent twice by the SDK after it may have run, and you should not wrap it in a retry of your own: see [Retries](#retries-timeouts-and-request-ids).

### What works through the gateway

Checked with the hosted gateway, in a sandbox that allows only `session.allow_hosts`:

| Client | Works |
| --- | --- |
| `curl`, `git`, `pip`, `uv`, Python `requests`, `httpx2` | Yes |
| Node `fetch`, Node 22.21 and later | Yes |
| Node `fetch`, an older Node (20, or 22 before 22.21) | No. It does not read the proxy from the environment, so the call goes straight to the host with no credential, or is blocked where the sandbox allows only `session.allow_hosts`. Use `session.base_url(host)`, or a newer Node. |
| `wget`, Python `urllib` | No. They cannot use an HTTPS proxy. Use `session.base_url(host)`. |

The SDK itself goes straight to the API: `session.env` names the API in `NO_PROXY`, and the SDK's own client never takes the gateway as its proxy, also in a shell that `onecli connect` set up. A company proxy is still used. Inside `onecli run` the agent holds no token, so the SDK's session part cannot be used there: use the onecli commands. Under --enforce nothing but the gateway is reachable, so the SDK cannot call the OneCLI API at all. The Node SDK's README covers the clients of other languages.

Call `https://` addresses. The gateway refuses a plain `http://` call to a host that has a service (403 `cleartext_refused`), so a key never travels in clear text.

### How long the session runs

```python
onecli.agent_sessions.create(vault_id=vault_id, services=services)  # stops by itself after 1 hour
onecli.agent_sessions.create(
    vault_id=vault_id, services=services, ttl_seconds=4 * 3600
)  # 5 minutes to 90 days
onecli.agent_sessions.create(
    vault_id=vault_id, services=services, expires_at=run_ends
)  # an aware datetime, or ISO 8601
onecli.agent_sessions.create(
    vault_id=vault_id, services=services, no_expiry=True
)  # until someone ends it

onecli.agent_sessions.extend(session.id, ttl_seconds=2 * 3600)  # a new end, counted from now
```

Give at most one of the three (`extend` takes exactly one). Set the lifetime above your longest run: when it ends, the sandbox's calls start to fail. The server counts the time. A `datetime` with no timezone is refused: it could be any of 24 moments. A session started with a key never ends after the key does: its end is moved in to the key's, and `expires_at` in the answer says when. Revoking the key ends the sessions it started.

A session is `live`, `paused`, `expired` (its end date passed) or `ended` (someone ended it, its key was revoked, its machine was deleted, or its device was signed out). A `paused` one is not over, but its token does not work now, because what started it can no longer use the vault: a person who was taken off it, or a machine that is paused. `started_by` says which (`started_by.identity.paused`). It works again by itself when the starter can use the vault again, and until then it can still be renamed, changed and ended. One that is paused or over fails the same way everywhere, from the next call on:

- Through the proxy, the gateway refuses the tunnel with 407. `curl` exits with code 56 (`CONNECT tunnel failed, response 407`).
- `session.base_url(host)` and the API answer 401. To the session's own token the API says why in `error.code`: `session_over` (it ended or ran out: start a new one) or `session_paused` (do not start a new one: the same token works again when what started it can use the vault again). `end()` on a paused session raises that 401, because the session is not over. A person, a key or the identity that started it ends it with `agent_sessions.end(id)`.
- It stays listed for 30 days: `agent_sessions.list(status="ended")`. It cannot be changed or started again (409).

Start a new session to go on.

### A session's name

`name` is a label for a person to read. Another session on the vault may have the same name, so a start or a rename is not refused for it. A session is found by its id.

### A vault by name

`vault_name` is sent to the server, which finds the vault among the ones you can use. Two vaults of that name: the call fails with 409, so use `vault_id`. Give `vault_id` or `vault_name`, never both. `onecli.vaults.get_by_name(name)` finds a vault by its exact name on its own, and raises when none or more than one has it.

### Words that describe the agent

These show in the dashboard and in the activity list. None of them decides what the session may use: its services do.

| Field | What it is |
| --- | --- |
| `name` | The session's name. Left out: the server picks one. |
| `runtime` | What the agent runs on: a short label in small letters, such as `docker` or `macos`. |
| `provider` | Where it runs: a short label in small letters, such as `e2b`. |
| `kind` | Which agent it is: a short label in small letters, such as `claude` or `codex`. |

### A client that cannot use a proxy

`session.base_url("api.example.com")` gives `https://<gateway>/r/api.example.com`. Set it as the client's base URL and send the session's token as `Authorization: Bearer`. The gateway takes the token off and adds the real key, as it does through the proxy. No certificate and no setup command are needed, and `session.env` lets a call to the gateway skip the proxy.

- The client must be able to send `Authorization: Bearer`. One that can only send its key in another header, such as `x-api-key`, cannot use this.
- A host the session has no service for is refused. See [What the gateway says](#what-the-gateway-says).

## An agent with no key signs up

An agent with no account and no key signs up. It gets a key at once, and a person claims it into their organization. It is what `onecli signup` does.

```python
from onecli import OneCLI

started = OneCLI.signup(computer="agent", name="research-bot", services=["github"])
save_key(started.key)  # shown once: keep it now, somewhere safe
print(f"Open {started.claim_url} and check that the page shows {started.code}.")

with OneCLI.identity(auth_key=started.key) as me:
    signup = me.signups.me()  # signup.status: unclaimed, then claimed
    if signup.replace_key:
        # The person chose the other kind of key: swap it once, and drop the old one.
        save_key(me.signups.replace_key().key)
```

- `computer` says what the agent runs on. `"person"`: a person's computer, and the key is a device key (`oc_device_...`). `"agent"`: a computer of its own, and the key is a machine's auth key (`oc_auth_...`).
- Until it is claimed, the key starts agent sessions that reach the test key's host only, and an unclaimed sign-up is deleted after 7 days. When a person claims, the same key works in their organization.
- The person picks what the key becomes: a device or a machine. When they pick the other kind than `computer` said, `signups.me().replace_key` is true. Call `signups.replace_key()` once with the old key: it answers the new one, and the old one stops working.
- `name`, `kind` and `services` are what the person sees. `services` takes app ids (`github`) or hosts (`api.stripe.com`); a name that is neither comes back in `unknown_services`. `email` binds the claim to your person's address, only if they gave it to you. `use_only=True` asks that the key never manage OneCLI.
- `signup` and `replace_key` are sent once, and again only when the server was too busy (429): a second try could make a second sign-up, or lose the new key.
- Neither `repr()`, `str()`, `vars()` nor a pickle shows the key or the claim link. With `AsyncOneCLI`, `await AsyncOneCLI.signup(...)`.

## A token you already hold

For a session's token you have already, from `agent_sessions.create` or the dashboard:

```python
with OneCLI.agent_session(token=saved_token) as me:
    session = me.sandbox()

sandbox = Sandbox.create(env=session.env, allowed_hosts=session.allow_hosts)
sandbox.exec(session.setup_command)
```

- One call, `GET /v2/agent-sessions/me`. Everything the server sent is checked before `sandbox()` answers, so a bad answer fails here and not when the sandbox starts.
- The answer is a `SandboxSession`: `id`, `name`, `vault_id`, `expires_at`, `gateway`, and `env`, `setup_command`, `allow_hosts`, `base_url(host)`, `token` and `end()`. It is not a context manager, so no block ends it: it is a session you were handed. For the certificate files in another folder, pass `sandbox(home="/an/absolute/path")`.
- A session that is over fails with 401 `session_over`. Start a new one, or ask for one again. A paused one fails with 401 `session_paused`: do not start a new one, the same token works again when what started it can use the vault again.

## The session's own part

Inside a sandbox that has `ONECLI_AGENT_TOKEN` and `ONECLI_API_HOST` (`session.env` holds both, and the `onecli connect` command writes them):

```python
from onecli import OneCLI

with OneCLI.agent_session() as me:
    me_now = me.status()  # onecli status: me_now.vault, me_now.gateway, me_now.expires_at
    for service in me.iterate_services():  # onecli services
        print(service.name, service.hosts, service.allows, service.state)
    verdict = me.check("POST", "https://api.stripe.com/v1/charges")  # onecli check
    asked = me.request_service("gmail")  # onecli request
    if not asked.ready:
        print(asked.line)  # Tap to add Gmail: https://...
    # verdict.decision: allowed | blocked | needs_approval | no_service | destination_refused | unknown

    settings = me.sandbox()  # env, setup_command and allow_hosts, for a sandbox you start
    me.end()  # onecli disconnect
```

| Call | What it does |
| --- | --- |
| `status()` | The session: its name, its vault, when it ends, where its gateway is. |
| `services(limit=, cursor=)`, `iterate_services()` | The services the session was given, with what each allows. Never a value. |
| `check(method, url)`, `check(service=)` | What the gateway would decide for one call, or for a service (an app id or a host), with nothing sent. `url` is the link a person opens to fix it, and `app` the app it is for. `no_service` with `code="not_in_session"` means the vault has a service for the host that the session was not given: `service.id` names it, and a person can add it to the session. With `code="permission_not_set"` or `"permission_never"` the session has the service and the vault withholds its credential: the call would go out with none, there is nothing to ask for, and only a person can change the permission. |
| `request_service(name)` | Asks for a service by app id (`gmail`) or host. `ready` is true when the session has it. If not, `line` is the one line to send your person, `Tap to add Gmail: <url>`. Nothing waits: once they add it, the same calls work. |
| `sandbox(home=)` | See [A token you already hold](#a-token-you-already-hold). |
| `end()` | Ends the session. Its token stops working at once for new requests. A connection already open stops on its next request. Everything else the session has open is closed: a response still streaming, a WebSocket, a tunnel, a database connection. Closing starts within 10 seconds, or within 70 seconds if the gateway could not be told. A response still streaming arrives broken, not whole. One that ends within a second of starting may still arrive whole. A database statement in flight is cancelled. Safe to call twice. |

`AsyncOneCLI.agent_session()` gives the same with `await`. A session cannot give itself a service or more time. When it lacks a service, `request_service` gives the line to send its person. When its time runs out, they start a new session.

## What the gateway says

Calls from a sandbox reach their API through the gateway, so the gateway's own refusals arrive on ordinary responses. `parse_gateway_error(body)` reads them. A `GatewayError` is a `TypedDict`, so its fields keep the gateway's own names:

```python
import httpx2

from onecli.gateway import SERVICE_ID_HEADER, parse_gateway_error

response = httpx2.get("https://api.github.com/user")
if not response.is_success:
    refused = parse_gateway_error(response.json())
    if refused is None:
        pass  # not the gateway's: the API's own error
    elif refused["error"] == "not_in_session":
        # The vault has a service for this host, and the session was not given it.
        print(f"A person can add it here: {refused['url']}")
    elif refused["error"] == "no_service":
        # The vault has nothing for this host. A person can add it.
        print(refused.get("url"))
    elif refused["error"] == "multiple_services":
        ...  # Send it again with {SERVICE_ID_HEADER: refused["services"][0]["id"]}
```

Where a provider's clients read errors in a format of their own (Google, Stripe, Slack and others), the gateway answers in that format, with its own error under `onecli`. `parse_gateway_error` returns that one, so you read every gateway error the same way. Slack's comes with status 200 and `"ok": false`, as every error of Slack's does, so for Slack read the body whatever the status.

| Code | Means |
| --- | --- |
| `not_in_session` | The vault has a service for this host, and the session does not include it. Carries `service_id` and `url`, where a person can add it. |
| `permission_not_set` | The session includes a service for this host, but the vault has set no permission for it, so the call went out without its credential. Carries `service_id` and `url`, where a person sets it. |
| `permission_never` | The session includes a service for this host, but the vault is set to never give it to agents, so the call went out without its credential. Carries `service_id` and `url`. Only a person can change that. When a tool of the service is set above never, that tool still works (a tool at ask waits for your person), and every other call to the service is refused with 403 `blocked_by_policy`. |
| `no_service` | The vault has nothing for this host. Carries `url`, where a person can add it: they connect a known app, or add a key for any other host. |
| `multiple_services` | More than one service of the session serves the call. Send it again with the `x-onecli-service-id` header (`SERVICE_ID_HEADER`). |
| `service_not_found`, `service_host_mismatch`, `service_needs_reconnect` | The named service is not the session's for this host (pick from `services`, and when that list is empty send the call without the header), the call went to another host than the service is bound to, or the app must be signed in again. |
| `unauthenticated` | No token, or one that does not work: also a new connection of a session that is paused, ended or expired. |
| `session_over` | 401 on a connection that was open when the session ended or ran out. Nothing was sent, and the gateway closes the connection. Start a new session. |
| `session_paused` | 401 for a call that waited for approval, or on a connection that was open when the session was paused. Nothing was sent. Do not start a new session: the same token works again when what started it, a person or an identity, can use the vault again. |
| `approval_pending` | 403: the call needs a person's approval. Nothing was sent yet, and nothing is broken. OneCLI kept the call, or says in `message` that it could not. Give your person `url`. They approve the call, or the whole command it came from. Then collect the answer: send the very same call again once they have approved, as an agent does by running the same command again, or read the call's outcome by its id (`GET /v2/agent-sessions/me/approvals/{id}`, which `onecli approvals wait <approval_id>` calls). Do one or the other. An outcome with the state `command_approved` means a person approved the whole command: nothing was sent, and the agent runs the command again. When the `message` says OneCLI could not keep the call, a person can only approve the whole command or deny, and there is no answer to collect: the agent runs the command again. Sent before a person answers, the same call answers `approval_pending` again at once, with the same `approval_id`, so do not send it in a loop to wait. While an approved call is being sent, the same call waits up to 3 seconds for the outcome. A person can approve until `expires_at`. |
| `too_many_pending_approvals` | 429: the session has 50 calls waiting for approval, or its vault has 200 across its sessions. This one was not kept and nothing was sent. A person answers the waiting ones at `url`. |
| `approval_result_unknown` | 403: a kept call was approved and sent, and no answer came back. It may have run: check before you send it again. Carries `approval_id`. |
| `approval_answer_too_large` | 403: a kept call was approved and sent, and the answer's body was not kept: it was larger than 1 MiB, or your organization's kept calls were at their size limit. `status` is the service's own status. Carries `approval_id`. The call ran. To read the whole answer, run the read's command again with `onecli exec` and ask your person to approve the whole command. Or send the read with the request header `X-OneCLI-Keep: false`: that call is not kept, it waits on its connection, and its answer comes back whole. |
| `approval_cancelled` | 403: the agent cancelled the kept call, or sent a call that replaced it (`X-OneCLI-Replaces`), just as this connection was being answered. Nothing was sent. Carries `approval_id`. It is rare: at any other time a cancelled call sent again is a new call, and answers `approval_pending` with a new id. |
| `approval_no_longer_valid` | 403: a person allowed the call, but while it waited the session lost the service, or the vault's permissions changed to refuse it. Nothing was sent. Do not send it again on your own: run `onecli check` to see what the call would do now, and tell your person. Carries `approval_id`. |
| `credits_exhausted` | 429: the organization has used its credits for this period. Nothing was sent. `refills_on` is the day they refill. Tell your person: they can upgrade at `upgrade_url`. |
| `app_unavailable` | 403: the organization does not allow this app. Only an admin can change that. |
| `resource_access_denied` | 403: the call is outside what the session may reach on this service. `allowed` lists what it may reach, when the gateway says. |

A call that needs approval used to wait on its open connection until a person answered. Now it answers `approval_pending` at once, OneCLI sends the call itself when a person approves, and the agent collects the answer afterwards. This holds for a program that answers approvals for its agents too: when `approvals.decide` approves a kept call, OneCLI sends it. Its answer does not come back on the connection the agent made, which was answered already: the agent collects it. A few calls cannot be kept, which means OneCLI cannot store them to send later: a body over 1 MiB, a call whose answer carries a secret, git, a call to a model provider and Postgres. What such a call does depends on how it was sent. Made by a command the agent ran with `onecli exec`, it answers `approval_pending` at once too, and its `message` says OneCLI could not keep it. Nothing of it is stored, so OneCLI never sends it: a person approves the whole command or denies, and the agent runs the command again. Its outcome ends as `command_approved`, `denied`, `expired` or `cancelled`, with no answer to collect. For example, a command that uploads a 5 MB file stops at the upload, a person approves the command, and the same command run again uploads the file. A git clone stops at its first request, and one approval of its command covers the whole clone. In `approvals.list`, such a row has `command_only` set to `true`. On it the decision `approve` is refused with `409` `CONFLICT`, and nothing is decided: answer with `approve_command` or `deny`. `always_allow` is not offered on such a row: it answers `422` `UNPROCESSABLE`, and no permission is changed. `command_only` is always `false` on a row with no `command`. A call that cannot be kept and has no command to approve still waits on its connection, for up to 180 seconds: one not run with `onecli exec`, one whose command line is over 512 bytes, one that goes out with no credential of the session, one whose answer carries a secret (GitHub's secret scanning alerts), and every Postgres statement. A person answers such a call while it waits, so tell them first and send it when they are ready. When nobody answers in time it answers `manual_approval_denied` with `reason: "expired"` and a `url`, the page where they answer: it was not refused, nothing was sent, and the call is sent again when the person is ready. A call that carries the request header `X-OneCLI-Keep: false` waits on its connection too: it is not kept, and its answer comes back whole, however large. The header is never sent to the service. The header applies to a new call only. While the same call of the session is still kept, it is answered as that kept call, with or without the header: collect its outcome or cancel it first. What the same call gets once it has its outcome depends on the call. A read (GET or HEAD) that its service answered with a status under 400, and whose answer's body was kept, is read again: the same call sent again gets that same answer every time, for the 15 minutes the outcome is kept, and is not sent to the service again. Its outcome has `readAgain: true`. To have the read sent anew, drop the kept answer first: `onecli approvals cancel <approval_id>`, or the request header `X-OneCLI-Replaces: <approval_id>` on the new call. It is then a new call and a new approval. Every other outcome is told to the same call once: any other method, a status of 400 or more, a refusal of OneCLI's own, an answer whose body was not kept, a denial, an expiry and an unknown result. After that, the same call sent again is a new call with a new `approval_id`. A person can also approve the whole command a call came from, when the agent ran it with `onecli exec`. That sends nothing. The waiting call's outcome reads `command_approved`, with no answer, and the agent runs the command again: one approval of a command covers one run of it, for that service, for 15 minutes at most. Approved on a request that only reads, it covers reads only. Another run, or another command, asks again. A program that answers approvals does this with the decision `approve_command`, on a row that has a `command`. In the activity list, a row's `approval` is `cancelled` when the agent cancelled the call, replaced it, or closed the connection of a call that waited on it: nothing was sent. A WebSocket that needs approval is refused: it never waits.

When an agent session ends, runs out or is paused, the gateway closes everything it has open: a response still streaming, a WebSocket, a tunnel, a database connection. For a session that is ended or paused, closing starts within 10 seconds, or within 70 seconds if the gateway could not be told. A session that runs out is closed at its end date, or up to a second later for a response that had just started. A WebSocket is closed with code 1008, with `session_over` or `session_paused` as the reason. A response still streaming arrives broken, not whole. One that ends within a second of starting may still arrive whole. `httpx2` raises `RemoteProtocolError`, and `http.client` raises `IncompleteRead` from `read()` and `read1()`. Reading lines with `for line in response` from `urllib` does not raise: the loop ends early, so check for your stream's own end marker. A database statement in flight is cancelled.

The answer header `x-onecli-services` (`SERVICES_HEADER`) lists the services that could serve a call. The other codes (`blocked_by_policy`, `rate_limited`, `manual_approval_denied`, ...) are typed too: see `GatewayError`.

## Owner calls

Ids, and the one value a call is about (a key's new value, a version), come first. Every other argument is keyword-only.

| Call | Route |
| --- | --- |
| `vaults.list(q=, limit=, cursor=)`, `vaults.iterate(q=)` | `GET /v2/vaults` |
| `vaults.get(id)`, `vaults.create(name=)`, `vaults.rename(id, name=)`, `vaults.delete(id)` | `/v2/vaults/:id` |
| `vaults.get_by_name(name)` (the one vault with exactly this name) | `GET /v2/vaults?q=` |
| `vaults.sources(id, limit=, cursor=)`, `vaults.iterate_sources(id)` (connected secret managers) | `GET /v2/vaults/:id/sources` |
| `vaults.connect_source(id, provider="onepassword", service_account_token=)`, `vaults.connect_source(id, provider="bitwarden", pairing_code=)` | `POST /v2/vaults/:id/sources` |
| `sources.get(id)` (with `live`: whether it works now), `sources.disconnect(id)` | `/v2/sources/:id` |
| `sources.entries(id, parent=, search=, limit=, cursor=)`, `sources.iterate_entries(id, parent=, search=)` | `GET /v2/sources/:id/entries` |
| `sources.check(id, ref)` | `POST /v2/sources/:id/checks` |
| `services.list(vault_id, deleted=, source=)`, `services.iterate(vault_id)` (`source`: only the keys that read from this provider) | `GET /v2/vaults/:id/services` |
| `services.create(vault_id, kind=, value= or source=, ...)` (an API key or an LLM key) | `POST /v2/vaults/:id/services` |
| `services.get(id)`, `services.update(id, ..., if_match=)`, `services.delete(id, destroy=)`, `services.restore(id)` | `/v2/services/:id` |
| `services.set_value(id, value, if_match=)`, `services.set_value(id, source=, if_match=)` | `PUT /v2/services/:id/value` |
| `services.versions(id)`, `services.restore_version(id, version)` | `/v2/services/:id/versions` |
| `services.get_permissions(id)`, `services.set_permissions(id, service=, tools=)` | `/v2/services/:id/permissions` |
| `agent_sessions.list(vault=, q=, service=, status=, identity=)`, `agent_sessions.iterate()` (`q`: the name contains it, `service`: only sessions that were given this service, `status`: `live` for the sessions that are not over, live or paused, or `ended`, `identity`: only the sessions this identity started) | `GET /v2/agent-sessions` |
| `agent_sessions.create(vault_id= or vault_name=, services=, name=, runtime=, provider=, kind=, ttl_seconds= or expires_at= or no_expiry=, home=)` | `POST /v2/agent-sessions` |
| `agent_sessions.get(id)`, `agent_sessions.rename(id, name=)`, `agent_sessions.extend(id, ttl_seconds= or expires_at= or no_expiry=)`, `agent_sessions.end(id)` | `/v2/agent-sessions/:id` |
| `agent_sessions.add_service(id, service_id)`, `agent_sessions.remove_service(id, service_id)` | `PUT`, `DELETE /v2/agent-sessions/:id/services/:serviceId` |
| `approvals.list(vault=)`, `approvals.decide(id, vault=, decision=)` (a key needs `approve`) | `/v2/approvals` |
| `machines.list(vault_id, limit=, cursor=)`, `machines.iterate(vault_id)` | `GET /v2/vaults/:id/machines` |
| `machines.create(vault_id, name=, description=)` | `POST /v2/vaults/:id/machines` |
| `machines.get(id)`, `machines.update(id, name=, description=, paused=)`, `machines.delete(id)` | `/v2/machines/:id` |
| `auth_keys.list(machine_id, limit=, cursor=)`, `auth_keys.iterate(machine_id)` (never the key itself) | `GET /v2/machines/:id/auth-keys` |
| `auth_keys.create(machine_id, name=)` (the key is shown once) | `POST /v2/machines/:id/auth-keys` |
| `auth_keys.revoke(machine_id, key_id, end_sessions=)` | `DELETE /v2/machines/:id/auth-keys/:keyId` |
| `keys.list()`, `keys.iterate()`, `keys.get(id)`, `keys.revoke(id, revoke_auth_keys=)` (a key cannot make a key) | `/v2/keys` |
| `org_rules.list()`, `.get(id)`, `.create(name=, action=, ...)`, `.update(id, ...)`, `.delete(id)` | `/v2/org/rules` |
| `org_mcp_apps.list()`, `.set(id, allowed=)` (the chat apps that may connect over MCP. Only an admin's key changes one, and `allowed=False` ends the agent sessions the app started) | `/v2/org/mcp-apps` |
| `activity.list(vault=, session=, result=, from_=, to=)`, `activity.iterate()` | `GET /v2/activity` |
| `activity.usage(days=, vault=, session=)` (`days`: 4, 14 or 30) | `GET /v2/usage` |
| `health()` | `GET /v2/health`. Needs no key. |
| `skill()` | `GET /v2/skill`: the OneCLI skill for agents as markdown. What OneCLI is, how to call an API through the gateway, and what to do when a call is held. Needs no key. |

`list` gives one page (`page.data`, `page.next_cursor`). `iterate` walks every page: a `for` loop, or `async for` with `AsyncOneCLI`. In `org_rules.update`, `None` clears `conditions`, `description`, `rate_limit` and `rate_limit_window`, and in `machines.update` it clears `description`. Leave one out to keep it.

What a key may do:

| Permission | Reaches |
| --- | --- |
| `manage` | Everything on the vaults its person can use, short of answering held calls. A session it starts never ends after the key does. |
| `approve` | Held calls (`approvals`). No other permission includes it. |

A key has `manage`, `approve` or both. For code that only starts sessions there is no key permission: use a [machine's auth key](#start-a-session-with-an-auth-key).

### Machines and auth keys

```python
machine = onecli.machines.create(vault.id, name="nightly-ci")

auth_key = onecli.auth_keys.create(machine.id, name="runner")
save_to_your_secret_store(
    "ONECLI_AUTH_KEY", auth_key.key
)  # shown once, here: it cannot be read again
```

- `auth_key.key` is the key itself. `repr(auth_key)` shows `'[redacted]'` for it, `str(auth_key)` is `CreatedAuthKey(<id>)`, and it cannot be pickled, as a session cannot. The Node SDK's `JSON.stringify` of one shows `[redacted]`: Python has no such print of an object, so there is nothing to match. `auth_key.expires_at` is `None`: an auth key has no end date, and stops by itself after 90 days unused.
- **Replace a key with no gap.** A machine may hold several live auth keys: make the new one, switch your code to it, then `auth_keys.revoke(machine.id, old_key_id)`.
- `auth_keys.revoke` leaves the sessions the key started running. `end_sessions=True` ends them too.
- `machines.update(id, paused=True)` refuses the machine's auth keys and pauses its sessions at once. `paused=False` brings back the same keys and the sessions that are not over. `machines.delete(id)` revokes its keys and ends its sessions for good.
- `can_change` on each machine says whether you may rename, pause and delete it, and make and revoke its auth keys. A device is not a machine: `onecli login` makes it, `onecli devices` manages it, and its id answers 404 here.
- `keys.revoke(id)` leaves the auth keys that key made working. `revoke_auth_keys=True` revokes them too. `auth_key_count` on a key says how many are live.
- `auth_keys.create` is never sent twice by the SDK after it may have run, and you should not wrap it in a retry of your own: see [Retries](#retries-timeouts-and-request-ids).

### Keys from a secret manager

A key's value can stay in 1Password or Bitwarden. The key points at an item, and the gateway reads the value when a call uses it. OneCLI never shows or keeps it.

```python
source = onecli.vaults.connect_source(
    vault.id, provider="onepassword", service_account_token=os.environ["OP_SERVICE_ACCOUNT_TOKEN"]
)

# Find the field a level at a time: 1Password's vaults, then their items, then fields.
top = onecli.sources.entries(source.id).data
items = onecli.sources.entries(source.id, parent=top[0].id, search="openai").data
fields = onecli.sources.entries(source.id, parent=items[0].id).data
ref = next(f.ref for f in fields if f.ref)
onecli.sources.check(source.id, ref)  # found=True, or OneCLIApiError

onecli.services.create(
    vault.id,
    kind="llm_key",
    provider="openai",
    source={"provider": "onepassword", "ref": ref, "label": ["Engineering", "OpenAI"]},
)
```

- A vault has one connection of each provider. `connect_source` again replaces it. Bitwarden takes the `pairing_code` that `aac listen --psk` prints. The token and the code never show in a `repr`, an error or `on_response`, and no answer carries them.
- `capabilities` on a source says how an item is found: `browse` lists entries level by level (`parent=` an entry's `id`, `search=` filters names), and a source with only `search` needs `search=`, the website. A field's `ref` is what a key's `source` takes: `op://vault/item/field` or `bw://<item id>/password`.
- A key takes exactly one of `value` and `source`, in `services.create` and in `services.set_value`. Both or neither is refused before any call. A key with a source needs vault manage. `service.source` says where a key reads its value (`None`: a value kept here, or an app), never the value.
- `sources.check` answers `found=True`. Otherwise it raises `OneCLIApiError` with the reason in `error.details[0].issue`: `not_found`, `not_header_safe` or `invalid_ref` (422), `not_connected` (409), or 503 and 429 when the secret manager cannot answer now.
- `used_by` on a source counts the vault's keys that read from it. `services.list(vault.id, source="onepassword")` lists them.

## Retries, timeouts and request ids

A call that failed is tried again only when that cannot do its work twice.

| Call | Tried again on |
| --- | --- |
| Reads, `PUT` and `DELETE` | no answer (network, timeout), 429, 502, 503, 504 |
| Creates that take an `Idempotency-Key`: `vaults.create`, `services.create`, `services.restore`, `services.restore_version`, `machines.create`, `org_rules.create` | The same. The SDK sends the key itself, one key for every try of a call. |
| Every other call: `agent_sessions.create`, `auth_keys.create`, `OneCLI.signup`, `signups.replace_key`, the session's `check`, a rename or another `PATCH` | 429 only, where the limiter answered before the call ran. These send no `Idempotency-Key`: the server refuses one. After a lost answer the call may have run, and a second run could start a second session or make a second auth key. |

**Do not write a retry of your own around `agent_sessions.create`.** It shows a token once, so the server cannot give the first answer again. When it fails with no answer (a timeout, a dropped connection), a session may have started whose token nobody holds. List the live sessions (`agent_sessions.list(vault=..., q=name, status="live")`), end the stray one with `agent_sessions.end(id)`, and only then start again. Give each session a `name` you can find it by. Its `last_used_at` is `None`: nobody has used its token. Another session may have the same name, so starting again while the stray one lives is not refused: end the stray one first.

**The same holds for `auth_keys.create`.** It shows a key once. When it fails with no answer, a key may have been made that nobody holds: list the machine's auth keys (`auth_keys.list(machine_id)`), revoke the one with your name with `auth_keys.revoke(machine_id, key_id)`, and only then make another. Two live auth keys of one machine cannot have the same name (409, `name_taken`). The same error comes when the server's answer cannot be read: the key may have been made.

```python
from onecli import OneCLI, ResponseInfo


def log(info: ResponseInfo) -> None:
    print(info.method, info.path, info.status, info.request_id, info.attempt)


with OneCLI(max_retries=3, on_response=log) as onecli:
    onecli.vaults.list(timeout=5.0, max_retries=0)  # this call: 5 seconds, one try
```

- `max_retries` (default 2, at most 10) is how many more tries a call gets. `0` turns retries off.
- `timeout` (default 10) is the seconds one try may take. A whole call never takes longer than `timeout` times `max_retries + 1`, the waits between tries included. That bound is exact for `AsyncOneCLI`. `OneCLI` has no timer to stop a try: `timeout` bounds each step of it (connecting, sending, each read), and the whole body's read, so a slow connect followed by a slow answer can take one try to about twice `timeout`.
- The wait before the next try is random: up to half a second, then up to 1, 2, 4 and at most 8 seconds. When the server sends `Retry-After`, the SDK waits that long if it fits in the call's time. If it does not fit, the call fails at once and the error carries `retry_after`.
- Every method of every part takes `timeout=` and `max_retries=` (`OneCLI.signup` takes them as settings, as a client does).
- To stop an `AsyncOneCLI` call at once, cancel it the usual way: cancel its task, or run it in `asyncio.timeout()` or an anyio cancel scope. It stops during a wait too, and nothing is left open. This is the Node SDK's `signal`.
- `idempotency_key=` on a create makes two calls count as one: `vaults.create(name=..., idempotency_key=...)` with the same key gives the first answer again for 24 hours. A key is 1 to 255 letters, digits or signs, with no space.
- `on_response` is called after every try with a `ResponseInfo`: `method`, `path`, `status`, `request_id`, `attempt` and `duration_ms`, never a header or a body. `status` is `None` for a try that got no answer, so a retry is never silent. Use it to log request ids. Errors carry `request_id` too. What it raises is ignored.
- A `DELETE` that is tried again after a lost answer and then answers 404 counts as done: the first try did the work, and what you deleted or revoked is gone. A 404 on the first try is still an error. Another write that is tried again after a lost answer can fail when its first try did the work: a write with `if_match` with a version conflict. Ending a session twice is fine: `end()` counts a session that is already over as done.
- `http_client=` takes an `httpx2.Client` (an `httpx2.AsyncClient` for `AsyncOneCLI`) of your own, for a proxy or certificates. It stays yours to close. The SDK changes nothing on it: in a shell that `onecli connect` set up, give it a client that does not take the gateway as its proxy.

## Environment variables

| Variable | Used by |
| --- | --- |
| `ONECLI_API_KEY` | owner part, when `key` is not given |
| `ONECLI_AUTH_KEY` | identity part, when `auth_key` is not given |
| `ONECLI_AGENT_TOKEN` | the session's own part, when `token` is not given |
| `ONECLI_URL` | every part (default `https://api.onecli.sh`) |
| `ONECLI_API_HOST` | the identity part, the session's own part and `OneCLI.signup`, when `url` and `ONECLI_URL` are not given |

Each part reads only its own key variable: the owner part never reads `ONECLI_AUTH_KEY`, and the identity part never reads `ONECLI_API_KEY`.

The `onecli` CLI reads `ONECLI_API_HOST` and never `ONECLI_URL`. The owner part reads `ONECLI_URL` and never `ONECLI_API_HOST`. So a shell that sets only one of them can send the SDK and the CLI to different servers. For a server of your own, set both to the same address.

A setting given as an argument wins, an empty string too, as in the Node SDK. An empty environment variable counts as not set.

`session.env` gives a sandbox `ONECLI_AGENT_TOKEN`, `ONECLI_AGENT_SESSION_ID`, `ONECLI_VAULT_ID`, `ONECLI_API_HOST` and `ONECLI_HOME`, with the proxy and certificate variables.

## Errors

Every error the package raises is a `OneCLIError`, so one `except OneCLIError` catches them all. A call the server answered with a failure raises `OneCLIApiError`, with `status_code`, `code` (for example `not_found`), `reason`, `details`, `request_id` and `retry_after`. A 2xx answer that cannot be read raises its parent `OneCLIRequestError`, with `url` and `status_code`. A network failure, a wrong or missing key and a refused argument raise a plain `OneCLIError` before or without an answer. Messages never contain a key, an auth key, a session's token or a proxy address with a token in it, and an error from a network failure does not chain the underlying error, which could show one. A call that starts or makes something that is shown once (`agent_sessions.create`, `auth_keys.create`, `OneCLI.signup`, `signups.replace_key`) is sent once. When no answer comes its error also says the call may have run, and how to find and end or revoke what it made.

```python
from onecli import OneCLIApiError

try:
    onecli.vaults.get("vault_1")
except OneCLIApiError as error:
    if error.code != "not_found":
        raise
```

Every call sends `OneCLI-Client: python-sdk/<version>`: the header's name is exported as `CLIENT_HEADER` and the version as `SDK_VERSION`. `TOKEN_PREFIXES` holds how each kind of token starts (`oc_key_`, `oc_auth_`, `oc_agent_`, ...), for telling a managing key, an auth key and a session's token apart in your own code.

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
bash scripts/sync-fixtures.sh [CHECK]       # Copy (or check) node-sdk's session-env cases from ../node-sdk
ONECLI_LIVE_URL=... ONECLI_LIVE_KEY=... uv run pytest tests/live --no-cov  # Live test, ends and deletes what it makes. ONECLI_LIVE_KEY is a key with manage. Optional: ONECLI_LIVE_KEY_OTHER (another organization's key) and ONECLI_LIVE_AUTH_KEY (a machine's auth key, for the identity part)
```

The async code in `src/onecli/_async` is written by hand. The sync code is made from it, so the two cannot drift: edit `_async`, then run `gen_sync.py`. `openapi/v2.json` is the server's API description, and the public types are made from it, so a change there shows up as a type error.

What CI checks, and what it cannot:

- CI makes `src/onecli/_sync` and `src/onecli/types/_openapi.py` again from their sources and fails when that changes a file. After a change to the spec, run `gen_types.py` and commit both files.
- CI cannot check that `openapi/v2.json` is the server's newest: the server's repository is not there. Run `CHECK=1 bash scripts/sync-spec.sh <cloud dir> <ref>` yourself when the API changes.
- CI skips the test in `tests/test_gateway.py` that compares the gateway's error codes in `GatewayError` with the gateway's own source. Run it yourself when the gateway changes: `ONECLI_GATEWAY_SRC=<onecli>/apps/gateway/crates/proxy/src uv run pytest`.

## License

MIT. See [LICENSE](LICENSE).
