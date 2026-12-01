"""
Sub-agent runner: spawns isolated background agent tasks with tool whitelisting
and parent-session notification on completion.

Architecture mirrors SchedulerBrain._execute_job but is triggered by the agent
at runtime (via spawn_subagent tool) rather than a cron schedule.
"""

import asyncio
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from collections import OrderedDict
from typing import Dict, Optional

from suzent.config import CONFIG
from suzent.database import ChatDatabase, get_database
from suzent.logger import get_logger
from suzent.core.stream_registry import (
    bind_producer_replay,
    register_background_stream,
    unregister_background_stream,
    background_queues,
    get_active_stream_queue,
)
from suzent.core.citation_codec import (
    namespace_sources,
    render_citations_plain_text,
    rewrite_citation_ids,
    truncate_citation_text,
)

logger = get_logger(__name__)

# Tools that sub-agents can never have, regardless of what the caller requests.
# Prevents recursive sub-agent spawning.
_ALWAYS_DENIED: frozenset[str] = frozenset(
    {
        "AgentTool",
        "AgentListTool",
        "AgentReadTool",
        "AgentSendTool",
        "AgentStopTool",
    }
)

# ─── In-memory task registry ─────────────────────────────────────────────────


@dataclass
class SubAgentTask:
    task_id: str
    parent_chat_id: str
    description: str
    tools_allowed: list[str]
    # queued | running | completed | failed | cancelled.
    # "cancelled" means the run was stopped on purpose (by you, by a server
    # shutdown, by orphan cleanup) — it is not an error and the UI shows it
    # in neutral colours rather than as a failure.
    status: str = "queued"
    result_summary: Optional[str] = None
    citation_sources: list[dict] = field(default_factory=list)
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    chat_id: str = ""  # isolated chat created for this sub-agent
    cwd: Optional[str] = None  # working directory override for bash execution
    subagent_type: Optional[str] = None  # profile name, used to select system prompt
    model_override: Optional[str] = (
        None  # resolved model ID (override or default fallback)
    )
    runtime: str = "native"
    acp_agent_id: Optional[str] = None
    acp_session_id: Optional[str] = None
    # Phase 2: context forking
    inherit_context: bool = False
    # Phase 3: git worktree isolation
    isolation: str = "none"  # "none" | "worktree"
    isolation_target_path: Optional[str] = None  # caller-supplied git repo root
    worktree_path: Optional[str] = None  # created worktree path (output)
    worktree_branch: Optional[str] = None  # created branch name (output)
    worktree_base: Optional[str] = None  # commit the worktree branched from
    runner_task: Optional[asyncio.Task] = field(default=None, repr=False)
    # The parent tool call that spawned this. A blocking call reports its task
    # id only in the result it returns, so until it finishes the parent's card
    # has no idea which child is its own -- which is exactly the run the user
    # is sitting and watching. Carrying the call id on the spawn event lets the
    # card match itself to the child from the first moment.
    tool_call_id: Optional[str] = None
    # A blocking call hands its child over to the background once the child's
    # model stalls; from then on the child wakes the parent like any background run.
    backgrounded: bool = False
    background_event: asyncio.Event = field(default_factory=asyncio.Event, repr=False)


# Retries for a sub-agent whose model call went quiet or dropped mid-turn. The
# model was usually still working, so the turn is picked up again, not failed.
SUBAGENT_STALL_RETRIES = 3
_STALL_RETRY_DELAY_SECONDS = 5.0


# Global registry: task_id -> SubAgentTask
_tasks: Dict[str, SubAgentTask] = {}
_tasks_lock = asyncio.Lock()

# Cap on finished (completed/failed/cancelled) tasks retained for UI history. Active
# (queued/running) tasks are never evicted. Without this, _tasks grows without
# bound for the process lifetime — one SubAgentTask (with its result/error) per
# spawn, forever — a slow leak on long-running servers.
_MAX_FINISHED_TASKS = 200
_TERMINAL_STATUSES = ("completed", "failed", "cancelled")


def _evict_old_finished_tasks() -> None:
    """Drop the oldest finished tasks beyond _MAX_FINISHED_TASKS.

    Caller must hold _tasks_lock. Active tasks are kept regardless of count.
    """
    finished = [t for t in _tasks.values() if t.status in _TERMINAL_STATUSES]
    if len(finished) <= _MAX_FINISHED_TASKS:
        return
    # Oldest first — evict by finish time (falling back to start time).
    finished.sort(key=lambda t: t.finished_at or t.started_at or datetime.min)
    for task in finished[: len(finished) - _MAX_FINISHED_TASKS]:
        _tasks.pop(task.task_id, None)


async def _evict_old_finished_tasks_locked() -> None:
    """Acquire _tasks_lock and evict old finished tasks.

    Called when a task reaches a terminal state, so a burst of subagents that
    all finish without any new spawn still gets pruned (registration-time
    eviction alone would leave those result summaries resident until the next
    spawn).
    """
    async with _tasks_lock:
        _evict_old_finished_tasks()


def get_task(task_id: str) -> Optional[SubAgentTask]:
    return _tasks.get(task_id)


def list_active_tasks() -> list[SubAgentTask]:
    return [t for t in _tasks.values() if t.status in ("queued", "running")]


def list_all_tasks(parent_chat_id: str = None) -> list[SubAgentTask]:
    tasks = list(_tasks.values())
    if parent_chat_id:
        tasks = [t for t in tasks if t.parent_chat_id == parent_chat_id]
    return sorted(tasks, key=lambda t: t.started_at or datetime.min, reverse=True)


# ─── SSE subscriber broadcast ─────────────────────────────────────────────────

_sse_subscribers: set[asyncio.Queue] = set()


def register_sse_subscriber() -> asyncio.Queue:
    """Register a new SSE subscriber and return its queue."""
    q: asyncio.Queue = asyncio.Queue(maxsize=500)
    _sse_subscribers.add(q)
    return q


def unregister_sse_subscriber(q: asyncio.Queue) -> None:
    """Remove a subscriber queue."""
    _sse_subscribers.discard(q)


def _task_to_sse_dict(task: SubAgentTask) -> dict:
    return {
        "task_id": task.task_id,
        "parent_chat_id": task.parent_chat_id,
        "chat_id": task.chat_id,
        "tool_call_id": task.tool_call_id,
        "description": task.description,
        "tools_allowed": task.tools_allowed,
        "status": task.status,
        "started_at": task.started_at.astimezone().isoformat()
        if task.started_at
        else None,
        "finished_at": task.finished_at.astimezone().isoformat()
        if task.finished_at
        else None,
        "result_summary": task.result_summary,
        "error": task.error,
        "model_override": task.model_override,
        "inherit_context": task.inherit_context,
        "isolation": task.isolation,
        "worktree_path": task.worktree_path,
        "worktree_branch": task.worktree_branch,
    }


def _broadcast_task_update(task: SubAgentTask) -> None:
    """Push a task-state event to all active SSE subscribers (non-blocking)."""
    payload = json.dumps({"event": "task_update", "task": _task_to_sse_dict(task)})
    dead: set[asyncio.Queue] = set()
    for q in _sse_subscribers:
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            dead.add(q)
    _sse_subscribers.difference_update(dead)


def _persist_task_state(task: SubAgentTask) -> None:
    """Mirror runtime lifecycle fields into the persisted child chat config."""
    db = get_database()
    chat = db.get_chat(task.chat_id)
    if chat is None:
        return
    config = dict(chat.config or {})
    config.update(
        {
            "subagent_status": task.status,
            "subagent_result_summary": task.result_summary,
            "subagent_error": task.error,
            "subagent_model": task.model_override,
            "runtime": task.runtime,
            "acp_agent_id": task.acp_agent_id,
            "acp_session_id": task.acp_session_id,
            "tools": list(task.tools_allowed),
            "inherit_context": task.inherit_context,
            "isolation": task.isolation,
            "worktree_path": task.worktree_path,
            "worktree_branch": task.worktree_branch,
            "subagent_started_at": task.started_at.astimezone().isoformat()
            if task.started_at
            else None,
            "subagent_finished_at": task.finished_at.astimezone().isoformat()
            if task.finished_at
            else None,
        }
    )
    db.update_chat(task.chat_id, config=config)


def _ensure_task_chat(task: SubAgentTask) -> ChatDatabase:
    """Create the persisted child chat before task execution is scheduled."""
    db = get_database()
    if db.get_chat(task.chat_id):
        return db

    parent_project_id = (
        db.get_chat_project_id(task.parent_chat_id) if task.parent_chat_id else None
    )
    db.create_chat(
        title=f"Sub-agent: {task.description[:60]}",
        config={
            "platform": "subagent",
            "parent_chat_id": task.parent_chat_id,
            "subagent_task_id": task.task_id,
            "permission_mode": "auto",
            "interaction_profile": "subagent",
            "subagent_status": task.status,
            "subagent_model": task.model_override,
            "runtime": task.runtime,
            "acp_agent_id": task.acp_agent_id,
            "acp_session_id": task.acp_session_id,
            "tools": list(task.tools_allowed),
            "inherit_context": task.inherit_context,
            "isolation": task.isolation,
        },
        chat_id=task.chat_id,
        project_id=parent_project_id,
    )
    return db


# ─── Tool name resolution ─────────────────────────────────────────────────────


def _resolve_tool_names(tools_allowed: list[str]) -> tuple[list[str], list[str]]:
    """
    Accept both registry class-name keys (e.g. "RunCommandTool") and pydantic-ai
    tool_name aliases (e.g. "run_command"). Returns (resolved, unrecognized).
    """
    from suzent.tools.registry import _all_tool_classes, migrate_shell_tool_names

    # Build dual-lookup: class name → class name, tool_name → class name.
    lookup: dict[str, str] = {}
    for cls in _all_tool_classes():
        lookup[cls.name] = cls.name
        if cls.tool_name:
            lookup[cls.tool_name] = cls.name
    resolved = []
    unrecognized = []
    for name in migrate_shell_tool_names(tools_allowed):
        canonical = lookup.get(name)
        if canonical:
            if canonical not in resolved:
                resolved.append(canonical)
        else:
            unrecognized.append(name)
    return resolved, unrecognized


# ─── Public spawn API ─────────────────────────────────────────────────────────


# ─── Tool-call → task lookup ─────────────────────────────────────────────────
#
# A blocking `agent` tool call can be cancelled by the streaming layer's tool
# timeout while the sub-agent it started keeps running. The synthesized failure
# is then the only trace the transcript will ever hold, so it has to carry the
# task id -- otherwise the run is live but unreachable from the UI, with no way
# to open it in the sidebar. Recorded when the task is created rather than when
# the tool returns, because in blocking mode the tool may never return.

_SPAWN_BY_TOOL_CALL: OrderedDict[str, str] = OrderedDict()
_SPAWN_BY_TOOL_CALL_MAX = 256


def _record_spawn_for_tool_call(tool_call_id: Optional[str], task_id: str) -> None:
    if not tool_call_id:
        return
    _SPAWN_BY_TOOL_CALL[tool_call_id] = task_id
    _SPAWN_BY_TOOL_CALL.move_to_end(tool_call_id)
    while len(_SPAWN_BY_TOOL_CALL) > _SPAWN_BY_TOOL_CALL_MAX:
        _SPAWN_BY_TOOL_CALL.popitem(last=False)


def task_id_for_tool_call(tool_call_id: Optional[str]) -> Optional[str]:
    """The sub-agent a given tool call spawned, if it is still remembered."""
    if not tool_call_id:
        return None
    return _SPAWN_BY_TOOL_CALL.get(tool_call_id)


async def spawn_subagent(
    parent_chat_id: str,
    description: str,
    tools_allowed: list[str],
    model_override: Optional[str] = None,
    run_in_background: bool = True,
    cwd: Optional[str] = None,
    inherit_context: bool = False,
    isolation: str = "none",
    isolation_target_path: Optional[str] = None,
    subagent_type: Optional[str] = None,
    runtime: str = "native",
    acp_agent_id: Optional[str] = None,
    acp_session_id: Optional[str] = None,
    tool_call_id: Optional[str] = None,
) -> SubAgentTask:
    """
    Create a SubAgentTask and launch it.

    If run_in_background=True (default): fires as asyncio.create_task and returns
    immediately with status=queued (parent chat continues streaming).

    If run_in_background=False: awaits completion before returning; the returned
    task has status=completed/failed with result_summary populated, letting the
    parent tool call return the actual result inline.
    """
    resolved, unrecognized = _resolve_tool_names(tools_allowed)
    if unrecognized:
        logger.warning(
            f"spawn_subagent: unrecognized tool names {unrecognized} — "
            f"use class-name keys (e.g. 'RunCommandTool'). Resolved: {resolved}"
        )

    # Strip always-denied tools regardless of how the list was built
    resolved = [t for t in resolved if t not in _ALWAYS_DENIED]

    task_id = f"sub_{uuid.uuid4().hex[:8]}"
    chat_id = f"subagent-{task_id}"

    task = SubAgentTask(
        task_id=task_id,
        parent_chat_id=parent_chat_id,
        description=description,
        tools_allowed=resolved,  # always store resolved canonical names
        chat_id=chat_id,
        cwd=cwd,
        inherit_context=inherit_context,
        isolation=isolation,
        isolation_target_path=isolation_target_path,
        subagent_type=subagent_type,
        model_override=model_override,
        runtime=runtime,
        acp_agent_id=acp_agent_id,
        acp_session_id=acp_session_id,
        tool_call_id=tool_call_id,
    )

    _record_spawn_for_tool_call(tool_call_id, task_id)

    async with _tasks_lock:
        _tasks[task_id] = task
        _evict_old_finished_tasks()

    try:
        _ensure_task_chat(task)
        _persist_task_state(task)
    except Exception as exc:
        logger.error(f"Failed to persist sub-agent {task_id}: {exc}")
        task.status = "failed"
        task.error = str(exc)
        task.finished_at = datetime.now()
        _broadcast_task_update(task)
        return task

    _broadcast_task_update(task)

    if run_in_background:
        # Use the shared registry so sub-agents participate in concurrency limits,
        # graceful shutdown, exception collection, and task diagnostics.
        from suzent.core.task_registry import register_background_task

        runner = _run_subagent(task, wakeup_parent=True)
        try:
            task.runner_task = await register_background_task(
                runner,
                task_id=f"subagent_{task_id}",
                description=description[:200],
            )
        except Exception as exc:
            runner.close()
            task.status = "failed"
            task.error = str(exc)
            task.finished_at = datetime.now()
            _broadcast_task_update(task)
            _persist_task_state(task)
    else:
        await _await_blocking_subagent(task)

    return task


async def _await_blocking_subagent(task: SubAgentTask) -> None:
    """Wait for a blocking child until it finishes or moves to the background.

    The child runs as its own task so a stall does not tie up the parent: the
    parent gets its turn back and the child keeps going.
    """
    runner = asyncio.create_task(_run_subagent(task, wakeup_parent=False))
    task.runner_task = runner
    handed_over = asyncio.create_task(task.background_event.wait())
    try:
        await asyncio.wait({runner, handed_over}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        # The parent's turn was stopped while it was still waiting on the
        # child, so the child stops with it, as a blocking call always has.
        if not task.backgrounded:
            runner.cancel()
        raise
    finally:
        handed_over.cancel()
    if runner.done() and not runner.cancelled():
        runner.result()


def _move_to_background(task: SubAgentTask) -> None:
    """Release a parent that is blocked on this child; the child keeps running."""
    if task.backgrounded:
        return
    task.backgrounded = True
    task.background_event.set()


def _wakes_parent(task: SubAgentTask, wakeup_parent: bool) -> bool:
    return wakeup_parent or task.backgrounded


# ─── Execution ───────────────────────────────────────────────────────────────


def _cancellation_reason(task: SubAgentTask) -> str:
    """Explain a cancellation in words the sidebar can show verbatim.

    A bare `CancelledError` tells the user nothing — "Sub-agent cancelled" was
    the old message and it left people guessing whether they had done something
    wrong. Whoever cancels on purpose (a stop request, orphan cleanup) writes
    `task.error` first, so anything reaching here is either a server shutdown or
    an ancestor task going away.
    """
    if task.error:
        return task.error
    try:
        from suzent.core.task_registry import get_task_registry

        if get_task_registry().is_shutting_down:
            return "Stopped because the server shut down before it finished"
    except Exception:  # pragma: no cover - diagnostics must never mask the cancel
        pass
    return "Stopped before it finished (the run was cancelled)"


def inherited_working_directory(parent_chat) -> Optional[str]:
    """The working directory a sub-agent inherits when it isn't pinned elsewhere.

    A sub-agent that isn't given its own cwd works where its parent works.
    Without this the child fell back to the project directory and every file
    tool rejected the folder the parent had just been authorized for.
    """
    if parent_chat is None:
        return None
    own = parent_chat.working_directory or (parent_chat.config or {}).get("cwd")
    if own or not getattr(parent_chat, "project_id", None):
        return own
    from suzent.database import get_database

    return get_database().resolve_chat_working_directory(parent_chat)


# Permission state the user granted on the parent chat. A sub-agent works on the
# parent's task, so a decision the user already made for that task should reach
# it — otherwise the child re-litigates every approval through the classifier,
# with no user to ask, and an "always allow" the user clicked minutes ago has no
# effect. Grants only: the child's own mode still governs everything else, and
# nothing here can exceed what the parent was given.
_INHERITED_PERMISSION_KEYS = (
    "permission_rules",
    "permission_policies",
    "tool_approval_policy",
)


def inherited_permission_grants(parent_config: dict) -> dict:
    """Copy the parent chat's permission grants for a sub-agent's config."""
    grants: dict = {}
    for key in _INHERITED_PERMISSION_KEYS:
        value = parent_config.get(key)
        if not value:
            continue
        # Defensive copy: each agent's deps must own their policy structures so
        # a decision recorded by one run cannot mutate another's.
        grants[key] = list(value) if isinstance(value, list) else dict(value)
    return grants


def persistable_grants(base_config: dict, isolation: Optional[str]) -> dict:
    """The grants worth storing on a sub-agent's chat for later turns.

    process_turn_text carries the config for this turn, but a resumed or
    follow-up turn rebuilds deps from the database — without persisting these
    the sub-agent loses access to the folder it was spawned to work in, and
    regains any tool its parent had denied.

    A worktree cwd is the exception: _run_subagent tears the worktree down in
    its finally block, so persisting it would point a resumed turn at a deleted
    directory that the shell would helpfully recreate, empty. A worktree that
    teardown keeps is stored afterwards instead.
    """
    grants = {
        key: base_config[key]
        for key in ("cwd", "sandbox_volumes", "denied_tools")
        if base_config.get(key)
    }
    if isolation == "worktree":
        grants.pop("cwd", None)
    return grants


# Turn settings a follow-up turn needs to stay the same sub-agent. agent_send
# runs that turn from the chat's stored config, which otherwise falls back to
# the main agent's prompt and the user's default model, and drops the grants
# and denials it inherited from the parent.
_FOLLOWUP_KEYS = (
    "static_instructions",
    "model",
    "memory_enabled",
    "permission_mode",
    *_INHERITED_PERMISSION_KEYS,
)


def followup_config(base_config: dict) -> dict:
    """The parts of a sub-agent's turn config to store for follow-up turns."""
    return {key: base_config[key] for key in _FOLLOWUP_KEYS if key in base_config}


# What a fork takes from its own setup rather than from its parent's turn.
# None of these change the tool definitions or are read from the system
# prompt the fork replays, so overriding them keeps the cached prefix intact.
_FORK_OWN_KEYS = (
    "permission_mode",
    "interaction_profile",
    "memory_enabled",
    "platform",
    "cwd",
    "sandbox_volumes",
    *_INHERITED_PERMISSION_KEYS,
)


def fork_turn_config(task: "SubAgentTask", base_config: dict) -> Optional[dict]:
    """The turn config of a fork that shares its parent's cached prefix.

    The fork is built from the config its parent's current turn used, so its
    tool definitions match, and is sent the parent's exact instruction parts
    (see ``prompt_cache.pin_fork_prefix``). Its own tool set is enforced when
    it calls a tool instead of by narrowing the list. Returns None when the
    parent has no turn recorded in this process, or the fork runs another
    model, which has no cache to share; the caller then builds a standalone
    sub-agent.
    """
    from suzent.core.prompt_cache import pin_fork_prefix, turn_config

    parent = turn_config(task.parent_chat_id)
    if parent is None or base_config.get("model") not in (
        None,
        parent.get("model"),
        parent.get("_model_id"),
    ):
        return None
    if not pin_fork_prefix(task.chat_id, task.parent_chat_id):
        return None
    config = {key: value for key, value in parent.items() if not key.startswith("_")}
    for key in _FORK_OWN_KEYS:
        if key in base_config:
            config[key] = base_config[key]
        else:
            config.pop(key, None)
    allowed = task.tools_allowed or list(parent.get("tools") or [])
    config["call_allowed_tools"] = [t for t in allowed if t not in _ALWAYS_DENIED]
    config["prompt_cache_chat_id"] = task.parent_chat_id
    return config


def fork_reminder(task: "SubAgentTask", config: dict, parent_cwd: Optional[str]) -> str:
    from suzent.prompts import SUBAGENT_FORK_REMINDER, SUBAGENT_INSTRUCTIONS

    role = SUBAGENT_INSTRUCTIONS.get(
        task.subagent_type or "", SUBAGENT_INSTRUCTIONS["_default"]
    )
    # The replayed system prompt still names the parent's directory.
    if (cwd := config.get("cwd")) and cwd != parent_cwd:
        role += (
            f"\nYour working directory is {cwd}, not the one the system prompt names."
        )
    tools = ", ".join(config["call_allowed_tools"]) or "none"
    return SUBAGENT_FORK_REMINDER.format(role=role, tools=tools)


# Roots the agent addresses virtually; everything else absolute is a host path.
_VIRTUAL_PREFIXES = ("/mnt", "/workspace", "/shared", "/persistence", "/uploads")


def _is_virtual_address(path: str) -> bool:
    """True when ``path`` is one the resolver maps rather than a host path."""
    normalized = path.replace("\\", "/").strip()
    is_windows_absolute = len(normalized) > 1 and normalized[1] == ":"
    if is_windows_absolute:
        return False
    if not normalized.startswith("/"):
        return True  # relative to the agent's cwd
    return any(
        normalized == prefix or normalized.startswith(f"{prefix}/")
        for prefix in _VIRTUAL_PREFIXES
    )


def resolve_granted_cwd(parent_chat, path: str) -> Optional[str]:
    """Resolve a sub-agent's requested cwd against the parent chat's grants.

    A sub-agent's cwd comes from the model, and it authorizes that directory for
    the child's file tools, so it is bounded by what the parent may already
    reach. The value is resolved through the parent's PathResolver first: the
    model addresses directories the way it sees them (``/mnt/data/sub``,
    ``/workspace/pkg``), and those have to become host paths before either the
    containment check or the child's own resolver can use them.

    In sandbox mode the parent's grants are a real boundary, so a cwd outside
    them is refused. On the host they are advisory — the parent itself reaches
    other directories by asking the user — so the cwd is accepted and the
    child's own approval prompts do the gating.

    Returns the resolved host path, or None when a sandboxed parent has no such
    grant.
    """
    from suzent.config import CONFIG, get_effective_volumes
    from suzent.tools.filesystem.path_resolver import PathResolver

    config = (parent_chat.config or {}) if parent_chat else {}
    resolver = PathResolver(
        parent_chat.id if parent_chat else "",
        config.get("sandbox_enabled", CONFIG.sandbox_enabled),
        sandbox_data_path=CONFIG.sandbox_data_path,
        custom_volumes=get_effective_volumes(config.get("sandbox_volumes")),
        workspace_root=config.get("workspace_root", CONFIG.workspace_root),
        cwd=inherited_working_directory(parent_chat),
    )
    if _is_virtual_address(path):
        try:
            resolved = resolver.resolve(path)
        except ValueError:
            return None
    else:
        # A host path is a grant only when it genuinely sits inside one. Running
        # it through resolve() would let sandbox mode's virtual mapping turn an
        # unrecognized path into project_dir/<the whole path> — inside a grant,
        # but not the directory anyone asked for.
        resolved = Path(path).expanduser().resolve()
    if resolver.allows(resolved) or not resolver.sandbox_enabled:
        return str(resolved)
    return None


async def _run_subagent(
    task: SubAgentTask,
    wakeup_parent: bool = True,
):
    """Execute the sub-agent in an isolated chat, then notify the parent."""
    try:
        # A sub-agent works on its parent's task, so it runs on the model the
        # user chose for that chat; the catalog default is only a last resort.
        if task.runtime != "acp" and not task.model_override:
            from suzent.core.providers import get_default_chat_model

            task.model_override = (
                _parent_model_id(task.parent_chat_id) or get_default_chat_model()
            )

        task.status = "running"
        task.started_at = datetime.now()
        _broadcast_task_update(task)

        # The queued state is persisted before scheduling, so other clients can
        # see the task immediately and cancellation cannot lose its lifecycle record.
        db = _ensure_task_chat(task)
        _persist_task_state(task)

        if task.inherit_context:
            await _fork_context(task, db)

        if task.isolation == "worktree":
            setup_error = await _setup_worktree(task)
            if setup_error:
                raise RuntimeError(setup_error)
    except asyncio.CancelledError:
        task.status = "cancelled"
        task.error = _cancellation_reason(task)
        task.finished_at = datetime.now()
        _broadcast_task_update(task)
        _persist_task_state(task)
        raise
    except Exception as exc:
        logger.error(f"Sub-agent {task.task_id} setup failed: {exc}")
        task.status = "failed"
        task.error = str(exc)
        task.finished_at = datetime.now()
        _broadcast_task_update(task)
        try:
            _persist_task_state(task)
        except Exception as persist_error:
            logger.warning(
                f"Could not persist failed sub-agent {task.task_id}: {persist_error}"
            )
        if task.isolation == "worktree" and task.worktree_path:
            await _teardown_worktree(task)
        await _notify_parent(
            task,
            "subagent_failed",
            {"task_id": task.task_id, "error": str(exc)},
        )
        if wakeup_parent:
            _queue_parent_wakeup(task)
        await _evict_old_finished_tasks_locked()
        return

    # Emit spawned event to parent chat
    await _notify_parent(
        task,
        "subagent_spawned",
        {
            "task_id": task.task_id,
            "parent_chat_id": task.parent_chat_id,
            "chat_id": task.chat_id,
            "tool_call_id": task.tool_call_id,
            "description": task.description,
            "tools_allowed": task.tools_allowed,
            "model_override": task.model_override,
        },
    )

    stream_queue = register_background_stream(task.chat_id)
    # The sub-agent's chat is watchable and stoppable like any other, so its
    # turn's control has to know which run it is cancelling.
    bind_producer_replay(stream_queue.replay)
    wake_parent = False
    try:
        from suzent.core.chat_processor import ChatProcessor, ModelStalledError
        from suzent.agent_manager import build_agent_config

        processor = ChatProcessor()

        # Build config: only pass whitelisted tools
        from suzent.prompts import (
            SUBAGENT_INSTRUCTIONS,
            SUBAGENT_PREAMBLE,
            SUBAGENT_STALL_RESUME,
        )

        # Sub-agents replace STATIC_INSTRUCTIONS rather than composing with it,
        # so the precedence rules have to be prepended explicitly. They read
        # repository files and tool output like any other agent, which is where
        # a conflicting instruction comes from.
        subagent_prompt = SUBAGENT_PREAMBLE + SUBAGENT_INSTRUCTIONS.get(
            task.subagent_type or "", SUBAGENT_INSTRUCTIONS["_default"]
        )

        # Inherit parent chat's custom sandbox volumes so the subagent sees the
        # same custom mounts that were configured for the parent session.
        parent_chat = db.get_chat(task.parent_chat_id)
        parent_config = (parent_chat.config or {}) if parent_chat else {}
        parent_sandbox_volumes = parent_config.get("sandbox_volumes")
        parent_cwd = inherited_working_directory(parent_chat)
        parent_permission_mode = parent_config.get("permission_mode")
        subagent_permission_mode = (
            parent_permission_mode
            if parent_permission_mode in {"plan", "strict_readonly"}
            else "auto"
        )

        base_config: dict = {
            "permission_mode": subagent_permission_mode,
            "interaction_profile": "subagent",
            "memory_enabled": False,
            "platform": "subagent",
            "static_instructions": subagent_prompt,
        }
        if parent_sandbox_volumes:
            base_config["sandbox_volumes"] = parent_sandbox_volumes
        base_config.update(inherited_permission_grants(parent_config))
        if task.model_override:
            base_config["model"] = task.model_override
        if task.tools_allowed:
            base_config["tools"] = list(task.tools_allowed)
        # A tool denied to the parent stays denied to its workers, or spawning a
        # sub-agent would be a way around the restriction.
        if parent_denied := parent_config.get("denied_tools"):
            base_config["denied_tools"] = list(parent_denied)
        if task.cwd:
            granted_cwd = resolve_granted_cwd(parent_chat, task.cwd)
            if granted_cwd is None:
                raise RuntimeError(
                    f"cwd '{task.cwd}' is outside every directory this sandboxed "
                    "chat may access. A sub-agent cannot be given access its "
                    "parent does not have — ask the user to mount that folder or "
                    "set it as the working directory."
                )
            task.cwd = granted_cwd
        subagent_cwd = task.cwd or parent_cwd
        if subagent_cwd:
            base_config["cwd"] = subagent_cwd

        child_citation_sources: list[dict] = []
        if task.runtime == "acp":
            if not task.acp_agent_id:
                raise ValueError("acp_agent_id is required when runtime='acp'")
            # An ACP agent brings its own tools, which Suzent's deny list cannot
            # reach, so it would be a way around a denial the user set.
            if base_config.get("denied_tools"):
                raise RuntimeError(
                    "This chat has denied tools, and an ACP agent's own tools "
                    "cannot be held to that denial. Use a native sub-agent, or "
                    "ask the user to allow the denied tools first."
                )
            base_config.update(
                {
                    "runtime": "acp",
                    "acp_agent_id": task.acp_agent_id,
                    "acp_session_id": task.acp_session_id,
                    "acp_cwd": subagent_cwd
                    or str(
                        Path(CONFIG.sandbox_data_path).resolve()
                        / "projects"
                        / db.get_chat_project_slug(task.chat_id)
                    ),
                }
            )
            db.merge_chat_config(task.chat_id, base_config)
            from suzent.acp.runtime import run_acp_turn_text

            # An ACP sub-agent never sees subagent_prompt — its instructions
            # arrive as the turn text — so the precedence rules travel alongside
            # it. Passed separately, not concatenated: the transcript records
            # task.description as the request, and internal policy text in a
            # persisted user row would misrepresent what was asked.
            result_text = await run_acp_turn_text(
                task.chat_id,
                task.description,
                base_config,
                stream_queue,
                system_preamble=SUBAGENT_PREAMBLE,
            )
            refreshed = db.get_chat(task.chat_id)
            task.acp_session_id = (
                (refreshed.config or {}).get("acp_session_id") if refreshed else None
            )
        else:
            fork_config = (
                fork_turn_config(task, base_config) if task.inherit_context else None
            )
            if fork_config is not None:
                # Follow-up turns rebuild from the stored config, so it has to
                # be the whole fork config for them to keep the shared prefix.
                stored = dict(fork_config)
                if task.isolation == "worktree":
                    stored.pop("cwd", None)
                db.merge_chat_config(task.chat_id, stored)
                config_override = fork_config
                reminders = [fork_reminder(task, fork_config, parent_cwd)]
            else:
                if task.inherit_context:
                    logger.info(
                        f"Sub-agent {task.task_id} forks without its parent's "
                        "cached prefix: no parent turn recorded, or another model"
                    )
                # An empty tool list falls back to the user's default tools,
                # which include AgentTool, so stripping it from tools_allowed
                # alone does not stop a sub-agent from spawning its own.
                base_config["denied_tools"] = sorted(
                    {*base_config.get("denied_tools", []), *_ALWAYS_DENIED}
                )
                db.merge_chat_config(
                    task.chat_id,
                    {
                        **followup_config(base_config),
                        **persistable_grants(base_config, task.isolation),
                    },
                )
                config_override = build_agent_config(
                    base_config, require_social_tool=False
                )
                reminders = None
            message_content = task.description
            stalls = 0
            while True:
                try:
                    result_text = await processor.process_turn_text(
                        chat_id=task.chat_id,
                        user_id=CONFIG.user_id,
                        message_content=message_content,
                        config_override=config_override,
                        _stream_queue=stream_queue,
                        citation_sources_out=child_citation_sources,
                        system_reminders=reminders,
                    )
                    break
                except ModelStalledError as exc:
                    stalls += 1
                    if stalls > SUBAGENT_STALL_RETRIES:
                        raise
                    logger.warning(
                        f"Sub-agent {task.task_id} model stalled "
                        f"({stalls}/{SUBAGENT_STALL_RETRIES}), resuming: {exc}"
                    )
                    _move_to_background(task)
                    await asyncio.sleep(_STALL_RETRY_DELAY_SECONDS * stalls)
                    # The last stream ended with its sentinel; a fresh queue
                    # lets anyone watching the child see the resumed turn.
                    unregister_background_stream(task.chat_id, stream_queue)
                    stream_queue = register_background_stream(task.chat_id)
                    bind_producer_replay(stream_queue.replay)
                    message_content, reminders = "", [SUBAGENT_STALL_RESUME]

        task.status = "completed"
        task.result_summary, task.citation_sources = summarize_agent_output(
            result_text, child_citation_sources, task.task_id
        )
        task.finished_at = datetime.now()
        _broadcast_task_update(task)
        _persist_task_state(task)

        await _notify_parent(
            task,
            "subagent_completed",
            {
                "task_id": task.task_id,
                "result_summary": task.result_summary,
                "citation_sources": task.citation_sources,
            },
        )
        wake_parent = _wakes_parent(task, wakeup_parent)

    except asyncio.CancelledError:
        task.status = "cancelled"
        task.error = _cancellation_reason(task)
        task.finished_at = datetime.now()
        _broadcast_task_update(task)
        _persist_task_state(task)
        raise
    except Exception as e:
        logger.error(f"Sub-agent {task.task_id} failed: {e}")
        task.status = "failed"
        task.error = str(e)
        task.finished_at = datetime.now()
        _broadcast_task_update(task)
        _persist_task_state(task)

        await _notify_parent(
            task,
            "subagent_failed",
            {
                "task_id": task.task_id,
                "error": str(e),
            },
        )
        wake_parent = _wakes_parent(task, wakeup_parent)
    finally:
        bind_producer_replay(None)
        unregister_background_stream(task.chat_id, stream_queue)
        # An ACP sub-agent owns a subprocess; without this it outlives the task
        # and only dies at server shutdown. Close it before the worktree goes
        # away, since the agent's cwd may point inside it.
        if task.runtime == "acp":
            try:
                from suzent.acp import get_acp_manager

                await get_acp_manager().close(task.chat_id)
            except Exception as exc:
                logger.warning(f"Failed to close ACP session for {task.task_id}: {exc}")
        # Phase 3: always tear down the worktree, even on failure. The parent is
        # woken only afterwards so it learns whether the changes were kept.
        if task.isolation == "worktree" and task.worktree_path:
            await _teardown_worktree(task)
            if task.worktree_path:
                _keep_worktree_as_cwd(task)
        _persist_task_state(task)
        if wake_parent:
            _queue_parent_wakeup(task)
        # The task is now terminal; prune here too so a burst that all finishes
        # without a new spawn doesn't leave result summaries resident.
        await _evict_old_finished_tasks_locked()


# ─── Phase 2: Context forking ─────────────────────────────────────────────────


def _parent_model_id(parent_chat_id: str) -> Optional[str]:
    """The model the parent's history was last run on, else its configured model."""
    from suzent.core.agent_serializer import deserialize_state
    from suzent.database import get_database

    parent_chat = get_database().get_chat(parent_chat_id)
    if parent_chat is None:
        return None
    if parent_chat.agent_state:
        state = deserialize_state(parent_chat.agent_state) or {}
        if state.get("model_id"):
            return state["model_id"]
    return (parent_chat.config or {}).get("model")


async def _fork_context(task: SubAgentTask, db) -> None:
    """
    Copy the parent chat's serialized message history into the child chat so the
    sub-agent starts with full conversation context. The parent and child diverge
    after this snapshot — neither side sees the other's future messages.
    """
    parent_chat = db.get_chat(task.parent_chat_id)
    if not parent_chat or not parent_chat.agent_state:
        logger.debug(
            f"Context fork skipped for {task.task_id}: parent has no agent_state yet"
        )
        return

    from suzent.core.agent_serializer import deserialize_state, serialize_state

    parent_state = deserialize_state(parent_chat.agent_state)
    if not parent_state or not parent_state.get("message_history"):
        logger.debug(
            f"Context fork skipped for {task.task_id}: parent agent_state has no message_history"
        )
        return

    child_state = serialize_state(
        parent_state["message_history"],
        model_id=parent_state.get("model_id"),
        tool_names=parent_state.get("tool_names", []),
    )
    if child_state:
        db.update_chat(task.chat_id, agent_state=child_state)
        logger.debug(
            f"Forked {len(parent_state['message_history'])} parent messages "
            f"into child chat {task.chat_id}"
        )


# ─── Phase 3: Git worktree lifecycle ─────────────────────────────────────────


async def _setup_worktree(task: SubAgentTask) -> Optional[str]:
    """
    Create a git worktree for the sub-agent. Returns an error string on failure,
    None on success. Mutates task.worktree_path, task.worktree_branch, task.cwd.
    """
    target_path = task.isolation_target_path
    if not target_path:
        return "isolation_target_path is required for worktree isolation"

    # 1. Validate it is a git repo and get the canonical root
    proc = await asyncio.create_subprocess_exec(
        "git",
        "rev-parse",
        "--show-toplevel",
        cwd=target_path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        return (
            f"isolation_target_path is not a git repository: {stderr.decode().strip()}"
        )

    git_root = stdout.decode().strip()

    # 2. Verify repo has at least one commit (git worktree add fails on empty repos)
    proc = await asyncio.create_subprocess_exec(
        "git",
        "rev-parse",
        "HEAD",
        cwd=git_root,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, _ = await proc.communicate()
    if proc.returncode != 0:
        return "Repository has no commits — cannot create worktree"
    base_commit = stdout.decode().strip()

    # 3. Build slug-safe branch name and worktree path
    slug = re.sub(r"[^a-zA-Z0-9_-]", "-", task.task_id)[:64]
    branch_name = f"subagent-{slug}"
    worktree_dir = str(Path(git_root) / ".git" / "worktrees-tmp" / slug)

    # 4. Create worktree on a new branch
    proc = await asyncio.create_subprocess_exec(
        "git",
        "worktree",
        "add",
        "-b",
        branch_name,
        worktree_dir,
        cwd=git_root,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        return f"git worktree add failed: {stderr.decode().strip()}"

    task.worktree_path = worktree_dir
    task.worktree_branch = branch_name
    task.worktree_base = base_commit
    task.cwd = worktree_dir  # override any caller-supplied cwd

    logger.info(
        f"Created worktree {worktree_dir} on branch {branch_name} "
        f"for sub-agent {task.task_id}"
    )
    return None


def _keep_worktree_as_cwd(task: SubAgentTask) -> None:
    """Point follow-up turns at a worktree that teardown kept.

    The changes live there, so a follow-up asked to fix or extend them must not
    fall back to the parent's folder and edit the main checkout instead.
    """
    try:
        get_database().merge_chat_config(task.chat_id, {"cwd": task.worktree_path})
    except Exception as exc:
        logger.warning(
            f"Could not store kept worktree for sub-agent {task.task_id}: {exc}"
        )


async def _git_output(*args: str, cwd: str) -> Optional[str]:
    """Run a git command and return its stdout, or None if it failed."""
    proc = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, _ = await proc.communicate()
    if proc.returncode != 0:
        return None
    return stdout.decode().strip()


async def _worktree_has_changes(task: SubAgentTask) -> bool:
    """True when the worktree holds uncommitted files or commits past its base.

    Errs on the side of keeping: if git cannot answer, the work is assumed to exist.
    """
    worktree_path = task.worktree_path
    if not worktree_path or not Path(worktree_path).exists():
        return False
    status = await _git_output("status", "--porcelain", cwd=worktree_path)
    if status is None or status:
        return True
    if not task.worktree_base:
        return True
    # Check the helper's branch as well as HEAD: it may have committed on the
    # branch and then checked out another revision.
    revisions = ["HEAD"]
    if task.worktree_branch:
        revisions.append(f"refs/heads/{task.worktree_branch}")
    for revision in revisions:
        ahead = await _git_output(
            "rev-list",
            "--count",
            f"{task.worktree_base}..{revision}",
            cwd=worktree_path,
        )
        if ahead is None or ahead != "0":
            return True
    return False


async def _teardown_worktree(task: SubAgentTask) -> None:
    """
    Remove the worktree and its branch unless the sub-agent left work in it.

    A worktree with uncommitted files or new commits is kept, together with its
    branch, so the parent can review, merge or discard the changes; its path and
    branch stay on the task. An untouched worktree is removed with
    git worktree remove --force (cwd=git_root, never the worktree itself) and its
    branch deleted, after which worktree_path and worktree_branch are cleared.
    """
    worktree_path = task.worktree_path
    if not worktree_path:
        return

    if await _worktree_has_changes(task):
        logger.info(
            f"Keeping worktree {worktree_path} on branch {task.worktree_branch}: "
            f"sub-agent {task.task_id} left changes"
        )
        return

    # Derive git_root from path convention: <repo>/.git/worktrees-tmp/<slug>
    # MUST NOT use worktree_path as cwd — git rejects removing the current directory.
    git_root = str(Path(worktree_path).parents[2])

    try:
        proc = await asyncio.create_subprocess_exec(
            "git",
            "worktree",
            "remove",
            "--force",
            worktree_path,
            cwd=git_root,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()
        logger.info(f"Removed worktree {worktree_path}")
    except Exception as e:
        logger.warning(f"Failed to remove worktree {worktree_path}: {e}")

    if task.worktree_branch:
        # Brief pause so git releases file locks before branch deletion
        await asyncio.sleep(0.1)
        try:
            proc = await asyncio.create_subprocess_exec(
                "git",
                "branch",
                "-D",
                task.worktree_branch,
                cwd=git_root,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await proc.communicate()
            logger.info(f"Deleted branch {task.worktree_branch}")
        except Exception as e:
            logger.warning(f"Failed to delete branch {task.worktree_branch}: {e}")

    task.worktree_path = None
    task.worktree_branch = None


# ─── Parent wakeup & notification ────────────────────────────────────────────


def summarize_agent_output(
    text: Optional[str], sources: list[dict], namespace: str
) -> tuple[str, list[dict]]:
    """Condense a sub-agent's answer for its parent, renaming its sources."""
    namespaced, source_id_map = namespace_sources(sources, namespace)
    summary = truncate_citation_text(
        rewrite_citation_ids(text or "", source_id_map), 1000
    )
    if not summary:
        return "(no output)", namespaced
    return render_citations_plain_text(summary, namespaced), namespaced


def _citation_source_context(sources: list[dict]) -> str:
    if not sources:
        return ""
    lines = []
    for source in sources:
        source_id = source.get("id")
        description = f"[{source_id}] {source.get('title') or source_id}"
        if url := source.get("url"):
            description += f" ({url})"
        lines.append(description)
    return "\n\nCitable sources imported from the sub-agent:\n" + "\n".join(lines)


def is_subagent_of(chat, parent_chat_id: Optional[str]) -> bool:
    """Whether ``chat`` is a sub-agent spawned by ``parent_chat_id``."""
    config = (chat.config or {}) if chat is not None else {}
    return (
        bool(parent_chat_id)
        and config.get("platform") == "subagent"
        and config.get("parent_chat_id") == parent_chat_id
    )


def queue_subagent_reply(
    subagent_chat,
    *,
    message_id: str,
    request: str,
    reply_text: Optional[str],
    citation_sources: list[dict],
) -> None:
    """Wake the parent with a sub-agent's answer to a message it sent."""
    from suzent.core.agent_inbox import enqueue_agent_message
    from suzent.prompts import SUBAGENT_REPLY

    config = subagent_chat.config or {}
    task_id = config.get("subagent_task_id") or subagent_chat.id
    # Each reply needs its own source ids: the parent keeps every earlier
    # reply's sources, and a second "sa_<task>_src_1" would collide with them.
    summary, sources = summarize_agent_output(
        reply_text, citation_sources, f"{task_id}_{message_id[-8:]}"
    )
    # The id is derived from the parent's message, so a delivery retried after
    # this failed queues the reply once rather than twice.
    enqueue_agent_message(
        message_id=f"subagent-reply-{message_id}",
        sender_chat_id=subagent_chat.id,
        target_chat_id=config["parent_chat_id"],
        content=SUBAGENT_REPLY.format(
            task_id=task_id, request=request[:300], reply=summary
        )
        + _citation_source_context(sources),
        kind="subagent_result",
        payload={
            "task_id": task_id,
            "status": "completed",
            "citation_sources": sources,
        },
    )


def _elapsed_label(task: SubAgentTask) -> str:
    """How long the sub-agent ran, so the parent can size its next wait."""
    from suzent.utils import format_elapsed

    if task.started_at is None:
        return "unknown"
    finished = task.finished_at or datetime.now()
    return format_elapsed((finished - task.started_at).total_seconds())


def _queue_parent_wakeup(task: SubAgentTask) -> None:
    """Persist a completion or failure message for the parent agent."""
    from suzent.core.agent_inbox import enqueue_agent_message
    from suzent.prompts import SUBAGENT_WAKEUP_SINGLE, SUBAGENT_WORKTREE_KEPT

    elapsed = _elapsed_label(task)
    if task.status == "completed":
        content = SUBAGENT_WAKEUP_SINGLE.format(
            task_id=task.task_id,
            model_override=task.model_override or "(default)",
            description=task.description[:300],
            elapsed=elapsed,
            result_summary=task.result_summary or "(no output)",
        ) + _citation_source_context(task.citation_sources)
    else:
        content = (
            f"Sub-agent {task.task_id} failed.\n"
            f"Task: {task.description[:300]}\n"
            f"Elapsed: {elapsed}\n"
            f"Error: {task.error or 'unknown error'}"
        )
    if task.worktree_branch:
        content += SUBAGENT_WORKTREE_KEPT.format(
            branch=task.worktree_branch, path=task.worktree_path
        )
    try:
        enqueue_agent_message(
            message_id=f"subagent-result-{task.task_id}",
            sender_chat_id=task.chat_id,
            target_chat_id=task.parent_chat_id,
            content=content,
            kind="subagent_result",
            payload={
                "task_id": task.task_id,
                "status": task.status,
                "citation_sources": task.citation_sources,
            },
        )
    except Exception as exc:
        logger.warning(
            f"Could not queue parent wakeup for sub-agent {task.task_id}: {exc}"
        )


async def _notify_parent(task: SubAgentTask, event_name: str, data: dict):
    """
    Push a custom SSE event to the parent chat's active stream queue if it
    has one (normal /chat stream), falling back to background_queues (for
    background tryConnect streams, e.g. social/heartbeat chats).
    """
    try:
        from suzent.streaming import _encode_custom

        chunk = _encode_custom(event_name, data)
        # Prefer the active /chat stream queue (normal user interaction)
        q = get_active_stream_queue(task.parent_chat_id)
        if q is None:
            # Fall back to background queue (social/cron background streams)
            q = background_queues.get(task.parent_chat_id)
        if q is not None:
            try:
                q.put_nowait(("chunk", chunk))
            except asyncio.QueueFull:
                pass
    except Exception as e:
        logger.debug(f"Could not push {event_name} to parent queue: {e}")


async def clear_stuck_tasks() -> list[str]:
    """Mark all queued/running tasks as failed and broadcast updates.

    Used to recover from stuck state after a crash or unexpected shutdown.
    Returns list of cleared task_ids.
    """
    cleared = []
    for task in list(_tasks.values()):
        if task.status in ("queued", "running"):
            from suzent.core.stream_registry import stop_stream

            stop_stream(task.chat_id, reason=f"Sub-agent {task.task_id} cleared")
            task.status = "cancelled"
            task.error = "Cleared — left running by an earlier server session"
            task.finished_at = datetime.now()
            _broadcast_task_update(task)
            _persist_task_state(task)
            if task.runner_task and not task.runner_task.done():
                task.runner_task.cancel()
            cleared.append(task.task_id)
    if cleared:
        await _evict_old_finished_tasks_locked()
    return cleared


async def steer_subagent(task_id: str, message: str) -> Optional[str]:
    """Redirect a running sub-agent without tearing it down.

    Deliberately *not* the steer the parent chat gets. `process_steer` cancels
    the run and replays from the last checkpoint -- aimed at a blocking child
    that would cancel the very coroutine its parent's tool call is awaiting,
    killing the agent the user was trying to redirect. Injecting instead lands
    the message at the child's next model request: the tool call in flight
    finishes, the parent's await is undisturbed, and nothing is lost.

    Returns the enqueue id, which the run echoes back on a `subagent_steered`
    event once it actually takes the message -- so the UI can show "sent" and
    "picked up" as the different things they are. None means there was no live
    run to inject into; say so rather than pretend the sub-agent heard it.
    """
    from suzent.core.stream_registry import stream_controls

    task = _tasks.get(task_id)
    if not task or task.status not in ("queued", "running"):
        return None
    control = stream_controls.get(task.chat_id)
    inject = getattr(control, "inject", None) if control is not None else None
    if inject is None:
        return None
    from suzent.core.chat_processor import build_steering_text

    return inject(build_steering_text(message))


async def stop_subagents_for_parent(parent_chat_id: str) -> list[str]:
    """Stop every sub-agent this chat spawned. Returns the task ids stopped.

    Stopping a chat used to reach only its blocking children, and only as
    collateral damage: cancelling the turn cancelled the tool call they were
    awaited inside, leaving them labelled with the generic "the run was
    cancelled" rather than saying the user did it. Background children -- the
    default -- were left running entirely. Going through `stop_subagent` makes
    "stop" mean the same thing for both and names the user as the cause.
    """
    if not parent_chat_id:
        return []
    stopped: list[str] = []
    for task in list(_tasks.values()):
        if task.parent_chat_id != parent_chat_id:
            continue
        if task.status not in ("queued", "running"):
            continue
        if await stop_subagent(task.task_id):
            stopped.append(task.task_id)
    return stopped


async def stop_subagent(task_id: str) -> bool:
    """Request cancellation of a running sub-agent."""
    from suzent.core.stream_registry import stop_stream

    task = _tasks.get(task_id)
    if not task or task.status not in ("queued", "running"):
        return False
    stop_stream(task.chat_id, reason=f"Sub-agent {task_id} stopped by user")
    # Mark failed immediately so the UI clears it even if the coroutine is slow
    # to observe the cancel signal.
    if task.status in ("queued", "running"):
        task.status = "cancelled"
        task.error = "Stopped by you"
        task.finished_at = datetime.now()
        _broadcast_task_update(task)
        _persist_task_state(task)
        if task.runner_task and not task.runner_task.done():
            task.runner_task.cancel()
    return True
