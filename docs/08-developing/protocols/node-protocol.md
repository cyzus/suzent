---
sidebar_position: 2
title: Node protocol
---

# Node protocol

This page is for contributors and people building their own node clients. For
pairing devices as a user, see [Devices & other agents](../../03-features/nodes.md).
For the identity model and threat model, see [Node security](./node-security.md).

## Architecture

```
┌───────────────────┐     WebSocket       ┌───────────────────┐
│  Companion Node   │◄──────────────────► │   Suzent Server   │
│  (Phone/Desktop)  │   JSON-RPC msgs     │   (NodeManager)   │
└───────────────────┘                     └──────┬────────────┘
                                                 │ REST API
                                          ┌──────▼────────────┐
                                          │  CLI / REST Agent │
                                          │ suzent nodes / API│
                                          └───────────────────┘
```

### Sandbox Python Example

```python
import os
import requests

base = os.environ["SUZENT_BASE_URL"]

# List nodes
nodes = requests.get(f"{base}/nodes", timeout=30).json().get("nodes", [])
if not nodes:
    raise RuntimeError("No nodes connected")

# Resolve by display name (recommended)
target_name = "MyPhone"
target = next((n for n in nodes if n.get("display_name") == target_name), nodes[0])
node_id = target["node_id"]

# Describe
detail = requests.get(f"{base}/nodes/{node_id}", timeout=30).json()

# Invoke
resp = requests.post(
    f"{base}/nodes/{node_id}/invoke",
    json={"command": "camera.snap", "params": {"format": "png"}},
    timeout=60,
)
resp.raise_for_status()
print(resp.json())
```

## WebSocket Protocol

Nodes connect to the server at `ws://<host>:<port>/ws/node` and follow a JSON-RPC-style message protocol.

### 1. Handshake

**Node → Server** (on connect):
```json
{
  "type": "connect",
  "display_name": "MyPhone",
  "platform": "ios",
  "capabilities": [
    {
      "name": "camera.snap",
      "description": "Take a photo with the device camera",
      "params_schema": {"format": "str", "quality": "float"}
    }
  ],
  "device_token": ""
}
```

`device_token` is a durable token from a prior operator approval; when valid it
connects silently, skipping the pending/approval step. A paired phone app presents its
client credential here instead: the user already approved that phone, so it needs no
second approval, it is listed under the name it was paired with, and revoking it ends the
connection at the next command.

A capability may add `"timeout": 90` (seconds, up to 300) when it takes longer than the
default 30, for example because the user answers on the device.

**Server → Node** (acknowledgment):
```json
{
  "type": "connected",
  "node_id": "a1b2c3d4-...",
  "device_token": ""
}
```

In `approve` mode, a node the server has not seen first receives a
`{"type": "pending", "pairing_code": "ABC123"}` message and waits; on approval
it gets the `connected` message above with a freshly-minted `device_token` to
persist. On rejection/timeout it receives `{"type": "error", "message": "..."}`.

### 2. Command Invocation

**Server → Node**:
```json
{
  "type": "invoke",
  "request_id": "uuid-...",
  "command": "camera.snap",
  "params": {"format": "png"}
}
```

**Node → Server**:
```json
{
  "type": "result",
  "request_id": "uuid-...",
  "success": true,
  "result": {"file": "/tmp/photo.png"}
}
```

### 3. Heartbeat

**Server → Node**: `{"type": "ping"}`
**Node → Server**: `{"type": "pong"}`

## Building a Node Client

To connect a device as a node, implement a WebSocket client that:

1. Connects to `ws://<suzent-host>:25314/ws/node`
2. Sends a `connect` message with capabilities
3. Waits for `connected` acknowledgment
4. Listens for `invoke` messages and responds with `result` messages

### Python Example

```python
import asyncio
import json
import websockets

async def run_node():
    uri = "ws://localhost:25314/ws/node"
    async with websockets.connect(uri) as ws:
        # Handshake
        await ws.send(json.dumps({
            "type": "connect",
            "display_name": "MyDevice",
            "platform": "python",
            "capabilities": [
                {"name": "echo", "description": "Echo back a message"},
            ]
        }))

        resp = json.loads(await ws.recv())
        print(f"Connected as {resp['node_id']}")

        # Message loop
        async for message in ws:
            data = json.loads(message)
            if data["type"] == "invoke":
                # Handle the command
                result = {"echo": data["params"].get("text", "")}
                await ws.send(json.dumps({
                    "type": "result",
                    "request_id": data["request_id"],
                    "success": True,
                    "result": result,
                }))
            elif data["type"] == "ping":
                await ws.send(json.dumps({"type": "pong"}))

asyncio.run(run_node())
```

## Peer control between the user's computers

For two computers that each run a full Suzent server, "drive the other's agent"
is a **peer grant** over HTTP: a token the driven computer issues, which the
driving computer keeps in `peer_store` and presents on every call. The two
computers of one identity get these tokens from the roster, with no separate
pairing (`suzent.identity.peer_access`, see
[Identity](../architecture/identity.md#access-between-computers)):

- After a roster swap, each computer signs a request with its device key and
  `POST`s it to the other's `/identity/access`. The answer is the token, sealed
  to that request. A computer the roster does not list gets nothing.
- The token's scope follows the asking computer's roster preset: `full` →
  `full`, `chat` → `chat`, `read` → `read` (`SCOPES` in
  `suzent.identity.peer_access`; see
  [Auth boundary](#auth-boundary-scoped-tokens)).
- Roster changes apply at once: a removed computer's token is revoked, a new
  preset rescopes it, and the peer record of a computer that left is dropped.
- Calls try the peer's LAN or Tailscale address first and fall back to its
  end-to-end encrypted `peers` relay channel (`suzent.relay.peer_client`).

Tokens and peers made for the roster carry `node_identity =
"identity:<device key>"`. Older grants made by the retired control-request
pairing keep working until the user removes them under **Other connections**;
a computer that later joins the identity takes over its old peer record and
drops the reverse grant.

## Peer agents (Suzent channel)

Triggering another linked device's agent goes through the **Suzent channel**
(`POST /channels/suzent/inbound`), not a node capability. A peer you control
sends the prompt; the target runs *its own* agent (its files, memory, tools) for
your session and streams the reply back.

```bash
# From computer A, drive computer B's agent (both in the same identity):
suzent nodes trigger "Device B" "summarize ~/notes"

# Attach one or more files from device A for device B's agent:
suzent nodes trigger "Device B" "summarize these" \
  --file ./notes.txt --file ./report.pdf
```

Peer attachments are pulled directly from the sending device over the same
LAN or Tailscale network. Each transfer uses a random artifact-specific token,
expires after five minutes, and is limited to two download attempts. No
permanent reverse control grant is required. A trigger accepts up to eight
files with a combined size of 50 MiB; the receiver rejects redirects, URLs that
do not belong to the authenticated peer, mismatched sizes, and oversized
streams. Downloaded files move into that peer chat's `/workspace/uploads`
directory and the temporary staging directory is removed after the turn.

### Durable Agent tool delivery

The Agent tool family uses the same peer grants and HTTP channel without
blocking on a streamed response. `agent_list` includes linked backends as
`peer:<peer_id>` entries. `agent_send` persists an outbound row first, then
posts it to `POST /channels/suzent/inbox`; the receiver returns `202` only after
its local inbox commit succeeds. Repeated delivery uses the original message ID
and is idempotent on the receiver.

`GET /channels/suzent/session` and `POST /channels/suzent/stop` are scoped to
the authenticated peer's dedicated session. They cannot accept a caller-supplied
chat ID. These routes use the existing `agent` grant scope; no host token or new
pairing mechanism is required.

On the **target**, the session behaves like any other channel conversation:

- **Persisted + resumable.** The session is a real chat keyed `suzent:<peer_id>`,
  created via the shared `ensure_channel_chat` helper (tagged `platform:"suzent"`,
  filed in the **Inbound** project, or in **Home** when the peer is another
computer of the same identity). It shows in the chat list and **remembers
  prior turns** — re-triggering the same peer continues the same conversation
  (a fresh session only if the caller passes a new `chat_id`).
- **Live.** The turn is teed onto the target's event bus, so its UI surfaces the
  session and streams the reply in real time (and a failed turn emits a
  `RUN_ERROR`, not a silent stop).
- **Attributed.** A hidden `<system-reminder>` tells the target's agent which
  peer device triggered it (out-of-band — not part of the visible message).
- **Headless + auto-approve** — a remote peer can't answer interactive
  approvals, so a control grant runs the agent unattended.

Identity is taken from the **authenticated token**, never a body field: an
inbound call with no valid token (and no explicit `chat_id`) is rejected with
401 and creates no chat.

> `agent.run` (the old node capability) was removed — node capabilities are now
> only device hardware (`speaker.speak`, `camera.snap`). Agent-to-agent runs use
> the channel, which streams and reuses the `/chat` machinery.

## Making the server reachable

The desktop app binds the server to **localhost only** by default
(`SUZENT_HOST=127.0.0.1`), so peer devices can't reach it out of the box. To
use cross-device nodes, enable **Settings → Devices → "Reachable by other
devices"** (config `node_lan_bind`, default `false`) and **restart** the app —
the server then binds `0.0.0.0` on the stable mesh port `25314` and is reachable
on its LAN/Tailscale address. Desktop startup remains dynamically assigned when
device reachability is disabled.

### Auth boundary (scoped tokens)

Exposing the server does **not** open the API to the network. A middleware
enforces a loopback-trusted, **scope-gated** model:

- **Loopback (the local app) is trusted** — full access, no token.
- **Remote callers** present a token (`Authorization: Bearer <token>` or
  `X-Suzent-Token`); what they can reach depends on the token's **scope**:

  | Scope | Issued by | Remote access |
  |-------|-----------|---------------|
  | `node` | WS pairing (operator approval) | WS handshake only — **no HTTP routes** |
  | `read` | roster preset `read` | `/nodes` (read-only capability list), `/channels/suzent/whoami` |
  | `chat` | roster preset `chat` | all `agent` routes except `/nodes/peer-invoke` |
  | `agent` | a control grant | `/chat`, `/chat/stop`, `/nodes`, `/nodes/peer-invoke`, `/nodes/peer-files/*`, `/channels/suzent/inbound`, `/channels/suzent/inbox`, `/channels/suzent/session`, `/channels/suzent/stop`, `/channels/suzent/whoami`, `/a2a/v1` |
  | `full` | roster preset `full` or an explicit **host token** | the entire API (operate the device remotely) |

  A valid token outside its scope gets **403**; no/invalid token gets **401**.

- Exempt paths self-authenticate or serve public/bootstrap surfaces (`src/suzent/auth_boundary.py`):
  - **WebSocket:** `/ws/node` (authenticates in the `connect` handshake).
  - **HTTP prefixes:** `/channels/suzent/grant-changed`, `/nodes/peer-files/` (artifact-specific bearer or durable grant), `/.well-known/agent-card.json`, `/hooks/` (unguessable webhook token), `/pair/` (rate-limited sealed pairing mailbox slots).
  - **Exact HTTP paths:** `/mobile/capabilities`, `/mobile/pairing/claim`, `/mobile/pairing/preview`, `/mobile/pairing/collect`, `/node`, `/identity/device`, `/identity/roster`, `/identity/roster/v2`, `/identity/keys`, `/identity/access`.

> Identity model and threat model live in [Node security](./node-security.md) and [Identity](../architecture/identity.md).

So a granted peer can drive your agent and **nothing else** — it can't read your
config or files. To use a device fully from afar, mint a **host token**
(Settings → Devices → *Remote host access → Create host token*); it carries
`full` scope, is shown once, and is revocable like any device. This is the
deliberate, stronger credential — distinct from the scoped grant tokens.

`node_lan_bind` is therefore safe on a trusted LAN/tailnet. The bind host is
fixed once the server is listening, hence the restart.

## Authentication

Every new device must be **approved by an operator** before it can connect. A
device that has been approved once receives a **durable per-device token** and
reconnects silently thereafter. A new device is parked as **pending** until the
operator approves it (from the desktop app or the CLI); on approval the server
mints the durable token the node persists and reuses. Revoke a device to force
re-pairing.

This one model works for both the desktop app (approve with a click) and
headless/CLI nodes (approve with `suzent nodes approve <code>`), so there is no
shared secret to distribute or leak.

> ⚠️ **Plaintext transport.** `ws://` traffic is unencrypted — the durable token
> only protects you on a trusted network or over `wss://`/a tunnel. Driving a
> peer's agent is effectively authenticated remote code execution, so never
> expose the server (or a token) on an untrusted network.

### Pairing (approval + durable tokens)

```bash
# Companion device connects and prints a pairing code, then waits:
suzent nodes host --name "My Laptop"

# On the server, approve it (mints a durable per-device token):
suzent nodes pending                # list codes awaiting approval
suzent nodes approve <pairing_code>

# Manage durable devices:
suzent nodes devices                # list approved devices
suzent nodes revoke <device_id>     # revoke; device must re-pair
```

The node persists its minted token under the user config dir
(`node_host_devices.json`, keyed by gateway URL) and presents it on reconnect,
so approval is a one-time step. The server stores the durable tokens in
`node_devices.json`.

### REST / Devices tab

The same actions are available via REST (`GET /nodes/pending`,
`POST /nodes/pending/{code}/approve|deny`, `GET /nodes/devices`,
`POST /nodes/devices/{device_id}/revoke`, and `GET|POST /nodes/config`) and via
**Settings → Devices**, a single unified list (connected nodes, peers you drive
with a direction dropdown, devices that can drive you) plus pending approvals.

## Configuration

Node system settings in Suzent configuration:

| Field | Default | Description |
|-------|---------|-------------|
| `nodes_enabled` | `true` | Enable/disable node WebSocket connections |
| `node_discovery_enabled` | `true` | Advertise over mDNS and allow LAN/Tailscale discovery |
| `node_lan_bind` | `false` | Bind `0.0.0.0` so peers can reach the server (needs restart) |

Modify via CLI:
```bash
suzent config get nodes_enabled
suzent config set nodes_enabled true
```

## Pydantic Models

All protocol messages and API schemas are defined as Pydantic models in `src/suzent/nodes/models.py`:

- **Protocol**: `ConnectMessage`, `ConnectedResponse`, `InvokeMessage`, `ResultMessage`, `PingMessage`, `PongMessage`, `EventMessage`, `ErrorResponse`
- **API**: `NodeInfo`, `NodeListResponse`, `InvokeRequest`, `InvokeResponse`, `CapabilitySchema`

## Troubleshooting

### Node disconnects immediately
Check that the `connect` message has valid JSON with required `display_name` field. Review server logs for handshake errors.

### Command timeout
Default timeout is 30 seconds. Ensure the node client sends a `result` message with the matching `request_id` promptly.
