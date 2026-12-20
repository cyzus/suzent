from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image
from pydantic_ai import BinaryContent, ToolReturn
from pydantic_ai.messages import ModelResponse, TextPart, ThinkingPart
from pydantic_ai.usage import RequestUsage

from suzent.core.model_factory import create_pydantic_ai_model
from suzent.core.role_router import RoleRouter
from suzent.tools.base import ToolErrorCode, ToolResult
from suzent.tools.creative.visual_analysis_tool import VisualAnalysisTool


def _tiny_png(size: tuple[int, int] = (4, 4), color=(10, 20, 30)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def mock_ctx():
    class MockSandbox:
        def __init__(self, workspace):
            self.workspace = workspace

    class MockDeps:
        def __init__(self):
            self.sandbox = MockSandbox(Path("/tmp/mock_workspace"))
            self.model_id = None
            self.chat_id = "test-chat"

    ctx = MagicMock()
    ctx.deps = MockDeps()
    ctx.model = MagicMock()
    ctx.model.model_name = None
    return ctx


def _response(
    text: str, *, input_tokens: int = 0, output_tokens: int = 0, thinking: str = ""
) -> ModelResponse:
    parts = []
    if thinking:
        parts.append(ThinkingPart(content=thinking))
    if text:
        parts.append(TextPart(content=text))
    return ModelResponse(
        parts=parts,
        usage=RequestUsage(input_tokens=input_tokens, output_tokens=output_tokens),
    )


def _router(
    *, vision: list[str] | None = None, primary: list[str] | None = None
) -> RoleRouter:
    router = RoleRouter()
    if primary is not None:
        router.set_role("primary", primary)
    if vision is not None:
        router.set_role("vision", vision)
    return router


@pytest.mark.asyncio
async def test_video_without_native_support_is_rejected(
    tmp_path: Path, mock_ctx
) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    resolver = MagicMock()
    resolver.resolve.return_value = video
    router = _router(vision=["openai/gpt-4.1"])
    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.core.providers.helpers.get_configured_provider_ids",
            return_value=set(),
        ),
        patch("suzent.core.providers.get_enabled_models_from_db", return_value=[]),
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
        ) as request_mock,
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(video), "Summarize")
    assert not result.success
    assert result.error_code == ToolErrorCode.INVALID_ARGUMENT
    assert "native video" in result.message
    request_mock.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "model",
    [
        "gemini/gemini-2.5-flash",
        "dashscope/qwen3-vl-plus",
        "openrouter/google/gemini-3.8-flash",
    ],
)
async def test_video_sends_binary_content_through_pydantic_ai(
    tmp_path: Path, mock_ctx, model: str
) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video with audio")
    resolver = MagicMock()
    resolver.resolve.return_value = video
    router = _router(vision=[model])
    fake_model = object()
    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=fake_model,
        ) as factory_mock,
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=_response("A person speaks."),
        ) as request_mock,
    ):
        result = await VisualAnalysisTool().forward(
            mock_ctx, str(video), "What happens?"
        )
    assert result.success
    assert result.metadata["analysis_mode"] == "native_video"
    assert result.metadata["model"] == model
    factory_mock.assert_called_once_with(model)
    sent_model, sent_messages = request_mock.await_args.args
    assert sent_model is fake_model
    parts = sent_messages[0].parts[0].content
    assert isinstance(parts[0], BinaryContent)
    assert parts[0].media_type == "video/mp4"
    assert parts[0].data == b"video with audio"
    assert parts[1] == "What happens?"


@pytest.mark.asyncio
async def test_dashscope_model_maps_video_binary_content_to_video_url() -> None:
    with patch("suzent.core.model_factory.resolve_api_key", return_value="sk-test"):
        model = create_pydantic_ai_model("dashscope/qwen3-vl-plus")
    mapped = await model._map_binary_content_item(
        BinaryContent(data=b"video", media_type="video/mp4")
    )
    assert mapped["type"] == "video_url"
    assert mapped["video_url"]["url"].startswith("data:video/mp4;base64,")


@pytest.mark.asyncio
async def test_image_vision_file_not_found(mock_ctx):
    mock_path = MagicMock()
    mock_path.exists.return_value = False

    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = mock_path

    with patch(
        "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
        return_value=mock_resolver,
    ):
        tool = VisualAnalysisTool()
        result = await tool.forward(mock_ctx, "does_not_exist.jpg", "What is this?")
        assert not result.success
        assert result.error_code == ToolErrorCode.FILE_NOT_FOUND


@pytest.mark.asyncio
async def test_image_vision_success_when_no_active_model(tmp_path: Path, mock_ctx):
    img = tmp_path / "test.png"
    img.write_bytes(_tiny_png())
    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = img
    router = _router(vision=["openai/gpt-4.1"])

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=object(),
        ) as factory_mock,
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=_response("A beautiful cyber tentacle."),
        ),
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, "test.png", "Describe")

    assert result.success
    assert "cyber tentacle" in result.message
    assert result.metadata["visual_path"] == str(img)
    factory_mock.assert_called_once_with("openai/gpt-4.1")


@pytest.mark.asyncio
async def test_active_vision_model_receives_direct_image_tool_return(
    tmp_path: Path, mock_ctx
):
    """Vision-capable main model gets the resized image directly without an extra LLM call."""
    img = tmp_path / "screen.png"
    img.write_bytes(_tiny_png(size=(2000, 1000), color=(20, 40, 60)))
    mock_ctx.deps.model_id = "anthropic/claude-sonnet-4-6"

    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = img

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
        ) as request_mock,
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(img), "Check layout")

    request_mock.assert_not_awaited()
    assert isinstance(result, ToolReturn)
    assert isinstance(result.return_value, ToolResult)
    assert result.return_value.success is True
    assert result.return_value.metadata["analysis_mode"] == "direct_image"
    assert result.return_value.metadata["model"] == "anthropic/claude-sonnet-4-6"
    assert result.return_value.metadata["resized"] is True
    assert result.return_value.metadata["width"] == 1568
    assert result.content is not None and len(result.content) == 1
    assert isinstance(result.content[0], BinaryContent)


@pytest.mark.asyncio
async def test_corrupt_image_returns_error_instead_of_poisoning_history(
    tmp_path: Path, mock_ctx
):
    img = tmp_path / "corrupt.png"
    img.write_bytes(b"<html>404 Not Found</html>")
    mock_ctx.deps.model_id = "anthropic/claude-sonnet-4-6"

    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = img

    with patch(
        "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
        return_value=mock_resolver,
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(img), "Describe")

    assert isinstance(result, ToolResult)
    assert not result.success
    assert result.error_code == ToolErrorCode.EXECUTION_FAILED


@pytest.mark.asyncio
async def test_active_relay_model_inherits_vision_and_receives_direct_image(
    tmp_path: Path, mock_ctx
):
    img = tmp_path / "screen.png"
    img.write_bytes(_tiny_png())
    mock_ctx.deps.model_id = "litellm_proxy/anthropic/claude-sonnet-4-6"

    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = img

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
        ) as request_mock,
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(img), "Describe")

    request_mock.assert_not_awaited()
    assert isinstance(result, ToolReturn)
    assert result.return_value.metadata["analysis_mode"] == "direct_image"
    assert (
        result.return_value.metadata["model"]
        == "litellm_proxy/anthropic/claude-sonnet-4-6"
    )


@pytest.mark.asyncio
async def test_independent_call_prefers_explicit_vision_role_over_active_model(
    tmp_path: Path, mock_ctx
):
    """When independent=True, an explicitly configured vision role takes priority over active model."""
    img = tmp_path / "screen.png"
    img.write_bytes(_tiny_png())
    mock_ctx.deps.model_id = "anthropic/claude-sonnet-4-6"

    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = img
    router = _router(vision=["openai/gpt-4.1"])

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=object(),
        ) as factory_mock,
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=_response("Explicit vision role answered."),
        ),
    ):
        result = await VisualAnalysisTool().forward(
            mock_ctx, str(img), "Describe", independent=True
        )

    assert isinstance(result, ToolResult)
    assert result.success
    factory_mock.assert_called_once_with("openai/gpt-4.1")
    assert result.metadata["model"] == "openai/gpt-4.1"


@pytest.mark.asyncio
async def test_independent_call_uses_active_model_when_vision_role_unset(
    tmp_path: Path, mock_ctx
):
    """When vision role is not explicitly configured, independent call uses the active vision model."""
    img = tmp_path / "screen.png"
    img.write_bytes(_tiny_png())
    mock_ctx.deps.model_id = "anthropic/claude-sonnet-4-6"

    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = img
    router = _router(primary=["openai/gpt-4.1"])

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=object(),
        ) as factory_mock,
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=_response("Active model handled independent call."),
        ),
    ):
        result = await VisualAnalysisTool().forward(
            mock_ctx, str(img), "Describe", independent=True
        )

    assert isinstance(result, ToolResult)
    assert result.success
    factory_mock.assert_called_once_with("anthropic/claude-sonnet-4-6")
    assert result.metadata["model"] == "anthropic/claude-sonnet-4-6"


@pytest.mark.asyncio
async def test_text_only_active_model_falls_back_to_vision_role(
    tmp_path: Path, mock_ctx
):
    img = tmp_path / "screen.png"
    img.write_bytes(_tiny_png())
    mock_ctx.deps.model_id = "deepseek/deepseek-chat"

    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = img
    router = _router(vision=["openai/gpt-4.1"])

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=object(),
        ) as factory_mock,
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=_response("Fallback saw it."),
        ),
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(img), "Describe")

    assert isinstance(result, ToolResult)
    assert result.success
    factory_mock.assert_called_once_with("openai/gpt-4.1")


@pytest.mark.asyncio
async def test_video_skips_image_only_active_model_and_falls_back_to_video_role(
    tmp_path: Path, mock_ctx
):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    mock_ctx.deps.model_id = "openai/gpt-4.1"

    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = video
    router = _router(vision=["gemini/gemini-2.5-flash"])

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=object(),
        ) as factory_mock,
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=_response("Video summary."),
        ) as request_mock,
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(video), "Summarize")

    assert result.success
    factory_mock.assert_called_once_with("gemini/gemini-2.5-flash")
    assert "max_tokens" not in request_mock.await_args.kwargs["model_settings"]


@pytest.mark.asyncio
async def test_video_prefers_explicit_vision_role_when_video_capable(
    tmp_path: Path, mock_ctx
):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    mock_ctx.deps.model_id = "gemini/gemini-2.5-flash"

    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = video
    router = _router(vision=["dashscope/qwen3-vl-plus"])

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=object(),
        ) as factory_mock,
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=_response("Explicit vision video model."),
        ),
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(video), "Summarize")

    assert result.success
    factory_mock.assert_called_once_with("dashscope/qwen3-vl-plus")


@pytest.mark.asyncio
async def test_video_uses_active_video_model_when_vision_role_unset(
    tmp_path: Path, mock_ctx
):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    mock_ctx.deps.model_id = "gemini/gemini-2.5-flash"

    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = video
    router = _router(primary=["dashscope/qwen3-vl-plus"])

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=object(),
        ) as factory_mock,
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=_response("Active video model."),
        ),
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(video), "Summarize")

    assert result.success
    factory_mock.assert_called_once_with("gemini/gemini-2.5-flash")


@pytest.mark.asyncio
async def test_image_vision_no_model(tmp_path: Path, mock_ctx):
    img = tmp_path / "img.jpg"
    img.write_bytes(_tiny_png())
    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = img
    router = _router()

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.core.providers.helpers.get_configured_provider_ids",
            return_value=set(),
        ),
        patch("suzent.core.providers.get_enabled_models_from_db", return_value=[]),
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(img), "Describe")

    assert not result.success
    assert result.error_code == ToolErrorCode.EXECUTION_FAILED
    assert "vision model" in result.message.lower()


@pytest.mark.asyncio
async def test_image_vision_too_large(mock_ctx):
    mock_stat = MagicMock()
    mock_stat.st_size = 50 * 1024 * 1024  # 50MB

    mock_path = MagicMock()
    mock_path.exists.return_value = True
    mock_path.is_file.return_value = True
    mock_path.stat.return_value = mock_stat
    mock_path.suffix = ".jpg"

    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = mock_path

    with patch(
        "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
        return_value=mock_resolver,
    ):
        tool = VisualAnalysisTool()
        result = await tool.forward(mock_ctx, "huge.jpg", "Describe")

        assert not result.success
        assert result.error_code == ToolErrorCode.FILE_TOO_LARGE


@pytest.mark.asyncio
async def test_a_self_hosted_vision_model_disables_thinking(tmp_path: Path, mock_ctx):
    img = tmp_path / "test.png"
    img.write_bytes(_tiny_png())
    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = img
    router = _router(vision=["sglang/qwen3-vl"])

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=object(),
        ),
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=_response("A photo of a server rack."),
        ) as request_mock,
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(img), "What?")

    assert result.success
    settings = request_mock.await_args.kwargs["model_settings"]
    assert settings["extra_body"]["chat_template_kwargs"]["enable_thinking"] is False


@pytest.mark.asyncio
async def test_an_empty_completion_is_an_error_not_an_empty_description(
    tmp_path: Path, mock_ctx
):
    img = tmp_path / "test.png"
    img.write_bytes(_tiny_png())
    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = img
    router = _router(vision=["sglang/qwen3-vl"])

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=object(),
        ),
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=_response("", thinking="ran out of budget"),
        ),
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(img), "What?")

    assert not result.success
    assert result.error_code == ToolErrorCode.EXECUTION_FAILED
    assert "empty completion" in result.message.lower()


def test_a_keyless_local_server_still_gets_a_credential():
    """The request is rewritten to `openai/`, and that adapter refuses to send
    anything without a key — it fails on the missing credential before it looks
    at api_base, so a keyless self-hosted server would be unreachable."""
    from suzent.llm import chat_completion_args

    with patch("suzent.llm.resolve_api_key", return_value=None):
        for model in ("vllm/qwen3-vl", "sglang/qwen3-vl"):
            _, kwargs = chat_completion_args(model)
            assert kwargs.get("api_key"), f"{model} would be sent without a credential"


@pytest.mark.asyncio
async def test_an_empty_completion_is_still_billed(tmp_path: Path, mock_ctx):
    """The answerless response is the expensive one — the tokens went to
    reasoning that never produced a description. Rejecting it before the ledger
    saw it understated the cost of exactly the calls that waste the most."""
    img = tmp_path / "test.png"
    img.write_bytes(_tiny_png())
    mock_resolver = MagicMock()
    mock_resolver.resolve.return_value = img
    router = _router(vision=["sglang/qwen3-vl"])

    tracker = MagicMock()
    tracker.log_cost = AsyncMock()

    with (
        patch(
            "suzent.tools.creative.visual_analysis_tool.get_or_create_path_resolver",
            return_value=mock_resolver,
        ),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.tools.creative.visual_analysis_tool.create_pydantic_ai_model",
            return_value=object(),
        ),
        patch(
            "suzent.tools.creative.visual_analysis_tool.model_request",
            new_callable=AsyncMock,
            return_value=_response("", input_tokens=1200, output_tokens=2000),
        ),
        patch("suzent.core.cost_tracker.get_cost_tracker", return_value=tracker),
    ):
        result = await VisualAnalysisTool().forward(mock_ctx, str(img), "What?")

    assert not result.success
    tracker.log_cost.assert_awaited_once()
    billed = tracker.log_cost.await_args.kwargs
    assert billed["input_tokens"] == 1200
    assert billed["output_tokens"] == 2000
