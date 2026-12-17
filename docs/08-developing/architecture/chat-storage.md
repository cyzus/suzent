---
sidebar_position: 12
---

# Chat Storage

Each chat's append-only JSONL event log is its source of truth. `chats.db` is an
index of the logs: the `chats` table and its full-text search rows are what the
sidebar, search and every `get_chat` read, and they can be rebuilt from the logs
at any time. What is still planned is in the [roadmap](../roadmap.md#chat-storage).

## Display history and model context

These are separate records. The model context may be summarized or trimmed;
the visible conversation is captured from the AG-UI stream (text, reasoning,
tools, approvals, citations and inline surfaces). The run UUID identifies the
assistant record, so repeating a prompt such as “continue” does not match an
older answer. Finalization updates that run's record in place.

The quick snapshot commits the captured output and model state together, before
background post-processing. Post-processing preserves the display timeline and
does not reconstruct it from compacted model messages. Failed and stopped runs
retain whatever output was actually received; an earlier answer is not used as
a substitute. Legacy history rebuilding remains available for callers without
a captured stream identity.

## The turn still streaming

A run's output is not written to the chat row until the quick snapshot. While
it streams, `core/live_turn.py` keeps it in two places:

- An in-memory overlay. `GET /chats/{id}` merges it into the stored messages
  with `merge_streamed_message`, so a reload mid-turn shows the reply so far
  (still marked `_streaming_draft`). An overlay never replaces a finished row
  for the same run.
- A journal at `<chat log root>/.live/<chat>.<run>.jsonl`. On the same 0.75s
  throttle as the overlay, it appends a `turn.part` line for each part that
  changed, flushed but not fsynced; `turn.started` opens it and `turn.finished`
  closes it with an fsync. One writer thread serves every chat, and the journal
  never takes the SQLite write lock.

When the quick snapshot commits the reply, the overlay and journal are dropped.
If it did not, post-processing has the last word: when it ends without the
reply in the chat, the journal's copy is written back. On startup, after the
chat logs are reconciled, any journal left by a crash is folded into an
assistant row: a run that never finished is marked `interrupted`, its running
or pending tools become errors with `outcome: "interrupted"`, and its end time
is the last journal line. Journals for chats that are gone, or whose run
already has a finished row, are deleted. `turn.started` records the writing
process's pid, and a journal whose process is still running is left alone:
every process that opens the database runs this recovery (a test run or CLI
command against the same data folder too), and recovering a turn the app was
still streaming wrote it as interrupted and then saved it a second time.

Before this, the draft was rewritten into the SQLite row every 0.75s. Rows with
`_streaming_draft` written by older versions are still read as before.

## Where chats live

| Path | Contents |
|---|---|
| `<data>/chats/<chat_id>.jsonl` | The chat's event log. Authoritative. |
| `<data>/chats/.media/<sha256>` | Strings of 64 KiB or more from any log (pasted images, large tool output), stored once by content hash. |
| `<data>/chats/.trash/` | Logs of deleted chats, renamed `<chat_id>.<utc timestamp>.jsonl`, purged after 30 days. |
| `<data>/chats/.corrupt/` | Logs that could not be read, set aside for inspection. |
| `<data>/chats.db` | The `chats` row of each chat (metadata and config only), its search rows, and `chat_log_positions`: the `seq`, size and mtime of each log as of its last commit. |

The log directory is named after the database file, so a test database at
`/tmp/abc.db` keeps its logs in `/tmp/abc/`. File names are the percent-encoded
chat id, so a peer chat `suzent:<peer>` lives in `suzent%3A<peer>.jsonl`.

## Event format

Each line is one event. Most lines are one message, as in Codex CLI and Claude
Code transcripts:

```json
{"v": 1, "seq": 7, "ts": "2026-10-17T16:00:00+00:00", "type": "message.append", "data": {"role": "assistant", "content": "..."}}
```

`seq` increases by one per event within a file. Folding the events in order with
`apply_event` (`src/suzent/database/chat_log.py`) yields the chat's *projection*:
the JSON form of its row that `project_chat` produces, plus its retry
checkpoint, which has no row.

| `type` | `data` |
|---|---|
| `chat.created` / `chat.imported` | The projection with both lists empty; their items follow as appends. `imported` marks a chat that existed before its log. |
| `meta.set` | Changed values among `title`, `pinned`, `archived`, `project_id`, `working_directory`, `created_at`, `updated_at`, `last_active_at`, `turn_count`, `context_usage`. |
| `config.merge` | `{"set": {...}, "unset": [...]}` for changed config keys. |
| `message.append` | One display message added at the end. |
| `messages.splice` | `{"start", "delete", "insert"}` applied to the display messages, for any change other than appending. |
| `state.set` | Changed fields of the agent state other than its history: `kind` (`none`, `empty`, `json`, `raw`), `meta` (`version`, `model_id`, `tool_names`) and `raw` (base64, for state that is not the JSON format). |
| `history.append` | One pydantic-ai message added at the end of the history. |
| `history.splice` | A splice applied to the history, for any change other than appending. |
| `checkpoint.set` | The retry checkpoint for the coming turn (see below). |
| `checkpoint.update` | `{"id", "set"}`: fields of that checkpoint, ignored if a newer checkpoint replaced it. |
| `chat.deleted` | Empty. The file then moves to `.trash/`. |

Anywhere in `data`, a string of 64 KiB or more is written as
`{"$media": "<sha256>"}` and read back from `.media/`.

Revision counters (`state_revision`, `finalized_revision`, `state_stage`,
`state_updated_at`) and `last_result_at` are not logged: they coordinate the
running process rather than describe the conversation, and a rebuilt row starts
them at zero. Streaming drafts (display rows with `_streaming_draft`, from
older versions) are not logged either, since the turn's real write replaces
them.

## Slim chat rows

A chat's display messages and agent state live only in its log. The `chats`
row keeps `messages = []` and `agent_state = NULL`; its title, config, project
and counters stay there, and so does the message text in `chat_messages_fts`.

- **Reads.** `get_chat` and the other readers load the row, then fill
  `messages` and `agent_state` from the log's cached projection. A chat with no
  log yet (one an older version wrote and the import has not reached) is read
  from its row as before.
- **Writes.** Write paths still assign `chat.messages` and `chat.agent_state`.
  A `before_flush` listener on every `Session` takes those values out of the
  `chats` row being flushed and holds them in `session.info` for
  `commit_chat_changes`, which diffs them against the log. Autoflush (from a
  raw SQL statement in the same session) goes through the same listener.
  Committing a session that changed a chat's conversation without
  `commit_chat_changes` raises `RuntimeError` rather than dropping the change.
- **Search.** Every message search goes through `chat_messages_fts`. Queries too
  short for the trigram tokenizer (one or two CJK characters) run a `LIKE` over
  its `text` column. Without FTS5, message search finds nothing and only titles
  match.

A turn's snapshot and finalize no longer rewrite multi-megabyte blobs under the
SQLite write lock: on a 600-message chat with 2.9 MB of state, a snapshot went
from about 0.25s to 0.10s and finalize from about 0.25s to 0.03s.

### Upgrade and downgrade

Earlier versions recorded log positions in `chat_log_index`. On start the
positions are copied into `chat_log_positions`, the logs are reconciled, and
every row whose log is fully applied has its messages and state emptied. Then
`chat_log_index` is emptied. An older version opening the database finds no
positions, so it replays every log into a full row and works as before. A
version from before chat logs existed cannot read slim rows.

A row that still holds a conversation (an import, a legacy chat) is emptied by
the first logged write to it. If a log cannot be read, it moves to `.corrupt/`
and the chat shows no messages; the conversation is in that file, not in the
row.

## How a write works

Every write to a `chats` row ends in `commit_chat_changes(session, chat_ids)`
instead of `session.commit()`. That includes the methods on
`ChatOperationsMixin`, project moves, and the writes elsewhere that edit a row
directly (heartbeat config, the heartbeat route, the turn-end file snapshot).

1. The session flushes its changes to SQLite without committing, which takes
   SQLite's write lock.
2. The chat's in-process lock is taken.
3. The uncommitted row is projected and compared with the log's projection,
   which `ChatEventLog` keeps for the 64 most recent chats. Lists are diffed by
   common prefix and suffix: items added at the end become one append event
   each, and any other change (a compaction, a rollback, a retry) is one
   splice. The log grows with the conversation, not with the number of writes.
4. The events are appended and fsynced, and `chat_log_positions` is updated in the
   same SQLite transaction.
5. SQLite commits. If the commit fails, the log is truncated back to its old
   size; if the process dies first, the log is ahead of SQLite.

Step 2 runs with SQLite's write lock held, and a reader opening a chat holds
that chat's lock while it folds the log, which takes seconds for a log of tens
of megabytes. So the write methods first call `_settle_chat_log`, before their
first write statement: it waits for the chat's lock and, for a write that
changes messages or state, folds the log into the cache. The locked section is
then a cache hit, and one chat being opened no longer stalls the writes of
every other chat. On a copy of a real 52 MB chat log, a write to an unrelated
chat while that chat was being opened went from about 0.94s to under 1ms, and
`append_display_rows` held the lock for 0.02s instead of 0.66s.

Because the difference is taken against the row, a write that reached the row
some other way is recorded by the next logged write to that chat.

SQLite allows one writer at a time, so how long a write holds the lock decides
how long everything else waits. Every connection runs in WAL mode, so reads
(the Regent board, the chat list) don't wait for a write, and writers wait up
to 15 seconds for each other before failing as locked. `synchronous=NORMAL`
can lose the last commits on power loss; chats replay them from their logs.
The search index (`chat_messages_fts`) is updated in the same transaction, but
only for messages whose text changed: re-tokenizing a long chat on every
appended message used to hold the lock for up to a second. FTS5 cannot index
its `UNINDEXED` `chat_id` column, so `WHERE chat_id = ?` reads every row's text
(17s on a 2.3 GB database). A plain table, `chat_messages_fts_rows`, mirrors
each FTS row under the same rowid with `chat_id`, `message_index`, `role` and a
digest of the text, indexed on `chat_id`. Reindexing compares digests there and
deleting a chat removes its FTS rows by rowid. A database from before the
mirror fills it once on start. Deleting a chat also reads only the tail of its
log for the next seq instead of folding the whole log. A write that assigns no
messages or state to a slim row whose log is not cached (a pin, an archive, a
rename) can only change meta and config, so it skips the fold too: a regex scan
finds the lines naming a meta event, only those are parsed, and the diff
against the row appends `meta.set` and `config.merge`. A broken message event
then goes unnoticed until the next fold. A `PUT /chats/{id}` that sets only
`pinned` or `archived` answers with the flags instead of the whole chat.

### Agent-state saves

A turn saves its agent state several times: a checkpoint after each tool
batch (`_save_mid_run_checkpoint` in `streaming.py`), the turn-end snapshot
(`ChatProcessor._persist_agent_state_snapshot`) and the post-process finalize
(`_persist_state`). The log only ever recorded the change, but every save used
to encode the whole history to bytes (`serialize_state`), and the projection
decoded it again to diff it. Restoring the next turn encoded the projection to
bytes and decoded those. On a long chat that was 100–250 ms of CPU and GIL per
save.

Writers now pass a `DumpedState` (`chat_log.py`) instead of bytes: the meta and
the history as JSON values, never encoded. `agent_serializer.dump_state`
builds it and remembers, for the last few chats, the message objects each
item came from. The next dump of the same chat reuses the item of every
message object it has seen and converts only the new ones.
`_project_in_session` points every item equal to the log's at the log's own
item, so the cached projection and the next base share one copy, and the
prefix diff is mostly identity checks. Bytes still work everywhere (imports,
fork, sub-agents, `b""` to clear a stateless chat), and the events written are
the same as before: appends at the tail, one splice for a compaction, a
rollback or the run-id stamp on the last message.

`get_chat(..., dumped_state=True)` returns the state as a `DumpedState`
sharing the log's items, and `deserialize_state` validates a pickled copy of
them, since pydantic shares nested values with its input. The restored
messages become the chat's dump base, and the same value goes to the retry
checkpoint, which compares it with the stored state without encoding it.

Reusing a dump by object identity assumes a message is not changed in place
once dumped, which history processors can do (the reminder sanitizer rewrites
part content). Checkpoints and the turn-end snapshot reuse; the finalize dumps
everything (`reuse=False`), so any such change is recorded by the end of the
turn. A crash between a save's log append and its commit replays through
`reconcile_chat_logs` like any other write.

A tool batch's checkpoint used to be built from stream events: the batch's
`ModelResponse` and tool-result `ModelRequest` were stand-ins without usage,
model name, timestamps or run ids. The next save replaced both, tool output
included, which is why nearly every history change in a long log was a splice
deleting the last two items. The parts themselves are the run's own objects,
and pydantic-ai has its own response and request in history by the time it
asks the model again. The compaction history processor now calls
`deps.on_request_history` with that history before compacting it, and a
finished batch is checkpointed from it. If no model request follows within
`_BATCH_CHECKPOINT_GRACE_SECONDS` (a run that ends on a deferred approval), or
the run ends first, the stand-ins are saved as before.

`scripts/benchmark_agent_state.py` times one turn (restore, one checkpoint,
snapshot, finalize) in a temporary database:

| History | Before | After |
|---|---|---|
| Synthetic, 2,400 messages, 13.5 MB | 789 ms | 119 ms |
| Copy of a real log, 257 messages, 8.0 MB | 480 ms | 75 ms |

## Starting up

`ChatDatabase.__init__` runs `reconcile_chat_logs()` after the migrations and
before anything can write. It compares every log's size and mtime with
`chat_log_positions` and replays only the logs that differ, so its cost is one
`stat` per chat when nothing went wrong. A replay folds the log and rewrites the
row from it when they disagree:

- events a crash kept out of SQLite are applied;
- a log ending in `chat.deleted` deletes the row and moves to `.trash/`;
- a hand-edited log is applied;
- a `chats.db` that was deleted comes back, because an empty index matches no
  log. Projects live only in `chats.db`, so a chat whose project no longer
  exists joins the default project, and the move is logged.

A crash mid-append can leave a partial final line. Readers ignore everything
after the last newline, and the next append truncates it first. A log that
cannot be read at all moves to `.corrupt/`, and the chat's next write starts a
new log from its row, which holds only the metadata.

The server then runs `import_unlogged_chats()` in a background thread. It gives
every chat without a log a `chat.imported` event, and moves the checkpoints of
the old `retry_checkpoints` table into the logs before dropping it. A chat
written before the import reaches it gets its `chat.imported` from that write.

## Retry checkpoints

`save_retry_checkpoint` runs at the start of a turn. When the state it is given
is the chat as stored, which is the normal case, the checkpoint's `before` is
`{"seq": n}`: the position of the event just before it. Only a checkpoint that
differs from the stored chat carries a copy of the messages and state. A retry
folds the log up to `n` to get the state it restores, then writes that state as
an ordinary rewrite, so the log keeps every turn that was retried away.

## Commands

```bash
suzent chats show <chat_id>  # print the conversation the log holds
suzent chats verify          # fold every log, compare it with its row, exit 1 on any difference
suzent chats rebuild-index   # rewrite every row from its log; stop the server first
```

## Compaction failure and concurrency

Compaction rewrites the model context, while streamed display rows remain the
conversation timeline. An empty summary, an incomplete chunk, or a timeout must
not replace context with a placeholder or discard the unsummarized middle.
Automatic compaction keeps the input history on failure; when the estimated
request already fills the context window it raises an error instead of sending
that request. Summaries that do not reduce the history's estimated token count
are skipped. Token estimates are approximate and do not guarantee provider
acceptance.

The retained tail begins at a safe tool-call boundary. The latest real user
prompt is also retained when it falls outside that tail, including its image or
file parts. Summary requests distinguish user text from tool results. Chunk
summaries are limited to three concurrent calls, and every chunk must succeed
before a merged summary can replace context.

Manual `/compact` uses the configured compaction timeout and commits against the
revision read before summarization. If a newer snapshot has committed meanwhile,
it reports a skipped result and preserves that newer state. Complete, skipped,
and error events terminate the frontend's compaction indicator.

[Pydantic AI Harness compaction](https://pydantic.dev/docs/ai/harness/compaction/)
provides reusable model-context strategies, including incremental summarization,
user-message retention and tool-pair preservation. Suzent currently uses its own
history processor (`pydantic-ai-harness[codemode]>=0.68,<0.69` is pinned in
`pyproject.toml` primarily for CodeMode and hosted-MCP capabilities); Harness
compaction does not replace Suzent's display log, prompt-cache reuse, or
revision checks, so adopting it would still require a Suzent-specific
integration and regression tests.
