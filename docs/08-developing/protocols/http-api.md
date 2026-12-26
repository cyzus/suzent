---
sidebar_position: 1
title: HTTP API and internals
---

# HTTP API and internals

Everything the desktop app does goes through the local HTTP API, on the same
port as the app (`25314` unless you set `SUZENT_PORT`). This page collects the
routes and architecture notes that used to be spread across the user guides.

## Calling Suzent from Inside the Sandbox

`SUZENT_BASE_URL` is injected automatically so sandboxed code can reach the running host server. This lets agent-written scripts do everything the `suzent` CLI can do, without the CLI being installed.

| Variable | Example value |
|----------|---------------|
| `SUZENT_BASE_URL` | `http://host.docker.internal:25314` |

**CLI → API mapping:**

| CLI command | HTTP equivalent |
|-------------|----------------|
| `suzent cron list` | `GET  $SUZENT_BASE_URL/cron/jobs` |
| `suzent cron add ...` | `POST $SUZENT_BASE_URL/cron/jobs` |
| `suzent cron trigger {id}` | `POST $SUZENT_BASE_URL/cron/jobs/{id}/trigger` |
| `suzent cron remove {id}` | `DELETE $SUZENT_BASE_URL/cron/jobs/{id}` |
| `suzent nodes list` | `GET  $SUZENT_BASE_URL/nodes` |
| `suzent nodes describe {node_id_or_name}` | `GET  $SUZENT_BASE_URL/nodes/{node_id_or_name}` |
| `suzent nodes invoke {node_id_or_name} ...` | `POST $SUZENT_BASE_URL/nodes/{node_id_or_name}/invoke` |
| `suzent agent chat "msg"` | `POST $SUZENT_BASE_URL/chat` (streaming) |
| List chats | `GET  $SUZENT_BASE_URL/chats` |
| Memory search | `GET  $SUZENT_BASE_URL/memory/archival?query=...` |

Example — scheduling a cron job from sandboxed Python:

```python
import os, requests

base = os.environ["SUZENT_BASE_URL"]

requests.post(f"{base}/cron/jobs", json={
    "name": "daily-report",
    "cron_expr": "0 9 * * *",
    "prompt": "Summarize today's activity",
    "delivery_mode": "announce",
})
```


## Memory

Everything the Memory panel does is available over HTTP, on the same port as the app
(`25314` unless you set `SUZENT_PORT`), so you can script it or wire it into your own tools.

| Endpoint | Method | What it does |
|---|---|---|
| `/memory/core` | GET | Read the core blocks (`persona`, `user`, `facts`, `context`) |
| `/memory/core` | PUT | Overwrite one core block |
| `/memory/file` | GET | Read `MEMORY.md` |
| `/memory/daily` | GET | List the dates that have a daily log |
| `/memory/daily/{date}` | GET | Read one day's log |
| `/memory/archival` | GET | Search remembered facts |
| `/memory/archival/{id}` | DELETE | Forget one fact (records a tombstone) |
| `/memory/archival/{id}/origin` | GET | The daily-log section a fact came from: `{date, time, chat_id, title}`, or 404 |
| `/memory/recent?days=7` | GET | What changed lately: facts added per kind, revised facts, repeated confirmations |
| `/memory/stats` | GET | Counts and index size |
| `/memory/project-contexts` | GET | List per-project context files |
| `/memory/project-contexts/{id}` | PUT | Update a project's context |
| `/memory/reindex` | POST | Rebuild the search index from Markdown |
| `/memory/dream/status` | GET | Consolidation progress and pending work |
| `/memory/consolidate` | POST | Run consolidation now |
| `/memory/lint` | POST | Run the notebook audit now |
| `/memory/notebook` | GET | Current vault folder path, detected sync provider, and migration/status metadata |
| `/memory/notebook/inspect` | POST | Classify a candidate vault folder (`empty`, `suzent`, `obsidian`, `other`) before switching |
| `/memory/notebook/location` | POST | Move/merge the memory vault to a new folder, update `local.yaml`, and reindex |
| `/memory/notebook/open` | POST | Open the active vault folder in the host file manager |
| `/memory/notebook/files` | GET | The vault's visible files (hidden folders such as `.state` left out), with conflict-copy and online-only flags |
| `/memory/notebook/page?path=` | GET | One vault file: its text, each link it writes mapped to the file it opens, and the pages linking to it |
| `/memory/notebook/search?q=` | GET | Vault files whose name, then whose text, holds the query |
| `/memory/notebook/history?path=` | GET | Commits that changed one file, newest first, with lines added and removed |
| `/memory/notebook/change?path=&rev=` | GET | One commit's diff for one file |
| `/memory/notebook/restore` | POST | `{path, rev}`: put a file back as it was at a commit, committed as the user's own change |
| `/memory/notebook/remote` | GET | Git remote sync status: `connected`, `url`, `lastSyncAt`, `lastError`, `ahead`, `behind`, `blocked` (keys found), `conflictCopies`, `tooLarge` |
| `/memory/notebook/remote` | POST | `{url}`: use a Git address as the shared remote and sync for the first time |
| `/memory/notebook/remote/github` | POST | `{name?}`: create (or reuse) the private `suzent-vault` repository with the stored GitHub sign-in and connect to it |
| `/memory/notebook/remote/sync` | POST | `{pushSecrets?}`: sync now; `pushSecrets` uploads despite keys found |
| `/memory/notebook/remote/disconnect` | POST | Stop sharing; the vault and its history stay on this computer |

Editing a core block through `PUT /memory/core` writes its file as-is; `MEMORY.md` is
a curated map, not a fact store — see
[Memory Architecture](../architecture/memory-architecture.md#memorymd-is-a-map).


## Automation

### Scheduled tasks

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/cron/jobs` | List all jobs |
| POST | `/cron/jobs` | Create a job |
| PUT | `/cron/jobs/{job_id}` | Update a job |
| DELETE | `/cron/jobs/{job_id}` | Delete a job |
| POST | `/cron/jobs/{job_id}/trigger` | Trigger immediate run |
| POST | `/cron/presets/install` | Install built-in scheduled task presets |
| GET | `/cron/jobs/{job_id}/runs` | List run history for one scheduled task |
| GET | `/cron/status` | Scheduler health and job counts |
| GET | `/cron/notifications` | Drain pending announce notifications |
| POST | `/cron/jobs/{job_id}/webhook/regenerate` | Mint a new URL for a webhook task (`{"webhook_path": "/hooks/<token>"}`) |
| POST | `/hooks/{token}` | Fire a webhook task with the request body as its input |

### Mailbox

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/mailbox/items` | List mailbox items with category/status filters |
| GET / DELETE | `/mailbox/items/{item_id}` | Read or delete one mailbox item |
| POST | `/mailbox/items/{item_id}/route` | Route or override routing for a mailbox item |
| GET / POST | `/mailbox/unread` | Read unread counts or mark items unread |
| POST | `/mailbox/read` | Mark one or more items (or all items) read |
| GET | `/mailbox/rules` | List learned/configured routing rules |
| PUT / DELETE | `/mailbox/rules/{rule_id}` | Update or delete a routing rule |
| GET | `/mailbox/endpoint` | Read the inbound mailbox webhook endpoint |
| POST | `/mailbox/endpoint/rotate` | Rotate the inbound mailbox webhook token |

### Webhooks

A task with `schedule_kind: "webhook"` has no `next_run_at`; the clock skips it
and `POST /hooks/{token}` fires it instead. Creating one (or switching a task to
that kind) returns `webhook_path` once. Only `sha256(token)` is stored, in
`cron_jobs.webhook_token_hash`, and switching the task to another kind clears it.

`/hooks/` is in the auth boundary's exempt prefixes, so remote callers need no
device grant; the route itself looks the task up by token hash and answers 404
for an unknown token, a paused task, or a task that is no longer a webhook. The
body is capped at 64 KB (413), and a webhook whose previous run is still going,
or whose bound chat is mid-turn, answers 429 instead of queueing.

`SchedulerBrain.fire_webhook` starts the run and returns 202 immediately. The
body is pretty-printed if it is JSON, wrapped in `<webhook_payload>` (with any
closing tag inside it escaped) alongside a short allowlist of event headers,
and appended to the task's prompt with a note that it is untrusted data. A
webhook run is never deferred or retried, because the payload exists only for
that request.


### Heartbeat

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/heartbeat/status` | Heartbeat system status |
| POST | `/heartbeat/enable` | Enable heartbeat |
| POST | `/heartbeat/disable` | Disable heartbeat |
| POST | `/heartbeat/trigger` | Trigger immediate tick |
| GET | `/heartbeat/md` | Read HEARTBEAT.md content |
| PUT | `/heartbeat/md` | Update HEARTBEAT.md content |
| PUT / POST | `/heartbeat/interval` | Set interval (`{"interval_minutes": N}`) |
| GET / POST | `/heartbeat/config` | Read or update global heartbeat defaults |

### Focal Agent (Regent)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/focal` | Create the Focal chat if needed; return its presence status |
| GET | `/focal/chats` | List tracked chat states (`waiting`, `running`, `resolved`, `idle`) with optional `?project_id=` or `?chat_id=` filter |
| POST | `/focal/todos/{todo_id}/answer` | Answer a to-do with one of its options (`{"option": index}`), sent to its chat as the user's reply |
| POST | `/focal/todos/{todo_id}/dismiss` | Take a to-do off the panel without a reply |
| POST | `/focal/next-steps/{step_id}/start` | Hand a suggested next step to Regent as the user's message |
| POST | `/focal/next-steps/{step_id}/dismiss` | Turn a suggested next step down |
| POST | `/chats/{chat_id}/resolved` | Mark a tracked chat resolved or reopen it (`{"resolved": bool}`) |
| POST | `/presence` | Report which view the desktop user is currently looking at (`{"chatId": "<id>"}`, `"mailbox"`, or `null`) for notification gating |
| GET | `/focal/panel` | Fixed tool list and scheduled wake-ups |
| DELETE | `/focal/wakeups/{job_id}` | Cancel one of the Focal Agent's own wake-ups |

See [Focal Agent](../architecture/focal-agent.md).


### Scheduler architecture


There is **one clock and one table**. `SchedulerBrain` owns the timing for every
scheduled task, including heartbeats; `HeartbeatRunner` owns execution inside a
live conversation. Tasks live in the `cron_jobs` table, which kept its name from
when cron was all there was.

```
┌──────────────────┐
│  SchedulerBrain   │  tick every 30s
│  ._tick()         │
└─────────┬────────┘
          │  1. project heartbeat-enabled chats onto task rows
          │  2. find rows with next_run_at <= now
          │     (skipping in-flight rows and stale missed runs)
          ▼
   ┌──────────────┐
   │ context_mode │
   └──┬────────┬──┘
      │        │
 isolated    bound ──── chat busy? ──► slide to next tick, no retry spent
      │        │
      ▼        ▼
┌───────────┐ ┌──────────────────────────────┐
│ cron-{id} │ │ HeartbeatRunner              │
│ chat, via │ │  .run_bound_turn()           │
│ ChatProc- │ │  background turn in the chat │
│ essor     │ │  suppress_ok → roll back a   │
└─────┬─────┘ │  turn with nothing to report │
      │       └───────────────┬──────────────┘
      └───────────┬───────────┘
                  ▼
        ┌──────────────────┐
        │ Record the run   │
        │ Re-arm or retire │
        │ Notify if asked  │
        └──────────────────┘
```

Heartbeat rows take one detour: instead of running straight away, the scheduler
marks the chat **pending** and the runner gives an attached frontend 20 seconds
to claim the turn and stream it where you can watch. Nobody claims it, the
server runs it headlessly. That is why heartbeats produce no run history and no
notification — they are not reportable task runs.

Heartbeat stays configured where the UI already writes it (`chat.config` plus the
project's `heartbeat.md`); each tick reconciles that with the task row in both
directions, so changing the interval re-arms the row, and a heartbeat the
frontend ran itself pushes the row's next fire time out.

#### Notification Flow

Both systems deliver notifications through a shared mechanism:

1. Cron jobs with `delivery_mode: "announce"` push results to an in-memory deque
2. Heartbeat alerts route through the scheduler's notification deque via a callback
3. Frontend polls `GET /cron/notifications` every 5 seconds
4. Notifications appear in the status bar

### Scheduler lifecycle

#### Server Lifecycle

`SchedulerBrain` starts during server initialization (`init_background_services()`) and stops during shutdown:

- **SchedulerBrain** — owns scheduling for both cron jobs and heartbeats on a single 30-second tick, checking due rows in `cron_jobs`
- **HeartbeatRunner** — invoked by `SchedulerBrain` (or manual/frontend trigger) to execute bound turns inside a live conversation, rather than running an independent timer loop

#### Model Resolution

Both systems resolve which LLM model to use in this order:

1. Job-level `model_override` (cron only)
2. User preferences model (from settings)
3. System default

#### Memory

Memory is **disabled** for both cron and heartbeat executions to avoid polluting the knowledge base with routine automated output.


## GitHub sign-in

GitHub's device flow, used to create the memory vault's private GitHub
repository and to authenticate its sync (see the `/memory/notebook/remote*`
routes).

| Endpoint | Method | Description |
|---|---|---|
| `/sync/auth/start` | POST | Start GitHub Device Flow |
| `/sync/auth/poll` | POST | Poll Device Flow completion |
| `/sync/auth/status` | GET | Read GitHub authentication state |
| `/sync/auth/logout` | POST | Clear the stored GitHub token |

The old GitHub sync (`/sync/status`, `/sync/quickstart`, `/sync/profiles`,
`/sync/plan`, `/sync/pull`, `/sync/push` and the rest) is gone: memory, skills
and settings travel with the vault, API keys through `/identity/keys`.


## Social channels

### Channel architecture


The system uses a driver-based architecture:
1.  **ChannelManager**: Central hub that manages platform drivers. Uses Dynamic Loading to load drivers specified in `social.json`.
2.  **SocialChannel (Driver)**: Platform-specific implementation (e.g., `TelegramChannel`, `FeishuChannel`). Handles API polling/WebSockets and format conversion.
3.  **UnifiedMessage**: comprehensive internal message format.
4.  **SocialBrain**: Core logic that bridges the social message queue to the AI Agent. Handles:
    -   Security checks.
    -   Attachment processing (downloading to sandbox).
    -   Agent instantiation (`get_or_create_agent`).
    -   Response streaming.

## Background service

### Platform integration

Suzent installs a current-user service and does not require administrator access:

| Platform | Integration | Recovery policy |
|---|---|---|
| Windows | Per-user `HKCU\\...\\Run` entry | Up to three retries with five-second backoff |
| macOS | `LaunchAgent` | Restart after an unexpected exit |
| Linux | `systemd --user` | `Restart=on-failure` |

The service binds only to `127.0.0.1`. A private, per-process control token is
required for the graceful stop endpoint; the token is never returned by health
or status APIs. Runtime state is validated against both PID and process creation
time so a recycled PID cannot be mistaken for Suzent.

### Resource behavior

Idle memory depends on enabled providers, memory indexing, channels, and native
libraries. Suzent bounds the data structures it owns rather than claiming a
fixed footprint on every machine:

- pending UI notifications are durable and capped at 1,000 records;
- LanceDB and memory indexing initialize on the first agent turn or Memory API use;
- completed host processes expire after 10 minutes and retained metadata is capped;
- host command output is capped at 16 MiB per background process;
- streaming queues and pending approval records have fixed limits;
- the service samples RSS once per minute and gracefully recycles after five
  consecutive samples above twice its first sample (at least 2,048 MiB), and
  never while a chat turn is running.

Set `SUZENT_SERVICE_MAX_RSS_MB` to use a fixed watchdog threshold instead. Values
below 256 MiB are clamped because the full agent runtime may legitimately need more.
`SUZENT_SERVICE_RSS_INTERVAL` changes the sampling interval, with a five-second
minimum. Platform supervision starts a fresh process after watchdog recycling.

