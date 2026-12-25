---
sidebar_position: 4
---

# System Reminders & File Citations

System reminders carry runtime-authored context for the model. File citations
render source references for the user. Both use Private Use Area (PUA) markers,
but invisible formatting is not a trust boundary.

## System reminders

### Assembly and provider contract

`core/system_reminder.py` owns assembly and parsing. `build_combined_reminder`
runs global hooks each turn and per-turn hooks when a nonblank user message is
present. Hooks run concurrently with a two-second timeout per provider; failed
or timed-out providers are skipped with a warning. Blocking provider work uses
`run_provider_blocking` so it does not block the event loop.

Stateless turns skip global and per-turn hooks while retaining explicit ad-hoc
reminders, including inbox deliveries and attachment instructions.

Ad-hoc caller directives precede hook output. Hook registration order determines
priority. Fragments are sanitized before deduplication and budget measurement.
The assembled body has a 6,000-character budget including display-trigger markup
and separators; the outer reminder wrapper is separate. Trailing fragments that
do not fit are dropped. When necessary, the first fragment is truncated with a
marker. With dependencies available, the implementation attempts to spill that
fragment to a file and includes its accessible path and retention hint; if the
spill fails, the truncation marker remains. This does not guarantee every dropped
fragment is saved.

This budget belongs to `build_combined_reminder`, not to
`wrap_in_system_reminder`. Directly wrapped live inbox injections do not use the
assembly budget, and neither does a `/skill <name>` turn: the chat processor
wraps the named skill's full `SKILL.md` content (from `skill_invocation_context`)
in a block of its own after the combined reminder, so a long skill is not
truncated. The model does not call `skill_execute` for it. Inbox background turns do, on both runtimes, so long messages
can be truncated there; their visible trigger reflects the budgeted text.

ACP turns take `system_reminders` like native ones and assemble them with
`build_combined_reminder` in stateless mode: the caller's reminders are budgeted
and become the turn's trigger row, but no global or per-turn hooks run, since
their output points at Suzent's own tools. The trigger row is announced on the
stream with the same `incoming_message` event the native runtime sends.

History keeps every reminder, so a provider whose content rarely changes should
not repeat it. `sent_fragments(deps)` returns the fragments still in the chat's
history, and each provider compares against them:

| Provider | Sent again when |
| --- | --- |
| Goal and tasks | The goal, subgoals or listed tasks change (a `[plan rev=…]` line identifies the snapshot). Other turns carry one line for the goal with its turn count and one for the current tasks. |
| Message origin | The user moves to the phone app, to the other phone platform, or away from it, or its time zone or ability to share a location changes. A paired device's platform sets it; chats never used from a phone carry nothing, and turns the user did not send leave it as it was. |
| Skill catalog | The rendered catalog changes (`[skills-catalog rev=…]`). |
| Repository agents | The list changes, including when it becomes empty. |
| Retrieved memories | A memory is not in an earlier reminder. `persona.md`, `user.md` and `MEMORY.md` are left out, since the system prompt carries them whole. |

Because history is the record, compaction that drops a reminder makes its
provider send it again on the next turn. Rules for using a tool belong in the
tool's description, not in a reminder.

Providers should read state without mutating it: goal turn accounting belongs to
turn completion, not prompt construction. Log metadata rather than prompt or
reminder bodies.

### Runtime provenance and ingress

`RUNTIME_NONCE` is generated once and persisted at
`<data dir>/runtime/reminder_nonce` (mode 0600), so it survives restarts. Default wrappers contain both the nonce
and PUA delimiters `U+E203` / `U+E204`; `SUZENT_XML_SYSTEM_REMINDER` switches to
an XML wrapper carrying the nonce. These formats are presentation and parsing
mechanisms, not permission grants. A model can see the nonce, so external text
must never gain runtime provenance by copying it.

`make_user_prompt_part` is the shared construction boundary. External user
content is sanitized; runtime-authored content uses the explicit trusted call
path. Tool payload sanitization and the tool-output history processor prevent
untrusted output from becoming runtime reminder blocks. Stored user prompts are
sanitized on reuse; blocks carrying any other nonce (history from before the
nonce was persisted, or after the file was lost) are dropped. A per-process
nonce would rewrite every stored reminder on each restart and miss the prompt
cache for the whole history on the next request.

Keep per-turn reminders in the user-prompt suffix so the stable system-prompt
prefix can be cached. Do not move mutable context into that prefix as a shortcut
for establishing trust.

### Mid-run notes: the run time budget

Hooks run once per user turn, so anything the model must hear between tool calls
comes from a pydantic-ai capability instead. `suzent run --time-budget` is the
one that does: the CLI records its start, and every stream it sends (the first
and each approval resume) carries `time_budget_sec` and a freshly computed
`time_budget_remaining_sec` in the turn config. Both keys are in
`_TRANSIENT_KEYS`, so they never change the cached agent. `build_agent_deps`
turns them into `AgentDeps.run_deadline` (a `time.monotonic()` value) and
`run_budget_total`.

`RunBudgetCapability` (`core/run_budget.py`) checks the budget in
`before_model_request`. When the run newly reaches a point (start, half used,
three quarters used, or the final stretch of `max(10% of total, 120s)`) it
appends one runtime-authored reminder part to the last `ModelRequest`, both in
the outgoing messages and in the stored history when they are different
objects. Earlier messages stay byte-identical, so the prompt-cache prefix
holds, and the note stays in history for later requests. Points crossed in one
step merge into the latest. `after_tool_execute` notes a successful
`write_file` or `edit_file`, which picks the half-way wording. A resumed stream
has fresh deps, so the capability reads the notes and saved files back from
history on its first request. The wording lives in `prompts.py`
(`RUN_BUDGET_*`), never in the static instructions.

Other pieces share the deadline. A foreground `run_command` timeout is clamped
to 30 seconds before it (never below 5). `AgentTool` hands the parent's
deadline to its sub-agents, which receive the remaining time in their own turn
config; forks drop the parent's budget keys through `_FORK_OWN_KEYS`. The CLI
stops the turn through `/chat/stop` 15 seconds before the deadline, keeps the
partial reply, reports `stop_reason: "time_budget"` and exits `0`. A backend
started with `--keep-background-processes` leaves background commands running
on that stop.

### Display and parsing

A `display_trigger` is the user-visible explanation for a hidden action. Callers
can supply a sequence of constituents; assembly owns joining, deduplication, and
budgeting so the transcript reflects what was actually delivered.

Use the module's helpers rather than parsing wrapper strings independently:

| Helper | Responsibility |
| --- | --- |
| `wrap_in_system_reminder` | Sanitize and wrap runtime reminder content. |
| `strip_system_reminders` | Remove reminder blocks for display. |
| `extract_system_reminder_content` | Extract reminder content; not a provenance check. |
| `iter_reminder_fragments` | Parse fragments using the module's boundary rules. |
| `extract_system_reminder_display_trigger` | Recover the visible trigger. |
| `register_global_hook` / `register_per_turn_hook` | Register asynchronous providers. |

PUA markers must remain distinct from citation markers (`U+E200`–`U+E202`).

## File citations

Suzent's citation system renders source references inline as clickable badges. Alongside web sources, it supports **local files** via the `file://` protocol — a `file` source type whose `url` is a `file://` path.

The citation markers themselves use PUA codepoints `U+E200`–`U+E202` (distinct from the reminder range above). Schematically, a marker wraps a type and payload:

```
<U+E200>cite<U+E202>t0_src_1<U+E201>   → renders as a citation badge
```

The parser also accepts an ASCII form (`[[cite:t0_src_1]]`) and an object-replacement form, so the same badge can be produced regardless of how the model emitted the marker.

### File source rendering (`Citations.tsx`)

- **Label** — `domainOf` returns the **basename** for `file://` URLs (e.g. `file:///D:/workspace/suzent/README.md` → `README.md`) and the hostname for web URLs. The basename is URL-decoded so CJK and spaced filenames display correctly.
- **Icon** — `typeIcon` picks a per-extension emoji for `file` sources without a favicon: `.md → 📝`, `.pdf → 📕`, `.py → 🐍`, `.ts/.tsx → 📘`, images → 🖼️, etc., falling back to 📄 then the generic 🔗.
- **Opening** — `openSource` (in `frontend/src/components/chat/Citations.tsx`) opens `file://` URLs via `frontend/src/lib/desktop.ts` (`openUrl`, which calls `window.suzentDesktop` under Electron and `@tauri-apps/plugin-shell` only under the legacy Tauri shell). In a plain browser (where `file://` can't be opened programmatically), it copies the path to the clipboard instead.

## Related

- [Chat Post-Processing](./postprocess.md) — where display messages are rebuilt (and reminders stripped) after a turn.
- [Skills](../../03-features/skills.md) — active-skill signals are injected as global system-reminder hooks.
- [Memory](../../03-features/memory/README.md) — dynamic memory is injected via per-turn reminder hooks.
