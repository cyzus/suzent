"""Zero-wakeup local JSONL transcript importer for Claude Code and Codex.

Reads on-disk session transcripts directly instead of spawning an ACP adapter
subprocess and running ``initialize`` + ``session/load`` replay just to view or
adopt a historical session in Suzent.
"""

from __future__ import annotations

import glob
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CLAUDE_AGENT_IDS = frozenset({"claude-code", "claude-code-api", "claude-acp"})
MAX_TOOL_OUTPUT_CHARS = 65_536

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


def load_local_agent_transcript(
    agent_id: str,
    session_id: str,
    *,
    cwd: str | None = None,
    home: Path | None = None,
) -> LocalTranscriptResult | None:
    """Directly read a local Claude Code or Codex JSONL session transcript.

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
    return None
