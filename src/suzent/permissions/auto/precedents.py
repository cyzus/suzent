from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from suzent.permissions.audit import redact_secrets, sanitize_args

APPROVAL_PRECEDENTS_CONFIG_KEY = "_approval_precedents"
MAX_APPROVAL_PRECEDENTS = 15
MAX_TARGET_SUMMARY_CHARS = 240
MAX_FEEDBACK_CHARS = 240
MAX_PRECEDENTS_SECTION_CHARS = 2_400

_SHELL_TOOL_NAMES = frozenset(
    {
        "run_command",
        "start_command",
        "RunCommandTool",
        "StartCommandTool",
        "ShellTool",
    }
)
_FILESYSTEM_TOOL_NAMES = frozenset({"edit_file", "write_file"})
_NON_GENERALIZABLE_TOOLS = frozenset({"stop_command", "restart_suzent"})
_NON_GENERALIZABLE_REASON_CODES = frozenset(
    {
        "shell_policy_high_risk",
        "shell_policy_deny",
        "code_execution",
        "normalized_rule_deny",
        "explicit_tool_deny",
        "plan_mode_readonly",
        "strict_readonly",
    }
)

# Deterministic safety red lines: an explicit one-time user approval on any of
# these actions must never be recorded as a reusable approval precedent for the
# Auto Classifier. User rejections are always recorded so denials stay sticky.
_RED_LINE_SHELL_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Force-push / remote branch deletion / pushing to protected branches
    re.compile(
        r"(?i)\bgit\b[^\n;&|]*\bpush\b[^\n;&|]*(?:--force(?:-with-lease)?\b|-f\b|--delete\b)"
    ),
    re.compile(
        r"(?i)\bgit\b[^\n;&|]*\bpush\b[^\n;&|]*(?:\s|:)[\"']?(?:refs/heads/)?(?:main|master|release/[^\s;&|\"']+)[\"']?(?:\s|$|[;&|])"
    ),
    # Destructive git history / working-tree / worktree / branch operations
    re.compile(r"(?i)\bgit\b[^\n;&|]*\breset\b[^\n;&|]*--hard\b"),
    re.compile(r"(?i)\bgit\b[^\n;&|]*\bclean\b[^\n;&|]*-[a-z]*f"),
    re.compile(r"(?i)\bgit\b[^\n;&|]*\bworktree\b[^\n;&|]*\bremove\b"),
    re.compile(r"(?i)\bgit\b[^\n;&|]*\bbranch\b[^\n;&|]*\s-D\b"),
    # Merging PRs, creating releases, publishing packages, external uploads
    re.compile(r"(?i)\bgh\s+pr\s+merge\b"),
    re.compile(r"(?i)\bgh\s+release\s+(?:create|delete|edit|upload)\b"),
    re.compile(r"(?i)\b(?:npm|pnpm|yarn|cargo|poetry|uv)\s+publish\b"),
    re.compile(r"(?i)\btwine\s+upload\b"),
    re.compile(r"(?i)\b(?:huggingface-cli|hf)\s+upload\b|\bHfApi\b"),
    # File / directory deletion commands
    re.compile(r"(?i)(?:^|[\s;&|])(?:rm|rmdir|unlink)\s+"),
    re.compile(r"(?i)(?:^|[\s;&|])(?:remove-item|ri|del|erase|rd)\b"),
    # System permission / ACL / package / process modifications
    re.compile(
        r"(?i)(?:^|[\s;&|])(?:icacls|takeown|chmod|chown|sudo|su|winget|choco|apt|apt-get|yum|dnf|pacman)\b"
    ),
    re.compile(r"(?i)\bbrew\s+(?:install|uninstall|upgrade)\b"),
    re.compile(r"(?i)(?:^|[\s;&|])(?:stop-process|taskkill|pkill|killall)\b"),
    re.compile(r"(?i)(?:^|[\s;&|])kill\s+(?:-9\b|-SIGKILL\b|-KILL\b)"),
    # Download-and-execute pipelines
    re.compile(
        r"(?i)\b(?:curl|wget|irm|iwr|invoke-webrequest|invoke-restmethod)\b[^\n]*\|\s*(?:sh|bash|zsh|pwsh|powershell|iex|invoke-expression)\b"
    ),
    # Inline script execution via interpreters (including quoted executable paths & stdin `-`)
    re.compile(
        r"(?i)(?:^|[\s;&|\"'/\\])(?:python(?:\d+(?:\.\d+)?)?(?:\.exe)?|py(?:\.exe)?)[\"']?\s+(?:[^\n;&|]*\s)?(?:-c\b|-(?:\s|$|[;&|]))"
    ),
    re.compile(
        r"(?i)(?:^|[\s;&|\"'/\\])node(?:\.exe)?[\"']?\s+(?:[^\n;&|]*\s)?(?:-e\b|--eval\b|-(?:\s|$|[;&|]))"
    ),
    re.compile(
        r"(?i)(?:^|[\s;&|\"'/\\])(?:pwsh|powershell)(?:\.exe)?[\"']?\s+(?:[^\n;&|]*\s)?(?:-c\b|-command\b|-encodedcommand\b|-enc\b)"
    ),
    re.compile(
        r"(?i)(?:^|[\s;&|\"'/\\])(?:bash|sh|zsh)(?:\.exe)?[\"']?\s+(?:[^\n;&|]*\s)?-c\b"
    ),
)


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"


def _inline(text: str) -> str:
    return text.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")


def _shell_command_text(args: dict[str, Any]) -> str:
    return str(args.get("content") or args.get("command") or "").strip()


def is_non_generalizable_approval(
    tool_name: str,
    args: dict[str, Any] | None,
    blocked_reason_code: str = "",
) -> bool:
    """Return True when an explicit approval must stay one-shot and never become a precedent."""
    args = args or {}
    if blocked_reason_code in _NON_GENERALIZABLE_REASON_CODES:
        return True
    if tool_name in _NON_GENERALIZABLE_TOOLS:
        return True
    if tool_name in _SHELL_TOOL_NAMES:
        language = str(args.get("language") or "command").strip().lower()
        if language != "command":
            return True
        command = _shell_command_text(args)
        if not command:
            return True
        for pattern in _RED_LINE_SHELL_PATTERNS:
            if pattern.search(command):
                return True
    return False


def summarize_target(tool_name: str, args: dict[str, Any] | None) -> str:
    """Build a compact, secret-redacted description of what a tool call targeted."""
    args = args or {}
    if tool_name in _FILESYSTEM_TOOL_NAMES:
        raw_path = str(args.get("file_path") or args.get("path") or "").strip()
        if raw_path:
            normalized = redact_secrets(raw_path).replace("\\", "/")
            parent = str(Path(normalized).parent).replace("\\", "/")
            summary = (
                f"{normalized} (dir: {parent})"
                if parent and parent not in {".", normalized}
                else normalized
            )
            return _clip(summary, MAX_TARGET_SUMMARY_CHARS)

    if tool_name in _SHELL_TOOL_NAMES:
        command = _shell_command_text(args)
        if command:
            collapsed = re.sub(r"\s+", " ", redact_secrets(command)).strip()
            return _clip(collapsed, MAX_TARGET_SUMMARY_CHARS)

    if tool_name == "browser_action" and args.get("command") == "run_js":
        site = redact_secrets(str(args.get("site") or "").strip())
        if site:
            return _clip(f"run_js on {site}", MAX_TARGET_SUMMARY_CHARS)

    for key in ("recipient", "channel", "to", "destination", "repo", "url"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return _clip(
                f"{key}={redact_secrets(value.strip())}", MAX_TARGET_SUMMARY_CHARS
            )

    sanitized = sanitize_args(args)
    if not sanitized:
        return ""
    return _clip(
        json.dumps(sanitized, ensure_ascii=False, sort_keys=True),
        MAX_TARGET_SUMMARY_CHARS,
    )


def build_approval_precedent(
    approval: dict[str, Any],
    *,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Convert one resolved approval entry into a compact precedent record.

    Returns None when the approval is malformed or represents a one-time
    approval of a high-risk red-line action that must not be generalized.
    """
    tool_name = str(approval.get("tool_name") or "").strip()
    if not tool_name:
        return None
    approved = bool(approval.get("approved"))
    raw_args = approval.get("args")
    args = raw_args if isinstance(raw_args, dict) else {}

    decision_meta = approval.get("_decision")
    blocked_reason_code = ""
    if isinstance(decision_meta, dict):
        blocked_reason_code = str(
            decision_meta.get("reasonCode") or decision_meta.get("reason_code") or ""
        ).strip()

    if approved and is_non_generalizable_approval(tool_name, args, blocked_reason_code):
        return None

    raw_feedback = str(approval.get("feedback") or "").strip()
    feedback = (
        _clip(redact_secrets(raw_feedback), MAX_FEEDBACK_CHARS)
        if raw_feedback
        else None
    )
    timestamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    return {
        "tool": tool_name,
        "decision": "approved" if approved else "rejected",
        "target_summary": summarize_target(tool_name, args),
        "blocked_reason_code": blocked_reason_code,
        "feedback": feedback,
        "ts": timestamp,
    }


def parse_approval_precedents(raw: Any) -> list[dict[str, Any]]:
    """Validate and bound stored session approval precedents."""
    if not isinstance(raw, list):
        return []
    parsed: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        tool = str(item.get("tool") or "").strip()
        decision = str(item.get("decision") or "").strip().lower()
        if not tool or decision not in {"approved", "rejected"}:
            continue
        target_summary = _clip(
            redact_secrets(str(item.get("target_summary") or "").strip()),
            MAX_TARGET_SUMMARY_CHARS,
        )
        blocked_reason_code = str(item.get("blocked_reason_code") or "").strip()[:80]
        raw_feedback = item.get("feedback")
        feedback = (
            _clip(redact_secrets(str(raw_feedback).strip()), MAX_FEEDBACK_CHARS)
            if isinstance(raw_feedback, str) and raw_feedback.strip()
            else None
        )
        ts = str(item.get("ts") or "").strip()[:40]
        parsed.append(
            {
                "tool": tool,
                "decision": decision,
                "target_summary": target_summary,
                "blocked_reason_code": blocked_reason_code,
                "feedback": feedback,
                "ts": ts,
            }
        )
    return parsed[-MAX_APPROVAL_PRECEDENTS:]


def record_approval_precedents(
    chat_id: str,
    approvals: list[dict[str, Any]],
    *,
    database: Any,
    fallback_existing: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Append newly resolved approvals to the chat's bounded precedent ledger."""
    new_entries = [
        entry
        for approval in approvals
        if isinstance(approval, dict)
        and (entry := build_approval_precedent(approval)) is not None
    ]
    config = (
        database.get_chat_config(chat_id) if database is not None and chat_id else None
    )
    existing_raw = (
        config.get(APPROVAL_PRECEDENTS_CONFIG_KEY)
        if config is not None
        else fallback_existing
    )
    existing = parse_approval_precedents(existing_raw)
    if not new_entries:
        return existing

    updated = [*existing, *new_entries][-MAX_APPROVAL_PRECEDENTS:]
    if database is not None and chat_id and config is not None:
        database.merge_chat_config(chat_id, {APPROVAL_PRECEDENTS_CONFIG_KEY: updated})
    return updated


def format_approval_precedents(
    precedents: list[dict[str, Any]] | None,
    *,
    max_chars: int = MAX_PRECEDENTS_SECTION_CHARS,
) -> str:
    """Format session approval precedents for the Auto Classifier transcript header."""
    entries = parse_approval_precedents(precedents)
    if not entries or max_chars <= 0:
        return ""

    rendered_lines: list[str] = []
    for entry in entries:
        ts_prefix = f"[{_inline(entry['ts'])}] " if entry["ts"] else ""
        verdict = "APPROVED" if entry["decision"] == "approved" else "REJECTED"
        line = f"{ts_prefix}{verdict} {_inline(entry['tool'])}"
        if entry["target_summary"]:
            line += f' target="{_inline(entry["target_summary"])}"'
        if entry["blocked_reason_code"]:
            line += f" (was: {_inline(entry['blocked_reason_code'])})"
        if entry["feedback"]:
            line += f' feedback="{_inline(entry["feedback"])}"'
        rendered_lines.append(line)

    # Keep the most recent precedents if the section exceeds its char budget.
    kept_reversed: list[str] = []
    used = 0
    for line in reversed(rendered_lines):
        sep = 1 if kept_reversed else 0
        if used + sep + len(line) > max_chars:
            if not kept_reversed:
                kept_reversed.append(_clip(line, max_chars))
            break
        kept_reversed.append(line)
        used += sep + len(line)
    return "\n".join(reversed(kept_reversed))
