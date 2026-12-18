"""Lightweight shell PR and worktree activity capture for chat sessions.

Extracts GitHub PR creation/mutation and manual ``git worktree add`` events from
completed shell tool calls without blocking the tool execution path.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from suzent.logger import get_logger

logger = get_logger(__name__)

_config_write_lock = threading.Lock()

_MAX_COMMAND_SCAN = 32 * 1024
_MAX_OUTPUT_HALF_SCAN = 16 * 1024
_MAX_LINKED_PRS = 8
_MAX_LINKED_WORKTREES = 4

# Fast-path substring gate: 99% of shell commands bail out in ~1us before any regex runs.
_FAST_KEYWORDS = ("gh", "push", "worktree")

_SHELL_TOOL_NAMES = frozenset(
    {
        "bash",
        "shell",
        "run_command",
        "runcommandtool",
        "start_command",
        "exec_command",
        "terminal",
        "command",
        "powershell",
        "execute",
        "execute_command",
    }
)

# Command boundary past env assignments and common wrappers (`env`, `time`, `nohup`, `timeout 60`).
_COMMAND_START = (
    r"(?:^|[;&|({`\n]|\b(?:do|then|else)\s)\s*"
    r"(?:(?:\w+=\S*|env|time|nohup|timeout\s+\S+)\s+)*"
)
_GH_PR_CREATE_RE = re.compile(
    rf"{_COMMAND_START}gh\s+pr\s+create(?=$|[\s;&|)])",
    re.MULTILINE,
)
_GH_PR_MUTATION_RE = re.compile(
    rf"{_COMMAND_START}gh\s+pr\s+(merge|edit|close|reopen|ready)(?=$|[\s;&|)])",
    re.MULTILINE,
)
_LISTS_OTHER_PRS_RE = re.compile(
    r"\bgh\s+(?:pr\s+(?:list|status)|search\s+prs|api)\b",
)
_QUOTED_OR_COMMENT_RE = re.compile(
    r"'[^']*'|\"(?:\\[\s\S]|[^\"\\])*\"|(?:^|(?<=[\s;&|(]))#[^\n]*|\\\n|\\[\s\S]",
    re.MULTILINE,
)
_COMMAND_SEP_RE = re.compile(r"&&|\|\||[;|\n]")
_HEREDOC_START_RE = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
_PR_URL_LINE_RE = re.compile(
    r"^[ \t]*(https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/(\d+)(?:/[^\s]*)?)[ \t\r]*$",
    re.MULTILINE,
)
_PR_URL_ANY_RE = re.compile(
    r"https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/pull/(\d+)"
)
# One shell word: quoted runs and unquoted characters, each matched one way.
# An unquoted run nested in the repeat (``(?:[^\s]+)+``) split a long
# ``git -c key=value`` exponentially many ways, and the failed ``push`` search
# held the GIL for hours, freezing the whole server.
_SHELL_ARG = r"(?:'[^']*'|\"(?:\\.|[^\"\\])*\"|\\.|[^\s'\"\\])+"
_GIT_GLOBAL_OPTS = (
    rf"(?:\s+(?:-[cC]\s+{_SHELL_ARG}|--[a-z-]+={_SHELL_ARG}|--no-pager|--bare))*"
)
_GIT_PUSH_RE = re.compile(
    rf"{_COMMAND_START}git{_GIT_GLOBAL_OPTS}\s+push(?=$|[\s;&|)])",
    re.MULTILINE,
)
_GIT_PUSH_DRY_RUN_RE = re.compile(
    r"(?:^|\s)(?:--dry-run|-[a-mp-zA-Z]*n[a-zA-Z]*)(?=$|\s)"
)
_GIT_WORKTREE_ADD_RE = re.compile(
    rf"{_COMMAND_START}git{_GIT_GLOBAL_OPTS}\s+worktree\s+add(?:\s+([^\n;&|]+))",
    re.MULTILINE,
)
_WORKTREE_VALUE_FLAGS = frozenset({"-b", "-B", "--reason"})
_WORKTREE_BOOL_FLAGS = frozenset(
    {
        "-f",
        "--force",
        "-d",
        "--detach",
        "--checkout",
        "--no-checkout",
        "--guess-remote",
        "--no-guess-remote",
        "--track",
        "--no-track",
        "--lock",
        "-q",
        "--quiet",
        "--orphan",
    }
)


def _bound_output(output: str) -> str:
    if len(output) <= _MAX_OUTPUT_HALF_SCAN * 2:
        return output
    return output[:_MAX_OUTPUT_HALF_SCAN] + "\n" + output[-_MAX_OUTPUT_HALF_SCAN:]


def _strip_heredocs(script: str) -> str:
    """Remove heredoc body lines so PR URLs or command text inside PR bodies are ignored."""
    if "<<" not in script:
        return script
    lines = script.splitlines(keepends=True)
    out: list[str] = []
    terminator: str | None = None
    for line in lines:
        if terminator is not None:
            if line.strip() == terminator:
                terminator = None
            continue
        out.append(line)
        match = _HEREDOC_START_RE.search(line)
        if match:
            terminator = match.group(2)
    return "".join(out)


def _shell_code(script: str) -> str:
    """Return executable shell code with heredoc bodies, quotes, comments, and escapes neutralized."""
    bodyless = _strip_heredocs(script)
    return _QUOTED_OR_COMMENT_RE.sub(
        lambda m: "" if m.group(0) == "\\\n" else "''",
        bodyless,
    )


def _split_segments(script: str) -> list[str]:
    """Split shell text at unquoted command separators."""
    segments: list[str] = []
    start = 0
    quote: str | None = None
    i = 0
    n = len(script)
    while i < n:
        ch = script[i]
        if quote is not None:
            if ch == "\\" and quote == '"':
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch == "\\":
            i += 2
            continue
        pair = script[i : i + 2]
        if pair == ">|":
            i += 2
            continue
        if pair in ("&&", "||"):
            segments.append(script[start:i])
            i += 2
            start = i
            continue
        if ch in (";", "|", "\n"):
            segments.append(script[start:i])
            i += 1
            start = i
            continue
        i += 1
    segments.append(script[start:])
    return segments


def _fast_skip(command: str) -> bool:
    if not command:
        return True
    sample = command[:_MAX_COMMAND_SCAN]
    return not any(keyword in sample for keyword in _FAST_KEYWORDS)


def extract_opened_prs(command: str, output: str) -> list[dict[str, Any]]:
    """Extract GitHub PRs created by ``gh pr create`` in *command* from *output*.

    Mirrors Orca's anti-false-positive guards:
    - Ignores ``gh pr create`` appearing inside quotes, comments, or heredocs.
    - Rejects scripts that also run PR-listing commands (``gh pr list`` / ``status`` / ``api``).
    - Accepts only standalone PR URL lines in stdout.
    - Excludes PR numbers already named in non-create segments of the script.
    - Drops the batch if more unique PR URLs appear than ``gh pr create`` invocations.
    """
    if not command or not output or "gh" not in command[:_MAX_COMMAND_SCAN]:
        return []
    if "github.com/" not in output or "/pull/" not in output:
        return []

    script = command[:_MAX_COMMAND_SCAN]
    code = _shell_code(script)
    creates = len(_GH_PR_CREATE_RE.findall(code))
    if creates == 0:
        return []

    other_code = "\n".join(
        part
        for part in _COMMAND_SEP_RE.split(code)
        if not _GH_PR_CREATE_RE.search(part)
    )
    if _LISTS_OTHER_PRS_RE.search(other_code):
        return []

    other_raw = "\n".join(
        seg
        for seg in _split_segments(_strip_heredocs(script))
        if not _GH_PR_CREATE_RE.search(_shell_code(seg))
    )

    bounded_out = _bound_output(output)
    opened: dict[tuple[str, str, int], dict[str, Any]] = {}
    for match in _PR_URL_LINE_RE.finditer(bounded_out):
        owner, repo, num_str = match.group(2), match.group(3), match.group(4)
        number = int(num_str)
        if other_raw and re.search(
            rf"(?:^|(?<=[\s#/=(\"\'])){number}(?=$|[\s);&|/\"\'])",
            other_raw,
        ):
            continue
        key = (owner.lower(), repo.lower(), number)
        opened[key] = {
            "owner": owner,
            "repo": repo,
            "number": number,
            "url": f"https://github.com/{owner}/{repo}/pull/{number}",
        }

    if not opened or len(opened) > creates:
        return []
    return list(opened.values())


def extract_pr_mutation(command: str, output: str = "") -> dict[str, Any] | None:
    """Detect commands that mutate PR/branch state (``git push`` or ``gh pr merge/...``)."""
    if not command:
        return None
    script = command[:_MAX_COMMAND_SCAN]
    if "gh" not in script and "push" not in script:
        return None
    code = _shell_code(script)

    pr_match = _GH_PR_MUTATION_RE.search(code)
    if pr_match:
        action = pr_match.group(1)
        result: dict[str, Any] = {"kind": f"pr_{action}"}
        if output:
            url_match = _PR_URL_ANY_RE.search(_bound_output(output))
            if url_match:
                result["owner"] = url_match.group(1)
                result["repo"] = url_match.group(2)
                result["number"] = int(url_match.group(3))
        return result

    if "push" in code:
        for segment in _COMMAND_SEP_RE.split(code):
            if _GIT_PUSH_RE.search(segment) and not _GIT_PUSH_DRY_RUN_RE.search(
                segment
            ):
                return {"kind": "git_push"}

    return None


def _tokenize_simple(text: str) -> list[str]:
    """Minimal shell word splitter that preserves quoted paths without raising."""
    tokens: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if quote is not None:
            if ch == quote:
                quote = None
            else:
                buf.append(ch)
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch.isspace():
            if buf:
                tokens.append("".join(buf))
                buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    if buf:
        tokens.append("".join(buf))
    return tokens


def _apply_dir_change(base: Path | None, target: str) -> Path | None:
    if not target or target == "-" or "$" in target:
        return base
    p = Path(target).expanduser()
    if p.is_absolute():
        return p
    return (base / p) if base is not None else p


def _update_cwd_from_segment(segment: str, current_cwd: Path | None) -> Path | None:
    tokens = _tokenize_simple(segment.strip())
    if not tokens:
        return current_cwd
    cmd = tokens[0].lower()
    if cmd not in {"cd", "pushd", "set-location", "sl", "chdir"}:
        return current_cwd
    # Skip flags such as `cd -P`, `cd /d`, `Set-Location -Path`.
    args: list[str] = []
    i = 1
    while i < len(tokens):
        tok = tokens[i]
        tok_l = tok.lower()
        if tok == "--":
            args.extend(tokens[i + 1 :])
            break
        if tok_l in {"-path", "-literalpath"} and i + 1 < len(tokens):
            args.append(tokens[i + 1])
            i += 2
            continue
        if tok_l in {"-l", "-p", "/d"} or tok.startswith("-"):
            i += 1
            continue
        args.append(tok)
        i += 1
    if not args:
        return Path.home() if cmd in {"cd", "set-location", "sl"} else current_cwd
    return _apply_dir_change(current_cwd, args[0])


def _effective_git_cwd(segment: str, current_cwd: Path | None) -> Path | None:
    """Apply any `git -C <dir>` options preceding `worktree` on a single segment."""
    tokens = _tokenize_simple(segment.strip())
    git_cwd = current_cwd
    try:
        git_idx = next(i for i, tok in enumerate(tokens) if tok.lower() == "git")
    except StopIteration:
        return git_cwd
    i = git_idx + 1
    while i < len(tokens):
        tok = tokens[i]
        if tok == "worktree":
            break
        if tok == "-C" and i + 1 < len(tokens):
            git_cwd = _apply_dir_change(git_cwd, tokens[i + 1])
            i += 2
            continue
        if tok.startswith("-C") and len(tok) > 2:
            git_cwd = _apply_dir_change(git_cwd, tok[2:])
            i += 1
            continue
        if tok in {"-c", "--git-dir", "--work-tree"} and i + 1 < len(tokens):
            i += 2
            continue
        i += 1
    return git_cwd


def extract_created_worktrees(command: str, cwd: str | None = None) -> list[str]:
    """Extract target directory paths from ``git worktree add`` invocations."""
    if not command or "worktree" not in command[:_MAX_COMMAND_SCAN]:
        return []
    script = _strip_heredocs(command[:_MAX_COMMAND_SCAN])
    paths: list[str] = []
    current_cwd = Path(cwd) if cwd else None
    for segment in _split_segments(script):
        code_seg = _shell_code(segment)
        if not _GIT_WORKTREE_ADD_RE.search(code_seg):
            current_cwd = _update_cwd_from_segment(segment, current_cwd)
            continue
        raw_match = _GIT_WORKTREE_ADD_RE.search(segment)
        if not raw_match:
            continue
        tokens = _tokenize_simple(raw_match.group(1).strip())
        skip_next = False
        target: str | None = None
        for token in tokens:
            if skip_next:
                skip_next = False
                continue
            if token == "--":
                continue
            if token in _WORKTREE_VALUE_FLAGS:
                skip_next = True
                continue
            if token in _WORKTREE_BOOL_FLAGS or token.startswith("-"):
                continue
            target = token
            break
        if not target:
            continue
        git_cwd = _effective_git_cwd(segment, current_cwd)
        candidate = Path(target).expanduser()
        if not candidate.is_absolute() and git_cwd is not None:
            candidate = git_cwd / candidate
        try:
            resolved = str(candidate.resolve())
        except OSError:
            resolved = str(candidate)
        if resolved not in paths:
            paths.append(resolved)
    return paths


def is_shell_tool_name(tool_name: str | None) -> bool:
    if not tool_name:
        return False
    normalized = tool_name.strip().lower().replace("-", "_")
    if normalized in _SHELL_TOOL_NAMES:
        return True
    return normalized.endswith(("_bash", "_shell", "_command", "_terminal"))


def extract_shell_command_from_args(args_str: str | None) -> str | None:
    """Extract raw shell command string from JSON-encoded ACP tool arguments."""
    if not args_str:
        return None
    stripped = args_str.strip()
    if not stripped:
        return None
    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            return None
        if isinstance(parsed, dict):
            for key in ("command", "cmd", "content", "script"):
                value = parsed.get(key)
                if isinstance(value, str) and value.strip():
                    return value
                if isinstance(value, list) and all(isinstance(v, str) for v in value):
                    return " ".join(value)
        return None
    return stripped


def _merge_linked_prs(
    existing: list[Any],
    incoming: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], bool]:
    """Prepend new PR entries deduplicated by (owner, repo, number), newest first."""
    now_iso = datetime.now(UTC).isoformat()
    seen: set[tuple[str, str, int]] = set()
    normalized_existing: list[dict[str, Any]] = []
    for item in existing:
        if not isinstance(item, dict):
            continue
        owner = str(item.get("owner") or "").strip()
        repo = str(item.get("repo") or "").strip()
        number = item.get("number")
        if not owner or not repo or not isinstance(number, int) or number <= 0:
            continue
        key = (owner.lower(), repo.lower(), number)
        if key in seen:
            continue
        seen.add(key)
        normalized_existing.append(item)

    added: list[dict[str, Any]] = []
    for pr in incoming:
        owner = str(pr.get("owner") or "").strip()
        repo = str(pr.get("repo") or "").strip()
        number = pr.get("number")
        if not owner or not repo or not isinstance(number, int) or number <= 0:
            continue
        key = (owner.lower(), repo.lower(), number)
        if key in seen:
            continue
        seen.add(key)
        added.append(
            {
                "owner": owner,
                "repo": repo,
                "number": number,
                "url": str(
                    pr.get("url") or f"https://github.com/{owner}/{repo}/pull/{number}"
                ),
                "created_at": now_iso,
            }
        )

    if not added:
        return normalized_existing, False
    merged = (added + normalized_existing)[:_MAX_LINKED_PRS]
    return merged, True


def _merge_linked_worktrees(
    existing: list[Any],
    incoming: list[str],
) -> tuple[list[str], bool]:
    seen: set[str] = set()
    normalized_existing: list[str] = []
    for raw in existing:
        if not isinstance(raw, str) or not raw.strip():
            continue
        key = raw.replace("\\", "/").lower()
        if key in seen:
            continue
        seen.add(key)
        normalized_existing.append(raw)

    added: list[str] = []
    for raw in incoming:
        key = raw.replace("\\", "/").lower()
        if key in seen:
            continue
        seen.add(key)
        added.append(raw)

    if not added:
        return normalized_existing, False
    merged = (added + normalized_existing)[:_MAX_LINKED_WORKTREES]
    return merged, True


def _emit_git_status_refresh(chat_id: str, *, force_refresh: bool = False) -> None:
    try:
        from suzent.core.stream_registry import emit_bus_event

        payload: dict[str, Any] = {
            "event": "git_status_updated",
            "chat_id": chat_id,
        }
        if force_refresh:
            payload["force_refresh"] = True
        emit_bus_event(payload)
    except Exception as exc:
        logger.debug(f"Failed to emit git_status_updated for {chat_id}: {exc}")


def extract_standalone_pr_url_lines(text: str) -> list[str]:
    """Return deduplicated standalone GitHub PR URL lines found in ``text``."""
    if not text or "/pull/" not in text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for match in _PR_URL_LINE_RE.finditer(text):
        url = f"https://github.com/{match.group(2)}/{match.group(3)}/pull/{int(match.group(4))}"
        key = url.lower()
        if key not in seen:
            seen.add(key)
            found.append(url)
    return found


def _record_prs_for_chat(
    chat_id: str,
    opened_prs: list[dict[str, Any]],
    *,
    bubble_to_parent: bool = True,
) -> bool:
    from suzent.core.focal_agent import FOCAL_CHAT_ID
    from suzent.database import get_database

    db = get_database()
    parent_id: str | None = None
    with _config_write_lock:
        chat = db.get_chat(chat_id, include_agent_state=False, copy_messages=False)
        if chat is None:
            return False
        cfg = chat.config if isinstance(chat.config, dict) else {}
        existing = (
            cfg.get("linked_prs") if isinstance(cfg.get("linked_prs"), list) else []
        )
        merged, changed = _merge_linked_prs(existing, opened_prs)
        if changed:
            db.merge_chat_config(chat_id, {"linked_prs": merged})
        raw_parent = cfg.get("parent_chat_id")
        if isinstance(raw_parent, str) and raw_parent:
            parent_id = raw_parent

    if (
        bubble_to_parent
        and parent_id
        and parent_id != chat_id
        and parent_id != FOCAL_CHAT_ID
    ):
        if _record_prs_for_chat(parent_id, opened_prs, bubble_to_parent=False):
            _emit_git_status_refresh(parent_id, force_refresh=True)

    return changed


def _record_worktrees_for_chat(chat_id: str, worktree_paths: list[str]) -> bool:
    from suzent.core.worktree_manager import resolve_main_repo_root
    from suzent.database import get_database

    valid_paths = [
        path
        for path in worktree_paths
        if Path(path).is_dir() and resolve_main_repo_root(path) is not None
    ]
    if not valid_paths:
        return False

    db = get_database()
    with _config_write_lock:
        chat = db.get_chat(chat_id, include_agent_state=False, copy_messages=False)
        if chat is None:
            return False
        cfg = chat.config if isinstance(chat.config, dict) else {}
        existing = (
            cfg.get("linked_worktrees")
            if isinstance(cfg.get("linked_worktrees"), list)
            else []
        )
        merged, changed = _merge_linked_worktrees(existing, valid_paths)
        if changed:
            db.merge_chat_config(chat_id, {"linked_worktrees": merged})
        return changed


def observe_shell_pr_activity(
    chat_id: str | None,
    command: str | None,
    output: str | None,
    *,
    exit_code: int | None = None,
    cwd: str | None = None,
) -> dict[str, Any] | None:
    """Capture PR creation/mutation and manual worktrees from a finished shell command.

    Designed to be safe to call on every shell completion: returns immediately in ~1us
    when the command contains none of the fast-path keywords, never performs network I/O,
    and swallows unexpected errors so shell tool calls are never disrupted.
    """
    if not chat_id or not command or _fast_skip(command):
        return None

    try:
        from suzent.core.git_pr_status import invalidate_pr_cache

        out_text = output or ""
        opened_prs = extract_opened_prs(command, out_text)
        mutation = extract_pr_mutation(command, out_text)
        created_worktrees = (
            extract_created_worktrees(command, cwd=cwd)
            if exit_code in (None, 0)
            else []
        )

        if not opened_prs and not mutation and not created_worktrees:
            return None

        changed_prs = False
        if opened_prs:
            changed_prs = _record_prs_for_chat(chat_id, opened_prs)
            for pr in opened_prs:
                invalidate_pr_cache(
                    owner=pr["owner"], repo=pr["repo"], number=pr["number"]
                )

        changed_worktrees = False
        if created_worktrees:
            changed_worktrees = _record_worktrees_for_chat(chat_id, created_worktrees)

        if mutation:
            invalidate_pr_cache(
                owner=mutation.get("owner"),
                repo=mutation.get("repo"),
                number=mutation.get("number"),
            )

        if changed_prs or mutation or changed_worktrees:
            _emit_git_status_refresh(
                chat_id,
                force_refresh=bool(changed_prs or mutation),
            )

        return {
            "opened_prs": opened_prs,
            "mutation": mutation,
            "created_worktrees": created_worktrees,
        }
    except Exception as exc:
        logger.debug(f"Shell PR activity capture skipped for {chat_id}: {exc}")
        return None


def observe_acp_tool_pr_activity(
    chat_id: str | None,
    tool_name: str | None,
    args_str: str | None,
    output: str | None,
    *,
    failed: bool = False,
    cwd: str | None = None,
) -> dict[str, Any] | None:
    """Observe a completed ACP tool call for PR/worktree activity."""
    if not chat_id or not is_shell_tool_name(tool_name):
        return None
    command = extract_shell_command_from_args(args_str)
    if not command:
        return None
    return observe_shell_pr_activity(
        chat_id,
        command,
        output,
        exit_code=1 if failed else 0,
        cwd=cwd,
    )
