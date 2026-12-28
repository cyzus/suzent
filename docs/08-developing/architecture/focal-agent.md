---
sidebar_position: 15
---

# Focal Agent (Suzent Regent)

The Focal Agent is the singleton chat shown to users as **Suzent Regent**, or
**Regent** in the app. It sees every project, dispatches work to project
sessions, and is woken when one of them blocks on the user or finishes. It never
does project work itself. The code calls it "focal" throughout
(`suzent.core.focal_agent`); user-facing and model-facing text calls it Regent.

It was first shown as SUZENT. Existing installs pick up the new name without a
migration: the pinned title is restored on every `get_or_create_focal_chat()`,
and an untouched `heartbeat.md` or notes skeleton from then is upgraded through
`_PREVIOUS_FOCAL_HEARTBEATS` and `_PREVIOUS_FOCAL_NOTES`. The hidden project
keeps whatever name it was created with.

## Identity and storage

- One chat with the fixed ID `focal-suzent`, created on first use by
  `get_or_create_focal_chat()`. `is_focal_chat()` also accepts a chat whose
  config has `is_focal_agent: true` or `platform: "focal"`.
- It lives in the hidden system project `suzent-focal` (in
  `HIDDEN_PROJECT_SLUGS`), whose folder holds its `heartbeat.md`.
- Its title is pinned to `Regent`; auto-title skips it and
  `get_or_create_focal_chat()` restores the name if it changed.

## Tool policy

`apply_focal_tool_policy()` runs in `chat_processor` before every Focal turn
and overrides whatever the request asked for:

- `tools` is set to `FOCAL_TOOL_NAMES`: agent list/read/stop,
  `FocalDispatchTool`, web search and fetch, memory search and update
  (`MemorySearchTool`, `MemoryUpdateTool`), ask-question, `ReadFileTool`
  (it opens its own notes with it), `SendFileTool`, `FocalBoardTool`,
  `FocalScheduleTool`, and
  `FocalNotesTool`, `FocalMailboxTool`, `FocalMessageTool`, and
  `FocalReactionTool`. The plain
  `AgentSendTool` is not in the set.
- `exact_tools` is on, so neither the builtin floor (`BUILTIN_TOOL_NAMES`:
  file search, skills) nor the ToolSearch pool is added. The Tools tab lists
  `FOCAL_TOOL_NAMES`, which is therefore all Regent has.
- Every other registered tool also goes into `denied_tools`, which the run's
  other checks read.
- The user's code mode setting still applies. It only wraps the read-only tools
  above in `run_code`.
- MCP is disabled, and `cwd` and `sandbox_volumes` are removed: project
  sessions carry their own working directory.
- `permission_mode` is `full_access`, since nothing in the set changes state
  outside Suzent.

Focal-only behavior lives in Focal-only tools, so other agents' schemas never
carry it. They sit together in `suzent.tools.focal`: `FocalDispatchTool`
(`agent_dispatch`, a subclass of `AgentSendTool`), `FocalScheduleTool`
(`schedule_wakeup`, a subclass of `ScheduleTool`), `FocalNotesTool`
(`update_notes`) and
`FocalMailboxTool` (`mailbox`). The two subclasses call their parents' internals, so a change
to `AgentSendTool._deliver` or `ScheduleTool`'s helpers needs a look there too.
`mailbox` lists and reads `mailbox_items`, wrapping contents as outside data,
and its `reroute` calls `route_or_override_mailbox_item(pin_rule=False,
actor="Regent")`: one item to a project or to the user, never a rule, and
never back to Regent, an existing session, or the hidden system projects.
These tools have an empty `group` and are
not deferrable, so no other chat can equip or discover them, and all refuse
any chat that is not the Focal Agent. Their descriptions say "you" rather than
naming the Focal Agent, so nothing Regent reads calls it anything but Regent.

They need runtime names of their own: `is_denied()` resolves a runtime name to
one class through the registry, so a shared `agent_send` would be checked
against whichever class won the mapping.

## Global context

The `inject_focal_context` prompt layer (runtime) adds two parts to Focal
turns only: `focal_rules()`, the fixed text on what Regent is and how it
replies, and the board from `build_focal_board()`.

The board is pinned per conversation, the way core memory is
(`focal_board_pins`, a `CoreMemoryPins` with its own header). The system prompt
keeps the board the conversation started with, so a session changing state no
longer rewrites the prefix and makes the provider re-read Regent's whole
history. `focal_board_reminder_hook`, a global reminder hook, compares the live
board with what Regent last saw and sends the difference as a `# Regent board
update` diff on the next message, after the cached history. Like a core-memory
update, it counts as seen only once it survives the reminder budget. The pin
follows the live board only when nothing cached is lost: a conversation with
no reply yet, a restart, compaction (`forget_focal_board()`), or a diff over
`_MAX_BOARD_DIFF_CHARS` (4,000). A quiet heartbeat that is rolled back out of
history takes its update back too (`rewind_pins_after_rollback()`, which also
covers core memory), so the next turn offers it again. Times on the board are absolute, so a line
changes only when something happened.

The board lists every non-archived project
with its id and slug, up to 10 sessions per project, and each session's tasks.
Sessions come from the project's tasks plus any chat in the project that is
running now, plus the 20 most recent sessions Regent started
(`parent_chat_id`), which may have no task. ACP sessions never do. Sessions
with work waiting on the user sort first, then running ones, and ACP sessions
are marked with their agent. Any other chat with no tasks that is not running
is not listed.

Sessions from `list_chat_states()` show too, so chats the user works in
directly appear even without tasks; only resolved ones are left out. Each
session line carries its board state (a wait is spelled `WAITING ON USER` with
its kind and reason) and the Decision model's one-line summary. Under it,
`User said (<UTC time>): …` gives the last thing the user typed in that chat
themselves (`chat_status.user_words`, clipped to 300 characters). Waiting
sessions sort first, then running ones, then the most recently active.

Each project line ends with one line from that project's `context.md`, read
live by `_project_overview()`: the first line of its Overview section, else its
first line of prose, cut at 160 characters. That gives Regent what each project
is about without a copy that could drift.

## Notes

Regent's notes are the `context.md` of `suzent-focal`, which core memory already
loads as the Context block for any chat in that project. Other chats keep their
project's `context.md` with the file tools; Regent has none, so
`FocalNotesTool` (`update_notes`) edits that file: an exact
`old_text` replacement, an entry added at the end of a `section` (created if
missing), or a plain append, capped at
`MAX_NOTES_CHARS` (8,000, where core memory starts truncating the block). An
edit reaches later turns as a core-memory diff reminder, like any other
context.md change.

With `project` (an id or slug), the same edit goes to that project's own
`context.md` instead, for lasting facts the user tells Regent about one
project; that project's sessions load it as their Context block. Hidden and
archived projects are refused.

`get_or_create_focal_chat()` seeds the file with `DEFAULT_FOCAL_NOTES`, a title
and empty sections, whenever it is missing. An existing file, even an empty
one, is left alone.

Regent has no library: it does no project work, so it produces no deliverables,
and `suzent-focal/` holds only its notes and `heartbeat.md`. Project knowledge
stays in each project's own `context.md`, maintained by that project's
sessions.

`format_core_memory_section()` swaps the "How to update your memory" lines for
the Focal chat: point at `update_notes`, and keep project and task status out,
since the board and its update reminders supply it. The tool's
`session_guidance` says what belongs in the notes.

## Dispatch

Both paths go through `FocalDispatchTool` and the
[agent inbox](./agent-inbox.md).

By default (`include_user_message=True`) the message carries what the user
typed to Regent in this turn, word for word, followed by Regent's own message
as a note: `[The user's own words to Regent]`, the words, then `[Regent's
note]` and the note (`handoff_text()`). The words come from this turn's user
prompts (`deps.turn_start_index` on), with system reminders stripped, so a
turn started by a wake-up or report quotes nothing. Regent turns it off for
work of its own, such as a nudge. The desktop's `parseFocalRequest()`
(`lib/focalAgent.ts`) shows the words as the user's, labelled as passed on by
Regent, and the note under them; the permission reviewer reads the whole brief
as the delegated task. It has no `wait` parameter and refuses
external A2A agents: Regent never holds a turn open on another agent, which
would also hold back the wake-ups and reports queued behind it.

- **Existing session:** `agent_dispatch(agent_id=<chat id>, message=...)`.
  `watch_session()` sets `focal_watching` on the target so Focal hears when it
  finishes.
- **New session:** `agent_dispatch(agent_id="new", project_id=..., title=...,
  task_title=..., message=...)`. It creates
  a chat in the project with `permission_mode: "auto"` (Smart),
  `parent_chat_id` and `spawned_by_focal`, binds an `in_progress` task when
  `task_title` is given, and enqueues the message. The desktop renders that
  first `system_triggered` message as a user message (`focalRequestText`), so
  the session shows what it was asked.
- **New ACP session:** the same call with `acp_agent_id` (from
  `agent_list(status="acp")`, which tells Regent to use `agent_dispatch` rather
  than `agent`). The chat gets `runtime: "acp"` and `acp_agent_id`, so the inbox
  delivers through `run_acp_turn_text()` with the project folder as its
  working directory. Its `permission_mode` is `default`, not `auto`: for ACP,
  `auto` allows every request outright (`acp/permissions.py`), with no reviewer
  behind it. The inbox runs each ACP turn on a background stream, as ACP
  sub-agents do, so opening the session attaches to it and shows any pending
  approval. A request nobody answers fails closed after the broker's timeout.
  If the turn fails before saying anything (the agent isn't signed in, the
  handshake fails), `run_acp_turn_text(errors_out=...)` hands the inbox the
  `RUN_ERROR`, and the reply becomes "The ACP agent could not run this: …".
  Otherwise the empty reply would be dropped and Regent would never hear.
  `task_title` is refused, because an ACP agent can't update Suzent tasks and
  the task would stay `in_progress`, and the heartbeat would flag it as stalled.
  An unknown or uninstalled agent is refused before anything is created.
- **Paired Suzent:** `agent_dispatch(agent_id="peer:...")` goes through the
  peer outbox in `_deliver()`, asynchronously like any other message.

## Hearing back

Six events enqueue an inbox message to `focal-suzent`:

| Event | Source | Inbox `kind` |
|---|---|---|
| A session answers a message Focal sent it | `route_focal_reply()` from the inbox worker; replies over 4,000 characters are truncated | `session_reply_notification` |
| A task becomes blocked on `user` or `error`, or its reason changes | `notify_focal_of_blocked_task()` from `TaskUpdateTool` | `task_blocked_notification` |
| A followed session closes its last open task | `notify_focal_of_finished_session()` from `TaskUpdateTool`, skipped while a Focal request to it is still in flight | `session_finished_notification` |
| A followed session's background turn ends waiting on the user, by the Decision model's judgement | `notify_focal_of_waiting_session()` from `judge_turn()`; skipped when a task of that session already blocks on the user or the session reached Regent in the last 5 minutes | `session_waiting_notification` |
| A followed session's background turn fails | `notify_focal_of_failed_turn()` from `ChatProcessor.process_turn()` with the `RUN_ERROR` message | `session_failed_notification` |
| The user writes something in any tracked chat that concerns other work | `notify_focal_of_user_words()` from `judge_turn()`, when the judgement's `for_regent` is non-empty; the notice quotes the user's words | `user_words_notification` |

Waiting and failure notices are told once per wait or failure:
`chat_status.regent_told` keeps the last one's signature. Only background
turns (no user message) raise them, since the user is in the chat when they
drove the turn. The `for_regent` field rides on the judgement the board
already runs after each turn, so passing the user's words costs no extra model
call; ordinary messages only show in the global context.

Any session may also message Regent itself with `agent_send`
(`_sendable_agent()`), but `agent_read` and `agent_stop` don't reach it: its
conversation spans every project.

A session counts as followed when Focal started it (`parent_chat_id`) or sent
it work (`focal_watching`). Blocked-task notices go to Focal for any session,
but only once the Focal chat exists; they never create it for a user who has
not opened Regent, except for sessions Focal started.

When a woken Focal turn replies, `announce_focal_reply()` also queues a
desktop notification, since the user may not have the chat open.

The global context tells Regent to filter rather than relay: blockers first,
one line each, no restated reports, and the quiet token (`HEARTBEAT_OK`) when a
session's reply or finish needs nothing from the user. A quiet reply is not
rolled back: the event and the reply stay in Regent's history, so it can still
answer what happened. It only reaches nobody: `announce_focal_reply()` skips
the notification, and `_persist_state` finalizes with `count_unread=False`, so
the unread badge stays put. The exceptions are `task_blocked_notification` and
`session_waiting_notification`: if Regent goes quiet on one anyway, the
notification carries the notice text itself. The desktop renders a quiet reply as "Nothing needed from you"
(`lib/quietReply.ts`, mirroring `is_quiet_reply()`).

## Batching and notifications

A session report to Regent is delivered at once; nothing waits for others
that might follow. Reports already queued when one is claimed, as while Regent
was busy with the previous one (`_REGENT_NOTICE_KINDS` in
`core/agent_inbox.py`: replies, finishes, failures, waits, blocked tasks and the
user's words from other chats), are claimed with it and delivered as one turn, with
`REGENT_NOTICES_BATCH` asking for one message: whether anything needs the
user, then Needs you / Done / Failed / Still working. The combined row takes
the kind of any part that waits on the user, so a quiet answer still reaches
them.

Desktop notifications are never held or merged. Every one goes through
`notify_gate.notify()` (Regent's announcements, the Mailbox and the
scheduler call it) and is queued at once, except when the user is already
looking at its subject: the chat it opens, or the Mailbox for a Mailbox
notification. `core/presence.py` keeps that view in memory. The desktop's
`usePresence` posts `POST /presence {chatId}` with the chat id, `"mailbox"`,
or null, at once when the view changes and at most once a minute while its
window is visible, focused and touched within the last minute. A view counts
as on screen for `IN_VIEW_FOR` (2 minutes) after the last report, and nothing
does after a restart.

## Heartbeat

The first `get_or_create_focal_chat()` enables the heartbeat at 30 minutes
and seeds `heartbeat.md` with `DEFAULT_FOCAL_HEARTBEAT`, once
(`focal_heartbeat_initialized`). After that the setting belongs to the user.
A checklist still identical to an earlier built-in one
(`_PREVIOUS_FOCAL_HEARTBEATS`) is upgraded in place; an edited one is never
touched.

To keep a quiet heartbeat free, `should_run_focal_heartbeat()` decides in code
before any model call:

- A user-edited checklist always runs.
- The default checklist runs only when `_heartbeat_findings()` is non-empty
  and its SHA-256 signature differs from `focal_heartbeat_signature`. Findings
  are sessions idle for 30 minutes with open tasks and nothing waiting on the
  user (`STALL_AFTER`), and blockers unanswered for 2 hours
  (`REMIND_BLOCKED_AFTER`), and `UNREAD_SUMMARY_AT` (5) or more unread
  Mailbox notifications newer than `focal_mailbox_summarized_id`. Two more are
  a `review` to-do still open after 3 hours (`REMIND_REVIEW_AFTER`), and having
  no suggested next steps while work has moved on (`suggestions_due()`): a chat
  that isn't running was active after Regent last looked, at least 3 hours ago
  (`SUGGEST_GAP`). `focal_next_steps_looked_at` records a look that found
  nothing, so a quiet stretch costs no model turn.
- A skipped run is recorded as run (`record_skipped_heartbeat()`), so the
  schedule advances a full interval.

The signature is written by `record_focal_heartbeat_done()` only after a
check-in turn succeeds, so a failed or preempted check-in raises the same
findings next time. It also stores the newest summarized Mailbox id in
`focal_mailbox_summarized_id`.

What Suzent itself wants from a check-in stays out of `heartbeat.md`, so it
reaches users who edited theirs. `build_heartbeat_reminder()` adds
`focal_check_in_guidance()` before the checklist: one instruction for finished
work left to review and one for suggesting next steps, each only when
`_heartbeat_findings()` has it. The prompt says the user's checklist wins where
they differ. `focal_heartbeat_raised` keeps the findings already asked about, so
an edited checklist, which runs every time, is not asked again.

Unread Mailbox notifications since the last summary are listed in a
`## Mailbox` section at the end of the board (at most 20, marked as outside
data), so they reach Regent with the next board update. The default
checklist asks Regent to tell the user only what matters and sum the rest up
in one line by kind. Items read in the Mailbox drop out of the count.

Next steps (`core/regent_next_steps.py`, table `regent_next_steps`) come from
`manage_board` with `action="suggest_next_steps"`, which replaces the open ones, takes
at most three, and refuses a title the user dismissed in the last 14 days. They
show for two days, in `nextSteps` of `GET /focal/chats` and under
`## Suggested next steps` on Regent's own board. Starting one posts its title and
reason to Regent's chat as the user's message.

A quiet check-in is rolled back only if it did nothing. `turn_acted()` looks
for any tool call outside the look-up tools (`_OBSERVING_TOOL_NAMES`): a
check-in that dispatched a nudge and then answered `HEARTBEAT_OK` stays in
history, unannounced, so Regent doesn't forget the nudge and send it again.
This holds for every chat's heartbeat, not only Regent's.

## Wake-ups

`schedule_wakeup` creates agent-sourced cron jobs on the Focal chat, at most
20. `kind="reminder"` always notifies; `kind="check"` sets `suppress_ok`, so
the user hears only when there is something to say. Focal wake-ups always run
inside the Focal chat under its own tool policy: there is no isolated variant,
which would run with a full tool set.

## Chat status

Each ordinary project chat (not Regent, sub-agents, chat apps or dreams; see
`is_tracked()` in `core/chat_status.py`) has one of four states. The user owns
only `resolved`; the rest are read from what the chat is doing. Tasks stay the
agent's own bookkeeping and never set the state directly except through the
waits below.

| State | Read from |
|---|---|
| `waiting` | An `ask_question` form held open (`a2ui.pending.chats_waiting()`), a pending tool approval (`config._pending_approvals`), a task `blocked` on `user` or `error`, or the Decision model's read of the last reply |
| `running` | A turn in progress (`running_chat_ids()`) |
| `resolved` | The user resolved it (`POST /chats/{id}/resolved`) |
| `idle` | None of the above |

`chat_state()` decides in that order, except that a held question or approval
beats running (the run is parked on the user), and resolving beats waits read
from tasks or replies.

- **When a turn starts** (not a heartbeat), `begin_turn()` numbers it and
  clears `resolved_at` and the last judgement.
- **After each turn** that is not a heartbeat, failed or was cancelled,
  `schedule_judgement()` runs `judge_turn()` in the background on the
  `decision` role. The answer is parsed strictly (`TurnJudgement`) into
  `waiting_on_user`, a short `reason` and a one-line `summary`, saved in the
  `chat_status` table. A failure or unreadable answer keeps the previous record,
  and a judgement whose turn a newer one has overtaken is dropped.
- **To-dos** (`core/regent_todos.py`, table `todo_items`): the same judgement
  also writes what the user should do next. A turn that waits on them leaves a
  `decide` item; finished work they should see (`to_review`) leaves a `review`
  item while the chat stays `idle`, so it never counts as waiting. A chat has at
  most one open item. Its body is the last display-only surface the turn
  rendered with `render_ui`, or the judgement's `facts` as a key-value list. The
  user's next message or resolving the chat closes it; a background turn that
  leaves nothing new does not. `attach_todos()` puts the item on the chat's row
  in `GET /focal/chats`. Answering sends only text the card showed, since the
  title and options are written by a model from a transcript.
- Both hooks run in `ChatProcessor.process_turn()` and in
  `acp.runtime.stream_acp_turn()`, so chats on an ACP agent are tracked the
  same way.
- Changes emit a `chat_status_changed` bus event.
- `list_chat_states()` lists waiting and running chats of any age, and idle or
  resolved ones active in the last seven days. It queries the projects'
  chats directly (`list_board_chats()`), with no cap on how many it scans. `focal_status()` counts waiting
  chats from it.

## HTTP API

| Route | Purpose |
|---|---|
| `GET /focal` | Create the chat if needed and return `focal_status()`: waiting chats, stalled sessions and auto-running counts, chats per state, per-project and per-chat waiting counts, unread count and last message |
| `GET /focal/chats` | `list_chat_states()` with per-state counts; `?project_id=` narrows it to one project, and `?chat_id=` returns that one chat however long it has been quiet |
| `POST /focal/todos/{id}/answer` | Body `{"option": index}`: send that option to the to-do's chat as the user's reply; `409` when it is already closed or the chat is busy |
| `POST /focal/todos/{id}/dismiss` | Take the to-do off the panel without a reply |
| `POST /focal/next-steps/{id}/start` | Send a suggested next step to Regent as the user's message; `409` when it is already closed or Regent is busy |
| `POST /focal/next-steps/{id}/dismiss` | Turn a suggested next step down |
| `POST /chats/{id}/resolved` | Body `{"resolved": bool}`: resolve the chat for the user, or reopen it |
| `GET /focal/panel` | The fixed tool list and scheduled wake-ups, for the Tools tab |
| `DELETE /focal/wakeups/{job_id}` | Cancel one of Focal's own wake-ups; any other job id is refused |

## Desktop

- `FocalAgentCard` at the top of the sidebar, fed by `useFocalStatus`.
- `FocalAgentCard` sits above the sidebar's navigation, like a pinned contact.
- On the Focal chat the sidebar card becomes a profile (`regent-card-hero`):
  the flat mark gives way to a 56px `RegentCube` that grows in, and `ChatList`
  marks the navigation and project sections `regent-dimmed` (they return to
  full strength on hover or focus).
- The header keeps its single `h-12` row and every icon in place.
  `ConversationIdentity` renders `LiveRegentIdentity`: "SUZENT Regent" and a
  pill for working, waiting or stalled. While the left sidebar is collapsed,
  `LiveRegentLogo` replaces the `SuzentLogo` in the sidebar trigger slot, so the
  cube appears exactly where the logo was. Both read "working" from the chat's
  own stream as well as from status (`components/regent/RegentHeader.tsx`).
- Regent's replies are signed with its mark (`AssistantMessage`'s `regent`):
  a compact `RegentMark` and name sit above the bubbles, with thinking dots
  while it works. Past replies keep the same quiet identity.
- `FocalBriefing` is only the greeting on an empty chat; the header carries the
  name and what waits on the user.
- Regent has two marks in `components/regent/`: `RegentMark`, the flat Suzent
  head under a floating circlet, for the sidebar row and reply badges; and `RegentCube`, the
  greeting cube wearing the circlet, for the open profile and the header's logo
  slot. Both take a `RegentState` from
  `regentState()`: `working` while Regent runs (cube turns, eyes scan, circlet
  lifts), `waiting` when something waits on the user (gem pulses orange), else
  `idle`. `useRegentNod()` replays a one-off nod when a new message arrives.
  All of it stops under `prefers-reduced-motion`.
- The Tasks panel on the Focal chat shows the all-projects board grouped by
  session, with a remembered project filter.
- The Tools tab shows `FocalToolsPanel` instead of the tool picker, and the
  input hides the folder and attachment controls.


## Conversation delivery

Regent can use `send_message(messages=[...])` to send 1–4 separate bubbles
(up to 4,000 characters each), then continue its turn. Its final text remains
an ordinary reply; session guidance tells it not to repeat already delivered
messages. `react_to_message(emoji=...)` sets one of eight supported reactions on
the user message for the current turn. An empty emoji removes that reaction.
Runtime-only wake-ups cannot react to an earlier user message.

Both tools are Regent-only and return validated `ToolResult` envelopes with
`regent_messages` or `regent_reaction` metadata. Delivery uses the existing
`TOOL_CALL_RESULT` stream and persisted tool-return history, so reload and
recovery share the same source of truth. The React conversation view renders
successful sends as separate bubbles and reactions beneath the user message;
failed calls stay visible in the activity rail. Tool call IDs deduplicate
replayed deliveries. The original parts remain in storage and model history.

Regent's text stays visible when activity folds at the end of a turn. The UI
uses a compact identity and thinking dots, light/dark bubble styles, and an
accessible reaction label. Completed work duration shares the identity row and
expands on demand; long answers retain bubbles with restrained heading sizes. Desktop notifications remain once per turn, with
sent messages used as a fallback preview when final text is empty. The stream
parser also includes sent messages in text collected for background replies.
