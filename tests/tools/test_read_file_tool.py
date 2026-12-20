import asyncio
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from PIL import Image
from pydantic_ai import Agent, BinaryContent, ToolReturn
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from suzent.core.code_mode import CodeModeEventsCapability, build_code_mode
from suzent.core.role_router import RoleRouter
from suzent.tools.base import ToolErrorCode
from suzent.tools.filesystem.read_file_tool import ReadFileResult, ReadFileTool
from suzent.tools.registry import get_tool_function


class _Resolver:
    def resolve(self, path):
        return Path(path)


def _ctx(tmp_path, *, model_id: str | None = None):
    deps = SimpleNamespace(
        path_resolver=_Resolver(),
        chat_id="test-chat",
        sandbox_enabled=False,
        custom_volumes=[],
        workspace_root=str(tmp_path),
        model_id=model_id,
    )
    return SimpleNamespace(deps=deps)


def _make_png(
    path: Path, size: tuple[int, int] = (240, 120), color=(30, 120, 200)
) -> Path:
    img = Image.new("RGB", size, color=color)
    buf = BytesIO()
    img.save(buf, format="PNG")
    path.write_bytes(buf.getvalue())
    return path


@pytest.mark.asyncio
async def test_reads_utf16_text_file(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("hello utf16", encoding="utf-16")

    result = await ReadFileTool().forward(_ctx(tmp_path), str(file_path))

    assert result.success
    assert "hello utf16" in result.message


@pytest.mark.asyncio
async def test_rejects_binary_text_file(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_bytes(b"\x00\x01\x02\x03")

    result = await ReadFileTool().forward(_ctx(tmp_path), str(file_path))

    assert not result.success
    assert result.error_code == ToolErrorCode.BINARY_FILE
    assert "binary" in result.message.lower()


@pytest.mark.asyncio
async def test_rejects_oversized_file(monkeypatch, tmp_path):
    from suzent.tools.filesystem import read_file_tool

    monkeypatch.setattr(read_file_tool, "MAX_READ_FILE_SIZE", 3)
    file_path = tmp_path / "big.txt"
    file_path.write_text("12345", encoding="utf-8")

    result = await ReadFileTool().forward(_ctx(tmp_path), str(file_path))

    assert not result.success
    assert result.error_code == ToolErrorCode.FILE_TOO_LARGE
    assert "File too large to read" in result.message


@pytest.mark.asyncio
async def test_reads_line_slice_with_offset_and_limit(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("a\nb\nc\nd\n", encoding="utf-8")

    result = await ReadFileTool().forward(
        _ctx(tmp_path), str(file_path), offset=2, limit=2
    )

    assert result.success
    assert "[Lines 2-3 of 4]" in result.message
    normalized = result.message.replace("\r\n", "\n")
    assert "b\n" in normalized
    assert "c\n" in normalized
    assert "d\n" not in normalized


@pytest.mark.asyncio
async def test_reports_resolved_path_for_the_file_preview(tmp_path):
    file_path = tmp_path / "notes.md"
    file_path.write_text("a\nb\n", encoding="utf-8")

    result = await ReadFileTool().forward(_ctx(tmp_path), str(file_path))

    assert result.success
    assert result.metadata["abs_path"] == str(file_path)
    assert "abs_path" in ReadFileTool.model_excluded_metadata


@pytest.mark.asyncio
async def test_reads_image_directly_as_multimodal_tool_return_for_vision_model(
    tmp_path,
):
    img_path = _make_png(tmp_path / "large_ui.png", size=(2400, 1200))

    result = await ReadFileTool().forward(
        _ctx(tmp_path, model_id="anthropic/claude-sonnet-4-6"), str(img_path)
    )

    assert isinstance(result, ToolReturn)
    assert isinstance(result.return_value, ReadFileResult)
    assert result.return_value.success is True
    meta = result.return_value.metadata
    assert meta["analysis_mode"] == "direct_image"
    assert meta["abs_path"] == str(img_path)
    assert meta["resized"] is True
    assert meta["width"] == 1568
    assert meta["height"] == 784
    assert meta["original_width"] == 2400
    assert meta["original_height"] == 1200
    assert result.content is not None and len(result.content) == 1
    part = result.content[0]
    assert isinstance(part, BinaryContent)
    assert part.media_type in {"image/jpeg", "image/png"}
    with Image.open(BytesIO(part.data)) as decoded:
        assert max(decoded.size) <= 1568


@pytest.mark.asyncio
async def test_reads_image_via_vision_fallback_for_text_only_model(tmp_path):
    img_path = _make_png(tmp_path / "chart.png", size=(320, 200))
    router = RoleRouter()
    router.set_role("vision", ["openai/gpt-4.1"])

    with (
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=object(),
        ) as factory_mock,
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=ModelResponse(
                parts=[TextPart(content="Bar chart showing Q4 growth.")]
            ),
        ),
    ):
        result = await ReadFileTool().forward(
            _ctx(tmp_path, model_id="deepseek/deepseek-chat"), str(img_path)
        )

    assert isinstance(result, ReadFileResult)
    assert result.success is True
    assert "Bar chart showing Q4 growth." in result.message
    assert result.metadata["analysis_mode"] == "vision_fallback"
    assert result.metadata["model"] == "openai/gpt-4.1"
    assert result.metadata["abs_path"] == str(img_path)
    factory_mock.assert_called_once_with("openai/gpt-4.1")


@pytest.mark.asyncio
async def test_reads_image_errors_cleanly_for_text_only_model_without_vision_fallback(
    tmp_path,
):
    img_path = _make_png(tmp_path / "photo.png")
    router = RoleRouter()

    with (
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.core.providers.helpers.get_configured_provider_ids",
            return_value=set(),
        ),
        patch("suzent.core.providers.get_enabled_models_from_db", return_value=[]),
    ):
        result = await ReadFileTool().forward(
            _ctx(tmp_path, model_id="deepseek/deepseek-chat"), str(img_path)
        )

    assert isinstance(result, ReadFileResult)
    assert not result.success
    assert result.error_code == ToolErrorCode.BINARY_FILE
    assert "vision" in result.message.lower()


@pytest.mark.asyncio
async def test_reads_corrupt_image_returns_error_without_multimodal_return(tmp_path):
    bad_img = tmp_path / "broken.png"
    bad_img.write_bytes(b"<html>not an image</html>")

    result = await ReadFileTool().forward(
        _ctx(tmp_path, model_id="anthropic/claude-sonnet-4-6"), str(bad_img)
    )

    assert isinstance(result, ReadFileResult)
    assert not result.success
    assert result.error_code == ToolErrorCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_read_file_image_inside_code_mode_delivers_image_without_base64_in_ui_event(
    tmp_path,
):
    img_path = _make_png(tmp_path / "diagram.png", size=(160, 120))
    read_fn = get_tool_function("ReadFileTool")
    assert read_fn is not None

    seen_media: list[BinaryContent] = []

    async def respond(messages, info: AgentInfo):
        last = messages[-1]
        if isinstance(last, ModelRequest) and any(
            p.part_kind == "tool-return" for p in last.parts
        ):
            for part in last.parts:
                content = getattr(part, "content", None)
                if isinstance(content, list):
                    seen_media.extend(
                        item for item in content if isinstance(item, BinaryContent)
                    )
            yield "Inspected diagram."
            return
        snippet = f"await read_file(file_path={str(img_path)!r})"
        yield {
            0: DeltaToolCall(
                name="run_code",
                json_args=json.dumps({"code": snippet}),
                tool_call_id="call_cm_1",
            )
        }

    queue: asyncio.Queue = asyncio.Queue()
    deps = SimpleNamespace(
        path_resolver=_Resolver(),
        chat_id="test-chat",
        sandbox_enabled=False,
        custom_volumes=[],
        workspace_root=str(tmp_path),
        model_id="anthropic/claude-sonnet-4-6",
        ui_event_queue=queue,
    )
    agent = Agent(
        FunctionModel(stream_function=respond),
        tools=[read_fn],
        capabilities=[build_code_mode(), CodeModeEventsCapability()],
    )

    async def consume(ctx, events):
        async for _ in events:
            pass

    res = await agent.run("look at diagram", deps=deps, event_stream_handler=consume)

    assert res.output == "Inspected diagram."
    assert len(seen_media) == 1
    assert seen_media[0].media_type == "image/png"

    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    tool_result_events = [
        e for e in events if str(e.type) == "EventType.TOOL_CALL_RESULT"
    ]
    assert len(tool_result_events) == 1
    parsed = json.loads(tool_result_events[0].content)
    assert parsed["success"] is True
    assert parsed["metadata"]["analysis_mode"] == "direct_image"
    assert "return_value" not in parsed
