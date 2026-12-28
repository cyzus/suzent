"""Tests for the one-shot `suzent run` command."""

import asyncio
import json
import os
import signal
import sys
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from typer.testing import CliRunner

from suzent.cli import app
from suzent.client.base import ClientError

runner = CliRunner()


def _sse(event: dict[str, Any]) -> bytes:
    return b"data: " + json.dumps(event).encode() + b"\n\n"


def _text(delta: str) -> bytes:
    return _sse({"type": "TEXT_MESSAGE_CONTENT", "delta": delta})


def _usage(**tokens: int) -> bytes:
    return _sse({"type": "CUSTOM", "name": "usage_update", "value": tokens})


def _approval(tool: str) -> bytes:
    return _sse(
        {
            "type": "CUSTOM",
            "name": "tool_approval_request",
            "value": {"approvalId": "a1", "toolCallId": "t1", "toolName": tool},
        }
    )


class FakeBackend:
    """A client whose `/chat` stream replays one scripted stream per request."""

    def __init__(self, *streams: list[bytes], models: list[str] | None = None):
        self.payloads: list[dict[str, Any]] = []
        self._streams = list(streams)
        self.client = MagicMock()
        self.client.config.get = AsyncMock(
            return_value={
                "models": models or ["openai/gpt-test"],
                "tools": ["ReadFileTool", "RunCommandTool", "WebSearchTool"],
            }
        )
        self.client.chat.create_chat = AsyncMock(return_value={"id": "chat-1"})
        self.client.chat.start_trace = AsyncMock(return_value={"success": True})
        self.client.chat.stream_message = self._stream

    async def _stream(self, payload: dict[str, Any], timeout: float | None = 60.0):
        self.payloads.append(payload)
        for chunk in self._streams.pop(0):
            yield chunk


@pytest.fixture
def invoke(tmp_path: Path):
    def _invoke(backend: FakeBackend, *args: str):
        with (
            patch("suzent.cli.run.get_client", return_value=backend.client),
            patch("suzent.cli.run._backend", return_value=nullcontext()),
        ):
            return runner.invoke(app, ["run", *args, "--cwd", str(tmp_path)])

    return _invoke


_TRACE = {
    "version": "9.9",
    "chats": {
        "chat-1": [
            {
                "kind": "request",
                "parts": [{"part_kind": "user-prompt", "content": "Do it"}],
            }
        ]
    },
}


@pytest.fixture
def trace():
    with patch("suzent.cli.run._fetch_trace", return_value=_TRACE) as fetch:
        yield fetch


def test_run_writes_the_backends_recording(invoke, trace, tmp_path: Path):
    target = tmp_path / "logs" / "trajectory.json"
    backend = FakeBackend([_text("ok")])

    result = invoke(backend, "Do it", "--atif", str(target))

    assert result.exit_code == 0
    backend.client.chat.start_trace.assert_awaited_once_with("chat-1")
    trace.assert_called_once_with("chat-1")
    written = json.loads(target.read_text())
    assert written["agent"]["version"] == "9.9"
    assert written["steps"][0]["message"] == "Do it"


def test_run_records_nothing_unless_asked(invoke, trace):
    backend = FakeBackend([_text("ok")])

    assert invoke(backend, "Do it").exit_code == 0

    backend.client.chat.start_trace.assert_not_awaited()
    trace.assert_not_called()


def test_a_server_that_cannot_record_is_refused_before_the_run(invoke, tmp_path: Path):
    backend = FakeBackend([_text("never sent")])
    backend.client.chat.start_trace.side_effect = ClientError("Server error (404)")

    result = invoke(backend, "Do it", "--atif", str(tmp_path / "t.json"))

    assert result.exit_code == 1
    assert "--atif" in result.stderr
    assert backend.payloads == []
    assert not (tmp_path / "t.json").exists()


def test_run_writes_the_trajectory_of_a_failed_run(invoke, trace, tmp_path: Path):
    target = tmp_path / "trajectory.json"
    backend = FakeBackend([_sse({"type": "RUN_ERROR", "message": "boom"})])

    result = invoke(backend, "Do it", "--atif", str(target))

    assert result.exit_code == 1
    assert target.is_file()


def test_a_lost_recording_warns_and_writes_nothing(invoke, tmp_path: Path):
    target = tmp_path / "trajectory.json"
    with patch("suzent.cli.run._fetch_trace", side_effect=httpx.ConnectError("gone")):
        result = invoke(FakeBackend([_text("ok")]), "Do it", "--atif", str(target))

    assert result.exit_code == 0
    assert "Could not write the trajectory" in result.stderr
    assert not target.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no SIGTERM delivery")
def test_sigterm_ends_the_run_with_its_trajectory(trace, tmp_path: Path):
    target = tmp_path / "trajectory.json"
    stopped: list[bool] = []

    @contextmanager
    def backend(*_args: object):
        try:
            yield
        finally:
            stopped.append(True)

    async def hang(payload: dict[str, Any], timeout: float | None = 60.0):
        yield _text("working")
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.sleep(30)

    fake = FakeBackend()
    fake.client.chat.stream_message = hang
    before = signal.getsignal(signal.SIGTERM)
    with (
        patch("suzent.cli.run.get_client", return_value=fake.client),
        patch("suzent.cli.run._backend", backend),
    ):
        result = runner.invoke(
            app, ["run", "Do it", "--cwd", str(tmp_path), "--atif", str(target)]
        )

    assert result.exit_code == 143
    assert stopped == [True]
    assert target.is_file()
    assert signal.getsignal(signal.SIGTERM) is before


def test_run_prints_reply_and_exits(invoke, tmp_path: Path):
    backend = FakeBackend([_text("Hello "), _text("there")])

    result = invoke(backend, "Say hello")

    assert result.exit_code == 0
    assert "Hello there" in result.stdout
    config = backend.payloads[0]["config"]
    assert config["cwd"] == str(tmp_path.resolve())
    assert config["sandbox_enabled"] is False
    assert config["interaction_profile"] == "headless"
    assert config["auto_title"] is False
    assert backend.client.chat.create_chat.await_args.args[0]["config"] == config
    assert "permission_mode" not in config
    assert "exact_tools" not in config
    assert backend.payloads[0]["message"] == "Say hello"


def test_run_json_reports_usage_and_chat_id(invoke):
    backend = FakeBackend(
        [
            _text("done"),
            _usage(input_tokens=120, output_tokens=30, cache_read_tokens=80),
        ]
    )

    result = invoke(backend, "Do it", "--json", "--permission-mode", "full_access")

    assert result.exit_code == 0
    summary = json.loads(result.stdout)
    assert summary["result"] == "done"
    assert summary["chat_id"] == "chat-1"
    assert summary["is_error"] is False
    assert summary["usage"] == {
        "input_tokens": 120,
        "output_tokens": 30,
        "cache_read_tokens": 80,
    }
    assert backend.payloads[0]["config"]["permission_mode"] == "full_access"


def test_run_denies_approvals_instead_of_asking(invoke):
    backend = FakeBackend(
        [_approval("bash_execute"), _usage(input_tokens=10, output_tokens=1)],
        [_text("I could not run that."), _usage(input_tokens=15, output_tokens=5)],
    )

    result = invoke(backend, "Delete things", "--json")

    assert result.exit_code == 0
    assert backend.payloads[1]["resume_approvals"] == [
        {"request_id": "a1", "tool_call_id": "t1", "approved": False}
    ]
    summary = json.loads(result.stdout)
    assert summary["denied_tools"] == ["bash_execute"]
    assert summary["usage"] == {"input_tokens": 25, "output_tokens": 6}
    assert "full_access" in result.stderr


def test_run_fails_when_the_run_errors(invoke):
    backend = FakeBackend([_sse({"type": "RUN_ERROR", "message": "model exploded"})])

    result = invoke(backend, "Do it")

    assert result.exit_code == 1
    assert "model exploded" in result.stderr


def test_run_rejects_a_model_that_is_not_enabled(invoke):
    backend = FakeBackend([_text("never sent")])

    result = invoke(backend, "Do it", "--model", "openai/unknown")

    assert result.exit_code == 2
    assert "not enabled" in result.stderr
    assert backend.payloads == []


def test_run_mounts_cwd_when_the_sandbox_is_on(invoke, tmp_path: Path):
    backend = FakeBackend([_text("ok")])
    backend.client.config.get.return_value = {
        "models": ["openai/gpt-test"],
        "sandboxEnabled": True,
    }

    result = invoke(backend, "Do it")

    assert result.exit_code == 0
    config = backend.payloads[0]["config"]
    assert config["cwd"] == "/mnt/workspace"
    assert config["sandbox_enabled"] is True
    assert config["sandbox_volumes"] == [f"{tmp_path.resolve()}:/mnt/workspace"]


def test_run_reads_the_task_from_stdin(tmp_path: Path):
    backend = FakeBackend([_text("ok")])
    with (
        patch("suzent.cli.run.get_client", return_value=backend.client),
        patch("suzent.cli.run._backend", return_value=nullcontext()),
    ):
        result = runner.invoke(
            app, ["run", "--cwd", str(tmp_path)], input="Task from a pipe\n"
        )

    assert result.exit_code == 0
    assert backend.payloads[0]["message"] == "Task from a pipe"


def test_run_rejects_an_unknown_permission_mode(invoke):
    backend = FakeBackend([_text("never sent")])

    result = invoke(backend, "Do it", "--permission-mode", "yolo")

    assert result.exit_code == 2
    assert "full_access" in result.stderr
    assert backend.payloads == []


def test_run_limits_the_agent_to_the_named_tools(invoke):
    backend = FakeBackend([_text("ok")])

    result = invoke(backend, "Do it", "--tools", "ReadFileTool, RunCommandTool")

    assert result.exit_code == 0
    assert backend.payloads[0]["config"]["tools"] == ["ReadFileTool", "RunCommandTool"]
    assert backend.payloads[0]["config"]["exact_tools"] is True


def test_run_rejects_an_unknown_tool(invoke):
    backend = FakeBackend([_text("never sent")])

    result = invoke(backend, "Do it", "--tools", "ReadFileTool,TeleportTool")

    assert result.exit_code == 2
    assert "TeleportTool" in result.stderr
    assert backend.payloads == []


@pytest.mark.parametrize(
    ("flags", "expected"),
    [(["--code-mode"], True), (["--no-code-mode"], False), ([], None)],
)
def test_run_sets_code_mode_only_when_asked(invoke, flags, expected):
    backend = FakeBackend([_text("ok")])

    result = invoke(backend, "Do it", *flags)

    assert result.exit_code == 0
    assert backend.payloads[0]["config"].get("code_mode") is expected


def test_run_follows_the_saved_sandbox_preference_over_the_default(invoke):
    backend = FakeBackend([_text("ok")])
    backend.client.config.get.return_value = {
        "models": ["openai/gpt-test"],
        "sandboxEnabled": False,
        "userPreferences": {"sandbox_enabled": True},
    }

    result = invoke(backend, "Do it")

    assert result.exit_code == 0
    config = backend.payloads[0]["config"]
    assert config["sandbox_enabled"] is True
    assert config["cwd"] == "/mnt/workspace"


def test_run_keeps_tool_arguments_out_of_stderr(invoke):
    call = {"toolCallId": "t1", "toolCallName": "run_command"}
    backend = FakeBackend(
        [
            _sse({"type": "TOOL_CALL_START", **call}),
            _sse(
                {
                    "type": "TOOL_CALL_ARGS",
                    "toolCallId": "t1",
                    "delta": '{"content": "curl -H \'Authorization: sk-secret\'"}',
                }
            ),
            _sse({"type": "TOOL_CALL_END", "toolCallId": "t1"}),
            _text("done"),
        ]
    )

    result = invoke(backend, "Do it")

    assert result.exit_code == 0
    assert "[tool] run_command" in result.stderr
    assert "sk-secret" not in result.output


def test_run_requires_a_task(invoke):
    result = invoke(FakeBackend(), "   ")

    assert result.exit_code == 2


@pytest.mark.parametrize(
    ("flags", "expected"), [(["--keep-background-processes"], True), ([], False)]
)
def test_run_keeps_background_processes_only_when_asked(
    tmp_path: Path, flags, expected
):
    backend = FakeBackend([_text("ok")])
    with (
        patch("suzent.cli.run.get_client", return_value=backend.client),
        patch("suzent.cli.run._backend", return_value=nullcontext()) as started,
    ):
        result = runner.invoke(app, ["run", "Do it", *flags, "--cwd", str(tmp_path)])

    assert result.exit_code == 0
    assert started.call_args.args[1] is expected


def test_run_sends_the_time_left_and_recomputes_it_on_resume(invoke):
    backend = FakeBackend([_approval("bash_execute")], [_text("done")])
    real_monotonic = time.monotonic
    skipped = [0.0]
    replay = backend._stream

    async def stream(payload: dict[str, Any], timeout: float | None = 60.0):
        async for chunk in replay(payload, timeout):
            yield chunk
        skipped[0] += 100.0

    backend.client.chat.stream_message = stream

    with patch("time.monotonic", lambda: real_monotonic() + skipped[0]):
        result = invoke(backend, "Do it", "--time-budget", "600")

    assert result.exit_code == 0
    first, resumed = (payload["config"] for payload in backend.payloads)
    assert first["time_budget_sec"] == resumed["time_budget_sec"] == 600
    assert 595 < first["time_budget_remaining_sec"] <= 600
    assert 495 < resumed["time_budget_remaining_sec"] <= 500
    create_config = backend.client.chat.create_chat.await_args.args[0]["config"]
    assert "time_budget_remaining_sec" not in create_config


def test_run_reads_the_time_budget_from_the_environment(tmp_path: Path):
    backend = FakeBackend([_text("done")])

    with (
        patch("suzent.cli.run.get_client", return_value=backend.client),
        patch("suzent.cli.run._backend", return_value=nullcontext()),
    ):
        result = runner.invoke(
            app,
            ["run", "Do it", "--cwd", str(tmp_path)],
            env={"SUZENT_TIME_BUDGET": "300"},
        )

    assert result.exit_code == 0
    assert backend.payloads[0]["config"]["time_budget_sec"] == 300


def test_run_without_a_time_budget_sends_none(invoke):
    backend = FakeBackend([_text("done")])

    invoke(backend, "Do it")

    assert "time_budget_remaining_sec" not in backend.payloads[0]["config"]


def test_run_stops_the_turn_before_the_budget_runs_out(invoke):
    stopped = asyncio.Event()
    backend = FakeBackend()
    payloads: list[dict[str, Any]] = []

    async def stream(payload: dict[str, Any], timeout: float | None = 60.0):
        payloads.append(payload)
        yield _text("partial result")
        await stopped.wait()
        yield _sse({"type": "RUN_ERROR", "message": "Stream stopped"})

    async def stop(chat_id: str, reason: str = "") -> dict:
        stopped.set()
        return {"status": "stopping", "stream_stopped": True}

    backend.client.chat.stream_message = stream
    backend.client.chat.stop = AsyncMock(side_effect=stop)

    with patch("suzent.cli.run.STOP_LEAD_SEC", 0.8):
        result = invoke(backend, "Do it", "--json", "--time-budget", "1")

    assert result.exit_code == 0
    backend.client.chat.stop.assert_awaited_once()
    assert backend.client.chat.stop.await_args.args[0] == "chat-1"
    summary = json.loads(result.stdout)
    assert summary["stop_reason"] == "time_budget"
    assert summary["result"] == "partial result"
    assert summary["is_error"] is False
    assert len(payloads) == 1


def test_run_retries_a_budget_stop_that_arrives_before_the_turn(invoke):
    from suzent.client.base import ClientError

    stopped = asyncio.Event()
    backend = FakeBackend()
    attempts: list[str] = []

    async def stream(payload: dict[str, Any], timeout: float | None = 60.0):
        yield _text("partial result")
        await stopped.wait()
        yield _sse({"type": "RUN_ERROR", "message": "Stream stopped"})

    async def stop(chat_id: str, reason: str = "") -> dict:
        attempts.append(chat_id)
        if len(attempts) == 1:
            raise ClientError("404: no_active_stream")
        stopped.set()
        return {"status": "stopping", "stream_stopped": True}

    backend.client.chat.stream_message = stream
    backend.client.chat.stop = AsyncMock(side_effect=stop)

    with (
        patch("suzent.cli.run.STOP_LEAD_SEC", 0.8),
        patch("suzent.cli.run.STOP_RETRY_SEC", 0.05),
    ):
        result = invoke(backend, "Do it", "--json", "--time-budget", "1")

    assert result.exit_code == 0
    assert len(attempts) == 2
    assert json.loads(result.stdout)["stop_reason"] == "time_budget"


def test_run_answers_even_when_the_budget_stop_hangs(invoke):
    backend = FakeBackend()

    async def stream(payload: dict[str, Any], timeout: float | None = 60.0):
        yield _text("partial result")
        await asyncio.Event().wait()

    async def stop(chat_id: str, reason: str = "") -> dict:
        await asyncio.Event().wait()
        return {}

    backend.client.chat.stream_message = stream
    backend.client.chat.stop = AsyncMock(side_effect=stop)

    with patch("suzent.cli.run.STOP_LEAD_SEC", 0.8):
        result = invoke(backend, "Do it", "--json", "--time-budget", "1")

    assert result.exit_code == 0
    summary = json.loads(result.stdout)
    assert summary["stop_reason"] == "time_budget"
    assert summary["result"] == "partial result"


def test_run_appends_instructions_from_a_file(invoke, tmp_path: Path):
    rules = tmp_path / "rules.md"
    rules.write_text("  Follow the task literally.\n", encoding="utf-8")
    backend = FakeBackend([_text("done")])

    result = invoke(backend, "Do it", "--append-instructions", str(rules))

    assert result.exit_code == 0
    assert (
        backend.payloads[0]["config"]["append_instructions"]
        == "Follow the task literally."
    )


def test_run_rejects_a_missing_instructions_file(invoke, tmp_path: Path):
    backend = FakeBackend([_text("done")])

    result = invoke(
        backend, "Do it", "--append-instructions", str(tmp_path / "missing.md")
    )

    assert result.exit_code != 0
    assert backend.payloads == []


def test_run_without_appended_instructions_sends_none(invoke):
    backend = FakeBackend([_text("done")])

    invoke(backend, "Do it")

    assert "append_instructions" not in backend.payloads[0]["config"]
