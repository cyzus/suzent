"""ACPManager serialises work per chat, never across chats."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from suzent.acp.manager import ACPManager


def _managed(chat_id: str, session_id: str) -> MagicMock:
    managed = MagicMock()
    managed.chat_id = chat_id
    managed.agent_id = "claude-code"
    managed.session_id = session_id
    managed.client.is_running = True
    managed.client.close = AsyncMock()
    return managed


@pytest.mark.asyncio
async def test_a_slow_session_load_does_not_block_other_chats():
    manager = ACPManager(registry=MagicMock())
    release = asyncio.Event()

    async def connect(chat_id, agent_id, cwd, session_id, permission_mode=""):
        if chat_id == "slow":
            await release.wait()
        return _managed(chat_id, session_id or "fresh")

    manager._connect = connect  # type: ignore[method-assign]

    slow = asyncio.create_task(manager.resume("slow", "claude-code", "s-1", "/tmp"))
    await asyncio.sleep(0)
    fast = await asyncio.wait_for(
        manager.resume("fast", "claude-code", "s-2", "/tmp"), timeout=1
    )
    assert fast.session_id == "s-2"
    await asyncio.wait_for(manager.close("fast"), timeout=1)
    assert not slow.done()

    release.set()
    assert (await slow).session_id == "s-1"


@pytest.mark.asyncio
async def test_concurrent_resumes_of_one_chat_connect_once():
    manager = ACPManager(registry=MagicMock())
    calls = 0

    async def connect(chat_id, agent_id, cwd, session_id, permission_mode=""):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        return _managed(chat_id, session_id)

    manager._connect = connect  # type: ignore[method-assign]

    first, second = await asyncio.gather(
        manager.resume("c", "claude-code", "s-1", "/tmp"),
        manager.resume("c", "claude-code", "s-1", "/tmp"),
    )
    assert calls == 1
    assert first is second


@pytest.mark.asyncio
async def test_a_connect_finishing_after_shutdown_is_closed_not_kept():
    manager = ACPManager(registry=MagicMock())
    manager.logins = MagicMock(shutdown=AsyncMock())
    release = asyncio.Event()
    managed = _managed("c", "s-1")

    async def connect(*_args, **_kwargs):
        await release.wait()
        return managed

    manager._connect = connect  # type: ignore[method-assign]

    pending = asyncio.create_task(manager.resume("c", "claude-code", "s-1", "/tmp"))
    await asyncio.sleep(0)
    await manager.shutdown()
    release.set()
    with pytest.raises(RuntimeError):
        await pending
    managed.client.close.assert_awaited_once()
    assert manager.list_active() == []
