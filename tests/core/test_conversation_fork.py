from pathlib import Path

import pytest
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)

from suzent.core.agent_serializer import deserialize_state, serialize_state
from suzent.core.fork import (
    _agent_state_at_display_point,
    _validate_assistant_message_boundary,
    fork_chat,
)
from suzent.database import ChatDatabase


def test_agent_state_can_branch_at_any_assistant_message():
    history = [
        ModelRequest(parts=[UserPromptPart(content="first question")]),
        ModelResponse(parts=[TextPart(content="first answer")]),
        ModelRequest(parts=[UserPromptPart(content="second question")]),
        ModelResponse(parts=[TextPart(content="second answer")]),
    ]
    display_messages = [
        {"role": "user", "content": "first question"},
        {"role": "assistant", "content": "first answer"},
        {"role": "user", "content": "second question"},
        {"role": "assistant", "content": "second answer"},
    ]

    branch_state = _agent_state_at_display_point(
        serialize_state(history, model_id="test-model"),
        display_messages,
        message_index=2,
    )

    restored = deserialize_state(branch_state)
    assert restored is not None
    assert restored["model_id"] == "test-model"
    assert len(restored["message_history"]) == 2
    assert isinstance(restored["message_history"][-1], ModelResponse)


def test_agent_state_falls_back_to_visible_conversation():
    display_messages = [
        {"role": "user", "content": "question"},
        {
            "role": "assistant",
            "content": "rendered content",
            "parts": [
                {"type": "reasoning", "text": "private reasoning"},
                {"type": "text", "text": "visible answer"},
            ],
        },
    ]

    branch_state = _agent_state_at_display_point(
        None, display_messages, message_index=2
    )

    restored = deserialize_state(branch_state)
    assert restored is not None
    history = restored["message_history"]
    assert len(history) == 2
    assert history[-1].parts[0].content == "visible answer"


def test_raw_branch_point_accepts_only_merged_assistant_boundaries():
    messages = [
        {"role": "user", "content": "question"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": "call-1"}],
        },
        {"role": "tool", "tool_call_id": "call-1", "content": "result"},
        {"role": "assistant", "content": "final answer"},
        {"role": "user", "content": "next question"},
        {"role": "assistant", "content": "next answer"},
    ]

    _validate_assistant_message_boundary(messages, message_index=4)
    _validate_assistant_message_boundary(messages, message_index=6)
    with pytest.raises(ValueError, match="assistant message"):
        _validate_assistant_message_boundary(messages, message_index=2)


def test_fork_chat_branches_history_without_changing_workspace(
    temp_db: ChatDatabase,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history = [
        ModelRequest(parts=[UserPromptPart(content="first question")]),
        ModelResponse(parts=[TextPart(content="first answer")]),
        ModelRequest(parts=[UserPromptPart(content="second question")]),
        ModelResponse(parts=[TextPart(content="second answer")]),
    ]
    display_messages = [
        {"role": "user", "content": "first question"},
        {"role": "assistant", "content": "first answer"},
        {"role": "user", "content": "second question"},
        {"role": "assistant", "content": "second answer"},
    ]
    source_id = temp_db.create_chat(
        "Original",
        {},
        display_messages,
        agent_state=serialize_state(history),
        working_directory=str(tmp_path),
    )
    workspace_file = tmp_path / "current.txt"
    workspace_file.write_text("current workspace", encoding="utf-8")

    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    monkeypatch.setattr(
        "suzent.config.CONFIG.sandbox_data_path",
        str(tmp_path / "sandbox"),
    )

    branch_id, restored_files = fork_chat(source_id, message_index=2)

    branch = temp_db.get_chat(branch_id)
    assert branch is not None
    assert branch.messages == display_messages[:2]
    assert branch.config["forked_from_chat_id"] == source_id
    assert branch.config["forked_from_chat_title"] == "Original"
    assert branch.config["forked_from_message_index"] == 2
    branch_state = deserialize_state(branch.agent_state)
    assert branch_state is not None
    assert len(branch_state["message_history"]) == 2
    assert restored_files == []
    assert workspace_file.read_text(encoding="utf-8") == "current workspace"


def test_fork_chat_uses_raw_boundary_for_merged_tool_activity(
    temp_db: ChatDatabase,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    messages = [
        {"role": "user", "content": "question"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": "call-1"}],
        },
        {"role": "tool", "tool_call_id": "call-1", "content": "result"},
        {"role": "assistant", "content": "final answer"},
        {"role": "user", "content": "later question"},
        {"role": "assistant", "content": "later answer"},
    ]
    source_id = temp_db.create_chat("Original", {}, messages)
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    monkeypatch.setattr(
        "suzent.config.CONFIG.sandbox_data_path",
        str(tmp_path / "sandbox"),
    )

    branch_id, _ = fork_chat(source_id, message_index=4)

    branch = temp_db.get_chat(branch_id)
    assert branch is not None
    assert branch.messages == messages[:4]
    assert branch.config["forked_from_message_index"] == 4


@pytest.mark.parametrize("tagged", [False, True])
def test_run_display_fork_keeps_tool_result_and_final_answer(tagged: bool) -> None:
    from pydantic_ai.messages import ToolCallPart, ToolReturnPart

    history = [
        ModelRequest(parts=[UserPromptPart(content="question")]),
        ModelResponse(parts=[ToolCallPart("read_file", {}, "call-1")]),
        ModelRequest(parts=[ToolReturnPart("read_file", "file contents", "call-1")]),
        ModelResponse(
            parts=[TextPart(content="final answer")],
            metadata={"suzent_display_run_id": "run-1"} if tagged else None,
        ),
        ModelRequest(parts=[UserPromptPart(content="later question")]),
        ModelResponse(parts=[TextPart(content="later answer")]),
    ]
    rows = [
        {"role": "user", "content": "question"},
        {
            "role": "assistant",
            "content": "final answer",
            "_streaming_run_id": "run-1",
            "parts": [
                {"type": "tool", "toolCallId": "call-1"},
                {"type": "text", "text": "final answer"},
            ],
        },
        {"role": "user", "content": "later question"},
        {"role": "assistant", "content": "later answer", "_streaming_run_id": "run-2"},
    ]
    state = deserialize_state(
        _agent_state_at_display_point(
            serialize_state(history, model_id="test"), rows, 2
        )
    )
    assert state["model_id"] == "test"
    restored = state["message_history"]
    assert len(restored) == 4
    assert restored[2].parts[0].content == "file contents"
    assert restored[-1].parts[0].content == "final answer"


def test_fork_at_removed_run_does_not_take_later_compacted_context() -> None:
    history = [
        ModelRequest(parts=[UserPromptPart(content="later question")]),
        ModelResponse(
            parts=[TextPart(content="later answer")],
            metadata={"suzent_display_run_id": "run-2"},
        ),
    ]
    rows = [
        {"role": "user", "content": "original question"},
        {
            "role": "assistant",
            "content": "original answer",
            "_streaming_run_id": "run-1",
        },
    ]
    state = deserialize_state(
        _agent_state_at_display_point(serialize_state(history), rows, 2)
    )
    assert state["message_history"][-1].parts[0].content == "original answer"


def test_fork_chat_uses_single_read_and_single_create_chat(
    temp_db: ChatDatabase,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history = [
        ModelRequest(parts=[UserPromptPart(content="q1")]),
        ModelResponse(parts=[TextPart(content="a1")]),
        ModelRequest(parts=[UserPromptPart(content="q2")]),
        ModelResponse(parts=[TextPart(content="a2")]),
    ]
    display_messages = [
        {"role": "user", "content": "q1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "q2"},
        {"role": "assistant", "content": "a2"},
    ]
    source_id = temp_db.create_chat(
        "Source Chat",
        {
            "model": "openai/gpt-5",
            "tools": ["read_file"],
            "heartbeat_enabled": True,
            "unread_count": 3,
            "worktree_path": "/tmp/wt",
            "acp_session_id": "old-acp",
        },
        display_messages,
        agent_state=serialize_state(history, model_id="openai/gpt-5"),
        working_directory=str(tmp_path),
    )

    calls: dict[str, list] = {
        "get_chat": [],
        "create_chat": [],
        "update_chat": [],
        "rewrite_chat_messages": [],
        "clone_chat_to_point": [],
    }
    orig_get_chat = temp_db.get_chat
    orig_create_chat = temp_db.create_chat

    def spy_get_chat(chat_id, **kwargs):
        calls["get_chat"].append((chat_id, kwargs))
        return orig_get_chat(chat_id, **kwargs)

    def spy_create_chat(*args, **kwargs):
        calls["create_chat"].append((args, kwargs))
        return orig_create_chat(*args, **kwargs)

    def fail_call(name):
        def _inner(*args, **kwargs):
            calls[name].append((args, kwargs))
            raise AssertionError(f"{name} should not be called by fork_chat")

        return _inner

    monkeypatch.setattr(temp_db, "get_chat", spy_get_chat)
    monkeypatch.setattr(temp_db, "create_chat", spy_create_chat)
    monkeypatch.setattr(temp_db, "update_chat", fail_call("update_chat"))
    monkeypatch.setattr(
        temp_db, "rewrite_chat_messages", fail_call("rewrite_chat_messages")
    )
    monkeypatch.setattr(
        temp_db, "clone_chat_to_point", fail_call("clone_chat_to_point")
    )
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)

    branch_id, restored = fork_chat(
        source_id,
        message_index=2,
        target_model="anthropic/claude-4",
    )

    assert restored == []
    assert len(calls["get_chat"]) == 1
    assert calls["get_chat"][0] == (source_id, {"copy_messages": False})
    assert len(calls["create_chat"]) == 1
    assert calls["update_chat"] == []
    assert calls["rewrite_chat_messages"] == []
    assert calls["clone_chat_to_point"] == []

    branch = orig_get_chat(branch_id)
    assert branch is not None
    assert branch.title == "Source Chat (fork)"
    assert branch.messages == display_messages[:2]
    assert branch.config["model"] == "anthropic/claude-4"
    assert branch.config["tools"] == ["read_file"]
    assert "heartbeat_enabled" not in branch.config
    assert "unread_count" not in branch.config
    assert "worktree_path" not in branch.config
    assert "acp_session_id" not in branch.config
    assert branch.config["forked_from_chat_id"] == source_id
    assert branch.config["forked_from_chat_title"] == "Source Chat"
    assert branch.config["forked_from_message_index"] == 2
    state = deserialize_state(branch.agent_state)
    assert state is not None
    assert len(state["message_history"]) == 2


def test_fork_chat_reuses_agent_state_zero_parse_at_end_boundary(
    temp_db: ChatDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    history = [
        ModelRequest(parts=[UserPromptPart(content="q1")]),
        ModelResponse(parts=[TextPart(content="a1")]),
    ]
    raw_state = serialize_state(history, model_id="m1")
    display_messages = [
        {"role": "user", "content": "q1"},
        {"role": "assistant", "content": "a1"},
    ]
    source_id = temp_db.create_chat(
        "End Fork", {}, display_messages, agent_state=raw_state
    )
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    monkeypatch.setattr(
        "suzent.core.fork._agent_state_at_display_point",
        lambda *_a, **_kw: (_ for _ in ()).throw(
            AssertionError("should reuse agent_state without parsing at end boundary")
        ),
    )

    branch_id, _ = fork_chat(source_id, message_index=2)
    branch = temp_db.get_chat(branch_id)
    assert branch is not None
    assert branch.agent_state == raw_state

    # Boundary validation still applies when last message is not an assistant message
    user_ending_id = temp_db.create_chat(
        "User End",
        {},
        [
            {"role": "user", "content": "q1"},
            {"role": "assistant", "content": "a1"},
            {"role": "user", "content": "dangling"},
        ],
        agent_state=raw_state,
    )
    with pytest.raises(ValueError, match="assistant message"):
        fork_chat(user_ending_id, message_index=3)


def test_v3_fast_slice_skips_pydantic_and_matches_legacy_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pydantic_ai.messages import ToolCallPart, ToolReturnPart
    from suzent.core import fork as fork_mod
    from suzent.core.context_compressor import COMPACTION_SUMMARY_RESPONSE_MARKER

    scenarios = [
        # 1. Plain assistant counting without run IDs
        (
            [
                ModelRequest(parts=[UserPromptPart(content="q1")]),
                ModelResponse(parts=[TextPart(content="a1")]),
                ModelRequest(parts=[UserPromptPart(content="q2")]),
                ModelResponse(parts=[TextPart(content="a2")]),
            ],
            [
                {"role": "user", "content": "q1"},
                {"role": "assistant", "content": "a1"},
                {"role": "user", "content": "q2"},
                {"role": "assistant", "content": "a2"},
            ],
            2,
        ),
        # 2. Tagged suzent_display_run_id
        (
            [
                ModelRequest(parts=[UserPromptPart(content="q1")]),
                ModelResponse(
                    parts=[ToolCallPart("read_file", {"path": "x"}, "tc-1")],
                    metadata={"suzent_display_run_id": "run-1"},
                ),
                ModelRequest(parts=[ToolReturnPart("read_file", "ok", "tc-1")]),
                ModelResponse(
                    parts=[TextPart(content="a1")],
                    metadata={"suzent_display_run_id": "run-1"},
                ),
                ModelRequest(parts=[UserPromptPart(content="q2")]),
                ModelResponse(
                    parts=[TextPart(content="a2")],
                    metadata={"suzent_display_run_id": "run-2"},
                ),
            ],
            [
                {"role": "user", "content": "q1"},
                {"role": "assistant", "content": "a1", "_streaming_run_id": "run-1"},
                {"role": "user", "content": "q2"},
                {"role": "assistant", "content": "a2", "_streaming_run_id": "run-2"},
            ],
            2,
        ),
        # 3. Untagged run_id matched via toolCallId
        (
            [
                ModelRequest(parts=[UserPromptPart(content="q1")]),
                ModelResponse(parts=[ToolCallPart("read_file", {}, "tc-9")]),
                ModelRequest(parts=[ToolReturnPart("read_file", "body", "tc-9")]),
                ModelResponse(parts=[TextPart(content="a1")]),
                ModelRequest(parts=[UserPromptPart(content="q2")]),
                ModelResponse(parts=[TextPart(content="a2")]),
            ],
            [
                {"role": "user", "content": "q1"},
                {
                    "role": "assistant",
                    "content": "a1",
                    "_streaming_run_id": "run-1",
                    "parts": [
                        {"type": "tool", "toolCallId": "tc-9", "toolName": "read_file"},
                        {"type": "text", "text": "a1"},
                    ],
                },
                {"role": "user", "content": "q2"},
                {"role": "assistant", "content": "a2", "_streaming_run_id": "run-2"},
            ],
            2,
        ),
        # 4. Compaction marker forces display fallback
        (
            [
                ModelRequest(parts=[UserPromptPart(content="q1")]),
                ModelResponse(
                    parts=[
                        TextPart(content=f"{COMPACTION_SUMMARY_RESPONSE_MARKER}\nsum")
                    ]
                ),
                ModelRequest(parts=[UserPromptPart(content="q2")]),
                ModelResponse(parts=[TextPart(content="a2")]),
            ],
            [
                {"role": "user", "content": "q1"},
                {"role": "assistant", "content": "a1"},
                {"role": "user", "content": "q2"},
                {"role": "assistant", "content": "a2"},
            ],
            2,
        ),
        # 5. Mixed _streaming_run_id forces display fallback
        (
            [
                ModelRequest(parts=[UserPromptPart(content="q1")]),
                ModelResponse(parts=[TextPart(content="a1")]),
                ModelRequest(parts=[UserPromptPart(content="q2")]),
                ModelResponse(parts=[TextPart(content="a2")]),
            ],
            [
                {"role": "user", "content": "q1"},
                {"role": "assistant", "content": "a1", "_streaming_run_id": "run-1"},
                {"role": "user", "content": "q2"},
                {"role": "assistant", "content": "a2"},
            ],
            4,
        ),
    ]

    for history, display_messages, message_index in scenarios:
        raw_bytes = serialize_state(history, model_id="m-eq", tool_names=["read_file"])

        # Compute legacy Pydantic path by temporarily disabling the v3 fast path
        with monkeypatch.context() as mp:
            mp.setattr(
                fork_mod,
                "_slice_v3_agent_state",
                lambda *_a, **_kw: fork_mod._NOT_V3,
            )
            legacy_bytes = _agent_state_at_display_point(
                raw_bytes, display_messages, message_index
            )

        # Compute v3 fast path while asserting deserialize_state is NEVER called
        with monkeypatch.context() as mp:
            mp.setattr(
                "suzent.core.agent_serializer.deserialize_state",
                lambda *_a, **_kw: (_ for _ in ()).throw(
                    AssertionError("v3 fast path must not call deserialize_state")
                ),
            )
            fast_bytes = _agent_state_at_display_point(
                raw_bytes, display_messages, message_index
            )

        legacy_restored = deserialize_state(legacy_bytes)
        fast_restored = deserialize_state(fast_bytes)
        assert fast_restored is not None and legacy_restored is not None
        assert fast_restored["model_id"] == legacy_restored["model_id"]
        assert fast_restored["tool_names"] == legacy_restored["tool_names"]
        assert len(fast_restored["message_history"]) == len(
            legacy_restored["message_history"]
        )
        for fast_msg, legacy_msg in zip(
            fast_restored["message_history"], legacy_restored["message_history"]
        ):
            assert type(fast_msg) is type(legacy_msg)
            assert [getattr(p, "content", None) for p in fast_msg.parts] == [
                getattr(p, "content", None) for p in legacy_msg.parts
            ]


def test_non_v3_agent_state_falls_back_gracefully() -> None:
    display_messages = [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "world"},
    ]
    v2_bytes = b'{"version": 2, "steps": []}'
    result = _agent_state_at_display_point(v2_bytes, display_messages, message_index=2)
    restored = deserialize_state(result)
    assert restored is not None
    assert restored["message_history"][-1].parts[0].content == "world"

    corrupt_bytes = b"not-json-at-all"
    result2 = _agent_state_at_display_point(
        corrupt_bytes, display_messages, message_index=2
    )
    restored2 = deserialize_state(result2)
    assert restored2 is not None
    assert restored2["message_history"][-1].parts[0].content == "world"
