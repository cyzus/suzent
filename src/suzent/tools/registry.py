"""Tool registry module for pydantic-ai.

Auto-builds the tool registry from Tool subclasses. Each Tool class's
``forward()`` method is wrapped as a pydantic-ai compatible function.
Tools with ``requires_approval = True`` are wrapped in ``pydantic_ai.Tool``
with native deferred-tool approval.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import re
from typing import Any, Callable, Dict, List, Optional, Union

from pydantic_ai import Tool as PydanticTool
from pydantic_ai import ToolReturn

from suzent.logger import get_logger
from suzent.tools.base import ToolResult, truncate_tool_output
from suzent.tools.overflow import spill_overflow_async, spill_overflow_bounded


# Re-exported under their original names so existing
# `from suzent.tools.registry import ...` call sites keep working. Aliased
# rather than listed in `__all__`, which would shrink what `import *` exports.
from suzent.tools.names import AGENT_LIFECYCLE_TOOL_NAMES as AGENT_LIFECYCLE_TOOL_NAMES
from suzent.tools.names import LEGACY_SHELL_TOOL_NAMES as LEGACY_SHELL_TOOL_NAMES
from suzent.tools.names import SHELL_TOOL_CLASS_NAMES as SHELL_TOOL_CLASS_NAMES
from suzent.tools.names import expand_tool_dependencies as expand_tool_dependencies
from suzent.tools.names import migrate_shell_tool_names as migrate_shell_tool_names

logger = get_logger(__name__)


def _deps_from_call(args: tuple, kwargs: dict) -> Any:
    """The AgentDeps behind this tool call, if the tool takes a RunContext.

    Every tool that can produce a large result takes ``ctx`` as its first
    parameter, but a few take none, and the wrapper is generic — so this reads
    the deps when they are there and reports nothing when they are not, rather
    than assuming a shape.
    """
    candidates = list(args) + list(kwargs.values())
    for candidate in candidates:
        deps = getattr(candidate, "deps", None)
        if deps is not None:
            return deps
    return None


# ---------------------------------------------------------------------------
# Factory: Tool class → pydantic-ai function / PydanticTool
# ---------------------------------------------------------------------------


def _make_tool(
    tool_cls, *, defer_loading: bool = False
) -> Union[Callable, PydanticTool]:
    """Create a pydantic-ai tool from a suzent Tool class.

    * Creates a wrapper that instantiates a fresh Tool per call (thread-safe).
    * ``functools.wraps`` copies ``__wrapped__`` so ``inspect.signature``
      returns the original ``forward()`` parameter types – pydantic-ai uses
      these for JSON schema generation.
    * ``wrapper.__name__`` is set to ``tool_cls.tool_name`` so pydantic-ai
      uses a descriptive name (e.g. "read_file") instead of "forward".
    * If the tool requires approval, returns a ``PydanticTool`` with
      ``requires_approval=True`` (pydantic-ai native deferred-tool support).
    """
    template = tool_cls()
    original = template.forward

    limit = tool_cls.output_char_limit
    keep_tail = tool_cls.keep_output_tail

    def _tool_result_of(result: Any) -> ToolResult | None:
        if isinstance(result, ToolResult):
            return result
        if isinstance(result, ToolReturn) and isinstance(
            result.return_value, ToolResult
        ):
            return result.return_value
        return None

    def _needs_cap(result: Any) -> bool:
        """The spill runs only when the cap would bite, so an ordinary result
        costs nothing."""
        inner = _tool_result_of(result)
        return inner is not None and bool(inner.message) and len(inner.message) > limit

    def _apply(result: Any, spill: Any) -> Any:
        """A failure to spill is not a failure of the tool call — the output is
        still truncated, just without a pointer."""
        inner = _tool_result_of(result)
        if inner is not None:
            inner.message = truncate_tool_output(
                inner.message, limit, keep_tail=keep_tail, spill=spill
            )
        return result

    if asyncio.iscoroutinefunction(original):

        @functools.wraps(original)
        async def wrapper(*args, **kwargs):
            result = await tool_cls().forward(*args, **kwargs)
            if not _needs_cap(result):
                return result
            inner = _tool_result_of(result)
            deps = _deps_from_call(args, kwargs)
            # Off the loop: up to 5 MiB of write plus a directory scan would
            # otherwise stall every other chat this loop is serving.
            spill = (
                await spill_overflow_async(
                    inner.message, deps=deps, kind=tool_cls.tool_name
                )
                if deps and inner is not None
                else None
            )
            return _apply(result, spill)

    else:

        @functools.wraps(original)
        def wrapper(*args, **kwargs):
            result = tool_cls().forward(*args, **kwargs)
            if not _needs_cap(result):
                return result
            inner = _tool_result_of(result)
            deps = _deps_from_call(args, kwargs)
            # Bounded like the async path: a wedged volume must not hold a
            # tool call that has already done its work.
            spill = (
                spill_overflow_bounded(
                    inner.message, deps=deps, kind=tool_cls.tool_name
                )
                if deps and inner is not None
                else None
            )
            return _apply(result, spill)

    wrapper.__name__ = tool_cls.tool_name

    # The model-facing description comes from this docstring, and
    # ``functools.wraps`` copies the *raw* ``__doc__`` -- None whenever
    # ``forward()`` declares no docstring of its own. Fourteen tools reached the
    # model with no description at all that way, ten of them in the ToolSearch
    # pool, where a tool is found by its name and description.
    #
    # The catalog text fills the gap, because it is what the tool picker already
    # shows and it is per-tool. An inherited ``forward()`` docstring is not used:
    # the shell tools share one backend, whose docstring says a command "returns
    # its output" -- true of ``run_command``, wrong for ``start_command``, which
    # returns a process id.
    #
    # Only the gap is filled. The catalog text is a single line, so overwriting a
    # docstring that is already there would throw away the detail the other
    # seventeen tools carry.
    if not wrapper.__doc__:
        wrapper.__doc__ = _tool_description(tool_cls)

    if tool_cls.requires_approval or defer_loading:
        prepare = None
        if defer_loading:

            async def prepare(ctx, tool_definition):
                from suzent.agent_manager import get_suppressed_tools

                policy = getattr(ctx.deps, "tool_approval_policy", {}) or {}
                denied = (
                    policy.get(tool_cls.name) == "always_deny"
                    or policy.get(tool_cls.tool_name) == "always_deny"
                )
                suppressed = (
                    tool_cls.name in get_suppressed_tools(ctx.deps.chat_id)
                    and tool_cls.name not in ctx.deps.base_tool_names
                )
                return None if denied or suppressed else tool_definition

        return PydanticTool(
            wrapper,
            requires_approval=tool_cls.requires_approval,
            defer_loading=defer_loading,
            prepare=prepare,
        )

    return wrapper


# ---------------------------------------------------------------------------
# Tool class imports (lazy, collected once)
# ---------------------------------------------------------------------------

_REGISTRY: Optional[Dict[str, Union[Callable, PydanticTool]]] = None


def reset_tool_caches() -> None:
    """Forget the collected tool classes, so plugin tools added or removed
    in the running process are picked up by the next lookup."""
    global _REGISTRY
    _REGISTRY = None
    _all_tool_classes.cache_clear()
    _name_indexes.cache_clear()
    get_model_excluded_metadata.cache_clear()


@functools.cache
def _all_tool_classes() -> tuple:
    """Import and return all tool classes in display order, plugin tools last.

    Cached until ``reset_tool_caches()``, which runs when a plugin is turned
    on or off; ``get_tool_class_name`` runs per discovered tool on the streaming path, so
    rebuilding it per call was pure overhead.
    """
    from suzent.tools.filesystem import (
        ReadFileTool,
        WriteFileTool,
        EditFileTool,
        GlobTool,
        GrepTool,
    )
    from suzent.tools.shell.shell_tools import (
        CheckCommandTool,
        RunCommandTool,
        StartCommandTool,
        StopCommandTool,
    )
    from suzent.tools.webpage_tool import WebpageTool
    from suzent.tools.websearch_tool import WebSearchTool
    from suzent.tools.tasks import GoalTool
    from suzent.tools.tasks import TaskCreateTool
    from suzent.tools.tasks import TaskUpdateTool
    from suzent.tools.tasks import TaskListTool
    from suzent.tools.schedule_tool import ScheduleTool
    from suzent.tools.focal import (
        FocalBoardTool,
        FocalDispatchTool,
        FocalMailboxTool,
        FocalNotesTool,
        FocalScheduleTool,
        FocalMessageTool,
        FocalReactionTool,
    )
    from suzent.tools.browser.tool import BrowsingTool
    from suzent.tools.skill_tool import SkillTool
    from suzent.tools.social_message_tool import SocialMessageTool
    from suzent.tools.creative.voice_tool import SpeakTool
    from suzent.tools.creative.video_tool import VideoGenerationTool, VideoStatusTool
    from suzent.tools.creative.image_generation_tool import ImageGenerationTool
    from suzent.tools.creative.image_edit_tool import ImageEditTool
    from suzent.tools.creative.visual_analysis_tool import VisualAnalysisTool
    from suzent.tools.recall import MemorySearchTool, MemoryUpdateTool
    from suzent.tools.recall import SessionSearchTool, VaultHistoryTool
    from suzent.tools.render_ui_tool import RenderUITool
    from suzent.tools.ask_question_tool import AskQuestionTool
    from suzent.tools.location_tool import GetLocationTool
    from suzent.tools.send_file_tool import SendFileTool
    from suzent.tools.restart_tool import RestartSuzentTool
    from suzent.tools.agents import AgentTool
    from suzent.tools.agents import (
        AgentListTool,
        AgentReadTool,
        AgentSendTool,
        AgentStopTool,
        RegentSendTool,
    )

    builtin = (
        ReadFileTool,
        WriteFileTool,
        EditFileTool,
        GlobTool,
        GrepTool,
        RunCommandTool,
        StartCommandTool,
        CheckCommandTool,
        StopCommandTool,
        RestartSuzentTool,
        BrowsingTool,
        WebpageTool,
        WebSearchTool,
        AskQuestionTool,
        GetLocationTool,
        SendFileTool,
        GoalTool,
        TaskCreateTool,
        TaskUpdateTool,
        TaskListTool,
        ScheduleTool,
        RenderUITool,
        VideoGenerationTool,
        VideoStatusTool,
        ImageGenerationTool,
        ImageEditTool,
        VisualAnalysisTool,
        SpeakTool,
        SocialMessageTool,
        SkillTool,
        MemorySearchTool,
        MemoryUpdateTool,
        SessionSearchTool,
        VaultHistoryTool,
        AgentTool,
        AgentListTool,
        AgentReadTool,
        AgentSendTool,
        AgentStopTool,
        RegentSendTool,
        FocalBoardTool,
        FocalDispatchTool,
        FocalScheduleTool,
        FocalNotesTool,
        FocalMailboxTool,
        FocalMessageTool,
        FocalReactionTool,
    )
    return builtin + _plugin_tool_classes(builtin)


def _plugin_tool_classes(builtin: tuple) -> tuple:
    """Enabled plugins' tools, minus any whose names would shadow another tool."""
    from suzent.plugins import get_plugin_manager

    names = {cls.name for cls in builtin}
    runtime_names = {cls.tool_name for cls in builtin}
    accepted = []
    for cls in get_plugin_manager().tool_classes():
        if cls.name in names or cls.tool_name in runtime_names:
            logger.warning(
                f"Plugin tool {cls.name} ({cls.tool_name}) clashes with an "
                "existing tool and was skipped"
            )
            continue
        names.add(cls.name)
        runtime_names.add(cls.tool_name)
        accepted.append(cls)
    return tuple(accepted)


CAPABILITY_DESCRIPTIONS = {
    "Filesystem": "Read, search, create, and modify files in the configured workspace.",
    "Shell": "Run bounded commands and control long-running background processes.",
    "Web": "Search the web, retrieve pages, and interact with browser-based content.",
    "Tasks & goals": "Plan durable goals and track structured project tasks.",
    "Orchestration": "Load skills and delegate bounded work to sub-agents.",
    "Interaction": "Ask the user a question and render interfaces in the chat.",
    "Creative": "Generate, inspect, speak, or share rich media and social content.",
    "Memory & recall": "Search and correct durable memory, and retrieve relevant past sessions.",
}

TOOL_DESCRIPTION_OVERRIDES = {
    "SkillTool": "Load a skill's instructions before starting work the skill covers.",
    "BrowsingTool": "Open and interact with browser pages, including navigation, clicks, forms, and screenshots.",
    "AskQuestionTool": "Pause execution to ask the user a focused question when their input is required.",
    "GetLocationTool": "Ask you to share your phone's current location, once, when a request depends on it.",
    "GoalTool": "Create, inspect, and complete a durable goal that can continue across agent turns.",
    "TaskCreateTool": "List the steps of the current job, or create durable project tasks with dependencies and assignees.",
    "TaskUpdateTool": "Update the status, ownership, description, or dependencies of one or more steps or tasks.",
    "TaskListTool": "List project tasks and their current status, ownership, and dependency relationships.",
    "ScheduleTool": "Schedule a later turn in this conversation, on a delay, an interval, or a cron expression.",
    "AgentListTool": "List, filter, or full-text search local project sessions and paired remote Suzent agents.",
    "AgentReadTool": "Read an accessible agent session's transcript, with optional pagination and role filtering.",
    "AgentSendTool": "Durably send a message to another agent session and wake it.",
    "AgentStopTool": "Stop an active local or paired remote agent session.",
    "RenderUITool": "Render an interactive interface such as a form, table, card, or action panel.",
    "VideoGenerationTool": "Generate a video from text or a reference image and return a persistent job ID.",
    "VideoStatusTool": "Check a video job and save its completed video to the conversation.",
    "SpeakTool": "Convert a response to speech and return playable audio to the conversation.",
    "SendFileTool": "Deliver finished files to the user in the chat app they wrote from, or as attachments on desktop and phone.",
    "SocialMessageTool": "Send a message through a configured social channel after approval.",
}


def _humanize_tool_name(name: str) -> str:
    without_suffix = re.sub(r"Tool$", "", name)
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", without_suffix)


def _tool_description(cls: type) -> str:
    explicit = getattr(cls, "description", None)
    if explicit:
        return str(explicit)
    if cls.name in TOOL_DESCRIPTION_OVERRIDES:
        return TOOL_DESCRIPTION_OVERRIDES[cls.name]
    documentation = cls.__dict__.get("__doc__") or inspect.getdoc(cls.forward) or ""
    paragraph = documentation.split("\n\n", 1)[0].replace("\n", " ").strip()
    return paragraph or f"Use the {_humanize_tool_name(cls.name).lower()} tool."


def get_tool_capabilities() -> List[Dict[str, object]]:
    """Return the user-facing capability catalog with rich tool metadata."""
    capabilities: Dict[str, list[dict[str, object]]] = {}
    for cls in _all_tool_classes():
        capability = getattr(cls, "group", "")
        if not capability:
            continue
        label = str(capability.value if hasattr(capability, "value") else capability)
        capabilities.setdefault(label, []).append(
            {
                "id": cls.name,
                "name": getattr(cls, "display_name", None)
                or _humanize_tool_name(cls.name),
                "description": _tool_description(cls),
                "runtimeName": cls.tool_name,
                "requiresApproval": bool(cls.requires_approval),
                "builtin": bool(getattr(cls, "builtin", False)),
                # Unchecking a deferrable tool demotes it to the ToolSearch pool
                # rather than denying it, so the picker has to say which of the
                # two an empty checkbox means.
                "deferrable": bool(getattr(cls, "deferrable", True)),
            }
        )
    return [
        {
            "id": re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-"),
            "label": label,
            "description": CAPABILITY_DESCRIPTIONS.get(label, ""),
            "tools": tools,
        }
        for label, tools in capabilities.items()
    ]


def get_tool_summaries(tool_names: List[str]) -> List[Dict[str, str]]:
    """Display metadata for the named tools, in the order given."""
    classes = {cls.name: cls for cls in _all_tool_classes()}
    return [
        {
            "id": name,
            "name": getattr(classes[name], "display_name", None)
            or _humanize_tool_name(name),
            "description": _tool_description(classes[name]),
            "runtimeName": classes[name].tool_name,
        }
        for name in tool_names
        if name in classes
    ]


def get_builtin_tool_names() -> List[str]:
    """Registry keys of the tools the user cannot turn off.

    Read off the classes rather than the ``BUILTIN_TOOL_NAMES`` constant, so a
    tool that sets ``builtin = True`` is honoured even before the import-light
    copy in ``names`` catches up.
    """
    return [cls.name for cls in _all_tool_classes() if getattr(cls, "builtin", False)]


def group_tools_by_capability(tool_names: List[str]) -> Dict[str, List[str]]:
    """Group selected registry keys by their owning capability ID."""
    selected = set(tool_names)
    grouped: Dict[str, List[str]] = {}
    for capability in get_tool_capabilities():
        capability_tools = [
            tool["id"] for tool in capability["tools"] if tool["id"] in selected
        ]
        if capability_tools:
            grouped[str(capability["id"])] = capability_tools
    return grouped


def _build_registry() -> Dict[str, Union[Callable, PydanticTool]]:
    """Import all Tool classes and build the registry."""
    registry: Dict[str, Union[Callable, PydanticTool]] = {}
    for cls in _all_tool_classes():
        try:
            registry[cls.name] = _make_tool(cls)
        except Exception as e:
            logger.error(f"Failed to register tool {cls.name}: {e}")

    return registry


def _get_registry() -> Dict[str, Union[Callable, PydanticTool]]:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = _build_registry()
    return _REGISTRY


# ---------------------------------------------------------------------------
# Public API (unchanged from before – agent_manager.py keeps working)
# ---------------------------------------------------------------------------


def get_tool_function(tool_name: str) -> Optional[Union[Callable, PydanticTool]]:
    """Get a tool function by its class name (e.g. "ReadFileTool").

    Returns a plain function or ``pydantic_ai.Tool`` object, both valid
    for ``Agent(tools=[...])``.
    """
    registry = _get_registry()
    fn = registry.get(tool_name)
    if fn is None:
        logger.warning(f"Tool function not found: {tool_name}")
    return fn


def get_deferred_tool_functions(exclude: set[str]) -> list[PydanticTool]:
    """Build fresh deferred tools for Pydantic AI's native ToolSearch capability."""
    tools: list[PydanticTool] = []
    for cls in _all_tool_classes():
        if cls.name in exclude or not getattr(cls, "deferrable", True):
            continue
        try:
            tool = _make_tool(cls, defer_loading=True)
        except Exception as exc:
            logger.error(f"Failed to register deferred tool {cls.name}: {exc}")
            continue
        if isinstance(tool, PydanticTool):
            tools.append(tool)
    return tools


@functools.cache
def _name_indexes() -> tuple[Dict[str, str], Dict[str, str]]:
    """``(runtime name -> class name, class name -> runtime name)``."""
    classes = _all_tool_classes()
    return (
        {cls.tool_name: cls.name for cls in classes},
        {cls.name: cls.tool_name for cls in classes},
    )


def get_tool_class(name: str) -> Optional[type]:
    """The tool class for a model-facing name or a class name."""
    for cls in _all_tool_classes():
        if name in (cls.tool_name, cls.name):
            return cls
    return None


def get_tool_class_name(runtime_name: str) -> Optional[str]:
    """Resolve a model-facing function name to its Suzent tool class name."""
    return _name_indexes()[0].get(runtime_name)


@functools.cache
def get_model_excluded_metadata() -> dict[str, frozenset[str]]:
    return {
        cls.tool_name: cls.model_excluded_metadata
        for cls in _all_tool_classes()
        if cls.model_excluded_metadata
    }


def get_tool_runtime_name(class_name: str) -> Optional[str]:
    """Resolve a Suzent tool class name to its model-facing function name."""
    return _name_indexes()[1].get(class_name)


def list_available_tools() -> List[str]:
    """List all available tool names (class-name style)."""
    return sorted(_get_registry().keys())


def list_configurable_tools() -> List[str]:
    """List user-facing tool toggles, excluding capability implementation tools."""
    return sorted(cls.name for cls in _all_tool_classes() if getattr(cls, "group", ""))


def get_tool_registry() -> Dict[str, Union[Callable, PydanticTool]]:
    """Get a copy of the full tool function registry."""
    return _get_registry().copy()


def get_tool_session_guidance_entries(tool_names: List[str]) -> List[Dict[str, object]]:
    """Collect deduplicated session guidance entries from selected tools.

    Each entry includes the tool name, priority, and guidance text. Entries are
    sorted by each tool class's ``guidance_priority`` value.
    """
    classes_by_name = {cls.name: cls for cls in _all_tool_classes()}
    collected: list[tuple[int, str, str]] = []
    seen: set[str] = set()

    for name in tool_names:
        cls = classes_by_name.get(name)
        if cls is None:
            continue

        guidance = getattr(cls, "session_guidance", None)
        if not guidance or guidance in seen:
            continue

        seen.add(guidance)
        collected.append((getattr(cls, "guidance_priority", 100), cls.name, guidance))

    collected.sort(key=lambda item: (item[0], item[1]))
    return [
        {"priority": priority, "tool_name": tool_name, "guidance": guidance}
        for priority, tool_name, guidance in collected
    ]


def get_tool_session_guidance(tool_names: List[str]) -> List[str]:
    """Collect deduplicated session guidance text from selected tools."""
    return [
        entry["guidance"] for entry in get_tool_session_guidance_entries(tool_names)
    ]
