"""
ReadFileTool - Read files from the filesystem.

Supports reading text files directly, converting documents (PDF, DOCX,
PPTX, XLSX, ...) to markdown via :mod:`suzent.tools.filesystem.doc_convert`,
and loading images directly into vision-capable models (with seamless
fallback to an independent vision model for text-only models).
"""

import asyncio
from pathlib import Path
from typing import Annotated, Optional, TypedDict

from pydantic import ConfigDict, Field, with_config
from pydantic_ai import BinaryContent, RunContext, ToolReturn

from suzent.core.agent_deps import AgentDeps
from suzent.core.vision_media import (
    ALL_IMAGE_EXTENSIONS,
    MAX_IMAGE_FILE_SIZE,
    context_supports_vision,
    prepare_image_for_model,
    resolve_context_model_id,
)
from suzent.logger import get_logger
from suzent.tools.base import Tool, ToolErrorCode, ToolGroup, ToolResult
from suzent.tools.filesystem import doc_convert
from suzent.tools.filesystem.file_tool_utils import (
    detect_text_encoding,
    get_or_create_path_resolver,
    is_binary_content,
    is_windows_unc_path,
)

logger = get_logger(__name__)


MAX_READ_FILE_SIZE = 50 * 1024 * 1024  # 50 MiB

_IMAGE_FALLBACK_PROMPT = (
    "Describe this image in detail, including all visible text, labels, "
    "numbers, layout, and key visual elements."
)


@with_config(ConfigDict(extra="allow", use_attribute_docstrings=True))
class ReadFileMetadata(TypedDict, total=False):
    total_lines: int
    start_line: int
    end_line: int
    truncated: bool
    """True when lines after end_line were not returned; read on with offset=end_line + 1."""
    format: str
    """The extension of a converted document or image, such as '.pdf' or '.png'."""
    content_length: int
    abs_path: str
    """The resolved file, so the chat UI can open it in the file preview."""
    analysis_mode: str
    """Image handling mode: 'direct_image' or 'vision_fallback'."""
    media_type: str
    width: int | None
    height: int | None
    original_width: int | None
    original_height: int | None
    resized: bool
    model: str | None


class ReadFileResult(ToolResult):
    metadata: ReadFileMetadata = Field(default_factory=dict)


class ReadFileTool(Tool):
    """
    Read file content from the filesystem.

    Supports:
    - Text files (txt, py, js, etc.)
    - Documents (PDF, DOCX, XLSX, PPTX)
    - Images (attached directly for vision-capable models, or described via vision fallback)
    """

    name = "ReadFileTool"
    tool_name = "read_file"
    model_excluded_metadata = frozenset({"abs_path"})
    group = ToolGroup.FILESYSTEM
    builtin = True
    session_guidance = None
    guidance_priority = 20

    # Annotated as ToolReturn[ReadFileResult] (not a union) so pydantic-ai and
    # CodeMode extract ReadFileResult cleanly as the return schema; bare
    # ReadFileResult returns on text/doc/error paths are accepted at runtime.
    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        file_path: Annotated[str, Field(description="Path to the file to read.")],
        offset: Annotated[
            Optional[int],
            Field(
                description=(
                    "1-based line number to start reading from. "
                    "Provide with `limit` to read a specific line range, "
                    "or alone when the file is too large to read at once."
                ),
                ge=1,
            ),
        ] = None,
        limit: Annotated[
            Optional[int],
            Field(
                description=(
                    "Maximum number of lines to read. "
                    "Omit to read the whole file (up to 2000 lines by default)."
                ),
                ge=1,
            ),
        ] = None,
    ) -> ToolReturn[ReadFileResult]:
        """Read a file from the filesystem. You can access any file directly with this tool.
        Assume this tool is able to read all files. If the user provides a path, assume it is valid.

        Reads up to 2000 lines by default. Results include line numbers (cat -n format).
        For large files use offset+limit to read in chunks.
        Supports text files, documents (PDF, DOCX, PPTX, XLSX → markdown), and images
        (returned directly to vision-capable models or described via a vision model).
        This tool reads files only; to list a directory use glob_search.

        Args:
            ctx: The run context with agent dependencies.
            file_path: Path to the file to read.
            offset: 1-based line number to start from.
            limit: Number of lines to read.

        Returns:
            ToolResult with file content (with line numbers), multimodal image return, or error.
        """
        resolver = get_or_create_path_resolver(ctx.deps)

        try:
            if is_windows_unc_path(file_path):
                return ReadFileResult.error_result(
                    ToolErrorCode.UNC_PATH_NOT_SUPPORTED,
                    "UNC paths are not supported by read_file",
                )

            # Resolve the path
            resolved_path = resolver.resolve(file_path)

            # Check if file exists
            if not resolved_path.exists():
                return ReadFileResult.error_result(
                    ToolErrorCode.FILE_NOT_FOUND, f"File not found: {file_path}"
                )

            if not resolved_path.is_file():
                return ReadFileResult.error_result(
                    ToolErrorCode.FILE_REQUIRED, f"Path is not a file: {file_path}"
                )

            file_stat = resolved_path.stat()
            if file_stat.st_size > MAX_READ_FILE_SIZE:
                return ReadFileResult.error_result(
                    ToolErrorCode.FILE_TOO_LARGE,
                    f"File too large to read ({file_stat.st_size} bytes). "
                    f"Max size is {MAX_READ_FILE_SIZE} bytes",
                )

            # Get file extension
            ext = resolved_path.suffix.lower()

            if ext in ALL_IMAGE_EXTENSIONS:
                return await self._read_image_file(
                    ctx, resolved_path, file_stat.st_size
                )

            # For text files, read directly with offset/limit support
            text_extensions = {
                ".txt",
                ".py",
                ".js",
                ".ts",
                ".jsx",
                ".tsx",
                ".json",
                ".yaml",
                ".yml",
                ".md",
                ".csv",
                ".html",
                ".css",
                ".scss",
                ".sql",
                ".sh",
                ".bash",
                ".toml",
                ".ini",
                ".cfg",
                ".conf",
                ".log",
                ".xml",
                ".env",
            }

            if ext in doc_convert.CONVERTERS and ext not in text_extensions:
                result = await asyncio.to_thread(
                    self._convert_file, resolved_path, offset, limit
                )
            else:
                # Anything else (source code in other languages, dotfiles, ...)
                # is read as text when it is text; binary files get a clear error.
                result = await asyncio.to_thread(
                    self._read_text_file, resolved_path, offset, limit
                )
            if result.success:
                result.metadata["abs_path"] = str(resolved_path)
            return result

        except ValueError as e:
            return ReadFileResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT, f"Invalid argument: {str(e)}"
            )
        except Exception as e:
            logger.error(f"Error reading file {file_path}: {e}")
            return ReadFileResult.error_result(
                ToolErrorCode.EXECUTION_FAILED, f"Error reading file: {str(e)}"
            )

    async def _read_image_file(
        self, ctx: RunContext[AgentDeps], path: Path, size_bytes: int
    ) -> ReadFileResult | ToolReturn[ReadFileResult]:
        """Return image directly for vision-capable models, or degrade to vision model."""
        if size_bytes > MAX_IMAGE_FILE_SIZE:
            return ReadFileResult.error_result(
                ToolErrorCode.FILE_TOO_LARGE,
                f"Image file too large to read ({size_bytes} bytes). "
                f"Max image size is {MAX_IMAGE_FILE_SIZE} bytes",
            )

        ext = path.suffix.lower()

        if context_supports_vision(ctx):
            prepared = await asyncio.to_thread(prepare_image_for_model, path)
            result = ReadFileResult.success_result(
                f"Loaded image {path.name} ({prepared.dimensions_label}, {prepared.media_type}).",
                metadata={
                    "format": ext,
                    "analysis_mode": "direct_image",
                    "media_type": prepared.media_type,
                    "width": prepared.width,
                    "height": prepared.height,
                    "original_width": prepared.original_width,
                    "original_height": prepared.original_height,
                    "resized": prepared.resized,
                    "model": resolve_context_model_id(ctx),
                    "abs_path": str(path),
                },
            )
            return ToolReturn(
                return_value=result,
                content=[
                    BinaryContent(data=prepared.data, media_type=prepared.media_type)
                ],
            )

        # Text-only main model: seamlessly fall back to an independent vision model.
        from suzent.core.vision_media import resolve_vision_model
        from suzent.tools.creative.visual_analysis_tool import (
            analyze_visual_with_model,
        )

        fallback_model = await asyncio.to_thread(
            resolve_vision_model, ctx, is_video=False
        )
        if not fallback_model:
            return ReadFileResult.error_result(
                ToolErrorCode.BINARY_FILE,
                f"Cannot display image directly because the active model does not "
                f"support vision and no fallback Vision model is configured: {path.name}. "
                "Configure a Vision model in Settings → Model Roles.",
            )

        analysis = await analyze_visual_with_model(
            ctx, path, _IMAGE_FALLBACK_PROMPT, is_video=False, model=fallback_model
        )
        if not analysis.success:
            return ReadFileResult.error_result(
                analysis.error_code or ToolErrorCode.EXECUTION_FAILED,
                analysis.message,
                metadata=dict(analysis.metadata or {}),
            )

        return ReadFileResult.success_result(
            analysis.message,
            metadata={
                "format": ext,
                "analysis_mode": "vision_fallback",
                "model": (analysis.metadata or {}).get("model"),
                "content_length": len(analysis.message),
                "abs_path": str(path),
            },
        )

    def _read_text_file(
        self, path: Path, offset: Optional[int], limit: Optional[int]
    ) -> ReadFileResult:
        """Read a text file with offset/limit support."""
        try:
            raw = path.read_bytes()
            encoding = detect_text_encoding(raw)
            if is_binary_content(raw, encoding):
                return self._binary_error(path)

            try:
                content = raw.decode(encoding)
            except UnicodeDecodeError:
                return self._binary_error(path)

            return self._paginate(content, offset, limit)

        except UnicodeDecodeError:
            return self._binary_error(path)

    @staticmethod
    def _binary_error(path: Path) -> ReadFileResult:
        supported = ", ".join(sorted(doc_convert.CONVERTERS))
        return ReadFileResult.error_result(
            ToolErrorCode.BINARY_FILE,
            f"File appears to be binary, cannot read as text: {path.name}. "
            f"Documents read_file converts: {supported}. "
            "Supported images (PNG, JPEG, WEBP, GIF, BMP, TIFF) can be read directly.",
        )

    @staticmethod
    def _paginate(
        content: str,
        offset: Optional[int],
        limit: Optional[int],
        extra_metadata: Optional[dict] = None,
    ) -> ReadFileResult:
        """Return ``content`` as numbered lines (cat -n style, 1-based)."""
        lines = content.splitlines(keepends=True)
        total_lines = len(lines)

        # offset is 1-based; default to line 1
        start = max((offset or 1) - 1, 0)
        if start >= total_lines:
            return ReadFileResult.success_result(
                f"(File has {total_lines} lines, offset {offset} is beyond end)",
                metadata={"total_lines": total_lines, **(extra_metadata or {})},
            )

        # Apply limit; default to 2000 lines
        effective_limit = limit if limit is not None else 2000
        end = min(start + effective_limit, total_lines)

        numbered = "".join(
            f"{start + i + 1}\t{line}" for i, line in enumerate(lines[start:end])
        )

        truncated = end < total_lines
        header = f"[Lines {start + 1}-{end} of {total_lines}]"
        if truncated:
            header += f" — use offset={end + 1} to read more"
        header += "\n"

        return ReadFileResult.success_result(
            header + numbered,
            metadata={
                "total_lines": total_lines,
                "start_line": start + 1,
                "end_line": end,
                "truncated": truncated,
                **(extra_metadata or {}),
            },
        )

    def _convert_file(
        self, path: Path, offset: Optional[int], limit: Optional[int]
    ) -> ReadFileResult:
        """Convert a document (PDF, DOCX, XLSX, ...) to markdown, then paginate."""
        try:
            logger.info(f"Converting file to markdown: {path}")
            content = doc_convert.convert(path)
        except ImportError as e:
            return ReadFileResult.error_result(
                ToolErrorCode.EXECUTION_FAILED,
                f"Cannot convert {path.suffix} files: missing library ({e.name}).",
            )
        except Exception as e:
            logger.error(f"Error converting file {path}: {e}")
            return ReadFileResult.error_result(
                ToolErrorCode.EXECUTION_FAILED, f"Error converting file: {str(e)}"
            )

        if not content or not content.strip():
            return ReadFileResult.success_result(
                f"Warning: File converted but appears empty: {path.name}",
                metadata={"format": path.suffix, "content_length": 0},
            )

        logger.info(f"Converted {path.name} ({len(content)} chars)")
        return self._paginate(
            content,
            offset,
            limit,
            extra_metadata={"format": path.suffix, "content_length": len(content)},
        )
