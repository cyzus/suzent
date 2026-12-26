---
sidebar_position: 1
title: Tool system
---

# Tool system

This page is for contributors. For what tools do from a user's point of view, see
[Tools](../../03-features/tools/README.md).

Tools extend the agent's capabilities, allowing it to interact with the filesystem, web, memory, social platforms, and more. Each tool is a function owned by a named capability in the centralized registry.

## Architecture

Suzent uses [pydantic-ai](https://ai.pydantic.dev/) for its agent framework. Registry classes provide metadata and typed functions. Selected functions are bundled into Pydantic AI capabilities; tools that need per-request state receive it through `RunContext[AgentDeps]`.

```
Agent
 ├── capabilities
 │    ├── ToolErrorCapability / ProcessHistory (sanitizer, compaction)
 │    ├── ToolSearch()                                     ← native deferred-tool discovery
 │    ├── ToolDenyCapability                               ← per-chat deny + always_deny filter
 │    └── RegisteredToolCapability (Filesystem, Shell, Web, ...)
 ├── tools: [..., PydanticTool(..., defer_loading=True)]   ← standalone & deferred tools
 ├── toolsets: [MCPServerStdio(...), ...]                  ← MCP servers
 └── deps_type: AgentDeps                                  ← shared context
```

The configuration API exposes the same capability catalog to the frontend,
including capability descriptions and each tool's display name, description,
runtime function name, and approval requirement. Capability headers toggle a
whole category, while every tool remains independently selectable.

### Deferred (AI-Activated) Tools

Not all tools need to be loaded at session start. In `src/suzent/agent_manager.py`,
`create_agent` registers all remaining deferrable tools via
`get_deferred_tool_functions(...)` as `PydanticTool(..., defer_loading=True)`
(`src/suzent/tools/registry.py`) and attaches pydantic-ai's native `ToolSearch()`
capability. Where a model provider supports native server-side tool search,
pydantic-ai uses it directly; otherwise `ToolSearch()` exposes a local
`search_tools` fallback tool so the model can discover and load deferred tools
on demand mid-conversation.

Each deferred `PydanticTool` also attaches a `prepare` hook that hides tools
marked `always_deny` in `tool_approval_policy` or explicitly suppressed by the
user for that chat (`get_suppressed_tools`). Tools opt out of deferral by
setting `deferrable = False` on their class (for example `SocialMessageTool`,
`RunCommandTool`, `StartCommandTool`, `SkillDraftTool`, `VaultHistoryTool`,
`RegentSendTool`, and
Focal-only tools — tools that should never appear in the searchable deferred
pool). Runs that pass `exact_tools=True` skip both the builtin floor and the
deferred search pool.

Because such a run can never load a tool outside its named set, `create_agent`
also passes that set to the prompt as `closed_tool_set`, and sections that only
describe missing tools are left out: Tool Discovery always, Citation Rules without a tool that emits source ids
(`WebSearchTool`, `WebpageTool`, `AgentTool`, `AgentReadTool`), the model list
without `AgentTool` or `FocalDispatchTool`, and core memory without a memory
tool. In an open tool set these sections stay unconditional, since any of those
tools can still arrive through tool search.

### Denied tools

Unchecking a tool only demotes it to the search pool. A chat's `denied_tools` config (registry class names, written by the picker's deny button) removes a tool outright. `create_agent` drops denied names from the equipped list and the deferred pool, and adds `ToolDenyCapability` (`tools/capability.py`), whose `prepare_tools` hook filters every function tool definition each step. pydantic-ai wraps `ToolSearch` outside `prepare_tools`, so a definition removed there is not offered, not executable and not in the search corpus, and the hook sees MCP tools as well as ours.

The same hook also honours `always_deny` in the session `tool_approval_policy`, which previously had no effect on an equipped tool that needs no approval. Names are matched by class name, runtime name and legacy shell aliases. Builtins are never denied. Sub-agents inherit their parent's `denied_tools`, and the list is persisted on the child chat so a resumed turn cannot regain the tool. An ACP sub-agent brings its own tools, which this list cannot reach, so `_run_subagent` refuses to start one while the parent has any denied tools. The list is per chat: the frontend keeps it out of the settings a new chat inherits.

### AgentDeps

All per-session context lives in a single `AgentDeps` dataclass, injected into every tool that needs it:

```python
@dataclass
class AgentDeps:
    chat_id: str                  # Current conversation ID
    user_id: str                  # Current user
    sandbox_enabled: bool         # Whether sandbox mode is active
    workspace_root: str           # Root path for file operations
    path_resolver: PathResolver   # Resolves relative paths safely
    memory_manager: MemoryManager # Long-term memory system
    channel_manager: Any          # Social messaging channels
    skill_manager: Any            # User-defined skills
    a2ui_queue: asyncio.Queue     # Canvas UI event queue (render_ui)
    base_tool_names: frozenset    # User-selected tools for this session (guards deferred-tool suppression)
    # ... plus HITL fields (see Human-in-the-Loop doc)
```

Tools that are **stateless** (e.g. `web_search`, `webpage_fetch`) omit `RunContext` entirely — they're plain functions with no dependency injection.

## Available Tools

### Web & Search

| Tool | Function | Context | Description |
|------|----------|---------|-------------|
| WebSearchTool | `web_search` | — | Web search via SearXNG or DuckDuckGo |
| WebpageTool | `webpage_fetch` | — | Fetch and extract webpage content as markdown |
| BrowsingTool | `browser_action` | — | Control the built-in, managed or extension browser. Only `run_js` asks. |
| DesktopTool | `desktop` | — | Optional. Host-only agent-desktop CLI. Registered by the `desktop` plugin, which is off by default. Reads are allowed; mutations ask. |

### Filesystem

| Tool | Function | Context | HITL | Description |
|------|----------|---------|------|-------------|
| ReadFileTool | `read_file` | PathResolver | — | Read file contents (text, PDF, DOCX, images via OCR) |
| WriteFileTool | `write_file` | PathResolver | **Yes** | Create or overwrite files |
| EditFileTool | `edit_file` | PathResolver | **Yes** | Find-and-replace text in files |
| GlobTool | `glob_search` | PathResolver | — | Find files matching glob patterns |
| GrepTool | `grep_search` | PathResolver | — | Search file contents with regex |

### Shell

| Tool | Function | Context | HITL | Description |
|------|----------|---------|------|-------------|
| RunCommandTool | `run_command` | Sandbox config | **Yes** | Return quick output or yield a running process ID after 10 seconds |
| StartCommandTool | `start_command` | Sandbox config | **Yes** | Start a long-running background command |
| CheckCommandTool | `check_command` | Process registry | **Yes** | Read incremental output and command status |
| StopCommandTool | `stop_command` | Process registry | **Yes** | Stop a background command and clean up resources |
| RestartSuzentTool | `restart_suzent` | — | **Yes** | Request a backend restart after configuration or code changes |

### Tasks, Goals & Memory

| Tool | Function | Context | Description |
|------|----------|---------|-------------|
| GoalTool | `manage_goal` | chat_id | Create, pause, resume, clear, inspect, and track subgoals for a durable goal (`src/suzent/tools/tasks/goal_tool.py`) |
| TaskCreateTool | `create_tasks` | project_id | Create checklist steps for the current chat, or durable project tasks with dependencies (`src/suzent/tools/tasks/task_create_tool.py`) |
| TaskUpdateTool | `update_task` | project_id | Update one or more steps or tasks: status, assignee, wait reasons, dependencies, or completion results (`src/suzent/tools/tasks/task_update_tool.py`) |
| TaskListTool | `list_tasks` | project_id | List project tasks with optional status and assignee filters (`src/suzent/tools/tasks/task_list_tool.py`) |
| ScheduleTool | `schedule_task` | chat_id | Create, list, update, or cancel scheduled turns in the current conversation |
| MemorySearchTool | `memory_search` | MemoryManager | Semantic search over long-term memory |
| MemoryUpdateTool | `memory_update` | MemoryManager | Remember, correct or retract a fact the user stated |
| SessionSearchTool | `session_search` | chat_id | Search past conversations and retrieve matching snippets |
| SkillDraftTool | `skill_draft` | Skills | Write a new skill, switched off, into the vault (memory tidy-up only; `deferrable = False`) |
| VaultHistoryTool | `vault_history` | MemoryManager | Inspect and commit memory vault git history (sandbox/no-git fallback; `deferrable = False`) |

### Canvas & UI

| Tool | Function | Context | Description |
|------|----------|---------|-------------|
| RenderUITool | `render_ui` | a2ui_queue | Render interactive UI surfaces (tables, forms, cards, buttons) in the sidebar canvas or inline in chat |
| AskQuestionTool | `ask_question` | a2ui_queue | Builtin. Pause execution to ask the user a focused question inline |

See [Canvas (A2UI)](./canvas.md) for full documentation.

### Creative, Social & Output

| Tool | Function | Context | HITL | Description |
|------|----------|---------|------|-------------|
| SendFileTool | `send_file` | ChannelManager, PathResolver | — | Builtin. Deliver workspace files to the user in the current conversation |
| SocialMessageTool | `social_message` | ChannelManager | **Yes** (sends only) | Send messages to Telegram, Discord, Slack, Feishu |
| ImageGenerationTool | `generate_image` | PathResolver | **Yes** | Generate new images from text prompts |
| ImageEditTool | `edit_image` | PathResolver | **Yes** | Edit existing images using instructions, references, or a mask |
| VideoGenerationTool | `generate_video` | PathResolver | **Yes** | Generate a video from text or a reference image and return a job ID |
| VideoStatusTool | `check_video` | PathResolver | — | Check a video generation job and save the completed video |
| VisualAnalysisTool | `analyze_visual` | PathResolver | — | Analyze images or videos with a vision-capable model |
| SpeakTool | `speak` | — | — | Text-to-speech output |
| SkillTool | `skill_execute` | SkillManager | — | Builtin. Execute user-defined skills |

### Agent, Orchestration & Focal

| Tool | Function | Context | Description |
|------|----------|---------|-------------|
| AgentTool | `agent` | chat_id | Start a bounded sub-agent in the foreground or background |
| AgentListTool | `agent_list` | chat_id | List local project sessions and paired remote Suzent agents |
| AgentReadTool | `agent_read` | chat_id | Read one accessible agent's bounded visible transcript |
| AgentSendTool | `agent_send` | chat_id | Persist a message and wake another agent-backed session |
| AgentStopTool | `agent_stop` | chat_id | Stop one accessible active agent |
| RegentSendTool | `regent_send` | chat_id | Send a message to the Focal Agent (`deferrable = False`) |
| FocalDispatchTool | `agent_dispatch` | chat_id | Focal-only (`deferrable = False`). Dispatch work to or message an agent session |
| FocalScheduleTool | `schedule_wakeup` | chat_id | Focal-only (`deferrable = False`). Schedule Focal wake-ups and reminders |
| FocalNotesTool | `update_notes` | chat_id | Focal-only (`deferrable = False`). Update Focal working notes |
| FocalMailboxTool | `mailbox` | chat_id | Focal-only (`deferrable = False`). Manage Focal mailbox items |
| FocalMessageTool | `send_message` | chat_id | Focal-only (`deferrable = False`). Post a message into the Focal conversation |
| FocalReactionTool | `react_to_message` | chat_id | Focal-only (`deferrable = False`). React to a message in the Focal conversation |

The lifecycle tools are intentionally separate instead of using one action-heavy
management schema. `agent_list` defaults to active tasks and caps results at 20;
recent results cap at 50. Agent IDs are stable chat IDs. Access is inferred from
the current project for local sessions; paired devices use stable `peer:`
addresses. Callers do not pass parent chat or project identifiers.
`agent_read` applies an internal transcript budget and returns the newest visible
messages when a conversation is large. `agent_send` takes `agent_id`, `message`,
and `wait: bool = False`: by default it writes to the durable agent inbox,
returns once the message is queued, and a background dispatcher wakes the target
session; when `wait=True` (local agents only), it waits for the target agent's
reply and returns it directly as the tool result.
Paired Suzent backends appear as `peer:<peer_id>` agents and use the same tool
schemas; their messages remain durable while the peer is temporarily offline.
Selecting `AgentTool` automatically equips these lifecycle operations as its
management dependencies. Sub-agents themselves cannot use the lifecycle tools,
which prevents unbounded recursive orchestration.

See [Agent Communication](./agent-inbox.md) for inbox delivery,
idempotency, and cross-device boundaries.

**HITL** = Requires human approval before execution. See [Human-in-the-Loop](../../03-features/tools/human-in-the-loop.md).

## Tool Details

### `web_search`

Performs web searches using SearXNG (self-hosted, privacy-focused) with automatic fallback to DuckDuckGo.

**Parameters:**
- `query` (required): Search query string
- `categories`: Search category — `general`, `news`, `images`, `videos`
- `max_results`: Max results to return (default 10, max 20)
- `time_range`: Time filter — `day`, `week`, `month`, `year`
- `page`: Pagination (default 1)

**Configuration:** Set `SEARXNG_BASE_URL` in `.env` for SearXNG. Without it, falls back to DuckDuckGo.

### Shell capability

Executes shell commands in a secure environment. Runs inside an isolated Docker container when sandbox mode is enabled, or on the host when disabled.

**Parameters:**
- `content` (required): Shell command to execute
- `run_command`: run bounded work synchronously with an optional timeout
- `start_command`: start a long-running command and return a command ID
- `check_command`: read incremental output and check completion
- `stop_command`: terminate the command and its process tree

Background commands continue after the agent finishes a turn. While the backend
is running, command completion or failure sends a durable inbox message to the
owning agent: an active turn receives the result in place, and an idle agent
starts a new background turn. Results include the exit code and the last 8,000
characters of output. `check_command` remains available for retained output.
A completed result already read by `check_command`, or a command explicitly
stopped with `stop_command` or the sidebar, does not trigger another wakeup.

The **Background tasks** sidebar combines sub-agents and Shell commands. It shows
live status, recent command output, exit codes, and stop controls. Command tracking
and recent sidebar history are in memory; they are not restored after a backend
restart. Once queued, completion messages use the existing durable agent inbox.

All four operations belong to the Shell capability and can be enabled separately.
Selecting a capability header in the frontend toggles every tool in that capability.
Existing `ShellTool`, `BashTool`, or `ProcessTool` selections are expanded to all
four operations during migration.

**Storage paths** (available in both modes):
- `/persistence` — Private storage, persists across sessions (current chat only)
- `/shared` — Shared storage, accessible by all chats

**Permission controlled** — execution is evaluated by the active permission mode,
shell policy, and persisted rules. It may run, be denied, or show backend-provided
approval actions.

### `read_file`

Reads file content with format-aware extraction.

**Supported formats:**
- Text files: `.txt`, `.py`, `.js`, `.json`, `.md`, `.csv`, etc.
- Documents: `.pdf`, `.docx`, `.xlsx`, `.pptx` (converted to markdown)
- Images: `.jpg`, `.png` (OCR text extraction)

**Parameters:**
- `file_path` (required): Path to the file
- `offset`: Line number to start from (0-indexed)
- `limit`: Number of lines to read

### `write_file` / `edit_file`

File creation and modification tools.

- `write_file`: Creates or overwrites a file. Creates parent directories automatically.
- `edit_file`: Find-and-replace within a file. Supports `replace_all` for bulk replacements.

Both are **permission controlled**. Default mode asks before writes, Auto mode
allows deterministic low-risk edits or escalates unresolved cases, and Full
Access removes ordinary approval prompts while preserving hard path and deny
checks.

### `glob_search` / `grep_search`

Filesystem search tools.

- `glob_search(pattern, path)`: Find files matching glob patterns (e.g. `**/*.py`)
- `grep_search(pattern, path, include, case_insensitive, context_lines)`: Regex search through file contents

### Tasks & goals (`manage_goal`, `create_tasks`, `update_task`, `list_tasks`)

Task and goal tracking lives in `src/suzent/tools/tasks/` under `ToolCapability.TASKS`:

- `GoalTool` (`manage_goal`): Manages a chat's durable goal across turns (`action` in `set`, `pause`, `resume`, `clear`, `status`, `subgoal`), including optional `max_turns` for multi-turn continuation.
- `TaskCreateTool` (`create_tasks`): Creates items of one of two kinds, stored together in `tasks`. A `step` (the default) is an item on the current chat's checklist; new steps replace that chat's previous ones unless `keep_steps` is set. A `task` is durable project work and can carry `blocks` / `blocked_by`, or `after` to depend on earlier items in the same call. `list_tasks()` in the database layer leaves steps out unless the caller passes `steps_for_chat`, so steps never hold a goal open, reach the project board, or notify Regent.
- `TaskUpdateTool` (`update_task`): Takes a list of `updates`, checked together before any is saved. Each changes an item's `status` (`pending`, `in_progress`, `blocked`, `completed`, `cancelled`), `assignee`, explicit wait metadata (`waiting_kind`, `waiting_reason`, `next_action`), dependencies, or completion results (`result_summary`, `result_path`). A step becomes a task when it is set to `blocked` or given `kind='task'`.
- `TaskListTool` (`list_tasks`): Lists project tasks with optional `status` and `assignee` filters and returns structured `TaskListMetadata`.

### `memory_search` / `memory_update`

Long-term memory tools. See [Memory](../../03-features/memory/README.md) for the full memory architecture.

- `memory_search(query, limit)`: Semantic similarity search over archived memories
- `memory_update(fact, retract, retract_as, kind, outcome, source, category, horizon)`: Record what the user states directly. `fact` writes a candidate for the dream; `retract` takes a claim back (`retract_as=wrong` also adds it to the rejected list, `outdated` only hides it); both together are a correction. `kind=experience` needs `outcome` and `kind=world` needs `source`. See [Memory Architecture](./memory-architecture.md#memory_update-the-explicit-path).

### `send_file`

Hands up to 10 finished files to the user in the current conversation. Each path goes
through the chat's `PathResolver`, so only files the conversation may read can be sent.
In a social conversation (`deps.social_context` has `platform` and `target_id`) every file
is sent with `ChannelManager.send_file`, dispatched onto the channel's event loop, with the
caption on the first file only. Each channel driver owns its platform's differences: the
tool checks the driver's `max_file_bytes` before uploading and reports a driver with
`supports_files = False` (WeChat today) as unsupported, and the driver's `send_file` does
the upload itself (Slack threads, Feishu image and file keys, and so on). A new channel
needs no change to the tool.
Elsewhere nothing is sent. `saved_paths` holds virtual paths (`to_virtual_path`, falling
back to the host path), because the desktop and phone load them back through the
resolver. It is what the desktop chat renders
(images and video in the gallery, other files as `SentFileCard`) and what the mobile chat
load turns into media ids. The result also carries `delivered_paths` and, for channels,
`failed` with a reason per file. It is builtin and needs no approval because it never
reaches anyone but the person already in the conversation; sending elsewhere is
`social_message`.

### `social_message`

Send messages to social platforms or list available contacts.

- Listing contacts (`list_contacts=True`) does **not** require approval
- Sending messages **requires approval**

See [Social Messaging](../../05-chat-apps/README.md) for platform setup.

### `browser_action`

Control your existing Chrome/Edge tabs and logins through the Suzent browser extension, or use a managed Playwright browser with optional persistent profiles. Direct CDP attachment remains an advanced option. All modes use the native tool; MCP is optional. See [Browser](../../03-features/tools/browser.md) for extension installation, pairing, tab selection, and snapshot pagination.

**Commands:** `tabs`, `select_tab`, `open`, `snapshot`, `click`, `dblclick`, `hover`, `fill`, `type`, `scroll`, `back`, `forward`, `reload`, `refresh`, `press`, `click_coords`, `new_tab`, `close_tab`, `batch`, `run_js`

`new_tab` and `close_tab` work in the built-in and managed browsers; the extension refuses them (`BrowserBridge.manages_tabs`). In the built-in browser the user's tab bar is authoritative: picking, opening or closing a tab there emits a `selected` bridge event, and `BridgeSession` moves the agent to that tab and drops its refs.

Page-changing commands return a fresh snapshot with their result. `batch` runs up to 20 steps written as `"<command> <arguments>"` (for example `"fill @g1e2 Ada Lovelace"`), stops at the first failure, and returns one snapshot at the end. It cannot contain `snapshot`, `batch` or `run_js`.

`run_js` is the only command that needs approval. The tool keeps `requires_approval = False` and raises `ApprovalRequired` for `run_js` alone, so other commands never pause the run. The call carries `site`, which must be the page's exact origin (`site_origin()`; `invalid_call_reason` refuses anything else). That keeps remembered rules exact: `remember_as` stores `exact_input` `{"command": "run_js", "site": ...}`, and Settings → Browser lists and edits the same global rules through `/permissions/rules`. `is_readonly_call` is true for every other command.

The code is the body of an async function. `script.py` wraps it behind a top-level `if (location.origin !== site) throw` statement and evaluates the whole script with `Runtime.evaluate` (`awaitPromise`, `returnByValue`, a 15 s `timeout` and a matching `Promise.race`). It runs on all three backends: the bridges' CDP relay, and a CDP session for Playwright. Because a top-level throw ends the script, code that closes the wrapper early to add its own statements still never runs on another origin. Results are JSON, truncated to 10,000 characters.

### `speak`

Text-to-speech output. Converts text to audio and plays it.

### `skill_execute`

Execute user-defined skills. See [Skills](../../03-features/skills.md).

### `ToolSearch` (`search_tools` fallback)

Deferred tool discovery is provided by pydantic-ai's `ToolSearch()` capability
attached in `src/suzent/agent_manager.py`, paired with
`PydanticTool(..., defer_loading=True)` wrappers from
`src/suzent/tools/registry.py`.

- Providers with native tool search resolve deferred tools server-side.
- Providers without native tool search receive pydantic-ai's local `search_tools`
  keyword-search tool automatically.
- Tools with `deferrable = False` are never registered with `defer_loading=True`
  and stay out of the discovery pool.
- Tools denied in `denied_tools`, marked `always_deny`, or suppressed for the
  chat are filtered out before discovery and execution.

## Configuring Tools

### Default Tools

The default selection is `default_tools` in `src/suzent/config/model.py`.

### Custom Tool Selection

Specify tools in the agent configuration:

```python
config = {
    "model": "gemini/gemini-2.5-pro",
    "tools": [
        "WebSearchTool",
        "GoalTool",
        "ReadFileTool",
        "RunCommandTool",
        "MemorySearchTool",
    ]
}
```

Tool names use the class-name registry key (e.g. `"WebSearchTool"`) for backward compatibility with existing configs.

## Creating Custom Tools

First check that a tool is really needed: see
[Before adding an agent tool](../contributing/development-guide.md#before-adding-an-agent-tool).

To add a new built-in tool:

1. **Subclass `Tool`** (`src/suzent/tools/base.py`) in an appropriate module under `src/suzent/tools/` and implement `forward()`:

```python
from pydantic_ai import RunContext
from suzent.core.agent_deps import AgentDeps
from suzent.tools.base import Tool, ToolCapability, ToolResult

class MyTool(Tool):
    name = "MyTool"
    tool_name = "my_tool"
    group = ToolCapability.WEB
    requires_approval = False

    async def forward(
        self,
        ctx: RunContext[AgentDeps],  # omit if stateless
        param1: str,
        param2: int = 10,
    ) -> ToolResult:
        """Short description of what this tool does.

        Args:
            param1: Description of param1.
            param2: Description of param2.
        """
        return ToolResult.success_result(f"Result: {param1}")
```

2. **Register it** in `_all_tool_classes()` in `src/suzent/tools/registry.py` (append the class to the `builtin` tuple). The registry wraps `forward()` automatically with output truncation/spill handling, docstring fallback, and `PydanticTool` approval or `defer_loading` wrappers. (Plugin tools instead register via `ctx.register_tool(...)` and are merged automatically by `_plugin_tool_classes()`.)

3. **Add to defaults** (optional) in `default_tools` in `src/suzent/config/model.py` if it should be enabled by default.

### Guidelines

- Use **Google-style docstrings** on `forward()` — pydantic-ai generates the tool schema from type hints and the docstring (if `forward()` has no docstring, the registry falls back to the single-line catalog description)
- Use `RunContext[AgentDeps]` as the first parameter only if the tool needs session context
- Async `forward()` methods (`async def`) are preferred for I/O operations
- If the tool is dangerous (writes, executes, sends), set `requires_approval = True` — see [Human-in-the-Loop](../../03-features/tools/human-in-the-loop.md)
- Return structured `ToolResult.success_result(...)` / `ToolResult.error_result(...)` responses rather than raising uncaught exceptions
- Set `deferrable = False` on the tool class if it should never appear in the `ToolSearch` deferred pool (e.g. always-on or context-restricted internals)

### Structured results

A tool that returns a list the caller may want to loop over (paths, matches, search hits, tasks) should also return it as typed metadata, so calling code does not have to parse the message:

- Declare the metadata as a `TypedDict` and subclass `ToolResult` with `metadata: <YourMetadata>`, then annotate `forward()` with the subclass. pydantic-ai turns that annotation into the tool's return schema. Decorate the `TypedDict` with `@with_config(ConfigDict(extra="allow", use_attribute_docstrings=True))`: without `extra="allow"` pydantic silently drops any key the type does not declare.
- When the message already shows the same data, list the key in `model_excluded_metadata`. The model then reads it once, in the message; the stored result keeps it, and the context estimate leaves it out.
- Bound the list. The message is capped by `output_char_limit`, metadata is not, and it is stored with the chat.
- Text written by someone other than the user (mail, web pages) reaches the model fenced in the message. Keep its structured copy in an excluded key and pass strings through `sanitize_untrusted_text`.

`glob_search`, `grep_search`, `read_file`, `web_search`, `webpage_fetch`, `memory_search`, `session_search`, `list_tasks`, `mail_search` and `mail_read` follow this pattern.

## Code mode

Code mode (`src/suzent/core/code_mode.py`, off unless `code_mode` is set in
the user's preferences) adds pydantic-ai-harness's `CodeMode` capability.
The model gets one `run_code` tool whose Python snippet calls tools as async
functions inside the Monty sandbox (`pydantic-monty`, pinned exactly).

- **Which tools.** `CODE_MODE_TOOLS` lists the tools a snippet may call. Only
  read-only tools that never ask for approval belong there. Suzent approves a
  call by ending the run with `DeferredToolRequests` and resuming it, which a
  running snippet cannot do, and the shell would make the sandbox pointless.
  Every other tool stays a direct call. Tools with typed results (see
  [Structured results](#structured-results)) are what make snippets useful,
  since the code reads fields instead of parsing text.
- **Live display.** Nested calls go through `ToolManager.handle_call`, so
  capability hooks fire, but they emit no events on the run stream.
  `CodeModeEventsCapability.wrap_tool_execute` sees each one (its id is
  `<run_code id>__<n>`) and puts a `code_mode_call` custom event and the usual
  `TOOL_CALL_START`/`ARGS`/`END`/`RESULT` events on `deps.ui_event_queue`.
  `streaming.py` drains that queue on every loop tick and right after each
  stream event, so a snippet's calls reach the client before its `run_code`
  result. The frontend indents parts that carry `parentToolCallId`.
- **Reload.** The draft accumulator keeps `parentToolCallId` on streamed
  parts. When a display is rebuilt from history, `_rebuild_display_messages`
  expands each `run_code` return's `tool_calls`/`tool_returns` metadata into
  the same nested parts.
- **Timeout.** The stream waits `RUN_CODE_STREAM_TIMEOUT_SECONDS` for a
  `run_code` result, since a snippet may call several slow tools in turn.
- **Cost.** The harness puts the signatures of the sandboxed tools, including
  their return types, in the instructions on every request.

## Tool Registry

The tool registry (`src/suzent/tools/registry.py`) provides programmatic access:

```python
from suzent.tools.registry import get_tool_function, list_available_tools

# Get a specific tool function
fn = get_tool_function("WebSearchTool")

# List all available tool names
names = list_available_tools()
```

## Permission engine

User-facing behavior is described in [Permissions & approvals](../../03-features/tools/human-in-the-loop.md). The rest of this section covers the API and event contract.

### APIs

```text
GET    /permissions?chat_id={chat_id}
POST   /permissions/rules
DELETE /permissions/rules/{rule_id}?destination=session|global&chat_id={chat_id}
GET    /chats/{chat_id}/permission-state
GET    /chats/{chat_id}/permission-mode
PUT    /chats/{chat_id}/permission-mode
```

Resume a suspended call through `/chat` or `/chat/send`:

```json
{
  "chat_id": "chat-id",
  "message": "",
  "resume_approvals": [
    {
      "request_id": "tool-call-id",
      "tool_call_id": "tool-call-id",
      "action_id": "allow_session",
      "feedback": "Optional user guidance"
    }
  ]
}
```

Legacy binary approval payloads remain accepted as allow-once or deny-only decisions. They cannot create remembered policies.

### Streaming Contract

Permission provenance is streamed separately from the tool result so the UI can
show how a deferred action was authorized. Full Access is labeled as allowed
without review; it must not be presented as an Auto classifier approval.

```json
{
  "name": "tool_permission_decision",
  "value": {
    "toolCallId": "tool-call-id",
    "behavior": "ask",
    "source": "auto_classifier",
    "reason": "This command changes workspace files.",
    "reasonCode": "auto_classifier_ask",
    "risk": "medium",
    "confidence": "high",
    "riskCategories": ["filesystem"],
    "reviewerModel": "openai/gpt-4.1-mini"
  }
}
```

The `tool_approval_request` custom event contains:

```json
{
  "approvalId": "tool-call-id",
  "toolCallId": "tool-call-id",
  "toolName": "run_command",
  "args": {"content": "npm test"},
  "decision": {
    "behavior": "ask",
    "reason": "Git commands require approval",
    "reasonCode": "shell_policy_ask",
    "risk": "high",
    "actions": []
  }
}
```

The frontend renders `decision.actions` in order, including feedback inputs and rule explanations declared by the backend. Pending contracts are persisted in `_pending_approvals` so the same prompt can be restored after refresh.

When the Auto classifier flags a call in an interactive chat, the request goes
out as soon as the decision model has answered, with a short reason such as
"Flagged for review by gemini/gemini-decision-1 (90% confidence)." The
`permission_review` model then writes the full reason after the run has
paused (`suzent.permissions.auto.explanations`). It streams over the event bus,
not the chat stream, so it never holds the run open:

```json
{
  "event": "permission_explanation",
  "chat_id": "chat-id",
  "tool_call_id": "tool-call-id",
  "text": "Pushing to main skips review.",
  "done": true
}
```

Each event carries the whole text so far. The finished text replaces
`decision.reason` in `_pending_approvals`, with `metadata.explained` set. A
card restored after a reload reads it from
`GET /chats/{chat_id}/permission-explanations`. That lookup is read-only on
purpose: `/permission-state` prunes pending approvals against the saved
history, which may not yet include a run that is still saving. Any new turn in the chat, the user's
answer included, cancels an explanation still being written. The explanation
only informs: it never changes the decision. Headless runs have no card, so
they still wait for the full reason, which becomes the denial message the
agent sees. Both the explanation and the full classification used when the
decision model fails are limited to 20 seconds. A classification that runs out
of time asks the user.

After a user acts on an approval prompt, Suzent streams
`tool_permission_resolution` with the selected action and scope. Older clients
can ignore provenance events and still rely on `tool_approval_request`.

The classifier writes `reason` in the language of the user's latest request
(falling back to the delegated task's language, then English) and keeps tool
names and arguments verbatim. What the agent sees for a refused call:

- A policy or headless deny returns `ToolDenied("The tool call was denied: <reason>")`.
- A user deny of a call whose persisted decision has `reasonCode`
  `auto_classifier_high_risk` or `shell_policy_high_risk` returns the flagged
  reason, any typed feedback, and an instruction not to retry the same action.
- Any other user deny returns the feedback, or pydantic-ai's default message.

### Audit Trail

Permission evaluations and user resolutions are appended to `permission-audit.jsonl` in the user configuration directory. Entries include chat, run, tool-call, mode, decision, reason, user action, and classifier or matched-rule metadata.

Arguments are bounded and recursively sanitized. Sensitive keys and common inline credential forms are redacted. The append is offloaded to a worker thread so audit logging never blocks the streaming event loop.

### Adding Approval to a Tool

Set `requires_approval = True` on the tool class:

```python
class MyTool(Tool):
    name = "MyTool"
    tool_name = "my_tool"
    requires_approval = True
```

The registry wraps it as a pydantic-ai deferred tool. Add deterministic read-only or mode-specific behavior to `PermissionEngine` when needed; otherwise the default decision asks before execution.

Keep execution-time validation inside the tool. Permission approval answers whether an operation may proceed, while the tool must still validate paths, symlinks, arguments, and current external state immediately before execution.

### Headless Runs

Cron, heartbeat, goals, dream jobs, and subagents use Auto mode with a non-interactive profile. Nothing approves every tool call wholesale. A headless action that cannot be classified safely is denied.

## Browser extension development

Browser-side source lives in `extensions/browser/`. Desktop installers and MSIX
packages bundle `extensions/browser/` as part of the runtime resources via
`scripts/build_desktop_runtime.py`; store-ready extension ZIPs are built with
`uv run --no-sync python scripts/build_browser_extension.py`.
The optional download endpoint creates a ZIP from `extensions/browser/`. A standalone
Python wheel alone does not include the extension source. Python browser code lives
in `src/suzent/tools/browser/`, with the extension bridge in its `extension/` package.
No Node runtime is required for users. Load the source directory unpacked for development,
then reload the extension after changes. English and Chinese extension strings are
in `_locales/`. Run `uv run pytest tests/tools/test_browser_extension.py` for the
real bundled-Chromium extension regression, using an isolated test profile.

