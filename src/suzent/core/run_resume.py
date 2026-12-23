"""Carry chat runs across a backend restart.

Two things stop a run without anyone deciding the run is over: the backend
quitting (the desktop app closing, an update, a crash) and the agent restarting
Suzent itself, typically after changing Suzent's own code. Both leave the turn
half done, and before this module the user had to notice and ask again.

Each run that could be continued writes a small marker file when it starts and
removes it when it ends. A run that ends because the process is going away
keeps its marker, and so does one killed outright. On the next start the
markers name the chats to pick up: each continues from its last saved history
as a background turn the open window attaches to.

Work that was in flight is never repeated. A tool call that was still running
gets a result saying it was interrupted and its effect is unknown, so the model
checks before trying again. The one call whose outcome is known is the
``restart_suzent`` call that caused the restart: it gets "restarted".

The restart itself leaves the server through the usual graceful shutdown. The
``__main__`` block of :mod:`suzent.server` then relaunches the backend in the
way its launcher understands; see :func:`relaunch_backend`.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

from suzent.logger import get_logger

logger = get_logger(__name__)

# The exit code a supervisor reads as "start me again". The background service
# already uses it for its memory recycle, and its service definitions restart
# on it.
RESTART_EXIT_CODE = 75
# Set by launchers that restart the backend on RESTART_EXIT_CODE themselves.
SUPERVISED_ENV = "SUZENT_SUPERVISED_RESTART"

RESTART_TOOL_NAME = "restart_suzent"
# Consecutive automatic continuations of the same chat before giving up, so a
# turn that brings the backend down every time it runs cannot loop forever.
MAX_RESUME_ATTEMPTS = 2
# Long enough for an open window to reconnect its event stream first, so it
# sees the continued turn start instead of finding it already running.
RESUME_DELAY_SECONDS = 3.0
# Agent-requested restarts allowed in a rolling window, so an agent that keeps
# restarting (a fix that never works, a loop in its plan) is stopped.
MAX_RESTARTS = 3
RESTART_WINDOW_SECONDS = 600.0

TRIGGER_HEADER = "[Suzent restarted]"
RESTART_TRIGGER = (
    f"{TRIGGER_HEADER}\n"
    "Suzent restarted as you asked and is running again. The restart_suzent "
    "call has its result; carry on with the task."
)
RESUME_TRIGGER = (
    f"{TRIGGER_HEADER}\n"
    "Suzent stopped while this turn was running and has started again. Carry "
    "on with the task from where it stopped."
)
INTERRUPTED_RESULT = (
    "Interrupted: Suzent stopped while this tool was running, so its result was "
    "lost and it may or may not have taken effect. Check before running it again."
)

_exiting = False
_restart_requested = False
_relaunch_supported = False


def _resume_dir() -> Path:
    from suzent.config import RUNTIME_DIR

    return RUNTIME_DIR / "resume"


def _marker_path(chat_id: str) -> Path:
    return _resume_dir() / "runs" / f"{quote(chat_id, safe='')}.json"


def _restart_path() -> Path:
    return _resume_dir() / "restart.json"


def _now() -> str:
    return datetime.now().astimezone().isoformat()


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def _read_json(path: Path) -> Optional[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _json_safe(config: dict[str, Any]) -> dict[str, Any]:
    """The parts of a turn's config a later turn can be rebuilt from."""
    safe: dict[str, Any] = {}
    for key, value in config.items():
        if key.startswith("_"):
            continue
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            continue
        safe[key] = value
    return safe


# --- process state ---------------------------------------------------------


def mark_exiting() -> None:
    """Note that the process is shutting down, so runs it stops keep their markers."""
    global _exiting
    _exiting = True


def process_exiting() -> bool:
    if _exiting:
        return True
    return bool(getattr(_uvicorn_server(), "should_exit", False))


def _uvicorn_server() -> Any:
    # Only a process already running the server has one; importing the
    # server module here would build a whole app in, say, a CLI process.
    module = sys.modules.get("suzent.server")
    app = getattr(module, "app", None)
    return getattr(getattr(app, "state", None), "uvicorn_server", None)


def enable_relaunch() -> None:
    """Called by the server's ``__main__``, the only runner that can relaunch."""
    global _relaunch_supported
    _relaunch_supported = True


def relaunch_supported() -> bool:
    return _relaunch_supported


def restart_requested() -> bool:
    return _restart_requested


# --- run markers -------------------------------------------------------------


def begin_run(chat_id: str, run_id: str, user_id: str, config: dict[str, Any]) -> None:
    """Record that a run that can be continued has started."""
    try:
        path = _marker_path(chat_id)
        previous = _read_json(path) or {}
        attempts = (
            int(previous.get("resume_attempts") or 0) if previous.get("pending") else 0
        )
        _write_json(
            path,
            {
                "chat_id": chat_id,
                "run_id": run_id,
                "user_id": user_id,
                "config": _json_safe(config),
                "started_at": _now(),
                "resume_attempts": attempts,
            },
        )
    except Exception as exc:
        logger.warning(f"Could not record run {run_id} of {chat_id}: {exc}")


def end_run(chat_id: str, run_id: str) -> None:
    """Forget a run that ended on its own; keep one the process is abandoning."""
    if process_exiting():
        logger.info(f"Keeping run {run_id} of {chat_id} to continue after restart")
        return
    path = _marker_path(chat_id)
    marker = _read_json(path)
    if marker is not None and marker.get("run_id") not in (run_id, None):
        return
    path.unlink(missing_ok=True)


def take_run_markers() -> list[dict[str, Any]]:
    """Every run the previous process left unfinished, removing the markers."""
    folder = _resume_dir() / "runs"
    if not folder.is_dir():
        return []
    markers: list[dict[str, Any]] = []
    for path in sorted(folder.glob("*.json")):
        marker = _read_json(path)
        path.unlink(missing_ok=True)
        if marker and marker.get("chat_id"):
            markers.append(marker)
    return markers


# --- restart requests ----------------------------------------------------------


def _restart_log_path() -> Path:
    return _resume_dir() / "restarts.json"


def _recent_restarts(now: float) -> list[float]:
    log = _read_json(_restart_log_path()) or {}
    return [
        moment
        for moment in log.get("restarts") or []
        if isinstance(moment, (int, float)) and now - moment < RESTART_WINDOW_SECONDS
    ]


def restart_wait_seconds() -> float:
    """How long until another agent-requested restart is allowed; 0 if now."""
    now = time.time()
    recent = sorted(_recent_restarts(now))
    if len(recent) < MAX_RESTARTS:
        return 0.0
    return recent[-MAX_RESTARTS] + RESTART_WINDOW_SECONDS - now


def request_restart(chat_id: str, tool_call_id: str, messages: list[Any]) -> None:
    """Save the run that asked for the restart, then have the server stop.

    The history is saved with the restart call itself in it: the call's result
    is what the run continues from, and nothing else records it.
    """
    global _restart_requested
    from pydantic_core import to_jsonable_python

    _write_json(
        _restart_path(),
        {
            "chat_id": chat_id,
            "tool_call_id": tool_call_id,
            "requested_at": _now(),
            "message_history": to_jsonable_python(messages),
        },
    )
    now = time.time()
    _write_json(_restart_log_path(), {"restarts": [*_recent_restarts(now), now]})
    _restart_requested = True
    mark_exiting()
    if os.getenv("SUZENT_RUN_MODE") == "service":
        os.environ["SUZENT_SERVICE_RECYCLE"] = "1"
    server = _uvicorn_server()
    if server is not None:
        server.should_exit = True


def request_recycle() -> None:
    """Have the server stop and start again from the same path, with no run to resume."""
    global _restart_requested
    _restart_requested = True
    mark_exiting()
    if os.getenv("SUZENT_RUN_MODE") == "service":
        os.environ["SUZENT_SERVICE_RECYCLE"] = "1"
    server = _uvicorn_server()
    if server is not None:
        server.should_exit = True


def take_restart_request() -> Optional[dict[str, Any]]:
    path = _restart_path()
    request = _read_json(path)
    path.unlink(missing_ok=True)
    return request if request and request.get("chat_id") else None


def relaunch_backend(port: int) -> None:
    """Start this backend again after it shut down for a restart. Never returns.

    A launcher that restarts on RESTART_EXIT_CODE (the desktop app, the CLI,
    the background service) gets that exit code, so it stays the one process
    that owns the backend. Anything else is replaced in place: on POSIX by
    exec, which keeps the PID its parent knows; on Windows, which has no exec,
    by a child this process waits on and whose exit code it passes on.
    """
    from suzent.logger import logger as root_logger

    # Same port, so a window that knows the old one finds the new backend.
    os.environ["SUZENT_PORT"] = str(port)
    root_logger.info("Restarting Suzent backend")
    root_logger.complete()
    sys.stdout.flush()
    sys.stderr.flush()
    from suzent.core.data_dir_lock import release_for_process

    # On Windows the successor starts while this process waits on it, so it
    # could never take the data dir lock if this process kept it.
    release_for_process()
    if os.getenv("SUZENT_RUN_MODE") == "service" or os.getenv(SUPERVISED_ENV) == "1":
        from suzent.service.runtime import release_active_lock

        release_active_lock()
        os._exit(RESTART_EXIT_CODE)
    argv = [sys.executable, "-m", "suzent.server", *sys.argv[1:]]
    if sys.platform == "win32":
        os._exit(subprocess.call(argv))
    os.execv(sys.executable, argv)


# --- history repair --------------------------------------------------------------


@dataclass
class Continuation:
    """A run's history made ready to continue, and how its tool cards settle."""

    history: list[Any]
    settled_tools: dict[str, tuple[str, str]]


def prepare_continuation(
    messages: list[Any],
    restart_call_id: Optional[str] = None,
    restart_result: str = "",
) -> Optional[Continuation]:
    """Answer every tool call the stop left open, or None if nothing is left to do.

    A history that ends in a finished reply has nothing to continue. One that
    ends in a request (a prompt or tool results the model never answered) or
    in calls without results continues from there.
    """
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        ToolCallPart,
        ToolReturnPart,
    )

    from suzent.core.chat_processor import _collect_unprocessed_tool_call_ids

    if not messages:
        return None
    pending = _collect_unprocessed_tool_call_ids(messages)
    if not pending and not isinstance(messages[-1], ModelRequest):
        return None

    history: list[Any] = []
    settled: dict[str, tuple[str, str]] = {}
    for message in messages:
        history.append(message)
        if not isinstance(message, ModelResponse):
            continue
        returns = []
        for part in message.parts:
            if not isinstance(part, ToolCallPart) or part.tool_call_id not in pending:
                continue
            if part.tool_call_id == restart_call_id:
                content, outcome, state = restart_result, "success", "completed"
            else:
                content, outcome, state = INTERRUPTED_RESULT, "failed", "error"
            returns.append(
                ToolReturnPart(
                    tool_name=part.tool_name,
                    content=content,
                    tool_call_id=part.tool_call_id,
                    outcome=outcome,
                )
            )
            settled[part.tool_call_id] = (state, content)
        if returns:
            history.append(ModelRequest(parts=returns))
    return Continuation(history=history, settled_tools=settled)


def settle_display_tools(
    messages: list[Any], settled: dict[str, tuple[str, str]]
) -> list[Any]:
    """Give the transcript's open tool cards the results the history now has."""
    if not settled:
        return messages
    updated: list[Any] = []
    for message in messages:
        parts = message.get("parts") if isinstance(message, dict) else None
        if not isinstance(parts, list):
            updated.append(message)
            continue
        new_parts = []
        for part in parts:
            call_id = part.get("toolCallId") if isinstance(part, dict) else None
            if call_id in settled and part.get("type") == "tool":
                state, output = settled[call_id]
                part = {
                    **{k: v for k, v in part.items() if k != "approvalId"},
                    "state": state,
                    "output": output,
                    "outcome": "success" if state == "completed" else "interrupted",
                }
            new_parts.append(part)
        updated.append({**message, "parts": new_parts})
    return updated


# --- startup ---------------------------------------------------------------------


def _load_history(chat_id: str) -> list[Any]:
    from suzent.core.agent_serializer import deserialize_state
    from suzent.database import get_database

    chat = get_database().get_chat(chat_id)
    if chat is None or not chat.agent_state:
        return []
    state = deserialize_state(chat.agent_state)
    return list((state or {}).get("message_history") or [])


def _restart_history(request: dict[str, Any]) -> list[Any]:
    from pydantic_ai.messages import ModelMessagesTypeAdapter

    try:
        return list(
            ModelMessagesTypeAdapter.validate_python(request.get("message_history"))
        )
    except Exception as exc:
        logger.warning(f"Could not read the restarted run's history: {exc}")
        return []


def _restart_result(request: dict[str, Any]) -> str:
    from suzent.version import get_backend_commit, get_backend_version, short_commit

    build = get_backend_version()
    commit = short_commit(get_backend_commit())
    if commit:
        build = f"{build}, commit {commit}"
    return (
        "Suzent restarted successfully and is running the code now on disk "
        f"({build}). Restart requested at {request.get('requested_at')}, "
        f"back up at {_now()}."
    )


def resume_enabled() -> bool:
    from suzent.config import CONFIG

    return bool(getattr(CONFIG, "resume_after_restart", True))


async def resume_interrupted_runs(delay: float = RESUME_DELAY_SECONDS) -> int:
    """Continue the runs the previous process left unfinished. Returns how many."""
    await asyncio.sleep(delay)
    restart = take_restart_request()
    markers = {marker["chat_id"]: marker for marker in take_run_markers()}
    jobs: list[tuple[dict[str, Any], Continuation, str]] = []

    if restart is not None:
        chat_id = restart["chat_id"]
        marker = markers.pop(chat_id, None) or {"chat_id": chat_id}
        continuation = prepare_continuation(
            _restart_history(restart),
            restart_call_id=restart.get("tool_call_id"),
            restart_result=_restart_result(restart),
        )
        if continuation is not None:
            jobs.append((marker, continuation, RESTART_TRIGGER))

    for chat_id, marker in markers.items():
        if not resume_enabled():
            break
        if int(marker.get("resume_attempts") or 0) >= MAX_RESUME_ATTEMPTS:
            logger.warning(
                f"Not continuing chat {chat_id}: it stopped again each of the "
                f"last {MAX_RESUME_ATTEMPTS} times it was continued"
            )
            continue
        if (marker.get("config") or {}).get("social_context"):
            # Its reply would never reach the chat app the message came from.
            continue
        try:
            history = await asyncio.to_thread(_load_history, chat_id)
        except Exception as exc:
            logger.warning(f"Could not load chat {chat_id} to continue it: {exc}")
            continue
        continuation = prepare_continuation(history)
        if continuation is not None:
            jobs.append((marker, continuation, RESUME_TRIGGER))

    started = 0
    for marker, continuation, trigger in jobs:
        try:
            if await _start_continuation(marker, continuation, trigger):
                started += 1
        except Exception as exc:
            logger.warning(f"Could not continue chat {marker.get('chat_id')}: {exc}")
    if started:
        logger.info(f"Continued {started} run(s) interrupted by the last shutdown")
    return started


async def _start_continuation(
    marker: dict[str, Any], continuation: Continuation, trigger: str
) -> bool:
    from suzent.agent_manager import build_agent_config
    from suzent.config import CONFIG
    from suzent.core.chat_processor import ChatProcessor
    from suzent.core.stream_registry import stream_controls
    from suzent.core.task_registry import register_background_task
    from suzent.database import get_database

    chat_id = str(marker["chat_id"])
    db = get_database()
    chat = await asyncio.to_thread(db.get_chat, chat_id)
    if chat is None or stream_controls.get(chat_id) is not None:
        return False

    if continuation.settled_tools:
        messages = settle_display_tools(
            list(chat.messages or []), continuation.settled_tools
        )
        await asyncio.to_thread(db.update_chat, chat_id, messages=messages)

    base_config = marker.get("config") or dict(chat.config or {})
    config_override = build_agent_config(base_config, from_client=True)
    _write_json(
        _marker_path(chat_id),
        {
            "chat_id": chat_id,
            "pending": True,
            "resume_attempts": int(marker.get("resume_attempts") or 0) + 1,
        },
    )
    logger.info(f"Continuing chat {chat_id} after restart")
    await register_background_task(
        ChatProcessor().process_background_turn(
            chat_id=chat_id,
            user_id=str(marker.get("user_id") or CONFIG.user_id),
            message_content="",
            config_override=config_override,
            system_reminders=[trigger],
            message_history_override=continuation.history,
            counts_toward_goal=False,
        ),
        task_id=f"resume_after_restart_{chat_id}",
        description=f"Continue chat {chat_id} after restart",
    )
    return True
