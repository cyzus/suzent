"""Track user-started background commands independently of chat turns."""

from __future__ import annotations

import asyncio
import re
import threading
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from suzent.sandbox import SandboxManager

from pydantic import BaseModel, Field

from suzent.logger import get_logger
from suzent.utils import format_elapsed

logger = get_logger(__name__)
_OUTPUT_LIMIT = 8000
# The completion notice is delivered as a system reminder, whose budget is
# 6,000 characters in all; the full output stays reachable through check_command.
_NOTICE_OUTPUT_LIMIT = 4000
# Colour codes in a test runner's output cost the parent tokens and show up as
# junk in the chat's trigger row.
_ANSI = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])"
)
_HISTORY_LIMIT = 256


class BackgroundCommand(BaseModel):
    task_id: str
    command_id: str
    kind: Literal["shell"] = "shell"
    parent_chat_id: str
    chat_id: str = ""
    description: str
    tools_allowed: list[str] = Field(default_factory=list)
    mode: Literal["host", "sandbox"]
    status: Literal["running", "completed", "failed", "cancelled"] = "running"
    started_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    finished_at: str | None = None
    result_summary: str = ""
    error: str | None = None
    exit_code: int | None = None
    offset: int = Field(default=0, exclude=True)
    consumed: bool = Field(default=False, exclude=True)
    notified: bool = Field(default=False, exclude=True)
    command: str = Field(default="", exclude=True)
    cwd: str | None = Field(default=None, exclude=True)
    pr_capture_urls: list[str] = Field(default_factory=list, exclude=True)
    pr_line_carry: str = Field(default="", exclude=True)


_MAX_CAPTURED_PR_URLS = 16
_MAX_PR_LINE_CARRY = 256


def _record_pr_urls_from_chunk(
    task: BackgroundCommand,
    chunk: str,
    *,
    flush: bool = False,
) -> None:
    """Incrementally preserve standalone PR URL lines before output tail truncation."""
    if not task.command or "gh" not in task.command.lower():
        return
    if len(task.pr_capture_urls) >= _MAX_CAPTURED_PR_URLS:
        return
    combined = task.pr_line_carry + chunk
    if not combined:
        return
    if flush:
        scan_text = combined
        task.pr_line_carry = ""
    else:
        last_nl = combined.rfind("\n")
        if last_nl < 0:
            task.pr_line_carry = combined[-_MAX_PR_LINE_CARRY:]
            return
        scan_text = combined[: last_nl + 1]
        task.pr_line_carry = combined[last_nl + 1 :][-_MAX_PR_LINE_CARRY:]

    if "/pull/" not in scan_text:
        return
    from suzent.core.git_pr_capture import extract_standalone_pr_url_lines

    existing_lower = {u.lower() for u in task.pr_capture_urls}
    for url in extract_standalone_pr_url_lines(scan_text):
        if url.lower() not in existing_lower:
            existing_lower.add(url.lower())
            task.pr_capture_urls.append(url)
            if len(task.pr_capture_urls) >= _MAX_CAPTURED_PR_URLS:
                break


def _elapsed(task: BackgroundCommand) -> str:
    """How long the command ran, so the agent can size its next wait."""
    started = datetime.fromisoformat(task.started_at)
    finished = (
        datetime.fromisoformat(task.finished_at)
        if task.finished_at
        else datetime.now(UTC)
    )
    return format_elapsed((finished - started).total_seconds())


class BackgroundCommands:
    def __init__(self) -> None:
        self._commands: dict[str, BackgroundCommand] = {}
        self._lock = threading.RLock()
        self._sandbox_managers: dict[str, SandboxManager] = {}
        self._worker: asyncio.Task[None] | None = None

    def register(
        self,
        chat_id: str,
        command_id: str,
        description: str,
        mode: Literal["host", "sandbox"],
        manager: SandboxManager | None = None,
        *,
        command: str = "",
        cwd: str | None = None,
        initial_output: str = "",
    ) -> None:
        task = BackgroundCommand(
            task_id=f"shell_{command_id}",
            command_id=command_id,
            parent_chat_id=chat_id,
            description=description,
            mode=mode,
            command=command,
            cwd=cwd,
        )
        if initial_output:
            _record_pr_urls_from_chunk(task, initial_output)
        with self._lock:
            self._commands[task.task_id] = task
            if manager is not None:
                self._sandbox_managers[task.task_id] = manager
            finished = [
                key
                for key, value in self._commands.items()
                if value.status != "running" and (value.consumed or value.notified)
            ]
            for key in finished[: max(0, len(self._commands) - _HISTORY_LIMIT)]:
                del self._commands[key]
                self._sandbox_managers.pop(key, None)

    def list_tasks(self, chat_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            return [
                task.model_dump()
                for task in self._commands.values()
                if chat_id is None or task.parent_chat_id == chat_id
            ]

    def get(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            task = self._commands.get(task_id)
            return task.model_dump() if task else None

    def observe(
        self,
        chat_id: str,
        command_id: str,
        result: dict[str, Any],
        *,
        consumed: bool = False,
    ) -> None:
        finished_snapshot: tuple[str, str, int | None, str | None] | None = None
        with self._lock:
            task = self._commands.get(f"shell_{command_id}")
            if task is None or task.parent_chat_id != chat_id:
                return
            if result.get("done") and consumed:
                task.consumed = True
                if task.status == "running":
                    # A tool read may overlap the monitor; do not append its
                    # independently-offset output to the monitor buffer.
                    if result.get("output"):
                        consumed_output = str(result["output"])
                        _record_pr_urls_from_chunk(task, consumed_output, flush=True)
                        task.result_summary = consumed_output[-_OUTPUT_LIMIT:]
                    result = {**result, "output": ""}
            if task.status != "running":
                return
            output = str(result.get("output") or "")
            if output:
                _record_pr_urls_from_chunk(task, output, flush=bool(result.get("done")))
            elif result.get("done"):
                _record_pr_urls_from_chunk(task, "", flush=True)
            task.result_summary = (task.result_summary + output)[-_OUTPUT_LIMIT:]
            task.offset = result.get("offset", task.offset)
            if result.get("done"):
                task.exit_code = result.get("exit_code")
                task.status = "completed" if task.exit_code == 0 else "failed"
                task.error = result.get("error") or (
                    f"Command exited with code {task.exit_code}"
                    if task.status == "failed"
                    else None
                )
                task.finished_at = datetime.now(UTC).isoformat()
                if task.command:
                    capture_output = (
                        "\n".join(task.pr_capture_urls) + "\n" + task.result_summary
                        if task.pr_capture_urls
                        else task.result_summary
                    )
                    finished_snapshot = (
                        task.command,
                        capture_output,
                        task.exit_code,
                        task.cwd,
                    )

        if finished_snapshot is not None:
            from suzent.core.git_pr_capture import observe_shell_pr_activity

            cmd_text, out_text, exit_code, cwd = finished_snapshot
            observe_shell_pr_activity(
                chat_id, cmd_text, out_text, exit_code=exit_code, cwd=cwd
            )

    def suppress_wakeup(self, task_id: str) -> bool:
        with self._lock:
            task = self._commands.get(task_id)
            return bool(task and (task.consumed or task.status == "cancelled"))

    def cancel(self, chat_id: str, command_id: str) -> None:
        with self._lock:
            task = self._commands.get(f"shell_{command_id}")
            if task and task.parent_chat_id == chat_id:
                task.consumed = True
                task.status = "cancelled"
                task.error = None
                task.finished_at = datetime.now(UTC).isoformat()

    def remove_chat(self, chat_id: str) -> None:
        with self._lock:
            for key in list(self._commands):
                if self._commands[key].parent_chat_id == chat_id:
                    del self._commands[key]
                    self._sandbox_managers.pop(key, None)

    def _poll(self, task: BackgroundCommand) -> dict[str, Any]:
        if task.mode == "host":
            from suzent.tools.shell.host_process_registry import HostProcessRegistry

            return HostProcessRegistry().poll(
                task.parent_chat_id, task.command_id, task.offset
            )
        with self._lock:
            manager = self._sandbox_managers.get(task.task_id)
        if manager is None:
            raise KeyError(task.task_id)
        return manager.poll_process(task.parent_chat_id, task.command_id, task.offset)

    def _poll_running(self) -> None:
        with self._lock:
            tasks = [
                task.model_copy()
                for task in self._commands.values()
                if task.status == "running"
            ]
        for task in tasks:
            try:
                result = self._poll(task)
            except KeyError:
                result = {"done": True, "error": "Command is no longer available"}
            except Exception:  # noqa: BLE001 - backend failures must not stop other commands
                logger.warning(f"Could not check background command {task.task_id}")
                continue
            self.observe(task.parent_chat_id, task.command_id, result)

    def _notify_finished(self) -> None:
        from suzent.core.agent_inbox import enqueue_agent_message

        with self._lock:
            for task in self._commands.values():
                if (
                    task.status not in ("completed", "failed")
                    or task.consumed
                    or task.notified
                ):
                    continue
                try:
                    enqueue_agent_message(
                        message_id=f"shell-result-{task.command_id}",
                        target_chat_id=task.parent_chat_id,
                        sender_chat_id=None,
                        kind="background_task_result",
                        content=(
                            f"Background shell command {task.command_id} {task.status}.\n"
                            f"Task: {task.description}\nExit code: {task.exit_code}\n"
                            f"Elapsed: {_elapsed(task)}\n"
                            f"{task.error or ''}\nOutput (last {_NOTICE_OUTPUT_LIMIT} characters):\n"
                            f"{_ANSI.sub('', task.result_summary)[-_NOTICE_OUTPUT_LIMIT:]}\n"
                            "Use check_command for the retained full output if needed."
                        ),
                        payload={"task_id": task.task_id, "kind": "shell"},
                    )
                    task.notified = True
                except Exception:  # noqa: BLE001 - backend failures must not stop other commands
                    logger.warning(f"Could not enqueue completion for {task.task_id}")

    async def tick(self) -> None:
        await asyncio.to_thread(self._poll_running)
        self._notify_finished()

    async def start(self) -> None:
        if self._worker is None:
            self._worker = asyncio.create_task(self._run(), name="background_commands")

    async def _run(self) -> None:
        while True:
            await self.tick()
            await asyncio.sleep(1)

    async def stop(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
            self._worker = None

    def begin_stop(self, chat_id: str, command_id: str) -> bool:
        with self._lock:
            task = self._commands.get(f"shell_{command_id}")
            if task is None or task.parent_chat_id != chat_id:
                return False
            previous = task.consumed
            task.consumed = True
            return previous

    def finish_stop(
        self, chat_id: str, command_id: str, stopped: bool, previously_consumed: bool
    ) -> None:
        if stopped:
            self.cancel(chat_id, command_id)
            return
        with self._lock:
            task = self._commands.get(f"shell_{command_id}")
            if task and task.parent_chat_id == chat_id:
                task.consumed = previously_consumed

    async def stop_command(self, task_id: str) -> bool:
        task = self.get(task_id)
        if not task or task["status"] != "running":
            return False
        # Suppress completion before signalling the process, including racing polls.
        previous = self.begin_stop(task["parent_chat_id"], task["command_id"])
        stopped = False
        try:
            if task["mode"] == "host":
                from suzent.tools.shell.host_process_registry import HostProcessRegistry

                stopped = await asyncio.to_thread(
                    HostProcessRegistry().kill,
                    task["parent_chat_id"],
                    task["command_id"],
                )
            else:
                with self._lock:
                    manager = self._sandbox_managers[task_id]
                stopped = await asyncio.to_thread(
                    manager.kill_process, task["parent_chat_id"], task["command_id"]
                )
        except Exception:  # noqa: BLE001 - backend failures must not stop other commands
            logger.warning(f"Could not stop background command {task_id}")
        finally:
            self.finish_stop(
                task["parent_chat_id"], task["command_id"], stopped, previous
            )
        return stopped

    def silence_for_chat(self, chat_id: str) -> list[str]:
        """Keep a chat's commands from waking it when they finish.

        Returns the ids of the commands still running.
        """
        with self._lock:
            running = []
            for task in self._commands.values():
                if task.parent_chat_id != chat_id:
                    continue
                task.consumed = True
                if task.status == "running":
                    running.append(task.task_id)
        return running

    async def stop_for_chat(self, chat_id: str) -> list[str]:
        """Stop a chat's running commands and silence any result not yet seen.

        Returns the descriptions of the commands that were stopped.
        """
        # Silence first: the stopped turn can finish while a kill is still
        # waiting, and a result in the inbox would then start a new turn. A
        # stop that fails or finds the command already exited keeps this mark.
        running = self.silence_for_chat(chat_id)
        stopped: list[str] = []
        for task_id in running:
            if await self.stop_command(task_id):
                task = self.get(task_id)
                stopped.append(task["description"] if task else task_id)
        return stopped


_commands = BackgroundCommands()


def get_background_commands() -> BackgroundCommands:
    return _commands
