"""Prepare on-device speech or generate a replayable audio artifact."""

import asyncio
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, ValidationError
from pydantic_ai import RunContext

from suzent.core.agent_deps import AgentDeps
from suzent.core.library_index import artifacts_dir, register_artifacts
from suzent.core.role_router import get_role_router
from suzent.llm import _litellm, _litellm_model_and_kwargs
from suzent.tools.base import Tool, ToolErrorCode, ToolGroup, ToolResult
from suzent.voice.settings import VoiceSettings, get_voice_settings
from suzent.voice.synthesis import synthesize_api_tts


class SpeakTool(Tool):
    """Prepare speech for playback in the conversation. System speech uses the user's local device without an API; API speech saves audio. Optional arguments override global voice settings."""

    name = "SpeakTool"
    tool_name = "speak"
    group = ToolGroup.CREATIVE

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        text: Annotated[
            str,
            Field(min_length=1, max_length=20000, description="Exact text to read."),
        ],
        prompt: Annotated[
            str | None,
            Field(
                description="API model tone/style instructions; system speech cannot interpret these."
            ),
        ] = None,
        engine: Annotated[
            Literal["system", "api"] | None,
            Field(description="Speech engine override: local system or API speech."),
        ] = None,
        voice: Annotated[
            str | None, Field(description="System voice name/URI or API voice ID.")
        ] = None,
        speed: Annotated[
            float | None,
            Field(
                ge=0.25,
                le=4,
                description="Speech rate multiplier; provider support varies.",
            ),
        ] = None,
        pitch: Annotated[
            float | None, Field(ge=0, le=2, description="System speech only.")
        ] = None,
        volume: Annotated[
            float | None, Field(ge=0, le=1, description="Playback volume.")
        ] = None,
        language: Annotated[
            str | None, Field(description="System speech language, e.g. zh-CN.")
        ] = None,
        response_format: Annotated[
            Literal["auto", "mp3", "wav", "opus", "aac", "flac"] | None,
            Field(description="API audio format; auto uses the provider default."),
        ] = None,
    ) -> ToolResult:
        if not text.strip() or len(text) > 20000:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT, "Provide 1–20000 characters of text."
            )
        try:
            overrides = {
                key: value
                for key, value in {
                    "engine": engine,
                    "voice": voice,
                    "speed": speed,
                    "pitch": pitch,
                    "volume": volume,
                    "language": language,
                    "response_format": response_format,
                    "instructions": prompt,
                }.items()
                if value is not None
            }
            settings = VoiceSettings.model_validate(
                get_voice_settings().model_dump() | overrides
            )
            metadata = {"speech_id": uuid4().hex, "text": text, **settings.model_dump()}
            if settings.engine == "system":
                if (
                    ctx.deps.interaction_profile != "interactive"
                    or ctx.deps.social_context
                ):
                    raise ValueError(
                        "System speech needs the desktop chat to play it; configure Settings → Model Roles → TTS and use engine=api here."
                    )
                return ToolResult.success_result(
                    "System speech is ready for playback on the current device. Style instructions and output format do not apply to system speech.",
                    metadata=metadata,
                )
            if pitch is not None or language is not None:
                raise ValueError(
                    "pitch and language are system speech options; use prompt for API style guidance."
                )
            model = get_role_router().get_model_id("tts")
            if not model:
                raise ValueError(
                    "Configure Settings → Model Roles → TTS for API speech."
                )
            content, audio_format = await synthesize_api_tts(
                model=model,
                text=text,
                settings=settings,
                litellm_fn=_litellm,
                route_model_fn=_litellm_model_and_kwargs,
            )
            directory = artifacts_dir(ctx.deps, "audio")
            path = directory / f"speech_{uuid4().hex}.{audio_format}"
            await asyncio.to_thread(path.write_bytes, content)
            register_artifacts(ctx.deps, [str(path)], "generated speech")
            return ToolResult.success_result(
                "Speech generated and saved.",
                metadata={
                    **metadata,
                    "response_format": audio_format,
                    "saved_paths": [str(path)],
                },
            )
        except (ValidationError, ValueError) as exc:
            return ToolResult.error_result(ToolErrorCode.INVALID_ARGUMENT, str(exc))
        except Exception as exc:
            return ToolResult.error_result(
                ToolErrorCode.EXECUTION_FAILED, f"Speech generation failed: {exc}"
            )
