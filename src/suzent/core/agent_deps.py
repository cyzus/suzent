"""
Agent dependency container for pydantic-ai's RunContext dependency injection.

This dataclass replaces the per-tool context injection pattern
(set_context, set_chat_context, set_social_context) with a single
dependency object passed to every tool via RunContext[AgentDeps].
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
from suzent.core.message_origin import MessageOrigin
from suzent.core.run_clock import RunClock


@dataclass
class AgentDeps:
    """
    Dependencies injected into all pydantic-ai tools via RunContext.

    **LIFECYCLE**: This object is created FRESH for each request.
    - HTTP API: One instance per /chat request
    - Social: One instance per incoming message
    - CLI: One instance per user turn

    **ISOLATION**: Session-level data (e.g., tool_approval_policy) is
    NOT shared between users, chats, or requests. Each request gets
    an independent AgentDeps instance.

    **SECURITY**: Do NOT cache or reuse AgentDeps instances. Always call
    build_agent_deps() to create a fresh instance per request.
    """

    # --- Session identity ---
    chat_id: str = ""
    user_id: str = "default"
    # System/forked chats (dream consolidation, sub-agents) are reset to a clean
    # slate before every run, so their agent_state must NEVER be persisted (mid-run
    # checkpoints or end-of-turn). Set by the chat processor from the chat platform.
    stateless: bool = False
    # Dream agents provide their own virtual-path environment rules in the static
    # prompt. This is intentionally separate from stateless so sub-agents can keep
    # the normal host/sandbox guidance while still avoiding persisted agent_state.
    suppress_environment_context: bool = False
    # The model this run is on. A sub-agent that inherits this chat's history
    # defaults to it so the provider can reuse the cached prefix.
    model_id: Optional[str] = None

    # --- Sandbox / filesystem ---
    sandbox_enabled: bool = False
    workspace_root: str = ""
    cwd: Optional[str] = None  # Optional working directory override for subagents
    # Variables added to this run's host shell commands (the dream sets the vault's git).
    extra_shell_env: dict[str, str] = field(default_factory=dict)
    custom_volumes: list = field(default_factory=list)
    custom_volume_metadata: dict[str, dict[str, Any]] = field(default_factory=dict)
    path_resolver: Any = None  # PathResolver instance

    # --- Memory system ---
    memory_manager: Any = None  # MemoryManager instance

    # --- Social messaging ---
    channel_manager: Any = None  # ChannelManager instance
    event_loop: Optional[asyncio.AbstractEventLoop] = None
    shell_output_callback: Optional[Callable[[str, str, str], None]] = None
    social_context: dict = field(default_factory=dict)

    # Where the user sent this turn's message from (core.message_origin); None for
    # turns the user did not send.
    message_origin: Optional[MessageOrigin] = None

    # --- Skills ---
    skill_manager: Any = None  # SkillManager instance
    repository_agent_files: list[Any] = field(default_factory=list)

    # --- Human-in-the-loop (HITL) ---

    tool_approval_policy: dict = field(
        default_factory=dict
    )  # tool_name -> "always_allow" | "always_deny"
    tool_permission_policies: dict = field(default_factory=dict)
    permission_mode: str = "default"
    interaction_profile: str = "interactive"
    permission_rules: list = field(default_factory=list)
    approval_precedents: list[dict[str, Any]] = field(default_factory=list)
    # Chats whose agent messages hand this session its task on the user's behalf.
    delegator_chat_ids: frozenset[str] = frozenset()
    permission_feedback: list[str] = field(default_factory=list)
    cancel_event: Any = None  # asyncio.Event - set when stream is cancelled
    last_messages: Optional[list] = None  # To preserve session history correctly
    display_run_id: Optional[str] = None
    run_clock: RunClock | None = None
    # A one-shot run's time budget: the monotonic time it must end by, its
    # total length, the highest pacing note sent so far (None until read back
    # from history) and whether the agent has saved a file yet.
    run_deadline: float | None = None
    run_budget_total: float | None = None
    run_budget_level: int | None = None
    run_budget_wrote_files: bool = False
    streamed_message: Optional[dict[str, Any]] = None
    model_request_history: Optional[list] = None
    # Called with pydantic-ai's own history as a model request starts, before
    # compaction. A tool batch is checkpointed from it, since it holds the
    # real response and tool results the next save would otherwise rewrite.
    on_request_history: Optional[Callable[[list], None]] = None
    # History length before this turn's own request was appended, so a quiet
    # heartbeat can be rolled back to exactly where the conversation stood.
    turn_start_index: Optional[int] = None
    # Set when a heartbeat ended in HEARTBEAT_OK and its exchange was dropped.
    heartbeat_rolled_back: bool = False

    # --- Tool inventory ---
    base_tool_names: frozenset = field(
        default_factory=frozenset
    )  # user-selected tools for this session
    # A forked sub-agent keeps its parent's tool definitions so the cached
    # prefix still matches, and is held to its own tools only when it calls
    # one. None means no call-time restriction.
    call_allowed_tools: Optional[frozenset[str]] = None
    # When set, this run's sub-agents get exactly these tools, whatever it asks for,
    # and it waits for each of them.
    subagent_tools: Optional[frozenset[str]] = None
    # The chat whose prompt-cache routing key this run reuses; a fork shares
    # its parent's so both land where the parent's prefix is cached.
    prompt_cache_chat_id: str = ""

    # --- A2UI canvas ---
    a2ui_queue: Optional[asyncio.Queue] = (
        None  # surface events queued by render_ui tool
    )
    inline_a2ui_surfaces: dict[str, dict[str, Any]] = field(default_factory=dict)
    # AG-UI events produced outside the run's event stream, such as the tool
    # calls a code mode snippet makes. The stream forwards them as they arrive.
    ui_event_queue: Optional[asyncio.Queue] = None

    # --- Inline citations ---
    # CitationManager instance for this run; tools register citable sources on it
    # and streaming.py injects its prompt context + emits citation events.
    citation_manager: Any = None
    incoming_citation_sources: list[dict[str, Any]] = field(default_factory=list)
    # Persisted citation sources from earlier turns of this chat. Kept separate
    # from incoming_citation_sources so older turns' sources do not repopulate
    # this turn's desktop SourcesPanel, while plain-text tools (e.g. social_message)
    # can still resolve cross-turn citations.
    historical_citation_sources: list[dict[str, Any]] = field(default_factory=list)

    # --- Prompt Context Cache ---
    section_cache: dict[str, str] = field(default_factory=dict)
    context_sources: dict[str, dict[str, str]] = field(default_factory=dict)
    context_breakdown: dict[str, Any] | None = None
    context_overhead_estimate: int = 0

    @property
    def shell_type(self) -> str:
        import os

        if os.name == "nt":
            return "powershell"
        shell = os.environ.get("SHELL", "")
        if "bash" in shell:
            return "bash"
        if "zsh" in shell:
            return "zsh"
        if "pwsh" in shell or "powershell" in shell:
            return "powershell"
        return "unknown"
