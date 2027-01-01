from __future__ import annotations

from types import SimpleNamespace

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)

import suzent.routes.chat_routes as chat_routes
import suzent.routes.config_routes as config_routes
import suzent.routes.permission_routes as permission_routes
from suzent.core.agent_serializer import serialize_state


class FakeDatabase:
    def __init__(self) -> None:
        self.chat = SimpleNamespace(id="chat-1", config={}, agent_state=None)

    def get_chat_config(self, chat_id):
        chat = self.get_chat(chat_id)
        return getattr(chat, "config", {}) if chat is not None else None

    def get_chat(self, chat_id: str):
        return self.chat if chat_id == "chat-1" else None

    def merge_chat_config(self, chat_id: str, updates: dict) -> bool:
        if chat_id != "chat-1":
            return False
        self.chat.config = {**self.chat.config, **updates}
        return True


def test_legacy_plan_mode_restores_previous_mode_without_exposing_it(
    monkeypatch,
) -> None:
    db = FakeDatabase()
    monkeypatch.setattr(chat_routes, "get_database", lambda: db)
    app = Starlette(
        routes=[
            Route(
                "/chats/{chat_id}/permission-mode",
                chat_routes.set_permission_mode,
                methods=["PUT"],
            ),
            Route(
                "/chats/{chat_id}/permission-mode",
                chat_routes.get_permission_mode,
                methods=["GET"],
            ),
        ]
    )
    client = TestClient(app)

    db.chat.config = {"permission_mode": "accept_edits"}
    entered = client.put(
        "/chats/chat-1/permission-mode",
        json={"mode": "plan"},
    )
    assert entered.status_code == 200
    assert entered.json()["mode"] == "default"
    assert entered.json()["prePlanMode"] == "default"
    assert entered.json()["availableModes"] == ["default", "auto", "full_access"]

    restored = client.put(
        "/chats/chat-1/permission-mode",
        json={"restorePrevious": True},
    )
    assert restored.status_code == 200
    assert restored.json()["mode"] == "default"
    assert restored.json()["prePlanMode"] is None
    assert db.chat.config["permission_mode"] == "accept_edits"


def test_chat_permission_mode_api_rejects_removed_mode(monkeypatch) -> None:
    db = FakeDatabase()
    monkeypatch.setattr(chat_routes, "get_database", lambda: db)
    app = Starlette(
        routes=[
            Route(
                "/chats/{chat_id}/permission-mode",
                chat_routes.set_permission_mode,
                methods=["PUT"],
            ),
        ]
    )

    response = TestClient(app).put(
        "/chats/chat-1/permission-mode",
        json={"mode": "accept_edits"},
    )

    assert response.status_code == 400
    assert response.json()["validModes"] == ["auto", "default", "full_access"]


def test_default_permission_mode_api_persists(monkeypatch, tmp_path) -> None:
    import suzent.config as config_module

    config_dir = tmp_path / "config"
    monkeypatch.setattr(config_module, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(config_module, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(config_module.CONFIG, "default_permission_mode", "default")

    app = Starlette(
        routes=[
            Route(
                "/config/default-permission-mode",
                config_routes.save_default_permission_mode,
                methods=["PUT"],
            ),
        ]
    )
    client = TestClient(app)

    response = client.put(
        "/config/default-permission-mode",
        json={"mode": "full_access"},
    )

    assert response.status_code == 200
    assert response.json()["mode"] == "full_access"
    assert config_module.CONFIG.default_permission_mode == "full_access"
    assert (
        "default_permission_mode: full_access"
        in (config_dir / "permissions.yaml").read_text()
    )


def test_default_permission_mode_api_rejects_removed_mode(monkeypatch) -> None:
    app = Starlette(
        routes=[
            Route(
                "/config/default-permission-mode",
                config_routes.save_default_permission_mode,
                methods=["PUT"],
            ),
        ]
    )

    response = TestClient(app).put(
        "/config/default-permission-mode",
        json={"mode": "accept_edits"},
    )

    assert response.status_code == 400
    assert response.json()["validModes"] == ["default", "auto", "full_access"]


def test_session_rule_api_round_trip(monkeypatch) -> None:
    db = FakeDatabase()
    monkeypatch.setattr(permission_routes, "get_database", lambda: db)
    app = Starlette(
        routes=[
            Route(
                "/permissions",
                permission_routes.get_permissions,
                methods=["GET"],
            ),
            Route(
                "/permissions/rules",
                permission_routes.create_permission_rule,
                methods=["POST"],
            ),
            Route(
                "/permissions/rules/{rule_id}",
                permission_routes.delete_permission_rule,
                methods=["DELETE"],
            ),
        ]
    )
    client = TestClient(app)

    created = client.post(
        "/permissions/rules",
        json={
            "destination": "session",
            "chat_id": "chat-1",
            "rule": {
                "id": "session-rule",
                "tool": "write_file",
                "behavior": "ask",
                "matcher": {"type": "path_prefix", "value": "docs/"},
            },
        },
    )
    assert created.status_code == 201
    assert created.json()["rule"]["source"] == "session"

    listed = client.get("/permissions?chat_id=chat-1")
    assert listed.status_code == 200
    assert listed.json()["sessionRules"][0]["id"] == "session-rule"

    deleted = client.delete(
        "/permissions/rules/session-rule?destination=session&chat_id=chat-1"
    )
    assert deleted.status_code == 200
    assert db.chat.config["permission_rules"] == []


def test_permission_state_restores_legacy_approval_safely(monkeypatch) -> None:
    db = FakeDatabase()
    db.chat.config = {
        "permission_mode": "default",
        "_pending_approvals": [
            {
                "approvalId": "call-1",
                "toolCallId": "call-1",
                "toolName": "bash_execute",
                "args": {"content": "npm test"},
            }
        ],
    }
    monkeypatch.setattr(permission_routes, "get_database", lambda: db)
    app = Starlette(
        routes=[
            Route(
                "/chats/{chat_id}/permission-state",
                permission_routes.get_chat_permission_state,
                methods=["GET"],
            )
        ]
    )

    response = TestClient(app).get("/chats/chat-1/permission-state")

    assert response.status_code == 200
    actions = response.json()["pendingApprovals"][0]["decision"]["actions"]
    assert [action["id"] for action in actions] == ["allow_once", "reject"]


def test_permission_state_discards_approvals_resolved_in_agent_history(
    monkeypatch,
) -> None:
    db = FakeDatabase()
    db.chat.config = {
        "_pending_approvals": [
            {
                "approvalId": "call-complete",
                "toolCallId": "call-complete",
                "toolName": "bash_execute",
                "args": {"content": "python --version"},
            },
            {
                "approvalId": "call-stale",
                "toolCallId": "call-stale",
                "toolName": "bash_execute",
                "args": {"content": "python --version"},
            },
        ]
    }
    db.chat.agent_state = serialize_state(
        [
            ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="bash_execute",
                        tool_call_id="call-complete",
                        args={"content": "python --version"},
                    )
                ]
            ),
            ModelRequest(
                parts=[
                    ToolReturnPart(
                        tool_name="bash_execute",
                        tool_call_id="call-complete",
                        content="Python 3.12.9",
                    )
                ]
            ),
        ]
    )
    monkeypatch.setattr(permission_routes, "get_database", lambda: db)
    app = Starlette(
        routes=[
            Route(
                "/chats/{chat_id}/permission-state",
                permission_routes.get_chat_permission_state,
                methods=["GET"],
            )
        ]
    )

    response = TestClient(app).get("/chats/chat-1/permission-state")

    assert response.status_code == 200
    assert response.json()["pendingApprovals"] == []
    assert db.chat.config["_pending_approvals"] == []


def test_permission_state_keeps_only_unanswered_tool_call_ids(monkeypatch) -> None:
    db = FakeDatabase()
    db.chat.config = {
        "_pending_approvals": [
            {
                "approvalId": "call-pending",
                "toolCallId": "call-pending",
                "toolName": "bash_execute",
                "args": {"content": "python --version"},
            },
            {
                "approvalId": "call-stale",
                "toolCallId": "call-stale",
                "toolName": "bash_execute",
                "args": {"content": "python --version"},
            },
        ]
    }
    db.chat.agent_state = serialize_state(
        [
            ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="bash_execute",
                        tool_call_id="call-pending",
                        args={"content": "python --version"},
                    )
                ]
            )
        ]
    )
    monkeypatch.setattr(permission_routes, "get_database", lambda: db)
    app = Starlette(
        routes=[
            Route(
                "/chats/{chat_id}/permission-state",
                permission_routes.get_chat_permission_state,
                methods=["GET"],
            )
        ]
    )

    response = TestClient(app).get("/chats/chat-1/permission-state")

    assert response.status_code == 200
    approvals = response.json()["pendingApprovals"]
    assert [item["toolCallId"] for item in approvals] == ["call-pending"]
    assert [item["toolCallId"] for item in db.chat.config["_pending_approvals"]] == [
        "call-pending"
    ]


def test_permission_poll_skips_history_decode_without_pending(monkeypatch) -> None:
    db = FakeDatabase()
    monkeypatch.setattr(permission_routes, "get_database", lambda: db)

    def unexpected_decode(state):
        raise AssertionError("Idle polls must not deserialize chat history")

    monkeypatch.setattr(
        permission_routes, "_unanswered_tool_call_ids", unexpected_decode
    )
    app = Starlette(
        routes=[
            Route(
                "/chats/{chat_id}/permissions",
                permission_routes.get_chat_permission_state,
            )
        ]
    )
    assert (
        TestClient(app).get("/chats/chat-1/permissions").json()["pendingApprovals"]
        == []
    )


def test_permission_poll_preserves_newer_history_during_decode(monkeypatch) -> None:
    db = FakeDatabase()
    db.chat.config = {
        "_pending_approvals": [
            {
                "approvalId": "new",
                "toolCallId": "new",
                "toolName": "read_file",
                "args": {},
            }
        ]
    }
    db.chat.agent_state = b"old"
    monkeypatch.setattr(permission_routes, "get_database", lambda: db)

    def changed_history(state):
        db.chat.agent_state = b"new"
        return set()

    monkeypatch.setattr(permission_routes, "_unanswered_tool_call_ids", changed_history)
    app = Starlette(
        routes=[
            Route(
                "/chats/{chat_id}/permissions",
                permission_routes.get_chat_permission_state,
            )
        ]
    )
    assert (
        TestClient(app)
        .get("/chats/chat-1/permissions")
        .json()["pendingApprovals"][0]["approvalId"]
        == "new"
    )


def test_permission_poll_caches_unanswered_ids_for_unchanged_state(
    monkeypatch,
) -> None:
    db = FakeDatabase()
    db.chat.config = {
        "_pending_approvals": [
            {
                "approvalId": "call-pending",
                "toolCallId": "call-pending",
                "toolName": "bash_execute",
                "args": {"content": "python --version"},
            }
        ]
    }
    state_pending = serialize_state(
        [
            ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="bash_execute",
                        tool_call_id="call-pending",
                        args={"content": "python --version"},
                    )
                ]
            )
        ]
    )
    state_answered = serialize_state(
        [
            ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="bash_execute",
                        tool_call_id="call-pending",
                        args={"content": "python --version"},
                    )
                ]
            ),
            ModelRequest(
                parts=[
                    ToolReturnPart(
                        tool_name="bash_execute",
                        tool_call_id="call-pending",
                        content="Python 3.12.9",
                    )
                ]
            ),
        ]
    )
    db.chat.agent_state = state_pending
    monkeypatch.setattr(permission_routes, "get_database", lambda: db)
    permission_routes._unanswered_ids_cache.clear()

    decode_calls = 0
    real_deserialize = permission_routes.deserialize_state

    def counting_deserialize(blob):
        nonlocal decode_calls
        decode_calls += 1
        return real_deserialize(blob)

    monkeypatch.setattr(permission_routes, "deserialize_state", counting_deserialize)

    app = Starlette(
        routes=[
            Route(
                "/chats/{chat_id}/permission-state",
                permission_routes.get_chat_permission_state,
                methods=["GET"],
            )
        ]
    )
    client = TestClient(app)

    r1 = client.get("/chats/chat-1/permission-state")
    r2 = client.get("/chats/chat-1/permission-state")
    assert r1.status_code == 200 and r2.status_code == 200
    assert [a["toolCallId"] for a in r2.json()["pendingApprovals"]] == ["call-pending"]
    assert decode_calls == 1

    # Changing agent_state invalidates the cache immediately.
    db.chat.agent_state = state_answered
    r3 = client.get("/chats/chat-1/permission-state")
    assert r3.status_code == 200
    assert r3.json()["pendingApprovals"] == []
    assert decode_calls == 2


def test_resolve_chat_approvals_submits_once_action_and_is_idempotent(
    monkeypatch,
) -> None:
    import suzent.core.stream_registry as stream_registry

    db = FakeDatabase()
    db.chat.config = {
        "model": "gpt-5",
        "_pending_approvals": [
            {
                "approvalId": "req-1",
                "toolCallId": "call-1",
                "toolName": "run_command",
                "args": {"content": "git status"},
                "decision": {
                    "behavior": "ask",
                    "actions": [
                        {
                            "id": "allow_session",
                            "behavior": "allow",
                            "scope": "session",
                            "permissionUpdates": [{"type": "add_rule"}],
                        },
                        {"id": "allow_once", "behavior": "allow", "scope": "once"},
                        {"id": "deny_once", "behavior": "deny", "scope": "once"},
                    ],
                },
            }
        ],
        "tool_approval_policy": {
            "run_command": "always_deny",
            "read_file": "always_allow",
        },
    }
    db.chat.agent_state = serialize_state(
        [
            ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="run_command",
                        tool_call_id="call-1",
                        args={"content": "git status"},
                    )
                ]
            )
        ]
    )

    monkeypatch.setattr(permission_routes, "get_database", lambda: db)
    monkeypatch.setattr(stream_registry, "is_background_streaming", lambda _cid: False)
    permission_routes._unanswered_ids_cache.clear()

    forwarded_payloads: list[dict] = []

    async def fake_chat_send(req):
        forwarded_payloads.append(await req.json())
        from starlette.responses import JSONResponse

        return JSONResponse({"chat_id": "chat-1"}, status_code=202)

    monkeypatch.setattr(chat_routes, "chat_send", fake_chat_send)

    app = Starlette(
        routes=[
            Route(
                "/chats/{chat_id}/approvals/resolve",
                permission_routes.resolve_chat_approvals,
                methods=["POST"],
            )
        ]
    )
    client = TestClient(app)

    res = client.post(
        "/chats/chat-1/approvals/resolve",
        json={
            "approved": True,
            "approvals": [{"approval_id": "req-1", "tool_call_id": "call-1"}],
        },
    )
    assert res.status_code == 202
    assert res.json() == {"status": "resolved", "approved": True, "chatId": "chat-1"}
    assert len(forwarded_payloads) == 1
    sent = forwarded_payloads[0]
    assert sent["chat_id"] == "chat-1"
    assert sent["message"] == ""
    assert "_pending_approvals" not in sent["config"]
    assert sent["config"]["tool_approval_policy"] == {"read_file": "always_allow"}
    assert sent["resume_approvals"] == [
        {
            "request_id": "req-1",
            "tool_call_id": "call-1",
            "approved": True,
            "remember": "",
            "tool_name": "run_command",
            "action_id": "allow_once",
        }
    ]

    # Once already running, a duplicate notification click returns 200 already_resolved.
    monkeypatch.setattr(stream_registry, "is_background_streaming", lambda _cid: True)
    dup = client.post(
        "/chats/chat-1/approvals/resolve",
        json={
            "approved": True,
            "approvals": [{"approval_id": "req-1", "tool_call_id": "call-1"}],
        },
    )
    assert dup.status_code == 200
    assert dup.json() == {"status": "already_resolved", "reason": "chat_running"}
    assert len(forwarded_payloads) == 1


def test_resolve_chat_approvals_rejects_mismatched_or_expired_approvals_silently(
    monkeypatch,
) -> None:
    import suzent.core.stream_registry as stream_registry

    db = FakeDatabase()
    db.chat.config = {
        "_pending_approvals": [
            {
                "approvalId": "req-1",
                "toolCallId": "call-1",
                "toolName": "run_command",
                "args": {"content": "git status"},
            },
            {
                "approvalId": "req-2",
                "toolCallId": "call-2",
                "toolName": "write_file",
                "args": {"file_path": "a.txt"},
            },
        ]
    }
    db.chat.agent_state = serialize_state(
        [
            ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="run_command", tool_call_id="call-1", args={}
                    ),
                    ToolCallPart(
                        tool_name="write_file", tool_call_id="call-2", args={}
                    ),
                ]
            )
        ]
    )
    monkeypatch.setattr(permission_routes, "get_database", lambda: db)
    monkeypatch.setattr(stream_registry, "is_background_streaming", lambda _cid: False)
    permission_routes._unanswered_ids_cache.clear()

    send_called = False

    async def fake_chat_send(_req):
        nonlocal send_called
        send_called = True
        from starlette.responses import JSONResponse

        return JSONResponse({}, status_code=202)

    monkeypatch.setattr(chat_routes, "chat_send", fake_chat_send)

    app = Starlette(
        routes=[
            Route(
                "/chats/{chat_id}/approvals/resolve",
                permission_routes.resolve_chat_approvals,
                methods=["POST"],
            )
        ]
    )
    client = TestClient(app)

    # Partial batch mismatch -> stale, does not resume blindly.
    partial = client.post(
        "/chats/chat-1/approvals/resolve",
        json={
            "approved": True,
            "approvals": [{"approval_id": "req-1", "tool_call_id": "call-1"}],
        },
    )
    assert partial.status_code == 200
    assert partial.json() == {"status": "stale", "reason": "approvals_changed"}

    # Completely unknown / already-handled approval -> already_resolved.
    unknown = client.post(
        "/chats/chat-1/approvals/resolve",
        json={
            "approved": False,
            "approvals": [{"approval_id": "req-old", "tool_call_id": "call-old"}],
        },
    )
    assert unknown.status_code == 200
    assert unknown.json() == {"status": "already_resolved", "reason": "already_handled"}
    assert send_called is False
