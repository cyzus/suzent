"""Desktop tool: in-process CuaDriver + Freefall same-origin ElementTable & 3-tier grounding."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field
from pydantic_ai import BinaryContent, RunContext, ToolReturn

from suzent.core.agent_deps import AgentDeps
from suzent.desktop import (
    DesktopSession,
    DesktopUnavailableError,
    get_or_create_desktop_session,
    parse_command_line,
    reset_desktop_sessions as _reset_shared_desktop_sessions,
)
from suzent.desktop.session import ACT_LINE_LIMIT, _CHAT_DESKTOP_SESSIONS
from suzent.logger import get_logger
from suzent.permissions.models import PermissionMode
from suzent.tools.base import RememberAs, Tool, ToolErrorCode, ToolResult
from suzent.tools.filesystem.file_tool_utils import (
    get_or_create_path_resolver,
    is_windows_unc_path,
)

logger = get_logger(__name__)

DesktopAction = Literal["observe", "windows", "find", "check", "act", "perform"]
_READONLY_ACTIONS: frozenset[str] = frozenset({"observe", "windows", "find", "check"})

_SESSIONS: dict[str, DesktopSession] = _CHAT_DESKTOP_SESSIONS


def _resolve_deps_permission_mode(deps: Any) -> PermissionMode:
    raw = getattr(deps, "permission_mode", None)
    if isinstance(raw, PermissionMode):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            return PermissionMode(raw.strip())
        except ValueError:
            pass
    return PermissionMode.DEFAULT


def _context_supports_vision(ctx: Any) -> bool:
    from suzent.core.vision_media import context_supports_vision

    return context_supports_vision(ctx, require_run_context=True)


def reset_desktop_sessions() -> None:
    _reset_shared_desktop_sessions()


class DesktopTool(Tool):
    """Read and operate native desktop applications via in-process CUA + 3-tier grounding."""

    name = "DesktopTool"
    tool_name = "desktop"
    display_name = "Desktop"
    description = (
        "Observe, verify, and operate native desktop applications on this computer using "
        "projected #N accessibility tables and 3-tier grounding (AX -> Choice -> Vision). "
        "Read-only actions (observe, windows, find, check) run immediately; act mutates the desktop."
    )
    group = "Desktop"
    requires_approval = True
    deferrable = True
    guidance_priority = 40
    session_guidance = (
        "Operate host GUI apps directly with the `desktop` tool (never via shell or sandbox). "
        "Batch predictable steps in one `act` call; inspect its returned `#N` table and "
        "`[NO_CHANGE]` diagnostics (or use `check`) to verify outcomes rather than assuming `ok:` succeeded."
    )

    @classmethod
    def is_readonly_call(cls, args: dict[str, Any]) -> bool:
        action = str(args.get("action") or "").strip()
        if action not in _READONLY_ACTIONS:
            return False
        if action == "observe":
            shot_path = args.get("screenshot_path")
            if shot_path is not None and str(shot_path).strip():
                return False
        return True

    @classmethod
    def invalid_call_reason(cls, args: dict[str, Any]) -> str | None:
        action = str(args.get("action") or "").strip()
        if action not in {"observe", "windows", "find", "check", "act", "perform"}:
            return "action must be one of: observe, windows, find, check, act, perform"
        if action == "perform":
            from suzent.desktop.actor import valid_line

            from suzent.desktop.conditions import validate_perform_options

            try:
                validate_perform_options(
                    args.get("expected_title"), args.get("after_action_wait")
                )
            except ValueError as exc:
                return str(exc)
            choices = args.get("lines")
            if (
                not isinstance(choices, list)
                or not 1 <= len(choices) <= 5
                or not all(isinstance(c, str) and valid_line(c) for c in choices)
                or len(set(choices)) != len(choices)
            ):
                return "perform needs 1-5 distinct click/hover grid points or scroll up/down 1-5 lines"
            if (
                not all(
                    isinstance(args.get(k), str) and 0 < len(args[k].strip()) <= 400
                    for k in ("app", "objective", "expected")
                )
                or not isinstance(args.get("window_id"), int)
                or args["window_id"] <= 0
            ):
                return "perform requires app, window_id, objective and visible expected outcome"
        if action == "find":
            target = args.get("target")
            if not isinstance(target, str) or not target.strip():
                return "find requires a non-empty 'target' string"
        if action == "check":
            q = args.get("question") or args.get("target")
            if not isinstance(q, str) or not q.strip():
                return "check requires a non-empty 'question' string"
        if action == "act":
            lines = args.get("lines")
            if isinstance(lines, str):
                raw_lines = [ln.strip() for ln in lines.splitlines() if ln.strip()]
            elif isinstance(lines, list):
                raw_lines = [str(ln).strip() for ln in lines if str(ln).strip()]
            else:
                return "act requires 'lines' (list of 1-12 command strings)"
            if not raw_lines:
                return "act requires at least one command line in 'lines'"
            if len(raw_lines) > ACT_LINE_LIMIT:
                return f"act accepts at most {ACT_LINE_LIMIT} lines per call"
            for i, ln in enumerate(raw_lines):
                try:
                    if ln.split()[0].lower() in {"wait_stable", "wait_change"}:
                        from suzent.desktop.conditions import RegionWait

                        if i != len(raw_lines) - 1:
                            return "region wait must end the batch"
                        RegionWait.parse(ln)
                        continue
                    parse_command_line(ln, allow_raw_coords=True)
                except ValueError as exc:
                    return str(exc)
        return None

    @classmethod
    def remember_as(cls, args: dict[str, Any]) -> RememberAs:
        action = str(args.get("action") or "").strip()
        if not action or action == "perform":
            return RememberAs(None)
        if action == "observe" and str(args.get("screenshot_path") or "").strip():
            return RememberAs(None)
        return RememberAs({"action": action}, f"desktop {action}")

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        action: Annotated[
            DesktopAction,
            Field(
                description=(
                    "'observe' (capture window/desktop #N element table + optional screenshot), "
                    "'windows' (list open windows), 'find' (locate a target via 3-tier grounding), "
                    "'check' (verify a yes/no outcome question on the live screen), "
                    "'act' (execute known steps), or 'perform' (vision Auto/Full only: choose among 1-5 single-use low-risk click/hover x y or scroll up/down 1-5 lines; requires app, window_id, objective, expected)."
                )
            ),
        ],
        app: Annotated[
            str | None,
            Field(
                description=(
                    "Target application or window name (e.g. '网易云音乐', 'VS Code', 'Safari'). "
                    "Omit to inspect or act on the topmost active window."
                )
            ),
        ] = None,
        window_id: Annotated[
            int | None,
            Field(
                description="Explicit numeric window_id from `windows` or `observe`."
            ),
        ] = None,
        target: Annotated[
            str | None,
            Field(
                description="For `find`: UI control description or `#N` ref to locate."
            ),
        ] = None,
        question: Annotated[
            str | None,
            Field(
                description="For `check`: yes/no verification question about the current screen (e.g. 'Is track 02 currently playing?')."
            ),
        ] = None,
        lines: Annotated[
            list[str] | None,
            Field(
                description=(
                    "For `act`: 1-12 command lines run sequentially. Syntax: "
                    '`open "App or URL"`, `focus "App"`, '
                    '`click|double|right|hover #N|@"target"|x y` (0..1000 grid), '
                    '`drag #N|@"from"|x1 y1 #M|@"to"|x2 y2`, '
                    '`type #N|@"field" "text"` (auto-focuses & replaces; `type "text"` appends), '
                    '`press enter|ctrl+a|space|...`, `scroll [#N|@"area"] down|up N`, `wait ms`.'
                )
            ),
        ] = None,
        observe_after: Annotated[
            bool,
            Field(
                description="For `act`: return the post-action screenshot and updated `#N` element table directly (keep True to skip a separate `observe` turn)."
            ),
        ] = True,
        screenshot_path: Annotated[
            str | None,
            Field(
                description="For `observe`: optional file path to save the captured JPEG screenshot."
            ),
        ] = None,
        objective: str | None = None,
        expected: str | None = None,
        expected_title: Annotated[
            str | None,
            Field(
                description="perform: exact case-sensitive window title only when sufficient to prove the entire goal locally."
            ),
        ] = None,
        after_action_wait: Annotated[
            str | None,
            Field(
                description="perform: one wait_change or wait_stable region line after each input. Not proof of success."
            ),
        ] = None,
    ) -> ToolResult | ToolReturn:
        reason = self.invalid_call_reason(
            {
                "action": action,
                "target": target,
                "question": question,
                "lines": lines,
                "app": app,
                "window_id": window_id,
                "objective": objective,
                "expected": expected,
                "expected_title": expected_title,
                "after_action_wait": after_action_wait,
            }
        )
        if reason:
            return ToolResult.error_result(ToolErrorCode.INVALID_ARGUMENT, reason)

        chat_key = getattr(ctx.deps, "chat_id", None) or "default"
        session = get_or_create_desktop_session(str(chat_key))

        try:
            if action == "windows":
                text = await session.list_windows_text()
                if text.startswith("denied:"):
                    Tool.audit_operation(
                        "desktop", "windows", ToolErrorCode.PERMISSION_DENIED.value
                    )
                    return ToolResult.error_result(
                        ToolErrorCode.PERMISSION_DENIED, text
                    )
                Tool.audit_operation("desktop", "windows", "ok")
                return ToolResult.success_result(text)

            if action == "observe":
                saving_shot = bool(
                    screenshot_path is not None and str(screenshot_path).strip()
                )
                if saving_shot:
                    policy = getattr(ctx.deps, "tool_approval_policy", None) or {}
                    if (
                        policy.get(self.name) == "always_deny"
                        or policy.get(self.tool_name) == "always_deny"
                    ):
                        Tool.audit_operation(
                            "desktop", "observe", ToolErrorCode.PERMISSION_DENIED.value
                        )
                        return ToolResult.error_result(
                            ToolErrorCode.PERMISSION_DENIED,
                            "denied: Desktop tool is denied by tool approval policy.",
                        )
                    eff_mode = _resolve_deps_permission_mode(ctx.deps)
                    if eff_mode in {
                        PermissionMode.PLAN,
                        PermissionMode.STRICT_READONLY,
                    }:
                        Tool.audit_operation(
                            "desktop", "observe", ToolErrorCode.PERMISSION_DENIED.value
                        )
                        return ToolResult.error_result(
                            ToolErrorCode.PERMISSION_DENIED,
                            f"denied: Saving observation screenshots is not allowed in '{eff_mode.value}' mode.",
                        )
                if saving_shot and screenshot_path is not None:
                    if is_windows_unc_path(screenshot_path):
                        Tool.audit_operation(
                            "desktop",
                            "observe",
                            ToolErrorCode.UNC_PATH_NOT_SUPPORTED.value,
                        )
                        return ToolResult.error_result(
                            ToolErrorCode.UNC_PATH_NOT_SUPPORTED,
                            "UNC paths are not supported for screenshot_path.",
                        )
                need_shot = saving_shot or True
                frame, table, summary = await session.observe_for_planner(
                    app=app,
                    window_id=window_id,
                    include_screenshot=need_shot,
                )
                if summary.startswith("denied:"):
                    Tool.audit_operation(
                        "desktop", "observe", ToolErrorCode.PERMISSION_DENIED.value
                    )
                    return ToolResult.error_result(
                        ToolErrorCode.PERMISSION_DENIED, summary
                    )
                if summary.startswith("not_found:"):
                    Tool.audit_operation(
                        "desktop", "observe", ToolErrorCode.NOT_FOUND.value
                    )
                    return ToolResult.error_result(ToolErrorCode.NOT_FOUND, summary)
                saved_to: str | None = None
                if saving_shot and screenshot_path and frame is not None:
                    if getattr(ctx.deps, "path_resolver", None) is not None or getattr(
                        ctx.deps, "sandbox_enabled", False
                    ):
                        out_path = get_or_create_path_resolver(ctx.deps).resolve(
                            screenshot_path
                        )
                    else:
                        out_path = Path(screenshot_path)
                        if not out_path.is_absolute():
                            base_ws = (
                                getattr(ctx.deps, "custom_workspace", None)
                                or getattr(ctx.deps, "cwd", None)
                                or getattr(ctx.deps, "workspace_root", None)
                            )
                            if base_ws:
                                out_path = Path(base_ws) / out_path
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_bytes(frame.jpeg)
                    saved_to = str(out_path)
                    summary = f"Saved screenshot: {saved_to}\n{summary}"
                Tool.audit_operation("desktop", "observe", "ok")
                res = ToolResult.success_result(
                    summary,
                    metadata={
                        "element_count": len(table) if table else 0,
                        "window_id": table.window_id if table else None,
                        "screenshot_path": saved_to,
                    },
                )
                if frame is not None and frame.jpeg and _context_supports_vision(ctx):
                    return ToolReturn(
                        return_value=res,
                        content=[
                            BinaryContent(data=frame.jpeg, media_type="image/jpeg")
                        ],
                    )
                return res

            if action == "find":
                assert target is not None
                found = await session.find_target(target, app=app, window_id=window_id)
                Tool.audit_operation(
                    "desktop", "find", "ok" if found.get("found") else "not_found"
                )
                if found.get("denied"):
                    Tool.audit_operation(
                        "desktop", "find", ToolErrorCode.PERMISSION_DENIED.value
                    )
                    return ToolResult.error_result(
                        ToolErrorCode.PERMISSION_DENIED,
                        str(found.get("error") or "denied"),
                        metadata=found,
                    )
                if not found.get("found"):
                    return ToolResult.error_result(
                        ToolErrorCode.NOT_FOUND,
                        str(
                            found.get("error")
                            or f"Could not locate '{target}' on screen."
                        ),
                        metadata=found,
                    )
                ref_part = f" {found['ref']}" if "ref" in found else ""
                at_part = (
                    f" @{found['at'][0]},{found['at'][1]}" if "at" in found else ""
                )
                msg = (
                    f"Found{ref_part} {found['label']}{at_part} "
                    f"(via {found['via']} in {found['ms']}ms)"
                )
                return ToolResult.success_result(msg, metadata=found)

            if action == "check":
                q_str = str(question or target or "").strip()
                checked = await session.check_screen(
                    q_str, app=app, window_id=window_id
                )
                if checked.get("denied"):
                    Tool.audit_operation(
                        "desktop", "check", ToolErrorCode.PERMISSION_DENIED.value
                    )
                    return ToolResult.error_result(
                        ToolErrorCode.PERMISSION_DENIED,
                        str(checked.get("error") or "denied"),
                        metadata=checked,
                    )
                if not checked.get("ok"):
                    Tool.audit_operation("desktop", "check", "error")
                    return ToolResult.error_result(
                        ToolErrorCode.EXECUTION_FAILED,
                        str(checked.get("error") or "Verification failed"),
                        metadata=checked,
                    )
                Tool.audit_operation("desktop", "check", "ok")
                reason_tail = f" — {checked['reason']}" if checked.get("reason") else ""
                msg = (
                    f"Check: {checked['answer']} "
                    f"(confidence={checked.get('confidence', 0.0):.2f} in {checked.get('ms', 0)}ms)"
                    f"{reason_tail}"
                )
                return ToolResult.success_result(msg, metadata=checked)

            # Mutating operations
            assert lines is not None
            policy = getattr(ctx.deps, "tool_approval_policy", None) or {}
            if (
                policy.get(self.name) == "always_deny"
                or policy.get(self.tool_name) == "always_deny"
            ):
                Tool.audit_operation(
                    "desktop", "act", ToolErrorCode.PERMISSION_DENIED.value
                )
                return ToolResult.error_result(
                    ToolErrorCode.PERMISSION_DENIED,
                    "denied: Desktop tool is denied by tool approval policy.",
                )

            effective_mode = _resolve_deps_permission_mode(ctx.deps)
            if action == "perform":
                from suzent.desktop.actor import FastActor, WorkingContext
                from suzent.desktop.runtime import perform

                if (
                    not _context_supports_vision(ctx)
                    or not getattr(ctx, "model", None)
                    or policy.get("DesktopTool") == "always_deny"
                ):
                    return ToolResult.error_result(
                        ToolErrorCode.PERMISSION_DENIED,
                        "perform requires an authorized vision model",
                    )
                status, shot = await perform(
                    session,
                    FastActor(ctx.model, getattr(ctx.deps, "model_id", None) or ""),
                    WorkingContext(
                        objective,
                        expected,
                        tuple(lines),
                        expected_title=expected_title,
                        after_action_wait=after_action_wait,
                    ),
                    app=app,
                    window_id=window_id,
                    mode=effective_mode,
                )
                ok = status.startswith("ok:")
                Tool.audit_operation("desktop", "perform", "ok" if ok else "stopped")
                result = (
                    ToolResult.success_result(status)
                    if ok
                    else ToolResult.error_result(ToolErrorCode.EXECUTION_FAILED, status)
                )
                if shot and observe_after:
                    return ToolReturn(
                        return_value=result,
                        content=[
                            BinaryContent(data=shot.jpeg, media_type="image/jpeg")
                        ],
                    )
                return result
            wants_post_shot = bool(observe_after and _context_supports_vision(ctx))
            # DesktopTool has requires_approval=True, so non-readonly planner calls only reach
            # forward() after PermissionEngine authorizes them (interactive user approval,
            # saved allow rule, AutoPermissionClassifier, or FULL_ACCESS). Connect that
            # authorization to DesktopSession while retaining Tier 0 and PLAN/STRICT_READONLY blocks.
            result_text = await session.execute_lines(
                lines,
                app=app,
                window_id=window_id,
                allow_raw_coords=True,
                approved_by_tool_gate=True,
                mode_override=effective_mode,
                observe_after=observe_after,
                return_post_screenshot=wants_post_shot,
            )
            failed_prefixes = (
                "busy:",
                "timeout:",
                "invalid_argument:",
                "denied:",
                "confirmation_required:",
                "not_found:",
                "desktop_unavailable:",
                "stopped:",
                "stuck:",
                "error:",
            )
            first_line = result_text.splitlines()[0]
            if first_line.startswith(failed_prefixes) or "stopped -> " in first_line:
                code = ToolErrorCode.EXECUTION_FAILED
                if "invalid_argument:" in first_line:
                    code = ToolErrorCode.INVALID_ARGUMENT
                elif "denied:" in first_line or "confirmation_required:" in first_line:
                    code = ToolErrorCode.PERMISSION_DENIED
                elif "not_found:" in first_line:
                    code = ToolErrorCode.NOT_FOUND
                Tool.audit_operation("desktop", "act", code.value)
                return ToolResult.error_result(code, result_text)

            Tool.audit_operation("desktop", "act", "ok")
            post_frame = session.last_post_action_frame if wants_post_shot else None
            res = ToolResult.success_result(result_text)
            if post_frame is not None and post_frame.jpeg:
                return ToolReturn(
                    return_value=res,
                    content=[
                        BinaryContent(data=post_frame.jpeg, media_type="image/jpeg")
                    ],
                )
            return res

        except DesktopUnavailableError as exc:
            Tool.audit_operation("desktop", action, "unavailable")
            return ToolResult.error_result(ToolErrorCode.EXECUTION_FAILED, str(exc))
        except Exception as exc:
            logger.warning("DesktopTool {} failed ({})", action, type(exc).__name__)
            Tool.audit_operation("desktop", action, "error")
            return ToolResult.error_result(ToolErrorCode.EXECUTION_FAILED, str(exc))
