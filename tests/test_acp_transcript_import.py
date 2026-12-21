"""Unit tests for zero-wakeup local JSONL transcript import, Windows .cmd skip, and lazy wakeup."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from suzent.acp import registry as registry_mod
from suzent.acp.manager import ACPManager
from suzent.acp.transcript_import import (
    MAX_TOOL_OUTPUT_CHARS,
    LocalTranscriptResult,
    load_local_agent_transcript,
)


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8",
    )


def test_load_claude_transcript_full_conversation_with_tools_and_thinking(
    tmp_path: Path,
):
    project_dir = tmp_path / ".claude" / "projects" / "d--workspace-suzent"
    transcript_file = project_dir / "sess-claude-42.jsonl"
    _write_jsonl(
        transcript_file,
        [
            {
                "type": "user",
                "isMeta": True,
                "cwd": "D:\\workspace\\suzent",
                "timestamp": "2026-11-27T10:00:00Z",
                "message": {"role": "user", "content": "Internal meta command"},
            },
            {
                "type": "user",
                "cwd": "D:\\workspace\\suzent",
                "timestamp": "2026-11-27T10:00:01Z",
                "message": {"role": "user", "content": "Inspect pyproject.toml"},
            },
            {
                "type": "assistant",
                "isSidechain": True,
                "timestamp": "2026-11-27T10:00:02Z",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "Sidechain noise"}],
                },
            },
            {
                "type": "assistant",
                "timestamp": "2026-11-27T10:00:03Z",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "thinking", "thinking": "Let me read pyproject.toml."},
                        {
                            "type": "tool_use",
                            "id": "tu-read-1",
                            "name": "Read",
                            "input": {"file_path": "pyproject.toml"},
                        },
                    ],
                },
            },
            {
                "type": "user",
                "timestamp": "2026-11-27T10:00:04Z",
                "message": {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "tu-read-1",
                            "content": "[project]\nname = 'suzent'",
                        }
                    ],
                },
            },
            {
                "type": "assistant",
                "timestamp": "2026-11-27T10:00:05Z",
                "message": {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "tu-bash-2",
                            "name": "Bash",
                            "input": {"command": "false"},
                        }
                    ],
                },
            },
            {
                "type": "user",
                "timestamp": "2026-11-27T10:00:06Z",
                "message": {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "tu-bash-2",
                            "is_error": True,
                            "content": [{"type": "text", "text": "exit status 1"}],
                        }
                    ],
                },
            },
            {
                "type": "assistant",
                "timestamp": "2026-11-27T10:00:07Z",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "The project name is suzent."}
                    ],
                },
            },
            {
                "type": "user",
                "timestamp": "2026-11-27T10:01:00Z",
                "message": {
                    "role": "user",
                    "content": [{"type": "text", "text": "Great, thanks!"}],
                },
            },
            {
                "type": "assistant",
                "timestamp": "2026-11-27T10:01:05Z",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "You're welcome!"}],
                },
            },
            {"type": "summary", "summary": "Fallback Summary Title"},
            {"type": "custom-title", "customTitle": "Inspect Suzent Packaging"},
        ],
    )

    result = load_local_agent_transcript(
        "claude-code", "sess-claude-42", cwd="D:\\workspace\\suzent", home=tmp_path
    )
    assert isinstance(result, LocalTranscriptResult)
    assert result.source_path == transcript_file
    assert result.title == "Inspect Suzent Packaging"
    assert result.cwd == "D:\\workspace\\suzent"
    assert result.updated_at == "2026-11-27T10:01:05Z"

    assert len(result.messages) == 4
    assert result.messages[0] == {
        "role": "user",
        "content": "Inspect pyproject.toml",
        "timestamp": "2026-11-27T10:00:01Z",
    }

    first_assistant = result.messages[1]
    assert first_assistant["role"] == "assistant"
    assert first_assistant["model"] == "acp/claude-code"
    assert first_assistant["content"] == "The project name is suzent."
    parts = first_assistant["parts"]
    assert [p["type"] for p in parts] == ["reasoning", "tool", "tool", "text"]
    assert parts[0]["text"] == "Let me read pyproject.toml."

    read_tool = parts[1]
    assert read_tool["toolCallId"] == "tu-read-1"
    assert read_tool["toolName"] == "Read"
    assert json.loads(read_tool["args"]) == {"file_path": "pyproject.toml"}
    assert read_tool["output"] == "[project]\nname = 'suzent'"
    assert read_tool["state"] == "output-available"
    assert "outcome" not in read_tool

    bash_tool = parts[2]
    assert bash_tool["toolCallId"] == "tu-bash-2"
    assert bash_tool["output"] == "exit status 1"
    assert bash_tool["state"] == "output-available"
    assert bash_tool["outcome"] == "failed"

    assert result.messages[2]["role"] == "user"
    assert result.messages[2]["content"] == "Great, thanks!"
    assert result.messages[3]["role"] == "assistant"
    assert result.messages[3]["content"] == "You're welcome!"


def test_load_claude_transcript_fallback_dir_aliases_and_output_cap(tmp_path: Path):
    other_dir = tmp_path / ".claude" / "projects" / "some-other-slug"
    huge_output = "A" * (MAX_TOOL_OUTPUT_CHARS + 5000) + "TAIL_MARKER"
    _write_jsonl(
        other_dir / "sess-alias.jsonl",
        [
            {"type": "summary", "summary": "Summary Fallback Title"},
            {
                "type": "user",
                "cwd": "C:\\repo\\alpha",
                "timestamp": "2026-11-28T09:00:00Z",
                "message": {"role": "user", "content": "Dump logs"},
            },
            {
                "type": "assistant",
                "timestamp": "2026-11-28T09:00:01Z",
                "message": {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "tu-big",
                            "name": "Bash",
                            "input": {"command": "cat huge.log"},
                        }
                    ],
                },
            },
            {
                "type": "user",
                "timestamp": "2026-11-28T09:00:02Z",
                "message": {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "tu-big",
                            "content": huge_output,
                        }
                    ],
                },
            },
        ],
    )

    result = load_local_agent_transcript(
        "claude-acp", "sess-alias", cwd="D:\\unrelated\\dir", home=tmp_path
    )
    assert result is not None
    assert result.title == "Summary Fallback Title"
    assert result.cwd == "C:\\repo\\alpha"
    assert result.messages[1]["model"] == "acp/claude-acp"
    out = result.messages[1]["parts"][0]["output"]
    assert "truncated" in out
    assert out.endswith("TAIL_MARKER")
    assert len(out) < len(huge_output)


def test_load_codex_transcript_response_items_tools_reasoning_and_index_title(
    tmp_path: Path,
):
    codex_file = (
        tmp_path
        / ".codex"
        / "sessions"
        / "2026"
        / "11"
        / "28"
        / "rollout-2026-11-28-codex-sess-99.jsonl"
    )
    _write_jsonl(
        codex_file,
        [
            {
                "type": "session_meta",
                "timestamp": "2026-11-28T10:00:00Z",
                "payload": {
                    "id": "codex-sess-99",
                    "cwd": "D:\\workspace\\suzent",
                },
            },
            {
                "type": "response_item",
                "timestamp": "2026-11-28T10:00:01Z",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": "<environment_context><cwd>D:\\workspace\\suzent</cwd></environment_context>",
                        },
                        {
                            "type": "input_text",
                            "text": "<INSTRUCTIONS>Follow rules</INSTRUCTIONS>\n\nOptimize ACP adopt latency",
                        },
                    ],
                },
            },
            # Duplicate event_msg must not double-count when response_item exists.
            {
                "type": "event_msg",
                "timestamp": "2026-11-28T10:00:01Z",
                "payload": {
                    "type": "user_message",
                    "message": "Optimize ACP adopt latency",
                },
            },
            {
                "type": "response_item",
                "timestamp": "2026-11-28T10:00:02Z",
                "payload": {
                    "type": "reasoning",
                    "summary": [
                        {"type": "summary_text", "text": "Checking acp_routes.py"}
                    ],
                },
            },
            {
                "type": "response_item",
                "timestamp": "2026-11-28T10:00:03Z",
                "payload": {
                    "type": "function_call",
                    "call_id": "call-fn-1",
                    "name": "exec_command",
                    "arguments": '{"cmd":"git status"}',
                },
            },
            {
                "type": "response_item",
                "timestamp": "2026-11-28T10:00:04Z",
                "payload": {
                    "type": "function_call_output",
                    "call_id": "call-fn-1",
                    "output": "On branch main",
                },
            },
            {
                "type": "response_item",
                "timestamp": "2026-11-28T10:00:05Z",
                "payload": {
                    "type": "custom_tool_call",
                    "call_id": "call-custom-2",
                    "name": "apply_patch",
                    "input": "*** Begin Patch\n*** End Patch",
                },
            },
            {
                "type": "response_item",
                "timestamp": "2026-11-28T10:00:06Z",
                "payload": {
                    "type": "custom_tool_call_output",
                    "call_id": "call-custom-2",
                    "output": "Patched cleanly",
                },
            },
            {
                "type": "response_item",
                "timestamp": "2026-11-28T10:00:07Z",
                "payload": {
                    "type": "local_shell_call",
                    "call_id": "call-shell-3",
                    "action": {"command": ["pytest", "-q"]},
                },
            },
            {
                "type": "response_item",
                "timestamp": "2026-11-28T10:00:08Z",
                "payload": {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {
                            "type": "output_text",
                            "text": "Direct JSONL import is ready.",
                        }
                    ],
                },
            },
            {
                "type": "event_msg",
                "timestamp": "2026-11-28T10:00:08Z",
                "payload": {
                    "type": "agent_message",
                    "message": "Direct JSONL import is ready.",
                },
            },
            # Trailing settings-applied noise must not advance updated_at.
            {
                "type": "event_msg",
                "timestamp": "2026-12-01T00:00:00Z",
                "payload": {"type": "thread_settings_applied"},
            },
        ],
    )
    _write_jsonl(
        tmp_path / ".codex" / "session_index.jsonl",
        [
            {
                "id": "codex-sess-99",
                "thread_name": "ACP 零唤醒导入优化",
                "updated_at": "2026-11-28T10:01:00Z",
            }
        ],
    )

    result = load_local_agent_transcript("codex", "codex-sess-99", home=tmp_path)
    assert result is not None
    assert result.source_path == codex_file
    assert result.title == "ACP 零唤醒导入优化"
    assert result.cwd == "D:\\workspace\\suzent"
    assert result.updated_at == "2026-11-28T10:00:08Z"

    assert len(result.messages) == 2
    assert result.messages[0]["role"] == "user"
    assert result.messages[0]["content"] == "Optimize ACP adopt latency"

    assistant = result.messages[1]
    assert assistant["role"] == "assistant"
    assert assistant["model"] == "acp/codex"
    assert assistant["content"] == "Direct JSONL import is ready."
    parts = assistant["parts"]
    assert [p["type"] for p in parts] == ["reasoning", "tool", "tool", "tool", "text"]
    assert parts[0]["text"] == "Checking acp_routes.py"

    assert parts[1]["toolCallId"] == "call-fn-1"
    assert parts[1]["toolName"] == "exec_command"
    assert parts[1]["output"] == "On branch main"
    assert parts[1]["state"] == "output-available"

    assert parts[2]["toolCallId"] == "call-custom-2"
    assert parts[2]["toolName"] == "apply_patch"
    assert parts[2]["output"] == "Patched cleanly"
    assert parts[2]["state"] == "output-available"

    assert parts[3]["toolCallId"] == "call-shell-3"
    assert parts[3]["toolName"] == "local_shell"
    assert json.loads(parts[3]["args"]) == {"command": ["pytest", "-q"]}


def test_load_codex_transcript_event_msg_fallback(tmp_path: Path):
    codex_file = (
        tmp_path / ".codex" / "sessions" / "2026" / "11" / "29" / "rollout-ev-7.jsonl"
    )
    _write_jsonl(
        codex_file,
        [
            {
                "type": "session_meta",
                "timestamp": "2026-11-29T12:00:00Z",
                "payload": {"id": "ev-7", "cwd": "D:\\workspace\\suzent"},
            },
            {
                "type": "event_msg",
                "timestamp": "2026-11-29T12:00:01Z",
                "payload": {
                    "type": "item_completed",
                    "item": {
                        "type": "UserMessage",
                        "content": [{"type": "input_text", "text": "Hello from event"}],
                    },
                },
            },
            {
                "type": "event_msg",
                "timestamp": "2026-11-29T12:00:02Z",
                "payload": {
                    "type": "agent_message",
                    "message": "Reply from event_msg",
                },
            },
        ],
    )

    result = load_local_agent_transcript("codex", "ev-7", home=tmp_path)
    assert result is not None
    assert result.title == "Hello from event"
    assert [m["role"] for m in result.messages] == ["user", "assistant"]
    assert result.messages[0]["content"] == "Hello from event"
    assert result.messages[1]["content"] == "Reply from event_msg"
    assert result.messages[1]["model"] == "acp/codex"


def test_load_local_agent_transcript_returns_none_when_unsupported_or_missing(
    tmp_path: Path,
):
    assert load_local_agent_transcript("gemini", "sess-1", home=tmp_path) is None
    assert load_local_agent_transcript("claude-code", "missing", home=tmp_path) is None
    assert load_local_agent_transcript("codex", "missing", home=tmp_path) is None
    assert (
        load_local_agent_transcript("claude-code", "../escape", home=tmp_path) is None
    )


def test_windows_resolve_managed_npx_skips_cmd_shim(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SUZENT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(registry_mod, "_is_windows", lambda: True)
    node_path = "C:\\Program Files\\nodejs\\node.exe"
    monkeypatch.setattr(
        registry_mod.shutil,
        "which",
        lambda name: node_path if name == "node" else None,
    )

    adapter_root = tmp_path / "acp_adapters" / "node_modules"
    bin_dir = adapter_root / ".bin"
    bin_dir.mkdir(parents=True)

    # 1. JS package with .cmd shim -> must skip .cmd and launch node directly
    js_pkg = adapter_root / "@zed-industries" / "claude-agent-acp"
    js_script = js_pkg / "dist" / "index.js"
    js_script.parent.mkdir(parents=True)
    js_script.write_text("console.log('hi');\n", encoding="utf-8")
    (js_pkg / "package.json").write_text(
        json.dumps(
            {
                "name": "@zed-industries/claude-agent-acp",
                "bin": {"claude-agent-acp": "dist/index.js"},
            }
        ),
        encoding="utf-8",
    )
    (bin_dir / "claude-agent-acp.cmd").write_text("@echo off\r\n", encoding="utf-8")

    assert registry_mod.resolve_managed_npx_command(
        ["npx", "-y", "@zed-industries/claude-agent-acp", "--stdio"]
    ) == [node_path, str(js_script.resolve()), "--stdio"]

    # 2. Extensionless script with `#!/usr/bin/env node` shebang + .cmd shim -> skips .cmd
    shebang_pkg = adapter_root / "node-shebang-cli"
    shebang_script = shebang_pkg / "bin" / "cli"
    shebang_script.parent.mkdir(parents=True)
    shebang_script.write_text(
        "#!/usr/bin/env node\nconsole.log(1);\n", encoding="utf-8"
    )
    (shebang_pkg / "package.json").write_text(
        json.dumps({"name": "node-shebang-cli", "bin": "bin/cli"}),
        encoding="utf-8",
    )
    (bin_dir / "node-shebang-cli.cmd").write_text("@echo off\r\n", encoding="utf-8")

    assert registry_mod.resolve_managed_npx_command(
        ["npx", "-y", "node-shebang-cli"]
    ) == [node_path, str(shebang_script.resolve())]

    # 3. Native .exe shim present alongside .cmd -> prefers .exe over .cmd
    exe_pkg = adapter_root / "native-tool"
    exe_pkg.mkdir(parents=True)
    (exe_pkg / "package.json").write_text(
        json.dumps({"name": "native-tool", "bin": {"native-tool": "bin/native.bin"}}),
        encoding="utf-8",
    )
    (bin_dir / "native-tool.cmd").write_text("@echo off\r\n", encoding="utf-8")
    exe_shim = bin_dir / "native-tool.exe"
    exe_shim.write_bytes(b"MZ-fake-exe")

    assert registry_mod.resolve_managed_npx_command(
        ["npx", "-y", "native-tool", "--version"]
    ) == [str(exe_shim), "--version"]

    # 4. No node executable available -> falls back cleanly to .cmd shim
    monkeypatch.setattr(registry_mod.shutil, "which", lambda _name: None)
    assert registry_mod.resolve_managed_npx_command(
        ["npx", "-y", "@zed-industries/claude-agent-acp", "--stdio"]
    ) == [str(bin_dir / "claude-agent-acp.cmd"), "--stdio"]


@pytest.mark.asyncio
async def test_manager_ensure_discards_replay_without_queue_overflow(monkeypatch):
    """Lazy wakeup via ensure() drops replay chunks during session/load to prevent overflow."""
    from suzent.acp import manager as manager_mod

    fake_agent = MagicMock()
    fake_agent.available = True
    fake_agent.command = ["fake-agent"]
    fake_agent.cwd = None
    fake_agent.env = {}

    registry = MagicMock()
    registry.get.return_value = fake_agent

    class _LargeReplayClient:
        def __init__(
            self,
            _command,
            *,
            cwd=None,
            env=None,
            env_to_strip=(),
            notification_handler=None,
            permission_handler=None,
        ):
            self.notification_handler = notification_handler
            self.permission_handler = permission_handler
            self.is_running = True

        async def start(self):
            return None

        async def initialize(self):
            return {
                "protocolVersion": 1,
                "agentCapabilities": {"loadSession": True},
                "agentInfo": {"name": "fake"},
            }

        async def load_session(self, session_id: str, cwd: str):
            assert self.notification_handler is not None
            # Emit > 4096 replay chunks (more than the queue maxsize)
            for idx in range(4200):
                await self.notification_handler(
                    "session/update",
                    {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "agent_message_chunk",
                            "content": {"type": "text", "text": f"chunk-{idx}"},
                        },
                    },
                )
            await self.notification_handler(
                "session/update",
                {
                    "sessionId": session_id,
                    "update": {
                        "sessionUpdate": "config_option_update",
                        "configOptions": [{"id": "model", "currentValue": "opus"}],
                    },
                },
            )
            return {"sessionId": session_id}

        async def close(self):
            self.is_running = False

    monkeypatch.setattr(manager_mod, "ACPClient", _LargeReplayClient)
    mgr = ACPManager(registry=registry)
    managed = await mgr.ensure(
        "chat-lazy-1",
        {
            "acp_agent_id": "claude-code",
            "acp_session_id": "sess-long-1",
            "acp_cwd": "/tmp/work",
        },
    )
    assert managed.resumed is True
    assert managed.restored is True
    assert managed.updates.empty()
    assert managed.config_options == [{"id": "model", "currentValue": "opus"}]
    await mgr.close("chat-lazy-1")


def test_load_antigravity_transcript_prefers_full_and_parses_tools_and_thinking(
    tmp_path: Path,
):
    logs_dir = (
        tmp_path
        / ".gemini"
        / "antigravity-cli"
        / "brain"
        / "ag-sess-99"
        / ".system_generated"
        / "logs"
    )
    _write_jsonl(
        logs_dir / "transcript.jsonl",
        [
            {
                "step_index": 0,
                "type": "USER_INPUT",
                "created_at": "2026-12-21T10:00:00Z",
                "content": "Truncated compact log",
            }
        ],
    )
    full_file = logs_dir / "transcript_full.jsonl"
    _write_jsonl(
        full_file,
        [
            {
                "step_index": 0,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "status": "DONE",
                "created_at": "2026-12-21T10:00:00Z",
                "content": (
                    "<USER_REQUEST>\nInspect pyproject.toml\n</USER_REQUEST>\n"
                    "<ADDITIONAL_METADATA>\nlocal time\n</ADDITIONAL_METADATA>"
                ),
            },
            {
                "step_index": 1,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "created_at": "2026-12-21T10:00:01Z",
                "thinking": "Reading pyproject.toml and checking git status.",
                "tool_calls": [
                    {
                        "name": "read_file",
                        "args": {
                            "Path": '"D:\\\\workspace\\\\suzent\\\\pyproject.toml"'
                        },
                    },
                    {
                        "name": "run_command",
                        "args": {"CommandLine": '"false"'},
                    },
                ],
            },
            {
                "step_index": 2,
                "source": "MODEL",
                "type": "GENERIC",
                "status": "DONE",
                "created_at": "2026-12-21T10:00:02Z",
                "content": (
                    "Created At: 2026-12-21T10:00:02Z\n"
                    "Completed At: 2026-12-21T10:00:02Z\n"
                    "[project]\nname = 'suzent'"
                ),
            },
            {
                "step_index": 3,
                "source": "MODEL",
                "type": "GENERIC",
                "status": "DONE",
                "exit_code": 1,
                "created_at": "2026-12-21T10:00:03Z",
                "content": (
                    "Created At: 2026-12-21T10:00:03Z\n"
                    "Completed At: 2026-12-21T10:00:03Z\n"
                    "Command exited with code 1."
                ),
            },
            {
                "step_index": 4,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "status": "DONE",
                "created_at": "2026-12-21T10:00:04Z",
                "content": "The project name is suzent.",
            },
        ],
    )
    _write_jsonl(
        tmp_path / ".gemini" / "antigravity-cli" / "history.jsonl",
        [
            {
                "conversationId": "ag-sess-99",
                "workspace": "D:\\workspace\\suzent",
                "display": "Inspect Suzent Packaging",
                "timestamp": "2026-12-21T10:00:04Z",
            }
        ],
    )

    result = load_local_agent_transcript("antigravity", "ag-sess-99", home=tmp_path)
    assert isinstance(result, LocalTranscriptResult)
    assert result.source_path == full_file
    assert result.title == "Inspect Suzent Packaging"
    assert result.cwd == "D:\\workspace\\suzent"
    assert result.updated_at == "2026-12-21T10:00:04Z"

    assert len(result.messages) == 2
    assert result.messages[0] == {
        "role": "user",
        "content": "Inspect pyproject.toml",
        "timestamp": "2026-12-21T10:00:00Z",
    }
    assistant = result.messages[1]
    assert assistant["role"] == "assistant"
    assert assistant["model"] == "acp/antigravity"
    assert assistant["content"] == "The project name is suzent."
    parts = assistant["parts"]
    assert parts[0] == {
        "type": "reasoning",
        "text": "Reading pyproject.toml and checking git status.",
    }
    assert parts[1]["type"] == "tool"
    assert parts[1]["toolName"] == "read_file"
    assert json.loads(parts[1]["args"]) == {
        "Path": "D:\\workspace\\suzent\\pyproject.toml"
    }
    assert parts[1]["output"] == "[project]\nname = 'suzent'"
    assert parts[1]["state"] == "output-available"
    assert "outcome" not in parts[1]

    assert parts[2]["type"] == "tool"
    assert parts[2]["toolName"] == "run_command"
    assert parts[2]["output"] == "Command exited with code 1."
    assert parts[2]["outcome"] == "failed"
    assert parts[3] == {"type": "text", "text": "The project name is suzent."}

    # Alias agent ids also resolve to the local transcript
    alias_res = load_local_agent_transcript(
        "antigravity-acp", "ag-sess-99", home=tmp_path
    )
    assert alias_res is not None
    assert alias_res.source_path == full_file
