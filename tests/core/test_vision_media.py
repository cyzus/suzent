"""Tests for shared vision media preparation, routing, and sliding-window pruning."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PIL import Image
from pydantic_ai import Agent, BinaryContent, RunContext, RunUsage, ToolReturn
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.models.test import TestModel

from suzent.core.chat_processor import _rebuild_display_messages
from suzent.core.context_compressor import (
    ContextCompressor,
    TokenBudget,
    ToolResultTrimmer,
)
from suzent.core.model_registry import ModelCapabilities, ModelRegistry
from suzent.core.role_router import RoleRouter
from suzent.core.vision_media import (
    ToolMediaWindowCapability,
    context_supports_vision,
    prepare_image_bytes,
    prepare_image_for_model,
    prune_historical_tool_images,
    resolve_vision_model,
)
from suzent.tools.base import ToolResult
from suzent.tools.capability import ToolResultContextCapability


def _fake_registry(models: dict[str, ModelCapabilities]) -> ModelRegistry:
    reg = ModelRegistry.__new__(ModelRegistry)
    reg._capabilities = models
    reg._build_lookup_indexes()
    return reg


def _make_img_bytes(
    size: tuple[int, int],
    *,
    mode: str = "RGB",
    fmt: str = "PNG",
    color=(40, 100, 180),
) -> bytes:
    img = Image.new(mode, size, color=color)
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. Image preparation & resizing
# ---------------------------------------------------------------------------


def test_small_native_image_passes_through_without_recompression() -> None:
    raw = _make_img_bytes((320, 200), fmt="PNG")
    prepared = prepare_image_bytes(raw, ext=".png", max_dim=1568)

    assert prepared.data == raw
    assert prepared.media_type == "image/png"
    assert prepared.width == 320
    assert prepared.height == 200
    assert prepared.resized is False


def test_oversized_image_is_downscaled_preserving_aspect_ratio(tmp_path: Path) -> None:
    path = tmp_path / "hi_res.png"
    path.write_bytes(_make_img_bytes((3200, 1600), fmt="PNG"))

    prepared = prepare_image_for_model(path, max_dim=1568)

    assert prepared.resized is True
    assert prepared.width == 1568
    assert prepared.height == 784
    assert prepared.original_width == 3200
    assert prepared.original_height == 1600
    assert prepared.media_type == "image/jpeg"
    with Image.open(BytesIO(prepared.data)) as out:
        assert out.size == (1568, 784)


def test_rgba_image_preserves_alpha_as_png() -> None:
    raw = _make_img_bytes((2000, 1000), mode="RGBA", fmt="PNG", color=(10, 20, 30, 128))
    prepared = prepare_image_bytes(raw, ext=".png", max_dim=1000)

    assert prepared.resized is True
    assert prepared.media_type == "image/png"
    assert prepared.width == 1000
    assert prepared.height == 500


def test_bmp_is_converted_to_model_compatible_jpeg() -> None:
    raw = _make_img_bytes((400, 300), fmt="BMP")
    prepared = prepare_image_bytes(raw, ext=".bmp")

    assert prepared.media_type == "image/jpeg"
    with Image.open(BytesIO(prepared.data)) as out:
        assert out.format == "JPEG"
        assert out.size == (400, 300)


def test_exif_orientation_is_transposed_upright() -> None:
    img = Image.new("RGB", (300, 100), color=(255, 0, 0))
    exif = img.getexif()
    exif[274] = 6  # Rotate 90 degrees CW -> dimensions become 100x300
    buf = BytesIO()
    img.save(buf, format="JPEG", exif=exif)

    prepared = prepare_image_bytes(buf.getvalue(), ext=".jpg")
    assert prepared.width == 100
    assert prepared.height == 300


def test_synthetic_test_bytes_fall_back_gracefully() -> None:
    prepared = prepare_image_bytes(b"not-a-real-png", ext=".png")
    assert prepared.data == b"not-a-real-png"
    assert prepared.media_type == "image/png"
    assert prepared.width is None


# ---------------------------------------------------------------------------
# 2. Active-model vision capability detection
# ---------------------------------------------------------------------------


def test_context_supports_vision_checks_deps_and_model_fallback() -> None:
    reg = _fake_registry(
        {
            "anthropic/claude-sonnet-4-6": ModelCapabilities(
                max_input_tokens=200_000, supports_vision=True
            ),
            "deepseek/deepseek-chat": ModelCapabilities(
                max_input_tokens=128_000, supports_vision=False
            ),
        }
    )
    with patch("suzent.core.model_registry.get_model_registry", return_value=reg):
        assert context_supports_vision(
            SimpleNamespace(
                deps=SimpleNamespace(model_id="anthropic/claude-sonnet-4-6")
            )
        )
        assert not context_supports_vision(
            SimpleNamespace(deps=SimpleNamespace(model_id="deepseek/deepseek-chat"))
        )
        # Relay inherits canonical vision capability.
        assert context_supports_vision(
            SimpleNamespace(
                deps=SimpleNamespace(
                    model_id="litellm_proxy/anthropic/claude-sonnet-4-6"
                )
            )
        )
        # require_run_context=True preserves DesktopTool's SimpleNamespace guard.
        assert not context_supports_vision(
            SimpleNamespace(
                deps=SimpleNamespace(model_id="anthropic/claude-sonnet-4-6")
            ),
            require_run_context=True,
        )
        run_ctx = RunContext(
            deps=SimpleNamespace(model_id="anthropic/claude-sonnet-4-6"),
            model=TestModel(),
            usage=RunUsage(),
        )
        assert context_supports_vision(run_ctx, require_run_context=True)


# ---------------------------------------------------------------------------
# 3. Independent vision model routing order
# ---------------------------------------------------------------------------


def test_resolve_vision_model_priority_order() -> None:
    reg = _fake_registry(
        {
            "deepseek/deepseek-chat": ModelCapabilities(
                max_input_tokens=128_000,
                supports_vision=False,
                input_cost_per_token=0.001,
            ),
            "openai/gpt-4.1-mini": ModelCapabilities(
                max_input_tokens=128_000,
                supports_vision=True,
                input_cost_per_token=0.0004,
            ),
            "openai/gpt-4.1": ModelCapabilities(
                max_input_tokens=1_000_000,
                supports_vision=True,
                input_cost_per_token=0.002,
            ),
            "anthropic/claude-sonnet-4-6": ModelCapabilities(
                max_input_tokens=200_000,
                supports_vision=True,
                input_cost_per_token=0.003,
            ),
            "gemini/gemini-2.5-pro": ModelCapabilities(
                max_input_tokens=1_000_000,
                supports_vision=True,
                supports_video=True,
                input_cost_per_token=0.0025,
            ),
        }
    )

    with (
        patch("suzent.core.model_registry.get_model_registry", return_value=reg),
        patch(
            "suzent.core.providers.get_enabled_models_from_db",
            return_value=[
                "deepseek/deepseek-chat",
                "openai/gpt-4.1-mini",
                "openai/gpt-4.1",
                "anthropic/claude-sonnet-4-6",
                "gemini/gemini-2.5-pro",
            ],
        ),
    ):
        # 1. Explicit `vision` role wins over vision-capable active model.
        router = RoleRouter()
        router.set_role("vision", ["openai/gpt-4.1"])
        router.set_role("primary", ["anthropic/claude-sonnet-4-6"])
        with patch("suzent.core.role_router.get_role_router", return_value=router):
            ctx = SimpleNamespace(
                deps=SimpleNamespace(model_id="anthropic/claude-sonnet-4-6")
            )
            assert resolve_vision_model(ctx, is_video=False) == "openai/gpt-4.1"

        # 2. Unset `vision` role -> active session main model wins over inherited primary.
        router_unset = RoleRouter()
        router_unset.set_role("primary", ["openai/gpt-4.1"])
        with patch(
            "suzent.core.role_router.get_role_router", return_value=router_unset
        ):
            ctx = SimpleNamespace(
                deps=SimpleNamespace(model_id="anthropic/claude-sonnet-4-6")
            )
            assert (
                resolve_vision_model(ctx, is_video=False)
                == "anthropic/claude-sonnet-4-6"
            )

        # 3. Unset `vision` + text-only active model -> inherited `primary` vision model.
        with patch(
            "suzent.core.role_router.get_role_router", return_value=router_unset
        ):
            ctx_text = SimpleNamespace(
                deps=SimpleNamespace(model_id="deepseek/deepseek-chat")
            )
            assert resolve_vision_model(ctx_text, is_video=False) == "openai/gpt-4.1"

        # 4. Unset `vision` + text-only active + text-only `primary` -> strongest enabled vision model (NOT mini!).
        router_text_primary = RoleRouter()
        router_text_primary.set_role("primary", ["deepseek/deepseek-chat"])
        with patch(
            "suzent.core.role_router.get_role_router", return_value=router_text_primary
        ):
            ctx_text = SimpleNamespace(
                deps=SimpleNamespace(model_id="deepseek/deepseek-chat")
            )
            assert (
                resolve_vision_model(ctx_text, is_video=False)
                == "anthropic/claude-sonnet-4-6"
            )

        # 5. Video: explicit `vision` lacks video -> active model lacks video -> enabled video fallback.
        with patch("suzent.core.role_router.get_role_router", return_value=router):
            ctx = SimpleNamespace(
                deps=SimpleNamespace(model_id="anthropic/claude-sonnet-4-6")
            )
            assert resolve_vision_model(ctx, is_video=True) == "gemini/gemini-2.5-pro"

        # 6. Video: explicit `vision` lacks video -> active model HAS video -> active model wins.
        with patch("suzent.core.role_router.get_role_router", return_value=router):
            ctx_vid = SimpleNamespace(
                deps=SimpleNamespace(model_id="gemini/gemini-2.5-pro")
            )
            assert (
                resolve_vision_model(ctx_vid, is_video=True) == "gemini/gemini-2.5-pro"
            )


# ---------------------------------------------------------------------------
# 4. Historical tool-returned image sliding window (non-mutating)
# ---------------------------------------------------------------------------


def _tool_image_request(
    idx: int,
    *,
    tool_name: str = "read_file",
    filename: str = "img.png",
    shape: str = "companion",
) -> ModelRequest:
    img = BinaryContent(data=f"IMG-{idx}".encode(), media_type="image/png")
    if shape == "direct":
        return ModelRequest(
            parts=[
                ToolReturnPart(
                    tool_name=tool_name,
                    content=[f"result {idx}", img],
                    tool_call_id=f"tc-{idx}",
                )
            ]
        )
    return ModelRequest(
        parts=[
            ToolReturnPart(
                tool_name=tool_name,
                content=ToolResult.success_result(
                    f"Loaded {filename}",
                    metadata={"abs_path": f"/tmp/{filename}"},
                ),
                tool_call_id=f"tc-{idx}",
            ),
            UserPromptPart(content=[img]),
        ]
    )


def test_prune_historical_tool_images_keeps_recent_and_preserves_user_uploads() -> None:
    user_upload = ModelRequest(
        parts=[
            UserPromptPart(
                content=[
                    "Check my screenshot\n[User attached an image: /uploads/u.png]",
                    BinaryContent(data=b"USER-IMG", media_type="image/png"),
                ]
            )
        ]
    )
    tool_msgs = [
        _tool_image_request(1, filename="shot1.png"),
        _tool_image_request(2, tool_name="desktop", filename="shot2.png"),
        _tool_image_request(3, tool_name="mcp_cam", shape="direct"),
        _tool_image_request(4, filename="shot4.png"),
    ]
    history = [user_upload, *tool_msgs]

    pruned = prune_historical_tool_images(history, keep_recent=2)

    # Original history objects are NEVER mutated (disk logs stay intact).
    assert isinstance(tool_msgs[0].parts[1].content[0], BinaryContent)
    assert isinstance(tool_msgs[1].parts[1].content[0], BinaryContent)

    # User-uploaded image is untouched.
    assert isinstance(pruned[0].parts[0].content[1], BinaryContent)

    # Older 2 tool-image rounds are replaced with lightweight text placeholders.
    older_0 = pruned[1].parts[1].content[0]
    older_1 = pruned[2].parts[1].content[0]
    assert isinstance(older_0, str)
    assert "read_file" in older_0 and "shot1.png" in older_0 and "image/png" in older_0
    assert isinstance(older_1, str)
    assert "desktop" in older_1 and "shot2.png" in older_1

    # Most recent 2 tool-image rounds keep their full BinaryContent.
    assert isinstance(pruned[3].parts[0].content[1], BinaryContent)
    assert isinstance(pruned[4].parts[1].content[0], BinaryContent)


def test_prune_historical_tool_images_strips_all_when_active_model_is_text_only() -> (
    None
):
    history = [
        _tool_image_request(1, filename="a.png"),
        _tool_image_request(2, filename="b.png"),
    ]

    pruned = prune_historical_tool_images(
        history, keep_recent=3, model_supports_vision=False
    )

    for msg in pruned:
        assert isinstance(msg.parts[1].content[0], str)
        assert "omitted from context" in msg.parts[1].content[0]


@pytest.mark.asyncio
async def test_tool_media_window_capability_prunes_requests_without_polluting_stored_history() -> (
    None
):
    """End-to-end check: model sees sliding window; stored all_messages() keeps originals; display log has no phantom user bubbles."""
    reg = _fake_registry(
        {
            "anthropic/claude-sonnet-4-6": ModelCapabilities(
                max_input_tokens=200_000, supports_vision=True
            )
        }
    )

    observed_image_counts: list[int] = []
    step = 0

    def inspect_img(name: str) -> ToolReturn[ToolResult]:
        res = ToolResult.success_result(
            f"Loaded {name}", metadata={"abs_path": f"/workspace/{name}"}
        )
        return ToolReturn(
            return_value=res,
            content=[
                BinaryContent(data=f"BYTES-{name}".encode(), media_type="image/png")
            ],
        )

    async def respond(messages, info: AgentInfo):
        nonlocal step
        img_count = sum(
            1
            for m in messages
            if isinstance(m, ModelRequest)
            for p in m.parts
            if isinstance(p, (UserPromptPart, ToolReturnPart))
            and isinstance(p.content, list)
            and any(isinstance(item, BinaryContent) for item in p.content)
        )
        observed_image_counts.append(img_count)
        step += 1
        if step <= 4:
            yield {
                0: DeltaToolCall(
                    name="inspect_img",
                    json_args=f'{{"name": "frame{step}.png"}}',
                    tool_call_id=f"call_{step}",
                )
            }
            return
        yield "All 4 frames inspected."

    async def consume(ctx, events):
        async for _ in events:
            pass

    with patch("suzent.core.model_registry.get_model_registry", return_value=reg):
        agent = Agent(
            FunctionModel(stream_function=respond),
            tools=[inspect_img],
            capabilities=[
                ToolMediaWindowCapability(
                    model_id="anthropic/claude-sonnet-4-6", keep_recent=2
                ),
                ToolResultContextCapability(),
            ],
        )
        result = await agent.run(
            "inspect 4 frames",
            deps=SimpleNamespace(model_id="anthropic/claude-sonnet-4-6"),
            event_stream_handler=consume,
        )

    assert result.output == "All 4 frames inspected."
    # Step 1 (initial): 0 images; Step 2: 1; Step 3: 2; Step 4: 2 (capped!); Step 5: 2 (capped!).
    assert observed_image_counts == [0, 1, 2, 2, 2]

    # Stored all_messages() still holds all 4 untouched BinaryContent images (no disk log pollution).
    stored = result.all_messages()
    stored_binaries = [
        item
        for m in stored
        if isinstance(m, ModelRequest)
        for p in m.parts
        if isinstance(p, UserPromptPart) and isinstance(p.content, list)
        for item in p.content
        if isinstance(item, BinaryContent)
    ]
    assert len(stored_binaries) == 4

    # Rebuilt display log must NOT emit phantom empty user messages for tool-return BinaryContent parts.
    display = _rebuild_display_messages(stored)
    user_rows = [row for row in display if row.get("role") == "user"]
    assert len(user_rows) == 1
    assert user_rows[0]["content"] == "inspect 4 frames"


# ---------------------------------------------------------------------------
# 5. Compaction & trimmer safety with multimodal tool-return messages
# ---------------------------------------------------------------------------


def test_compaction_and_trimmer_handle_multimodal_tool_returns_cleanly() -> None:
    messages = [
        ModelRequest(parts=[UserPromptPart(content="Opening task")]),
        ModelResponse(parts=[TextPart(content="Done opening")]),
        ModelRequest(parts=[UserPromptPart(content="Inspect these screenshots")]),
        ModelResponse(
            parts=[ToolCallPart(tool_name="read_file", args="{}", tool_call_id="c1")]
        ),
        _tool_image_request(1, filename="screen1.png"),
        ModelResponse(parts=[TextPart(content="Saw screen 1")]),
    ]

    compressor = ContextCompressor(llm_client=SimpleNamespace(model="test/model"))
    # _messages_to_text must not emit an empty "User: " line for the tool-return BinaryContent part.
    transcript = compressor._messages_to_text(messages)
    assert "User: \n" not in transcript
    assert not transcript.endswith("User: ")

    # _apply_summary must preserve the real user prompt ("Inspect these screenshots"),
    # NOT break early on the tool-return UserPromptPart([BinaryContent]).
    compacted = compressor._apply_summary(messages, end_index=5, summary="Summary text")
    preserved_user_texts = [
        part.content
        for m in compacted
        if isinstance(m, ModelRequest)
        for part in m.parts
        if isinstance(part, UserPromptPart) and isinstance(part.content, str)
    ]
    assert "Inspect these screenshots" in preserved_user_texts

    # ToolResultTrimmer must not corrupt BinaryContent stored directly in ToolReturnPart.
    direct_history = [
        _tool_image_request(1, shape="direct"),
        ModelResponse(parts=[TextPart(content="ok")]),
    ] * 6
    budget = TokenBudget(estimated_tokens=999_999, limit=100_000)
    cleared = ToolResultTrimmer.apply_hard_clear(direct_history, budget)
    assert isinstance(cleared[0].parts[0].content[1], BinaryContent)
