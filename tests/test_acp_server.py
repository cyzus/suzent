"""Tests for serving Suzent as an ACP agent (``suzent acp``).

The backend is faked so these exercise the protocol translation itself: the
handshake, cwd binding, SSE-to-session/update mapping, headless approval,
and cancellation.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from suzent.acp.server import (
    ACPAgentServer,
    PROTOCOL_VERSION,
    SESSION_MARKER,
    WORKSPACE_MOUNT,
    TurnTranslator,
    _prompt_parts,
    tool_kind,
)


@pytest.fixture(autouse=True)
def numbered_sessions(monkeypatch):
    """Sessions are numbered chat-1, chat-2, ... so tests can name them."""
    count = iter(range(1, 1000))
    monkeypatch.setattr(
        "suzent.acp.server._new_session_id", lambda: f"chat-{next(count)}"
    )


def sse(event: dict[str, Any]) -> bytes:
    return f"data: {json.dumps(event)}\n\n".encode()


class FakeBackend:
    """Records what the ACP layer asked the backend to do."""

    def __init__(self, turns: list[list[bytes]], *, sandbox: bool = True):
        self.turns = turns
        self._sandbox = sandbox
        self.created: list[tuple[str, dict[str, Any]]] = []
        self.payloads: list[dict[str, Any]] = []
        self.stopped: list[str] = []
        self.chats: dict[str, dict[str, Any]] = {}

    async def sandbox_enabled(self) -> bool:
        return self._sandbox

    async def create_chat(
        self, title: str, config: dict[str, Any], chat_id: str | None = None
    ) -> str:
        chat_id = chat_id or f"chat-{len(self.created) + 1}"
        self.created.append((title, config))
        self.chats[chat_id] = {"id": chat_id, "config": config, "messages": []}
        return chat_id

    async def get_chat(self, chat_id: str) -> dict[str, Any] | None:
        return self.chats.get(chat_id)

    async def stream_turn(self, payload: dict[str, Any]):
        self.payloads.append(payload)
        for chunk in self.turns.pop(0) if self.turns else []:
            yield chunk

    async def stop_turn(self, chat_id: str) -> None:
        self.stopped.append(chat_id)

    async def aclose(self) -> None:
        return None


class Wire:
    """Collects everything the server sends to the client."""

    def __init__(self):
        self.sent: list[dict[str, Any]] = []

    async def __call__(self, message: dict[str, Any]) -> None:
        self.sent.append(message)

    def updates(self) -> list[dict[str, Any]]:
        return [
            m["params"]["update"]
            for m in self.sent
            if m.get("method") == "session/update"
        ]

    def result(self, message_id: int) -> Any:
        for message in self.sent:
            if message.get("id") == message_id and "result" in message:
                return message["result"]
        return None

    def error(self, message_id: int) -> dict[str, Any] | None:
        for message in self.sent:
            if message.get("id") == message_id and "error" in message:
                return message["error"]
        return None


def request(message_id: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": message_id, "method": method, "params": params}


# ── handshake and session binding ─────────────────────────────────────────────


@pytest.mark.asyncio
async def test_initialize_advertises_v1_and_resume(tmp_path):
    wire = Wire()
    server = ACPAgentServer(FakeBackend([]), wire)

    await server.dispatch(request(1, "initialize", {"clientCapabilities": {}}))

    result = wire.result(1)
    assert result["protocolVersion"] == PROTOCOL_VERSION
    assert result["agentCapabilities"]["loadSession"] is True
    assert result["agentInfo"]["name"] == "suzent"


@pytest.mark.asyncio
async def test_session_new_binds_the_client_cwd_as_a_mount(tmp_path):
    backend = FakeBackend([], sandbox=True)
    wire = Wire()
    server = ACPAgentServer(backend, wire)

    await server.dispatch(request(1, "initialize", {}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))

    assert wire.result(2) == {"sessionId": "chat-1"}
    await server.dispatch(
        request(
            3,
            "session/prompt",
            {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "hi"}]},
        )
    )
    await server.drain()
    _title, config = backend.created[0]
    assert config["sandbox_volumes"] == [f"{tmp_path.resolve()}:{WORKSPACE_MOUNT}"]
    # Sandbox turns run in the container, so the agent's cwd is the mount point.
    assert config["cwd"] == WORKSPACE_MOUNT
    assert config[SESSION_MARKER]["cwd"] == str(tmp_path.resolve())


@pytest.mark.asyncio
async def test_host_mode_session_uses_the_real_directory_as_cwd(tmp_path):
    backend = FakeBackend([], sandbox=False)
    server = ACPAgentServer(backend, Wire())

    await server.dispatch(request(1, "initialize", {}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))
    await server.dispatch(
        request(
            3,
            "session/prompt",
            {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "hi"}]},
        )
    )
    await server.drain()

    _title, config = backend.created[0]
    assert config["cwd"] == str(tmp_path.resolve())


@pytest.mark.asyncio
async def test_a_session_gets_its_chat_only_when_first_prompted(tmp_path):
    backend = FakeBackend([[], []])
    wire = Wire()
    server = ACPAgentServer(backend, wire)

    await server.dispatch(request(1, "initialize", {}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))
    await server.dispatch(
        request(3, "session/load", {"sessionId": "chat-1", "cwd": str(tmp_path)})
    )
    # Opening (and reopening) a session that is never prompted leaves no chat.
    assert backend.created == []
    assert wire.error(3) is None

    for message_id in (4, 5):
        await server.dispatch(
            request(
                message_id,
                "session/prompt",
                {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "hi"}]},
            )
        )
        await server.drain()
    assert [title for title, _config in backend.created] == [tmp_path.resolve().name]
    assert backend.created[0][1]["chat_source"] == {
        "kind": "editor",
        "group": "ACP client",
        "group_id": "",
    }
    assert list(backend.chats) == ["chat-1"]
    assert [payload["chat_id"] for payload in backend.payloads] == ["chat-1"] * 2


@pytest.mark.asyncio
async def test_session_new_rejects_a_relative_cwd():
    wire = Wire()
    server = ACPAgentServer(FakeBackend([]), wire)

    await server.dispatch(request(1, "session/new", {"cwd": "relative/dir"}))

    assert "not absolute" in wire.error(1)["message"]


@pytest.mark.asyncio
async def test_session_load_refuses_a_chat_this_surface_did_not_create(tmp_path):
    backend = FakeBackend([])
    backend.chats["local-chat"] = {"id": "local-chat", "config": {}, "messages": []}
    wire = Wire()
    server = ACPAgentServer(backend, wire)

    await server.dispatch(request(1, "session/load", {"sessionId": "local-chat"}))

    assert "not an ACP session" in wire.error(1)["message"]


@pytest.mark.asyncio
async def test_session_load_replays_history(tmp_path):
    backend = FakeBackend([])
    wire = Wire()
    server = ACPAgentServer(backend, wire)
    await server.dispatch(request(1, "initialize", {}))
    backend.chats["chat-1"] = {
        "id": "chat-1",
        "config": {SESSION_MARKER: {"cwd": str(tmp_path)}},
        "messages": [],
    }
    backend.chats["chat-1"]["messages"] = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ]

    await server.dispatch(
        request(3, "session/load", {"sessionId": "chat-1", "cwd": str(tmp_path)})
    )

    kinds = [u["sessionUpdate"] for u in wire.updates()]
    assert kinds == ["user_message_chunk", "agent_message_chunk"]
    assert wire.error(3) is None


# ── one turn ──────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_prompt_streams_text_and_tool_calls(tmp_path):
    backend = FakeBackend(
        [
            [
                sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "Look"}),
                sse({"type": "THINKING_TEXT_MESSAGE_CONTENT", "delta": "hmm"}),
                sse(
                    {
                        "type": "TOOL_CALL_START",
                        "toolCallId": "t1",
                        "toolCallName": "read_file",
                    }
                ),
                sse(
                    {
                        "type": "TOOL_CALL_ARGS",
                        "toolCallId": "t1",
                        "delta": '{"path": "a.py"}',
                    }
                ),
                sse({"type": "TOOL_CALL_END", "toolCallId": "t1"}),
                sse(
                    {
                        "type": "TOOL_CALL_RESULT",
                        "toolCallId": "t1",
                        "content": "print(1)",
                    }
                ),
                sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "ing"}),
                sse({"type": "AGENT_FINISHED"}),
            ]
        ]
    )
    wire = Wire()
    server = ACPAgentServer(backend, wire)
    await server.dispatch(request(1, "initialize", {}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))

    await server.dispatch(
        request(
            3,
            "session/prompt",
            {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "read a.py"}]},
        )
    )
    await server.drain()

    assert wire.result(3) == {"stopReason": "end_turn"}
    updates = wire.updates()
    assert updates[0] == {
        "sessionUpdate": "agent_message_chunk",
        "content": {"type": "text", "text": "Look"},
    }
    assert updates[1]["sessionUpdate"] == "agent_thought_chunk"
    assert updates[2] == {
        "sessionUpdate": "tool_call",
        "toolCallId": "t1",
        "title": "read_file",
        "kind": "read",
        "status": "in_progress",
    }
    assert updates[3]["rawInput"] == {"path": "a.py"}
    assert updates[4]["status"] == "completed"
    assert updates[4]["content"][0]["content"]["text"] == "print(1)"
    # The turn text is what the backend streamed, and only the client's config
    # binding rides along with it.
    assert backend.payloads[0]["message"] == "read a.py"
    assert backend.payloads[0]["chat_id"] == "chat-1"


@pytest.mark.asyncio
async def test_prompt_reports_a_backend_run_error(tmp_path):
    backend = FakeBackend([[sse({"type": "RUN_ERROR", "message": "model exploded"})]])
    wire = Wire()
    server = ACPAgentServer(backend, wire)
    await server.dispatch(request(1, "initialize", {}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))

    await server.dispatch(
        request(
            3,
            "session/prompt",
            {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "go"}]},
        )
    )
    await server.drain()

    assert wire.error(3)["message"] == "model exploded"


@pytest.mark.asyncio
async def test_prompt_on_an_unknown_session_is_an_error():
    wire = Wire()
    server = ACPAgentServer(FakeBackend([]), wire)

    await server.dispatch(
        request(
            1,
            "session/prompt",
            {"sessionId": "nope", "prompt": [{"type": "text", "text": "go"}]},
        )
    )
    await server.drain()

    assert "no such session" in wire.error(1)["message"]


# ── approvals ─────────────────────────────────────────────────────────────────


APPROVAL_EVENT = {
    "type": "CUSTOM",
    "name": "tool_approval_request",
    "value": {
        "approvalId": "a1",
        "toolCallId": "t1",
        "toolName": "run_command",
        "args": {"content": "git status"},
        "decision": {
            "actions": [
                {
                    "id": "allow_once",
                    "label": "Allow",
                    "behavior": "allow",
                    "scope": "once",
                },
                {
                    "id": "allow_global",
                    "label": "Always allow all git …",
                    "behavior": "allow",
                    "scope": "global",
                },
                {
                    "id": "reject",
                    "label": "Reject",
                    "behavior": "deny",
                    "scope": "once",
                },
            ]
        },
    },
}


def suspended_then_finished() -> list[list[bytes]]:
    return [
        [
            sse(
                {
                    "type": "TOOL_CALL_START",
                    "toolCallId": "t1",
                    "toolCallName": "run_command",
                }
            ),
            sse(APPROVAL_EVENT),
        ],
        [
            sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "done"}),
        ],
    ]


@pytest.mark.parametrize(
    ("mode", "expected"),
    [("default", "auto"), ("auto", "auto"), ("full_access", "full_access")],
)
async def test_legacy_approval_is_denied_without_asking_the_client(
    tmp_path, mode, expected
):
    backend = FakeBackend(suspended_then_finished())
    wire = Wire()
    server = ACPAgentServer(backend, wire, permission_mode=mode)
    await server.dispatch(request(1, "initialize", {}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))
    await server.dispatch(
        request(
            3,
            "session/prompt",
            {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "status"}]},
        )
    )
    await server.drain()

    assert wire.result(3) == {"stopReason": "end_turn"}
    assert all(msg.get("method") != "session/request_permission" for msg in wire.sent)
    assert backend.payloads[0]["config"]["permission_mode"] == expected
    assert backend.payloads[0]["config"]["interaction_profile"] == "headless"
    resume = backend.payloads[1]
    assert resume["message"] == ""
    assert resume["resume_approvals"] == [
        {
            "request_id": "a1",
            "tool_call_id": "t1",
            "approved": False,
            "feedback": "The ACP turn runs without human approval.",
        }
    ]


# ── cancellation ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_session_cancel_ends_the_turn_as_cancelled(tmp_path):
    wire = Wire()

    class SlowBackend(FakeBackend):
        async def stream_turn(self, payload):
            self.payloads.append(payload)
            yield sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "start"})
            # The client cancels between frames, which is the realistic case:
            # a stop lands while the model is still producing.
            await server.dispatch(
                {
                    "jsonrpc": "2.0",
                    "method": "session/cancel",
                    "params": {"sessionId": "chat-1"},
                }
            )
            yield sse({"type": "TEXT_MESSAGE_CONTENT", "delta": " more"})

    backend = SlowBackend([])
    server = ACPAgentServer(backend, wire)
    await server.dispatch(request(1, "initialize", {}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))

    await server.dispatch(
        request(
            3,
            "session/prompt",
            {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "go"}]},
        )
    )
    await server.drain()

    assert wire.result(3) == {"stopReason": "cancelled"}
    assert backend.stopped == ["chat-1"]
    texts = [u["content"]["text"] for u in wire.updates()]
    assert texts == ["start"]


@pytest.mark.asyncio
async def test_unknown_method_is_method_not_found():
    wire = Wire()
    server = ACPAgentServer(FakeBackend([]), wire)

    await server.dispatch(request(1, "session/teleport", {}))

    assert wire.error(1)["code"] == -32601


# ── translation units ─────────────────────────────────────────────────────────


def test_translator_handles_frames_split_across_chunks():
    translator = TurnTranslator()
    frame = sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "hello"})
    assert list(translator.feed(frame[:12])) == []
    items = list(translator.feed(frame[12:]))
    assert items[0].payload["content"]["text"] == "hello"


def test_replayed_tool_call_start_updates_instead_of_duplicating():
    translator = TurnTranslator()
    start = sse(
        {"type": "TOOL_CALL_START", "toolCallId": "t1", "toolCallName": "edit_file"}
    )
    first = list(translator.feed(start))
    second = list(translator.feed(start))
    assert first[0].payload["sessionUpdate"] == "tool_call"
    assert second[0].payload == {
        "sessionUpdate": "tool_call_update",
        "toolCallId": "t1",
        "status": "in_progress",
    }


def test_prompt_text_flattens_content_blocks():
    parts = _prompt_parts(
        [
            {"type": "text", "text": "fix"},
            {"type": "resource_link", "uri": "file:///a.py"},
            {
                "type": "resource",
                "resource": {"uri": "file:///b.py", "text": "x = 1"},
            },
        ]
    )
    assert parts.text == "fix\n\n@file:///a.py\n\nfile:///b.py\nx = 1"
    assert parts.context == []


def test_blocks_for_the_model_alone_are_kept_off_the_message():
    parts = _prompt_parts(
        [
            {
                "type": "text",
                "text": "<context>room</context>\n\nREQUEST from ann:\n",
                "annotations": {"audience": ["assistant"]},
            },
            {"type": "text", "text": "rename the file"},
            {
                "type": "text",
                "text": "\n\nReply PASS if nothing to add.",
                "annotations": {"audience": ["assistant"]},
            },
            {
                "type": "text",
                "text": "shown to both",
                "annotations": {"audience": ["user", "assistant"]},
            },
        ]
    )
    assert parts.text == "rename the file\n\nshown to both"
    assert parts.context == [
        "<context>room</context>\n\nREQUEST from ann:",
        "Reply PASS if nothing to add.",
    ]


def test_a_prompt_with_only_model_blocks_is_shown_whole():
    parts = _prompt_parts(
        [
            {
                "type": "text",
                "text": "background",
                "annotations": {"audience": ["assistant"]},
            }
        ]
    )
    assert parts.text == "background"
    assert parts.context == []


def test_tool_kinds_cover_the_common_tools():
    assert tool_kind("read_file") == "read"
    assert tool_kind("edit_file") == "edit"
    assert tool_kind("run_command") == "execute"
    assert tool_kind("web_search") == "fetch"
    assert tool_kind("summon_daemon") == "other"


@pytest.mark.parametrize(
    "marker", ["[[cite:t0_src_1]]", "\ue200cite\ue202t0_src_1\ue201"]
)
async def test_acp_renders_streamed_citations(marker):
    frames = [sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "Found it."})]
    frames.extend(
        sse({"type": "TEXT_MESSAGE_CONTENT", "delta": char}) for char in marker
    )
    frames.append(
        sse(
            {
                "type": "CUSTOM",
                "name": "citation_sources",
                "value": {
                    "sources": [
                        {
                            "id": "t0_src_1",
                            "title": "Docs",
                            "url": "https://example.com",
                        }
                    ]
                },
            }
        )
    )
    translator = TurnTranslator()
    updates = [item for frame in frames for item in translator.feed(frame)]
    updates.extend(translator.finish())
    text = "".join(item.payload["content"]["text"] for item in updates)
    assert text == "Found it. [1]\n\nSources:\n[1] Docs — https://example.com"
    assert list(translator.finish()) == []


def test_acp_hides_incomplete_citation():
    translator = TurnTranslator()
    updates = list(
        translator.feed(
            sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "Answer[[cite:t0_"})
        )
    )
    updates.extend(translator.finish())
    assert "".join(item.payload["content"]["text"] for item in updates) == "Answer"


async def test_citations_survive_approval_resume(tmp_path):
    turns = suspended_then_finished()
    turns[0].insert(
        0,
        sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "First [[cite:t0_src_1]]."}),
    )
    turns[0].insert(
        0,
        sse(
            {
                "type": "CUSTOM",
                "name": "citation_sources",
                "value": {"sources": [{"id": "t0_src_1", "title": "First source"}]},
            }
        ),
    )
    turns[1] = [
        sse(
            {
                "type": "CUSTOM",
                "name": "citation_sources",
                "value": {"sources": [{"id": "t0_src_2", "title": "Second source"}]},
            }
        ),
        sse({"type": "TEXT_MESSAGE_CONTENT", "delta": " Second [[cite:t0_src_2]]."}),
    ]
    wire = Wire()
    server = ACPAgentServer(FakeBackend(turns), wire)

    await server.dispatch(request(1, "initialize", {}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))
    await server.dispatch(
        request(
            3,
            "session/prompt",
            {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "status"}]},
        )
    )
    await server.drain()
    assert wire.result(3) == {"stopReason": "end_turn"}
    text = "".join(
        update["content"]["text"]
        for update in wire.updates()
        if update["sessionUpdate"] == "agent_message_chunk"
    )
    assert text == (
        "First [1]. Second [2].\n\nSources:\n[1] First source\n[2] Second source"
    )


@pytest.mark.asyncio
async def test_acp_resolves_cross_turn_citations(tmp_path):
    turns = [
        [
            sse(
                {
                    "type": "CUSTOM",
                    "name": "citation_sources",
                    "value": {
                        "sources": [
                            {
                                "id": "t10_src_70",
                                "title": "Turn 10 Doc",
                                "url": "https://example.com/10",
                            }
                        ]
                    },
                }
            ),
            sse(
                {
                    "type": "TEXT_MESSAGE_CONTENT",
                    "delta": "Initial\ue200cite\ue202t10_src_70\ue201.",
                }
            ),
        ],
        [
            sse(
                {
                    "type": "TEXT_MESSAGE_CONTENT",
                    "delta": "Follow-up\ue200cite\ue202t10_src_70\ue201.",
                }
            ),
        ],
    ]
    wire = Wire()
    server = ACPAgentServer(FakeBackend(turns), wire)

    await server.dispatch(request(1, "initialize", {}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))
    await server.dispatch(
        request(
            3,
            "session/prompt",
            {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "turn 1"}]},
        )
    )
    await server.drain()
    turn1_count = len(wire.updates())

    await server.dispatch(
        request(
            4,
            "session/prompt",
            {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "turn 2"}]},
        )
    )
    await server.drain()
    turn2_text = "".join(
        update["content"]["text"]
        for update in wire.updates()[turn1_count:]
        if update["sessionUpdate"] == "agent_message_chunk"
    )
    assert turn2_text == (
        "Follow-up [1].\n\nSources:\n[1] Turn 10 Doc — https://example.com/10"
    )


@pytest.mark.asyncio
async def test_acp_session_load_restores_historical_citation_sources(tmp_path):
    backend = FakeBackend(
        [
            [
                sse(
                    {
                        "type": "TEXT_MESSAGE_CONTENT",
                        "delta": "Still valid\ue200cite\ue202t10_src_70\ue201.",
                    }
                )
            ]
        ]
    )
    backend.chats["chat-loaded"] = {
        "id": "chat-loaded",
        "config": {SESSION_MARKER: {"cwd": str(tmp_path)}},
        "messages": [
            {"role": "user", "content": "search"},
            {
                "role": "assistant",
                "content": "Found\ue200cite\ue202t10_src_70\ue201.",
                "parts": [
                    {
                        "type": "citation-sources",
                        "citationSources": [
                            {
                                "id": "t10_src_70",
                                "title": "Loaded Doc",
                                "url": "https://example.com/loaded",
                            }
                        ],
                    }
                ],
            },
        ],
    }
    wire = Wire()
    server = ACPAgentServer(backend, wire)

    await server.dispatch(request(1, "initialize", {}))
    await server.dispatch(
        request(2, "session/load", {"sessionId": "chat-loaded", "cwd": str(tmp_path)})
    )
    replayed = [
        update["content"]["text"]
        for update in wire.updates()
        if update["sessionUpdate"] == "agent_message_chunk"
    ]
    assert replayed == [
        "Found [1].\n\nSources:\n[1] Loaded Doc — https://example.com/loaded"
    ]

    before_prompt = len(wire.updates())
    await server.dispatch(
        request(
            3,
            "session/prompt",
            {
                "sessionId": "chat-loaded",
                "prompt": [{"type": "text", "text": "remind me"}],
            },
        )
    )
    await server.drain()
    text = "".join(
        update["content"]["text"]
        for update in wire.updates()[before_prompt:]
        if update["sessionUpdate"] == "agent_message_chunk"
    )
    assert text == (
        "Still valid [1].\n\nSources:\n[1] Loaded Doc — https://example.com/loaded"
    )


@pytest.mark.asyncio
async def test_acp_code_examples_never_emit_source_unavailable(tmp_path):
    raw = (
        "Inline syntax: `\ue200cite\ue202t10_src_70\ue201` / "
        "`[[cite:t10_src_70]]` / `cite:t10_src_70`."
    )
    frames = [sse({"type": "TEXT_MESSAGE_CONTENT", "delta": ch}) for ch in raw]
    wire = Wire()
    server = ACPAgentServer(FakeBackend([frames]), wire)

    await server.dispatch(request(1, "initialize", {}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))
    await server.dispatch(
        request(
            3,
            "session/prompt",
            {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "explain"}]},
        )
    )
    await server.drain()
    text = "".join(
        update["content"]["text"]
        for update in wire.updates()
        if update["sessionUpdate"] == "agent_message_chunk"
    )
    assert "`[[cite:t10_src_70]]`" in text
    assert "`cite:t10_src_70`" in text
    assert "Source unavailable" not in text
    assert "\ue200" not in text


# ── the desktop sees the prompt ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_the_prompt_names_the_client_and_asks_for_a_live_stream(tmp_path):
    backend = FakeBackend([[sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "ok"})]])
    server = ACPAgentServer(backend, Wire())
    await server.dispatch(request(1, "initialize", {"clientInfo": {"name": "Zed"}}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))

    await server.dispatch(
        request(
            3,
            "session/prompt",
            {"sessionId": "chat-1", "prompt": [{"type": "text", "text": "hi"}]},
        )
    )
    await server.drain()

    [payload] = backend.payloads
    assert payload["origin"] == {"kind": "acp", "client": "Zed"}
    assert payload["protocol"] == 1
    assert isinstance(payload["client_run_token"], str)
    assert payload["client_run_token"]


def test_the_live_stream_envelopes_are_unwrapped_once_each():
    translator = TurnTranslator()
    frames = b"".join(
        [
            sse(
                {
                    "type": "STREAM_SNAPSHOT",
                    "run_id": "r",
                    "seq": 1,
                    "events": [{"type": "TEXT_MESSAGE_CONTENT", "delta": "Hel"}],
                }
            ),
            sse(
                {
                    "type": "STREAM_EVENT",
                    "run_id": "r",
                    "seq": 2,
                    "event": {"type": "TEXT_MESSAGE_CONTENT", "delta": "lo"},
                }
            ),
            sse({"type": "STREAM_END", "run_id": "r", "seq": 2, "persisted": True}),
        ]
    )

    texts = [item.payload["content"]["text"] for item in translator.feed(frames)]

    assert texts == ["Hel", "lo"]


@pytest.mark.asyncio
async def test_a_relayed_prompt_names_its_author_and_carries_its_background(
    tmp_path,
):
    backend = FakeBackend([[sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "ok"})]])
    server = ACPAgentServer(backend, Wire())
    await server.dispatch(request(1, "initialize", {"clientInfo": {"name": "enoxian"}}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))

    await server.dispatch(
        request(
            3,
            "session/prompt",
            {
                "sessionId": "chat-1",
                "prompt": [
                    {
                        "type": "text",
                        "text": "<context>members</context>\n\n",
                        "annotations": {"audience": ["assistant"]},
                    },
                    {"type": "text", "text": "summarize the notes"},
                ],
                "_meta": {
                    "com.enoxian/origin": {"author": "butter", "via": "suzent-vid"}
                },
            },
        )
    )
    await server.drain()

    [payload] = backend.payloads
    assert payload["message"] == "summarize the notes"
    assert payload["prompt_context"] == ["<context>members</context>"]
    assert payload["origin"] == {
        "kind": "acp",
        "client": "enoxian",
        "author": "butter",
        "via": "suzent-vid",
    }
    [(title, config)] = backend.created
    assert title == "suzent-vid"
    assert config["chat_source"] == {
        "kind": "circle",
        "group": "suzent-vid",
        "group_id": "",
    }


@pytest.mark.asyncio
async def test_an_unreadable_author_is_left_out(tmp_path):
    backend = FakeBackend([[sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "ok"})]])
    server = ACPAgentServer(backend, Wire())
    await server.dispatch(request(1, "initialize", {"clientInfo": {"name": "Zed"}}))
    await server.dispatch(request(2, "session/new", {"cwd": str(tmp_path)}))
    await server.dispatch(
        request(
            3,
            "session/prompt",
            {
                "sessionId": "chat-1",
                "prompt": [{"type": "text", "text": "hi"}],
                "_meta": {"com.enoxian/origin": {"author": "x\n" * 3}},
            },
        )
    )
    await server.drain()

    [payload] = backend.payloads
    assert payload["origin"] == {"kind": "acp", "client": "Zed"}
    assert "prompt_context" not in payload
