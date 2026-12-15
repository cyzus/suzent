"""Route tests for /acp/sessions: chat binding on create, scoping on list."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from suzent.routes import acp_routes


class _Request:
    """Minimal stand-in for a Starlette request body."""

    def __init__(self, payload: dict):
        self._payload = payload

    async def json(self) -> dict:
        return self._payload


class _ListRequest:
    """Minimal stand-in for a Starlette request with a query string."""

    def __init__(self, **params: str):
        self.query_params = params


def _managed(session_id: str = "sess-1"):
    managed = MagicMock()
    managed.session_id = session_id
    return managed


def _manager(session_id: str = "sess-1"):
    manager = MagicMock()
    manager.create = AsyncMock(return_value=_managed(session_id))
    return manager


def _body(response) -> dict:
    return json.loads(response.body)


@pytest.mark.asyncio
async def test_attaches_to_the_existing_chat_instead_of_creating_one(temp_db):
    """The chat picker already made a chat before the first send.

    Creating another one here is what put every ACP conversation in the
    sidebar twice — once as "New Chat" and once as "ACP Session".
    """
    chat_id = temp_db.create_chat("New Chat", {})
    before = len(temp_db.list_chats())

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=_manager()),
    ):
        response = await acp_routes.create_acp_session(
            _Request({"agent_id": "claude-code", "chat_id": chat_id})
        )

    assert response.status_code == 201
    assert _body(response)["chat_id"] == chat_id
    assert len(temp_db.list_chats()) == before, "a second chat was created"

    config = temp_db.get_chat(chat_id).config
    assert config["runtime"] == "acp"
    assert config["acp_agent_id"] == "claude-code"
    assert config["acp_session_id"] == "sess-1"


@pytest.mark.asyncio
async def test_still_creates_a_chat_when_the_caller_names_none(temp_db):
    before = len(temp_db.list_chats())

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=_manager("sess-2")),
    ):
        response = await acp_routes.create_acp_session(
            _Request({"agent_id": "claude-code"})
        )

    assert response.status_code == 201
    assert len(temp_db.list_chats()) == before + 1
    assert (
        temp_db.get_chat(_body(response)["chat_id"]).config["acp_session_id"]
        == "sess-2"
    )


@pytest.mark.asyncio
async def test_unknown_chat_id_is_rejected(temp_db):
    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=_manager()),
    ):
        response = await acp_routes.create_acp_session(
            _Request({"agent_id": "claude-code", "chat_id": "ghost"})
        )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_a_failed_handshake_does_not_delete_the_caller_s_chat(temp_db):
    """Only a chat this route created may be rolled back."""
    chat_id = temp_db.create_chat("New Chat", {})
    manager = MagicMock()
    manager.create = AsyncMock(side_effect=RuntimeError("agent not available"))

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
    ):
        response = await acp_routes.create_acp_session(
            _Request({"agent_id": "claude-code", "chat_id": chat_id})
        )

    assert response.status_code == 500
    assert temp_db.get_chat(chat_id) is not None, "the user's chat was deleted"


@pytest.mark.asyncio
async def test_a_failed_handshake_rolls_back_a_chat_this_route_created(temp_db):
    before = len(temp_db.list_chats())
    manager = MagicMock()
    manager.create = AsyncMock(side_effect=RuntimeError("agent not available"))

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
    ):
        response = await acp_routes.create_acp_session(
            _Request({"agent_id": "claude-code"})
        )

    assert response.status_code == 500
    assert len(temp_db.list_chats()) == before


@pytest.mark.asyncio
async def test_a_failed_handshake_leaves_the_caller_s_chat_on_its_own_runtime(temp_db):
    """A native chat must not be stranded on an agent that never answered.

    The route writes ``runtime: acp`` before the handshake, so without a
    rollback a single failed connect made the chat unusable for good.
    """
    chat_id = temp_db.create_chat("New Chat", {"model": "claude-opus-5"})
    manager = MagicMock()
    manager.create = AsyncMock(side_effect=RuntimeError("agent not available"))

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
    ):
        response = await acp_routes.create_acp_session(
            _Request({"agent_id": "claude-code", "chat_id": chat_id})
        )

    assert response.status_code == 500
    config = temp_db.get_chat(chat_id).config
    assert config.get("runtime") != "acp"
    assert "acp_agent_id" not in config
    assert config.get("model") == "claude-opus-5", "unrelated config was dropped"


def _acp_chats(db) -> None:
    db.create_chat("Codex chat", {"runtime": "acp", "acp_agent_id": "codex"})
    db.create_chat("Codex chat 2", {"runtime": "acp", "acp_agent_id": "codex"})
    db.create_chat("Hermes chat", {"runtime": "acp", "acp_agent_id": "hermes"})


@pytest.mark.asyncio
async def test_sessions_are_scoped_to_the_agent_that_asked(temp_db):
    """Without this, every agent card in settings showed the same total."""
    _acp_chats(temp_db)
    manager = MagicMock()
    manager.list_active.return_value = [
        {"chat_id": "a", "agent_id": "codex"},
        {"chat_id": "b", "agent_id": "hermes"},
    ]

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
    ):
        response = await acp_routes.list_acp_sessions(_ListRequest(agent_id="codex"))

    body = _body(response)
    assert [s["agent_id"] for s in body["sessions"]] == ["codex", "codex"]
    assert [a["agent_id"] for a in body["active"]] == ["codex"]


@pytest.mark.asyncio
async def test_sessions_without_an_agent_id_still_list_everything(temp_db):
    _acp_chats(temp_db)
    manager = MagicMock()
    manager.list_active.return_value = [{"chat_id": "a", "agent_id": "codex"}]

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
    ):
        response = await acp_routes.list_acp_sessions(_ListRequest())

    body = _body(response)
    assert len(body["sessions"]) == 3
    assert len(body["active"]) == 1


def test_discover_local_agent_sessions_scans_claude_and_codex(tmp_path):
    from suzent.acp.dialects import discover_local_agent_sessions

    # 1. Claude Code session in ~/.claude/projects/d--workspace-suzent
    claude_dir = tmp_path / ".claude" / "projects" / "d--workspace-suzent"
    claude_dir.mkdir(parents=True)
    claude_file = claude_dir / "sess-claude-1.jsonl"
    claude_file.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "user",
                        "cwd": "D:\\workspace\\suzent",
                        "timestamp": "2026-11-27T12:00:00Z",
                        "message": {
                            "role": "user",
                            "content": "Fix ACP streaming and session discovery",
                        },
                    }
                )
            ]
        ),
        encoding="utf-8",
    )

    found_claude = discover_local_agent_sessions(
        "claude-code", "D:\\workspace\\suzent", home=tmp_path
    )
    assert len(found_claude) == 1
    assert found_claude[0]["session_id"] == "sess-claude-1"
    assert "Fix ACP streaming" in found_claude[0]["title"]

    # 2. Codex session in ~/.codex/sessions/2026/11/27/rollout-*.jsonl
    codex_dir = tmp_path / ".codex" / "sessions" / "2026" / "11" / "27"
    codex_dir.mkdir(parents=True)
    codex_file = codex_dir / "rollout-2026-11-27-sess-codex-1.jsonl"
    codex_file.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "session_meta",
                        "timestamp": "2026-11-27T13:00:00Z",
                        "payload": {
                            "id": "sess-codex-1",
                            "cwd": "D:\\workspace\\suzent",
                            "thread_source": "user",
                        },
                    }
                ),
                json.dumps(
                    {
                        "type": "response_item",
                        "timestamp": "2026-11-27T13:00:01Z",
                        "payload": {
                            "type": "message",
                            "role": "user",
                            "content": [
                                {
                                    "type": "input_text",
                                    "text": "Audit sidebar consistency across desktop and mobile",
                                }
                            ],
                        },
                    }
                ),
            ]
        ),
        encoding="utf-8",
    )

    found_codex = discover_local_agent_sessions(
        "codex", "D:\\workspace\\suzent", home=tmp_path
    )
    assert len(found_codex) == 1
    assert found_codex[0]["session_id"] == "sess-codex-1"
    assert "Audit sidebar consistency" in found_codex[0]["title"]

    # 3. Cross-agent search without agent_id or cwd filters by query
    searched = discover_local_agent_sessions(None, None, query="sidebar", home=tmp_path)
    assert [s["session_id"] for s in searched] == ["sess-codex-1"]

    # 4. Codex session_index.jsonl thread_name overrides raw first user prompt
    (tmp_path / ".codex" / "session_index.jsonl").write_text(
        json.dumps(
            {
                "id": "sess-codex-1",
                "thread_name": "侧边栏三端一致性审计",
                "updated_at": "2026-11-27T13:05:00Z",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    found_codex_titled = discover_local_agent_sessions(
        "codex", "D:\\workspace\\suzent", home=tmp_path
    )
    assert found_codex_titled[0]["title"] == "侧边栏三端一致性审计"


@pytest.mark.asyncio
async def test_adopt_acp_session_replays_history_via_session_load(temp_db):
    import asyncio

    queue: asyncio.Queue = asyncio.Queue()
    for update in [
        {
            "sessionId": "ext-123",
            "update": {
                "sessionUpdate": "user_message_chunk",
                "content": {"type": "text", "text": "Inspect pyproject.toml"},
            },
        },
        {
            "sessionId": "ext-123",
            "update": {
                "sessionUpdate": "agent_thought_chunk",
                "content": {"type": "text", "text": "Reading pyproject.toml..."},
            },
        },
        {
            "sessionId": "ext-123",
            "update": {
                "sessionUpdate": "tool_call",
                "toolCallId": "tc-read-1",
                "kind": "read",
                "rawInput": {"file_path": "pyproject.toml"},
                "rawOutput": "[project]\nname = 'suzent'",
                "status": "completed",
            },
        },
        {
            "sessionId": "ext-123",
            "update": {
                "sessionUpdate": "agent_message_chunk",
                "content": {"type": "text", "text": "The project name is suzent."},
            },
        },
        {
            "sessionId": "ext-123",
            "update": {
                "sessionUpdate": "session_info_update",
                "title": "ACP Replayed Session Title",
                "updatedAt": "2026-11-28T10:00:00Z",
            },
        },
    ]:
        queue.put_nowait(update)

    managed = MagicMock()
    managed.session_id = "ext-123"
    managed.agent_id = "claude-code"
    managed.resumed = True
    managed.updates = queue

    manager = MagicMock()
    manager.resume = AsyncMock(return_value=managed)

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
    ):
        response = await acp_routes.adopt_acp_session(
            _Request(
                {
                    "agent_id": "claude-code",
                    "session_id": "ext-123",
                    "cwd": "D:\\workspace\\suzent",
                }
            )
        )

    assert response.status_code == 201, _body(response)
    body = _body(response)
    assert body["session_id"] == "ext-123"
    assert body["imported_messages"] == 2
    assert body["title"] == "ACP Replayed Session Title"

    chat = temp_db.get_chat(body["chat_id"])
    assert chat is not None
    assert chat.title == "ACP Replayed Session Title"
    assert len(chat.messages) == 2
    assert chat.messages[0]["role"] == "user"
    assert chat.messages[0]["content"] == "Inspect pyproject.toml"
    assert chat.messages[1]["role"] == "assistant"
    assert chat.messages[1]["content"] == "The project name is suzent."
    parts = chat.messages[1]["parts"]
    assert [p["type"] for p in parts] == ["reasoning", "tool", "text"]
    assert parts[1]["toolName"] == "read_file"


def test_fork_chat_from_acp_to_native_synthesizes_agent_state(temp_db):
    from suzent.core.agent_serializer import deserialize_state
    from suzent.core.fork import fork_chat

    source_id = temp_db.create_chat(
        title="Claude Code Session",
        config={
            "runtime": "acp",
            "acp_agent_id": "claude-code",
            "acp_agent_name": "Claude Code",
            "acp_session_id": "ext-999",
            "acp_cwd": "D:\\workspace\\suzent",
        },
        messages=[
            {"role": "user", "content": "What is in pyproject.toml?"},
            {
                "role": "assistant",
                "content": "The project name is suzent.",
                "parts": [
                    {
                        "type": "tool",
                        "toolCallId": "tc-1",
                        "toolName": "read_file",
                        "args": "pyproject.toml",
                        "output": "[project]\nname = 'suzent'",
                        "state": "completed",
                    },
                    {"type": "text", "text": "The project name is suzent."},
                ],
            },
        ],
    )

    with patch("suzent.database.get_database", return_value=temp_db):
        new_chat_id, _ = fork_chat(
            source_id,
            target_runtime="native",
            target_model="gemini/gemini-4-argon",
        )

    # Original ACP chat remains untouched
    source_chat = temp_db.get_chat(source_id)
    assert source_chat.config["runtime"] == "acp"
    assert source_chat.config["acp_session_id"] == "ext-999"

    # Forked chat is native, bound to target_model, with synthesized agent_state
    forked_chat = temp_db.get_chat(new_chat_id)
    assert forked_chat is not None
    assert forked_chat.config["runtime"] == "native"
    assert forked_chat.config["model"] == "gemini/gemini-4-argon"
    assert "acp_session_id" not in forked_chat.config
    assert "acp_agent_id" not in forked_chat.config
    assert forked_chat.config["forked_from_chat_id"] == source_id
    assert len(forked_chat.messages) == 2
    assert forked_chat.agent_state is not None
    state = deserialize_state(forked_chat.agent_state)
    assert state is not None
    assert len(state["message_history"]) == 2


@pytest.mark.asyncio
async def test_set_acp_session_config_option_persists_updated_options(temp_db):
    chat_id = temp_db.create_chat(
        title="ACP Config Test",
        config={
            "runtime": "acp",
            "acp_agent_id": "claude-code",
            "acp_session_id": "sess-cfg-1",
            "acp_cwd": "D:\\workspace\\suzent",
        },
        messages=[],
    )

    updated_opts = [
        {
            "id": "model",
            "name": "Model",
            "category": "model",
            "type": "select",
            "currentValue": "opus",
            "options": [
                {"value": "sonnet", "name": "Claude Sonnet"},
                {"value": "opus", "name": "Claude Opus"},
            ],
        }
    ]
    manager = MagicMock()
    manager.set_config_option = AsyncMock(return_value=updated_opts)

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
    ):
        response = await acp_routes.set_acp_session_config_option(
            _Request(
                {
                    "chat_id": chat_id,
                    "config_id": "model",
                    "value": "opus",
                }
            )
        )

    assert response.status_code == 200, _body(response)
    body = _body(response)
    assert body["config_id"] == "model"
    assert body["value"] == "opus"
    assert body["config_options"] == updated_opts
    stored = temp_db.get_chat(chat_id)
    assert stored.config["acp_config_options"] == updated_opts


def test_discover_codex_skips_attached_threads_and_settings_applied_tail(tmp_path):
    from suzent.acp.dialects import discover_local_agent_sessions

    codex_dir = tmp_path / ".codex" / "sessions" / "2026" / "11" / "28"
    codex_dir.mkdir(parents=True)
    idx_file = tmp_path / ".codex" / "session_index.jsonl"
    idx_file.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "parent-01",
                        "thread_name": "检查侧栏会话状态并优化视觉",
                        "updated_at": "2026-11-28T23:32:12Z",
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "id": "attached-02",
                        "thread_name": "检查侧栏会话状态并优化视觉",
                        "updated_at": "2026-11-29T00:18:30Z",
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (codex_dir / "rollout-parent-01.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "timestamp": "2026-11-28T23:32:09Z",
                        "type": "session_meta",
                        "payload": {"id": "parent-01", "cwd": "D:\\workspace\\suzent"},
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-11-28T23:53:32Z",
                        "type": "event_msg",
                        "payload": {"type": "task_complete"},
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-11-29T00:55:03Z",
                        "type": "event_msg",
                        "payload": {"type": "thread_settings_applied"},
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (codex_dir / "rollout-attached-02.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "timestamp": "2026-11-29T00:18:30Z",
                        "type": "session_meta",
                        "payload": {
                            "id": "attached-02",
                            "attached_thread": True,
                            "forked_from_id": "parent-01",
                            "cwd": "D:\\workspace\\suzent",
                        },
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-11-29T00:18:31Z",
                        "type": "response_item",
                        "payload": {
                            "type": "message",
                            "role": "user",
                            "content": [
                                {
                                    "type": "input_text",
                                    "text": "Side conversation boundary.",
                                }
                            ],
                        },
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    found = discover_local_agent_sessions(
        "codex", "D:\\workspace\\suzent", home=tmp_path
    )
    assert [it["session_id"] for it in found] == ["parent-01"]
    assert found[0]["updated_at"] == "2026-11-28T23:53:32Z"

    # Even if an older January rollout has a newer filesystem st_mtime from
    # `thread_settings_applied`, `limit=1` still returns the November session.
    import os

    older_file = codex_dir / "rollout-older-03.jsonl"
    older_file.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "timestamp": "2026-01-10T10:00:00Z",
                        "type": "session_meta",
                        "payload": {"id": "older-03", "cwd": "D:\\workspace\\suzent"},
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-01-10T10:01:00Z",
                        "type": "response_item",
                        "payload": {
                            "type": "message",
                            "role": "user",
                            "content": [
                                {"type": "input_text", "text": "Old January task"}
                            ],
                        },
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-11-29T05:00:00Z",
                        "type": "event_msg",
                        "payload": {"type": "thread_settings_applied"},
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    os.utime(older_file, (1893456000, 1893456000))

    top_one = discover_local_agent_sessions(
        "codex", "D:\\workspace\\suzent", limit=1, home=tmp_path
    )
    assert [it["session_id"] for it in top_one] == ["parent-01"]


@pytest.mark.asyncio
async def test_adopt_acp_session_preserves_timestamp_and_deduplicates_concurrent_adopts(
    temp_db,
):
    import asyncio

    def _make_resumed_managed(session_id: str = "ext-codex-42"):
        managed = MagicMock()
        managed.session_id = session_id
        managed.agent_id = "codex"
        managed.resumed = True
        managed.updates = asyncio.Queue()
        managed.config_options = [
            {
                "id": "mode",
                "name": "Mode",
                "category": "mode",
                "type": "select",
                "currentValue": "auto_review",
                "options": [
                    {"value": "auto_review", "name": "Auto review"},
                    {"value": "full_access", "name": "Full Access"},
                ],
            }
        ]
        return managed

    async def _slow_resume(chat_id: str, agent_id: str, session_id: str, cwd: str):
        await asyncio.sleep(0.05)
        managed = _make_resumed_managed(session_id)
        managed.updates.put_nowait(
            {
                "update": {
                    "sessionUpdate": "user_message_chunk",
                    "content": {"type": "text", "text": "检查侧栏会话状态并优化视觉"},
                }
            }
        )
        return managed

    manager = MagicMock()
    manager.resume = AsyncMock(side_effect=_slow_resume)

    payload = {
        "agent_id": "codex",
        "session_id": "ext-codex-42",
        "title": "检查侧栏会话状态并优化视觉",
        "updated_at": "2026-11-20T08:30:00Z",
        "cwd": "D:\\workspace\\suzent",
    }

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
    ):
        res1, res2 = await asyncio.gather(
            acp_routes.adopt_acp_session(_Request(payload)),
            acp_routes.adopt_acp_session(_Request(payload)),
        )

    b1, b2 = _body(res1), _body(res2)
    assert b1["chat_id"] == b2["chat_id"]
    assert {res1.status_code, res2.status_code} == {201, 200}
    assert len(temp_db.list_chats()) == 1
    assert manager.resume.await_count == 1

    adopted = temp_db.get_chat(b1["chat_id"])
    assert adopted is not None
    assert (
        adopted.updated_at.year,
        adopted.updated_at.month,
        adopted.updated_at.day,
    ) == (2026, 11, 20)
    temp_db.merge_chat_config(b1["chat_id"], {"acp_cwd": "D:\\workspace\\suzent"})
    reloaded = temp_db.get_chat(b1["chat_id"])
    assert reloaded.updated_at == adopted.updated_at


@pytest.mark.asyncio
async def test_adopting_into_a_chat_refuses_a_session_another_chat_holds(temp_db):
    """Two chats on one external session would each run an agent on its transcript."""
    owner = temp_db.create_chat(
        "Owner",
        {
            "runtime": "acp",
            "acp_agent_id": "claude-code",
            "acp_session_id": "ext-1",
        },
    )
    target = temp_db.create_chat("New Chat", {})
    manager = MagicMock()
    manager.resume = AsyncMock()

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
    ):
        response = await acp_routes.adopt_acp_session(
            _Request(
                {"agent_id": "claude-code", "session_id": "ext-1", "chat_id": target}
            )
        )

    assert response.status_code == 409
    body = _body(response)
    assert body["code"] == "session_in_use"
    assert body["chat_id"] == owner
    assert body["title"] == "Owner"
    manager.resume.assert_not_awaited()
    assert temp_db.get_chat(target).config.get("acp_session_id") is None


@pytest.mark.asyncio
async def test_adopt_acp_session_zero_wakeup_imports_local_transcript_and_paginates(
    temp_db, tmp_path
):
    """When a local JSONL transcript exists, adopt imports directly without spawning ACP."""
    from suzent.acp.transcript_import import load_local_agent_transcript

    claude_dir = tmp_path / ".claude" / "projects" / "d--workspace-suzent"
    claude_dir.mkdir(parents=True)
    transcript_file = claude_dir / "zero-wakeup-1.jsonl"

    rows = []
    # 35 user+assistant pairs = 70 messages (> 60 window size)
    for i in range(35):
        rows.append(
            {
                "type": "user",
                "cwd": "D:\\workspace\\suzent",
                "timestamp": f"2026-11-28T10:{i:02d}:00Z",
                "message": {"role": "user", "content": f"Question {i}"},
            }
        )
        rows.append(
            {
                "type": "assistant",
                "timestamp": f"2026-11-28T10:{i:02d}:30Z",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": f"Answer {i}"}],
                },
            }
        )
    rows.append({"type": "custom-title", "customTitle": "Zero Wakeup Session"})
    transcript_file.write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
    )

    manager = MagicMock()
    manager.resume = AsyncMock(side_effect=AssertionError("resume must not be called"))

    def _load_from_tmp(agent_id, session_id, *, cwd=None):
        return load_local_agent_transcript(agent_id, session_id, cwd=cwd, home=tmp_path)

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
        patch.object(
            acp_routes, "load_local_agent_transcript", side_effect=_load_from_tmp
        ),
    ):
        response = await acp_routes.adopt_acp_session(
            _Request(
                {
                    "agent_id": "claude-code",
                    "session_id": "zero-wakeup-1",
                    "cwd": "D:\\workspace\\suzent",
                }
            )
        )

    assert response.status_code == 201, _body(response)
    manager.resume.assert_not_awaited()

    body = _body(response)
    assert body["session_id"] == "zero-wakeup-1"
    assert body["title"] == "Zero Wakeup Session"
    assert body["imported_messages"] == 70
    assert body["total_messages"] == 70
    assert body["has_more_messages"] is True
    assert body["message_offset"] > 0
    assert body["message_offset"] + len(body["messages"]) == 70
    assert body["messages"][-1]["content"] == "Answer 34"
    assert body["config"]["runtime"] == "acp"
    assert body["config"]["acp_agent_id"] == "claude-code"
    assert body["config"]["acp_session_id"] == "zero-wakeup-1"
    assert body["config"]["acp_cwd"] == "D:\\workspace\\suzent"

    summary = body["chat_summary"]
    assert summary["id"] == body["chat_id"]
    assert summary["title"] == "Zero Wakeup Session"
    assert summary["acpAgentId"] == "claude-code"
    assert summary["acpSessionId"] == "zero-wakeup-1"
    assert summary["isRunning"] is False

    # Persisted chat preserves transcript timestamp and full message list
    stored = temp_db.get_chat(body["chat_id"])
    assert stored is not None
    assert len(stored.messages) == 70
    assert (stored.updated_at.year, stored.updated_at.month, stored.updated_at.day) == (
        2026,
        11,
        28,
    )

    # Second adopt hits already_adopted branch and also includes paginated window + summary
    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
        patch.object(
            acp_routes, "load_local_agent_transcript", side_effect=_load_from_tmp
        ),
    ):
        second = await acp_routes.adopt_acp_session(
            _Request(
                {
                    "agent_id": "claude-code",
                    "session_id": "zero-wakeup-1",
                    "cwd": "D:\\workspace\\suzent",
                }
            )
        )

    assert second.status_code == 200
    second_body = _body(second)
    assert second_body["already_adopted"] is True
    assert second_body["chat_id"] == body["chat_id"]
    assert second_body["total_messages"] == 70
    assert second_body["has_more_messages"] is True
    assert second_body["messages"][-1]["content"] == "Answer 34"
    assert second_body["chat_summary"]["id"] == body["chat_id"]
    assert second_body["chat_summary"]["isRunning"] is False
    manager.resume.assert_not_awaited()


@pytest.mark.asyncio
async def test_adopt_acp_session_fallback_to_resume_returns_window_and_summary(
    temp_db,
):
    """Non-local ACP agents fall back to manager.resume() and return first-screen window fields."""
    import asyncio

    queue: asyncio.Queue = asyncio.Queue()
    queue.put_nowait(
        {
            "update": {
                "sessionUpdate": "user_message_chunk",
                "content": {"type": "text", "text": "Hello Gemini"},
            }
        }
    )
    queue.put_nowait(
        {
            "update": {
                "sessionUpdate": "agent_message_chunk",
                "content": {"type": "text", "text": "Hello from Gemini ACP"},
            }
        }
    )

    managed = MagicMock()
    managed.session_id = "gem-sess-1"
    managed.agent_id = "gemini"
    managed.resumed = True
    managed.updates = queue
    managed.config_options = [{"id": "model", "currentValue": "gemini-2.5-pro"}]

    manager = MagicMock()
    manager.resume = AsyncMock(return_value=managed)

    with (
        patch.object(acp_routes, "get_database", return_value=temp_db),
        patch.object(acp_routes, "get_acp_manager", return_value=manager),
    ):
        response = await acp_routes.adopt_acp_session(
            _Request(
                {
                    "agent_id": "gemini",
                    "session_id": "gem-sess-1",
                    "cwd": "D:\\workspace\\suzent",
                }
            )
        )

    assert response.status_code == 201, _body(response)
    manager.resume.assert_awaited_once()
    body = _body(response)
    assert body["imported_messages"] == 2
    assert body["total_messages"] == 2
    assert body["message_offset"] == 0
    assert body["has_more_messages"] is False
    assert [m["role"] for m in body["messages"]] == ["user", "assistant"]
    assert body["config"]["acp_agent_id"] == "gemini"
    assert body["config"]["acp_config_options"] == managed.config_options
    assert body["chat_summary"]["id"] == body["chat_id"]
    assert body["chat_summary"]["acpAgentId"] == "gemini"
    assert body["chat_summary"]["isRunning"] is False
