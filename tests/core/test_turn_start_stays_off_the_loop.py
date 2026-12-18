"""Work at the start of a turn and in a voice call that once froze the event loop."""

import pytest

from suzent.database import ChatDatabase


def test_agent_deps_read_the_chat_row_without_its_messages(
    temp_db: ChatDatabase, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    folder = tmp_path / "granted"
    folder.mkdir()
    chat_id = temp_db.create_chat(
        "Long chat", {"permission_mode": "plan", "sandbox_enabled": False}
    )
    temp_db.update_chat(chat_id, working_directory=str(folder))

    def load_whole_chat(*_args, **_kwargs):
        raise AssertionError("build_agent_deps loaded every message of the chat")

    monkeypatch.setattr(temp_db, "get_chat", load_whole_chat)

    from suzent.core.context_injection import build_agent_deps

    deps = build_agent_deps(
        chat_id=chat_id,
        user_id="user-1",
        config={
            "sandbox_enabled": False,
            "workspace_root": str(tmp_path / "workspace"),
            "sandbox_data_path": str(tmp_path / "sandbox"),
            "memory_enabled": False,
        },
    )

    assert deps.cwd == str(folder)
    assert deps.permission_mode == "plan"


def test_a_voice_call_rechecks_the_desktop_plugin_at_most_every_few_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from suzent.voice import realtime

    now = [100.0]
    monkeypatch.setattr(realtime.time, "monotonic", lambda: now[0])
    answers = iter([True, False])
    calls: list[float] = []

    def discover() -> bool:
        calls.append(now[0])
        return next(answers)

    enabled = realtime._rechecked_at_most_every(discover, seconds=5.0)

    assert [enabled() for _ in range(50)] == [True] * 50
    now[0] += 4.9
    assert enabled() is True
    now[0] += 0.1
    assert enabled() is False
    assert calls == [100.0, 105.0]
