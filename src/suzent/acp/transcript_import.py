"""Zero-wakeup local JSONL transcript importer for Claude Code, Codex, and Antigravity.

Reads on-disk session transcripts directly instead of spawning an ACP adapter
subprocess and running ``initialize`` + ``session/load`` replay just to view or
adopt a historical session in Suzent.
"""

from __future__ import annotations

from collections import deque
import glob
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CLAUDE_AGENT_IDS = frozenset({"claude-code", "claude-code-api", "claude-acp"})
ANTIGRAVITY_AGENT_IDS = frozenset({"antigravity", "antigravity-acp", "agy"})
MAX_TOOL_OUTPUT_CHARS = 65_536

_ANTIGRAVITY_USER_REQUEST_RE = re.compile(
    r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>",
    re.IGNORECASE | re.DOTALL,
)
_ANTIGRAVITY_METADATA_BLOCK_RE = re.compile(
    r"<(?P<tag>"
    r"ADDITIONAL_METADATA"
    r"|USER_SETTINGS_CHANGE"
    r"|SYSTEM_REMINDER"
    r"|ADDITIONAL_CONTEXT"
    r"|EPHEMERAL_MESSAGE"
    r")\b[^>]*>.*?</(?P=tag)>",
    re.IGNORECASE | re.DOTALL,
)
_ANTIGRAVITY_GENERIC_HEADER_RE = re.compile(
    r"^(?:Created At: [^\n]*\n)?(?:Completed At: [^\n]*\n)?",
)

# Known Codex system-injected XML/markdown wrappers that appear inside
# ``role == "user"`` message items and should not be shown as user prompts.
_CODEX_INJECTED_BLOCK_RE = re.compile(
    r"<(?P<tag>"
    r"environment_context"
    r"|instructions"
    r"|user_instructions"
    r"|permissions\s+instructions"
    r"|permissions_instructions"
    r"|collaboration_mode"
    r"|turn_aborted"
    r"|subagent_notification"
    r"|skill"
    r")\b[^>]*>.*?</(?P=tag)>",
    re.IGNORECASE | re.DOTALL,
)
_CODEX_INJECTED_OPEN_ONLY_RE = re.compile(
    r"^\s*<(?:"
    r"environment_context"
    r"|instructions"
    r"|user_instructions"
    r"|permissions\s+instructions"
    r"|permissions_instructions"
    r"|collaboration_mode"
    r"|turn_aborted"
    r"|subagent_notification"
    r"|skill"
    r")\b[^>]*>.*$",
    re.IGNORECASE | re.DOTALL,
)


@dataclass(frozen=True)
class LocalTranscriptResult:
    """Parsed local CLI transcript ready to persist as a Suzent chat."""

    messages: list[dict[str, Any]]
    title: str
    cwd: str
    updated_at: str
    source_path: Path


def _is_safe_session_id(session_id: str) -> bool:
    if not session_id:
        return False
    if any(ch in session_id for ch in ("/", "\\", "\x00")):
        return False
    if ".." in session_id:
        return False
    return True


def _encode_claude_project_slug(cwd: str) -> str:
    cleaned = str(cwd or "").strip().rstrip("\\/")
    return re.sub(r"[^a-zA-Z0-9]", "-", cleaned).lower()


def _clean_session_title(raw: str, max_len: int = 120) -> str:
    text = " ".join(str(raw or "").split())
    if not text:
        return ""
    return text[: max_len - 1] + "…" if len(text) > max_len else text


def _cap_tool_output(text: str, max_chars: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    if len(text) <= max_chars:
        return text
    head_len = (max_chars * 3) // 4
    tail_len = max_chars - head_len
    omitted = len(text) - head_len - tail_len
    return f"{text[:head_len]}\n... [truncated {omitted} chars] ...\n{text[-tail_len:]}"


def _mtime_iso(path: Path) -> str:
    try:
        mtime = path.stat().st_mtime
        if mtime > 0:
            return datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
    except OSError:
        pass
    return ""


def _serialize_tool_args(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    try:
        return json.dumps(raw, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(raw)


def _append_merged_part(parts: list[dict[str, Any]], part_type: str, text: str) -> None:
    if not text:
        return
    if parts and parts[-1].get("type") == part_type:
        prev = str(parts[-1].get("text") or "")
        if (
            prev
            and not prev.endswith(("\n", " ", "\t"))
            and not text.startswith(("\n", " ", "\t"))
        ):
            parts[-1]["text"] = f"{prev}\n\n{text}"
        else:
            parts[-1]["text"] = prev + text
    else:
        parts.append({"type": part_type, "text": text})


def _first_user_title(messages: list[dict[str, Any]]) -> str:
    for msg in messages:
        if msg.get("role") == "user":
            cleaned = _clean_session_title(str(msg.get("content") or ""))
            if cleaned:
                return cleaned
    return ""


def _extract_claude_tool_result_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        chunks: list[str] = []
        for item in content:
            if isinstance(item, str):
                chunks.append(item)
            elif isinstance(item, dict):
                txt = item.get("text")
                if isinstance(txt, str):
                    chunks.append(txt)
                elif item.get("type") == "image":
                    chunks.append("[image]")
                else:
                    try:
                        chunks.append(json.dumps(item, ensure_ascii=False))
                    except (TypeError, ValueError):
                        chunks.append(str(item))
        return "\n".join(chunks)
    if isinstance(content, dict):
        try:
            return json.dumps(content, ensure_ascii=False)
        except (TypeError, ValueError):
            return str(content)
    return str(content)


def _find_claude_transcript_file(
    home: Path, session_id: str, cwd: str | None = None
) -> Path | None:
    projects_root = home / ".claude" / "projects"
    if not projects_root.is_dir():
        return None

    filename = f"{session_id}.jsonl"
    target_slug = _encode_claude_project_slug(cwd) if cwd else ""

    if target_slug:
        direct = projects_root / target_slug / filename
        try:
            if direct.is_file() and direct.stat().st_size > 0:
                return direct
        except OSError:
            pass

    priority_dirs: list[Path] = []
    other_dirs: list[Path] = []
    try:
        for entry in projects_root.iterdir():
            if not entry.is_dir():
                continue
            if target_slug and entry.name.lower() == target_slug:
                priority_dirs.append(entry)
            else:
                other_dirs.append(entry)
    except OSError:
        return None

    for directory in (*priority_dirs, *other_dirs):
        candidate = directory / filename
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        except OSError:
            continue
    return None


def _load_claude_transcript(
    agent_id: str,
    session_id: str,
    *,
    cwd: str | None = None,
    home: Path,
) -> LocalTranscriptResult | None:
    fpath = _find_claude_transcript_file(home, session_id, cwd=cwd)
    if fpath is None:
        return None

    messages: list[dict[str, Any]] = []
    assistant_parts: list[dict[str, Any]] = []
    assistant_ts = ""
    tool_parts_by_id: dict[str, dict[str, Any]] = {}

    custom_title = ""
    summary_title = ""
    session_cwd = ""
    last_timestamp = ""

    def _flush_assistant() -> None:
        nonlocal assistant_parts, assistant_ts
        if not assistant_parts:
            assistant_ts = ""
            return
        text_blocks = [
            str(p.get("text") or "")
            for p in assistant_parts
            if p.get("type") == "text" and p.get("text")
        ]
        content = "\n\n".join(text_blocks)
        if content.strip() or assistant_parts:
            row: dict[str, Any] = {
                "role": "assistant",
                "content": content,
                "parts": list(assistant_parts),
                "model": f"acp/{agent_id}",
            }
            if assistant_ts:
                row["timestamp"] = assistant_ts
            messages.append(row)
        assistant_parts = []
        assistant_ts = ""

    try:
        with fpath.open("r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                if obj.get("isSidechain") is True:
                    continue

                raw_cwd = obj.get("cwd")
                if not session_cwd and isinstance(raw_cwd, str) and raw_cwd.strip():
                    session_cwd = raw_cwd.strip()

                ts = obj.get("timestamp")
                ts_str = ts.strip() if isinstance(ts, str) and ts.strip() else ""
                if ts_str:
                    last_timestamp = ts_str

                ltype = obj.get("type")
                if ltype == "custom-title":
                    ct = obj.get("customTitle")
                    if isinstance(ct, str) and ct.strip():
                        ct_clean = ct.strip()
                        if ct_clean.lower() != "new session":
                            custom_title = _clean_session_title(ct_clean)
                    continue

                if ltype == "summary":
                    st = obj.get("summary")
                    if isinstance(st, str) and st.strip():
                        summary_title = _clean_session_title(st.strip())
                    continue

                if ltype == "user":
                    if obj.get("isMeta") is True:
                        continue
                    msg = obj.get("message")
                    if not isinstance(msg, dict):
                        continue
                    content = msg.get("content")
                    if isinstance(content, str):
                        text = content.strip()
                        if text:
                            _flush_assistant()
                            row: dict[str, Any] = {"role": "user", "content": text}
                            if ts_str:
                                row["timestamp"] = ts_str
                            messages.append(row)
                    elif isinstance(content, list):
                        user_texts: list[str] = []
                        for blk in content:
                            if isinstance(blk, str):
                                if blk.strip():
                                    user_texts.append(blk.strip())
                                continue
                            if not isinstance(blk, dict):
                                continue
                            btype = blk.get("type")
                            if btype == "tool_result":
                                tool_use_id = str(blk.get("tool_use_id") or "").strip()
                                out_text = _cap_tool_output(
                                    _extract_claude_tool_result_text(blk.get("content"))
                                )
                                is_error = bool(blk.get("is_error"))
                                if tool_use_id and tool_use_id in tool_parts_by_id:
                                    part = tool_parts_by_id[tool_use_id]
                                    part["output"] = out_text
                                    part["state"] = "output-available"
                                    if is_error:
                                        part["outcome"] = "failed"
                            elif btype in (None, "text"):
                                txt = blk.get("text")
                                if isinstance(txt, str) and txt.strip():
                                    user_texts.append(txt.strip())
                        if user_texts:
                            _flush_assistant()
                            row = {
                                "role": "user",
                                "content": "\n\n".join(user_texts),
                            }
                            if ts_str:
                                row["timestamp"] = ts_str
                            messages.append(row)
                    continue

                if ltype == "assistant":
                    msg = obj.get("message")
                    if not isinstance(msg, dict):
                        continue
                    content = msg.get("content")
                    if ts_str:
                        assistant_ts = ts_str
                    if isinstance(content, str):
                        if content:
                            _append_merged_part(assistant_parts, "text", content)
                    elif isinstance(content, list):
                        for blk in content:
                            if not isinstance(blk, dict):
                                continue
                            btype = blk.get("type")
                            if btype == "text":
                                txt = blk.get("text")
                                if isinstance(txt, str) and txt:
                                    _append_merged_part(assistant_parts, "text", txt)
                            elif btype == "thinking":
                                thinking = (
                                    blk.get("thinking")
                                    if isinstance(blk.get("thinking"), str)
                                    else blk.get("text")
                                )
                                if isinstance(thinking, str) and thinking:
                                    _append_merged_part(
                                        assistant_parts, "reasoning", thinking
                                    )
                            elif btype == "tool_use":
                                tool_id = str(blk.get("id") or "").strip()
                                tool_name = str(blk.get("name") or "tool").strip()
                                args_str = _serialize_tool_args(blk.get("input"))
                                if tool_id and tool_id in tool_parts_by_id:
                                    existing_part = tool_parts_by_id[tool_id]
                                    if tool_name:
                                        existing_part["toolName"] = tool_name
                                    if args_str:
                                        existing_part["args"] = args_str
                                else:
                                    tid = tool_id or f"tool-{len(tool_parts_by_id) + 1}"
                                    part: dict[str, Any] = {
                                        "type": "tool",
                                        "toolCallId": tid,
                                        "toolName": tool_name,
                                        "args": args_str,
                                        "state": "completed",
                                    }
                                    assistant_parts.append(part)
                                    tool_parts_by_id[tid] = part
    except OSError:
        return None

    _flush_assistant()
    if not messages:
        return None

    title = custom_title or summary_title or _first_user_title(messages)
    updated_at = last_timestamp or _mtime_iso(fpath)
    return LocalTranscriptResult(
        messages=messages,
        title=title,
        cwd=session_cwd or cwd or "",
        updated_at=updated_at,
        source_path=fpath,
    )


def _strip_codex_injected_text(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    if stripped.startswith("# AGENTS.md instructions for "):
        return ""
    cleaned = _CODEX_INJECTED_BLOCK_RE.sub("", stripped).strip()
    if not cleaned:
        return ""
    if _CODEX_INJECTED_OPEN_ONLY_RE.match(cleaned):
        return ""
    return cleaned


def _extract_codex_text_blocks(
    content: Any, allowed_types: tuple[str | None, ...]
) -> list[str]:
    if isinstance(content, str):
        return [content] if content.strip() else []
    if not isinstance(content, list):
        return []
    out: list[str] = []
    for blk in content:
        if isinstance(blk, str):
            if blk.strip():
                out.append(blk)
            continue
        if not isinstance(blk, dict):
            continue
        btype = blk.get("type")
        if btype not in allowed_types:
            continue
        txt = blk.get("text")
        if isinstance(txt, str) and txt.strip():
            out.append(txt)
    return out


def _extract_codex_reasoning_text(payload: dict[str, Any]) -> str:
    chunks: list[str] = []
    for field in ("summary", "content"):
        raw = payload.get(field)
        if isinstance(raw, str) and raw.strip():
            chunks.append(raw.strip())
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, str) and item.strip():
                    chunks.append(item.strip())
                elif isinstance(item, dict):
                    txt = item.get("text")
                    if isinstance(txt, str) and txt.strip():
                        chunks.append(txt.strip())
        if chunks:
            break
    return "\n".join(chunks)


def _extract_codex_tool_output(raw_out: Any) -> str:
    if raw_out is None:
        return ""
    if isinstance(raw_out, str):
        return raw_out
    if isinstance(raw_out, list):
        chunks: list[str] = []
        for item in raw_out:
            if isinstance(item, str):
                chunks.append(item)
            elif isinstance(item, dict):
                txt = item.get("text")
                if isinstance(txt, str):
                    chunks.append(txt)
                else:
                    try:
                        chunks.append(json.dumps(item, ensure_ascii=False))
                    except (TypeError, ValueError):
                        chunks.append(str(item))
        return "\n".join(chunks)
    if isinstance(raw_out, dict):
        try:
            return json.dumps(raw_out, ensure_ascii=False)
        except (TypeError, ValueError):
            return str(raw_out)
    return str(raw_out)


def _lookup_codex_session_title(home: Path, session_id: str) -> str:
    index_file = home / ".codex" / "session_index.jsonl"
    if not index_file.is_file():
        return ""
    matched_title = ""
    try:
        with index_file.open("r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or session_id not in line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                if str(obj.get("id") or "").strip() != session_id:
                    continue
                tname = str(obj.get("thread_name") or "").strip()
                if tname and not tname.startswith("<"):
                    cleaned = _clean_session_title(tname)
                    if cleaned:
                        matched_title = cleaned
    except OSError:
        return ""
    return matched_title


def _find_codex_transcript_files(home: Path, session_id: str) -> list[Path]:
    sessions_root = home / ".codex" / "sessions"
    if not sessions_root.is_dir():
        return []

    pattern = f"*{glob.escape(session_id)}*.jsonl"
    candidates: list[tuple[int, float, Path]] = []
    try:
        for fpath in sessions_root.rglob(pattern):
            try:
                if not fpath.is_file():
                    continue
                st = fpath.stat()
                if st.st_size <= 0:
                    continue
                is_rollout = 1 if fpath.name.startswith("rollout-") else 0
                candidates.append((is_rollout, st.st_mtime, fpath))
            except OSError:
                continue
    except OSError:
        return []

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in candidates]


def _parse_codex_rollout_file(
    fpath: Path,
    agent_id: str,
    session_id: str,
    *,
    fallback_cwd: str | None = None,
    home: Path,
) -> LocalTranscriptResult | None:
    response_messages: list[dict[str, Any]] = []
    resp_parts: list[dict[str, Any]] = []
    resp_assistant_ts = ""
    tool_parts_by_id: dict[str, dict[str, Any]] = {}

    event_messages: list[dict[str, Any]] = []
    ev_parts: list[dict[str, Any]] = []
    ev_assistant_ts = ""

    session_cwd = ""
    last_timestamp = ""

    def _flush_track(
        target: list[dict[str, Any]],
        parts: list[dict[str, Any]],
        ts_val: str,
    ) -> None:
        if not parts:
            return
        text_blocks = [
            str(p.get("text") or "")
            for p in parts
            if p.get("type") == "text" and p.get("text")
        ]
        content = "\n\n".join(text_blocks)
        if content.strip() or parts:
            row: dict[str, Any] = {
                "role": "assistant",
                "content": content,
                "parts": list(parts),
                "model": f"acp/{agent_id}",
            }
            if ts_val:
                row["timestamp"] = ts_val
            target.append(row)
        parts.clear()

    try:
        with fpath.open("r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue

                ltype = obj.get("type")
                payload = (
                    obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
                )
                ptype = payload.get("type")

                ts = obj.get("timestamp")
                ts_str = ts.strip() if isinstance(ts, str) and ts.strip() else ""
                if ts_str and not (
                    ltype == "event_msg" and ptype == "thread_settings_applied"
                ):
                    last_timestamp = ts_str

                if ltype == "session_meta":
                    meta_id = str(
                        payload.get("id") or payload.get("session_id") or ""
                    ).strip()
                    if meta_id and meta_id != session_id:
                        return None
                    raw_cwd = payload.get("cwd")
                    if not session_cwd and isinstance(raw_cwd, str) and raw_cwd.strip():
                        session_cwd = raw_cwd.strip()
                    continue

                if ltype == "response_item":
                    if ptype == "message":
                        role = payload.get("role")
                        if role == "user":
                            raw_texts = _extract_codex_text_blocks(
                                payload.get("content"), ("input_text", "text", None)
                            )
                            cleaned_texts = [
                                cleaned
                                for raw_t in raw_texts
                                if (cleaned := _strip_codex_injected_text(raw_t))
                            ]
                            if cleaned_texts:
                                _flush_track(
                                    response_messages, resp_parts, resp_assistant_ts
                                )
                                resp_assistant_ts = ""
                                row: dict[str, Any] = {
                                    "role": "user",
                                    "content": "\n\n".join(cleaned_texts),
                                }
                                if ts_str:
                                    row["timestamp"] = ts_str
                                response_messages.append(row)
                        elif role == "assistant":
                            out_texts = _extract_codex_text_blocks(
                                payload.get("content"), ("output_text", "text", None)
                            )
                            if out_texts:
                                if ts_str:
                                    resp_assistant_ts = ts_str
                                _append_merged_part(
                                    resp_parts, "text", "\n\n".join(out_texts)
                                )
                    elif ptype == "reasoning":
                        summary_text = _extract_codex_reasoning_text(payload)
                        if summary_text:
                            if ts_str:
                                resp_assistant_ts = ts_str
                            _append_merged_part(resp_parts, "reasoning", summary_text)
                    elif ptype in (
                        "function_call",
                        "custom_tool_call",
                        "local_shell_call",
                    ):
                        if ts_str:
                            resp_assistant_ts = ts_str
                        call_id = str(
                            payload.get("call_id") or payload.get("id") or ""
                        ).strip()
                        if ptype == "function_call":
                            tool_name = str(payload.get("name") or "tool").strip()
                            raw_args = payload.get("arguments")
                        elif ptype == "custom_tool_call":
                            tool_name = str(payload.get("name") or "tool").strip()
                            raw_args = (
                                payload.get("input")
                                if payload.get("input") is not None
                                else payload.get("arguments")
                            )
                        else:
                            tool_name = str(
                                payload.get("name") or "local_shell"
                            ).strip()
                            raw_args = (
                                payload.get("action")
                                if payload.get("action") is not None
                                else payload.get("arguments")
                            )
                        args_str = _serialize_tool_args(raw_args)
                        if call_id and call_id in tool_parts_by_id:
                            existing_part = tool_parts_by_id[call_id]
                            if tool_name:
                                existing_part["toolName"] = tool_name
                            if args_str:
                                existing_part["args"] = args_str
                        else:
                            tid = call_id or f"tool-{len(tool_parts_by_id) + 1}"
                            part: dict[str, Any] = {
                                "type": "tool",
                                "toolCallId": tid,
                                "toolName": tool_name,
                                "args": args_str,
                                "state": "completed",
                            }
                            resp_parts.append(part)
                            tool_parts_by_id[tid] = part
                    elif ptype in ("function_call_output", "custom_tool_call_output"):
                        call_id = str(
                            payload.get("call_id") or payload.get("id") or ""
                        ).strip()
                        out_text = _cap_tool_output(
                            _extract_codex_tool_output(payload.get("output"))
                        )
                        if call_id and call_id in tool_parts_by_id:
                            part = tool_parts_by_id[call_id]
                            part["output"] = out_text
                            part["state"] = "output-available"
                            if payload.get("is_error") is True or str(
                                payload.get("status") or ""
                            ).lower() in ("failed", "error"):
                                part["outcome"] = "failed"
                    continue

                if ltype == "event_msg":
                    if ptype == "user_message":
                        raw = (
                            payload.get("message")
                            if isinstance(payload.get("message"), str)
                            else payload.get("text")
                        )
                        if isinstance(raw, str):
                            cleaned = _strip_codex_injected_text(raw)
                            if cleaned:
                                _flush_track(event_messages, ev_parts, ev_assistant_ts)
                                ev_assistant_ts = ""
                                row = {"role": "user", "content": cleaned}
                                if ts_str:
                                    row["timestamp"] = ts_str
                                event_messages.append(row)
                    elif ptype == "agent_message":
                        raw = (
                            payload.get("message")
                            if isinstance(payload.get("message"), str)
                            else payload.get("text")
                        )
                        if isinstance(raw, str) and raw.strip():
                            if ts_str:
                                ev_assistant_ts = ts_str
                            _append_merged_part(ev_parts, "text", raw)
                    elif ptype == "agent_reasoning":
                        raw = payload.get("text")
                        if isinstance(raw, str) and raw.strip():
                            if ts_str:
                                ev_assistant_ts = ts_str
                            _append_merged_part(ev_parts, "reasoning", raw.strip())
                    elif ptype == "item_completed":
                        item = payload.get("item")
                        if not isinstance(item, dict):
                            continue
                        itype = item.get("type")
                        if itype == "UserMessage":
                            raw_texts = _extract_codex_text_blocks(
                                item.get("content"), ("input_text", "text", None)
                            )
                            cleaned_texts = [
                                cleaned
                                for raw_t in raw_texts
                                if (cleaned := _strip_codex_injected_text(raw_t))
                            ]
                            if cleaned_texts:
                                _flush_track(event_messages, ev_parts, ev_assistant_ts)
                                ev_assistant_ts = ""
                                row = {
                                    "role": "user",
                                    "content": "\n\n".join(cleaned_texts),
                                }
                                if ts_str:
                                    row["timestamp"] = ts_str
                                event_messages.append(row)
                        elif itype == "AgentMessage":
                            out_texts = _extract_codex_text_blocks(
                                item.get("content"), ("output_text", "text", None)
                            )
                            if out_texts:
                                if ts_str:
                                    ev_assistant_ts = ts_str
                                _append_merged_part(
                                    ev_parts, "text", "\n\n".join(out_texts)
                                )
                        elif itype == "Reasoning":
                            summary_text = _extract_codex_reasoning_text(item)
                            if summary_text:
                                if ts_str:
                                    ev_assistant_ts = ts_str
                                _append_merged_part(ev_parts, "reasoning", summary_text)
    except OSError:
        return None

    _flush_track(response_messages, resp_parts, resp_assistant_ts)
    _flush_track(event_messages, ev_parts, ev_assistant_ts)

    messages = response_messages if response_messages else event_messages
    if not messages:
        return None

    title = _lookup_codex_session_title(home, session_id) or _first_user_title(messages)
    updated_at = last_timestamp or _mtime_iso(fpath)
    return LocalTranscriptResult(
        messages=messages,
        title=title,
        cwd=session_cwd or fallback_cwd or "",
        updated_at=updated_at,
        source_path=fpath,
    )


def _load_codex_transcript(
    agent_id: str,
    session_id: str,
    *,
    cwd: str | None = None,
    home: Path,
) -> LocalTranscriptResult | None:
    for candidate in _find_codex_transcript_files(home, session_id):
        parsed = _parse_codex_rollout_file(
            candidate,
            agent_id,
            session_id,
            fallback_cwd=cwd,
            home=home,
        )
        if parsed is not None:
            return parsed
    return None


def _clean_antigravity_user_text(raw: Any) -> str:
    if isinstance(raw, list):
        parts: list[str] = []
        for item in raw:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                txt = item["text"].strip()
                if txt:
                    parts.append(txt)
        text = "\n\n".join(parts)
    elif isinstance(raw, str):
        text = raw
    else:
        return ""
    if not text.strip():
        return ""
    match = _ANTIGRAVITY_USER_REQUEST_RE.search(text)
    if match:
        return match.group(1).strip()
    return _ANTIGRAVITY_METADATA_BLOCK_RE.sub("", text).strip()


def _normalize_antigravity_tool_args(raw: Any) -> str:
    if isinstance(raw, dict):
        unwrapped: dict[str, Any] = {}
        for key, value in raw.items():
            if isinstance(value, str):
                stripped = value.strip()
                if stripped and (
                    (stripped.startswith('"') and stripped.endswith('"'))
                    or stripped in ("true", "false", "null")
                    or (
                        stripped.startswith(("{", "["))
                        and stripped.endswith(("}", "]"))
                    )
                ):
                    try:
                        unwrapped[key] = json.loads(stripped)
                        continue
                    except Exception:
                        pass
            unwrapped[key] = value
        return _serialize_tool_args(unwrapped)
    return _serialize_tool_args(raw)


def _lookup_antigravity_history_meta(root: Path, session_id: str) -> tuple[str, str]:
    """Return ``(title, cwd)`` from ``<root>/history.jsonl`` for *session_id*."""
    history_file = root / "history.jsonl"
    if not history_file.is_file():
        return "", ""
    title = ""
    cwd = ""
    try:
        with history_file.open("r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or session_id not in line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue
                sid = str(
                    obj.get("conversationId")
                    or obj.get("conversation_id")
                    or obj.get("sessionId")
                    or obj.get("session_id")
                    or obj.get("id")
                    or ""
                ).strip()
                if sid != session_id:
                    continue
                raw_title = obj.get("title") or obj.get("display") or obj.get("prompt")
                cleaned = _clean_session_title(_clean_antigravity_user_text(raw_title))
                if cleaned and (not title or isinstance(obj.get("title"), str)):
                    title = cleaned
                ws = str(
                    obj.get("workspace") or obj.get("cwd") or obj.get("project") or ""
                ).strip()
                if ws:
                    cwd = ws
    except OSError:
        return "", ""
    return title, cwd


def _find_antigravity_transcript_file(
    home: Path, session_id: str
) -> tuple[Path, Path] | None:
    """Return ``(root_dir, transcript_path)`` preferring ``transcript_full.jsonl``."""
    roots = (
        home / ".gemini" / "antigravity-cli",
        home / ".gemini" / "antigravity",
    )
    for root in roots:
        logs_dir = root / "brain" / session_id / ".system_generated" / "logs"
        for fname in ("transcript_full.jsonl", "transcript.jsonl"):
            candidate = logs_dir / fname
            try:
                if candidate.is_file() and candidate.stat().st_size > 0:
                    return root, candidate
            except OSError:
                continue
    return None


def _load_antigravity_transcript(
    agent_id: str,
    session_id: str,
    *,
    cwd: str | None = None,
    home: Path,
) -> LocalTranscriptResult | None:
    found = _find_antigravity_transcript_file(home, session_id)
    if found is None:
        return None
    root_dir, fpath = found

    messages: list[dict[str, Any]] = []
    assistant_parts: list[dict[str, Any]] = []
    assistant_ts = ""
    tool_parts_by_id: dict[str, dict[str, Any]] = {}
    pending_tool_parts: deque[dict[str, Any]] = deque()
    tool_seq = 0

    meta_title = ""
    session_cwd = ""
    last_timestamp = ""

    def _flush_assistant() -> None:
        nonlocal assistant_parts, assistant_ts
        pending_tool_parts.clear()
        if not assistant_parts:
            assistant_ts = ""
            return
        text_blocks = [
            str(p.get("text") or "")
            for p in assistant_parts
            if p.get("type") == "text" and p.get("text")
        ]
        content = "\n\n".join(text_blocks)
        if content.strip() or assistant_parts:
            row: dict[str, Any] = {
                "role": "assistant",
                "content": content,
                "parts": list(assistant_parts),
                "model": f"acp/{agent_id}",
            }
            if assistant_ts:
                row["timestamp"] = assistant_ts
            messages.append(row)
        assistant_parts = []
        assistant_ts = ""

    try:
        with fpath.open("r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if not isinstance(obj, dict):
                    continue

                if not session_cwd:
                    for key in ("workspace", "cwd"):
                        val = obj.get(key)
                        if isinstance(val, str) and val.strip():
                            session_cwd = val.strip()
                            break

                ts_str = ""
                for key in ("created_at", "timestamp", "updated_at"):
                    val = obj.get(key)
                    if isinstance(val, str) and val.strip():
                        ts_str = val.strip()
                        last_timestamp = ts_str
                        break

                ltype = str(obj.get("type") or "").upper()
                role = str(obj.get("role") or "").lower()

                if ltype in ("SESSION_META", "METADATA", "SUMMARY"):
                    raw_t = obj.get("title") or obj.get("summary")
                    if isinstance(raw_t, str) and raw_t.strip():
                        meta_title = _clean_session_title(raw_t)
                    continue

                if ltype == "USER_INPUT" or role == "user":
                    cleaned = _clean_antigravity_user_text(
                        obj.get("content")
                        if obj.get("content") is not None
                        else obj.get("text")
                    )
                    if cleaned:
                        _flush_assistant()
                        row: dict[str, Any] = {"role": "user", "content": cleaned}
                        if ts_str:
                            row["timestamp"] = ts_str
                        messages.append(row)
                    continue

                if ltype == "PLANNER_RESPONSE" or role == "assistant":
                    if ts_str:
                        assistant_ts = ts_str
                    thinking = obj.get("thinking")
                    if isinstance(thinking, str) and thinking.strip():
                        _append_merged_part(
                            assistant_parts, "reasoning", thinking.strip()
                        )
                    raw_calls = obj.get("tool_calls")
                    if isinstance(raw_calls, list):
                        for call in raw_calls:
                            if not isinstance(call, dict):
                                continue
                            tool_seq += 1
                            call_id = str(
                                call.get("id")
                                or call.get("call_id")
                                or f"ag-tool-{tool_seq}"
                            ).strip()
                            tool_name = str(
                                call.get("name") or call.get("tool_name") or "tool"
                            ).strip()
                            raw_args = (
                                call.get("args")
                                if call.get("args") is not None
                                else call.get("arguments")
                            )
                            args_str = _normalize_antigravity_tool_args(raw_args)
                            part: dict[str, Any] = {
                                "type": "tool",
                                "toolCallId": call_id,
                                "toolName": tool_name,
                                "args": args_str,
                                "state": "completed",
                            }
                            assistant_parts.append(part)
                            tool_parts_by_id[call_id] = part
                            pending_tool_parts.append(part)
                    raw_text = (
                        obj.get("content")
                        if isinstance(obj.get("content"), str)
                        else (
                            obj.get("response")
                            if isinstance(obj.get("response"), str)
                            else obj.get("text")
                        )
                    )
                    if isinstance(raw_text, str) and raw_text.strip():
                        _append_merged_part(assistant_parts, "text", raw_text.strip())
                    continue

                if ltype == "GENERIC" or ltype == "TOOL_RESULT":
                    raw_out = obj.get("content")
                    if raw_out is None:
                        raw_out = obj.get("output")
                    out_text = (
                        _ANTIGRAVITY_GENERIC_HEADER_RE.sub("", raw_out).strip()
                        if isinstance(raw_out, str)
                        else _serialize_tool_args(raw_out)
                    )
                    out_text = _cap_tool_output(out_text)
                    call_id = str(
                        obj.get("call_id") or obj.get("tool_call_id") or ""
                    ).strip()
                    target_part: dict[str, Any] | None = None
                    if call_id and call_id in tool_parts_by_id:
                        target_part = tool_parts_by_id[call_id]
                    elif pending_tool_parts:
                        target_part = pending_tool_parts.popleft()
                    if target_part is not None:
                        target_part["output"] = out_text
                        target_part["state"] = "output-available"
                        exit_code = obj.get("exit_code")
                        status_upper = str(obj.get("status") or "").upper()
                        if (
                            (isinstance(exit_code, int) and exit_code != 0)
                            or status_upper in ("ERROR", "FAILED", "CANCELLED")
                            or obj.get("is_error") is True
                        ):
                            target_part["outcome"] = "failed"
                    continue

                if ltype in ("ASSISTANT_MESSAGE", "AGENT_RESPONSE", "FINAL_RESPONSE"):
                    raw_text = (
                        obj.get("content") or obj.get("response") or obj.get("text")
                    )
                    if isinstance(raw_text, str) and raw_text.strip():
                        if ts_str:
                            assistant_ts = ts_str
                        _append_merged_part(assistant_parts, "text", raw_text.strip())
    except OSError:
        return None

    _flush_assistant()
    if not messages:
        return None

    hist_title, hist_cwd = _lookup_antigravity_history_meta(root_dir, session_id)
    title = hist_title or meta_title or _first_user_title(messages)
    updated_at = last_timestamp or _mtime_iso(fpath)
    return LocalTranscriptResult(
        messages=messages,
        title=title,
        cwd=session_cwd or hist_cwd or cwd or "",
        updated_at=updated_at,
        source_path=fpath,
    )


def load_local_agent_transcript(
    agent_id: str,
    session_id: str,
    *,
    cwd: str | None = None,
    home: Path | None = None,
) -> LocalTranscriptResult | None:
    """Directly read a local Claude Code, Codex, or Antigravity JSONL transcript.

    Returns ``None`` when ``agent_id`` is unsupported, no matching transcript
    file exists on disk, or no displayable messages can be parsed (signaling
    the caller to fall back to standard ACP ``session/load`` replay).
    """
    clean_agent = str(agent_id or "").strip()
    clean_session = str(session_id or "").strip()
    if not clean_agent or not _is_safe_session_id(clean_session):
        return None

    base_home = home or Path.home()
    aid = clean_agent.lower()
    if aid in CLAUDE_AGENT_IDS:
        return _load_claude_transcript(
            clean_agent, clean_session, cwd=cwd, home=base_home
        )
    if aid == "codex":
        return _load_codex_transcript(
            clean_agent, clean_session, cwd=cwd, home=base_home
        )
    if aid in ANTIGRAVITY_AGENT_IDS:
        return _load_antigravity_transcript(
            clean_agent, clean_session, cwd=cwd, home=base_home
        )
    return None
