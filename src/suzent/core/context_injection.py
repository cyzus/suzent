"""
Context injection module — builds AgentDeps for pydantic-ai tool functions.

With pydantic-ai, per-tool context injection (set_context, set_chat_context)
is replaced by a single AgentDeps object passed via RunContext to every tool.
This module constructs that object from the chat configuration.
"""

import asyncio
import time
from typing import Optional, Any

from suzent.core.agent_deps import AgentDeps
from suzent.config import CONFIG, get_effective_volumes
from suzent.logger import get_logger

logger = get_logger(__name__)


def _get_config_value(config: Optional[dict], key: str, default: Any) -> Any:
    """Get a config value with fallback to default if config is None or key missing."""
    if config is None:
        return default
    return config.get(key, default)


def _run_budget(config: Optional[dict]) -> tuple[float | None, float | None]:
    """The deadline and total length of a run that was given a time budget."""
    remaining = _get_config_value(config, "time_budget_remaining_sec", None)
    if isinstance(remaining, bool) or not isinstance(remaining, (int, float)):
        return None, None
    total = _get_config_value(config, "time_budget_sec", None)
    if isinstance(total, bool) or not isinstance(total, (int, float)) or total <= 0:
        total = remaining
    remaining = max(0.0, float(remaining))
    return time.monotonic() + remaining, max(float(total), remaining)


def build_agent_deps(
    chat_id: str,
    user_id: str = None,
    config: Optional[dict] = None,
    event_loop: Optional[asyncio.AbstractEventLoop] = None,
) -> AgentDeps:
    """
    Build an AgentDeps instance from chat configuration.

    This replaces the old inject_chat_context() function. Instead of mutating
    tool instances, we build a single dependency object that pydantic-ai
    injects into all tool functions via RunContext[AgentDeps].

    Args:
        chat_id: The chat session identifier.
        user_id: The user identifier (defaults to CONFIG.user_id).
        config: Optional per-chat configuration dict.

    Returns:
        AgentDeps instance ready to be passed to agent.run().
    """
    if user_id is None:
        user_id = CONFIG.user_id

    sandbox_enabled = _get_config_value(
        config, "sandbox_enabled", CONFIG.sandbox_enabled
    )
    suppress_environment_context = _get_config_value(
        config, "suppress_environment_context", False
    )
    workspace_root = _get_config_value(config, "workspace_root", CONFIG.workspace_root)
    cwd = _get_config_value(config, "cwd", None)
    extra_shell_env = dict(_get_config_value(config, "extra_shell_env", None) or {})
    subagent_tools = _get_config_value(config, "subagent_tools", None)
    # Layer 1 (lowest): global config from CONFIG / permissions.yaml
    # Layer 2 (middle): per-chat session rules persisted in DB
    # Layer 3 (highest): runtime config sent by client this request
    _global_perm = dict(CONFIG.permission_policies or {})
    _request_perm = _get_config_value(config, "permission_policies", None)

    _chat_obj = None
    try:
        from suzent.database import get_database as _gdb

        # Only the row's columns are read below. get_chat also loaded and
        # copied every message, which froze the event loop for seconds at the
        # start of each turn in a long chat.
        _chat_obj = _gdb().get_chat_row_metadata(chat_id)
        _chat_perm = (
            (_chat_obj.config or {}).get("permission_policies") if _chat_obj else None
        )
    except Exception:
        _chat_perm = None

    # A working directory the user authorized is a property of the chat, not of a
    # single request. Clients don't re-send it every turn, so fall back to the
    # persisted value — the same chain resolve_repository_context() uses. Without
    # this the grant silently expired at a turn boundary and identical paths
    # started failing mid-task.
    from suzent.core.focal_agent import is_focal_chat

    if is_focal_chat(_chat_obj):
        cwd = None
    elif not cwd and _chat_obj is not None:
        cwd = _gdb().resolve_chat_working_directory(_chat_obj)

    # Merge layers: later layers win on conflict; command_rules are unioned by pattern
    def _merge_perm(base: dict, overlay: dict) -> dict:
        result = dict(base)
        for tool, policy in overlay.items():
            if (
                tool in result
                and isinstance(result[tool], dict)
                and isinstance(policy, dict)
            ):
                merged_tool = {**result[tool], **policy}
                base_rules = {
                    r["pattern"]: r
                    for r in (result[tool].get("command_rules") or [])
                    if isinstance(r, dict) and r.get("pattern")
                }
                for r in policy.get("command_rules") or []:
                    if isinstance(r, dict) and r.get("pattern"):
                        base_rules[r["pattern"]] = r
                merged_tool["command_rules"] = list(base_rules.values())
                result[tool] = merged_tool
            else:
                result[tool] = policy
        return result

    tool_permission_policies = _global_perm
    if isinstance(_chat_perm, dict):
        tool_permission_policies = _merge_perm(tool_permission_policies, _chat_perm)
    if isinstance(_request_perm, dict):
        tool_permission_policies = _merge_perm(tool_permission_policies, _request_perm)
    requested_volumes = _get_config_value(config, "sandbox_volumes", None)
    if requested_volumes is None and _chat_obj is not None:
        requested_volumes = (_chat_obj.config or {}).get("sandbox_volumes")
    if _chat_obj is not None:
        from suzent.database import get_database

        requested_volumes = get_database().with_project_folders(
            _chat_obj, requested_volumes
        )
    custom_volumes = get_effective_volumes(requested_volumes)

    # Skills are loaded from their canonical source directories. Reuse an
    # existing workspace/custom mount when it covers the source and add a
    # dedicated mount only for an otherwise inaccessible library. When a run
    # restricts its toolset (exact_tools or call_allowed_tools) and excludes
    # SkillTool, omit skill_manager so the run does not advertise or mount
    # skills it cannot load.
    from suzent.core.repository_context import (
        discover_agent_files,
        resolve_repository_context,
    )

    base_tool_names = frozenset(_get_config_value(config, "tools", []) or [])
    denied_tools = frozenset(_get_config_value(config, "denied_tools", []) or [])
    call_allowed_tools = _get_config_value(config, "call_allowed_tools", None)
    exact_tools = bool(_get_config_value(config, "exact_tools", False))
    skill_tool_enabled = (
        "SkillTool" not in denied_tools
        and (not exact_tools or "SkillTool" in base_tool_names)
        and (call_allowed_tools is None or "SkillTool" in call_allowed_tools)
    )

    skill_manager = None
    if skill_tool_enabled:
        from suzent.skills.manager import get_skill_manager_for_chat

        skill_manager = get_skill_manager_for_chat(
            chat_id,
            cwd,
            custom_volumes=custom_volumes,
            sandbox_enabled=sandbox_enabled,
        )
        for volume in skill_manager.required_mounts:
            if volume not in custom_volumes:
                custom_volumes.append(volume)
    repository_agent_files = discover_agent_files(
        resolve_repository_context(chat_id, cwd, custom_volumes=custom_volumes)
    )
    try:
        from suzent.database import get_database

        custom_volume_metadata = get_database().get_volume_metadata(custom_volumes)
    except Exception as exc:
        logger.debug(f"Failed to load custom volume metadata: {exc}")
        custom_volume_metadata = {}

    # Build PathResolver
    from suzent.tools.filesystem.path_resolver import PathResolver

    path_resolver = PathResolver(
        chat_id,
        sandbox_enabled,
        sandbox_data_path=CONFIG.sandbox_data_path,
        custom_volumes=custom_volumes,
        workspace_root=workspace_root,
        cwd=cwd,
    )

    from suzent.core.scratch import schedule_scratch_prune

    schedule_scratch_prune(
        path_resolver.scratch_dir,
        int(_get_config_value(config, "scratch_max_mb", CONFIG.scratch_max_mb))
        * 1024
        * 1024,
    )

    # Memory manager — skip if explicitly disabled in config
    from suzent.memory.lifecycle import get_memory_manager

    memory_enabled = _get_config_value(config, "memory_enabled", True)
    memory_manager = get_memory_manager() if memory_enabled else None

    # Social context
    runtime = _get_config_value(config, "_runtime", {})
    social_ctx = _get_config_value(config, "social_context", {})
    channel_manager = runtime.get("channel_manager") if runtime else None
    resolved_event_loop = runtime.get("event_loop") if runtime else None

    # Desktop mode fallback for social
    if not channel_manager:
        try:
            from suzent.core.social_brain import get_active_social_brain

            brain = get_active_social_brain()
            if brain:
                channel_manager = brain.channel_manager
                if resolved_event_loop is None:
                    if event_loop is not None:
                        resolved_event_loop = event_loop
                    else:
                        try:
                            resolved_event_loop = asyncio.get_running_loop()
                        except RuntimeError:
                            resolved_event_loop = None
        except Exception:
            pass

    # Merge tool_approval_policy across layers so a remembered decision survives
    # turns even if the client doesn't re-send it in the request config:
    #   Layer 1 (lowest): per-chat policy persisted in DB
    #   Layer 2 (highest): runtime config sent by client this request
    _request_approval_policy = _get_config_value(config, "tool_approval_policy", {})
    assert isinstance(_request_approval_policy, dict), (
        "tool_approval_policy must be a dict"
    )

    # Reuse the chat object fetched above for permission_policies.
    _chat_approval_policy = (
        (_chat_obj.config or {}).get("tool_approval_policy") if _chat_obj else None
    )

    tool_approval_policy: dict = {}
    if isinstance(_chat_approval_policy, dict):
        tool_approval_policy.update(_chat_approval_policy)
    # Runtime request wins on conflict.
    tool_approval_policy.update(_request_approval_policy)
    # SECURITY: defensive copy so each AgentDeps has its own independent dict.
    tool_approval_policy = dict(tool_approval_policy)
    permission_mode = _get_config_value(config, "permission_mode", None)
    if permission_mode is None and _chat_obj is not None:
        permission_mode = (_chat_obj.config or {}).get("permission_mode")
    permission_mode = str(permission_mode or "default")
    interaction_profile = str(
        _get_config_value(config, "interaction_profile", "interactive")
    )
    global_rules = list(getattr(CONFIG, "permission_rules", []) or [])
    chat_rules = (
        list((_chat_obj.config or {}).get("permission_rules") or [])
        if _chat_obj is not None
        else []
    )
    request_rules = list(_get_config_value(config, "permission_rules", []) or [])
    permission_rules = [*global_rules, *chat_rules, *request_rules]
    # Read from the stored chat, never the request: client-supplied config must
    # not inject synthetic prior approvals into the Auto Classifier.
    from suzent.permissions.auto.precedents import (
        APPROVAL_PRECEDENTS_CONFIG_KEY,
        parse_approval_precedents,
    )

    approval_precedents = parse_approval_precedents(
        (_chat_obj.config or {}).get(APPROVAL_PRECEDENTS_CONFIG_KEY)
        if _chat_obj is not None
        else None
    )
    # Read from the stored chat, never the request: a request naming its own
    # delegator would let any sender's brief count as the task.
    from suzent.core.focal_agent import FOCAL_CHAT_ID

    delegator_chat_ids = frozenset(
        {
            str((_chat_obj.config or {}).get("parent_chat_id") or "")
            if _chat_obj is not None
            else "",
            FOCAL_CHAT_ID,
        }
        - {"", chat_id}
    )

    run_deadline, run_budget_total = _run_budget(config)

    return AgentDeps(
        chat_id=chat_id,
        user_id=user_id,
        suppress_environment_context=suppress_environment_context,
        sandbox_enabled=sandbox_enabled,
        workspace_root=workspace_root,
        cwd=cwd,
        extra_shell_env=extra_shell_env,
        subagent_tools=None if subagent_tools is None else frozenset(subagent_tools),
        custom_volumes=custom_volumes,
        custom_volume_metadata=custom_volume_metadata,
        path_resolver=path_resolver,
        memory_manager=memory_manager,
        channel_manager=channel_manager,
        event_loop=resolved_event_loop,
        social_context=social_ctx,
        skill_manager=skill_manager,
        repository_agent_files=repository_agent_files,
        tool_permission_policies=dict(tool_permission_policies or {}),
        tool_approval_policy=tool_approval_policy,
        permission_mode=permission_mode,
        interaction_profile=interaction_profile,
        permission_rules=permission_rules,
        approval_precedents=approval_precedents,
        delegator_chat_ids=delegator_chat_ids,
        base_tool_names=base_tool_names,
        call_allowed_tools=(
            frozenset(call_allowed_tools) if call_allowed_tools is not None else None
        ),
        prompt_cache_chat_id=_get_config_value(config, "prompt_cache_chat_id", "")
        or "",
        a2ui_queue=asyncio.Queue(),
        ui_event_queue=asyncio.Queue(),
        inline_a2ui_surfaces={},
        run_deadline=run_deadline,
        run_budget_total=run_budget_total,
    )
