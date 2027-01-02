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


def test_a_voice_call_rechecks_the_desktop_plugin_at_most_once_a_second(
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

    enabled = realtime._rechecked_at_most_every(discover)

    assert [enabled() for _ in range(50)] == [True] * 50
    now[0] += 0.9
    assert enabled() is True
    now[0] += 0.1
    assert enabled() is False
    assert calls == pytest.approx([100.0, 101.0])


@pytest.mark.asyncio
async def test_build_agent_deps_in_worker_thread_preserves_event_loop_for_social_brain(
    temp_db: ChatDatabase, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    import asyncio
    from types import SimpleNamespace

    from suzent.core import social_brain
    from suzent.core.context_injection import build_agent_deps

    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    fake_manager = object()
    monkeypatch.setattr(
        social_brain,
        "get_active_social_brain",
        lambda: SimpleNamespace(channel_manager=fake_manager),
    )

    chat_id = temp_db.create_chat("Desktop social", {"sandbox_enabled": False})
    loop = asyncio.get_running_loop()

    deps = await asyncio.to_thread(
        build_agent_deps,
        chat_id=chat_id,
        user_id="user-1",
        config={
            "sandbox_enabled": False,
            "workspace_root": str(tmp_path / "workspace"),
            "sandbox_data_path": str(tmp_path / "sandbox"),
            "memory_enabled": False,
        },
        event_loop=loop,
    )

    assert deps.channel_manager is fake_manager
    assert deps.event_loop is loop


@pytest.mark.asyncio
async def test_get_or_create_agent_runs_off_loop_and_honors_mid_build_invalidation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    import threading

    from suzent import agent_manager

    agent_manager.invalidate_agent()
    monkeypatch.setattr(agent_manager, "agent_lock", asyncio.Lock())

    entered = threading.Event()
    release = threading.Event()
    loop_thread_id = threading.get_ident()
    builds: list[tuple[int, object]] = []

    def slow_create_agent(_config):
        agent = object()
        builds.append((threading.get_ident(), agent))
        if len(builds) == 1:
            entered.set()
            assert release.wait(5), "create_agent was never released"
        return agent

    monkeypatch.setattr(agent_manager, "create_agent", slow_create_agent)

    cfg = {"model": "gemini/gemini-test"}
    task = asyncio.create_task(agent_manager.get_or_create_agent(cfg))
    await asyncio.to_thread(entered.wait, 3)

    # Event loop stays responsive while create_agent runs off-thread.
    await asyncio.sleep(0.01)

    # Invalidation during an in-flight build must prevent the stale agent from being cached.
    agent_manager.invalidate_agent()
    release.set()

    first = await task
    assert builds[0][0] != loop_thread_id
    assert agent_manager.agent_instance is None

    second = await agent_manager.get_or_create_agent(cfg)
    assert second is not first
    assert len(builds) == 2
    assert agent_manager.agent_instance is second

    agent_manager.invalidate_agent()
