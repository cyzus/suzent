import asyncio
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import BinaryContent, RunContext, ToolReturn
from pydantic_ai.direct import model_request
from pydantic_ai.messages import ModelRequest
from pydantic_ai.settings import ModelSettings

from suzent.core.agent_deps import AgentDeps
from suzent.core.model_factory import create_pydantic_ai_model
from suzent.core.system_reminder import make_user_prompt_part
from suzent.core.vision_media import (
    ALL_IMAGE_EXTENSIONS,
    IMAGE_MIME_TYPES,
    MAX_DASHSCOPE_VIDEO_SIZE,
    MAX_IMAGE_FILE_SIZE,
    MAX_INLINE_VIDEO_SIZE,
    VIDEO_EXTENSIONS,
    VIDEO_MIME_TYPES,
    VIDEO_NATIVE_PROVIDERS,
    PreparedImage,
    context_supports_vision,
    prepare_image_for_model,
    resolve_context_model_id,
    resolve_vision_model,
    supports_native_video,
)
from suzent.llm import EmptyCompletionError
from suzent.logger import get_logger
from suzent.tools.base import Tool, ToolErrorCode, ToolGroup, ToolResult
from suzent.tools.filesystem.file_tool_utils import get_or_create_path_resolver

logger = get_logger(__name__)

MAX_IMAGE_SIZE = MAX_IMAGE_FILE_SIZE
_LOCAL_THINKING_PROVIDERS: frozenset[str] = frozenset({"vllm", "sglang"})

#: Room for a description, and for the reasoning a self-hosted server may
#: insist on emitting first despite being asked not to.
VISION_MAX_TOKENS = 2000

DEFAULT_VISUAL_PROMPT = "Describe this visual in detail."


def _supports_native_video(model_id: str) -> bool:
    return supports_native_video(model_id)


def _vision_model_settings(model_id: str) -> ModelSettings:
    provider = model_id.partition("/")[0]
    if provider == "gemini":
        # Gemini shares its output budget between reasoning and visible text.
        return ModelSettings()
    settings: dict[str, Any] = {"max_tokens": VISION_MAX_TOKENS}
    if provider in _LOCAL_THINKING_PROVIDERS:
        settings["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
    return ModelSettings(**settings)


async def analyze_visual_with_model(
    ctx: RunContext[AgentDeps] | Any,
    path: Path,
    prompt: str,
    *,
    is_video: bool = False,
    prepared_image: PreparedImage | None = None,
    model: str | None = None,
) -> ToolResult:
    """Run an independent vision/video model request and return a text ToolResult."""
    ext = path.suffix.lower()
    file_stat = path.stat()

    resolved_model = model or await asyncio.to_thread(
        resolve_vision_model, ctx, is_video=is_video
    )
    if not resolved_model:
        return ToolResult.error_result(
            ToolErrorCode.EXECUTION_FAILED,
            "No vision model configured. Set it in Settings → Model Roles.",
        )

    model = resolved_model

    provider = model.partition("/")[0]
    if is_video and provider == "gemini" and ext == ".mkv":
        return ToolResult.error_result(
            ToolErrorCode.INVALID_ARGUMENT,
            "Gemini does not accept MKV video input. Use MP4, MOV, WebM, or AVI.",
        )
    if (
        is_video
        and provider == "dashscope"
        and file_stat.st_size > MAX_DASHSCOPE_VIDEO_SIZE
    ):
        return ToolResult.error_result(
            ToolErrorCode.FILE_TOO_LARGE,
            "DashScope inline video must be under 7 MB to fit its encoded request limit.",
        )
    if is_video and not _supports_native_video(model):
        return ToolResult.error_result(
            ToolErrorCode.INVALID_ARGUMENT,
            f"The configured Vision model ({model}) has no supported native video input. Choose a video-capable Vision model in Settings → Model Roles.",
        )

    if is_video:
        media_bytes = await asyncio.to_thread(path.read_bytes)
        mime_type = VIDEO_MIME_TYPES[ext]
        parts: list[Any] = [
            BinaryContent(data=media_bytes, media_type=mime_type),
            prompt,
        ]
    else:
        prepared = prepared_image or await asyncio.to_thread(
            prepare_image_for_model, path
        )
        parts = [
            prompt,
            BinaryContent(data=prepared.data, media_type=prepared.media_type),
        ]

    messages = [ModelRequest(parts=[make_user_prompt_part(parts)])]

    logger.info("Analyzing visual {} with model {}", path.name, model)
    pydantic_model = create_pydantic_ai_model(model)
    response = await model_request(
        pydantic_model,
        messages,
        model_settings=_vision_model_settings(model),
    )

    # Billed before it is read: an answerless response is the
    # expensive case, not the free one — the tokens went to reasoning
    # that never reached a description. Logging after the content check
    # would drop exactly those from the ledger.
    try:
        usage = getattr(response, "usage", None)
        if usage and (usage.input_tokens or usage.output_tokens):
            from suzent.core.cost_tracker import get_cost_tracker

            await get_cost_tracker().log_cost(
                chat_id=getattr(getattr(ctx, "deps", None), "chat_id", None),
                model=model,
                role="vision",
                input_tokens=usage.input_tokens or 0,
                output_tokens=usage.output_tokens or 0,
            )
    except Exception:
        pass

    result_text = response.text
    if not result_text or not result_text.strip():
        # A 200 with nothing in it. Reported as itself, because the
        # alternative is a success result holding an empty string and a
        # reader with no idea the model never answered.
        raise EmptyCompletionError(model)

    return ToolResult.success_result(
        result_text,
        metadata={
            "visual_path": str(path),
            "analysis_mode": "native_video" if is_video else "image",
            "model": model,
        },
    )


class VisualAnalysisTool(Tool):
    """Inspect local images or videos. Attaches images directly to vision-capable main models unless independent analysis is requested."""

    name: str = "VisualAnalysisTool"
    tool_name: str = "analyze_visual"
    group: ToolGroup = ToolGroup.CREATIVE
    requires_approval: bool = False

    def _resolve_vision_model(
        self, ctx: RunContext[AgentDeps] | None = None, *, is_video: bool = False
    ) -> str | None:
        """Resolve independent vision model: explicit vision role -> active model -> vision fallback."""
        return resolve_vision_model(ctx, is_video=is_video)

    # Annotated as ToolReturn[ToolResult] (not a union) so pydantic-ai unwraps
    # the inner ToolResult cleanly for tool return schemas; bare ToolResult
    # returns on text/error paths are accepted identically at runtime.
    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        visual_path: Annotated[
            str,
            Field(
                description="Absolute or relative path to a local image or video file."
            ),
        ],
        prompt: Annotated[
            str,
            Field(
                description="What to ask or focus on for the image or video.",
            ),
        ] = DEFAULT_VISUAL_PROMPT,
        independent: Annotated[
            bool,
            Field(
                description=(
                    "Set to true to force an independent vision-model call and return text "
                    "instead of attaching the image directly to the active vision-capable model "
                    "(useful for batch inspection or keeping raw images out of main context). "
                    "Videos always use an independent video-capable model."
                ),
            ),
        ] = False,
    ) -> ToolReturn[ToolResult]:
        """Inspect a local image or video file.

        For single images when the active session model supports vision (and
        ``independent`` is false), returns the resized image directly via
        multimodal ``ToolReturn`` so the active model sees it without lossy
        paraphrasing or an extra LLM round-trip. Falls back to an independent
        vision model for text-only models, videos, or explicit independent
        analysis.
        """
        try:
            resolver = get_or_create_path_resolver(ctx.deps)
            path = resolver.resolve(visual_path)

            if not path.exists():
                return ToolResult.error_result(
                    ToolErrorCode.FILE_NOT_FOUND, f"Visual file not found: {path}"
                )

            if not path.is_file():
                return ToolResult.error_result(
                    ToolErrorCode.FILE_REQUIRED, f"Path is not a file: {path}"
                )

            ext = path.suffix.lower()
            is_video = ext in VIDEO_EXTENSIONS
            if not is_video and ext not in ALL_IMAGE_EXTENSIONS:
                return ToolResult.error_result(
                    ToolErrorCode.INVALID_ARGUMENT,
                    f"Unsupported visual file type: {ext}",
                )

            file_stat = path.stat()
            size_limit = MAX_INLINE_VIDEO_SIZE if is_video else MAX_IMAGE_SIZE
            if file_stat.st_size > size_limit:
                return ToolResult.error_result(
                    ToolErrorCode.FILE_TOO_LARGE,
                    f"Visual file too large ({file_stat.st_size} bytes). Max size is {size_limit} bytes.",
                )

            # Direct image return when the active main model supports vision
            # and independent analysis was not explicitly requested.
            if not is_video and not independent and context_supports_vision(ctx):
                prepared = await asyncio.to_thread(prepare_image_for_model, path)
                active_model = resolve_context_model_id(ctx)
                focus_note = (
                    f" Focus: {prompt}"
                    if prompt
                    and prompt.strip()
                    and prompt.strip() != DEFAULT_VISUAL_PROMPT
                    else ""
                )
                result = ToolResult.success_result(
                    f"Attached image '{path.name}' ({prepared.dimensions_label}, "
                    f"{prepared.media_type}) directly for visual inspection.{focus_note}",
                    metadata={
                        "visual_path": str(path),
                        "analysis_mode": "direct_image",
                        "media_type": prepared.media_type,
                        "width": prepared.width,
                        "height": prepared.height,
                        "original_width": prepared.original_width,
                        "original_height": prepared.original_height,
                        "resized": prepared.resized,
                        "model": active_model,
                    },
                )
                return ToolReturn(
                    return_value=result,
                    content=[
                        BinaryContent(
                            data=prepared.data, media_type=prepared.media_type
                        )
                    ],
                )

            return await analyze_visual_with_model(ctx, path, prompt, is_video=is_video)

        except Exception as e:
            logger.error("Visual analysis failed: {}", e)
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED, f"Failed to analyze visual: {str(e)}"
            )


__all__ = [
    "IMAGE_MIME_TYPES",
    "MAX_DASHSCOPE_VIDEO_SIZE",
    "MAX_IMAGE_SIZE",
    "MAX_INLINE_VIDEO_SIZE",
    "VIDEO_EXTENSIONS",
    "VIDEO_MIME_TYPES",
    "VIDEO_NATIVE_PROVIDERS",
    "VISION_MAX_TOKENS",
    "VisualAnalysisTool",
    "analyze_visual_with_model",
]
