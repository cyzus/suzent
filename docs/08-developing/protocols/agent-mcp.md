---
sidebar_position: 5.5
---

# Agent MCP server — Suzent's tools in other agents

`suzent mcp serve` lets MCP clients on the same computer (Claude Code, Codex,
Cursor, ...) use parts of Suzent as tools. It complements the other inbound
surfaces: [ACP](./acp.md) makes Suzent the agent inside an editor and
[A2A](./a2a.md) hands it whole tasks, while MCP lends single capabilities to an
agent that stays in charge.

## Shape

`src/suzent/agent_mcp/server.py` is a stdio MCP server built on the MCP SDK's
`FastMCP`. Like `suzent acp` it is a translator: each tool is one loopback call to
the running backend, so the backend stays the only owner of memory, chats and the
database. It refuses a non-loopback `--server-url`. The CLI callback keeps stdout
free of log lines for `mcp serve` and `mcp skill` (`_stdout_is_reserved`).

The backend side is `src/suzent/routes/external_agent_routes.py`, a narrow set of
routes under `/external-agents/` that exist only for this server. Each checks its
capability switch and returns `403 {"reasonCode": "capability_disabled"}` when off.
The switches are not a security boundary against local processes, which can call the
full loopback API anyway; they are the user's consent for what MCP apps are offered.

| Capability | CONFIG key (default) | Tool | Route |
|---|---|---|---|
| `memory_read` | `external_agent_memory_read` (on) | `memory_search` | `GET /external-agents/memory/search?query=&limit=&kind=` |
| | | `memory_profile` | `GET /external-agents/memory/profile` (`user` and `facts` blocks; never `persona`) |
| `memory_write` | `external_agent_memory_write` (off) | `memory_remember` | `POST /external-agents/memory/remember` |
| `chats_read` | `external_agent_chats_read` (off) | `chat_search` | `GET /external-agents/chats/search?query=&limit=` |
| | | `chat_read` | `GET /external-agents/chats/{chat_id}?offset=` |
| `notify` | `external_agent_notify` (off) | `notify_user` | `POST /external-agents/notify` |

`GET`/`POST /external-agents/access` read and set the switches (a partial object of
booleans), persisted to `local.yaml`. The UI is the "Other agents (MCP)" card on
Settings → External Agents (`McpServeCard.tsx`).

Every tool is listed whatever the switches say, because clients cache the tool list
at start and the user may flip a switch mid-session. A refused call returns the
route's message as the tool result.

## Attribution

The calling agent is the slug of the client's `clientInfo.name`, or `--agent`.

- `memory_remember` calls `MemoryManager.apply_memory_update(via=...)`, see
  [Memory internals](../architecture/memory-internals.md#writes-from-other-agents).
- `notify_user` stores a Mailbox item (`source_kind: external_agent`, `source_name`
  the agent, `event_type` the title) through `mailbox.notify_user`, which marks it
  notified and creates a background notification. No agent is woken.
- `chat_search` and `chat_read` reuse `SessionSearchTool`'s discovery and read
  modes, so external agents see the same sanitized transcripts as Suzent's own
  recall: no reasoning, no tool output.

## Skill

`src/suzent/agent_mcp/SKILL.md` ships in the package and teaches the calling agent
when to use each tool. `suzent mcp skill` prints it; `--dir <skills folder>` writes
`<dir>/suzent/SKILL.md`.

## Not yet

Agents on another computer (over LAN or the relay) cannot connect; the server only
talks to the local backend. Suzent does not attach this server to the Claude Code
or Codex sessions it drives over ACP (`mcpServers: []`).
