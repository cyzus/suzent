"""Tests for desktop GET /chats/{id} fast path and ETag/304 conditional caching."""

from __future__ import annotations

import json
import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.core.live_turn import get_live_turns
from suzent.database import ChatDatabase
from suzent.routes import chat_routes


@pytest.fixture
def desktop_client(temp_db: ChatDatabase, monkeypatch):
    monkeypatch.setattr(chat_routes, "get_database", lambda: temp_db)
    app = Starlette(
        routes=[Route("/chats/{chat_id}", chat_routes.get_chat, methods=["GET"])]
    )
    with TestClient(app) as client:
        yield client, temp_db


def test_desktop_get_chat_skips_full_fold_and_returns_etag_304(
    desktop_client, monkeypatch
) -> None:
    client, db = desktop_client
    state = json.dumps(
        {
            "model_id": "openai/gpt-4.1",
            "message_history": [
                {"kind": "request", "parts": [{"content": "x" * 2048}]}
            ],
        }
    ).encode("utf-8")
    chat_id = db.create_chat(
        "Fast desktop chat",
        {"model": "openai/gpt-4.1"},
        [
            {"role": "user", "content": "hello"},
            {
                "role": "assistant",
                "content": "world",
                "parts": [{"type": "text", "text": "world"}],
            },
        ],
        agent_state=state,
    )
    db.update_chat(chat_id, context_usage={"context_tokens": 420, "input_tokens": 420})
    db.chat_log.forget(chat_id)

    # Full fold() must never be invoked for a modern desktop chat read.
    def fail_fold(*args, **kwargs):
        raise AssertionError("desktop get_chat should not call chat_log.fold()")

    monkeypatch.setattr(db.chat_log, "fold", fail_fold)

    first = client.get(f"/chats/{chat_id}")
    assert first.status_code == 200
    body = first.json()
    assert body["title"] == "Fast desktop chat"
    assert len(body["messages"]) == 2
    assert body["contextUsage"]["context_tokens"] == 420
    assert "agent_state" not in body
    etag = first.headers.get("etag")
    assert etag and etag.startswith('W/"')
    assert first.headers.get("cache-control") == "no-store"

    # Conditional 304 must skip load_chat_payload and logged_messages completely.
    async def fail_load(*args, **kwargs):
        raise AssertionError("304 fast-path should not call load_chat_payload()")

    monkeypatch.setattr(chat_routes, "load_chat_payload", fail_load)
    cached = client.get(f"/chats/{chat_id}", headers={"If-None-Match": etag})
    assert cached.status_code == 304
    assert cached.content == b""
    assert cached.headers.get("etag") == etag


def test_desktop_etag_invalidates_on_message_meta_heartbeat_and_live_overlay(
    desktop_client,
) -> None:
    client, db = desktop_client
    chat_id = db.create_chat(
        "Initial title",
        {"model": "openai/gpt-4.1"},
        [{"role": "user", "content": "first"}],
    )
    db.update_chat(chat_id, context_usage={"context_tokens": 10})

    r1 = client.get(f"/chats/{chat_id}")
    assert r1.status_code == 200
    etag1 = r1.headers["etag"]

    # 1) Appending a message invalidates ETag
    db.append_chat_message(chat_id, {"role": "assistant", "content": "second"})
    r2 = client.get(f"/chats/{chat_id}", headers={"If-None-Match": etag1})
    assert r2.status_code == 200
    assert len(r2.json()["messages"]) == 2
    etag2 = r2.headers["etag"]
    assert etag2 != etag1

    # 2) Updating metadata (title) invalidates ETag
    db.update_chat(chat_id, title="Renamed title")
    r3 = client.get(f"/chats/{chat_id}", headers={"If-None-Match": etag2})
    assert r3.status_code == 200
    assert r3.json()["title"] == "Renamed title"
    etag3 = r3.headers["etag"]
    assert etag3 != etag2

    # 3) Creating/modifying heartbeat.md invalidates ETag
    hb_path = db.get_project_dir(chat_id) / "heartbeat.md"
    hb_path.parent.mkdir(parents=True, exist_ok=True)
    hb_path.write_text("Check status every hour.", encoding="utf-8")
    r4 = client.get(f"/chats/{chat_id}", headers={"If-None-Match": etag3})
    assert r4.status_code == 200
    assert r4.json()["config"]["heartbeat_instructions"] == "Check status every hour."
    etag4 = r4.headers["etag"]
    assert etag4 != etag3

    # 4) Active live streaming overlay bypasses fast 304 and serves merged draft
    live = get_live_turns()
    live.publish(
        chat_id,
        {
            "role": "assistant",
            "content": "streaming now...",
            "parts": [{"type": "text", "text": "streaming now..."}],
            "_streaming_run_id": "run-live-1",
            "_streaming_draft": True,
        },
    )
    try:
        r5 = client.get(f"/chats/{chat_id}", headers={"If-None-Match": etag4})
        assert r5.status_code == 200
        assert any(
            m.get("_streaming_run_id") == "run-live-1" for m in r5.json()["messages"]
        )
    finally:
        live.retract(chat_id, "run-live-1")


def test_acp_chat_without_context_tokens_does_not_fold_agent_state(
    desktop_client, monkeypatch
) -> None:
    client, db = desktop_client
    chat_id = db.create_chat(
        "ACP session",
        {"runtime": "acp", "acp_agent_id": "codex"},
        [{"role": "user", "content": "hi"}],
    )
    db.chat_log.forget(chat_id)

    def fail_fold(*args, **kwargs):
        raise AssertionError("ACP chat load should not call chat_log.fold()")

    monkeypatch.setattr(db.chat_log, "fold", fail_fold)

    res = client.get(f"/chats/{chat_id}")
    assert res.status_code == 200
    assert res.json()["title"] == "ACP session"


def test_logged_messages_disk_cache_survives_restart_and_invalidates(tmp_path) -> None:
    from suzent.database.chat_log import ChatEventLog

    log = ChatEventLog(tmp_path / "logs")
    log.PERSIST_CACHE_MIN_BYTES = 128
    log.PERSIST_CACHE_REFRESH_BYTES = 64
    chat_id = "big-chat"
    log_path = log.path(chat_id)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    events = [
        {
            "v": 1,
            "seq": 1,
            "ts": "2026-12-08T00:00:00+00:00",
            "type": "chat.created",
            "data": {"messages": []},
        },
        {
            "v": 1,
            "seq": 2,
            "ts": "2026-12-08T00:00:01+00:00",
            "type": "history.splice",
            "data": {"start": 0, "delete": 0, "insert": [{"blob": "H" * 1024}]},
        },
        {
            "v": 1,
            "seq": 3,
            "ts": "2026-12-08T00:00:02+00:00",
            "type": "message.append",
            "data": {"role": "user", "content": "hello before restart"},
        },
    ]
    log_path.write_text(
        "".join(json.dumps(e, separators=(",", ":")) + "\n" for e in events),
        encoding="utf-8",
    )

    msgs, _ = log.logged_messages(chat_id)
    assert msgs == [{"role": "user", "content": "hello before restart"}]
    cache_file = log._messages_cache_path(chat_id)
    assert cache_file.exists()

    # Append a new message after cache was written
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "v": 1,
                    "seq": 4,
                    "ts": "2026-12-08T00:00:03+00:00",
                    "type": "message.append",
                    "data": {"role": "assistant", "content": "after restart"},
                },
                separators=(",", ":"),
            )
            + "\n"
        )

    # Fresh ChatEventLog instance simulates a backend restart (empty memory cache).
    restarted = ChatEventLog(tmp_path / "logs")
    restarted.PERSIST_CACHE_MIN_BYTES = 128
    restarted.PERSIST_CACHE_REFRESH_BYTES = 64
    applied_lines: list[bytes] = []
    orig_apply = restarted._apply_message_line

    def spy_apply(line, messages, run_ends):
        applied_lines.append(line)
        return orig_apply(line, messages, run_ends)

    restarted._apply_message_line = spy_apply  # type: ignore[method-assign]
    msgs_after, _ = restarted.logged_messages(chat_id)
    assert [m["content"] for m in msgs_after or []] == [
        "hello before restart",
        "after restart",
    ]
    # Only the single appended tail line was scanned — history.splice was never touched!
    assert len(applied_lines) == 1

    # Retiring the chat removes its disk cache file cleanly.
    restarted.retire(chat_id)
    assert not cache_file.exists()


def test_logged_messages_disk_cache_refreshes_across_small_incremental_reads(
    tmp_path,
) -> None:
    from suzent.database.chat_log import ChatEventLog

    log = ChatEventLog(tmp_path / "logs")
    log.PERSIST_CACHE_MIN_BYTES = 128
    log.PERSIST_CACHE_REFRESH_BYTES = 400
    chat_id = "incremental-chat"
    log_path = log.path(chat_id)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    initial_events = [
        {
            "v": 1,
            "seq": 1,
            "ts": "2026-12-08T00:00:00+00:00",
            "type": "chat.created",
            "data": {"messages": []},
        },
        {
            "v": 1,
            "seq": 2,
            "ts": "2026-12-08T00:00:01+00:00",
            "type": "message.append",
            "data": {"role": "user", "content": "init " + ("x" * 150)},
        },
    ]
    log_path.write_text(
        "".join(json.dumps(e, separators=(",", ":")) + "\n" for e in initial_events),
        encoding="utf-8",
    )

    log.logged_messages(chat_id)
    cache_file = log._messages_cache_path(chat_id)
    first_offset = json.loads(cache_file.read_bytes())["complete_offset"]

    # Ten small appends (~110 B each, well below the 400 B refresh threshold per step),
    # interleaved with warm logged_messages() reads. Cumulative growth > 1,000 B must
    # refresh the persisted disk snapshot instead of staying stuck at first_offset.
    for i in range(10):
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(
                    {
                        "v": 1,
                        "seq": 3 + i,
                        "ts": "2026-12-08T00:01:00+00:00",
                        "type": "message.append",
                        "data": {
                            "role": "assistant",
                            "content": f"step-{i}-" + ("a" * 30),
                        },
                    },
                    separators=(",", ":"),
                )
                + "\n"
            )
        msgs, _ = log.logged_messages(chat_id)
        assert len(msgs or []) == 2 + i

    refreshed_offset = json.loads(cache_file.read_bytes())["complete_offset"]
    assert refreshed_offset > first_offset
    assert log_path.stat().st_size - refreshed_offset < log.PERSIST_CACHE_REFRESH_BYTES


def test_selective_gzip_skips_direct_loopback_but_compresses_remote_and_proxied() -> (
    None
):
    from starlette.responses import JSONResponse
    from suzent.api.compression import SelectiveGZipMiddleware

    async def payload(_request):
        return JSONResponse({"data": "hello world " * 200})

    app = Starlette(routes=[Route("/json", payload)])
    app.add_middleware(SelectiveGZipMiddleware, minimum_size=256, compresslevel=5)

    # Direct loopback skips gzip
    with TestClient(app, client=("127.0.0.1", 55555)) as local_client:
        res = local_client.get("/json", headers={"Accept-Encoding": "gzip"})
        assert res.status_code == 200
        assert res.headers.get("content-encoding") is None

        # Proxied loopback (X-Forwarded-For) still compresses
        proxied = local_client.get(
            "/json",
            headers={"Accept-Encoding": "gzip", "X-Forwarded-For": "203.0.113.9"},
        )
        assert proxied.status_code == 200
        assert proxied.headers.get("content-encoding") == "gzip"

    # Remote peer still compresses
    with TestClient(app, client=("192.0.2.1", 55555)) as remote_client:
        res = remote_client.get("/json", headers={"Accept-Encoding": "gzip"})
        assert res.status_code == 200
        assert res.headers.get("content-encoding") == "gzip"


def test_desktop_chat_pagination_slices_before_media_and_tracks_citations(
    desktop_client, monkeypatch
):
    """Desktop ?limit/&before paginates, skips resolving older $media, and preserves earlier citations."""
    client, db = desktop_client
    chat_id = db.create_chat("Paginated Chat", {})
    huge_old_blob = "X" * (80 * 1024)
    messages = [
        {"role": "user", "content": "turn 0"},
        {
            "role": "assistant",
            "content": "old answer with huge payload and citation",
            "parts": [
                {
                    "type": "citation-sources",
                    "citationSources": [
                        {
                            "id": "t0_src_1",
                            "title": "Old Source",
                            "url": "https://example.com/old",
                        }
                    ],
                },
                {"type": "text", "content": huge_old_blob},
            ],
        },
    ]
    for i in range(1, 6):
        messages.append({"role": "user", "content": f"user {i}"})
        messages.append({"role": "assistant", "content": f"assistant {i}"})
    assert db.update_chat(chat_id, messages=messages)

    monkeypatch.setattr(chat_routes, "is_background_streaming", lambda _cid: False)

    resolved_batches: list[int] = []
    orig_resolve = db.chat_log.resolve_media

    def spy_resolve(batch):
        resolved_batches.append(len(batch))
        return orig_resolve(batch)

    monkeypatch.setattr(db.chat_log, "resolve_media", spy_resolve)

    # Initial tail page (last 4 raw messages out of 12)
    res_tail = client.get(f"/chats/{chat_id}?limit=4")
    assert res_tail.status_code == 200
    body_tail = res_tail.json()
    assert body_tail["totalMessages"] == 12
    assert body_tail["messageOffset"] == 8
    assert body_tail["hasMoreMessages"] is True
    assert len(body_tail["messages"]) == 4
    assert body_tail["messages"][0]["content"] == "user 4"
    assert body_tail["messages"][-1]["content"] == "assistant 5"
    # Earlier citation from turn 0 is preserved for cross-turn badge resolution
    assert body_tail["earlierCitationSources"] == [
        {"id": "t0_src_1", "title": "Old Source", "url": "https://example.com/old"}
    ]
    # Only the 4-message slice was passed to resolve_media, not all 12 messages
    assert resolved_batches == [4]

    # Paginated ETag differs from unpaginated ETag and serves fast 304
    tail_etag = res_tail.headers["ETag"]
    res_full = client.get(f"/chats/{chat_id}")
    assert res_full.headers["ETag"] != tail_etag

    res_tail_304 = client.get(
        f"/chats/{chat_id}?limit=4", headers={"If-None-Match": tail_etag}
    )
    assert res_tail_304.status_code == 304

    # Page backwards with before=8 to fetch [4..8), then before=4 to fetch [0..4)
    body_mid = client.get(f"/chats/{chat_id}?limit=4&before=8").json()
    assert body_mid["messageOffset"] == 4
    assert body_mid["hasMoreMessages"] is True
    assert [m["content"] for m in body_mid["messages"]] == [
        "user 2",
        "assistant 2",
        "user 3",
        "assistant 3",
    ]

    body_first = client.get(f"/chats/{chat_id}?limit=4&before=4").json()
    assert body_first["messageOffset"] == 0
    assert body_first["hasMoreMessages"] is False
    assert len(body_first["messages"]) == 4
    # Older $media blob IS resolved when the user actually paginates back to it
    assert body_first["messages"][1]["parts"][1]["content"] == huge_old_blob


def test_desktop_chat_pagination_snaps_to_turn_boundary_and_validates_params(
    desktop_client, monkeypatch
):
    """Pagination never splits a tool-call turn across pages and rejects invalid query params."""
    client, db = desktop_client
    chat_id = db.create_chat("Tool Turn Boundary", {})
    messages = [
        {"role": "user", "content": "q0"},
        {"role": "assistant", "content": "a0"},
        {"role": "user", "content": "q1"},
        {
            "role": "assistant",
            "content": "calling tool",
            "tool_calls": [
                {"id": "tc1", "function": {"name": "read_file", "arguments": "{}"}}
            ],
        },
        {"role": "tool", "tool_call_id": "tc1", "name": "read_file", "content": "ok"},
        {
            "role": "assistant",
            "content": "final answer",
            "_resumed_tool_call_ids": ["tc1"],
        },
        {"role": "user", "content": "q2"},
        {"role": "assistant", "content": "a2"},
    ]
    assert db.update_chat(chat_id, messages=messages)

    monkeypatch.setattr(chat_routes, "is_background_streaming", lambda _cid: False)

    # limit=3 would naively start at index 5 ("final answer" continuation).
    # Turn-boundary alignment walks back to the start of that turn (user "q1" at index 2).
    res = client.get(f"/chats/{chat_id}?limit=3")
    assert res.status_code == 200
    body = res.json()
    assert body["messageOffset"] == 2
    assert body["hasMoreMessages"] is True
    assert body["messages"][0]["content"] == "q1"
    assert len(body["messages"]) == 6

    # Invalid query params return 400
    for qs in ("limit=0", "limit=501", "limit=abc", "before=-1"):
        bad_res = client.get(f"/chats/{chat_id}?{qs}")
        assert bad_res.status_code == 400
