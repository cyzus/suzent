"""Tests for mobile message loading optimizations: pagination, ETag/304, gzip, compaction."""

from __future__ import annotations

import gzip
import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.api.compression import SelectiveGZipMiddleware
from suzent.api.router import resource_routes
from suzent.auth_boundary import AuthBoundaryMiddleware
from suzent.database.chat_log import ChatEventLog
from suzent.mobile.client_api import client_routes
from suzent.mobile.compact import (
    COMPACTION_SUMMARY_MARKERS,
    MAX_TOOL_TEXT,
    compact_for_phone,
    slice_messages_window,
)
from suzent.mobile.pairing import ClientPermissions, PairingStore
from suzent.routes.mobile_routes import mobile_routes


def _grant(store: PairingStore, **permissions):
    invite = store.invite()
    pickup = store.claim(invite["pairing_id"], invite["invitation"], "Phone", "ios")
    store.decide(invite["pairing_id"], ClientPermissions(**permissions))
    return store.collect(invite["pairing_id"], pickup["pickup_secret"])


# ---------------------------------------------------------------------------
# SelectiveGZipMiddleware
# ---------------------------------------------------------------------------


def test_selective_gzip_compresses_json_and_skips_sse_and_media() -> None:
    big_json = {"items": ["hello world " * 40 for _ in range(10)]}

    async def json_endpoint(_: Request) -> JSONResponse:
        return JSONResponse(big_json)

    async def sse_endpoint(_: Request) -> StreamingResponse:
        async def gen():
            yield b"data: hello\n\n" * 100

        return StreamingResponse(gen(), media_type="text/event-stream")

    async def png_endpoint(_: Request) -> Response:
        return Response(b"\x89PNG" + b"\x00" * 4096, media_type="image/png")

    app = Starlette(
        routes=[
            Route("/json", json_endpoint),
            Route("/sse", sse_endpoint),
            Route("/img", png_endpoint),
        ]
    )
    app.add_middleware(SelectiveGZipMiddleware, minimum_size=512, compresslevel=5)

    with TestClient(app) as client:
        # Compressed JSON when client accepts gzip
        res = client.get("/json", headers={"Accept-Encoding": "gzip"})
        assert res.status_code == 200
        assert res.headers.get("content-encoding") == "gzip"
        assert "Accept-Encoding" in res.headers.get("vary", "")
        assert res.json() == big_json

        # Uncompressed when Accept-Encoding does not include gzip
        plain = client.get("/json", headers={"Accept-Encoding": "identity"})
        assert plain.status_code == 200
        assert "content-encoding" not in plain.headers
        assert plain.json() == big_json

        # Range requests are not gzipped
        ranged = client.get(
            "/json", headers={"Accept-Encoding": "gzip", "Range": "bytes=0-10"}
        )
        assert "content-encoding" not in ranged.headers

        # SSE streams are never buffered or gzipped
        sse = client.get("/sse", headers={"Accept-Encoding": "gzip"})
        assert "content-encoding" not in sse.headers
        assert b"data: hello" in sse.content

        # Binary media is never re-compressed
        img = client.get("/img", headers={"Accept-Encoding": "gzip"})
        assert "content-encoding" not in img.headers


def test_selective_gzip_handles_large_async_payload() -> None:
    huge_payload = {"text": "abcdefghij" * 8_000}

    async def huge_endpoint(_: Request) -> JSONResponse:
        return JSONResponse(huge_payload)

    app = Starlette(routes=[Route("/huge", huge_endpoint)])
    app.add_middleware(SelectiveGZipMiddleware, minimum_size=512, compresslevel=5)

    with TestClient(app) as client:
        res = client.get("/huge", headers={"Accept-Encoding": "gzip"})
        assert res.status_code == 200
        assert res.headers.get("content-encoding") == "gzip"
        assert res.json() == huge_payload


# ---------------------------------------------------------------------------
# Compact & Window Slicing
# ---------------------------------------------------------------------------


def test_compact_drops_duplicate_assistant_content_but_keeps_compaction_and_user() -> (
    None
):
    assistant_with_parts = {
        "role": "assistant",
        "content": "Long duplicated reply " * 200,
        "parts": [{"type": "text", "text": "Long duplicated reply " * 200}],
    }
    assistant_no_parts = {"role": "assistant", "content": "Legacy plain reply"}
    compaction = {
        "role": "assistant",
        "content": f"{COMPACTION_SUMMARY_MARKERS[0]}\nsummary body",
        "parts": [{"type": "text", "text": "summary"}],
    }
    user_msg = {
        "role": "user",
        "content": "User prompt",
        "parts": [{"type": "text", "text": "User prompt"}],
    }

    compacted = compact_for_phone(
        [assistant_with_parts, assistant_no_parts, compaction, user_msg]
    )
    assert "content" not in compacted[0]
    assert compacted[0]["parts"] == assistant_with_parts["parts"]
    assert compacted[1]["content"] == "Legacy plain reply"
    assert compacted[2]["content"].startswith(COMPACTION_SUMMARY_MARKERS[0])
    assert compacted[3]["content"] == "User prompt"


def test_compact_keeps_priority_keys_within_tighter_budget() -> None:
    raw = json.dumps(
        {
            "success": False,
            "error": "command failed",
            "path": "src/main.py",
            "stdout": "line\n" * 5_000,
            "extra_blob": "z" * 10_000,
        }
    )
    [msg] = compact_for_phone(
        [
            {
                "role": "assistant",
                "parts": [
                    {
                        "type": "tool",
                        "toolName": "run_command",
                        "toolCallId": "c1",
                        "args": json.dumps(
                            {"command": "pytest", "content": "x" * 5_000}
                        ),
                        "output": raw,
                    }
                ],
            }
        ]
    )
    part = msg["parts"][0]
    assert part["truncated"] is True
    assert len(part["output"]) <= MAX_TOOL_TEXT
    parsed_out = json.loads(part["output"])
    assert parsed_out["success"] is False
    assert parsed_out["error"] == "command failed"
    assert parsed_out["path"] == "src/main.py"
    parsed_args = json.loads(part["args"])
    assert parsed_args["command"] == "pytest"


def test_slice_messages_window_aligns_turn_boundaries_and_pages_cleanly() -> None:
    # Build 12 turns: each turn has 1 user + 2 assistant/tool messages = 36 messages
    messages = []
    for turn in range(12):
        messages.append({"role": "user", "content": f"q{turn}"})
        messages.append(
            {"role": "assistant", "parts": [{"type": "tool", "toolCallId": f"t{turn}"}]}
        )
        messages.append(
            {"role": "assistant", "parts": [{"type": "text", "text": f"a{turn}"}]}
        )

    # Legacy (no params) returns full list
    full, offset, total, has_more = slice_messages_window(messages)
    assert len(full) == 36 and offset == 0 and total == 36 and has_more is False

    # Tail page of 10 snaps backward from index 26 (assistant) to index 24 (user of turn 8)
    page1, offset1, total1, has_more1 = slice_messages_window(messages, limit=10)
    assert total1 == 36
    assert offset1 == 24
    assert page1[0]["role"] == "user" and page1[0]["content"] == "q8"
    assert has_more1 is True

    # Walk backward with `before` until offset 0, verifying zero gaps and zero duplicates
    collected = list(page1)
    cursor = offset1
    while cursor > 0:
        page, next_offset, _, more = slice_messages_window(
            messages, limit=10, before=cursor
        )
        assert next_offset < cursor
        assert next_offset + len(page) == cursor
        collected = page + collected
        cursor = next_offset
        assert more == (cursor > 0)
    assert collected == messages


# ---------------------------------------------------------------------------
# End-to-End Mobile Chat Pagination + ETag/304 + Fast-Path Revocation
# ---------------------------------------------------------------------------


@pytest.fixture
def mobile_app(tmp_path, monkeypatch):
    store = PairingStore(tmp_path / "clients.json")
    app = Starlette(routes=[*mobile_routes, *client_routes, *resource_routes])
    app.state.mobile_store = store
    app.add_middleware(AuthBoundaryMiddleware)
    app.add_middleware(SelectiveGZipMiddleware, minimum_size=256)

    records = {
        "shared": SimpleNamespace(
            id="shared",
            title="Long chat",
            config={},
            updated_at=datetime(2026, 12, 8, 12, 0),
        )
    }
    db = SimpleNamespace(
        get_chat=records.get,
        get_chat_config=lambda cid: records[cid].config if cid in records else None,
        get_chat_projects=lambda ids: {
            cid: ("p1", "Home") for cid in ids if cid in records
        },
        get_pinned_chat_ids=lambda ids: set(),
        get_chat_titles=lambda ids: {
            cid: records[cid].title for cid in ids if cid in records
        },
    )
    monkeypatch.setattr("suzent.api.resources.get_database", lambda: db)
    monkeypatch.setattr(
        "suzent.core.providers.get_preferred_chat_model", lambda: "test/model"
    )
    monkeypatch.setattr(
        "suzent.core.providers.get_enabled_models_from_db",
        lambda: ["test/model"],
    )
    with TestClient(app, client=("192.0.2.1", 1234)) as client:
        result = _grant(store, chat_ids=["shared"])
        client.headers["Authorization"] = f"Bearer {result['token']}"
        yield client, store, result["device"]["device_id"], db


def test_mobile_chat_pagination_etag_304_and_gzip(mobile_app, monkeypatch) -> None:
    client, store, device_id, _ = mobile_app
    transcript = [
        {
            "role": "user" if i % 2 == 0 else "assistant",
            "content": f"message {i} " + ("x" * 60),
        }
        for i in range(30)
    ]

    async def detail(chat_id, *, include_runtime=False):
        return {
            "id": chat_id,
            "title": "Long chat",
            "messages": transcript,
            "isRunning": False,
        }

    monkeypatch.setattr("suzent.routes.chat_routes.load_chat_payload", detail)

    # Session advertises message_pagination capability
    assert client.get("/api/v1/session").json()["message_pagination"] == 1

    # Tail window fetch (gzipped + ETag)
    first = client.get(
        "/api/v1/chats/shared?include_models=false&limit=10",
        headers={"Accept-Encoding": "gzip"},
    )
    assert first.status_code == 200
    assert first.headers.get("content-encoding") == "gzip"
    etag = first.headers.get("etag")
    assert etag and etag.startswith('W/"')
    body = first.json()
    assert body["totalMessages"] == 30
    assert body["messageOffset"] == 20
    assert body["hasMoreMessages"] is True
    assert len(body["messages"]) == 10
    assert body["messages"][0]["content"].startswith("message 20 ")

    # Conditional revalidation with matching ETag -> 304 Not Modified (0 bytes)
    cached = client.get(
        "/api/v1/chats/shared?include_models=false&limit=10",
        headers={"If-None-Match": etag},
    )
    assert cached.status_code == 304
    assert cached.content == b""
    assert cached.headers.get("etag") == etag

    # Loading older page with `before`
    older = client.get("/api/v1/chats/shared?include_models=false&limit=10&before=20")
    assert older.status_code == 200
    older_body = older.json()
    assert older_body["messageOffset"] == 10
    assert older_body["hasMoreMessages"] is True
    assert len(older_body["messages"]) == 10
    assert older_body["messages"][-1]["content"].startswith("message 19 ")

    # New message changes ETag -> 200 OK instead of 304
    transcript.append({"role": "user", "content": "newest message"})
    updated = client.get(
        "/api/v1/chats/shared?include_models=false&limit=10",
        headers={"If-None-Match": etag},
    )
    assert updated.status_code == 200
    assert updated.headers.get("etag") != etag
    assert updated.json()["totalMessages"] == 31

    # Revoked token gets 401 even with matching If-None-Match
    new_etag = updated.headers["etag"]
    store.revoke(device_id)
    revoked = client.get(
        "/api/v1/chats/shared?include_models=false&limit=10",
        headers={"If-None-Match": new_etag},
    )
    assert revoked.status_code == 401


def test_fast_path_etag_skips_transcript_read_on_304(
    tmp_path, mobile_app, monkeypatch
) -> None:
    client, _, _, db = mobile_app
    chat_log = ChatEventLog(tmp_path / "logs")
    log_path = chat_log.path("shared")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        '{"v":1,"seq":1,"ts":"2026-12-08T00:00:00Z","type":"chat.created","data":{}}\n'
    )
    db.chat_log = chat_log

    loads = 0

    async def detail(chat_id, *, include_runtime=False):
        nonlocal loads
        loads += 1
        return {
            "id": chat_id,
            "title": "Long chat",
            "messages": [{"role": "user", "content": "hi"}],
            "isRunning": False,
        }

    monkeypatch.setattr("suzent.routes.chat_routes.load_chat_payload", detail)

    first = client.get("/api/v1/chats/shared?include_models=false&limit=40")
    assert first.status_code == 200
    assert loads == 1
    etag = first.headers["etag"]

    # Second call with matching If-None-Match hits fast-path 304 WITHOUT calling load_chat_payload!
    second = client.get(
        "/api/v1/chats/shared?include_models=false&limit=40",
        headers={"If-None-Match": etag},
    )
    assert second.status_code == 304
    assert loads == 1

    # Appending to the log file invalidates the fast-path ETag immediately
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(
            '{"v":1,"seq":2,"ts":"2026-12-08T00:01:00Z","type":"message.append","data":{}}\n'
        )
    third = client.get(
        "/api/v1/chats/shared?include_models=false&limit=40",
        headers={"If-None-Match": etag},
    )
    assert third.status_code == 200
    assert loads == 2
    assert third.headers["etag"] != etag


def test_gzip_bytes_match_standard_rfc1952() -> None:
    payload = json.dumps(
        {"messages": [{"role": "assistant", "text": "hello " * 100}]}
    ).encode()
    compressed = gzip.compress(payload, compresslevel=5)
    assert len(compressed) < len(payload) // 4
    assert gzip.decompress(compressed) == payload


def test_logged_messages_skips_history_and_reads_tail_incrementally(tmp_path) -> None:
    from suzent.core.display_log import recover_logged_run_timing

    chat_log = ChatEventLog(tmp_path / "logs")
    log_path = chat_log.path("chat-fast")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # Write opening event, a huge history.splice line, a legacy assistant message, and a splice
    events = [
        {
            "v": 1,
            "seq": 1,
            "ts": "2026-12-08T10:00:00+00:00",
            "type": "chat.created",
            "data": {"messages": [{"role": "user", "content": "q0"}]},
        },
        {
            "v": 1,
            "seq": 2,
            "ts": "2026-12-08T10:00:01+00:00",
            "type": "history.splice",
            "data": {"start": 0, "delete": 0, "insert": ["huge-state" * 200]},
        },
        {
            "v": 1,
            "seq": 3,
            "ts": "2026-12-08T10:00:05+00:00",
            "type": "message.append",
            "data": {
                "role": "assistant",
                "content": "a0",
                "_streaming_run_id": "run-1",
                "timestamp": "2026-12-08T10:00:02+00:00",
            },
        },
    ]
    log_path.write_text(
        "".join(json.dumps(ev) + "\n" for ev in events), encoding="utf-8"
    )

    msgs, run_ends = chat_log.logged_messages("chat-fast")
    assert msgs is not None
    assert [m["content"] for m in msgs] == ["q0", "a0"]
    assert run_ends == {"run-1": "2026-12-08T10:00:05+00:00"}

    recovered = recover_logged_run_timing(msgs, run_ends=run_ends)
    assert recovered[1]["run_finished_at"] == "2026-12-08T10:00:05+00:00"
    assert recovered[1]["run_timing_source"] == "log_append"

    # Append a new message + meta.set -> incremental tail seek should pick it up cleanly
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "v": 1,
                    "seq": 4,
                    "ts": "2026-12-08T10:01:00+00:00",
                    "type": "meta.set",
                    "data": {"title": "Updated"},
                }
            )
            + "\n"
        )
        handle.write(
            json.dumps(
                {
                    "v": 1,
                    "seq": 5,
                    "ts": "2026-12-08T10:01:02+00:00",
                    "type": "message.append",
                    "data": {"role": "user", "content": "q1"},
                }
            )
            + "\n"
        )
    msgs2, run_ends2 = chat_log.logged_messages("chat-fast")
    assert msgs2 is not None
    assert [m["content"] for m in msgs2] == ["q0", "a0", "q1"]
    assert run_ends2 == {"run-1": "2026-12-08T10:00:05+00:00"}

    # Deleting chat resets cached messages to None
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "v": 1,
                    "seq": 6,
                    "ts": "2026-12-08T10:02:00+00:00",
                    "type": "chat.deleted",
                    "data": {},
                }
            )
            + "\n"
        )
    msgs3, run_ends3 = chat_log.logged_messages("chat-fast")
    assert msgs3 is None
    assert run_ends3 == {}
