import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.responses import FileResponse

from suzent.core.sent_snapshots import capture_snapshot
from suzent.mobile.media import (
    find_media,
    find_media_target,
    media_id,
    tool_media_paths,
    with_media,
)


def tool(name: str, metadata: dict, success: bool = True) -> dict:
    return {
        "type": "tool",
        "toolName": name,
        "output": json.dumps(
            {"success": success, "message": "done", "metadata": metadata}
        ),
    }


def test_media_paths_come_only_from_successful_media_tools() -> None:
    assert tool_media_paths(tool("check_video", {"saved_paths": ["/a/clip.mp4"]})) == [
        "/a/clip.mp4"
    ]
    assert tool_media_paths(tool("analyze_visual", {"visual_path": "/a/x.MOV"})) == [
        "/a/x.MOV"
    ]
    assert tool_media_paths(
        tool("generate_image", {"saved_paths": ["/a/1.png", "/a/1.png", "/a/n.txt"]})
    ) == ["/a/1.png"]
    assert (
        tool_media_paths(tool("check_video", {"saved_paths": ["/a/c.mp4"]}, False))
        == []
    )
    assert tool_media_paths(tool("read_file", {"saved_paths": ["/a/c.mp4"]})) == []
    assert (
        tool_media_paths({"type": "tool", "toolName": "speak", "output": "oops"}) == []
    )


def test_with_media_annotates_by_id_without_paths() -> None:
    messages = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "parts": [tool("speak", {"saved_paths": ["/a/s.mp3"]})]},
    ]
    annotated = with_media(messages)
    assert annotated[0] == messages[0]
    assert annotated[1]["parts"][0]["media"] == [
        {"id": media_id("/a/s.mp3"), "kind": "audio", "name": "s.mp3"}
    ]
    assert "media" not in messages[1]["parts"][0]
    assert find_media(messages, media_id("/a/s.mp3")) == ("/a/s.mp3", "audio/mpeg")
    assert find_media(messages, media_id("/etc/passwd")) is None


def test_send_file_shares_any_file_type() -> None:
    part = tool(
        "send_file", {"saved_paths": ["/a/report.pdf", "/a/clip.mp4", "/a/blob"]}
    )
    assert [
        item["kind"] for item in with_media([{"parts": [part]}])[0]["parts"][0]["media"]
    ] == [
        "file",
        "video",
        "file",
    ]
    assert find_media([{"parts": [part]}], media_id("/a/report.pdf")) == (
        "/a/report.pdf",
        "application/pdf",
    )
    assert find_media([{"parts": [part]}], media_id("/a/blob")) == (
        "/a/blob",
        "application/octet-stream",
    )
    # Other tools still only count media.
    assert (
        tool_media_paths(tool("check_video", {"saved_paths": ["/a/report.pdf"]})) == []
    )


def test_send_file_shows_files_even_when_the_chat_app_upload_failed() -> None:
    failed = tool("send_file", {"saved_paths": ["/a/report.pdf"]}, success=False)
    rejected = tool("send_file", {}, success=False)
    assert tool_media_paths(failed) == ["/a/report.pdf"]
    assert tool_media_paths(rejected) == []


def test_uploaded_images_are_previewable_without_tool_calls() -> None:
    path = "/workspace/uploads/photo.png"
    messages = [{"role": "user", "files": [{"filename": "photo.png", "path": path}]}]
    annotated = with_media(messages)
    assert annotated[0]["files"][0]["media"] == {
        "id": media_id(path),
        "kind": "image",
        "name": "photo.png",
    }
    assert "media" not in messages[0]["files"][0]
    assert find_media(messages, media_id(path)) == (path, "image/png")
    assert find_media([], media_id(path)) is None


def test_attachment_media_ignores_invalid_files_and_non_user_messages() -> None:
    files = [None, {}, {"path": 42}, {"path": ""}, {"path": "/workspace/a.pdf"}]
    messages = [{"role": "user", "files": files}]
    assert with_media(messages) == messages
    assert find_media(messages, media_id("/workspace/a.pdf")) is None
    other = [{"role": "assistant", "files": [{"path": "/workspace/a.png"}]}]
    assert with_media(other) == other
    assert find_media(other, media_id("/workspace/a.png")) is None


def test_versioned_send_file_produces_distinct_valid_hex_media_ids() -> None:
    snap_v1 = "a" * 64
    snap_v2 = "b" * 64
    messages = [
        {
            "role": "assistant",
            "parts": [
                tool(
                    "send_file",
                    {
                        "saved_paths": ["/workspace/fig1.png"],
                        "snapshots": {"/workspace/fig1.png": snap_v1},
                        "file_versions": {"/workspace/fig1.png": snap_v1[:16]},
                    },
                )
            ],
        },
        {
            "role": "assistant",
            "parts": [
                tool(
                    "send_file",
                    {
                        "saved_paths": ["/workspace/fig1.png"],
                        "snapshots": {"/workspace/fig1.png": snap_v2},
                        "file_versions": {"/workspace/fig1.png": snap_v2[:16]},
                    },
                )
            ],
        },
    ]

    annotated = with_media(messages)
    id_v1 = annotated[0]["parts"][0]["media"][0]["id"]
    id_v2 = annotated[1]["parts"][0]["media"][0]["id"]

    assert id_v1 != id_v2
    assert len(id_v1) == 32 and all(c in "0123456789abcdef" for c in id_v1)
    assert len(id_v2) == 32 and all(c in "0123456789abcdef" for c in id_v2)

    target_v1 = find_media_target(messages, id_v1)
    target_v2 = find_media_target(messages, id_v2)
    assert target_v1 is not None and target_v1.snapshot_id == snap_v1
    assert target_v2 is not None and target_v2.snapshot_id == snap_v2


async def test_mobile_media_endpoint_serves_v1_snapshot_after_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from suzent.api import resources

    snap_root = tmp_path / "chats" / ".sent_snapshots"
    fig = tmp_path / "fig1.png"
    fig.write_bytes(b"png-v1")
    snap_v1 = capture_snapshot(fig, chat_id="chat-m", root=snap_root)
    assert snap_v1.snapshot_id is not None

    # Overwrite and remove live file on disk.
    fig.write_bytes(b"png-v2")
    fig.unlink()

    messages = [
        {
            "role": "assistant",
            "parts": [
                tool(
                    "send_file",
                    {
                        "saved_paths": ["/workspace/fig1.png"],
                        "snapshots": {"/workspace/fig1.png": snap_v1.snapshot_id},
                        "file_versions": {"/workspace/fig1.png": snap_v1.version},
                    },
                )
            ],
        }
    ]
    wanted_id = media_id("/workspace/fig1.png", snap_v1.snapshot_id)

    fake_db = SimpleNamespace(
        get_chat=lambda cid: (
            SimpleNamespace(messages=messages) if cid == "chat-m" else None
        ),
        chat_log=SimpleNamespace(root=tmp_path / "chats"),
    )
    monkeypatch.setattr(resources, "authorize", lambda request, chat_id: None)
    monkeypatch.setattr(resources, "get_database", lambda: fake_db)
    monkeypatch.setattr("suzent.database.get_database", lambda: fake_db)

    response = await resources.media(
        SimpleNamespace(
            path_params={"chat_id": "chat-m", "media_id": wanted_id},
            headers={},
        )
    )
    assert isinstance(response, FileResponse)
    assert Path(response.path).read_bytes() == b"png-v1"
    assert "immutable" in response.headers["cache-control"]


def test_speak_media_includes_autoplay_volume_and_flac_across_compaction() -> None:
    from suzent.mobile.compact import compact_for_phone

    messages = [
        {
            "role": "assistant",
            "parts": [
                tool(
                    "speak",
                    {
                        "speech_id": "abc",
                        "text": "x" * 2000,
                        "autoplay": True,
                        "volume": 0.75,
                        "engine": "api",
                        "saved_paths": ["/a/speech.flac"],
                    },
                ),
                tool(
                    "speak",
                    {
                        "speech_id": "def",
                        "text": "quiet",
                        "autoplay": False,
                        "volume": 1.5,
                        "engine": "api",
                        "saved_paths": ["/a/quiet.wav"],
                    },
                ),
            ],
        }
    ]
    compacted = compact_for_phone(with_media(messages))
    first = compacted[0]["parts"][0]["media"]
    second = compacted[0]["parts"][1]["media"]
    assert first == [
        {
            "id": media_id("/a/speech.flac"),
            "kind": "audio",
            "name": "speech.flac",
            "autoplay": True,
            "volume": 0.75,
        }
    ]
    assert second == [
        {
            "id": media_id("/a/quiet.wav"),
            "kind": "audio",
            "name": "quiet.wav",
            "autoplay": False,
            "volume": 1.0,
        }
    ]
    assert find_media(messages, media_id("/a/speech.flac")) == (
        "/a/speech.flac",
        "audio/flac",
    )


async def test_mobile_media_endpoint_serves_live_overlay_before_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from suzent.api import resources
    from suzent.core.live_turn import LiveTurns
    from suzent.streaming import _DraftDisplayAccumulator

    clip = tmp_path / "speech_live.wav"
    clip.write_bytes(b"RIFF-live-audio")

    live_turns = LiveTurns(tmp_path / "chats")
    acc = _DraftDisplayAccumulator("chat-live", "run-1", live=live_turns)
    acc.apply(
        SimpleNamespace(
            type="TOOL_CALL_START", tool_call_id="tc-1", tool_call_name="speak"
        )
    )
    acc.apply(
        SimpleNamespace(
            type="TOOL_CALL_RESULT",
            tool_call_id="tc-1",
            content=json.dumps(
                {
                    "success": True,
                    "message": "Speech generated and saved.",
                    "metadata": {
                        "autoplay": True,
                        "volume": 0.8,
                        "saved_paths": [str(clip)],
                    },
                }
            ),
        )
    )
    payload = acc.tool_media_payload("tc-1")
    assert payload == {
        "toolCallId": "tc-1",
        "media": [
            {
                "id": media_id(str(clip)),
                "kind": "audio",
                "name": "speech_live.wav",
                "autoplay": True,
                "volume": 0.8,
            }
        ],
    }
    acc.publish_overlay()

    fake_db = SimpleNamespace(
        get_chat=lambda cid: (
            SimpleNamespace(messages=[]) if cid == "chat-live" else None
        ),
        chat_log=SimpleNamespace(root=tmp_path / "chats"),
    )
    fake_resolver = SimpleNamespace(resolve=lambda p: Path(p))
    monkeypatch.setattr(resources, "authorize", lambda request, chat_id: None)
    monkeypatch.setattr(resources, "get_database", lambda: fake_db)
    monkeypatch.setattr("suzent.core.live_turn.get_live_turns", lambda: live_turns)
    monkeypatch.setattr(
        "suzent.routes.sandbox_routes._get_resolver_for_request",
        lambda chat_id: fake_resolver,
    )

    response = await resources.media(
        SimpleNamespace(
            path_params={"chat_id": "chat-live", "media_id": media_id(str(clip))},
            headers={},
        )
    )
    assert isinstance(response, FileResponse)
    assert Path(response.path).read_bytes() == b"RIFF-live-audio"
