"""
Shell command backend
=====================

Provides code execution within agent conversations.
Each chat session gets its own session with persistent storage.

Supports two modes:
- Sandbox mode: Execute in isolated Docker container (requires Docker Desktop)
- Host mode: Execute directly on host machine (restricted to workspace)
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from codecs import getincrementaldecoder
from fnmatch import fnmatchcase
from math import ceil
from pathlib import Path
from typing import Annotated, Any, Callable, Optional

from pydantic import Field
from pydantic_ai import ApprovalRequired, RunContext
from suzent.core.agent_deps import AgentDeps
from suzent.tools.filesystem.file_tool_utils import get_or_create_path_resolver
from suzent.tools.shell.permissions import CommandDecision, evaluate_command_policy
from suzent.tools.base import Tool, ToolErrorCode, ToolGroup, ToolResult

from suzent.logger import get_logger

logger = get_logger(__name__)

# The shell tools only ever run shell commands; the sandbox manager defaults to
# Python, so every call into it pins the language explicitly.
SANDBOX_COMMAND_LANGUAGE = "command"

# Windows CreateProcessW limits lpCommandLine to 32,767 UTF-16 code units.
# Keep inline Base64 payloads comfortably below that ceiling; larger commands
# are staged in a temporary UTF-8 script file that the wrapper deletes right
# after loading into memory.
_WINDOWS_INLINE_BASE64_LIMIT = 24_000

# Configure full UTF-8 I/O inside Windows PowerShell 5.1 and PowerShell 7+:
# - BOM-free UTF-8 for console input/output (also switches the active console
#   code page to 65001 when a console is attached) and $OutputEncoding (native
#   command stdin pipes, which otherwise default to us-ascii in PS 5.1).
# - PlainText rendering on PS 7+ so captured errors do not emit raw ANSI codes.
# - UTF-8 defaults for file redirection (`>`/`>>`/Out-File) and content cmdlets
#   (which otherwise default to UTF-16LE or the ANSI code page in PS 5.1).
#   PS 6+ supports 'utf8NoBOM'; Windows PowerShell 5.1 only accepts 'utf8'.
_WINDOWS_POWERSHELL_PREAMBLE = (
    "$__suzent_utf8 = New-Object System.Text.UTF8Encoding($false); "
    "try { [Console]::InputEncoding = $__suzent_utf8 } catch {}; "
    "try { [Console]::OutputEncoding = $__suzent_utf8 } catch {}; "
    "$OutputEncoding = $__suzent_utf8; "
    "if ($PSStyle) { $PSStyle.OutputRendering = 'PlainText' }; "
    "$__suzent_enc = if ($PSVersionTable.PSVersion.Major -ge 6) { 'utf8NoBOM' } else { 'utf8' }; "
    "$PSDefaultParameterValues['Out-File:Encoding'] = $__suzent_enc; "
    "$PSDefaultParameterValues['Set-Content:Encoding'] = $__suzent_enc; "
    "$PSDefaultParameterValues['Add-Content:Encoding'] = $__suzent_enc; "
    "$PSDefaultParameterValues['Get-Content:Encoding'] = 'utf8'; "
    "$PSDefaultParameterValues['Export-Csv:Encoding'] = $__suzent_enc; "
    "$PSDefaultParameterValues['Import-Csv:Encoding'] = 'utf8'; "
    "$PSDefaultParameterValues['Select-String:Encoding'] = 'utf8'; "
    "$global:LASTEXITCODE = 0; "
)

# Dot-sourcing a ScriptBlock resets $? on the outer command, so propagate the
# final command's status / native exit code from inside the scriptblock itself.
_WINDOWS_POWERSHELL_EPILOGUE = (
    "\n$__suzent_ok = $?\n"
    "if (-not $__suzent_ok) { "
    "if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; "
    "exit 1 }\n"
)

_WINDOWS_TEMP_SCRIPT_LOCAL = threading.local()


def _resolve_windows_shell() -> str:
    """Prefer PowerShell 7 (``pwsh``) when installed, else Windows PowerShell."""
    return shutil.which("pwsh") or "powershell"


def _build_windows_powershell_cmd(
    content: str,
    *,
    shell: Optional[str] = None,
    inline_limit: int = _WINDOWS_INLINE_BASE64_LIMIT,
) -> tuple[list[str], Optional[Path]]:
    """Build a lossless UTF-8 PowerShell invocation for Windows host execution.

    Passes user commands as pure-ASCII Base64 decoded inside PowerShell via
    ``[ScriptBlock]::Create(...)`` instead of raw ``-Command`` text (which
    strips quotes and mangles backslashes) or ``-EncodedCommand`` (which forces
    CLIXML noise onto stderr in Windows PowerShell 5.1). Commands whose Base64
    exceeds ``inline_limit`` are staged in a temporary UTF-8 file instead.
    """
    executable = shell or _resolve_windows_shell()
    script = content + _WINDOWS_POWERSHELL_EPILOGUE
    encoded = base64.b64encode(script.encode("utf-8")).decode("ascii")
    script_path: Optional[Path] = None

    if len(encoded) <= inline_limit:
        loader = (
            ". ([ScriptBlock]::Create("
            "[System.Text.Encoding]::UTF8.GetString("
            f"[System.Convert]::FromBase64String('{encoded}'))))"
        )
    else:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix="suzent_cmd_",
            suffix=".ps1",
            delete=False,
        ) as script_file:
            script_file.write(script.encode("utf-8"))
            script_path = Path(script_file.name)
        escaped_path = str(script_path).replace("'", "''")
        loader = (
            f"$__suzent_script = '{escaped_path}'; "
            "try { $__suzent_code = [System.IO.File]::ReadAllText("
            "$__suzent_script, [System.Text.Encoding]::UTF8) } "
            "finally { Remove-Item -LiteralPath $__suzent_script "
            "-Force -ErrorAction SilentlyContinue }; "
            ". ([ScriptBlock]::Create($__suzent_code))"
        )

    # -NonInteractive turns a missing mandatory parameter (e.g. `curl -s
    # URL`, where curl aliases Invoke-WebRequest) into an error instead
    # of a prompt that hangs until the timeout.
    return (
        [
            executable,
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            _WINDOWS_POWERSHELL_PREAMBLE + loader,
        ],
        script_path,
    )


def _pop_pending_windows_temp_script() -> Optional[Path]:
    path = getattr(_WINDOWS_TEMP_SCRIPT_LOCAL, "path", None)
    _WINDOWS_TEMP_SCRIPT_LOCAL.path = None
    return path


# Commands that stop or restart the Suzent running this agent. From the shell
# they kill the run mid-call, skip the check that new code loads, and leave
# nothing to continue from; restart_suzent does all three properly.
_SELF_RESTART = re.compile(
    r"\bsuzent(?:\.exe)?\s+(?:service\s+)?(?:restart|stop|uninstall)\b"
    r"|\b(?:systemctl|launchctl)\b[^\n;&|]*\b(?:restart|stop|kill|kickstart|bootout|unload)\b"
    r"[^\n;&|]*\bsuzent",
    re.IGNORECASE,
)

SELF_RESTART_REFUSAL = (
    "This command would stop the Suzent you are running in. It runs as a child "
    "of that backend, so it may be killed before it starts Suzent again, and "
    "nothing checks that the new code loads first. To load changes to Suzent's "
    "code, call restart_suzent instead: it checks the new code loads, restarts, "
    "and continues this turn."
)


class ShellCommandBackend(Tool):
    """
    Execute code in an isolated sandbox environment.

    Features:
    - Runs shell commands through the platform shell
    - Working directory is the project's scratch folder at /workspace/scratch (shared across chats in the project)
    - Shared storage at /shared (accessible by all sessions)
    - Internet access for package installation and API calls
    """

    name = "ShellCommandBackend"
    tool_name = "run_command"
    group = ToolGroup.SHELL
    requires_approval = True
    session_guidance = (
        "Shell is for shell/system commands ONLY. "
        "NEVER use bash to read, search, or edit files (no cat, head, tail, grep, find, sed, awk). "
        "Use read_file, grep_search, glob_search, edit_file, write_file instead."
    )
    guidance_priority = 10
    keep_output_tail = True
    DEFAULT_TIMEOUT_SECONDS = 120
    DEFAULT_YIELD_SECONDS = 10
    TOOL_STREAM_TIMEOUT_GRACE_SECONDS = 30
    TIMEOUT_OUTPUT_BYTES_PER_STREAM = 12_000

    @classmethod
    def invalid_call_reason(cls, args: dict[str, Any]) -> str | None:
        content = args.get("content")
        if isinstance(content, str) and _SELF_RESTART.search(content):
            return SELF_RESTART_REFUSAL
        return None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._manager = None
        self.chat_id: Optional[str] = None
        self.custom_volumes: Optional[list] = None
        self.sandbox_enabled: bool = True
        self.workspace_root: Optional[str] = None
        self.cwd: Optional[str] = None
        self.extra_env: dict[str, str] = {}

    @property
    def manager(self):
        """Lazy-load sandbox manager with custom volumes if set."""
        if self._manager is None:
            from suzent.sandbox import SandboxManager

            # Pass custom volumes if they were set (per-chat config)
            if self.custom_volumes is not None:
                self._manager = SandboxManager(custom_volumes=self.custom_volumes)
            else:
                self._manager = SandboxManager()
        return self._manager

    def set_custom_volumes(self, volumes: list):
        """Set custom volume mounts from per-chat config."""
        self.custom_volumes = volumes
        # Clear cached manager so it recreates with new volumes
        self._manager = None

    @classmethod
    def default_timeout_seconds(cls) -> int:
        """Return the configured timeout used when the caller omits timeout."""
        raw_timeout_ms = os.getenv("SUZENT_SHELL_TIMEOUT_MS", "").strip()
        if not raw_timeout_ms:
            return cls.DEFAULT_TIMEOUT_SECONDS
        try:
            timeout_ms = int(raw_timeout_ms)
            if timeout_ms <= 0:
                raise ValueError
        except ValueError:
            logger.warning(
                "Ignoring invalid SUZENT_SHELL_TIMEOUT_MS; expected a positive integer"
            )
            return cls.DEFAULT_TIMEOUT_SECONDS
        return max(1, ceil(timeout_ms / 1000))

    @classmethod
    def stream_wait_timeout_seconds(
        cls,
        timeout: Optional[int | float],
    ) -> float:
        """Return how long the outer SSE stream should wait for bash output."""
        try:
            requested_timeout = float(timeout or 0)
        except (TypeError, ValueError):
            requested_timeout = 0
        effective_timeout = requested_timeout or float(cls.default_timeout_seconds())
        return effective_timeout + cls.TOOL_STREAM_TIMEOUT_GRACE_SECONDS

    def _execution_metadata(
        self,
        mode: str,
        timeout: Optional[int],
        background: bool,
        **extra,
    ) -> dict:
        metadata = {
            "mode": mode,
            "timeout": timeout,
            "background": background,
        }
        metadata.update(extra)
        return metadata

    def _success_result(
        self,
        message: str,
        mode: str,
        timeout: Optional[int],
        background: bool,
        **extra,
    ) -> ToolResult:
        return ToolResult.success_result(
            message,
            metadata=self._execution_metadata(mode, timeout, background, **extra),
        )

    def _error_result(
        self,
        error_code: ToolErrorCode,
        message: str,
        mode: str,
        timeout: Optional[int],
        background: bool,
        **extra,
    ) -> ToolResult:
        return ToolResult.error_result(
            error_code,
            message,
            metadata=self._execution_metadata(mode, timeout, background, **extra),
        )

    def _audit_execution(
        self, status: str, description: Optional[str] = None, **kwargs
    ):
        if description:
            kwargs["description"] = description
        self.audit_operation(self.tool_name, "execute", status, **kwargs)

    def forward(
        self,
        ctx: RunContext[AgentDeps],
        content: Annotated[
            str,
            Field(
                description=(
                    "Code or command text to execute. This is a full replacement "
                    "command, not a patch."
                )
            ),
        ],
        description: Annotated[
            str,
            Field(
                description=(
                    "Required concise description of what this command does in active voice "
                    "(e.g. 'List Python files in src/', 'Run test suite'). "
                    "Used for approval UX and audit logging."
                ),
            ),
        ],
        timeout: Annotated[
            Optional[int],
            Field(
                ge=0,
                description=(
                    "Optional completion timeout in seconds. For run_command, "
                    "omitting it yields a running command ID after 10 seconds. "
                    "Set it to wait for completion up to that limit."
                ),
            ),
        ] = None,
        background: Annotated[
            bool,
            Field(
                description=(
                    "Run the command in the background and return a process_id "
                    "instead of waiting for completion."
                )
            ),
        ] = False,
    ) -> ToolResult:
        """Executes a shell command and returns its output.

        The working directory persists between commands within a session.

        Commands run through the platform shell (bash on Linux/Mac,
        PowerShell on Windows).

        Output is capped at 30,000 characters. stdout and stderr are returned separately.

        Storage paths (host mode env vars):
        - WORKSPACE_ROOT, PROJECT_PATH, SHARED_PATH, CHAT_ID, MOUNT_* for custom volumes

        Args:
            ctx: The pydantic-ai run context with agent dependencies.
            content: The shell command to execute.
            description: Short description of what the command does (for audit log).
            timeout: Execution timeout in seconds. For long-running tasks use background=True.
            background: If True, run in background and return a process_id.
        """
        self.chat_id = ctx.deps.chat_id
        self.sandbox_enabled = ctx.deps.sandbox_enabled
        self.workspace_root = ctx.deps.workspace_root
        self.cwd = getattr(ctx.deps, "cwd", None)
        self.extra_env = dict(getattr(ctx.deps, "extra_shell_env", None) or {})
        if ctx.deps.custom_volumes and ctx.deps.custom_volumes != self.custom_volumes:
            self.set_custom_volumes(ctx.deps.custom_volumes)

        if not self.chat_id:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "No chat context. Cannot determine execution session.",
            )

        from suzent.config import CONFIG

        policy_map = {}
        if hasattr(CONFIG, "permission_policies"):
            policy_map = dict(getattr(CONFIG, "permission_policies") or {})
        if hasattr(ctx.deps, "tool_permission_policies"):
            policy_map = dict(getattr(ctx.deps, "tool_permission_policies") or {})

        tool_policy = (
            policy_map.get(self.tool_name)
            or policy_map.get("ShellTool")
            or policy_map.get(self.name)
            or {}
        )
        if not isinstance(tool_policy, dict):
            tool_policy = {}

        denied_reason = self.is_tool_denied(ctx.deps, self.tool_name)
        if denied_reason:
            self.audit_operation(
                self.tool_name,
                "execute",
                "denied",
                background=background,
                reason=denied_reason,
                description=description,
            )
            return self._error_result(
                ToolErrorCode.PERMISSION_DENIED,
                denied_reason,
                mode="unknown",
                timeout=timeout,
                background=background,
            )

        policy_enabled = bool(tool_policy.get("enabled", False))
        mode_value = str(tool_policy.get("mode", "full_approval"))
        default_action = str(tool_policy.get("default_action", "ask"))
        raw_rules = tool_policy.get("command_rules", [])

        resolver = get_or_create_path_resolver(ctx.deps)
        baseline_eval = evaluate_command_policy(
            command_text=content,
            resolver=resolver,
            mode_value="accept_edits",
            raw_rules=[],
            default_action="ask",
        )

        baseline_hard_reasons = (
            "Command blocked by high-risk shell semantics",
            "Path denied by policy",
            "Dangerous delete target blocked",
        )
        if (
            baseline_eval.decision == CommandDecision.DENY
            and baseline_eval.reason.startswith(baseline_hard_reasons)
        ):
            tool_call_approved = bool(getattr(ctx, "tool_call_approved", False))
            self.audit_operation(
                self.tool_name,
                "policy",
                "allow" if tool_call_approved else "ask",
                mode="baseline",
                reason=baseline_eval.reason,
                description=description,
                command_class=baseline_eval.command_class.value,
            )
            if not tool_call_approved:
                raise ApprovalRequired(
                    metadata={
                        "reason": baseline_eval.reason,
                        "mode": "baseline",
                        "command_class": baseline_eval.command_class.value,
                        "description": description,
                    }
                )

        baseline_ask_reasons = (
            "Command requires approval due to shell chaining semantics",
            "Git commands require approval",
        )
        if (
            baseline_eval.decision == CommandDecision.ASK
            and baseline_eval.reason.startswith(baseline_ask_reasons)
        ):
            self.audit_operation(
                self.tool_name,
                "policy",
                "ask",
                mode="baseline",
                reason=baseline_eval.reason,
                description=description,
                command_class=baseline_eval.command_class.value,
            )
            if not bool(getattr(ctx, "tool_call_approved", False)):
                raise ApprovalRequired(
                    metadata={
                        "reason": baseline_eval.reason,
                        "mode": "baseline",
                        "command_class": baseline_eval.command_class.value,
                        "description": description,
                    }
                )

        if policy_enabled:
            policy_eval = evaluate_command_policy(
                command_text=content,
                resolver=resolver,
                mode_value=mode_value,
                raw_rules=raw_rules,
                default_action=default_action,
            )

            self.audit_operation(
                self.tool_name,
                "policy",
                policy_eval.decision.value,
                mode=mode_value,
                reason=policy_eval.reason,
                description=description,
                command_class=policy_eval.command_class.value,
            )

            if policy_eval.decision == CommandDecision.DENY:
                approved_high_risk = bool(
                    getattr(ctx, "tool_call_approved", False)
                ) and policy_eval.reason.startswith(baseline_hard_reasons)
                if not approved_high_risk:
                    return self._error_result(
                        ToolErrorCode.PERMISSION_DENIED,
                        f"Command blocked by bash policy: {policy_eval.reason}",
                        mode="unknown",
                        timeout=timeout,
                        background=background,
                        policy_decision=policy_eval.decision.value,
                        policy_reason=policy_eval.reason,
                        command_class=policy_eval.command_class.value,
                    )

            if policy_eval.decision == CommandDecision.ASK:
                if not bool(getattr(ctx, "tool_call_approved", False)):
                    raise ApprovalRequired(
                        metadata={
                            "reason": policy_eval.reason,
                            "mode": mode_value,
                            "command_class": policy_eval.command_class.value,
                            "description": description or "",
                        }
                    )

        if background:
            if self.sandbox_enabled:
                return self._execute_background(content, description=description)
            return self._execute_background_on_host(content, description=description)

        shell_output_callback = getattr(ctx.deps, "shell_output_callback", None)
        tool_call_id = getattr(ctx, "tool_call_id", None)
        output_callback: Optional[Callable[[str, str], None]] = None
        if shell_output_callback is not None and tool_call_id is not None:

            def publish_output(stream: str, chunk: str) -> None:
                shell_output_callback(tool_call_id, stream, chunk)

            output_callback = publish_output
        if timeout is None and self.name == "RunCommandTool":
            return self._execute_with_yield(
                content, description=description, output_callback=output_callback
            )

        from suzent.core.run_budget import clamp_command_timeout

        effective_timeout = clamp_command_timeout(
            timeout or self.default_timeout_seconds(),
            getattr(ctx.deps, "run_deadline", None),
        )
        if self.sandbox_enabled:
            return self._execute_in_sandbox(
                content, effective_timeout, description=description
            )
        return self._execute_on_host(
            content,
            effective_timeout,
            description=description,
            output_callback=output_callback,
        )

    def _execute_with_yield(
        self,
        content: str,
        description: Optional[str] = None,
        output_callback: Optional[Callable[[str, str], None]] = None,
    ) -> ToolResult:
        """Return a command ID when a quick command outlives the initial wait."""
        from suzent.core.background_commands import get_background_commands
        from suzent.tools.shell.host_process_registry import HostProcessRegistry

        mode = "sandbox" if self.sandbox_enabled else "host"
        if mode == "host" and not self.workspace_root:
            return self._error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "workspace_root not configured for host execution",
                mode=mode,
                timeout=None,
                background=False,
            )

        registry = HostProcessRegistry() if mode == "host" else None
        process_id: Optional[str] = None
        working_dir: Optional[Path] = None
        script_path: Optional[Path] = None
        try:
            if registry is not None:
                working_dir = self._resolve_working_dir()
                cmd = self._build_cmd(content)
                script_path = _pop_pending_windows_temp_script()
                process_id = registry.start(
                    chat_id=self.chat_id,
                    cmd=cmd,
                    cwd=str(working_dir),
                    env=self._get_host_env(),
                )
            else:
                process_id = self.manager.start_background(
                    session_id=self.chat_id,
                    content=content,
                    language=SANDBOX_COMMAND_LANGUAGE,
                )

            offset = 0
            output_parts: list[str] = []
            live_remaining = 128 * 1024
            deadline = time.monotonic() + self.DEFAULT_YIELD_SECONDS
            while True:
                result = (
                    registry.poll(self.chat_id, process_id, offset)
                    if registry is not None
                    else self.manager.poll_process(self.chat_id, process_id, offset)
                )
                chunk = result.get("output", "")
                offset = result.get("offset", offset)
                if chunk:
                    output_parts.append(chunk)
                    if output_callback is not None and live_remaining > 0:
                        try:
                            output_callback("stdout", chunk[:live_remaining])
                            if len(chunk) >= live_remaining:
                                output_callback("stdout", "\n[live output truncated]\n")
                        except Exception:
                            logger.debug("Could not publish live shell output")
                        live_remaining -= min(len(chunk), live_remaining)
                if result.get("done"):
                    if registry is not None:
                        registry.evict(self.chat_id, process_id)
                    if result.get("error"):
                        return self._error_result(
                            ToolErrorCode.EXECUTION_FAILED,
                            str(result["error"]),
                            mode=mode,
                            timeout=None,
                            background=False,
                        )
                    returncode = result.get("exit_code")
                    raw_output = "".join(output_parts)
                    from suzent.core.git_pr_capture import observe_shell_pr_activity

                    observe_shell_pr_activity(
                        self.chat_id,
                        content,
                        raw_output,
                        exit_code=returncode,
                        cwd=str(working_dir) if working_dir is not None else None,
                    )
                    output = raw_output.strip() or "(no output)"
                    if returncode not in (None, 0):
                        output += f"\n[exit code: {returncode}]"
                        if mode == "sandbox":
                            self._audit_execution(
                                "error",
                                description=description,
                                mode=mode,
                                background=False,
                                returncode=returncode,
                            )
                            return self._error_result(
                                ToolErrorCode.EXECUTION_FAILED,
                                f"Execution Error: {output}",
                                mode=mode,
                                timeout=None,
                                background=False,
                                returncode=returncode,
                            )
                    if working_dir is not None:
                        output = f"[cwd: {working_dir}]\n{output}"
                    self._audit_execution(
                        "success",
                        description=description,
                        mode=mode,
                        background=False,
                        returncode=returncode,
                    )
                    return self._success_result(
                        output,
                        mode=mode,
                        timeout=None,
                        background=False,
                        returncode=returncode,
                        **(
                            {"cwd": str(working_dir)} if working_dir is not None else {}
                        ),
                    )
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.1)

            raw_initial_output = "".join(output_parts)
            get_background_commands().register(
                self.chat_id,
                process_id,
                description or "Shell command",
                mode,
                manager=self.manager if mode == "sandbox" else None,
                command=content,
                cwd=str(working_dir) if working_dir is not None else None,
                initial_output=raw_initial_output,
            )
            output = raw_initial_output.strip()
            message = (
                (f"[cwd: {working_dir}]\n" if working_dir is not None else "")
                + (output + "\n\n" if output else "")
                + f"Command is still running (command_id={process_id}, next_offset={offset}). "
                "Use check_command to read more output or stop_command to stop it. "
                "Completion will notify you automatically."
            )
            self._audit_execution(
                "background", description=description, mode=mode, process_id=process_id
            )
            return self._success_result(
                message,
                mode=mode,
                timeout=None,
                background=True,
                process_id=process_id,
                next_offset=offset,
            )
        except Exception as exc:
            if process_id is None:
                self._unlink_temp_output(script_path)
            if process_id is not None:
                try:
                    if registry is not None:
                        registry.kill(self.chat_id, process_id)
                        registry.evict(self.chat_id, process_id)
                    else:
                        self.manager.kill_process(self.chat_id, process_id)
                except Exception:
                    logger.warning("Could not stop a failed shell command")
            logger.error(f"{mode} command execution error: {exc}")
            return self._error_result(
                ToolErrorCode.EXECUTION_FAILED,
                str(exc),
                mode=mode,
                timeout=None,
                background=False,
            )

    def _execute_background(
        self, content: str, description: Optional[str] = None
    ) -> ToolResult:
        """Start a background process and return its process_id."""
        try:
            proc_id = self.manager.start_background(
                session_id=self.chat_id,
                content=content,
                language=SANDBOX_COMMAND_LANGUAGE,
            )
            from suzent.core.background_commands import get_background_commands

            get_background_commands().register(
                self.chat_id,
                proc_id,
                description or "Shell command",
                "sandbox",
                manager=self.manager,
                command=content,
            )
            self._audit_execution(
                "background",
                description=description,
                process_id=proc_id,
            )
            return self._success_result(
                "Background process started. Completion will notify you automatically.",
                mode="sandbox",
                timeout=None,
                background=True,
                process_id=proc_id,
            )
        except Exception as e:
            logger.error(f"Background execution error: {e}")
            self._audit_execution(
                "background",
                description=description,
                error=str(e),
            )
            return self._error_result(
                ToolErrorCode.EXECUTION_FAILED,
                f"Error starting background process: {e}",
                mode="sandbox",
                timeout=None,
                background=True,
            )

    def _execute_in_sandbox(
        self,
        content: str,
        timeout: Optional[int] = None,
        description: Optional[str] = None,
    ) -> ToolResult:
        """Execute code in isolated Docker sandbox."""
        try:
            # Manager is now synchronous - no async needed
            result = self.manager.execute(
                session_id=self.chat_id,
                content=content,
                language=SANDBOX_COMMAND_LANGUAGE,
                timeout=timeout,
            )

            if result.success:
                from suzent.core.git_pr_capture import observe_shell_pr_activity

                observe_shell_pr_activity(
                    self.chat_id,
                    content,
                    result.output or "",
                    exit_code=0,
                )
                output = result.output if result.output else "(no output)"
                logger.info(f"Sandbox execution successful for chat {self.chat_id}")
                self._audit_execution(
                    "success",
                    description=description,
                    mode="sandbox",
                    timeout=timeout,
                    background=False,
                )
                return self._success_result(
                    output,
                    mode="sandbox",
                    timeout=timeout,
                    background=False,
                )
            else:
                if result.timed_out:
                    error = result.error or "Sandbox execution timed out"
                    logger.warning(f"Sandbox execution timed out: {error}")
                    self._audit_execution(
                        "timeout",
                        description=description,
                        mode="sandbox",
                        timeout=timeout,
                        background=False,
                    )
                    return self._error_result(
                        ToolErrorCode.TIMEOUT,
                        (
                            f"{error}\n\n"
                            "Retry guidance: do not blindly retry the same command; "
                            "inspect the likely bottleneck, increase the timeout, or "
                            "use background=True."
                        ),
                        mode="sandbox",
                        timeout=timeout,
                        background=False,
                        returncode=124,
                    )
                logger.warning(f"Sandbox execution error: {result.error}")
                self._audit_execution(
                    "error",
                    description=description,
                    mode="sandbox",
                    timeout=timeout,
                    background=False,
                    error=result.error,
                )
                return self._error_result(
                    ToolErrorCode.EXECUTION_FAILED,
                    f"Execution Error: {result.error}",
                    mode="sandbox",
                    timeout=timeout,
                    background=False,
                )

        except TimeoutError as e:
            logger.warning(f"Sandbox execution timed out after {timeout}s")
            self._audit_execution(
                "timeout",
                description=description,
                mode="sandbox",
                timeout=timeout,
                background=False,
            )
            return self._error_result(
                ToolErrorCode.TIMEOUT,
                (
                    f"{e}\n\n"
                    "Retry guidance: do not blindly retry the same command; inspect "
                    "the likely bottleneck, increase the timeout, or use "
                    "background=True."
                ),
                mode="sandbox",
                timeout=timeout,
                background=False,
                returncode=124,
            )
        except Exception as e:
            logger.error(f"Sandbox tool error: {e}")
            self._audit_execution(
                "error",
                mode="sandbox",
                timeout=timeout,
                background=False,
                error=str(e),
            )
            return self._error_result(
                ToolErrorCode.EXECUTION_FAILED,
                f"Sandbox Error: {str(e)}",
                mode="sandbox",
                timeout=timeout,
                background=False,
            )

    def _execute_background_on_host(
        self,
        content: str,
        description: Optional[str] = None,
    ) -> ToolResult:
        """Start a background process on the host and return its process_id."""
        from suzent.tools.shell.host_process_registry import HostProcessRegistry

        if not self.workspace_root:
            return self._error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "workspace_root not configured for host execution",
                mode="host",
                timeout=None,
                background=True,
            )

        working_dir = self._resolve_working_dir()
        env = self._get_host_env()
        script_path: Optional[Path] = None

        try:
            cmd = self._build_cmd(content)
            script_path = _pop_pending_windows_temp_script()
            registry = HostProcessRegistry()
            process_id = registry.start(
                chat_id=self.chat_id,
                cmd=cmd,
                cwd=str(working_dir),
                env=env,
            )
            from suzent.core.background_commands import get_background_commands

            get_background_commands().register(
                self.chat_id,
                process_id,
                description or "Shell command",
                "host",
                command=content,
                cwd=str(working_dir),
            )
            self._audit_execution(
                "background",
                description=description,
                mode="host",
                process_id=process_id,
            )
            return self._success_result(
                "Background command started. Completion will notify you automatically. "
                "Use check_command to read output "
                "or stop_command to terminate it.",
                mode="host",
                timeout=None,
                background=True,
                process_id=process_id,
            )
        except Exception as e:
            self._unlink_temp_output(script_path)
            logger.error(f"Host background execution error: {e}")
            return self._error_result(
                ToolErrorCode.EXECUTION_FAILED,
                f"Error starting background process: {e}",
                mode="host",
                timeout=None,
                background=True,
            )

    def _build_cmd(self, content: str) -> list[str]:
        """Build the shell command list for the host platform."""
        if os.name == "nt":
            cmd, script_path = _build_windows_powershell_cmd(content)
            _WINDOWS_TEMP_SCRIPT_LOCAL.path = script_path
            return cmd
        else:
            return ["bash", "-c", content]

    def _resolve_working_dir(self) -> Path:
        """Resolve and create the working directory for host execution.

        Defaults to the scratch folder of the project the chat is linked to, so
        throwaway files stay out of the project library.
        """
        from suzent.config import CONFIG
        from suzent.core.scratch import SCRATCH_DIRNAME
        from suzent.database import get_database

        if self.cwd:
            working_dir = Path(self.cwd).resolve()
        else:
            sandbox_data_path = Path(CONFIG.sandbox_data_path).resolve()
            project_slug = get_database().get_chat_project_slug(self.chat_id)
            working_dir = (
                sandbox_data_path / "projects" / project_slug / SCRATCH_DIRNAME
            )
        working_dir.mkdir(parents=True, exist_ok=True)
        return working_dir

    def _execute_on_host(
        self,
        content: str,
        timeout: Optional[int] = None,
        description: Optional[str] = None,
        output_callback: Optional[Callable[[str, str], None]] = None,
    ) -> ToolResult:
        """Execute code directly on host machine, restricted to workspace."""
        if not self.workspace_root:
            return self._error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "workspace_root not configured for host execution",
                mode="host",
                timeout=timeout,
                background=False,
            )

        working_dir = self._resolve_working_dir()
        effective_timeout = timeout or self.default_timeout_seconds()
        process = None
        stdout_path = None
        stderr_path = None
        script_path: Optional[Path] = None
        output_stop = threading.Event()
        output_thread: Optional[threading.Thread] = None

        try:
            cmd = self._build_cmd(content)
            script_path = _pop_pending_windows_temp_script()
            with tempfile.NamedTemporaryFile(delete=False) as stdout_file:
                stdout_path = Path(stdout_file.name)
                with tempfile.NamedTemporaryFile(delete=False) as stderr_file:
                    stderr_path = Path(stderr_file.name)
                    process = subprocess.Popen(
                        cmd,
                        cwd=str(working_dir),
                        stdin=subprocess.DEVNULL,
                        stdout=stdout_file,
                        stderr=stderr_file,
                        env=self._get_host_env(),
                    )
                    if output_callback is not None:
                        output_thread = threading.Thread(
                            target=self._stream_host_output,
                            args=(
                                stdout_path,
                                stderr_path,
                                output_stop,
                                output_callback,
                            ),
                            daemon=True,
                        )
                        output_thread.start()
                    process.wait(timeout=effective_timeout)

            stdout = self._read_output_file(stdout_path)
            stderr = self._read_output_file(stderr_path)

            returncode = process.returncode or 0

            from suzent.core.git_pr_capture import observe_shell_pr_activity

            observe_shell_pr_activity(
                self.chat_id,
                content,
                f"{stdout}\n{stderr}" if stderr else stdout,
                exit_code=returncode,
                cwd=str(working_dir),
            )

            parts = []
            if stdout.strip():
                parts.append(stdout)
            if stderr.strip():
                parts.append(f"[stderr]\n{stderr}")
            if returncode != 0:
                parts.append(f"[exit code: {returncode}]")

            body = "\n".join(parts) if parts else "(no output)"
            output = f"[cwd: {working_dir}]\n{body}"

            logger.info(f"Host execution successful for chat {self.chat_id}")
            self._audit_execution(
                "success",
                description=description,
                mode="host",
                timeout=effective_timeout,
                background=False,
                returncode=returncode,
            )
            return self._success_result(
                output,
                mode="host",
                timeout=effective_timeout,
                background=False,
                returncode=returncode,
                cwd=str(working_dir),
            )

        except subprocess.TimeoutExpired:
            if process is not None:
                self._kill_host_process_tree(process)
            stdout = self._read_output_file(
                stdout_path,
                max_bytes=self.TIMEOUT_OUTPUT_BYTES_PER_STREAM,
            )
            stderr = self._read_output_file(
                stderr_path,
                max_bytes=self.TIMEOUT_OUTPUT_BYTES_PER_STREAM,
            )
            partial_parts = []
            if stdout.strip():
                partial_parts.append(stdout)
            if stderr.strip():
                partial_parts.append(f"[stderr]\n{stderr}")
            partial_output = "\n".join(partial_parts)
            timeout_message = (
                f"Process timed out after {effective_timeout}s and was terminated.\n\n"
                "Retry guidance: do not blindly retry the same command; inspect the "
                "partial output, increase the timeout, or use background=True."
            )
            message = "\n".join(
                part for part in (partial_output, timeout_message) if part
            )
            logger.warning(f"Host execution timed out after {effective_timeout}s")
            self._audit_execution(
                "timeout",
                description=description,
                mode="host",
                timeout=effective_timeout,
                background=False,
            )
            return self._error_result(
                ToolErrorCode.TIMEOUT,
                message,
                mode="host",
                timeout=effective_timeout,
                background=False,
                returncode=124,
                stdout=stdout,
                stderr=stderr,
                cwd=str(working_dir),
            )
        except FileNotFoundError as e:
            logger.error(f"Host execution command not found: {e}")
            self._audit_execution(
                "error",
                mode="host",
                timeout=effective_timeout,
                background=False,
                error=str(e),
            )
            return self._error_result(
                ToolErrorCode.EXECUTION_FAILED,
                f"Command not found - {e}",
                mode="host",
                timeout=effective_timeout,
                background=False,
            )
        except Exception as e:
            logger.error(f"Host execution error: {e}")
            self._audit_execution(
                "error",
                mode="host",
                timeout=effective_timeout,
                background=False,
                error=str(e),
            )
            return self._error_result(
                ToolErrorCode.EXECUTION_FAILED,
                str(e),
                mode="host",
                timeout=effective_timeout,
                background=False,
            )
        finally:
            output_stop.set()
            if output_thread is not None:
                output_thread.join(timeout=1)
            self._unlink_temp_output(stdout_path)
            self._unlink_temp_output(stderr_path)
            self._unlink_temp_output(script_path)

    @staticmethod
    def _stream_host_output(
        stdout_path: Path,
        stderr_path: Path,
        stop: threading.Event,
        callback: Callable[[str, str], None],
    ) -> None:
        """Publish bounded output while the host process is still running."""
        paths = {"stdout": stdout_path, "stderr": stderr_path}
        offsets = {name: 0 for name in paths}
        decoders = {name: getincrementaldecoder("utf-8")("replace") for name in paths}
        remaining = 128 * 1024
        while True:
            for name, path in paths.items():
                try:
                    with path.open("rb") as output_file:
                        output_file.seek(offsets[name])
                        chunk = output_file.read(min(16 * 1024, remaining))
                except OSError:
                    chunk = b""
                if chunk:
                    offsets[name] += len(chunk)
                    remaining -= len(chunk)
                    decoded = decoders[name].decode(chunk)
                    if decoded:
                        try:
                            callback(name, decoded)
                        except Exception:
                            logger.debug("Could not publish live shell output")
                if remaining == 0:
                    try:
                        callback("stdout", "\n[live output truncated]\n")
                    except Exception:
                        logger.debug("Could not publish shell truncation marker")
                    return
            if stop.is_set():
                break
            stop.wait(0.1)

    @staticmethod
    def _read_output_file(
        path: Optional[Path],
        max_bytes: Optional[int] = None,
    ) -> str:
        if path is None:
            return ""
        try:
            with path.open("rb") as output_file:
                truncated = False
                if max_bytes is not None:
                    output_file.seek(0, os.SEEK_END)
                    size = output_file.tell()
                    truncated = size > max_bytes
                    if truncated:
                        head_bytes = max_bytes // 3
                        tail_bytes = max_bytes - head_bytes
                        output_file.seek(0)
                        head = output_file.read(head_bytes)
                        output_file.seek(-tail_bytes, os.SEEK_END)
                        tail = output_file.read(tail_bytes)
                        omitted_bytes = size - len(head) - len(tail)
                        return (
                            head.decode("utf-8", errors="replace")
                            + f"\n... [{omitted_bytes} bytes omitted] ...\n"
                            + tail.decode("utf-8", errors="replace")
                        )
                    else:
                        output_file.seek(0)
                    data = output_file.read(max_bytes)
                else:
                    data = output_file.read()
            text = data.decode("utf-8", errors="replace")
            return text
        except FileNotFoundError:
            return ""

    @staticmethod
    def _unlink_temp_output(path: Optional[Path]) -> None:
        if path is None:
            return
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            logger.debug(f"Could not remove host command output file {path}: {exc}")

    @staticmethod
    def _kill_host_process_tree(process: subprocess.Popen) -> None:
        """Terminate a host command and any children that may keep pipes open."""
        try:
            import psutil

            parent = psutil.Process(process.pid)
            children = parent.children(recursive=True)
            for child in children:
                child.kill()
            parent.kill()
            _, alive = psutil.wait_procs([*children, parent], timeout=5)
            for proc in alive:
                proc.kill()
        except Exception as exc:
            logger.debug(f"Falling back to direct process kill: {exc}")
            try:
                process.kill()
            except Exception:
                pass

    def _get_host_env(self) -> dict:
        """Build environment variables for host execution."""
        from suzent.config import CONFIG, RUNTIME_DIR
        from suzent.database import get_database

        configured_env = getattr(CONFIG, "shell_env", None)
        env = dict(configured_env) if configured_env is not None else os.environ.copy()
        denied_patterns = getattr(CONFIG, "shell_denied_env_patterns", []) or []
        for name in list(env):
            candidate = name.upper() if os.name == "nt" else name
            if any(
                fnmatchcase(
                    candidate,
                    pattern.upper() if os.name == "nt" else pattern,
                )
                for pattern in denied_patterns
            ):
                env.pop(name, None)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env["WORKSPACE_ROOT"] = str(Path(self.workspace_root).resolve())
        env["SUZENT_BASE_URL"] = self._host_server_base_url(CONFIG, RUNTIME_DIR)

        sandbox_data_path = Path(CONFIG.sandbox_data_path).resolve()
        if self.chat_id:
            env["CHAT_ID"] = self.chat_id
            project_slug = get_database().get_chat_project_slug(self.chat_id)
            env["PROJECT_SLUG"] = project_slug
            env["PROJECT_PATH"] = str(sandbox_data_path / "projects" / project_slug)
        env["SHARED_PATH"] = str(sandbox_data_path / "shared")
        from suzent.skills.vault import vault_skills_dir

        shared_skills = vault_skills_dir()
        if shared_skills is not None:
            # The skill creator and installer write new skills here.
            env["SUZENT_USER_SKILLS_DIR"] = str(shared_skills)

        if self.custom_volumes:
            from suzent.tools.filesystem.path_resolver import PathResolver

            for mount_str in self.custom_volumes:
                parsed = PathResolver.parse_volume_string(mount_str)
                if parsed:
                    host_path, container_path = parsed
                    # Convert /mnt/skills -> MOUNT_SKILLS
                    env_name = container_path.replace("/", "_").strip("_").upper()
                    if env_name.startswith("MNT_"):
                        env_name = "MOUNT_" + env_name[4:]
                    env[env_name] = str(Path(host_path).resolve())

        env.update(self.extra_env)
        return env

    @staticmethod
    def _host_server_base_url(config, runtime_dir: Path) -> str:
        """Return the local Suzent server base URL for host-mode tools."""
        raw = config.server_url
        match = re.match(r"(https?://[^/]+)", raw)
        base_url = match.group(1) if match else raw
        try:
            port_file = runtime_dir / "server.port"
            if port_file.exists():
                port = port_file.read_text(encoding="utf-8").strip()
                base_url = re.sub(r":\d+$", f":{port}", base_url)
        except Exception:
            pass
        return base_url.rstrip("/")
