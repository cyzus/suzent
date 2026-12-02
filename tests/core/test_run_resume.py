"""Continuing chat runs across a backend restart."""

from __future__ import annotations

import json

import pytest
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

from suzent.core import run_resume


@pytest.fixture(autouse=True)
def runtime_dir(tmp_path, monkeypatch):
    import suzent.config

    monkeypatch.setattr(suzent.config, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(run_resume, "_exiting", False)
    monkeypatch.setattr(run_resume, "_restart_requested", False)
    return tmp_path


def _call(name: str, call_id: str) -> ToolCallPart:
    return ToolCallPart(tool_name=name, args={}, tool_call_id=call_id)


def _returns(history: list) -> dict[str, ToolReturnPart]:
    return {
        part.tool_call_id: part
        for message in history
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    }


def test_open_calls_get_results_and_restart_call_succeeds():
    history = [
        ModelRequest(parts=[UserPromptPart(content="fix yourself")]),
        ModelResponse(
            parts=[_call("restart_suzent", "restart"), _call("run_command", "cmd")]
        ),
    ]

    continuation = run_resume.prepare_continuation(
        history, restart_call_id="restart", restart_result="restarted"
    )

    assert continuation is not None
    returns = _returns(continuation.history)
    assert returns["restart"].content == "restarted"
    assert returns["restart"].outcome == "success"
    assert returns["cmd"].content == run_resume.INTERRUPTED_RESULT
    assert returns["cmd"].outcome == "failed"
    assert continuation.settled_tools == {
        "restart": ("completed", "restarted"),
        "cmd": ("error", run_resume.INTERRUPTED_RESULT),
    }
    assert isinstance(continuation.history[-1], ModelRequest)


def test_history_ending_in_a_request_continues_as_is():
    history = [ModelRequest(parts=[UserPromptPart(content="hello")])]

    continuation = run_resume.prepare_continuation(history)

    assert continuation is not None
    assert continuation.history == history
    assert continuation.settled_tools == {}


def test_finished_reply_has_nothing_to_continue():
    history = [
        ModelRequest(parts=[UserPromptPart(content="hello")]),
        ModelResponse(parts=[TextPart(content="hi")]),
    ]

    assert run_resume.prepare_continuation(history) is None
    assert run_resume.prepare_continuation([]) is None


def test_settle_display_tools_closes_open_cards():
    messages = [
        {"role": "user", "content": "go"},
        {
            "role": "assistant",
            "parts": [
                {"type": "text", "text": "restarting"},
                {
                    "type": "tool",
                    "toolCallId": "restart",
                    "state": "error",
                    "approvalId": "a1",
                    "output": "Interrupted",
                },
                {"type": "tool", "toolCallId": "other", "state": "completed"},
            ],
        },
    ]

    settled = run_resume.settle_display_tools(
        messages, {"restart": ("completed", "restarted")}
    )

    card = settled[1]["parts"][1]
    assert card["state"] == "completed"
    assert card["output"] == "restarted"
    assert "approvalId" not in card
    assert settled[1]["parts"][2] == messages[1]["parts"][2]
    assert settled[0] == messages[0]


def test_run_marker_is_removed_when_the_run_ends(runtime_dir):
    run_resume.begin_run("chat-1", "run-1", "user", {"model": "m", "_secret": object()})
    marker = json.loads((runtime_dir / "resume/runs/chat-1.json").read_text())
    assert marker["config"] == {"model": "m"}

    run_resume.end_run("chat-1", "run-1")

    assert run_resume.take_run_markers() == []


def test_run_marker_survives_a_shutdown():
    run_resume.begin_run("chat-1", "run-1", "user", {})
    run_resume.mark_exiting()

    run_resume.end_run("chat-1", "run-1")

    markers = run_resume.take_run_markers()
    assert [marker["run_id"] for marker in markers] == ["run-1"]
    assert run_resume.take_run_markers() == []


def test_a_later_run_is_not_forgotten_by_an_earlier_one_ending():
    run_resume.begin_run("chat-1", "run-1", "user", {})
    run_resume.begin_run("chat-1", "run-2", "user", {})

    run_resume.end_run("chat-1", "run-1")

    assert [marker["run_id"] for marker in run_resume.take_run_markers()] == ["run-2"]


def test_continued_run_carries_its_attempt_count(runtime_dir):
    run_resume._write_json(
        runtime_dir / "resume/runs/chat-1.json",
        {"chat_id": "chat-1", "pending": True, "resume_attempts": 2},
    )
    run_resume.begin_run("chat-1", "run-2", "user", {})
    run_resume.mark_exiting()
    run_resume.end_run("chat-1", "run-2")

    assert run_resume.take_run_markers()[0]["resume_attempts"] == 2

    run_resume.begin_run("chat-1", "run-3", "user", {})
    assert run_resume.take_run_markers()[0]["resume_attempts"] == 0


@pytest.fixture
def started(monkeypatch):
    calls: list[tuple[dict, run_resume.Continuation, str]] = []

    async def fake_start(marker, continuation, trigger):
        calls.append((marker, continuation, trigger))
        return True

    monkeypatch.setattr(run_resume, "_start_continuation", fake_start)
    return calls


def _unfinished() -> list:
    return [ModelRequest(parts=[UserPromptPart(content="keep going")])]


async def test_startup_continues_interrupted_runs(monkeypatch, started):
    monkeypatch.setattr(run_resume, "_load_history", lambda chat_id: _unfinished())
    for chat_id, extra in (
        ("plain", {}),
        ("social", {"config": {"social_context": {"platform": "telegram"}}}),
        ("looping", {"resume_attempts": run_resume.MAX_RESUME_ATTEMPTS}),
    ):
        run_resume.begin_run(chat_id, "run", "user", {})
        path = run_resume._marker_path(chat_id)
        run_resume._write_json(path, {**json.loads(path.read_text()), **extra})

    assert await run_resume.resume_interrupted_runs(delay=0) == 1

    assert [marker["chat_id"] for marker, _, _ in started] == ["plain"]
    assert started[0][2] == run_resume.RESUME_TRIGGER


async def test_setting_off_still_continues_a_requested_restart(monkeypatch, started):
    from suzent.config import CONFIG

    monkeypatch.setattr(CONFIG, "resume_after_restart", False)
    monkeypatch.setattr(run_resume, "_load_history", lambda chat_id: _unfinished())
    run_resume.begin_run("other", "run", "user", {})
    run_resume.begin_run("self-edit", "run", "user", {"model": "m"})
    history = [
        ModelRequest(parts=[UserPromptPart(content="edit yourself")]),
        ModelResponse(parts=[_call("restart_suzent", "restart")]),
    ]
    monkeypatch.setattr("suzent.server.app.state.uvicorn_server", None, raising=False)
    run_resume.request_restart("self-edit", "restart", history)

    assert await run_resume.resume_interrupted_runs(delay=0) == 1

    marker, continuation, trigger = started[0]
    assert marker["chat_id"] == "self-edit"
    assert marker["config"] == {"model": "m"}
    assert trigger == run_resume.RESTART_TRIGGER
    restart_return = _returns(continuation.history)["restart"]
    assert "restarted successfully" in restart_return.content
    assert run_resume.take_restart_request() is None


def test_request_restart_stops_the_server(monkeypatch):
    from suzent.server import app

    class Server:
        should_exit = False

    server = Server()
    monkeypatch.setattr(app.state, "uvicorn_server", server, raising=False)

    run_resume.request_restart("chat", "call", [])

    assert server.should_exit is True
    assert run_resume.restart_requested() is True
    assert run_resume.process_exiting() is True


def test_restarts_are_limited_in_a_rolling_window(monkeypatch):
    from suzent.server import app

    monkeypatch.setattr(app.state, "uvicorn_server", None, raising=False)
    for _ in range(run_resume.MAX_RESTARTS):
        assert run_resume.restart_wait_seconds() == 0
        run_resume.request_restart("chat", "call", [])

    assert run_resume.restart_wait_seconds() > 0

    later = run_resume.time.time() + run_resume.RESTART_WINDOW_SECONDS + 1
    monkeypatch.setattr(run_resume.time, "time", lambda: later)
    assert run_resume.restart_wait_seconds() == 0
