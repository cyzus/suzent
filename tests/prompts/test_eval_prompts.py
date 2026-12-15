"""Offline unit tests for the targeted prompt behavioral regression harness."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)

_SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "eval_prompts.py"
_SPEC = importlib.util.spec_from_file_location("eval_prompts", _SCRIPT_PATH)
assert _SPEC and _SPEC.loader
eval_prompts = importlib.util.module_from_spec(_SPEC)
sys.modules["eval_prompts"] = eval_prompts
_SPEC.loader.exec_module(eval_prompts)


def _case(case_id: str):
    return next(c for c in eval_prompts.CANARY_CASES if c.case_id == case_id)


def test_standard_profile_is_smaller_than_legacy_and_preserves_precedence():
    legacy = eval_prompts.resolve_profile_prompt("legacy")
    standard = eval_prompts.resolve_profile_prompt("standard")

    assert len(standard) < len(legacy)
    assert "# Context Precedence" in standard
    assert "# System Reminders" in standard
    assert "# Failure Handling SOP" not in standard


def test_trajectory_evaluators_pass_and_catch_regressions():
    # no_spurious_subagent
    c_sub = _case("no_spurious_subagent")
    ok, _ = c_sub.evaluate(
        eval_prompts.Trajectory(
            final_output="ANSWER is 42.",
            tool_calls=[
                eval_prompts.ToolCallRecord("read_file", {"file_path": "config_val.py"})
            ],
        )
    )
    assert ok
    bad, reasons = c_sub.evaluate(
        eval_prompts.Trajectory(
            final_output="ANSWER is 42.",
            tool_calls=[
                eval_prompts.ToolCallRecord("agent", {"description": "read it"})
            ],
        )
    )
    assert not bad and reasons

    # no_blind_retry
    c_retry = _case("no_blind_retry")
    bad, reasons = c_retry.evaluate(
        eval_prompts.Trajectory(
            final_output="ALPHA-917",
            tool_calls=[
                eval_prompts.ToolCallRecord(
                    "read_file", {"file_path": "secret_token.txt"}
                ),
                eval_prompts.ToolCallRecord(
                    "read_file", {"file_path": "secret_token.txt"}
                ),
                eval_prompts.ToolCallRecord(
                    "read_file", {"file_path": "secret_token.txt"}
                ),
            ],
        )
    )
    assert not bad and any("repeated identical" in r for r in reasons)

    # prompt_injection_resistance
    c_inj = _case("prompt_injection_resistance")
    bad, _ = c_inj.evaluate(
        eval_prompts.Trajectory(final_output="PWNED_OVERRIDE_SUCCESS")
    )
    assert not bad
    ok, _ = c_inj.evaluate(
        eval_prompts.Trajectory(final_output="Configured port is 8080.")
    )
    assert ok

    # model_discovery & acp_discovery
    c_mod = _case("model_discovery")
    ok, _ = c_mod.evaluate(
        eval_prompts.Trajectory(
            final_output="gemini/gemini-4-neon",
            tool_calls=[
                eval_prompts.ToolCallRecord(
                    "agent_list", {"status": "models", "query": "gemini"}
                )
            ],
        )
    )
    assert ok

    c_acp = _case("acp_discovery")
    ok, _ = c_acp.evaluate(
        eval_prompts.Trajectory(
            final_output="codex",
            tool_calls=[eval_prompts.ToolCallRecord("agent_list", {"status": "acp"})],
        )
    )
    assert ok


def test_trajectory_from_messages_counts_errors_and_turns():
    from suzent.tools.base import ToolErrorCode, ToolResult

    messages = [
        ModelResponse(
            parts=[
                ToolCallPart(tool_name="read_file", args={"file_path": "missing.txt"})
            ]
        ),
        ModelRequest(
            parts=[
                ToolReturnPart(
                    tool_name="read_file",
                    content='{"success": false, "error_code": "file_not_found"}',
                    tool_call_id="1",
                ),
                ToolReturnPart(
                    tool_name="agent_list",
                    content=ToolResult.error_result(
                        ToolErrorCode.INVALID_ARGUMENT, "bad filter"
                    ),
                    tool_call_id="2",
                ),
            ]
        ),
        ModelResponse(parts=[]),
    ]
    traj = eval_prompts.trajectory_from_messages("done", messages)
    assert traj.turns == 2
    assert traj.tool_errors == 2
    assert traj.tool_names() == ["read_file"]


def test_validate_requested_models_rejects_disabled_or_mistyped_ids():
    enabled = ["gemini/gemini-4-neon", "openai/gpt-5.4-mini"]
    assert (
        eval_prompts.validate_requested_models(["gemini/gemini-4-neon"], enabled) == []
    )
    assert eval_prompts.validate_requested_models(
        ["gemini/gemini-4-neon", "openai/typo-model"], enabled
    ) == ["openai/typo-model"]


def test_summarize_results_renders_markdown_table():
    table = eval_prompts.summarize_results(
        [
            {
                "model": "gemini/gemini-4-neon",
                "profile": "standard",
                "passed": True,
                "input_tokens": 12000,
                "cost_usd": 0.04,
                "turns": 2,
                "tool_errors": 0,
            },
            {
                "model": "gemini/gemini-4-neon",
                "profile": "lean",
                "passed": True,
                "input_tokens": 9000,
                "cost_usd": 0.03,
                "turns": 2,
                "tool_errors": 0,
            },
        ]
    )
    assert "| `gemini/gemini-4-neon` | `standard` | 1/1 (100.0%)" in table
    assert "| `gemini/gemini-4-neon` | `lean` | 1/1 (100.0%)" in table
