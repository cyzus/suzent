"""
AgentTool: delegate a task to an isolated sub-agent.

Supports two execution modes:
- run_in_background=True (default): fire-and-forget; parent continues immediately.
  Completion is delivered through the hidden system-reminder channel and
  automatically triggers a parent LLM wakeup turn.
- run_in_background=False: blocking; parent awaits the child's result and receives
  it as a direct tool_result, enabling sequential multi-agent pipelines.

Tool selection supports three mutually exclusive modes:
- subagent_type: use a pre-defined profile that auto-populates the tool list
- tools_allowed: explicit whitelist (can be combined with subagent_type)
- tools_denied: denylist — start from all available tools, subtract listed ones

AgentTool is always stripped from the sub-agent's tool set to prevent
recursive spawning, regardless of which selection mode is used.

The cwd parameter pins the sub-agent's working directory to a specific path
(e.g. a build folder or git worktree). It governs both shell commands and the
file tools, and it authorizes that directory for the sub-agent. Omit it and the
sub-agent inherits the parent chat's working directory.
"""

from typing import Annotated, Literal, Optional

from pydantic import Field
from pydantic_ai import RunContext
from suzent.core.agent_deps import AgentDeps
from suzent.core.providers.helpers import get_enabled_models_from_db
from suzent.tools.base import Tool, ToolErrorCode, ToolGroup, ToolResult

# ─── Pre-defined subagent profiles ───────────────────────────────────────────

# The profile names, declared once so the schema the model sees cannot drift
# from the table that resolves them. ``test_tool_argument_conventions`` asserts
# the two hold the same names.
SubagentType = Literal["explore", "plan", "write", "verify", "web"]

_SUBAGENT_PROFILES: dict[SubagentType, list[str]] = {
    "explore": ["GlobTool", "GrepTool", "ReadFileTool"],
    "plan": ["GlobTool", "GrepTool", "ReadFileTool", "WebSearchTool", "WebpageTool"],
    "write": ["ReadFileTool", "WriteFileTool", "EditFileTool", "GlobTool", "GrepTool"],
    "verify": ["RunCommandTool", "ReadFileTool", "GlobTool", "GrepTool"],
    "web": ["WebSearchTool", "WebpageTool"],
}


class AgentTool(Tool):
    """Spawn a sub-agent to handle a task, either blocking or in the background."""

    name: str = "AgentTool"
    tool_name: str = "agent"
    group: ToolGroup = ToolGroup.AGENT
    guidance_priority: int = 10

    session_guidance: str = (
        "## AgentTool — Delegation\n"
        "- Keep connected research, planning, and execution in your own loop; delegate only for independent parallel work, isolated worktrees, fresh review, or context protection.\n"
        "- Spawn independent sub-agents together with `run_in_background=True`; follow up with `agent_send(agent_id=<task ID>)` instead of spawning a new one.\n"
        "- For external coding agents (Codex, Claude Code, etc.), call `agent_list(status='acp')` first — its result shows how to launch. Never interchange `acp_agent_id`, `acp_session_id`, and `agent_send.agent_id`.\n"
        "- Never delegate understanding: brief each sub-agent with explicit file paths, search terms, expected output, and acceptance criteria.\n"
    )

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        description: Annotated[
            str, Field(description="Detailed task prompt for the sub-agent to execute.")
        ],
        subagent_type: Annotated[
            Optional[SubagentType],
            Field(
                description=(
                    "Pre-defined agent profile. Auto-populates tools_allowed. "
                    "Available: 'explore' (read-only code search), 'plan' (read + web research), "
                    "'write' (file editing), 'verify' (bash test/build runner), 'web' (web research). "
                    "Can be combined with tools_allowed (merged) but not with tools_denied."
                ),
            ),
        ] = None,
        tools_allowed: Annotated[
            Optional[list[str]],
            Field(
                description=(
                    "Explicit whitelist of tool class names the sub-agent may use "
                    "(e.g. ['RunCommandTool', 'ReadFileTool']). "
                    "If subagent_type is also set, these are merged with the profile's tools. "
                    "Mutually exclusive with tools_denied."
                ),
            ),
        ] = None,
        tools_denied: Annotated[
            Optional[list[str]],
            Field(
                description=(
                    "Denylist path: start from all available tools, remove these. "
                    "Use for broad agents where you only need to block a few dangerous tools "
                    "(e.g. ['WriteFileTool', 'EditFileTool', 'RunCommandTool'] gives safe read-only access). "
                    "Mutually exclusive with tools_allowed."
                ),
            ),
        ] = None,
        run_in_background: Annotated[
            bool,
            Field(
                description=(
                    "If true, the sub-agent runs in the background and returns a task ID immediately."
                )
            ),
        ] = True,
        cwd: Annotated[
            Optional[str],
            Field(
                description=(
                    "Optional absolute working directory for the sub-agent, governing "
                    "both shell commands and file tools. Defaults to the parent "
                    "chat's working directory."
                ),
            ),
        ] = None,
        model_override: Annotated[
            Optional[str],
            Field(
                description=(
                    "Native execution only; omit when runtime='acp'. "
                    "Optional enabled model ID to use for the sub-agent, from the Models "
                    "prompt section or agent_list(status='models', query=...) (for example "
                    "'openai/gpt-4.1'). "
                    "Invalid or disabled IDs are rejected instead of silently falling back. "
                    "Defaults to your current model. Pick another only for independent "
                    "work, such as a cheaper model for broad searches or a different "
                    "model for a second opinion."
                ),
            ),
        ] = None,
        inherit_context: Annotated[
            bool,
            Field(
                description=(
                    "If true, the sub-agent receives a snapshot of the current conversation "
                    "history as context. Use when the task requires understanding earlier decisions "
                    "made in this session. Note: inheriting large contexts increases token usage."
                ),
            ),
        ] = False,
        isolation: Annotated[
            Literal["none", "worktree"],
            Field(
                description=(
                    "'none': sub-agent shares the parent filesystem (default). "
                    "'worktree': creates a fresh git worktree on a new branch so changes "
                    "are isolated. If the sub-agent leaves changes, the worktree and branch "
                    "are kept for you to review, merge or discard; an untouched worktree is removed."
                ),
            ),
        ] = "none",
        isolation_target_path: Annotated[
            Optional[str],
            Field(
                description=(
                    "Absolute path to the Git repository root to create the worktree in. "
                    "Required when isolation='worktree'. Must be a valid git repository with at least one commit."
                ),
            ),
        ] = None,
        runtime: Annotated[
            Literal["native", "acp"],
            Field(
                description="Execution runtime. Use 'acp' for a configured local ACP agent.",
            ),
        ] = "native",
        acp_agent_id: Annotated[
            Optional[str],
            Field(
                description="Exact acp_agent_id from agent_list(status='acp'); required for runtime='acp'. Not a chat or task ID.",
            ),
        ] = None,
        acp_session_id: Annotated[
            Optional[str],
            Field(
                description="Optional ACP protocol session ID for explicit resume. For follow-up work on a Suzent task, use agent_send with its task/chat ID instead."
            ),
        ] = None,
    ) -> ToolResult:
        """
        Launch a sub-agent to handle a task autonomously.

        Sub-agents are valuable for two reasons:
        1. **Parallelism** — run independent tasks simultaneously instead of serially.
           Spawn multiple agents in the same turn with run_in_background=True.
        2. **Context protection** — raw tool output (search results, file reads, build logs)
           stays in the sub-agent's context, not yours. Use when a task would otherwise
           fill your window with content you won't need again.

        When the agent is done, its result is returned to you — not shown directly to the user.
        Summarize findings in your own words when reporting back. To follow up with the same
        sub-agent, message its task ID with agent_send rather than spawning another.

        Args:
            ctx: The pydantic-ai run context with agent dependencies.
            description: Full task brief. Include file paths, search terms, acceptance criteria.
                The sub-agent has no access to this conversation — be explicit.
            subagent_type: Pre-defined profile. Auto-populates tool list.
            tools_allowed: Explicit whitelist. Merged with subagent_type if both given.
            tools_denied: Denylist — start from all tools, remove these. Mutually exclusive with tools_allowed.
            run_in_background: True (default) = fire-and-forget, auto-wakeup on completion.
                False = blocking, result returned inline.
            cwd: Working directory for the sub-agent's shell and file tools.
            model_override: Optional enabled model ID; defaults to the current model.
            inherit_context: If True, sub-agent receives a snapshot of current conversation history.
            isolation: 'none' (default) or 'worktree' (git-isolated branch).
            isolation_target_path: Git repo root. Required when isolation='worktree'.
        """
        from suzent.core.subagent_runner import spawn_subagent, _resolve_tool_names

        parent_chat_id = ctx.deps.chat_id

        if not parent_chat_id:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "No chat context is available for sub-agent spawning.",
            )

        if not description.strip():
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "description is required.",
            )

        # ── Validate isolation params ─────────────────────────────────────────
        if isolation == "worktree" and not isolation_target_path:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "isolation_target_path is required when isolation='worktree'.",
            )

        if runtime == "acp" and not (acp_agent_id or "").strip():
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "acp_agent_id is required when runtime='acp'.",
            )

        if runtime == "acp" and model_override:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "model_override is not supported when runtime='acp'.",
            )

        limit = getattr(ctx.deps, "subagent_tools", None)
        if limit is not None:
            if runtime == "acp" or inherit_context or isolation != "none" or cwd:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "Sub-agents of this run only read. Leave out runtime, cwd, "
                    "inherit_context and isolation.",
                )
            tools_allowed, tools_denied, subagent_type = sorted(limit), None, None
            run_in_background = False

        # ── Resolve effective tool list ───────────────────────────────────────
        if model_override is not None:
            model_override = model_override.strip() or None

        if model_override and runtime != "acp":
            enabled_models = get_enabled_models_from_db()
            if model_override not in enabled_models:
                if len(enabled_models) <= 15:
                    models_list = ", ".join(f"'{m}'" for m in enabled_models)
                    hint = f"Enabled models: {models_list}."
                else:
                    hint = (
                        f"{len(enabled_models)} models are enabled; call "
                        "agent_list(status='models', query=...) to look up valid IDs."
                    )
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"model_override '{model_override}' is not enabled. {hint}",
                    metadata={
                        "model_override": model_override,
                        "enabled_models": enabled_models[:15],
                        "total_enabled_models": len(enabled_models),
                    },
                )

        # The model running this turn, which can be newer than what the parent
        # chat has stored; the runner falls back to the stored one.
        if not model_override and runtime != "acp":
            model_override = getattr(ctx.deps, "model_id", None)

        if runtime == "acp":
            effective_tools = []
            subagent_type = None
        else:
            if tools_allowed and tools_denied:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "tools_allowed and tools_denied are mutually exclusive. Use one or the other.",
                )

            if tools_denied is not None:
                # Denylist path: start from all available tools, subtract denied
                from suzent.tools.registry import list_available_tools

                resolved_denied, unrecognized_denied = _resolve_tool_names(tools_denied)
                if unrecognized_denied:
                    return ToolResult.error_result(
                        ToolErrorCode.INVALID_ARGUMENT,
                        "Some denied tool names were not recognized.",
                        metadata={"unrecognized_tools": unrecognized_denied},
                    )
                all_tools = list_available_tools()
                denied_set = set(resolved_denied)
                effective_tools = [t for t in all_tools if t not in denied_set]
            elif subagent_type is not None or tools_allowed is not None:
                # Whitelist path
                effective_tools = list(tools_allowed or [])
                if subagent_type is not None:
                    profile_tools = _SUBAGENT_PROFILES.get(subagent_type)
                    if profile_tools is None:
                        return ToolResult.error_result(
                            ToolErrorCode.INVALID_ARGUMENT,
                            f"Unknown subagent_type '{subagent_type}'. "
                            f"Available: {', '.join(sorted(_SUBAGENT_PROFILES))}",
                        )
                    for t in profile_tools:
                        if t not in effective_tools:
                            effective_tools.append(t)
            else:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "Specify subagent_type, tools_allowed, or tools_denied to define the sub-agent's capabilities.",
                )

        # ── Validate tool names before spawning ───────────────────────────────
        if runtime == "acp":
            resolved = []
            unrecognized = []
        else:
            resolved, unrecognized = _resolve_tool_names(effective_tools)
            if effective_tools and not resolved:
                from suzent.tools.registry import list_available_tools as _list

                available = ", ".join(_list())
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    "None of the provided tool names were recognized.",
                    metadata={
                        "unrecognized_tools": unrecognized,
                        "available_tools": available,
                    },
                )

        task = await spawn_subagent(
            parent_chat_id=parent_chat_id,
            description=description,
            tools_allowed=effective_tools,
            model_override=model_override,
            run_in_background=run_in_background,
            cwd=cwd,
            inherit_context=inherit_context,
            isolation=isolation,
            isolation_target_path=isolation_target_path,
            subagent_type=subagent_type,
            runtime=runtime,
            acp_agent_id=(acp_agent_id or "").strip() or None,
            acp_session_id=(acp_session_id or "").strip() or None,
            # Blocking runs can outlive this tool call: the streaming layer
            # cancels the call at its tool timeout while the sub-agent keeps
            # going. Handing over the call id lets the synthesized failure name
            # the task it started, so the run stays reachable from the UI.
            tool_call_id=getattr(ctx, "tool_call_id", None),
            run_deadline=getattr(ctx.deps, "run_deadline", None),
            run_budget_total=getattr(ctx.deps, "run_budget_total", None),
            exact_tools=limit is not None,
        )

        tool_list = ", ".join(resolved) if resolved else "(none)"
        metadata = {
            "task_id": task.task_id,
            "chat_id": task.chat_id,
            "parent_chat_id": task.parent_chat_id,
            "status": task.status,
            "subagent_type": subagent_type,
            "tools_allowed": task.tools_allowed,
            "resolved_tools": resolved,
            "unrecognized_tools": unrecognized,
            "cwd": cwd,
            "model_override": model_override,
            "run_in_background": run_in_background,
            "inherit_context": inherit_context,
            "isolation": isolation,
            "isolation_target_path": isolation_target_path,
        }

        # Persistence or background-registry scheduling can fail before the
        # child ever starts. Report that terminal state instead of returning a
        # misleading spawn confirmation.
        if task.status == "failed":
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                f"Sub-agent {task.task_id} failed to start.",
                metadata={**metadata, "error": task.error},
            )

        if not run_in_background:
            # Blocking mode: return the actual result so the parent LLM can act on it
            worktree_note = ""
            if task.worktree_branch:
                from suzent.prompts import SUBAGENT_WORKTREE_KEPT

                worktree_note = SUBAGENT_WORKTREE_KEPT.format(
                    branch=task.worktree_branch, path=task.worktree_path
                ).rstrip()
                metadata["worktree_branch"] = task.worktree_branch
                metadata["worktree_path"] = task.worktree_path
            if task.status == "completed":
                return ToolResult.success_result(
                    (
                        f"Sub-agent {task.task_id} completed.\n"
                        f"Task: {description[:200]}\n"
                        f"Model: {model_override or '(default)'}\n"
                        f"Tools: {tool_list}"
                        f"{worktree_note}"
                    ),
                    metadata={**metadata, "result_summary": task.result_summary},
                )
            if task.backgrounded and task.status in ("queued", "running"):
                from suzent.prompts import SUBAGENT_MOVED_TO_BACKGROUND

                return ToolResult.success_result(
                    SUBAGENT_MOVED_TO_BACKGROUND.format(task_id=task.task_id),
                    metadata={**metadata, "run_in_background": True},
                )
            outcome = "was stopped" if task.status == "cancelled" else "failed"
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                f"Sub-agent {task.task_id} {outcome}. {task.error or ''}".strip()
                + worktree_note,
                metadata={**metadata, "error": task.error},
            )

        # Background mode: return spawn confirmation
        return ToolResult.success_result(
            (
                f"Sub-agent spawned (ID: {task.task_id}).\n"
                f"Task: {description[:200]}\n"
                f"Model: {model_override or '(default)'}\n"
                f"Tools: {tool_list}"
            ),
            metadata=metadata,
        )
