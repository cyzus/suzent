import json
import os
from pathlib import Path

import pytest

from suzent.acp import dialects


@pytest.fixture(autouse=True)
def _reset_discovery_cache():
    dialects.clear_discovery_cache()
    yield
    dialects.clear_discovery_cache()


def _write_claude_session(
    root: Path,
    slug: str,
    session_id: str,
    *,
    cwd: str,
    title: str,
    mtime: float | None = None,
) -> Path:
    proj_dir = root / ".claude" / "projects" / slug
    proj_dir.mkdir(parents=True, exist_ok=True)
    fpath = proj_dir / f"{session_id}.jsonl"
    fpath.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "user",
                        "cwd": cwd,
                        "timestamp": "2026-12-01T10:00:00Z",
                        "message": {"role": "user", "content": title},
                    }
                )
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    if mtime is not None:
        os.utime(fpath, (mtime, mtime))
    return fpath


def _write_codex_session(
    root: Path,
    filename: str,
    session_id: str,
    *,
    cwd: str,
    title: str,
    ts: str,
    mtime: float | None = None,
    extra_lines: list[dict] | None = None,
) -> Path:
    sessions_dir = root / ".codex" / "sessions" / "2026" / "12" / "01"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    fpath = sessions_dir / filename
    lines = [
        {
            "timestamp": ts,
            "type": "session_meta",
            "payload": {"id": session_id, "cwd": cwd, "thread_source": "user"},
        },
        {
            "timestamp": ts,
            "type": "response_item",
            "payload": {
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": title}],
            },
        },
    ]
    if extra_lines:
        lines.extend(extra_lines)
    fpath.write_text(
        "\n".join(json.dumps(obj) for obj in lines) + "\n",
        encoding="utf-8",
    )
    if mtime is not None:
        os.utime(fpath, (mtime, mtime))
    return fpath


def test_claude_discovery_cache_hits_and_invalidates(tmp_path: Path, monkeypatch):
    fpath = _write_claude_session(
        tmp_path,
        "d--workspace-alpha",
        "claude-1",
        cwd="D:\\workspace\\alpha",
        title="Refactor auth flow",
        mtime=1700000100,
    )
    _write_claude_session(
        tmp_path,
        "d--workspace-beta",
        "claude-2",
        cwd="D:\\workspace\\beta",
        title="Tune SQL queries",
        mtime=1700000050,
    )

    parse_calls: list[Path] = []
    orig_parse = dialects._parse_claude_session_file

    def spy_parse(path: Path):
        parse_calls.append(path)
        return orig_parse(path)

    monkeypatch.setattr(dialects, "_parse_claude_session_file", spy_parse)

    # First discovery scans both files
    first = dialects.discover_local_agent_sessions("claude-code", None, home=tmp_path)
    assert [s["session_id"] for s in first] == ["claude-1", "claude-2"]
    assert len(parse_calls) == 2

    # Subsequent calls with different filters hit cache with zero extra parses
    by_query = dialects.discover_local_agent_sessions(
        "claude-code", None, query="sql", home=tmp_path
    )
    assert [s["session_id"] for s in by_query] == ["claude-2"]

    by_cwd = dialects.discover_local_agent_sessions(
        "claude-code", "D:\\workspace\\alpha", home=tmp_path
    )
    assert [s["session_id"] for s in by_cwd] == ["claude-1"]

    excluded = dialects.discover_local_agent_sessions(
        "claude-code", None, exclude_ids={"claude-1"}, home=tmp_path
    )
    assert [s["session_id"] for s in excluded] == ["claude-2"]
    assert len(parse_calls) == 2

    # Updating the file changes (st_size, st_mtime_ns) and invalidates only that entry
    _write_claude_session(
        tmp_path,
        "d--workspace-alpha",
        "claude-1",
        cwd="D:\\workspace\\alpha",
        title="Updated auth flow title v2",
        mtime=1700000200,
    )
    updated = dialects.discover_local_agent_sessions("claude-code", None, home=tmp_path)
    assert updated[0]["title"] == "Updated auth flow title v2"
    assert len(parse_calls) == 3
    assert parse_calls[-1] == fpath

    # Explicit cache clear forces fresh parse
    dialects.clear_discovery_cache()
    dialects.discover_local_agent_sessions("claude-code", None, home=tmp_path)
    assert len(parse_calls) == 5


def test_codex_discovery_cache_preserves_cross_cwd_queries_and_titles_cache(
    tmp_path: Path, monkeypatch
):
    _write_codex_session(
        tmp_path,
        "rollout-a.jsonl",
        "codex-a",
        cwd="D:\\workspace\\repo-a",
        title="Work in repo A",
        ts="2026-12-01T10:00:00Z",
        mtime=1700000100,
    )
    _write_codex_session(
        tmp_path,
        "rollout-b.jsonl",
        "codex-b",
        cwd="D:\\workspace\\repo-b",
        title="Work in repo B",
        ts="2026-12-01T10:05:00Z",
        mtime=1700000200,
    )

    parse_calls: list[Path] = []
    orig_parse = dialects._parse_codex_session_file

    def spy_parse(path: Path, size: int):
        parse_calls.append(path)
        return orig_parse(path, size)

    monkeypatch.setattr(dialects, "_parse_codex_session_file", spy_parse)

    # First call filters to repo-a; repo-b is parsed & cached without corrupting is_subagent
    repo_a = dialects.discover_local_agent_sessions(
        "codex", "D:\\workspace\\repo-a", home=tmp_path
    )
    assert [s["session_id"] for s in repo_a] == ["codex-a"]
    assert len(parse_calls) == 2

    # Second call filters to repo-b: 100% cache hit and still finds codex-b!
    repo_b = dialects.discover_local_agent_sessions(
        "codex", "D:\\workspace\\repo-b", home=tmp_path
    )
    assert [s["session_id"] for s in repo_b] == ["codex-b"]
    assert len(parse_calls) == 2

    # Adding session_index.jsonl updates title without re-parsing rollout files
    index_file = tmp_path / ".codex" / "session_index.jsonl"
    index_file.write_text(
        json.dumps({"id": "codex-a", "thread_name": "Indexed Repo A Title"}) + "\n",
        encoding="utf-8",
    )
    os.utime(index_file, (1700000300, 1700000300))

    res_indexed = dialects.discover_local_agent_sessions(
        "codex", "D:\\workspace\\repo-a", home=tmp_path
    )
    assert res_indexed[0]["title"] == "Indexed Repo A Title"
    assert len(parse_calls) == 2

    # Updating session_index.jsonl invalidates the titles cache
    index_file.write_text(
        json.dumps({"id": "codex-a", "thread_name": "Indexed Repo A Title v2"}) + "\n",
        encoding="utf-8",
    )
    os.utime(index_file, (1700000400, 1700000400))

    res_indexed_v2 = dialects.discover_local_agent_sessions(
        "codex", "D:\\workspace\\repo-a", home=tmp_path
    )
    assert res_indexed_v2[0]["title"] == "Indexed Repo A Title v2"
    assert len(parse_calls) == 2


def test_codex_early_termination_respects_cap_and_filters(tmp_path: Path, monkeypatch):
    cwd = "D:\\workspace\\suzent"
    total_files = 40
    base_mtime = 1700000000
    for idx in range(total_files):
        # idx=39 is newest, idx=0 is oldest
        ts = f"2026-12-01T00:{idx // 60:02d}:{idx % 60:02d}Z"
        title = "needle-oldest-session" if idx == 0 else f"regular task {idx}"
        _write_codex_session(
            tmp_path,
            f"rollout-{idx:03d}.jsonl",
            f"sess-{idx:03d}",
            cwd=cwd,
            title=title,
            ts=ts,
            mtime=base_mtime + idx * 10,
        )

    parse_calls: list[Path] = []
    orig_parse = dialects._parse_codex_session_file

    def spy_parse(path: Path, size: int):
        parse_calls.append(path)
        return orig_parse(path, size)

    monkeypatch.setattr(dialects, "_parse_codex_session_file", spy_parse)

    # limit=3 -> scan_cap = max(3*2, 3+10) = 13 files parsed out of 40
    top3 = dialects.discover_local_agent_sessions("codex", cwd, limit=3, home=tmp_path)
    assert [s["session_id"] for s in top3] == ["sess-039", "sess-038", "sess-037"]
    assert len(parse_calls) == 13

    # With a query matching only the oldest file (sess-000), early termination must NOT
    # stop before filtering — it scans past the first 13 and finds sess-000.
    found_oldest = dialects.discover_local_agent_sessions(
        "codex", cwd, query="needle-oldest-session", limit=3, home=tmp_path
    )
    assert [s["session_id"] for s in found_oldest] == ["sess-000"]


def test_bounded_metadata_cache_evicts_lru_entries():
    cache = dialects._BoundedMetadataCache(maxsize=3)
    cache.set(("a", 1, 1), {"id": "a"})
    cache.set(("b", 1, 1), {"id": "b"})
    cache.set(("c", 1, 1), {"id": "c"})
    # Touch 'a' so 'b' becomes least recently used
    assert cache.get(("a", 1, 1)) == {"id": "a"}
    cache.set(("d", 1, 1), {"id": "d"})

    assert len(cache) == 3
    assert cache.get(("b", 1, 1)) is None
    assert cache.get(("a", 1, 1)) == {"id": "a"}
    assert cache.get(("c", 1, 1)) == {"id": "c"}
    assert cache.get(("d", 1, 1)) == {"id": "d"}

    cache.clear()
    assert len(cache) == 0


def _write_antigravity_session(
    root: Path,
    surface: str,
    session_id: str,
    *,
    prompt: str,
    ts: str,
    mtime: float | None = None,
    filename: str = "transcript.jsonl",
) -> Path:
    logs_dir = (
        root / ".gemini" / surface / "brain" / session_id / ".system_generated" / "logs"
    )
    logs_dir.mkdir(parents=True, exist_ok=True)
    fpath = logs_dir / filename
    rows = [
        {
            "step_index": 0,
            "source": "USER_EXPLICIT",
            "type": "USER_INPUT",
            "status": "DONE",
            "created_at": ts,
            "content": (
                f"<USER_REQUEST>\n{prompt}\n</USER_REQUEST>\n"
                "<ADDITIONAL_METADATA>\nlocal time\n</ADDITIONAL_METADATA>"
            ),
        },
        {
            "step_index": 1,
            "source": "MODEL",
            "type": "PLANNER_RESPONSE",
            "status": "DONE",
            "created_at": ts,
            "thinking": "Checking files.",
            "content": "Done.",
        },
    ]
    fpath.write_text(
        "\n".join(json.dumps(obj, ensure_ascii=False) for obj in rows) + "\n",
        encoding="utf-8",
    )
    if mtime is not None:
        os.utime(fpath, (mtime, mtime))
    return fpath


def test_antigravity_discovery_cli_app_history_and_cache(tmp_path: Path, monkeypatch):
    cli_path = _write_antigravity_session(
        tmp_path,
        "antigravity-cli",
        "ag-cli-1",
        prompt="Support Antigravity in Suzent",
        ts="2026-12-21T10:00:00Z",
        mtime=1700000200,
    )
    _write_antigravity_session(
        tmp_path,
        "antigravity",
        "ag-app-1",
        prompt="Debug desktop tray icon",
        ts="2026-12-21T09:00:00Z",
        mtime=1700000100,
    )
    history_file = tmp_path / ".gemini" / "antigravity-cli" / "history.jsonl"
    history_file.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "conversationId": "ag-cli-1",
                        "workspace": "D:\\workspace\\suzent",
                        "display": "Support Antigravity in Suzent",
                        "timestamp": "2026-12-21T10:00:00Z",
                    }
                ),
                json.dumps(
                    {
                        "conversationId": "ag-hist-only",
                        "workspace": "D:\\workspace\\other",
                        "display": "History only session",
                        "timestamp": "2026-12-21T08:00:00Z",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    parse_calls: list[Path] = []
    orig_parse = dialects._parse_antigravity_session_file

    def spy_parse(path: Path, size: int):
        parse_calls.append(path)
        return orig_parse(path, size)

    monkeypatch.setattr(dialects, "_parse_antigravity_session_file", spy_parse)

    # Discovers sessions from CLI brain, App brain, and history-only entries
    all_found = dialects.discover_local_agent_sessions(
        "antigravity", None, home=tmp_path
    )
    assert [s["session_id"] for s in all_found] == [
        "ag-cli-1",
        "ag-app-1",
        "ag-hist-only",
    ]
    assert all(s["agent_id"] == "antigravity" for s in all_found)
    assert all_found[0]["cwd"] == "D:\\workspace\\suzent"
    assert all_found[0]["title"] == "Support Antigravity in Suzent"
    assert all_found[1]["title"] == "Debug desktop tray icon"
    assert len(parse_calls) == 2

    # Subsequent filtered calls hit cache with zero extra parses
    by_cwd = dialects.discover_local_agent_sessions(
        "antigravity", "D:\\workspace\\suzent", home=tmp_path
    )
    assert [s["session_id"] for s in by_cwd] == ["ag-cli-1", "ag-app-1"]

    by_query = dialects.discover_local_agent_sessions(
        "agy", None, query="tray", home=tmp_path
    )
    assert [s["session_id"] for s in by_query] == ["ag-app-1"]

    excluded = dialects.discover_local_agent_sessions(
        "antigravity", None, exclude_ids={"ag-cli-1", "ag-hist-only"}, home=tmp_path
    )
    assert [s["session_id"] for s in excluded] == ["ag-app-1"]
    assert len(parse_calls) == 2

    # Modifying the transcript invalidates only that file
    _write_antigravity_session(
        tmp_path,
        "antigravity-cli",
        "ag-cli-1",
        prompt="Updated Antigravity prompt",
        ts="2026-12-21T11:00:00Z",
        mtime=1700000300,
    )
    dialects.discover_local_agent_sessions("antigravity", None, home=tmp_path)
    assert len(parse_calls) == 3
    assert parse_calls[-1] == cli_path
