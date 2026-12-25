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
    log.md                        # old vaults only: run history before the vault history
    .state/                       # shared between computers
      lint.json                   # when any computer last linted the vault
      tombstones.jsonl
      rejected.jsonl              # claims the user said are wrong
      review_queue.md             # open questions the dream could not settle
      cleanup/YYYY-MM-DD/         # `suzent memory cleanup` drafts
      devices/<computer>/         # one per computer, written only by that computer
        logs/YYYY-MM-DD.md        # daily logs, append-only
        dream_state.json          # watermark, retry counters, deferred days
        confirmations.jsonl       # restatements waiting for the dream
        superseded.txt            # log lines the dream folded, for the runner to retire
    0_Inbox/
    1_Projects/
    2_Wiki/
    3_Personal/
    4_Assets/
    5_Archives/
  runtime/memory/                 # this computer only, never synced
    .index_state.json
    recall_log.jsonl
    capture_dropped.jsonl         # candidates the capture gates dropped, with codes
  notebook.git/                   # the vault's local history (git dir, vault is its work tree)
```

Everything but diagnostics is in the vault, so the vault alone can be synced or
backed up. Daily logs, hand-off files and pacing state sit in the computer's own
folder under `.state/devices/` (`sync_conflicts.device_dir`): each computer
consolidates only its own logs, so its watermark and queues mean nothing to
another one, and since only it writes there the folder can never produce a sync
conflict. `migrate_to_vault_layout`
(`memory/lifecycle.py`) moves files from the older layout on every start; it never
overwrites a destination.

### History

`memory/vault_history.py` keeps a git history of the vault in
`~/.suzent/notebook.git`, outside the vault, because a `.git` folder inside a
OneDrive or iCloud folder gets corrupted by the sync app. The vault is set as the
work tree each time it is opened (pygit2, a bare repository, so not even a `.git`
pointer file lands in the vault); other tools' folders, and `.state/` unless the
history is shared through a remote, are excluded in `info/exclude`. Files over
`MAX_FILE_BYTES` (20 MB) stay as last committed, or out if never committed, and
are listed in `VaultHistory.too_large`. Commits follow pieces of work, never single writes:

- The dream and lint agents commit their own work: one commit per page created,
  merged, corrected or retired, plus one file-less `Skip N candidates` commit for
  what they chose not to file. In host mode with a git to run they get the
  shell tools. The desktop installers ship a portable git (dugite-native, pinned
  with sha256 in `scripts/build_desktop_runtime.py`) at `runtime/git`, beside the
  bundled Python; `memory/git_command.py` prefers it, then the computer's own git
  (never the Mac `/usr/bin/git` stub without developer tools), and puts it on
  the PATH of the tidy-up's shell only, with the `GIT_EXEC_PATH` and friends it
  needs, so the user's own git elsewhere is untouched. The agents start in the vault with `GIT_DIR`, `GIT_WORK_TREE` and a Suzent
  author set (`VaultHistory.shell_env`, passed as the run's `extra_shell_env`), so
  plain `git` works. The run's working folder is the vault, so its file edits there
  are workspace edits that auto mode allows without the approval model (which
  took 8–20 s per edit and made runs time out), and runtime allow rules
  (`_GIT_ALLOW_RULES`) pass `git log/show/diff/status/add/commit/restore` the same
  way; every other command still goes to the classifier. With the sandbox on (the
  container cannot see `notebook.git`) or without git they get `vault_history`
  (`tools/recall/vault_history_tool.py`) instead: `log`, `show`, `diff`, `file`,
  `restore` and `commit`, with no way to rewrite commits.
- A shell can rewrite history (`reset`, `rebase`, `--amend`). `_in_history` notes
  the head before the run and, if it is no longer an ancestor afterwards, adds a
  "Keep the history a tidy-up rewrote" merge commit with the old head as a second
  parent (`VaultHistory.keep_history`), so nothing a run dropped is lost.
- A run that stopped (timeout, model error) keeps the commits it made. Its
  uncommitted edits to files it wrote with `write_file`/`edit_file` are put back
  to the last commit and kept under `refs/suzent/set-aside/<time>`
  (`VaultHistory.set_aside`); edits to other files, such as one made in Obsidian
  meanwhile, stay. The same batch is redone next run. A run may take
  `memory_consolidation_timeout_seconds` (30 minutes by default).
- `DreamRunner._in_history` closes each tidy-up or lint pass with one commit, its
  summary the message and a `Watermark:` trailer, holding whatever the agent left
  uncommitted. A finished run is closed even when nothing is left (an empty
  commit), so each run is marked; a run that stopped half way is committed as
  "Tidy-up stopped" only if it left changes. The ingest watermark advances when
  pages changed or the agent made a commit (its skips count as work).
- `ChatProcessor` commits at the end of a turn if the vault changed, with a
  `Chat:` trailer naming the chat.
- Before either, anything changed since Suzent last wrote (an Obsidian edit, a
  file synced from another computer) is committed by "Outside Suzent".
- When memory starts on a different folder than the history last saw, one commit
  records the move.

Without a remote each computer keeps its own history. pygit2 is used for the
history itself rather than the `git` command, which many computers lack and
which on a Mac without developer tools opens an install dialog; fetching,
merging and pushing use the `git` command (`git_command.run_git`, the bundled
git first).

### Sharing the history through a Git remote

`memory/vault_remote.py` adds an `origin` remote to `notebook.git` (set from
**Settings › Memory System › Sync with a Git repository**; routes
`/memory/notebook/remote*`). A history with a remote sets
`VaultHistory.share_state`: `.state/` is committed too, so each computer's logs
and the shared `lint.json` travel with the pages. "Outside Suzent" commits leave
`.state/` as last committed, because Suzent writes it itself, often just after a
commit; those writes ride along with Suzent's next commit.

`VaultRemote.sync` commits what is pending, fetches, merges `origin/main` into
`HEAD` (`--allow-unrelated-histories`, so a new computer's own history is kept as
a second parent when it joins) and pushes `HEAD:main`. History is never
rewritten: no rebase, no force push. A rejected push fetches, merges and retries,
three times. The steps under `VaultHistory.exclusive()` hold the history's write
lock, so a chat turn's commit never lands in the middle of a merge.

Conflicts are settled in three tiers:

1. `.state/` files the program merges itself: append-only files and logs are a
   union of lines, `lint.json` keeps the later run, anything else keeps this
   computer's copy.
2. Pages are handed to `DreamRunner.resolve_merge`: a short agent run (chat
   `system-dream-merge`, 10 minute limit, file tools plus git in its shell) that
   reads `git log --merge -p`, writes each page whole and commits the merge. It
   needs host mode, a git and a model, and does not run while a tidy-up holds the
   dream lock.
3. `_after_agent` checks the result: the merge is finished, contains
   `origin/main`, and the pages have no conflict markers. Otherwise (or with no
   agent) each conflicted page keeps this computer's version and the other side
   is written as `<page> (<DEVICE> conflicted copy <date>).md`, the name
   `sync_conflicts` recognises, for the next tidy-up to merge. An abandoned merge
   is merged again without the agent.

Before pushing, the added lines of the commits to push are scanned for key
formats (`_SECRET_PATTERNS`: Anthropic, OpenAI, GitHub, AWS, Google, Slack,
private keys). A hit stops the push and is shown on the settings card; the user
can push anyway, which records the hits' fingerprints in
`runtime/vault-sync.json` so they do not block again.

A background loop (`vault_remote.start_loop`, started with memory) syncs when
memory starts, about 30 seconds after the newest unpushed commit, and every 10
minutes otherwise, skipping while a dream run holds the vault. GitHub remotes get
the stored GitHub sign-in as an `http.extraHeader` in the git environment, never
in a config file; other remotes use the computer's own credentials (SSH keys).
`connect` refuses a vault in a cloud-drive folder (`detect_provider`) or one with
its own `.git`, and rolls the remote back if the first sync fails.

### Skills in the vault

User skills live in the vault's `sovereign-brain/skills/` (`skills/vault.py`),
so they travel with the vault by either sync mode and the user can see them.
`is_skill_path` marks `sovereign-brain/skills/<name>/` folders that hold a
`SKILL.md`:
`list_notebook_pages` leaves them out, so indexing, search, cleanup and the
dream skip them, and the dream prompt says never to edit them. Other notes
there stay pages. `SkillManager` loads that folder as the
`user` source (skill ids unchanged, so `skills.json` choices still apply).
`~/.suzent/skills/` is never moved: with a vault its skills load as the `local`
source with `user:local` ids, after the vault so a same-named one wins on that
computer, and without a vault as `user` as before. `get_instance` rebuilds the manager when the
vault folder changes. Host shells get `SUZENT_USER_SKILLS_DIR` pointing at the
vault folder for the creator and installer scripts. `skills.json` (on/off) stays
in `~/.suzent/config/`, per computer.

`requires: {os: [...], bins: [...]}` in SKILL.md frontmatter is parsed with YAML
(name and description keep the line parser). The loader sets
`Skill.unavailable` when the OS doesn't match or a program is missing from `PATH`;
such a skill is never enabled, is left out of the agent's catalog, and the
toggle route answers 409.

### Settings in the vault

`config.yaml` (user preferences, memory settings, `config_blobs` such as
`_PROVIDER_CONFIG_*` and `_ROLE_MODELS_*`), `default.yaml` and
`providers.user.json` live in the vault's `sovereign-brain/config/`
(`config/shared.py`), beside the core files; the dream prompt says never to
edit them. `shared_config_file(name)` is the one way to their path:
it finds the vault from `local.yaml` alone (a `/mnt/notebook` volume, then
`notebook_dir`, else `<data dir>/notebook`), because the vault's location
cannot depend on anything stored in the vault. On first use with a vault it
moves this computer's copy in, sending computer-specific keys (`LOCAL_KEYS`:
paths, volumes, voice settings and so on) to `local.yaml`; when the vault
already has the file, the vault's values win and the local copy fills gaps
(a deep merge). The old file stays as `<name>.moved-to-vault`. `default.yaml`
read from the vault ignores `LOCAL_KEYS`. Without a vault folder the files stay
in `~/.suzent/config/`. `local.yaml`, `skills.json`, identity, devices and
secrets always stay local. API keys move between computers through
`identity/key_share.py` and `identity/key_ledger.py` (see the identity
architecture page).

When synced settings name a model whose provider has no key here,
`/config` returns `modelFallback` and the default model in its place, and the
app shows which key is missing.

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
- The watermark (`dream_state.json`) and the shared last-lint date (`.state/lint.json`,
  falling back to the `## [date] lint` entries of an old `log.md`).
- `runtime/memory/recall_log.jsonl` retrieval usage signals.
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

`retrieve_relevant_memories()` first checks whether the archival index has rows. It then uses either embedding-backed hybrid search or FTS-only search. Results are formatted for prompt injection and logged best-effort to `runtime/memory/recall_log.jsonl` for retrieval diagnostics.

### MEMORY.md

No code path regenerates MEMORY.md. `ensure_memory_map()` drafts a pointer map from notebook page titles only when the file is missing or empty; after that the dream and the user maintain it. `lint_memory_files()` returns the contract findings described in memory-architecture.md.

## CoreMemoryFileIndexer

The indexer watches and reindexes:

- `persona.md`, `user.md`, `MEMORY.md`,
- this computer's daily logs,
- notebook content pages under the vault root.

It excludes root notebook navigation files (`schema.md`, `index.md`, an old `log.md`) and files under `.state/`.

Index granularity differs by source:

| Source | Row granularity | Metadata source type |
|---|---|---|
| Archive logs | one row per `- [category] ...` fact line | `archive_log` |
| Notebook pages | paragraph chunks | `notebook` |
| Core files | paragraph chunks | `core_file` |

The indexer persists mtimes in `runtime/memory/.index_state.json`. If a file has the same mtime as the saved state, it is skipped. `clear_and_full_reindex()` deletes user rows and rebuilds from core files, notebook pages, and post-watermark archive logs.

The indexer embeds all new rows before deleting stale rows for a file. This keeps transient embedding failures from erasing working search rows or writing unusable placeholder vectors.

With vector search off (`vector_memory_enabled: false`, the default) the indexer still runs and writes rows with zero placeholder vectors of the table's width, so FTS-only search covers new memories. The state file records which embedding model wrote the rows (`embedding_model`, `null` for placeholders). When the model in use is a real one and differs from the recorded one, the indexer deletes the user's rows and re-indexes every file before vectors are searched. Turning vectors off keeps the rows, since FTS reads them as they are. State saved before the field existed is taken to match the current model. `lifecycle.apply_embedding_settings()` swaps the manager's model at runtime and starts an index pass right away.

## LanceDBMemoryStore

`LanceDBMemoryStore` owns LanceDB tables and search operations. It still supports legacy core block storage as a fallback when markdown storage is unavailable, but the normal path uses markdown files for core blocks and treats LanceDB as a disposable search projection.

The archival table stores indexed content with metadata such as source type, source file, category, tags, chunk index, user id, chat id, importance, and timestamps. Search combines vector retrieval and full-text search where available.

## WikiManager

`WikiManager` is an idempotent bootstrapper for the notebook vault. It creates the root, seeds `schema.md` from `skills/notebook/schema_example.md`, creates a starter `index.md`, and ensures the standard zone folders exist. It does not continuously manage wiki content after bootstrap.

## DreamRunner

`DreamRunner` is the autonomous consolidation service. It runs in the background when memory consolidation is enabled and a memory manager with markdown and LLM support exists.

Main responsibilities:

- Determine pending archive dates from this computer's watermark (`dream_state.json`).
- Skip today’s in-progress daily log.
- Batch pending dates by `memory_consolidation_max_days`.
- Start a hidden dream chat for the consolidation agent.
- Run the notebook ingest instructions over daily logs.
- Advance the watermark only after a clean agent run with content-page changes or commits.
- Set aside the days of a batch that keeps failing, and retry them one at a time.
- Read the conversations of the days covered where something went wrong, in parallel (`memory/source_readers.py`), and list the rest (`memory/source_chats.py`).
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
- Dream watermarks do not advance on failed or non-productive runs. After repeated failures the days are deferred, not dropped: their logs stay indexed until a retry succeeds.
- Embedding failures abort file replacement before old rows are deleted.
- Tombstones are applied during every source-type reindex.
- Invalid bytes in markdown are replaced during reads instead of aborting the whole pass.

## Vault browser

Memory › Vault (`frontend/src/components/memory/VaultBrowser.tsx`) reads the vault
through `memory/vault_browser.py` and the `/memory/notebook/*` routes in
`routes/notebook_routes.py`. Links are resolved on the server the way Obsidian does
(a path when the link names one, else the shallowest file with that name), and the
page response maps each written link to its file so the client never re-implements
resolution. Backlinks scan every visible Markdown file per request, which is fine at
hundreds of pages. Restoring a version first commits what is on disk as an outside
change, then restores and commits as `You` (`USER_AUTHOR`), which the tidy-up prompt
treats as the user's own edit and `own_commits_since` does not count.

## HTTP API

The memory routes are registered in `src/suzent/server.py` and documented for users in
[HTTP API: Memory](../protocols/http-api.md#memory).
An adjacent session route belongs to the session layer rather than memory:

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/session/{id}/state` | GET | Get agent state snapshot |

## Writes from other agents

`suzent mcp serve` (see [Agent MCP server](../protocols/agent-mcp.md)) can add memories through
`POST /external-agents/memory/remember`. It calls `MemoryManager.apply_memory_update`
with `via`, the slug of the MCP client's `clientInfo.name` or `--agent`. A fact written
that way is tagged `source:external_agent via:<agent>` for `kind:user` (never
`explicit`), and keeps the usual source tag plus `via:` for the other kinds. The dream
brief tells the dream it never wins over the user's own words. Retraction is not exposed.

## Tombstones do not change a file's mtime

The indexer is delete-then-add keyed on mtime, so appending a tombstone does not cause the
affected file to be reindexed. Every tombstone write must be paired with an explicit
reindex of the dates it touches.
