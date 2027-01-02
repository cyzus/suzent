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


async def test_concurrent_chat_send_rejects_second_request_while_prewriting(
    monkeypatch, temp_db
):
    """A second /chat/send arriving during off-loop prewrite must get 409, not supersede."""
    import asyncio
    import threading
    from unittest.mock import MagicMock

    from suzent.core.chat_processor import ChatProcessor
    from suzent.routes import chat_routes

    monkeypatch.setattr(chat_routes, "get_database", lambda: temp_db)
    chat_id = temp_db.create_chat("Concurrent send", {})

    entered = threading.Event()
    release = threading.Event()
    prewrite_calls: list[str] = []

    def slow_prewrite(cid, msg, files, client_message_id=None):
        prewrite_calls.append(msg)
        entered.set()
        assert release.wait(5), "prewrite was never released"
        return msg, True

    async def fake_process_turn(*args, **kwargs):
        yield 'data: {"type": "RUN_FINISHED"}\n\n'

    monkeypatch.setattr(chat_routes, "prewrite_prompt", slow_prewrite)
    monkeypatch.setattr(ChatProcessor, "process_turn", fake_process_turn)

    def _make_request(payload: dict):
        req = MagicMock()

        async def _json():
            return payload

        req.json = _json
        return req

    req1 = _make_request({"chat_id": chat_id, "message": "first"})
    req2 = _make_request({"chat_id": chat_id, "message": "second"})

    task1 = asyncio.create_task(chat_routes.chat_send(req1))
    await asyncio.to_thread(entered.wait, 3)

    resp2 = await chat_routes.chat_send(req2)
    release.set()
    resp1 = await task1

    # Wait for the background turn task spawned by resp1 to settle.
    if chat_routes._chat_send_tasks:
        await asyncio.gather(
            *list(chat_routes._chat_send_tasks), return_exceptions=True
        )

    assert resp1.status_code == 202
    assert resp2.status_code == 409
    assert prewrite_calls == ["first"]
    assert chat_id not in chat_routes._in_flight_chat_sends


async def test_overlapping_steer_send_keeps_newest_steer_as_owner(monkeypatch, temp_db):
    """If an earlier /chat/steer-send finishes prewrite after a newer steer, it must not clobber."""
    import asyncio
    import threading
    from unittest.mock import MagicMock

    from suzent.core.chat_processor import ChatProcessor
    from suzent.routes import chat_routes

    monkeypatch.setattr(chat_routes, "get_database", lambda: temp_db)
    chat_id = temp_db.create_chat("Overlapping steer", {})

    first_entered = threading.Event()
    release_first = threading.Event()
    started_steers: list[str] = []

    def staged_prewrite(cid, msg, files, client_message_id=None):
        if msg == "older":
            first_entered.set()
            assert release_first.wait(5), "older steer prewrite was never released"
        return msg, True

    async def fake_process_steer(*args, **kwargs):
        started_steers.append(kwargs["steer_message"])
        yield 'data: {"type": "RUN_FINISHED"}\n\n'

    monkeypatch.setattr(chat_routes, "prewrite_prompt", staged_prewrite)
    monkeypatch.setattr(ChatProcessor, "process_steer", fake_process_steer)

    def _make_request(payload: dict):
        req = MagicMock()

        async def _json():
            return payload

        req.json = _json
        return req

    task1 = asyncio.create_task(
        chat_routes.steer_chat_send(
            _make_request({"chat_id": chat_id, "message": "older"})
        )
    )
    await asyncio.to_thread(first_entered.wait, 3)

    resp2 = await chat_routes.steer_chat_send(
        _make_request({"chat_id": chat_id, "message": "newer"})
    )
    release_first.set()
    resp1 = await task1

    if chat_routes._chat_send_tasks:
        await asyncio.gather(
            *list(chat_routes._chat_send_tasks), return_exceptions=True
        )

    assert resp1.status_code == 202
    assert resp2.status_code == 202
    assert started_steers == ["newer"]
    assert chat_id not in chat_routes._in_flight_stream_tokens


async def test_steer_during_pending_chat_send_supersedes_original_send(
    monkeypatch, temp_db
):
    """A /chat/steer-send arriving while /chat/send is prewriting must not be clobbered."""
    import asyncio
    import threading
    from unittest.mock import MagicMock

    from suzent.core.chat_processor import ChatProcessor
    from suzent.routes import chat_routes

    monkeypatch.setattr(chat_routes, "get_database", lambda: temp_db)
    chat_id = temp_db.create_chat("Send then steer", {})

    send_entered = threading.Event()
    release_send = threading.Event()
    started: list[tuple[str, str]] = []

    def staged_prewrite(cid, msg, files, client_message_id=None):
        if msg == "original":
            send_entered.set()
            assert release_send.wait(5), "original send prewrite was never released"
        return msg, True

    async def fake_process_turn(*args, **kwargs):
        started.append(("send", kwargs["message_content"]))
        yield 'data: {"type": "RUN_FINISHED"}\n\n'

    async def fake_process_steer(*args, **kwargs):
        started.append(("steer", kwargs["steer_message"]))
        yield 'data: {"type": "RUN_FINISHED"}\n\n'

    monkeypatch.setattr(chat_routes, "prewrite_prompt", staged_prewrite)
    monkeypatch.setattr(ChatProcessor, "process_turn", fake_process_turn)
    monkeypatch.setattr(ChatProcessor, "process_steer", fake_process_steer)

    def _make_request(payload: dict):
        req = MagicMock()

        async def _json():
            return payload

        req.json = _json
        return req

    send_task = asyncio.create_task(
        chat_routes.chat_send(
            _make_request({"chat_id": chat_id, "message": "original"})
        )
    )
    await asyncio.to_thread(send_entered.wait, 3)

    steer_resp = await chat_routes.steer_chat_send(
        _make_request({"chat_id": chat_id, "message": "redirect"})
    )
    release_send.set()
    send_resp = await send_task

    if chat_routes._chat_send_tasks:
        await asyncio.gather(
            *list(chat_routes._chat_send_tasks), return_exceptions=True
        )

    assert send_resp.status_code == 202
    assert steer_resp.status_code == 202
    assert started == [("steer", "redirect")]
    assert chat_id not in chat_routes._in_flight_chat_sends
    assert chat_id not in chat_routes._in_flight_stream_tokens


async def test_concurrent_append_chat_message_preserves_both_rows(temp_db):
    """Concurrent worker-thread appends to the same chat must not drop either prompt."""
    import asyncio

    chat_id = temp_db.create_chat("Concurrent append", {})

    r1, r2 = await asyncio.gather(
        asyncio.to_thread(
            temp_db.append_chat_message,
            chat_id,
            {"role": "user", "content": "steer-one"},
        ),
        asyncio.to_thread(
            temp_db.append_chat_message,
            chat_id,
            {"role": "user", "content": "steer-two"},
        ),
    )

    assert r1 is True
    assert r2 is True
    chat = temp_db.get_chat(chat_id)
    contents = [m["content"] for m in chat.messages]
    assert set(contents) == {"steer-one", "steer-two"}
    assert len(contents) == 2
