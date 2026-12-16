import asyncio
from types import SimpleNamespace

import pytest
from pydantic_ai.tools import ToolDenied

from suzent.permissions.models import (
    CommandDecision,
    PermissionDecision,
    PermissionRisk,
)
from suzent.streaming import (
    _deferred_approval_status,
    _DraftDisplayAccumulator,
    _evaluate_deferred_approvals,
    _tool_call_args_dict,
)


def test_deferred_tool_denied_is_not_treated_as_truthy_approval() -> None:
    assert _deferred_approval_status(ToolDenied()) == "denied"
    assert _deferred_approval_status(False) == "denied"
    assert _deferred_approval_status(True) == "executed"


def test_tool_call_args_dict_decodes_json_string_arguments() -> None:
    call = SimpleNamespace(
        args='{"content":"python --version","description":"Check Python version"}'
    )

    assert _tool_call_args_dict(call) == {
        "content": "python --version",
        "description": "Check Python version",
    }


def test_tool_call_args_dict_prefers_provider_decoder() -> None:
    call = SimpleNamespace(
        args="not-json",
        args_as_dict=lambda: {"content": "python --version"},
    )

    assert _tool_call_args_dict(call) == {"content": "python --version"}


@pytest.mark.parametrize(
    "event",
    [
        SimpleNamespace(
            type="TOOL_CALL_START", tool_call_id="call-1", tool_call_name="BashTool"
        ),
        SimpleNamespace(
            type="CUSTOM",
            name="tool_approval_request",
            value={
                "toolCallId": "call-1",
                "toolName": "BashTool",
                "approvalId": "approval-1",
            },
        ),
        SimpleNamespace(
            type="CUSTOM",
            name="tool_approval_result",
            value={
                "toolCallId": "call-1",
                "toolName": "BashTool",
                "status": "executed",
                "output": "ok",
            },
        ),
        SimpleNamespace(
            type="CUSTOM",
            name="tool_permission_resolution",
            value={"toolCallId": "call-1", "toolName": "BashTool", "behavior": "allow"},
        ),
    ],
)
def test_draft_recovers_tool_name_after_approval_resolution(
    event: SimpleNamespace,
) -> None:
    accumulator = _DraftDisplayAccumulator("chat-1", "run-1")
    accumulator.apply(
        SimpleNamespace(
            type="CUSTOM",
            name="tool_permission_resolution",
            value={"toolCallId": "call-1", "behavior": "allow"},
        )
    )
    accumulator.apply(event)
    assert len(accumulator.parts) == 1
    assert accumulator.parts[0]["toolName"] == "BashTool"
    assert accumulator.parts[0]["permissionResolution"]["behavior"] == "allow"


def test_draft_names_resolved_tool_without_an_earlier_start() -> None:
    accumulator = _DraftDisplayAccumulator("chat-1", "run-1")
    accumulator.apply(
        SimpleNamespace(
            type="CUSTOM",
            name="tool_permission_resolution",
            value={"toolCallId": "call-1", "toolName": "BashTool", "behavior": "allow"},
        )
    )
    assert accumulator.parts[0]["toolName"] == "BashTool"
    assert accumulator.parts[0]["state"] == "running"


@pytest.mark.asyncio
async def test_evaluate_deferred_approvals_runs_concurrently_and_preserves_order() -> (
    None
):
    in_flight = 0
    max_in_flight = 0
    gate = asyncio.Event()
    calls = [
        SimpleNamespace(
            tool_name="edit_file",
            tool_call_id=f"call-{idx}",
            args={"file_path": f"file_{idx}.py"},
        )
        for idx in range(4)
    ]

    class FakeEngine:
        async def evaluate(self, request, _context):
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            if max_in_flight == len(calls):
                gate.set()
            await asyncio.wait_for(gate.wait(), timeout=2.0)
            # Finish earlier calls slightly later to verify output order matches input.
            idx = int(request.tool_call_id.split("-")[1])
            await asyncio.sleep((len(calls) - idx) * 0.01)
            in_flight -= 1
            return PermissionDecision(
                behavior=CommandDecision.ASK,
                reason=f"review {request.tool_call_id}",
                reasonCode="auto_classifier_high_risk",
                risk=PermissionRisk.HIGH,
            )

    evaluated = await _evaluate_deferred_approvals(calls, FakeEngine(), object())

    assert max_in_flight == len(calls)
    assert [tc.tool_call_id for tc, _, _ in evaluated] == [
        "call-0",
        "call-1",
        "call-2",
        "call-3",
    ]
    assert [args["file_path"] for _, args, _ in evaluated] == [
        "file_0.py",
        "file_1.py",
        "file_2.py",
        "file_3.py",
    ]
    assert [dec.reason for _, _, dec in evaluated] == [
        "review call-0",
        "review call-1",
        "review call-2",
        "review call-3",
    ]
