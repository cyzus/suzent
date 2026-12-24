"""Tests for the ATIF trajectory export."""

import json
import os
from pathlib import Path

import pytest

from suzent.core.atif import build_trajectory, read_run_chats, write_trajectory
from suzent.database.chat_log import ChatEventLog


def _response(parts: list[dict], **usage: int) -> dict:
    return {
        "kind": "response",
        "parts": parts,
        "usage": usage or None,
        "model_name": "m",
        "timestamp": "2026-12-24T10:00:00Z",
    }


def _request(*parts: dict) -> dict:
    return {"kind": "request", "parts": list(parts)}


def _prompt(text: str) -> dict:
    return _request({"part_kind": "user-prompt", "content": text})


def _call(call_id: str, name: str, args: object) -> dict:
    return {
        "part_kind": "tool-call",
        "tool_name": name,
        "args": args,
        "tool_call_id": call_id,
    }


def _result(call_id: str, content: object, kind: str = "tool-return") -> dict:
    return {"part_kind": kind, "content": content, "tool_call_id": call_id}


def _chat(*history: dict, **config: str) -> dict:
    return {"config": config, "state": {"history": list(history)}}


def _build(chats: dict[str, dict]) -> dict:
    return build_trajectory(chats, "main", "Fix it", "1.0", "openai/m")


def test_results_are_linked_to_their_calls_and_usage_is_summed() -> None:
    trace = _build(
        {
            "main": _chat(
                _prompt("Fix it"),
                _response(
                    [
                        {"part_kind": "thinking", "content": "Look first"},
                        {"part_kind": "text", "content": "Checking."},
                        _call("c1", "run_command", '{"content": "ls"}'),
                        _call("c2", "read_file", "not json"),
                    ],
                    input_tokens=100,
                    output_tokens=10,
                    cache_read_tokens=40,
                ),
                _request(
                    _result("c1", {"files": ["a.txt"]}),
                    _result("c2", "bad args", "retry-prompt"),
                ),
                _response(
                    [{"part_kind": "text", "content": "Done."}],
                    input_tokens=150,
                    output_tokens=5,
                    cache_read_tokens=100,
                ),
            )
        }
    )

    user, first, last = trace["steps"]
    assert [s["step_id"] for s in trace["steps"]] == [1, 2, 3]
    assert (user["source"], user["message"]) == ("user", "Fix it")
    assert first["reasoning_content"] == "Look first"
    assert first["message"] == "Checking."
    assert [c["arguments"] for c in first["tool_calls"]] == [
        {"content": "ls"},
        {"raw_arguments": "not json"},
    ]
    assert first["observation"]["results"] == [
        {"content": '{"files": ["a.txt"]}', "source_call_id": "c1"},
        {"content": "bad args", "source_call_id": "c2"},
    ]
    assert last["message"] == "Done."
    assert trace["final_metrics"] == {
        "total_steps": 3,
        "total_prompt_tokens": 250,
        "total_completion_tokens": 15,
        "total_cached_tokens": 140,
    }
    assert "extra" not in trace


def test_a_result_without_its_call_is_kept_and_reported() -> None:
    trace = _build({"main": _chat(_prompt("Fix it"), _request(_result("zz", "lost")))})

    assert trace["steps"][1]["source"] == "system"
    assert trace["steps"][1]["observation"]["results"] == [{"content": "lost"}]
    assert "zz" in trace["extra"]["warnings"][0]


def test_a_missing_log_still_gives_a_valid_trajectory() -> None:
    trace = _build({})

    assert trace["steps"] == [{"source": "user", "message": "Fix it", "step_id": 1}]
    assert "no conversation log" in trace["extra"]["warnings"][0]


def test_sub_agents_are_nested() -> None:
    trace = _build({"main": _chat(_prompt("Fix it")), "sub": _chat(_prompt("Look"))})

    assert [t["session_id"] for t in trace["subagent_trajectories"]] == ["sub"]


@pytest.fixture
def log(tmp_path: Path) -> ChatEventLog:
    """A log folder with a run, its sub-agents, and unrelated chats."""
    log = ChatEventLog(tmp_path / "chats")
    log.root.mkdir()
    for chat_id, parent in {
        "main": None,
        "child": "main",
        "grandchild": "child",
        "other": None,
        "old-child": "main",
    }.items():
        meta = {
            "title": chat_id,
            "config": {"parent_chat_id": parent} if parent else {},
            "messages": [],
            "state": {"history": [], "kind": None, "meta": {}, "raw": None},
        }
        event = {"v": 1, "seq": 1, "ts": "t", "type": "chat.created", "data": meta}
        path = log.path(chat_id)
        path.write_text(json.dumps(event) + "\n")
        written = 100 if chat_id == "old-child" else 1000
        os.utime(path, (written, written))
    return log


def test_only_this_runs_sub_agents_are_read(log: ChatEventLog) -> None:
    assert set(read_run_chats(log, "main", since=500)) == {
        "main",
        "child",
        "grandchild",
    }


def test_an_unknown_chat_reads_as_nothing(log: ChatEventLog) -> None:
    assert read_run_chats(log, "missing", since=0) == {}


def test_write_creates_the_folder_and_leaves_no_partial_file(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "trajectory.json"

    write_trajectory(path, {"steps": ["é"]})

    assert json.loads(path.read_text(encoding="utf-8")) == {"steps": ["é"]}
    assert [p.name for p in path.parent.iterdir()] == ["trajectory.json"]
