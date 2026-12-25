---
sidebar_position: 5
---

# ACP — Suzent in Someone Else's Editor

Suzent speaks [ACP (Agent Client Protocol)](https://agentclientprotocol.com/)
in **both directions**:

| Direction | Role | Entry point | What it means |
|---|---|---|---|
| Outbound | Suzent is the **client** | `suzent.acp.client` | Suzent drives Claude Code, Codex, … as subagents |
| Inbound | Suzent is the **agent** | `suzent acp` | Zed, enoxian, any ACP client drives *your* geist |

The outbound client is covered below; the numbered sections describe the
inbound bridge. See [a2a.md](./a2a.md) for A2A, which reaches
agents over the network; ACP is local and process-scoped — the client spawns the
agent and speaks JSON-RPC on its stdin/stdout.

## Calling an external ACP agent from Suzent

Use the existing agent tools in this order:

1. `agent_list(status="acp")` lists registered ACP configurations, including
   built-ins, with `acp_agent_id`, name, description, and `available`. This is a
   local installation check; it does not start a process, test authentication,
   or guarantee that the ACP handshake will succeed. Missing installations are
   managed in **Settings → ACP Agents**.
2. `agent(description="...", runtime="acp", acp_agent_id="<listed ID>")`
   starts a task. The default is background execution; completion wakes the
   parent. Use `run_in_background=False` to await the result. Supply `cwd` to
   select a workspace. ACP uses the external agent's tools and model: omit
   native profiles and tool lists; `model_override` is rejected. A parent with
   denied tools cannot delegate to ACP because those restrictions cannot be
   enforced on the external agent's tools.
3. `agent_send(agent_id="<returned task ID>", message="...")` continues the
   same task. For an existing accessible chat, obtain its `agent_id` from
   `agent_list(status="recent")`. Use `wait=True` for a direct reply.

| Identifier | Meaning | Used by |
|---|---|---|
| `acp_agent_id` | Registry configuration, such as `codex` | `agent` with `runtime="acp"` |
| `acp_session_id` | External ACP protocol session | Optional explicit resume through `agent` |
| `agent_id` / returned task ID | Suzent conversation or sub-agent task | `agent_send`, rather than either ACP identifier |

The inbox dispatcher routes messages for ACP chats to the ACP runtime. The
manager starts or resumes the subprocess and the client sends `session/prompt`
over stdio. Ordinary follow-ups should use `agent_send` so they retain the
Suzent task's conversation and routing.

## Outbound authentication and streaming

The outbound client implements ACP v1. Probing an agent returns its advertised
authentication methods and checks session creation. The settings login action
rechecks the handshake and calls `authenticate` only for a selected advertised
`agent` method (also the default when `type` is absent). Successful login keeps
the connection for the next session, including when credentials are scoped to
that connection; unused login connections close on backend shutdown. Login
has a five-minute deadline. Credentials remain owned by the external agent.

When a native terminal is available, the client advertises `auth.terminal`.
Terminal methods append their advertised arguments to the configured agent
command and overlay the advertised environment; their IDs never go through
`authenticate`. Agents without a supported advertised method can use their
registry `login_command`. Windows opens a console, macOS opens Terminal, and
Linux uses an installed graphical terminal. Completion triggers a fresh
connection and session check; exit code zero alone is not authentication success.
The built-in Claude bridge additionally checks `claude auth status` because its
ACP session can start without valid provider credentials. Probes do not send a
model prompt.

Local-only login endpoints start, inspect and cancel per-agent jobs. Repeated
starts share the active job, with at most four concurrent logins. Cancellation,
timeout and backend shutdown clean up the login process tree. A terminal worker
watches the backend lifetime and reports only process identity and exit status.
Private temporary launch configuration is removed as soon as the worker reads
it; terminal output and credentials are not returned through the settings API.

Authentication-required errors retain their JSON-RPC code and data. A failed
`session/load` with code `-32000` does not fall back to a new session. A prompt
authentication failure closes the live connection but preserves the saved
session ID and asks the user to sign in and retry. Suzent does not automatically
replay a task after login.

Streaming waits on updates and prompt completion directly, draining queued
updates before finishing. Frames up to 8 MiB are accepted. Each session buffers
at most 4,096 updates; overflow ends the connection with an explicit error
instead of blocking the shared RPC reader or silently dropping updates. A
later attempt reconnects. Tool updates retain their original order and fields.

See the official [authentication](https://agentclientprotocol.com/protocol/v1/authentication)
and [prompt turn](https://agentclientprotocol.com/protocol/v1/prompt-turn) contracts.

## 1. What the client gets

```sh
suzent acp
```

That command is not meant to be typed. An ACP client spawns it, keeps the pipe,
and passes its workspace as the session `cwd`:

```
client -> agent:  initialize
client -> agent:  session/new       (cwd = the client's workspace)
client -> agent:  session/prompt
agent  -> client: session/update    (message chunks, thoughts, tool calls)
client -> agent:  session/cancel
```

Implemented methods: `initialize`, `authenticate`, `session/new`,
`session/load`, `session/prompt`, `session/cancel`. Advertised capabilities:
`loadSession: true`, text prompts with embedded context. Images and audio are
declined at the handshake rather than silently dropped.

`session/new` only hands out an id. The session's chat is created under that id
by its first `session/prompt`, because clients open a session as soon as their
agent panel shows, and a session that is never prompted should not leave an
empty chat in the sidebar. It is filed in the Inbound project (slug `social`)
with a `chat_source` in its config: a prompt relayed from a room (an origin
with an author and `via`) makes it a `circle` chat titled after the room, and
anything else an `editor` chat titled after the workspace folder and grouped
under the client's `clientInfo.name`.

### Relayed prompts

A client that relays someone else's words, such as a shared room, can keep its
background out of the transcript. Text blocks whose `annotations.audience`
leaves out `"user"` go to the model only: they ride ahead of the request in a
hidden runtime block, outside the reminder budget, and the transcript row shows
the remaining blocks. The row keeps the hidden text in its metadata so the
desktop can show it folded under the message. A prompt made only of such blocks
is shown whole, since an empty row would hide a turn that ran.

The client can name the person behind the words in the prompt's `_meta`, under
its own namespace. Suzent reads `com.enoxian/origin`:

```json
"_meta": {"com.enoxian/origin": {"author": "butter", "via": "suzent-vid"}}
```

The transcript then reads "Sent by butter via enoxian · suzent-vid" instead of
naming only the client. Names that are not short printable strings are ignored.
The origin may also carry `circle_id`, which keeps a renamed room in the same
sidebar group, and `agent` and `channel`, which title the chat
`<agent> @ <channel>` (for example `suzent @ ops`) under the room's group.
Without them the chat is titled with the room's name.

### Inbound authentication

`suzent acp` requires pairing by default. Initialization needs no running backend:
it advertises an agent method (`suzent-pair`) and, only when
`clientCapabilities.auth.terminal` is true, a terminal method (`suzent-terminal`).
The terminal method appends `--login --client-name <clientInfo.name>` to the
configured invocation. Exit zero means approval and credential persistence
succeeded; the editor reconnects afterward. Terminal method IDs are rejected by
`authenticate`. The agent method runs the same approval flow over `authenticate`
and reloads credentials before success. This also supports clients using the
Registry validator's older capability fields.

Both flows open `{base_url}/acp/approve/{request_id}` in the default browser, so
the page always reaches the backend instance holding the pending request. The
launcher discards the opener's stdout, which carries JSON-RPC under `suzent acp`.
Without a desktop session (no `DISPLAY`/`WAYLAND_DISPLAY` on Linux, or a failed
launch) the URL and comparison code go to stderr instead. The page is
self-contained HTML served by the backend: client name, code, scope, an
expiry countdown, an "I started this sign-in" checkbox and Approve/Deny
buttons. The checkbox does not ask the operator to find the code in the editor:
some clients (Enoxian) discard agent stderr, so the code is only a cross-check. `GET`
never decides. The form `POST`s back with a per-request one-time token, issued
by `ACPPairingStore.approval()` and rotated once the request is decided; the
token is omitted from `/acp/auth/status` listings. Approval also requires the
checkbox field. The page sends a nonce-only CSP with `frame-ancestors 'none'`,
`X-Frame-Options: DENY` and `Referrer-Policy: same-origin` (under
`no-referrer` browsers send `Origin: null` on the form post). The bearer secret
never leaves the `suzent acp` process. Settings → External Agents → Editor
connections still lists pending requests and revokes grants.

The local-only `/acp/auth/*` and `/acp/approve/*` endpoints handle pending
requests, approval, collection, verification and revocation. Remote requests are
refused even with a host token; Host and Origin checks protect the browser
approval surfaces. Requests expire in five minutes. The CLI generates a random
credential before requesting approval; the backend stores only its SHA-256 hash.
Uncollected approvals expire too. Grants live in `acp_grants.json` in the user
config directory, shared by every local backend; each store re-reads the file
when its mtime or size changes, so grants and revocations made by another
instance take effect. Client credentials for loopback backends are keyed by
client name alone (remote backends by URL and client name), so a changed local
port keeps the pairing; credentials saved under the old port-specific key are
still read. They are protected with Windows DPAPI or an owner-only file on
POSIX. Mobile/mesh tokens are not accepted.

Each session stores the approving grant ID in `_acp_server.grant_id`. New/load,
prompt and permission continuation verify the grant; load checks ownership before
replaying history. A running turn also checks authorization once per second and
requests backend cancellation on revocation, including while the stream is silent.
This cannot undo already completed tool operations. Login after revocation creates
a different grant and cannot resume the old grant's sessions. Local processes and
`--no-require-auth` remain within Suzent's trusted-local boundary; pairing is not an
OS sandbox or a restriction on shared memory or the agent's other tools.

### Registry distribution: `suzent-acp`

The [ACP Registry](https://github.com/agentclientprotocol/registry) installs
agents with `npx`, `uvx` or a portable binary on a clean machine, which the
desktop build is not. `packages/suzent-acp` is the `uvx` package it uses: a
stdlib-only launcher, independently versioned, with no bridge of its own.

The bridge speaks the backend's private loopback API (`/chat` streaming,
`/acp/auth/*`), so it must ship with the backend it talks to. The launcher finds
the installed CLI and replaces itself with `suzent acp <args>` (a child process
on Windows), checking, in the desktop app's order, `SUZENT_DIR`, the installer's
`<data dir>/install-dir.txt`, `~/suzent` (each as `.venv/bin/suzent`), then
`suzent` on `PATH`. Editors often start agents with a minimal `PATH`, hence the
workspace lookup first. Terminal-auth arguments reach `suzent acp` unchanged.

Without an installation it answers `initialize` with the same `authMethods` as
`suzent acp` (a test keeps the two identical), so the Registry's auth check and
an editor's sign-in screen see a well-formed agent, and returns an install
message for every session or authentication request.

Releasing: bump `version` in `packages/suzent-acp/pyproject.toml`; on merge,
`publish-suzent-acp.yml` publishes it to PyPI through trusted publishing (the
`pypi` environment) and the Registry picks it up within an hour. Only a change
to the launcher itself needs a new version. `packages/suzent-acp/registry/suzent/`
holds the `agent.json` and `icon.svg` submitted to the Registry.

## 2. It is a translator, not a second agent

`suzent acp` runs no model. Every turn is posted to the **already-running
backend** over the loopback API and its AG-UI event stream is translated back
into ACP:

| Suzent stream event | ACP session update |
|---|---|
| `TEXT_MESSAGE_CONTENT` | `agent_message_chunk` |
| `THINKING_TEXT_MESSAGE_CONTENT` | `agent_thought_chunk` |
| `TOOL_CALL_START` / `_ARGS` / `_END` | `tool_call`, then `tool_call_update` with `rawInput` |
| `TOOL_CALL_RESULT` | `tool_call_update` (`completed`) |
| `RUN_ERROR` | JSON-RPC error on the prompt turn |

That indirection is the point. One process owns the database, so an ACP session
is a **real chat**: it appears in the desktop UI, uses the same memory, skills,
model config, and permission rules, and survives a restart. `suzent serve` (or
`suzent start`) must be running; without it the first session fails with a
connect error rather than quietly starting a second agent stack.

An ACP session id **is** a chat id. `session/load` therefore resumes a real
conversation — and refuses any chat this surface did not create, so a client
cannot address one of your local conversations by guessing an id.

## 3. Where the files are

`session/new` binds the client's `cwd` to the session as a custom volume mounted
at `/mnt/workspace`, and pins the agent's working directory to the path the
active execution mode can actually use:

| Mode | Mount | Agent cwd |
|---|---|---|
| Sandbox | `<client cwd>:/mnt/workspace` | `/mnt/workspace` |
| Host | same mapping, resolved on the host | the real client cwd |

The binding rides along with every prompt, the same way the desktop UI sends a
chat's config on every turn, so a `session/load` that arrives with a different
`cwd` rebinds immediately. The mount is also announced in the system prompt
(host path, mount point, and whether it is a Git repo), so the model knows where
it is working.

Because edits land on the real files through a bind mount, a client that tracks
workspace changes — enoxian's proposal engine, an editor's diff view — sees them
as ordinary file writes.

## 4. Tool permissions

ACP turns default to headless Auto mode. Suzent applies permission rules and
classifies calls that still need a decision. It denies calls flagged as high
risk, calls the classifier cannot assess, and calls that require a person to
approve them. The agent receives the denial and can continue the turn.

`--permission-mode full_access` is an explicit opt-in to Full Access and skips
classification. Older configurations that pass `--permission-mode default`
use Auto.

## 5. Flags

| Flag | Default | Purpose |
|---|---|---|
| `--server-url` | the running local backend | Bridge to a specific backend URL |
| `--permission-mode` | `auto` | `auto`, `default` (alias for `auto`), or `full_access` |
| `--log-level` | `WARNING` | Diagnostics level on **stderr** |

`stdout` carries protocol traffic only. Logging is forced to stderr before
anything can write, `-v` included.

## 6. Registering with a client

**enoxian** — Suzent is a built-in agent there, so enabling it downloads
nothing; it only points the `@suzent` handle at your installed CLI. Mentions
launch it once this device's reaction policy is `push`:

```sh
enox agent install suzent
```

**Any other client** — register `suzent acp` wherever it configures external
agent servers (command `suzent`, args `["acp"]`), and it will be spawned with
the workspace as the process cwd and the session `cwd`. Check the client's own
docs for where that configuration lives.
