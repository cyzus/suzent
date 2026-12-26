"""Tests for chat route streaming and non-streaming modes."""

from unittest.mock import patch

from starlette.testclient import TestClient

from suzent.server import app

client = TestClient(app)


@patch("suzent.core.chat_processor.ChatProcessor.process_turn")
def test_chat_non_streaming(mock_process_turn):
    async def mock_generator(*args, **kwargs):
        yield 'data: {"type": "TEXT_MESSAGE_CONTENT", "delta": "Hello world"}\n\n'

    mock_process_turn.return_value = mock_generator()

    # Test stream=False via JSON
    response = client.post(
        "/chat",
        json={"message": "hi", "stream": False},
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    data = response.json()
    assert "response" in data
    assert data["response"] == "Hello world"


@patch("suzent.core.chat_processor.ChatProcessor.process_turn")
def test_chat_streaming_default(mock_process_turn):
    async def mock_generator(*args, **kwargs):
        yield 'data: {"type": "test"}\n\n'

    mock_process_turn.return_value = mock_generator()

    # Test default (stream=True)
    response = client.post(
        "/chat",
        json={"message": "hi"},
    )

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]


@patch("suzent.core.chat_processor.ChatProcessor.process_turn")
def test_a_heartbeat_stream_gets_the_check_in_prompt(
    mock_process_turn, monkeypatch, tmp_path, temp_db
):
    from suzent.core import heartbeat
    from suzent.routes import chat_routes

    async def mock_generator(*args, **kwargs):
        yield 'data: {"type": "test"}\n\n'

    mock_process_turn.return_value = mock_generator()
    (tmp_path / "heartbeat.md").write_text("- check email\n", encoding="utf-8")
    monkeypatch.setattr(temp_db, "get_project_dir", lambda chat_id: tmp_path)
    monkeypatch.setattr(heartbeat, "get_database", lambda: temp_db)
    monkeypatch.setattr(chat_routes, "get_database", lambda: temp_db)
    runner = heartbeat.HeartbeatRunner()
    monkeypatch.setattr(heartbeat, "get_active_heartbeat", lambda: runner)
    chat_id = temp_db.create_chat("Deploy", {})

    response = client.post(
        "/chat", json={"message": "", "chat_id": chat_id, "is_heartbeat": True}
    )

    assert response.status_code == 200
    sent = str(mock_process_turn.call_args)
    assert "Background Heartbeat Check" in sent
    assert "- check email" in sent
