"""Let the agent restart Suzent, typically to load changes it made to Suzent's own code.

The turn does not end with the restart: the history is saved with this call in
it, and the next start continues the same turn with the call answered (see
:mod:`suzent.core.run_resume`).

Before anything stops, a separate Python process loads the code now on disk.
If that fails, the restart is refused and the error goes back to the agent, so
a broken edit never takes the running backend down with it.
"""

from __future__ import annotations

import asyncio
import os
import sys
import traceback
from pathlib import Path
from typing import Annotated

from pydantic import Field
from pydantic_ai import RunContext

from suzent.core.agent_deps import AgentDeps
from suzent.logger import get_logger
from suzent.tools.base import Tool, ToolErrorCode, ToolGroup, ToolResult

logger = get_logger(__name__)

PREFLIGHT_TIMEOUT_SECONDS = 300.0
# How long the call waits for the shutdown to reach it before saying the
# restart did not happen.
SHUTDOWN_WAIT_SECONDS = 120.0
_ERROR_TAIL_CHARS = 4000


async def preflight() -> tuple[bool, str]:
    """Load the code on disk in a fresh interpreter. Returns (ok, output)."""
    try:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "suzent.tools.restart_tool",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            # Its log lines come back in the result, not in the server's log.
            env={key: value for key, value in os.environ.items() if key != "LOG_FILE"},
        )
    except OSError as exc:
        return False, f"Could not start Python to check the code: {exc}"
    try:
        output, _ = await asyncio.wait_for(
            process.communicate(), timeout=PREFLIGHT_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError:
        process.kill()
        return False, (
            f"Loading the code took longer than {PREFLIGHT_TIMEOUT_SECONDS:.0f}s."
        )
    text = output.decode("utf-8", errors="replace").strip()
    return process.returncode == 0, text[-_ERROR_TAIL_CHARS:]


class RestartSuzentTool(Tool):
    """Restart Suzent's backend so it runs the code now on disk; this turn continues after the restart."""

    name = "RestartSuzentTool"
    tool_name = "restart_suzent"
    group = ToolGroup.SHELL
    requires_approval = True
    session_guidance = (
        "After you change Suzent's own backend code (Python under src/suzent), "
        "call restart_suzent to load it. Suzent checks that the new code loads "
        "before stopping, restarts, and this turn continues afterwards with the "
        "call's result. Frontend changes need the window reloaded instead."
    )

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        reason: Annotated[
            str,
            Field(
                description="Why Suzent needs to restart, shown to the user when they approve it."
            ),
        ],
    ) -> ToolResult:
        from suzent.core import run_resume

        deps = ctx.deps
        if not run_resume.relaunch_supported():
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                "This Suzent backend was not started by Suzent itself, so it cannot "
                "restart itself. Ask the user to restart it.",
            )
        if not deps.chat_id or getattr(deps, "stateless", False):
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                "Only a main conversation can restart Suzent, because it is the one "
                "that continues afterwards.",
            )
        if not ctx.tool_call_id:
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED, "This call has no id to resume from."
            )

        wait = run_resume.restart_wait_seconds()
        if wait > 0:
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                f"Suzent already restarted {run_resume.MAX_RESTARTS} times in the "
                f"last {run_resume.RESTART_WINDOW_SECONDS / 60:.0f} minutes, so it "
                f"will not restart again for {wait / 60:.0f} more minute(s). If "
                "restarting has not fixed the problem, stop and tell the user "
                "what you tried.",
            )

        ok, output = await preflight()
        if not ok:
            logger.warning("Refused restart: the code on disk does not load")
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                "Suzent did not restart: the code on disk fails to load, so the "
                "restarted backend would not come up. The running backend is "
                f"unchanged. Fix this, then try again:\n\n{output}",
            )

        logger.info(f"Restarting Suzent at the agent's request: {reason}")
        self.audit_operation(self.tool_name, "restart", "started", chat=deps.chat_id)
        run_resume.request_restart(deps.chat_id, ctx.tool_call_id, list(ctx.messages))
        # The shutdown ends this run; the next start answers this call.
        await asyncio.sleep(SHUTDOWN_WAIT_SECONDS)
        return ToolResult.error_result(
            ToolErrorCode.EXECUTION_FAILED,
            "Suzent was asked to restart but did not stop. Ask the user to restart it.",
        )


def _check_code() -> int:
    """Compile every module and import the server and the tools, as a start would."""
    import suzent

    failures: list[str] = []
    package = Path(suzent.__file__).parent
    for path in sorted(package.rglob("*.py")):
        try:
            compile(path.read_bytes(), str(path), "exec")
        except SyntaxError:
            failures.append(traceback.format_exc(limit=0))
    if failures:
        print("\n".join(failures))
        return 1
    try:
        import suzent.server  # noqa: F401
        from suzent.tools.registry import get_tool_capabilities

        get_tool_capabilities()
    except BaseException:
        traceback.print_exc()
        return 1
    print("Suzent code loads.")
    return 0


if __name__ == "__main__":
    code = _check_code()
    # os._exit skips the interpreter's flush, and importing the server leaves
    # threads that a normal exit would wait on.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
