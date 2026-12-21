from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.tools import ToolDenied

from suzent.core.chat_processor import (
    _apply_permission_updates,
    _cancel_unprocessed_tool_calls,
    _collect_unprocessed_tool_call_ids,
    _deferred_approval_result,
    _is_denied_tool_return,
    _resolve_resume_approval_actions,
)
from suzent.permissions.rules import parse_rules
from suzent.permissions.actions import build_approval_decision


def test_collect_unprocessed_tool_call_ids_returns_pending_calls() -> None:
    history = [
        ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name="bash_execute",
                    tool_call_id="call-1",
                    args={"command": "pwd"},
                ),
                ToolCallPart(
                    tool_name="bash_execute",
                    tool_call_id="call-2",
                    args={"command": "ls"},
                ),
            ]
        ),
        ModelRequest(
            parts=[
                ToolReturnPart(
                    tool_name="bash_execute",
                    tool_call_id="call-1",
                    content="ok",
                )
            ]
        ),
    ]

    pending = _collect_unprocessed_tool_call_ids(history)

    assert pending == {"call-2"}


def test_collect_unprocessed_tool_call_ids_empty_when_all_answered() -> None:
    history = [
        ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name="bash_execute",
                    tool_call_id="call-1",
                    args={"command": "pwd"},
                ),
            ]
        ),
        ModelRequest(
            parts=[
                ToolReturnPart(
                    tool_name="bash_execute",
                    tool_call_id="call-1",
                    content="ok",
                )
            ]
        ),
    ]

    pending = _collect_unprocessed_tool_call_ids(history)

    assert pending == set()


def test_cancel_unprocessed_tool_calls_adds_terminal_denials() -> None:
    history = [
        ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name="bash_execute",
                    tool_call_id="call-pending",
                    args={"command": "npm test"},
                ),
                ToolCallPart(
                    tool_name="bash_execute",
                    tool_call_id="call-complete",
                    args={"command": "pwd"},
                ),
            ]
        ),
        ModelRequest(
            parts=[
                ToolReturnPart(
                    tool_name="bash_execute",
                    tool_call_id="call-complete",
                    content="ok",
                )
            ]
        ),
    ]

    updated, cancelled_ids = _cancel_unprocessed_tool_calls(
        history,
        "the conversation continued",
    )

    assert cancelled_ids == {"call-pending"}
    assert len(updated) == len(history) + 1
    cancellation = updated[1].parts[0]
    assert isinstance(cancellation, ToolReturnPart)
    assert cancellation.tool_call_id == "call-pending"
    assert isinstance(cancellation.content, ToolDenied)
    assert _is_denied_tool_return(cancellation.content)
    assert _is_denied_tool_return(
        {"message": cancellation.content.message, "kind": "tool-denied"}
    )
    assert _collect_unprocessed_tool_call_ids(updated) == set()


def test_cancel_unprocessed_tool_calls_places_result_before_later_response() -> None:
    history = [
        ModelResponse(
            parts=[
                ToolCallPart(tool_name="bash_execute", tool_call_id="pending", args={})
            ]
        ),
        ModelResponse(parts=[TextPart(content="Later response")]),
    ]

    updated, cancelled_ids = _cancel_unprocessed_tool_calls(history, "interrupted")

    assert cancelled_ids == {"pending"}
    assert isinstance(updated[1], ModelRequest)
    assert updated[1].parts[0].tool_call_id == "pending"
    assert updated[2] is history[1]


def test_deferred_denial_attaches_user_feedback_to_tool_result() -> None:
    result = _deferred_approval_result(
        {
            "approved": False,
            "feedback": "Use the staging environment instead",
        }
    )

    assert isinstance(result, ToolDenied)
    assert result.message == (
        "The user denied this tool call and provided guidance: "
        "Use the staging environment instead"
    )


def test_deferred_denial_without_feedback_uses_framework_message() -> None:
    result = _deferred_approval_result({"approved": False})

    assert isinstance(result, ToolDenied)
    assert result.message == "The tool call was denied."


def _flagged_decision(reason_code: str = "auto_classifier_high_risk") -> dict:
    return {
        "behavior": "ask",
        "reason": "会删除整个 build 目录",
        "reasonCode": reason_code,
        "risk": "high",
        "source": "auto_classifier",
    }


def test_deferred_denial_passes_flagged_reason_to_agent() -> None:
    result = _deferred_approval_result(
        {"approved": False, "_decision": _flagged_decision()}
    )

    assert isinstance(result, ToolDenied)
    assert result.message.startswith(
        "The user denied this tool call after it was flagged as risky: "
        "会删除整个 build 目录"
    )
    assert "Do not retry the same action" in result.message
    assert _is_denied_tool_return(result.message)


def test_deferred_denial_combines_flagged_reason_and_feedback() -> None:
    result = _deferred_approval_result(
        {
            "approved": False,
            "feedback": "Only delete dist/",
            "_decision": _flagged_decision("shell_policy_high_risk"),
        }
    )

    assert isinstance(result, ToolDenied)
    assert "会删除整个 build 目录" in result.message
    assert "The user's guidance: Only delete dist/" in result.message


def test_deferred_denial_skips_generic_approval_reason() -> None:
    decision = build_approval_decision("run_command", {"content": "npm test"})
    result = _deferred_approval_result(
        {
            "approved": False,
            "_decision": decision.model_dump(mode="json", by_alias=True),
        }
    )

    assert isinstance(result, ToolDenied)
    assert result.message == "The tool call was denied."


def test_deferred_approval_remains_executable() -> None:
    assert _deferred_approval_result({"approved": True}) is True


def test_resolve_resume_action_from_persisted_contract(monkeypatch) -> None:
    decision = build_approval_decision(
        "run_command",
        {"content": "npm test"},
    ).model_dump(mode="json", by_alias=True)

    class Chat:
        config = {
            "_pending_approvals": [
                {
                    "approvalId": "call-1",
                    "toolCallId": "call-1",
                    "toolName": "run_command",
                    "args": {"content": "npm test"},
                    "decision": decision,
                }
            ]
        }

    class Database:
        def get_chat_config(self, chat_id: str):
            assert chat_id == "chat-1"
            return Chat.config

    monkeypatch.setattr(
        "suzent.core.chat_processor.get_database",
        lambda: Database(),
    )

    resolved = _resolve_resume_approval_actions(
        "chat-1",
        [
            {
                "approval_id": "call-1",
                "tool_call_id": "call-1",
                "action_id": "allow_session",
            }
        ],
    )

    assert resolved[0]["approved"] is True
    assert resolved[0]["remember"] == "session"
    assert resolved[0]["tool_name"] == "run_command"
    assert resolved[0]["args"] == {"content": "npm test"}
    assert resolved[0]["_decision"] == decision


def test_resume_action_uses_persisted_args_not_client_args(monkeypatch) -> None:
    decision = build_approval_decision(
        "run_command",
        {"content": "npm test"},
    ).model_dump(mode="json", by_alias=True)

    class Chat:
        config = {
            "_pending_approvals": [
                {
                    "approvalId": "call-1",
                    "toolCallId": "call-1",
                    "toolName": "run_command",
                    "args": {"content": "npm test"},
                    "decision": decision,
                }
            ]
        }

    class Database:
        def get_chat_config(self, _chat_id: str):
            return Chat.config

    monkeypatch.setattr(
        "suzent.core.chat_processor.get_database",
        lambda: Database(),
    )

    resolved = _resolve_resume_approval_actions(
        "chat-1",
        [
            {
                "approval_id": "call-1",
                "action_id": "allow_global",
                "args": {"content": "npm publish"},
            }
        ],
    )

    assert resolved[0]["args"] == {"content": "npm test"}
    update = resolved[0]["_permission_updates"][0]
    assert update["payload"]["matcher"]["value"]["command"] == "npm test"


def test_legacy_resume_cannot_persist_permission(monkeypatch) -> None:
    class Database:
        def get_chat_config(self, _chat_id: str):
            return None

    monkeypatch.setattr(
        "suzent.core.chat_processor.get_database",
        lambda: Database(),
    )

    resolved = _resolve_resume_approval_actions(
        "chat-1",
        [
            {
                "approval_id": "call-1",
                "approved": True,
                "remember": "global",
            }
        ],
    )

    assert resolved[0]["approved"] is True
    assert resolved[0]["remember"] == ""


def test_apply_permission_updates_refreshes_active_rules(monkeypatch) -> None:
    calls = []

    def fake_upsert_permission_rule(rule, **kwargs):
        calls.append((rule, kwargs))

    monkeypatch.setattr(
        "suzent.core.chat_processor.upsert_permission_rule",
        fake_upsert_permission_rule,
    )

    active_rules = []
    _apply_permission_updates(
        "chat-1",
        [
            {
                "type": "add_rule",
                "destination": "session",
                "payload": {
                    "id": "remember-edit",
                    "tool": "edit_file",
                    "behavior": "allow",
                    "matcher": {"type": "all"},
                },
            }
        ],
        active_rules,
    )

    parsed = parse_rules(active_rules)

    assert len(calls) == 1
    assert calls[0][0].id == "remember-edit"
    assert parsed[0].tool == "edit_file"
    assert parsed[0].behavior == "allow"


def test_chat_send_clears_pending_approvals_before_returning_202(
    temp_db, monkeypatch
) -> None:
    import asyncio
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.testclient import TestClient

    from suzent.routes import chat_routes

    decision = build_approval_decision(
        "run_command", {"content": "echo hi"}
    ).model_dump(mode="json", by_alias=True)
    chat_id = temp_db.create_chat(
        title="Pending Approval",
        config={
            "_pending_approvals": [
                {
                    "approvalId": "call-1",
                    "toolCallId": "call-1",
                    "toolName": "run_command",
                    "args": {"content": "echo hi"},
                    "decision": decision,
                }
            ]
        },
        messages=[],
    )

    gate = asyncio.Event()
    captured = {}

    async def fake_process_turn(self, **kwargs):
        captured.update(kwargs)
        await gate.wait()
        yield 'data: {"type":"RUN_FINISHED"}\n\n'

    monkeypatch.setattr("suzent.core.chat_processor.get_database", lambda: temp_db)
    monkeypatch.setattr("suzent.streaming.get_database", lambda: temp_db)
    monkeypatch.setattr("suzent.routes.chat_routes.get_database", lambda: temp_db)
    monkeypatch.setattr(
        "suzent.core.chat_processor.ChatProcessor.process_turn", fake_process_turn
    )
    monkeypatch.setattr(
        "suzent.agent_manager.build_agent_config",
        lambda config, **_: dict(config or {}),
    )
    monkeypatch.setattr(
        "suzent.routes.chat_routes._resolve_chat_runtime", lambda *_: "native"
    )

    app = Starlette(
        routes=[Route("/chat/send", chat_routes.chat_send, methods=["POST"])]
    )
    with TestClient(app) as client:
        response = client.post(
            "/chat/send",
            json={
                "chat_id": chat_id,
                "message": "",
                "resume_approvals": [
                    {
                        "request_id": "call-1",
                        "tool_call_id": "call-1",
                        "approved": True,
                        "action_id": "allow_once",
                        "tool_name": "run_command",
                    }
                ],
            },
        )
        assert response.status_code == 202
        # _pending_approvals must already be cleared before 202 is returned,
        # even though process_turn is still blocked behind `gate`.
        stored_chat = temp_db.get_chat(chat_id)
        assert (stored_chat.config or {}).get("_pending_approvals") == []
        # The client hears the approval is answered before the run starts,
        # not once history, the agent and MCP servers are ready.
        from suzent.core.stream_registry import get_background_queue

        snapshot = get_background_queue(chat_id).replay.read(None, None)[0]
        resolutions = [
            event["value"]
            for event in snapshot["events"]
            if event.get("name") == "tool_permission_resolution"
        ]
        assert resolutions == [
            {
                "toolCallId": "call-1",
                "toolName": "run_command",
                "behavior": "allow",
                "source": "user",
                "actionId": "allow_once",
                "scope": "once",
            }
        ]
        client.portal.call(gate.set)

    assert captured["approvals_already_resolved"] is True
    assert captured["resume_approvals"][0]["approved"] is True
    assert captured["resume_approvals"][0]["args"] == {"content": "echo hi"}
