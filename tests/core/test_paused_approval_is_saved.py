"""A turn that stops on a tool approval is saved as waiting on that approval."""

import json
from collections.abc import AsyncIterator

from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.tools import DeferredToolRequests

import suzent.streaming as streaming
from suzent.core.agent_deps import AgentDeps


async def test_paused_turn_saves_the_call_as_approval_requested() -> None:
    async def stream(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[dict[int, DeltaToolCall]]:
        yield {
            0: DeltaToolCall(
                name="merge", json_args='{"pr": 1}', tool_call_id="call-merge"
            )
        }

    agent = Agent(
        FunctionModel(stream_function=stream),
        output_type=[str, DeferredToolRequests],
    )

    @agent.tool_plain(requires_approval=True)
    def merge(pr: int) -> str:
        return "merged"

    deps = AgentDeps()
    chunks = [
        chunk
        async for chunk in streaming.stream_agent_responses(agent, "go", deps=deps)
    ]
    events = [
        json.loads(line[6:])
        for chunk in chunks
        for line in chunk.splitlines()
        if line.startswith("data: ")
    ]
    assert any(event.get("name") == "tool_approval_request" for event in events)

    [tool] = [part for part in deps.streamed_message["parts"] if part["type"] == "tool"]
    assert tool["toolCallId"] == "call-merge"
    assert tool["state"] == "approval-requested"
    assert tool["approvalId"]
