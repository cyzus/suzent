---
sidebar_position: 10
title: Roadmap & known gaps
description: Planned work and known gaps, collected in one place so the architecture pages describe only what exists today.
---

# Roadmap & known gaps

The architecture and protocol pages describe Suzent as it works today. Planned
work and known gaps live here instead, so readers can tell the two apart. When
an item ships, move its description into the relevant page and delete it here.

## Desktop shell: Electron and standard installers

Moving from Tauri to Electron (see [Desktop shell](architecture/desktop-shell.md)):

- **Done:** Electron shell in `apps/desktop/` with the Tauri app's behaviour
  (backend start/attach, tray and live status, close prompt, notifications,
  global shortcuts, embedded web pages), one frontend bridge for both shells,
  CI smoke tests on all three platforms. Self-contained installers for
  Windows, macOS and Linux built with electron-builder around the bundled
  Python runtime (no git clone or uv sync on the user's machine), installed
  and started in CI. Self-update through electron-updater (GitHub, or the
  Cloudflare R2 update/download mirror at `https://dl.suzent.com/desktop`
  published by `scripts/sync_r2_release.py` via the `publish-r2` job),
  Microsoft Store MSIX packaging and publishing (`packaging/msix/`,
  `.github/workflows/msix.yml`), and an opt-in move for Git-checkout installs
  triggered by an `installer-migration.json` release asset. Electron icons
  (`apps/desktop/icons/`) and the canonical desktop version source
  (`apps/desktop/package.json`, referenced via `CANONICAL_VERSION_FILE` in
  `scripts/bump_version.py` and `scripts/release_plan.py`) have also moved off
  `src-tauri/`.
- **Next:** smaller installers (the runtime is about 1.2 GB unpacked, mostly
  pyarrow, lancedb, OpenCV and Playwright); then turning on the move for
  Git installs and, one or two releases later, removing `src-tauri/` and
  `apps/suzent-installer/`. Developer checkouts already run the Electron shell.

## ACP integration

The settings page supports protocol-driven authentication for outbound agents.
Inbound editor pairing already supports terminal and agent authentication.
Remaining outbound work:

- Capability-gated logout.
- Byte-budgeted streaming buffers and measured frontend render batching. The
  current event-count limit fails explicitly on overflow; it is not disk-backed
  replay or transparent recovery of an interrupted turn.

## Mobile apps

See [Native mobile clients](./architecture/mobile.md) for what exists today.

Planned, in order:

1. **Canvas in the conversation panel** — surfaces with `target: "canvas"` move from the
   reply into the Conversation info panel, with a pointer left in the chat. (Inline
   surfaces, tool approvals and attachments have shipped; see
   [Native mobile clients](./architecture/mobile.md#inline-surfaces).)
2. **Device capabilities** — user-confirmed camera capture and upload, audio capture;
   native permission and lifecycle adapters. (A single location fix has shipped; see
   [Native mobile clients](./architecture/mobile.md#location-requests).)
3. **Resilience** — durable event cursor/replay, idempotent send IDs in the backend, local
   outbox and transcript cache, endpoint migration, retry/backoff, device command
   deadlines and deduplication. Current sends are never retried automatically.
4. **System integration** — share extensions/intents, platform-specific background
   work, accessibility and device QA. APNs/FCM phone alerts have shipped.
5. **Vendor push for China-market Android** — HyperOS and similar ROMs freeze
   third-party apps and drop their FCM pushes (verified on a Xiaomi 14 Ultra:
   frozen about 15 s after leaving the screen). The forwarder would pick Xiaomi,
   Huawei, OPPO or vivo push by device, which needs registered apps on those
   platforms.

## Plugins

See [Plugins](./architecture/plugins.md) for what exists today: packages,
tools, slash commands and skills, managed from the CLI and the settings page,
with one plugin per chat app and changes applied without a restart.

Planned, in order:

1. **Chat apps as plugins** — `ctx.register_channel()` feeding
   `ChannelManager`, whose `driver_map` is fixed today, so new chat apps can
   ship outside this repository. The platform lists in `prompts.py`,
   `social_message_tool.py` and `agent_lifecycle_tools.py` would read from the
   same registry, and the built-in chat-app plugins (`plugins/telegram` and
   the others, packages-only today) would register their drivers that way.
2. **Lifecycle hooks** — `ctx.register_hook()` for session start and end,
   before and after each model call, and before and after each tool call (with
   the option to block a call). The goal-turn accounting in
   `tools/plan_hooks.py` and the skill catalog reminder in `skills/hooks.py`
   would move onto these hooks as built-in plugins.
3. **Import and sync** — restoring a data archive should mark plugin packages
   as needing a sync rather than installing them during the import.
4. **Providers as plugins** — model, image, video and speech providers.
5. **Declared capabilities** — a manifest list of what a plugin needs
   (network, shell, sending messages) that the user grants when installing it.

## Chat storage

See [Chat storage](./architecture/chat-storage.md) for what exists today: each
chat's JSONL log is authoritative and `chats.db` is rebuilt from the logs.

Not done yet:

- **Media and log compaction.** Nothing removes `.media/` files once no log
  refers to them, and a log never shrinks: compaction and rollbacks keep the
  replaced turns in earlier lines. A `suzent chats compact-log` would rewrite a
  log as one `chat.imported` snapshot plus the events after its retry
  checkpoint.
- **Ideas from pydantic-ai-harness `StepPersistence`** not yet taken: a
  tool-effect ledger (`tool.started` / `tool.finished`) so a restart can tell
  which tool calls may already have run, and marking saved history as complete
  or interrupted so an interrupted history is repaired before it is replayed.
- **System chats.** Dream and sub-agent chats still keep no agent history.
  Logging it, with an explicit `run.reset` event where dream deliberately
  starts over, would let a sub-agent woken by `agent_send` keep its context.

## Memory

- **Full-text search for CJK memories.** Capture now writes memories in the
  user's language, but the `archival_memories` FTS index still uses LanceDB's
  English tokenizer with stemming and stop words, which treats a run of Chinese
  as one token. Chinese memories are found only through the vector side of
  hybrid search until the index uses an n-gram (or CJK-aware) tokenizer. The
  index is created only with the table, so existing stores need a one-time
  rebuild on startup.
- **Tombstones and `superseded.txt` replaced by history.** The daily logs live in
  `.state/devices/<computer>/logs/`, outside the vault history, so a fact the dream
  folds into a page is still hidden from search by a tombstone rather than removed
  in the same commit. Folding would need the logs (or a draining inbox of them) in
  the history first, plus a migration that applies the existing tombstones.
  Deleting a memory from the Memory page uses the same tombstones.
- **The user's own Suzent as the vault remote.** An always-on computer or NAS
  running Suzent keeps a bare copy of the vault history that the other
  computers push to and pull from over the relay, authenticated by device
  certificates, with no GitHub. Needs the unified identity.
- **Optional end-to-end encryption of a shared vault.** A GitHub remote can read
  the vault. Encrypting it means no web view or search on GitHub and merging
  only on the computers.
- **Agent-made commits in chats.** Chat turns are committed automatically at turn
  end. Giving the chat agent `vault_history` too can follow once the dream's own
  commits have proven useful.

## A2A

See [A2A](./protocols/a2a.md) for what exists today.

- **Push notifications** are unimplemented (`-32003`). Long-running delegation
  currently relies on streaming or polling `tasks/get`.
- **`input-required` is client-side only.** We *handle* a remote agent asking us
  a question; our own server does not yet emit that state, because a Suzent turn
  runs headless for remote callers and has no way to pause for input.
- **The Suzent peer channel is still a parallel implementation.** It should be
  rebuilt on this task engine, with attachments and grants as A2A extensions, so
  there is one lifecycle rather than two.
- **Agent Card signatures** (`AgentCardSignature`) are not produced or verified.

## Unified identity

One user-owned identity for all of a user's devices, shared with enoxian. See
[Identity](./architecture/identity.md) for what exists: the device key, the
user key and recovery phrase, attestation chains, the signed roster, joining
with a four-word code and six-digit confirmation via the relay pairing mailbox,
and phones joining the identity (see [Native mobile clients](./architecture/mobile.md)).

- [ ] A YubiKey that holds the user key also opens the recovery box: import
      the X25519 form of the same key into the OpenPGP decryption slot.
- [ ] Peer requests authenticated by a signed challenge instead of bearer tokens;
      `node_identity` becomes the device key fingerprint.
- [ ] The relay and the memory hub accept roster members instead of shared keys.
- [ ] Move `relay_identity.pem` into the OS keyring.

## Circles

Group chat over enoxian Circles, as the `circles` plugin. See
[Circles](./architecture/circles.md) for how it works today.

- [ ] Ship `enox` as a pinned npm package (`@suzent/enox-*`, sha256 in
      `plugin.yaml`) so turning Circles on installs it, like other plugin binaries.
- [ ] Mention an agent with `@` and show agent file changes as reviewable cards.
- [ ] Side channels, replies, attachments, and editing tasks and members from Suzent.
- [ ] Reach Circles from the phone apps through the paired computer.

## Device mesh security

See [Node security](./protocols/node-security.md) for how device identity and
auth work today, and its current recommendation.

### Hardening options

Ordered by strength / effort. Pick based on where the mesh is exposed.

#### Option A — IP / host pinning (cheap, brittle)
Record the device's address at approval; reject the token from other source IPs.
- **Pro:** trivial; stops a leaked token from being replayed off-network.
- **Con:** breaks the LAN↔Tailscale flexibility (address changes invalidate the
  binding); IPs can be spoofed on a hostile L2.
- **Verdict:** not recommended as the primary control.

#### Option B — TLS + fingerprint pinning (recommended for untrusted networks)
Serve `wss://`/`https://`; on pairing, record the peer's cert fingerprint and
pin it on every connection (the OpenClaw approach).
- **Pro:** stops sniffing and MITM without a full PKI; modest effort.
- **Con:** cert lifecycle (self-signed + pinned fingerprints); a TLS layer in
  front of the server.
- **Verdict:** the right next step **if** the mesh is exposed beyond a tailnet.

#### Option C — public-key device identity (strongest, most work)
Each device holds a keypair; pairing exchanges public keys; connections prove
possession via a signed challenge (mTLS-style). Tokens become bound to a device
key.
- **Pro:** real device identity; tokens can't be replayed by a non-holder;
  enables per-device trust decisions.
- **Con:** most implementation + key management; **largely duplicates what
  Tailscale already provides** at the network layer.
- **Verdict:** only worth it for a first-class, transport-agnostic identity story
  independent of any VPN.

### Open items

- [ ] Decide target exposure (tailnet-only vs untrusted networks) — drives B/C.
- [ ] If B: add `wss://` support + fingerprint capture at pairing + pin on
      connect; surface the fingerprint in the Devices tab for out-of-band verify.
- [ ] Consider splitting hardware `peer-invoke` / device actions (`speaker.speak`,
      `camera.snap`) into a dedicated `device` scope separate from `agent` (finer
      `read` and `chat` scopes already exist in `auth_boundary.py`).
- [ ] Token rotation / expiry for `full` (host) tokens.
- [ ] Unspoofable device identity (Option C): today `node_identity` is a
      plaintext label used only for matching — a signed-challenge/keypair would
      make it an authenticator, not just an identifier.
- [ ] `list_peers` recomputes each peer's outbound status via a live `whoami`
      round-trip on every poll (~4s); cache/debounce so an open Devices tab
      doesn't fan out N requests per tick (also a mild self-DoS surface).

## Email

The email plugin (`plugins/email/`) runs the himalaya CLI and supports
IMAP/SMTP with app passwords as well as desktop loopback OAuth2 + PKCE sign-in
and automatic token refresh for Google Workspace/Gmail and Microsoft
365/Outlook (`plugins/email/oauth.py`). Remaining work:

- Saving attachments to the workspace (`himalaya attachment download`).
- Email as a chat channel, gated on the sender's SPF/DKIM result so a forged
  From cannot command the agent.
- While himalaya runs, the password or token is in its environment, which
  another process of the same user can read on Linux. A pipe on an inherited
  file descriptor would narrow that.
