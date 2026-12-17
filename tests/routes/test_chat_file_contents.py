import json

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.routes import chat_routes


def test_desktop_chat_load_leaves_out_file_snapshots(monkeypatch) -> None:
    output = json.dumps(
        {
            "success": True,
            "metadata": {
                "file_path": "a.py",
                "added_lines": 1,
                "removed_lines": 0,
                "old_content": "x" * 10_000,
                "new_content": "y" * 10_000,
            },
        }
    )
    part = {
        "type": "tool",
        "toolName": "edit_file",
        "toolCallId": "c1",
        "output": output,
    }

    async def payload(chat_id, **kwargs):
        return {"id": chat_id, "messages": [{"role": "assistant", "parts": [part]}]}

    monkeypatch.setattr(chat_routes, "load_chat_payload", payload)
    monkeypatch.setattr(chat_routes, "_fast_desktop_chat_etag", lambda *a, **k: None)
    client = TestClient(
        Starlette(routes=[Route("/chats/{chat_id}", chat_routes.get_chat)])
    )

    body = client.get("/chats/abc?limit=60").json()

    metadata = json.loads(body["messages"][0]["parts"][0]["output"])["metadata"]
    assert "old_content" not in metadata
    assert "new_content" not in metadata
    assert metadata["contents_omitted"] is True
    assert metadata["added_lines"] == 1
    assert part["output"] == output
