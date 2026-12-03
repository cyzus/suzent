import asyncio
from typing import Annotated, Any

from pydantic import Field
from pydantic_ai import BinaryContent, RunContext
from pydantic_ai.direct import model_request
from pydantic_ai.messages import ModelRequest
from pydantic_ai.settings import ModelSettings

from suzent.core.agent_deps import AgentDeps
from suzent.core.model_factory import create_pydantic_ai_model
from suzent.core.model_registry import get_model_registry
from suzent.core.system_reminder import make_user_prompt_part
from suzent.llm import EmptyCompletionError
from suzent.logger import get_logger
from suzent.tools.base import Tool, ToolErrorCode, ToolGroup, ToolResult
from suzent.tools.filesystem.file_tool_utils import get_or_create_path_resolver

logger = get_logger(__name__)

MAX_IMAGE_SIZE = 20 * 1024 * 1024  # 20MB limit
MAX_INLINE_VIDEO_SIZE = 20 * 1024 * 1024
MAX_DASHSCOPE_VIDEO_SIZE = 7 * 1024 * 1024
VIDEO_NATIVE_PROVIDERS: frozenset[str] = frozenset(
    {"gemini", "dashscope", "openrouter"}
)
_LOCAL_THINKING_PROVIDERS: frozenset[str] = frozenset({"vllm", "sglang"})
VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".avi", ".mkv"}
VIDEO_MIME_TYPES = {
    ".mp4": "video/mp4",
    ".mov": "video/mov",
    ".webm": "video/webm",
    ".avi": "video/avi",
    ".mkv": "video/x-matroska",
}
IMAGE_MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

#: Room for a description, and for the reasoning a self-hosted server may
#: insist on emitting first despite being asked not to.
VISION_MAX_TOKENS = 2000


def _supports_native_video(model_id: str) -> bool:
    provider = model_id.partition("/")[0]
    return provider in VIDEO_NATIVE_PROVIDERS and get_model_registry().supports_video(
        model_id
    )


def _vision_model_settings(model_id: str) -> ModelSettings:
    provider = model_id.partition("/")[0]
    if provider == "gemini":
        # Gemini shares its output budget between reasoning and visible text.
        return ModelSettings()
    settings: dict[str, Any] = {"max_tokens": VISION_MAX_TOKENS}
    if provider in _LOCAL_THINKING_PROVIDERS:
        settings["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
    return ModelSettings(**settings)


class VisualAnalysisTool(Tool):
    """Analyze images or send complete videos to a compatible vision model."""

    name: str = "VisualAnalysisTool"
    tool_name: str = "analyze_visual"
    group: ToolGroup = ToolGroup.CREATIVE
    requires_approval: bool = False

    def _resolve_vision_model(
        self, ctx: RunContext[AgentDeps] | None = None, *, is_video: bool = False
    ) -> str | None:
        """Prefer the active chat model when capable; otherwise fall back to RoleRouter."""
        registry = get_model_registry()
        active_model = getattr(getattr(ctx, "deps", None), "model_id", None)
        if isinstance(active_model, str) and active_model.strip():
            active_model = active_model.strip()
            if is_video:
                if _supports_native_video(active_model):
                    return active_model
            elif registry.supports_vision(active_model):
                return active_model
        else:
            active_model = None

        candidates: list[str] = []
        try:
            from suzent.core.role_router import get_role_router

            router = get_role_router()
            raw_ids = router.get_model_ids("vision")
            if isinstance(raw_ids, list) and all(isinstance(m, str) for m in raw_ids):
                candidates = [m for m in raw_ids if m]
            if not candidates:
                single = router.get_model_id("vision")
                if isinstance(single, str) and single:
                    candidates = [single]
        except Exception:
            candidates = []

        if is_video:
            for candidate in candidates:
                if _supports_native_video(candidate):
                    return candidate
            if candidates:
                return candidates[0]
            if active_model and registry.supports_vision(active_model):
                return active_model
            return None

        return candidates[0] if candidates else None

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
                description="What to ask the vision model about the image or video.",
            ),
        ] = "Describe this visual in detail.",
    ) -> ToolResult:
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
            if not is_video and ext not in IMAGE_MIME_TYPES:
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

            model = self._resolve_vision_model(ctx, is_video=is_video)
            if not model:
                return ToolResult.error_result(
                    ToolErrorCode.EXECUTION_FAILED,
                    "No vision model configured. Set it in Settings → Model Roles.",
                )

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

            media_bytes = await asyncio.to_thread(path.read_bytes)
            mime_type = VIDEO_MIME_TYPES[ext] if is_video else IMAGE_MIME_TYPES[ext]
            parts: list[Any] = (
                [BinaryContent(data=media_bytes, media_type=mime_type), prompt]
                if is_video
                else [prompt, BinaryContent(data=media_bytes, media_type=mime_type)]
            )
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
                        chat_id=getattr(ctx.deps, "chat_id", None),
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

        except Exception as e:
            logger.error("Visual analysis failed: {}", e)
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED, f"Failed to analyze visual: {str(e)}"
            )
