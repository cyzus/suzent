---
sidebar_position: 3
---

# Node Mesh — Security & Identity

Reference for how device identity and auth work today, and the threat model. See [Devices & other agents](../../03-features/nodes.md) for the user-facing guide and [Node protocol](./node-protocol.md) for the wire protocol.

## 1. How devices are identified and authorized today

Suzent combines **cryptographic device identity** (for devices joined to the
user's unified identity; see [Identity](../architecture/identity.md)) with
**scoped, revocable bearer tokens** at the HTTP/WebSocket auth boundary:

| Concern | Mechanism | Notes |
|---------|-----------|-------|
| **Device identity (unified identity)** | Per-device Ed25519 keypair + signed ML-DSA-65 v2 rosters (`suzent.identity`) | Proved via signed nonce challenges (`/identity/device?nonce=`) and signed `/identity/access` & `/identity/keys` requests with hybrid X25519 + ML-KEM-768 encryption. Phones also join with an Ed25519 device key (`suzent-phone-key-v1`). |
| **Transport encryption** | Local mobile TLS (`mobile_tls` device CA + pinned fingerprint), `suzent-e2e/2` (P-256 + ML-KEM-768) over the relay, or Tailscale | Protects mobile, relay, and peer-relay channels even across untrusted networks. Direct LAN HTTP/WS mesh calls remain plaintext unless run over Tailscale/TLS. |
| **HTTP / WS session auth** | Scoped per-device bearer token (`secrets.token_urlsafe(32)`) | Issued automatically via signed `/identity/access` for roster computers (and kept in sync with roster presets/revocations), or via operator approval for legacy mesh grants and standalone nodes. Remote HTTP requests still authenticate with this bearer token rather than per-request signatures. |
| **Identity (display / matching)** | `display_name` ("Jessair") and `node_identity` | For roster devices, `node_identity` is `"identity:<device key>"`. For legacy non-identity mesh grants, `node_identity` is a non-secret UUID label for matching/dedup across networks (auth still rides on the token). |
| **Reachability** | `base_url` (`ip:port`) in `peer_store` + optional `peers` relay channel | How to reach a peer; independent of auth. |
| **Locality** | client IP, loopback check only | Loopback (`127.0.0.1`/`::1`/in-process) = trusted local app; not used to pin remote tokens. |

Stores:
- **`device_store` (`node_devices.json`)** — tokens *we issued* to others
  (devices/peers that can drive us). Record:
  `{ device_id, display_name, platform, scope, status, token_hint, callback_url,
  node_identity, approved_at, trigger_count?, last_triggered_at? }`.
  `status` is `active`|`paused` (a paused grant keeps the token but is denied
  at the auth boundary); `callback_url`/`node_identity` identify the holder for
  revocation and cross-network matching.
- **`peer_store` (`node_peers.json`)** — peers *we can drive*. Record:
  `{ name, base_url, token, mode, reverse_device_id? }`. `base_url` is just the
  address to reach them; `token` is the bearer credential they issued us.

Auth boundary (`src/suzent/auth_boundary.py`):
- Loopback (`127.0.0.1`/`::1`/in-process) → full trust, no token.
- Remote → must present a valid bearer token; **scope** decides which routes:
  - `node` — WS handshake only, no HTTP routes
  - `read` — `/nodes` (read-only capability list), `/channels/suzent/whoami`
  - `chat` — all `agent` routes except `/nodes/peer-invoke`
  - `agent` — `/chat`, `/chat/stop`, `/nodes` (read-only capability list),
    `/nodes/peer-invoke`, `/nodes/peer-files/*`, `/channels/suzent/inbound`,
    `/channels/suzent/inbox`, `/channels/suzent/session`,
    `/channels/suzent/stop`, `/channels/suzent/whoami`, `/a2a/v1`
  - `full` — entire API (roster preset `full` or explicit host token)
- A `paused` grant resolves to no scope (treated as invalid → denied) without
  destroying the token.
- Client IP is read **only** for the loopback decision; tokens are **not**
  IP-bound.
- Exempt paths (self-authenticating or public bootstrap surfaces):
  - **WebSocket:** `/ws/node`
  - **HTTP prefixes:** `/channels/suzent/grant-changed`, `/nodes/peer-files/`,
    `/.well-known/agent-card.json`, `/hooks/`, `/pair/`
  - **Exact HTTP paths:** `/mobile/capabilities`, `/mobile/pairing/claim`,
    `/mobile/pairing/preview`, `/mobile/pairing/collect`, `/node`,
    `/identity/device`, `/identity/roster`, `/identity/roster/v2`,
    `/identity/keys`, `/identity/access`

Pairing is **approve-only**: the legacy `open` (no auth) and `token` (shared
secret) connect modes were removed — every new device must either belong to the
signed identity roster or be operator-approved, which mints a durable per-device
token. Rejected unauthenticated inbound triggers are logged (in-memory ring) for
the operator to review.

## 2. Trade-offs / threat model

- **Bearer tokens still govern remote HTTP requests.** While unified-identity
  devices prove possession of their Ed25519 keys when exchanging rosters,
  syncing API keys, and obtaining tokens from `/identity/access` (sealed with
  hybrid X25519 + ML-KEM-768), individual HTTP calls to the peer API still
  present a bearer token rather than per-request signatures. A leaked bearer
  token can be replayed until revoked (and legacy non-identity mesh grants have
  no device keypair at all).
- **Direct LAN mesh transport is plaintext.** Direct `ws://` / `http://` mesh
  calls expose bearer tokens to sniffing or MITM on an untrusted LAN. By
  contrast, local mobile pairing uses the dedicated `mobile_tls` HTTPS listener
  with a pinned CA fingerprint, and relay traffic uses `suzent-e2e/2`
  (P-256 + ML-KEM-768) end-to-end encryption.
- **Mitigation in practice — Tailscale or relay E2E.** On a tailnet, Tailscale
  provides node-key authentication and encryption at the network layer; off-LAN
  peers fall back to the `suzent-e2e/2` encrypted `peers` relay channel.
- **Bearer tokens are revocable and scoped** (`node`/`read`/`chat`/`agent`/`full`),
  and roster membership changes immediately rescope or revoke tokens for
  identity-backed computers.

## 3. Current recommendation

- **For unified-identity computers and phones:** prefer joining devices to the
  unified identity, using Tailscale for direct LAN/mesh reachability, the
  built-in `mobile_tls` listener for local phone pairing, and the `suzent-e2e/2`
  relay channels when off-network.
- **For legacy mesh grants on an untrusted LAN / the internet:** do **not**
  expose direct plaintext HTTP/WS (`node_lan_bind`) on an untrusted network;
  keep it on a tailnet or behind TLS.

Hardening options and open items (such as replacing per-request bearer tokens
with signed challenges) are tracked in the [Roadmap](../roadmap.md#device-mesh-security).
