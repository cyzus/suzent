"""Tests for shared vision media preparation, routing, and sliding-window pruning."""

from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PIL import Image
from pydantic_ai import Agent, BinaryContent, RunContext, RunUsage, ToolReturn
from pydantic_ai.messages import (
    ModelMessagesTypeAdapter,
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
from suzent.core.code_mode import CodeModeEventsCapability, build_code_mode
from suzent.core.context_compressor import (
    ContextCompressor,
    TokenBudget,
    ToolResultTrimmer,
    _latest_user_prompt,
    history_fingerprint,
)
from suzent.core.model_registry import ModelCapabilities, ModelRegistry
from suzent.core.prompt_cache import RequestRecorderCapability, latest_request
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
from suzent.tools.registry import get_tool_function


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


def test_rgba_and_palette_transparency_and_la_modes_are_preserved() -> None:
    # RGBA
    rgba_raw = _make_img_bytes(
        (2000, 1000), mode="RGBA", fmt="PNG", color=(10, 20, 30, 128)
    )
    rgba_prep = prepare_image_bytes(rgba_raw, ext=".png", max_dim=1000)
    assert rgba_prep.resized is True
    assert rgba_prep.media_type == "image/png"
    assert rgba_prep.width == 1000
    assert rgba_prep.height == 500

    # Palette ("P") PNG with transparency must not lose alpha after resize.
    pal = Image.new("P", (1800, 900), color=0)
    pal.putpalette([255, 0, 0, 0, 255, 0] + [0, 0, 0] * 254)
    pal_buf = BytesIO()
    pal.save(pal_buf, format="PNG", transparency=0)
    pal_prep = prepare_image_bytes(pal_buf.getvalue(), ext=".png", max_dim=900)
    assert pal_prep.resized is True
    assert pal_prep.media_type == "image/png"
    with Image.open(BytesIO(pal_prep.data)) as decoded:
        assert decoded.mode == "RGBA"
        assert decoded.size == (900, 450)

    # LA grayscale+alpha mode encodes cleanly without OSError.
    la_raw = _make_img_bytes((1200, 600), mode="LA", fmt="PNG", color=(100, 180))
    la_prep = prepare_image_bytes(la_raw, ext=".png", max_dim=600)
    assert la_prep.resized is True
    assert la_prep.media_type == "image/png"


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


def test_iterative_byte_budget_shrink_loop() -> None:
    # Build a high-entropy noisy image that exceeds a tight max_bytes budget until scaled down.
    import random

    rng = random.Random(42)
    img = Image.frombytes("RGB", (1024, 1024), rng.randbytes(1024 * 1024 * 3))
    buf = BytesIO()
    img.save(buf, format="PNG")
    prepared = prepare_image_bytes(
        buf.getvalue(), ext=".png", max_dim=1024, max_bytes=40_000
    )

    assert len(prepared.data) <= 40_000
    assert prepared.resized is True
    assert prepared.width is not None and prepared.width < 1024


def test_empty_and_corrupt_images_raise_instead_of_poisoning_history() -> None:
    with pytest.raises(ValueError, match="empty"):
        prepare_image_bytes(b"", ext=".png")
    with pytest.raises(ValueError, match="Unable to decode"):
        prepare_image_bytes(b"<html>404 Not Found</html>", ext=".jpg")
    with pytest.raises(ValueError, match="Unable to decode"):
        prepare_image_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", ext=".png")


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
            "openai/o1-pro": ModelCapabilities(
                max_input_tokens=200_000,
                supports_vision=True,
                input_cost_per_token=0.15,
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

    all_enabled = [
        "deepseek/deepseek-chat",
        "openai/gpt-4.1-mini",
        "openai/gpt-4.1",
        "openai/o1-pro",
        "anthropic/claude-sonnet-4-6",
        "gemini/gemini-2.5-pro",
    ]
    configured = {"deepseek", "openai", "anthropic", "gemini"}

    with (
        patch("suzent.core.model_registry.get_model_registry", return_value=reg),
        patch(
            "suzent.core.providers.helpers.get_configured_provider_ids",
            return_value=configured,
        ),
        patch(
            "suzent.core.providers.get_enabled_models_from_db",
            return_value=all_enabled,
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

        # 4. Unset `vision` + text-only active + text-only `primary` -> strongest enabled flagship (NOT mini, NOT o1-pro!).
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


def test_resolve_vision_model_ignores_unconfigured_providers() -> None:
    reg = _fake_registry(
        {
            "deepseek/deepseek-chat": ModelCapabilities(
                max_input_tokens=128_000, supports_vision=False
            ),
            "openai/gpt-4.1": ModelCapabilities(
                max_input_tokens=1_000_000, supports_vision=True
            ),
        }
    )
    router = RoleRouter()
    router.set_role("primary", ["deepseek/deepseek-chat"])

    with (
        patch("suzent.core.model_registry.get_model_registry", return_value=reg),
        patch("suzent.core.role_router.get_role_router", return_value=router),
        # Only deepseek has credentials; openai is NOT configured.
        patch(
            "suzent.core.providers.helpers.get_configured_provider_ids",
            return_value={"deepseek"},
        ),
        patch(
            "suzent.core.providers.get_enabled_models_from_db",
            return_value=["deepseek/deepseek-chat", "openai/gpt-4.1"],
        ),
    ):
        ctx_text = SimpleNamespace(
            deps=SimpleNamespace(model_id="deepseek/deepseek-chat")
        )
        assert resolve_vision_model(ctx_text, is_video=False) is None


# ---------------------------------------------------------------------------
# 4. Historical tool-returned image sliding window (non-mutating & stepped)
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

    pruned = prune_historical_tool_images(history, keep_recent=2, prune_step=1)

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


def test_prune_step_holds_prefix_stable_and_evicts_in_batches() -> None:
    """With keep_recent=2, prune_step=2: counts 1..3 keep all (cache stable), 4 evicts 2 in one batch."""
    msgs = [_tool_image_request(i, filename=f"f{i}.png") for i in range(1, 7)]

    def _live_count(pruned_msgs: list) -> int:
        return sum(
            1
            for m in pruned_msgs
            if any(
                isinstance(p, UserPromptPart)
                and isinstance(p.content, list)
                and any(isinstance(x, BinaryContent) for x in p.content)
                for p in m.parts
            )
        )

    assert (
        _live_count(prune_historical_tool_images(msgs[:3], keep_recent=2, prune_step=2))
        == 3
    )
    assert (
        _live_count(prune_historical_tool_images(msgs[:4], keep_recent=2, prune_step=2))
        == 2
    )
    assert (
        _live_count(prune_historical_tool_images(msgs[:5], keep_recent=2, prune_step=2))
        == 3
    )
    assert (
        _live_count(prune_historical_tool_images(msgs[:6], keep_recent=2, prune_step=2))
        == 2
    )

    # Text-only model ignores prune_step and strips ALL images immediately.
    assert (
        _live_count(
            prune_historical_tool_images(
                msgs[:3], keep_recent=2, prune_step=2, model_supports_vision=False
            )
        )
        == 0
    )


def test_parallel_multi_image_tool_calls_keep_per_call_filenames_live_and_reloaded() -> (
    None
):
    # pydantic-ai's actual batched layout: all ToolReturnParts first, then companion UserPromptParts.
    batched_parallel = ModelRequest(
        parts=[
            ToolReturnPart(
                tool_name="read_file",
                content=ToolResult.success_result(
                    "Loaded chart.png",
                    metadata={
                        "abs_path": "/tmp/chart.png",
                        "analysis_mode": "direct_image",
                        "media_type": "image/png",
                    },
                ),
                tool_call_id="tc-a",
            ),
            ToolReturnPart(
                tool_name="read_file",
                content=ToolResult.success_result(
                    "1\tsome text",
                    metadata={"abs_path": "/tmp/notes.txt"},
                ),
                tool_call_id="tc-text",
            ),
            ToolReturnPart(
                tool_name="desktop",
                content=ToolResult.success_result(
                    "Observed window",
                    metadata={"screenshot_path": "/tmp/window.jpg"},
                ),
                tool_call_id="tc-b",
            ),
            UserPromptPart(
                content=[BinaryContent(data=b"IMG-A", media_type="image/png")]
            ),
            UserPromptPart(
                content=[BinaryContent(data=b"IMG-B", media_type="image/jpeg")]
            ),
        ]
    )
    later = _tool_image_request(2, filename="latest.png")

    for history in (
        [batched_parallel, later],
        ModelMessagesTypeAdapter.validate_json(
            ModelMessagesTypeAdapter.dump_json([batched_parallel, later])
        ),
    ):
        pruned = prune_historical_tool_images(history, keep_recent=1, prune_step=1)
        p0 = pruned[0].parts[3].content[0]
        p1 = pruned[0].parts[4].content[0]
        assert "read_file" in p0 and "chart.png" in p0 and "image/png" in p0
        assert "desktop" in p1 and "window.jpg" in p1 and "image/jpeg" in p1
        assert "notes.txt" not in p0 and "notes.txt" not in p1


@pytest.mark.asyncio
async def test_tool_media_window_preserves_cached_prefix_fingerprint_and_stored_history() -> (
    None
):
    """End-to-end: model sees pruned window, stored history is untouched, display log has no phantom bubbles, and cached-prefix history_fingerprint still matches."""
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

    chat_id = "test-vision-cached-prefix"
    with patch("suzent.core.model_registry.get_model_registry", return_value=reg):
        agent = Agent(
            FunctionModel(stream_function=respond),
            tools=[inspect_img],
            capabilities=[
                ToolMediaWindowCapability(
                    model_id="anthropic/claude-sonnet-4-6",
                    keep_recent=2,
                    prune_step=1,
                ),
                ToolResultContextCapability(),
                RequestRecorderCapability(model_id="anthropic/claude-sonnet-4-6"),
            ],
        )
        result = await agent.run(
            "inspect 4 frames",
            deps=SimpleNamespace(
                chat_id=chat_id, model_id="anthropic/claude-sonnet-4-6"
            ),
            event_stream_handler=consume,
        )

    assert result.output == "All 4 frames inspected."
    assert observed_image_counts == [0, 1, 2, 2, 2]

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

    # Cached-prefix snapshot recorded after pruning MUST still match stored history's fingerprint!
    snap = latest_request(chat_id)
    assert snap is not None
    covered = len(snap.history)
    assert history_fingerprint(stored[:covered]) == history_fingerprint(
        list(snap.history)
    )

    display = _rebuild_display_messages(stored)
    user_rows = [row for row in display if row.get("role") == "user"]
    assert len(user_rows) == 1
    assert user_rows[0]["content"] == "inspect 4 frames"


# ---------------------------------------------------------------------------
# 5. Compaction, display rebuild, and trimmer safety with multimodal tools
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_code_mode_print_plus_image_produces_no_phantom_user_bubble_or_compaction_corruption(
    tmp_path: Path,
) -> None:
    img_path = tmp_path / "shot.png"
    img_path.write_bytes(_make_img_bytes((120, 80), fmt="PNG"))
    read_fn = get_tool_function("ReadFileTool")
    assert read_fn is not None

    async def respond(messages, info: AgentInfo):
        last = messages[-1]
        if isinstance(last, ModelRequest) and any(
            p.part_kind == "tool-return" for p in last.parts
        ):
            yield "Done inspecting."
            return
        snippet = f'print("debug line")\nawait read_file(file_path={str(img_path)!r})'
        yield {
            0: DeltaToolCall(
                name="run_code",
                json_args=json.dumps({"code": snippet}),
                tool_call_id="cm_print_img",
            )
        }

    class _Resolver:
        def resolve(self, p):
            return Path(p)

    async def consume(ctx, events):
        async for _ in events:
            pass

    agent = Agent(
        FunctionModel(stream_function=respond),
        tools=[read_fn],
        capabilities=[build_code_mode(), CodeModeEventsCapability()],
    )
    res = await agent.run(
        "check shot",
        deps=SimpleNamespace(
            path_resolver=_Resolver(),
            chat_id="cm-chat",
            sandbox_enabled=False,
            custom_volumes=[],
            workspace_root=str(tmp_path),
            model_id="anthropic/claude-sonnet-4-6",
            ui_event_queue=None,
        ),
        event_stream_handler=consume,
    )

    reloaded = ModelMessagesTypeAdapter.validate_json(
        ModelMessagesTypeAdapter.dump_json(res.all_messages())
    )
    display = _rebuild_display_messages(reloaded)
    user_rows = [row for row in display if row.get("role") == "user"]
    assert len(user_rows) == 1
    assert user_rows[0]["content"] == "check shot"


def test_compaction_and_trimmer_handle_multimodal_tool_returns_cleanly() -> None:
    # Include a companion UserPromptPart with BOTH text and BinaryContent to verify
    # _latest_user_prompt, _apply_summary, _messages_to_text, and _rebuild_display_messages
    # never mistake companion tool content for a user message.
    companion_with_text = ModelRequest(
        parts=[
            ToolReturnPart(
                tool_name="mcp_view",
                content={"ok": True},
                tool_call_id="c1",
            ),
            UserPromptPart(
                content=(
                    "Companion tool text",
                    BinaryContent(data=b"RAW-BYTES", media_type="image/png"),
                )
            ),
        ]
    )
    messages = [
        ModelRequest(parts=[UserPromptPart(content="Opening task")]),
        ModelResponse(parts=[TextPart(content="Done opening")]),
        ModelRequest(parts=[UserPromptPart(content="Inspect these screenshots")]),
        ModelResponse(
            parts=[ToolCallPart(tool_name="mcp_view", args="{}", tool_call_id="c1")]
        ),
        companion_with_text,
        ModelResponse(parts=[TextPart(content="Saw screen 1")]),
    ]

    assert _latest_user_prompt(messages) == "Inspect these screenshots"

    display = _rebuild_display_messages(messages)
    user_contents = [r["content"] for r in display if r.get("role") == "user"]
    assert user_contents == ["Opening task", "Inspect these screenshots"]

    compressor = ContextCompressor(llm_client=SimpleNamespace(model="test/model"))
    transcript = compressor._messages_to_text(messages)
    assert "User: Companion tool text" not in transcript
    assert "Tool Attachment Note: Companion tool text" in transcript
    assert "User: \n" not in transcript

    # Direct BinaryContent inside ToolReturnPart must not dump raw bytes repr into transcript.
    direct_transcript = compressor._messages_to_text(
        [_tool_image_request(1, shape="direct")]
    )
    assert "b'IMG-1'" not in direct_transcript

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
