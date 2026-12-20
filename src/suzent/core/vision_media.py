"""Shared vision media preparation, model routing, and tool-image windowing.

Centralizes four concerns shared across tools and the agent loop:

1. **Image preparation** (:func:`prepare_image_for_model`): EXIF orientation
   normalization, bounding-box downscaling, and byte-budget compression so
   images attached to model requests stay crisp without blowing up tokens or
   provider payload limits.
2. **Active-model vision detection** (:func:`context_supports_vision`):
   single source of truth for deciding whether a tool can attach
   ``BinaryContent`` directly via multimodal ``ToolReturn`` to the active
   conversation model.
3. **Independent vision model resolution** (:func:`resolve_vision_model`):
   explicit ``vision`` role -> active session model (when capable of the
   requested media type) -> available vision fallback (without downgrading to
   a weak/cheapest model).
4. **Historical tool-image sliding window** (:func:`prune_historical_tool_images`
   and :class:`ToolMediaWindowCapability`): keeps the most recent ``N``
   tool-returned image rounds intact in outgoing model requests while replacing
   older tool-returned images with lightweight text placeholders — without
   mutating stored conversation history or disk logs.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path
from typing import Any, Sequence

from pydantic_ai import BinaryContent, RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.capabilities.abstract import WrapModelRequestHandler
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import ModelRequestContext

from suzent.core.agent_deps import AgentDeps
from suzent.logger import get_logger

logger = get_logger(__name__)

MAX_IMAGE_FILE_SIZE = 20 * 1024 * 1024  # 20 MiB source file cap
MAX_INLINE_VIDEO_SIZE = 20 * 1024 * 1024
MAX_DASHSCOPE_VIDEO_SIZE = 7 * 1024 * 1024

DEFAULT_IMAGE_MAX_DIM = 1568
DEFAULT_IMAGE_MAX_BYTES = 4 * 1024 * 1024  # Safely under 5 MiB provider caps
DEFAULT_JPEG_QUALITY = 85
DEFAULT_TOOL_IMAGE_KEEP_RECENT = 3

VIDEO_NATIVE_PROVIDERS: frozenset[str] = frozenset(
    {"gemini", "dashscope", "openrouter"}
)

VIDEO_EXTENSIONS: frozenset[str] = frozenset({".mp4", ".mov", ".webm", ".avi", ".mkv"})
VIDEO_MIME_TYPES: dict[str, str] = {
    ".mp4": "video/mp4",
    ".mov": "video/mov",
    ".webm": "video/webm",
    ".avi": "video/avi",
    ".mkv": "video/x-matroska",
}

IMAGE_MIME_TYPES: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
CONVERTIBLE_IMAGE_EXTENSIONS: frozenset[str] = frozenset({".bmp", ".tif", ".tiff"})
ALL_IMAGE_EXTENSIONS: frozenset[str] = (
    frozenset(IMAGE_MIME_TYPES) | CONVERTIBLE_IMAGE_EXTENSIONS
)

_PIL_FORMAT_TO_MIME: dict[str, str] = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "GIF": "image/gif",
}


@dataclass(frozen=True)
class PreparedImage:
    """An image prepared for multimodal model input."""

    data: bytes
    media_type: str
    width: int | None = None
    height: int | None = None
    original_width: int | None = None
    original_height: int | None = None
    resized: bool = False

    @property
    def dimensions_label(self) -> str:
        if self.width and self.height:
            if (
                self.resized
                and self.original_width
                and self.original_height
                and (self.original_width, self.original_height)
                != (self.width, self.height)
            ):
                return (
                    f"{self.width}x{self.height} "
                    f"(resized from {self.original_width}x{self.original_height})"
                )
            return f"{self.width}x{self.height}"
        return f"{len(self.data)} bytes"


def _has_alpha(img: Any) -> bool:
    if img.mode in ("RGBA", "LA", "PA"):
        return True
    return img.mode == "P" and "transparency" in getattr(img, "info", {})


def _encode_jpeg(img: Any, *, quality: int) -> bytes:
    if img.mode in ("RGBA", "LA", "PA") or (
        img.mode == "P" and "transparency" in getattr(img, "info", {})
    ):
        rgba = img.convert("RGBA")
        from PIL import Image

        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        rgb = bg
    elif img.mode != "RGB":
        rgb = img.convert("RGB")
    else:
        rgb = img
    buf = BytesIO()
    rgb.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def _encode_png(img: Any) -> bytes:
    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _encode_webp(img: Any, *, quality: int) -> bytes:
    buf = BytesIO()
    img.save(buf, format="WEBP", quality=quality, method=4)
    return buf.getvalue()


def prepare_image_bytes(
    raw: bytes,
    *,
    ext: str = "",
    max_dim: int = DEFAULT_IMAGE_MAX_DIM,
    max_bytes: int = DEFAULT_IMAGE_MAX_BYTES,
    jpeg_quality: int = DEFAULT_JPEG_QUALITY,
) -> PreparedImage:
    """Normalize and resize raw image bytes for multimodal model input.

    Small images already in a standard web format (JPEG/PNG/WEBP/GIF) with no
    EXIF rotation are passed through untouched to avoid recompression loss.
    Oversized or non-standard raster formats (e.g. BMP/TIFF) are downscaled
    and re-encoded within ``max_dim`` and ``max_bytes``.
    """
    ext_lower = ext.lower()
    fallback_mime = IMAGE_MIME_TYPES.get(ext_lower)

    try:
        from PIL import Image, ImageOps

        with Image.open(BytesIO(raw)) as opened:
            orig_format = (opened.format or "").upper()
            native_mime = _PIL_FORMAT_TO_MIME.get(orig_format)
            is_animated = bool(
                getattr(opened, "is_animated", False)
                and getattr(opened, "n_frames", 1) > 1
            )
            exif = opened.getexif()
            orientation = exif.get(274, 1) if exif else 1
            needs_transpose = orientation not in (None, 1)

            if is_animated:
                orig_w, orig_h = opened.size
                if (
                    native_mime
                    and len(raw) <= max_bytes
                    and max(orig_w, orig_h) <= max_dim
                ):
                    return PreparedImage(
                        data=raw,
                        media_type=native_mime,
                        width=orig_w,
                        height=orig_h,
                        original_width=orig_w,
                        original_height=orig_h,
                        resized=False,
                    )
                # Animated image exceeds limits: work on first frame.
                opened.seek(0)
                img = opened.copy()
            else:
                img = (
                    ImageOps.exif_transpose(opened)
                    if needs_transpose
                    else opened.copy()
                )

            orig_w, orig_h = img.size

            if (
                not needs_transpose
                and not is_animated
                and native_mime
                and max(orig_w, orig_h) <= max_dim
                and len(raw) <= max_bytes
            ):
                return PreparedImage(
                    data=raw,
                    media_type=native_mime,
                    width=orig_w,
                    height=orig_h,
                    original_width=orig_w,
                    original_height=orig_h,
                    resized=False,
                )

            resized = False
            cur_w, cur_h = orig_w, orig_h
            if max(cur_w, cur_h) > max_dim:
                scale = max_dim / float(max(cur_w, cur_h))
                new_w = max(1, int(round(cur_w * scale)))
                new_h = max(1, int(round(cur_h * scale)))
                img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
                cur_w, cur_h = img.size
                resized = True

            has_alpha = _has_alpha(img)

            def _try_encode(current: Any) -> tuple[bytes, str]:
                if has_alpha:
                    png_data = _encode_png(current)
                    if len(png_data) <= max_bytes:
                        return png_data, "image/png"
                    webp_data = _encode_webp(current, quality=jpeg_quality)
                    if len(webp_data) <= max_bytes:
                        return webp_data, "image/webp"
                for q in (jpeg_quality, 75, 65, 55):
                    if q > jpeg_quality:
                        continue
                    jpg_data = _encode_jpeg(current, quality=q)
                    if len(jpg_data) <= max_bytes:
                        return jpg_data, "image/jpeg"
                return _encode_jpeg(current, quality=50), "image/jpeg"

            encoded, out_mime = _try_encode(img)
            while len(encoded) > max_bytes and max(cur_w, cur_h) > 256:
                cur_w = max(1, int(round(cur_w * 0.75)))
                cur_h = max(1, int(round(cur_h * 0.75)))
                img = img.resize((cur_w, cur_h), Image.Resampling.LANCZOS)
                resized = True
                encoded, out_mime = _try_encode(img)

            return PreparedImage(
                data=encoded,
                media_type=out_mime,
                width=cur_w,
                height=cur_h,
                original_width=orig_w,
                original_height=orig_h,
                resized=resized,
            )
    except Exception as exc:
        if fallback_mime and len(raw) <= max_bytes:
            logger.debug(
                "Pillow could not decode image ({}); passing raw {} bytes through",
                type(exc).__name__,
                fallback_mime,
            )
            return PreparedImage(data=raw, media_type=fallback_mime)
        raise ValueError(
            f"Unable to prepare image ({ext_lower or 'unknown'}): {exc}"
        ) from exc


def prepare_image_for_model(
    path: Path,
    *,
    max_dim: int = DEFAULT_IMAGE_MAX_DIM,
    max_bytes: int = DEFAULT_IMAGE_MAX_BYTES,
    jpeg_quality: int = DEFAULT_JPEG_QUALITY,
) -> PreparedImage:
    """Read and prepare a local image file for multimodal model input."""
    raw = path.read_bytes()
    return prepare_image_bytes(
        raw,
        ext=path.suffix.lower(),
        max_dim=max_dim,
        max_bytes=max_bytes,
        jpeg_quality=jpeg_quality,
    )


# ---------------------------------------------------------------------------
# Active-model capability detection & independent vision model routing
# ---------------------------------------------------------------------------


def resolve_context_model_id(ctx: Any) -> str | None:
    """Extract the active session's model ID from a tool RunContext, if known."""
    deps = getattr(ctx, "deps", None)
    deps_model = getattr(deps, "model_id", None)
    if isinstance(deps_model, str) and deps_model.strip():
        return deps_model.strip()
    model = getattr(ctx, "model", None)
    model_name = getattr(model, "model_name", None)
    if isinstance(model_name, str) and model_name.strip():
        return model_name.strip()
    return None


def context_supports_vision(ctx: Any, *, require_run_context: bool = False) -> bool:
    """Return True when the active conversation model supports image input."""
    if require_run_context and not isinstance(ctx, RunContext):
        return False
    model_id = resolve_context_model_id(ctx)
    if not model_id:
        return False
    try:
        from suzent.core.model_registry import get_model_registry

        return bool(get_model_registry().supports_vision(model_id))
    except Exception:
        return False


def supports_native_video(model_id: str) -> bool:
    """Return True when ``model_id`` supports native inline video input."""
    from suzent.core.model_registry import get_model_registry

    provider = model_id.partition("/")[0]
    return provider in VIDEO_NATIVE_PROVIDERS and get_model_registry().supports_video(
        model_id
    )


_LIGHTWEIGHT_MODEL_TOKENS: tuple[str, ...] = (
    "mini",
    "nano",
    "lite",
    "micro",
    "haiku",
    "small",
)
_EXTREME_OUTLIER_SLUGS: frozenset[str] = frozenset({"o1-pro", "o3-pro", "o1-preview"})


def _is_lightweight_model(model_id: str) -> bool:
    slug = model_id.rsplit("/", 1)[-1].lower()
    return any(tok in slug for tok in _LIGHTWEIGHT_MODEL_TOKENS)


def _is_outlier_vision_fallback(model_id: str) -> bool:
    slug = model_id.rsplit("/", 1)[-1].lower()
    return slug in _EXTREME_OUTLIER_SLUGS or "deep-research" in slug


def _select_strongest_capable_model(
    candidates: Sequence[str], *, is_video: bool, preferred_provider: str | None = None
) -> str | None:
    """Pick a strong available vision/video chat model without downgrading to a weak model."""
    from suzent.core.model_registry import DECISIONS_ENDPOINT, get_model_registry

    registry = get_model_registry()
    matching: list[tuple[str, Any]] = []
    seen: set[str] = set()
    for mid in candidates:
        if not isinstance(mid, str) or not mid or mid in seen:
            continue
        seen.add(mid)
        caps = registry.get_capabilities(mid)
        if caps is not None:
            if caps.mode != "chat":
                continue
            if caps.supported_endpoints == (DECISIONS_ENDPOINT,):
                continue
        capable = (
            supports_native_video(mid) if is_video else registry.supports_vision(mid)
        )
        if capable:
            matching.append((mid, caps))

    if not matching:
        return None

    def _rank(item: tuple[str, Any]) -> tuple[bool, bool, bool, bool, float, int, str]:
        mid, caps = item
        same_provider = bool(
            preferred_provider and mid.partition("/")[0] == preferred_provider
        )
        cost = (
            (caps.input_cost_per_token + caps.output_cost_per_token)
            if caps is not None
            else 0.0
        )
        ctx_window = (caps.max_input_tokens or caps.context_window) if caps else 0
        # Avoid extreme specialty reasoning outliers (e.g. o1-pro) and weak
        # mini/nano/lite models when flagship vision models are available.
        return (
            _is_outlier_vision_fallback(mid),
            _is_lightweight_model(mid),
            cost <= 0,
            not same_provider,
            -cost if cost > 0 else 0.0,
            -ctx_window,
            mid,
        )

    return min(matching, key=_rank)[0]


def _extract_router_vision_ids(router: Any) -> tuple[list[str], bool]:
    """Read (vision_model_ids, is_explicit) safely from a RoleRouter or mock."""
    raw_ids = router.get_model_ids("vision")
    candidates: list[str] = []
    if isinstance(raw_ids, list) and all(isinstance(m, str) for m in raw_ids):
        candidates = [m for m in raw_ids if m]
    if not candidates:
        single = router.get_model_id("vision")
        if isinstance(single, str) and single:
            candidates = [single]

    has_role_fn = getattr(router, "has_role", None)
    if callable(has_role_fn):
        raw_has = has_role_fn("vision")
        if isinstance(raw_has, bool):
            return candidates, raw_has
    # Mock routers without an explicit boolean `has_role("vision")` treat
    # non-empty returned IDs as explicitly configured.
    return candidates, bool(candidates)


def resolve_vision_model(ctx: Any = None, *, is_video: bool = False) -> str | None:
    """Resolve the model for an independent vision/video call.

    Priority order:
    1. Explicitly configured ``vision`` role (``router.has_role("vision")``).
    2. Current session main model (if it supports the requested media type).
    3. Available vision fallback: inherited ``vision`` role chain (``primary``
       filtered by vision capability) -> strongest enabled capable chat model.
    """
    from suzent.core.model_registry import get_model_registry

    registry = get_model_registry()
    active_model = resolve_context_model_id(ctx)

    explicit_candidates: list[str] = []
    inherited_candidates: list[str] = []
    try:
        from suzent.core.role_router import get_role_router

        router = get_role_router()
        router_ids, is_explicit = _extract_router_vision_ids(router)
        if is_explicit:
            explicit_candidates = router_ids
        else:
            inherited_candidates = router_ids
    except Exception:
        router = None

    # Tier 1: Explicit `vision` role configuration
    if explicit_candidates:
        if not is_video:
            return explicit_candidates[0]
        for candidate in explicit_candidates:
            if supports_native_video(candidate):
                return candidate

    # Tier 2: Current session main model (if it supports the requested media)
    if active_model:
        if is_video:
            if supports_native_video(active_model):
                return active_model
        elif registry.supports_vision(active_model):
            return active_model

    # Tier 3a: Inherited vision role chain (primary filtered by supports_vision)
    if inherited_candidates:
        if not is_video:
            return inherited_candidates[0]
        for candidate in inherited_candidates:
            if supports_native_video(candidate):
                return candidate

    # Tier 3b: Strongest enabled capable chat model from configured providers
    try:
        from suzent.core.providers import get_enabled_models_from_db

        enabled = get_enabled_models_from_db()
    except Exception:
        enabled = []

    if enabled:
        preferred_provider = (
            active_model.partition("/")[0]
            if active_model and "/" in active_model
            else None
        )
        strongest = _select_strongest_capable_model(
            enabled, is_video=is_video, preferred_provider=preferred_provider
        )
        if strongest:
            return strongest

    # Preserve informative error reporting when a model is configured for vision
    # but lacks native video support.
    if is_video:
        if explicit_candidates:
            return explicit_candidates[0]
        if inherited_candidates:
            return inherited_candidates[0]
        if active_model and registry.supports_vision(active_model):
            return active_model

    return None


# ---------------------------------------------------------------------------
# Historical tool-returned image sliding window (non-mutating, request-scoped)
# ---------------------------------------------------------------------------


def _is_image_binary(item: Any) -> bool:
    if not isinstance(item, BinaryContent):
        return False
    media_type = str(getattr(item, "media_type", "") or "").lower()
    return media_type.startswith("image/")


def _part_has_image_binary(part: Any) -> bool:
    content = getattr(part, "content", None)
    if _is_image_binary(content):
        return True
    if isinstance(content, (list, tuple)):
        return any(_is_image_binary(item) for item in content)
    return False


def _is_tool_image_request(message: Any) -> bool:
    """True when ``message`` is a tool-return ModelRequest carrying image media."""
    if not isinstance(message, ModelRequest):
        return False
    parts = getattr(message, "parts", None) or ()
    has_tool_return = any(isinstance(part, ToolReturnPart) for part in parts)
    if not has_tool_return:
        return False
    return any(
        isinstance(part, (UserPromptPart, ToolReturnPart))
        and _part_has_image_binary(part)
        for part in parts
    )


def _extract_tool_image_label(message: ModelRequest) -> tuple[str, str | None]:
    """Derive (tool_name, optional filename) from companion ToolReturnPart(s)."""
    tool_names: list[str] = []
    filename: str | None = None
    for part in message.parts:
        if not isinstance(part, ToolReturnPart):
            continue
        if part.tool_name and part.tool_name not in tool_names:
            tool_names.append(part.tool_name)
        if filename is not None:
            continue
        raw = part.content
        if hasattr(raw, "model_dump"):
            try:
                raw = raw.model_dump(mode="json")
            except Exception:
                raw = None
        if isinstance(raw, dict):
            meta = raw.get("metadata")
            if isinstance(meta, dict):
                for key in ("visual_path", "abs_path", "screenshot_path", "path"):
                    val = meta.get(key)
                    if isinstance(val, str) and val.strip():
                        filename = Path(val.strip()).name or val.strip()
                        break
    label = ", ".join(tool_names) if tool_names else "tool"
    return label, filename


def _image_placeholder(tool_label: str, filename: str | None, media_type: str) -> str:
    mt = media_type or "image"
    if filename:
        return (
            f"[Earlier image from {tool_label} ({filename}, {mt}) omitted "
            f"from context to save tokens; re-read if needed]"
        )
    return (
        f"[Earlier image from {tool_label} ({mt}) omitted from context to save tokens]"
    )


def _replace_images_in_part(part: Any, *, tool_label: str, filename: str | None) -> Any:
    content = getattr(part, "content", None)
    if _is_image_binary(content):
        placeholder = _image_placeholder(
            tool_label, filename, getattr(content, "media_type", "")
        )
        return dataclasses.replace(part, content=placeholder)
    if isinstance(content, (list, tuple)):
        changed = False
        new_items = []
        for item in content:
            if _is_image_binary(item):
                new_items.append(
                    _image_placeholder(
                        tool_label, filename, getattr(item, "media_type", "")
                    )
                )
                changed = True
            else:
                new_items.append(item)
        if changed:
            rebuilt = tuple(new_items) if isinstance(content, tuple) else new_items
            return dataclasses.replace(part, content=rebuilt)
    return part


def prune_historical_tool_images(
    messages: Sequence[Any],
    *,
    keep_recent: int = DEFAULT_TOOL_IMAGE_KEEP_RECENT,
    model_supports_vision: bool | None = None,
) -> list[Any]:
    """Replace older tool-returned images with lightweight text placeholders.

    - Retains the most recent ``keep_recent`` tool-return ``ModelRequest``s
      that carry image ``BinaryContent`` intact.
    - When ``model_supports_vision`` is explicitly ``False``, replaces all
      tool-returned images so a text-only model never receives raw image bytes.
    - Leaves user-uploaded images (in ``ModelRequest``s without
      ``ToolReturnPart``) untouched.
    - Never mutates input messages or parts in place.
    """
    effective_keep = 0 if model_supports_vision is False else max(0, int(keep_recent))

    tool_image_indices = [
        idx for idx, msg in enumerate(messages) if _is_tool_image_request(msg)
    ]
    if not tool_image_indices:
        return list(messages)

    prune_count = max(0, len(tool_image_indices) - effective_keep)
    if prune_count == 0:
        return list(messages)

    prune_indices = set(tool_image_indices[:prune_count])
    out: list[Any] = []
    for idx, msg in enumerate(messages):
        if idx not in prune_indices:
            out.append(msg)
            continue
        tool_label, filename = _extract_tool_image_label(msg)
        new_parts = [
            _replace_images_in_part(part, tool_label=tool_label, filename=filename)
            if isinstance(part, (UserPromptPart, ToolReturnPart))
            else part
            for part in msg.parts
        ]
        out.append(dataclasses.replace(msg, parts=new_parts))
    return out


@dataclass
class ToolMediaWindowCapability(AbstractCapability[AgentDeps]):
    """Bound visual token growth by replacing old tool-returned images per request.

    Runs in ``wrap_model_request`` so only the outgoing model payload is
    pruned; pydantic-ai's stored message history and disk logs remain
    completely intact.
    """

    model_id: str | None = None
    keep_recent: int | None = None

    async def wrap_model_request(
        self,
        ctx: RunContext[AgentDeps],
        *,
        request_context: ModelRequestContext,
        handler: WrapModelRequestHandler,
    ) -> ModelResponse:
        keep = self.keep_recent
        if keep is None:
            from suzent.config import CONFIG

            keep = int(
                getattr(
                    CONFIG, "tool_image_keep_recent", DEFAULT_TOOL_IMAGE_KEEP_RECENT
                )
            )

        effective_model = self.model_id or resolve_context_model_id(ctx)
        model_supports_vision: bool | None = None
        if effective_model:
            try:
                from suzent.core.model_registry import get_model_registry

                model_supports_vision = bool(
                    get_model_registry().supports_vision(effective_model)
                )
            except Exception:
                model_supports_vision = None

        pruned = prune_historical_tool_images(
            request_context.messages,
            keep_recent=keep,
            model_supports_vision=model_supports_vision,
        )
        return await handler(replace(request_context, messages=pruned))
