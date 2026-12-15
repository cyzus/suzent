import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.routes.chat_routes import fork_chat_route


def test_fork_route_returns_new_chat_and_restore_count(monkeypatch):
    monkeypatch.setattr(
        "suzent.core.fork.fork_chat",
        lambda chat_id, title=None, message_index=None: (
            f"{chat_id}-fork",
            ["one.py", "two.py"],
        ),
    )
    app = Starlette(
        routes=[
            Route(
                "/api/chats/{chat_id}/fork",
                fork_chat_route,
                methods=["POST"],
            )
        ]
    )

    response = TestClient(app).post(
        "/api/chats/chat-1/fork",
        json={"message_index": 4},
    )

    assert response.status_code == 200
    assert response.json() == {
        "new_chat_id": "chat-1-fork",
        "restored_files_count": 2,
    }


def test_fork_route_reports_invalid_history_point(monkeypatch):
    def reject_fork(*_args, **_kwargs):
        raise ValueError("up_to_message_index is outside the message history")

    monkeypatch.setattr("suzent.core.fork.fork_chat", reject_fork)
    app = Starlette(
        routes=[
            Route(
                "/api/chats/{chat_id}/fork",
                fork_chat_route,
                methods=["POST"],
            )
        ]
    )

    response = TestClient(app).post(
        "/api/chats/chat-1/fork",
        json={"message_index": 100},
    )

    assert response.status_code == 409
    assert "outside the message history" in response.json()["error"]


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        {"message_index": "4"},
        {"message_index": True},
        {"message_index": 0},
        {"unknown": "value"},
    ],
)
def test_fork_route_rejects_invalid_payloads(monkeypatch, body):
    def unexpected_fork(*_args, **_kwargs):
        raise AssertionError("fork_chat should not be called")

    monkeypatch.setattr("suzent.core.fork.fork_chat", unexpected_fork)
    app = Starlette(
        routes=[
            Route(
                "/api/chats/{chat_id}/fork",
                fork_chat_route,
                methods=["POST"],
            )
        ]
    )

    client = TestClient(app)
    response = (
        client.post(
            "/api/chats/chat-1/fork",
            content="null",
            headers={"Content-Type": "application/json"},
        )
        if body is None
        else client.post("/api/chats/chat-1/fork", json=body)
    )

    assert response.status_code == 422
    assert response.json()["error"] == "Invalid fork request"


def test_fork_route_includes_chat_summary_and_config_for_persisted_fork(
    temp_db, monkeypatch
):
    from suzent.routes import chat_routes

    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    monkeypatch.setattr(chat_routes, "get_database", lambda: temp_db)

    source_id = temp_db.create_chat(
        title="Original Conversation",
        config={"model": "openai/gpt-5", "tools": ["read_file"]},
        messages=[
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi there!"},
            {"role": "user", "content": "Second"},
            {"role": "assistant", "content": "Second reply"},
        ],
    )

    app = Starlette(
        routes=[
            Route(
                "/api/chats/{chat_id}/fork",
                fork_chat_route,
                methods=["POST"],
            ),
            Route(
                "/api/chats",
                chat_routes.get_chats,
                methods=["GET"],
            ),
        ]
    )

    client = TestClient(app)
    response = client.post(
        f"/api/chats/{source_id}/fork",
        json={"message_index": 2, "title": "My Fork"},
    )

    assert response.status_code == 200
    payload = response.json()
    new_chat_id = payload["new_chat_id"]
    assert payload["restored_files_count"] == 0
    assert "chat_summary" in payload
    assert "config" in payload

    # chat_summary must match GET /api/chats element schema identically
    list_response = client.get("/api/chats")
    assert list_response.status_code == 200
    listed_map = {item["id"]: item for item in list_response.json()["chats"]}
    assert new_chat_id in listed_map
    assert payload["chat_summary"] == listed_map[new_chat_id]
    assert payload["chat_summary"]["isRunning"] is False
    assert payload["chat_summary"]["title"] == "My Fork"
    assert payload["chat_summary"]["forkedFromChatId"] == source_id
    assert payload["chat_summary"]["forkedFromChatTitle"] == "Original Conversation"
    assert payload["chat_summary"]["forkedFromMessageIndex"] == 2

    assert payload["config"]["model"] == "openai/gpt-5"
    assert payload["config"]["tools"] == ["read_file"]
    assert payload["config"]["forked_from_chat_id"] == source_id
    assert payload["config"]["forked_from_message_index"] == 2
