"""Ask the user, on their phone, to share where they are once."""

from __future__ import annotations

import uuid
from contextlib import nullcontext
from typing import Annotated, Literal

from pydantic import BaseModel, Field, ValidationError
from pydantic_ai import RunContext

from suzent.a2ui import pending as pending_questions
from suzent.core.agent_deps import AgentDeps
from suzent.tools.base import Tool, ToolErrorCode, ToolGroup, ToolResult

# About a kilometre, which is what an approximate request promises.
_APPROXIMATE_DECIMALS = 2


class LocationAnswer(BaseModel):
    """What the phone sends back when the user answers the card."""

    status: Literal["shared", "declined"]
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0)


class GetLocationTool(Tool):
    name = "GetLocationTool"
    tool_name = "get_location"
    display_name = "Phone location"
    group = ToolGroup.INTERACTION
    requires_approval = False

    async def forward(
        self,
        ctx: RunContext[AgentDeps],
        reason: Annotated[
            str,
            Field(
                min_length=1,
                max_length=200,
                description="Why it is needed, shown to the user in their language, "
                "e.g. 'To find cafes near you'.",
            ),
        ],
        precise: Annotated[
            bool,
            Field(
                description="Exact position, for directions or a pickup point. "
                "Otherwise it is accurate to about a kilometre."
            ),
        ] = False,
    ) -> ToolResult:
        """Ask the user to share their phone's current location, once.

        The user sees the reason on a card in the phone app and shares or declines,
        so call it only when the answer depends on where they are. It works only
        while they are writing from the phone app.
        """
        deps = ctx.deps
        origin = deps.message_origin
        if (
            origin is None
            or not origin.can_share_location
            or deps.interaction_profile != "interactive"
            or deps.social_context
            or deps.a2ui_queue is None
        ):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "The user is not writing from a phone app that can share a location. "
                "Ask them which place they mean instead.",
            )

        surface_id = f"location_{uuid.uuid4().hex[:12]}"
        future = pending_questions.create(deps.chat_id, surface_id)
        try:
            await deps.a2ui_queue.put(
                {
                    "event": "a2ui.render",
                    "id": surface_id,
                    "component": {
                        "type": "location_request",
                        "reason": reason,
                        "precise": precise,
                    },
                    "target": "inline",
                    "deferred": True,
                }
            )
            with deps.run_clock.paused() if deps.run_clock else nullcontext():
                raw = await future
        finally:
            future.cancel()
        return _result(raw, precise)


def _result(raw: object, precise: bool) -> ToolResult:
    try:
        answer = LocationAnswer.model_validate(raw)
    except ValidationError:
        answer = LocationAnswer(status="shared")
    if answer.status == "declined":
        return ToolResult.success_result(
            "The user chose not to share their location. Do not ask for it again; "
            "ask which place they mean if you need one."
        )
    if answer.latitude is None or answer.longitude is None:
        return ToolResult.success_result(
            "The phone could not get a location. Ask the user which place they mean."
        )
    decimals = 6 if precise else _APPROXIMATE_DECIMALS
    latitude = round(answer.latitude, decimals)
    longitude = round(answer.longitude, decimals)
    accuracy = answer.accuracy_m or 0
    if not precise:
        accuracy = max(accuracy, 1000)
    message = f"Latitude {latitude}, longitude {longitude}"
    if accuracy:
        message += f", accurate to about {round(accuracy)} m"
    return ToolResult.success_result(message + ".")
