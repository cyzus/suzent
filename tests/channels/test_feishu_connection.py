import asyncio
from types import SimpleNamespace

import pytest
import websockets
from lark_oapi.ws import client as lark_ws

from suzent.channels.base import UnifiedMessage
from suzent.channels.feishu import FeishuChannel
from suzent.core.social_brain import SocialBrain

CONFIG = {"app_id": "cli_1", "app_secret": "secret"}


async def test_disconnect_closes_the_long_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened, closed = asyncio.Event(), asyncio.Event()

    async def serve(connection) -> None:
        opened.set()
        await connection.wait_closed()
        closed.set()

    async with websockets.serve(serve, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        url = f"ws://127.0.0.1:{port}/?device_id=d&service_id=1"
        monkeypatch.setattr(lark_ws.Client, "_get_conn_url", lambda self: url)
        channel = FeishuChannel(CONFIG)
        await channel.connect()
        await asyncio.wait_for(opened.wait(), 5)
        await channel.disconnect()
        await asyncio.wait_for(closed.wait(), 5)
        await asyncio.to_thread(channel._ws_thread.join, 5)
        assert not channel._ws_thread.is_alive()


def test_lark_apps_use_the_lark_api() -> None:
    assert FeishuChannel(CONFIG).client._config.domain == "https://open.feishu.cn"
    lark = FeishuChannel({**CONFIG, "domain": "https://open.larksuite.com/"})
    assert lark.client._config.domain == "https://open.larksuite.com"


async def test_open_id_from_the_scan_authorizes_the_sender() -> None:
    """Feishu messages are keyed by Union ID, but a scan only returns the Open ID."""
    channel = FeishuChannel(CONFIG)
    received: list[UnifiedMessage] = []

    async def receive(message: UnifiedMessage) -> None:
        received.append(message)

    channel.set_callback(receive)
    message = SimpleNamespace(
        content='{"text": "hi"}',
        message_type="text",
        message_id="om_1",
        create_time="1700000000000",
        root_id=None,
        parent_id=None,
        chat_type="p2p",
    )
    ids = SimpleNamespace(union_id="on_1", open_id="ou_1", user_id=None)
    event = SimpleNamespace(message=message, sender=SimpleNamespace(sender_id=ids))
    await channel._handle_event(SimpleNamespace(event=event))

    assert received[0].sender_id == "on_1"
    assert SocialBrain(None, {"feishu": ["ou_1"]})._is_authorized(received[0])
    assert SocialBrain(None, {"feishu": ["on_1"]})._is_authorized(received[0])
    assert not SocialBrain(None, {"feishu": ["ou_2"]})._is_authorized(received[0])
