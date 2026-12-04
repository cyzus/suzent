import pytest

from suzent.channels.base import SocialChannel
from suzent.channels.manager import ChannelManager


class RecordingChannel(SocialChannel):
    def __init__(self) -> None:
        super().__init__("recording", {})
        self.messages: list[str] = []

    async def connect(self):
        return None

    async def disconnect(self):
        return None

    async def send_message(self, target_id: str, content: str, **kwargs) -> bool:
        self.messages.append(content)
        return True

    async def send_file(
        self, target_id: str, file_path: str, caption: str = None, **kwargs
    ) -> bool:
        return True


@pytest.mark.asyncio
async def test_send_message_never_exposes_pua_to_social_driver():
    manager = ChannelManager()
    channel = RecordingChannel()
    manager.register_channel(channel)

    await manager.send_message(
        "recording",
        "recipient",
        "Fact\ue200cite\ue202t0_src_1\ue201.",
        citation_sources=[
            {
                "id": "t0_src_1",
                "type": "webpage",
                "title": "Evidence",
                "url": "https://example.com/evidence",
            }
        ],
    )

    assert channel.messages == [
        "Fact [1].\n\nSources:\n[1] Evidence — https://example.com/evidence"
    ]
    assert not any("\ue200" <= char <= "\uf8ff" for char in channel.messages[0])


@pytest.mark.asyncio
async def test_send_stream_holds_markers_split_across_chunks():
    manager = ChannelManager()
    channel = RecordingChannel()
    manager.register_channel(channel)

    async def stream():
        yield "Fact\ue200ci"
        yield "te\ue202t0_src_1\ue201."

    await manager.send_stream("recording", "recipient", stream())

    assert channel.messages == ["Fact."]
    assert not any("\ue200" <= char <= "\uf8ff" for char in channel.messages[0])


@pytest.mark.asyncio
async def test_send_stream_resolves_split_markers_when_sources_are_known():
    manager = ChannelManager()
    channel = RecordingChannel()
    manager.register_channel(channel)

    async def stream():
        yield "Fact\ue200ci"
        yield "te\ue202t0_src_1\ue201."

    await manager.send_stream(
        "recording",
        "recipient",
        stream(),
        citation_sources=[
            {
                "id": "t0_src_1",
                "type": "webpage",
                "title": "Evidence",
                "url": "https://example.com/evidence",
            }
        ],
    )

    assert channel.messages == [
        "Fact [1].\n\nSources:\n[1] Evidence — https://example.com/evidence"
    ]


class StreamingChannel(RecordingChannel):
    async def send_stream(self, target_id: str, stream, **kwargs) -> bool:
        self.messages.append("".join([chunk async for chunk in stream]))
        return True


@pytest.mark.asyncio
@pytest.mark.parametrize("channel_cls", [RecordingChannel, StreamingChannel])
async def test_send_stream_splits_messages_on_breaks(channel_cls):
    from suzent.channels.base import MESSAGE_BREAK

    manager = ChannelManager()
    channel = channel_cls()
    manager.register_channel(channel)

    async def stream():
        for part in [
            MESSAGE_BREAK,
            "First ",
            "part",
            MESSAGE_BREAK,
            MESSAGE_BREAK,
            "Second",
            MESSAGE_BREAK,
        ]:
            yield part

    assert await manager.send_stream("recording", "recipient", stream()) is True
    assert channel.messages == ["First part", "Second"]


@pytest.mark.asyncio
async def test_social_message_tool_resolves_historical_citation_sources():
    import asyncio
    from types import SimpleNamespace
    from suzent.tools.social_message_tool import SocialMessageTool

    manager = ChannelManager()
    channel = RecordingChannel()
    manager.register_channel(channel)

    tool = SocialMessageTool()
    deps = SimpleNamespace(
        channel_manager=manager,
        event_loop=asyncio.get_running_loop(),
        social_context={"platform": "recording", "target_id": "recipient"},
        citation_manager=None,
        historical_citation_sources=[
            {
                "id": "t10_src_70",
                "type": "webpage",
                "title": "Historical Evidence",
                "url": "https://example.com/history",
            }
        ],
    )
    ctx = SimpleNamespace(deps=deps)

    result = await asyncio.to_thread(
        tool.forward,
        ctx,
        message="Recall\ue200cite\ue202t10_src_70\ue201.",
    )
    assert result.success is True
    assert channel.messages == [
        "Recall [1].\n\nSources:\n[1] Historical Evidence — https://example.com/history"
    ]
