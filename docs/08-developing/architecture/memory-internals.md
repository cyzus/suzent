---
sidebar_position: 8
---

# Memory Internals

This page describes the implementation-level structure of Suzent memory as it exists today.

## Layers

| Layer | Responsibility |
|---|---|
| Agent prompt and tools | `memory_search`, `memory_update`, and file access. |
| `MemoryManager` | Extraction, retrieval, and core memory formatting. |
| `MarkdownMemoryStore` | File-backed operational memory plus notebook state helpers. |
| `CoreMemoryFileIndexer` | Converts memory files into embedding rows in LanceDB. |
| `LanceDBMemoryStore` | Derived hybrid and semantic search index. |
| `WikiManager` + notebook skill | Vault bootstrap, schema, ingest, lint, and wiki-file conventions. |
| `DreamRunner` | Autonomous daily-log consolidation and notebook lint scheduling. |

## On-disk layout

```text
DATA_DIR/
  memory/                         # LanceDB derived index (this computer)
  notebook/                       # default vault; may sit in a file-sync folder
    sovereign-brain/                       # read by the agent every turn
      MEMORY.md                   # memory map, injected every turn
      persona.md
      user.md
    schema.md
    index.md                      # catalogue of pages, for the user
    log.md                        # run history (also the last lint date)
    .state/                       # shared between computers
      tombstones.jsonl
      rejected.jsonl              # claims the user said are wrong
      review_queue.md             # open questions the dream could not settle
      cleanup/YYYY-MM-DD/         # `suzent memory cleanup` drafts
      devices/<computer>/         # one per computer, written only by that computer
        logs/YYYY-MM-DD.md        # daily logs, append-only
        dream_state.json          # watermark and retry counters
        confirmations.jsonl       # restatements waiting for the dream
        superseded.txt            # log lines the dream folded, for the runner to retire
        dream_ops.md              # the dream's op log, flushed to log.md by the runner
    0_Inbox/
    1_Projects/
    2_Wiki/
    3_Personal/
    4_Assets/
    5_Archives/
  sandbox/shared/memory/          # this computer only, never synced
    .index_state.json
    .state/
      recall_log.jsonl
      capture_dropped.jsonl       # candidates the capture gates dropped, with codes
```

Everything but diagnostics is in the vault, so the vault alone can be synced or
backed up. Daily logs, hand-off files and pacing state sit in the computer's own
folder under `.state/devices/` (`sync_conflicts.device_dir`): each computer
consolidates only its own logs, so its watermark and queues mean nothing to
another one, and since only it writes there the folder can never produce a sync
conflict. `migrate_to_vault_layout`
(`memory/lifecycle.py`) moves files from the older layout on every start; it never
overwrites a destination.

### Moving the vault

`memory/notebook_location.py` backs **Settings › Memory System › Notebook** (routes in
`routes/notebook_routes.py`: `GET /memory/notebook`, `POST /memory/notebook/inspect`,
`/location`, `/open`). `inspect_folder` classifies the chosen folder (`empty`,
`suzent` when it has `sovereign-brain/MEMORY.md` or `.state/devices/`, `obsidian`, `other`)
and refuses one nested in or containing the current vault. `switch_notebook` stops
the memory system, runs `merge_into` (copy what is missing, skip identical files,
union append-only files, overwrite only this computer's device folder, and write
any other differing text file as `<name> (<DEVICE> conflicted copy <date>).md` for
the dream to merge), moves the old vault to `notebook-backups/` only when it was the
default under the data dir, writes `notebook_dir` to `local.yaml` (dropping any
`/mnt/notebook` volume mapping, which would win), restarts memory and rebuilds the
index in the background. `detect_provider` names the sync service from the path
(OneDrive env vars and folder names, iCloud, Dropbox, Google Drive, Nutstore,
Nextcloud, a Syncthing `.stfolder`).

In sandbox mode, the agent sees the notebook as `/mnt/notebook/` and its daily logs under `/mnt/notebook/.state/devices/<computer>/logs/`. In host mode, configured mount paths can be shown in the prompt instead.

## MarkdownMemoryStore

`MarkdownMemoryStore` manages file-backed memory:

- `.state/devices/<computer>/logs/YYYY-MM-DD.md` daily logs (`archive_dir`).
- `MEMORY.md` curated long-term summary.
- `persona.md` and `user.md` core blocks.
- Project-scoped `context.md` files.
- Notebook `log.md` helpers for watermark and lint entries.
- Notebook `.state/recall_log.jsonl` retrieval usage signals.
- Notebook `.state/tombstones.jsonl` normalized deletion tombstones.

Reads tolerate invalid UTF-8 bytes with replacement so a single bad paste does not wedge consolidation or indexing.

## MemoryManager

`MemoryManager` coordinates extraction, retrieval, and core memory formatting.

### Core blocks

Core memory is file-backed when markdown memory is enabled:

| Block | File |
|---|---|
| `persona` | `/mnt/notebook/sovereign-brain/persona.md` |
| `user` | `/mnt/notebook/sovereign-brain/user.md` |
| `facts` | `/mnt/notebook/sovereign-brain/MEMORY.md` |
| `context` | project `context.md` when a chat/project is available |

Missing blocks fall back to built-in defaults.

### Extraction path

`process_conversation_for_memories()` takes a batch of turns from `ExtractionQueue` (see memory-architecture.md), extracts structured facts, appends them to today’s archive log, and asks the shared `CoreMemoryFileIndexer` to reindex the archive file. It returns `MemoryExtractionResult.extracted_facts` for logging and downstream diagnostics.

The current implementation reindexes the whole current-day archive file after a batch rather than appending a single LanceDB row per fact. This preserves the mutation invariant and makes the operation idempotent, at the cost of growing work as the day’s log grows.

### Retrieval path

`retrieve_relevant_memories()` first checks whether the archival index has rows. It then uses either embedding-backed hybrid search or FTS-only search. Results are formatted for prompt injection and logged best-effort to the notebook recall log for later `MEMORY.md` promotion.

### MEMORY.md

No code path regenerates MEMORY.md. `ensure_memory_map()` drafts a pointer map from notebook page titles only when the file is missing or empty; after that the dream and the user maintain it. `lint_memory_files()` returns the contract findings described in memory-architecture.md.

## CoreMemoryFileIndexer

The indexer watches and reindexes:

- `persona.md`, `user.md`, `MEMORY.md`,
- this computer's daily logs,
- notebook content pages under the vault root.

It excludes root notebook navigation files (`schema.md`, `index.md`, `log.md`) and files under `.state/`.

Index granularity differs by source:

| Source | Row granularity | Metadata source type |
|---|---|---|
| Archive logs | one row per `- [category] ...` fact line | `archive_log` |
| Notebook pages | paragraph chunks | `notebook` |
| Core files | paragraph chunks | `core_file` |

The indexer persists mtimes in `/shared/memory/.index_state.json`. If a file has the same mtime as the saved state, it is skipped. `clear_and_full_reindex()` deletes user rows and rebuilds from core files, notebook pages, and post-watermark archive logs.

The indexer embeds all new rows before deleting stale rows for a file. This keeps transient embedding failures from erasing working search rows or writing unusable placeholder vectors.

## LanceDBMemoryStore

`LanceDBMemoryStore` owns LanceDB tables and search operations. It still supports legacy core block storage as a fallback when markdown storage is unavailable, but the normal path uses markdown files for core blocks and treats LanceDB as a disposable search projection.

The archival table stores indexed content with metadata such as source type, source file, category, tags, chunk index, user id, chat id, importance, and timestamps. Search combines vector retrieval and full-text search where available.

## WikiManager

`WikiManager` is an idempotent bootstrapper for the notebook vault. It creates the root, seeds `schema.md` from `skills/notebook/schema_example.md`, creates a starter `index.md` and `log.md`, and ensures the standard zone folders exist. It does not continuously manage wiki content after bootstrap.

## DreamRunner

`DreamRunner` is the autonomous consolidation service. It runs in the background when memory consolidation is enabled and a memory manager with markdown and LLM support exists.

Main responsibilities:

- Determine pending archive dates from the watermark in notebook `log.md`.
- Skip today’s in-progress daily log.
- Batch pending dates by `memory_consolidation_max_days`.
- Start a hidden dream chat for the consolidation agent.
- Run the notebook ingest instructions over daily logs.
- Advance the watermark only after a clean agent run with content-page changes.
- Regenerate `MEMORY.md` from consolidated personal knowledge.
- Schedule reindexing after durable consolidation.
- Run notebook lint when ingestion is caught up and lint is due.

The dream runner exposes frontend-safe status fields including pending dates, pending fact count, progress percentage, last results, lint state, and gate settings.

## Notebook skill

The notebook skill supplies operational runbooks:

- `SKILL.md` explains the vault contract and requires reading `schema.md` first.
- `ingest.md` describes how to compile raw sources and daily logs into notebook pages.
- `lint.md` describes editorial checks for contradictions, structure, and stale pages.
- `schema_example.md` defines zones, page types, frontmatter, links, and maintenance rules.

The dream prompt adapts the ingest workflow by making the runner own the watermark entry.

## Session state

The chat event log is the only record of a conversation; memory extraction reads it directly (see [Memory architecture](./memory-architecture.md#write-path-in-batches-of-turns)). Earlier versions also wrote a JSONL transcript copy per chat under `transcripts/`; nothing writes or indexes it now, and an old folder can be deleted.

State snapshots are inspectable JSON mirrors of agent state. They support UI/debug workflows but are not the memory source of truth.

## Deletion model

Deleting an archival memory removes the indexed row and records a normalized tombstone. Reindexing checks tombstones before adding archive facts, notebook chunks, or core chunks. This makes deletion durable across a full rebuild as long as the future text exactly normalizes to the tombstoned content.

## Failure behavior

The memory system is designed to avoid silent loss:

- Per-turn extraction stores raw facts without semantic deduplication.
- Dream watermarks do not advance on failed or non-productive runs.
- Embedding failures abort file replacement before old rows are deleted.
- Tombstones are applied during every source-type reindex.
- Invalid bytes in markdown are replaced during reads instead of aborting the whole pass.

## HTTP API

The memory routes are registered in `src/suzent/server.py` and documented for users in
[HTTP API: Memory](../protocols/http-api.md#memory).
An adjacent session route belongs to the session layer rather than memory:

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/session/{id}/state` | GET | Get agent state snapshot |

## Memory MCP server

`suzent mcp serve` (`src/suzent/memory/mcp_server.py`) serves memory to other agents
over stdio MCP. Like `suzent acp` it is a translator: each tool is one loopback call,
so the running backend stays the only owner of the files and index, and it refuses a
non-loopback `--server-url`.

| Tool | Route |
|------|-------|
| `memory_search` | `GET /memory/archival?query=` (with `kinds` when `kind` is given) |
| `memory_profile` | `GET /memory/core`, keeping the `user` and `facts` blocks and dropping `persona` |
| `memory_remember` | `POST /memory/remember` |

`/memory/remember` is refused until `memory_external_write` is on (Settings → Memory
System → Other agents). It calls `MemoryManager.apply_memory_update` with `via`, the
slug of the MCP client's `clientInfo.name` or `--agent`. A fact written that way is
tagged `source:external_agent via:<agent>` for `kind:user` (never `explicit`), and keeps
the usual source tag plus `via:` for the other kinds. The dream brief tells the dream it
never wins over the user's own words. Retraction is not exposed.

The skill that teaches agents when to call these tools ships in the package at
`src/suzent/memory/agent_skill/SKILL.md`; `suzent mcp skill` prints or installs it.
Both commands keep stdout free of log lines (`_stdout_is_reserved` in the CLI callback).

## Tombstones do not change a file's mtime

The indexer is delete-then-add keyed on mtime, so appending a tombstone does not cause the
affected file to be reindexed. Every tombstone write must be paired with an explicit
reindex of the dates it touches.
