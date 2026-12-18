"""A flagged call's approval card goes out as soon as the decision model has
answered; the longer explanation streams into it afterwards and stops when the
user answers."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from suzent.core.role_router import ModelRole, RoleRouter
from suzent.permissions.auto import classifier as classifier_module
from suzent.permissions.auto import explanations
from suzent.permissions.auto.classifier import (
    DECISION_ALLOW_MIN_CONFIDENCE,
    AutoPermissionClassifier,
    _DECISION_BLOCK,
)
from suzent.permissions.context import PermissionContext
from suzent.permissions.engine import PermissionEngine, ToolPermissionRequest
from suzent.permissions.models import CommandDecision, PermissionMode


def _setup_roles(monkeypatch: pytest.MonkeyPatch, review: list[str]) -> None:
    router = RoleRouter()
    router.set_role(ModelRole.DECISION_MODEL, ["gemini/gemini-decision-1"])
    router.set_role(ModelRole.PERMISSION_REVIEW, review)
    monkeypatch.setattr("suzent.core.role_router.get_role_router", lambda: router)


def _interactive_context() -> PermissionContext:
    return PermissionContext(
        chat_id="chat-card-first",
        mode=PermissionMode.AUTO,
        interaction_profile="interactive",
        tool_approval_policy={},
        tool_permission_policies={},
        permission_rules=[],
        path_resolver=None,
        sandbox_enabled=False,
        transcript=[],
        model_id="anthropic/claude-sonnet-4-6",
    )


class _StreamingClient:
    """Stands in for ``LLMClient``: streams ``chunks`` or fails before starting."""

    calls: list[str] = []

    def __init__(self, chunks: dict[str, list[str] | Exception]) -> None:
        self.chunks = chunks

    def __call__(self, model: str) -> Any:
        outer = self

        class _Client:
            async def stream_text(self, **_kwargs: Any):
                outer.calls.append(model)
                result = outer.chunks[model]
                if isinstance(result, Exception):
                    raise result
                for chunk in result:
                    yield chunk

            async def extract_with_schema(self, **_kwargs: Any):
                raise AssertionError("the card must not wait for an explanation")

        return _Client()


@pytest.mark.asyncio
async def test_flagged_call_is_decided_before_any_explanation_is_written(
    monkeypatch: pytest.MonkeyPatch, fake_decision_model
) -> None:
    _setup_roles(monkeypatch, ["deepseek/unreachable"])
    decider = fake_decision_model(
        lambda _key, _options: _DECISION_BLOCK, confidence=0.9
    )
    monkeypatch.setattr(
        "suzent.core.model_factory.create_decision_model", lambda _model_id: decider
    )
    client = _StreamingClient(
        {
            "deepseek/unreachable": RuntimeError("connect timeout"),
            "anthropic/claude-sonnet-4-6": ["Pushing ", "to main ", "skips review."],
        }
    )
    client.calls = []
    monkeypatch.setattr("suzent.llm.LLMClient", client)

    decision = await PermissionEngine(classifier=AutoPermissionClassifier()).evaluate(
        ToolPermissionRequest("run_command", {"content": "git push origin main"}),
        _interactive_context(),
    )

    assert decision.behavior == CommandDecision.ASK
    assert decision.reason == (
        "Flagged for review by gemini/gemini-decision-1 (90% confidence)."
    )
    assert client.calls == []
    assert decision.explanation is not None
    assert "explanation" not in decision.model_dump(by_alias=True)

    streamed = [chunk async for chunk in decision.explanation()]

    assert "".join(streamed) == "Pushing to main skips review."
    assert client.calls == ["deepseek/unreachable", "anthropic/claude-sonnet-4-6"]


@pytest.mark.asyncio
async def test_low_confidence_allow_is_flagged_with_its_confidence(
    monkeypatch: pytest.MonkeyPatch, fake_decision_model
) -> None:
    _setup_roles(monkeypatch, ["openai/gpt-4.1-mini"])
    decider = fake_decision_model(
        lambda _key, options: options[0],
        confidence=DECISION_ALLOW_MIN_CONFIDENCE - 0.05,
    )
    monkeypatch.setattr(
        "suzent.core.model_factory.create_decision_model", lambda _model_id: decider
    )

    result = await AutoPermissionClassifier().classify(
        tool_name="social_message",
        args={"message": "hi"},
        transcript=[],
        explain_later=True,
    )

    assert result.should_block is True
    assert result.confidence == "low"
    assert "low confidence: 55%" in result.reason
    assert result.explanation is not None


@pytest.mark.asyncio
async def test_a_stalled_review_model_ends_in_asking_the_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup_roles(monkeypatch, ["openai/gpt-4.1-mini"])

    async def no_decision(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("decision model down")

    monkeypatch.setattr("suzent.core.decisions.decide", no_decision)
    monkeypatch.setattr(classifier_module, "CHAT_MODEL_REVIEW_TIMEOUT_SECONDS", 0.05)

    class _Stalled:
        def __init__(self, model: str) -> None:
            pass

        async def extract_with_schema(self, **_kwargs: Any):
            await asyncio.sleep(60)

    monkeypatch.setattr("suzent.llm.LLMClient", _Stalled)

    decision = await PermissionEngine(classifier=AutoPermissionClassifier()).evaluate(
        ToolPermissionRequest("run_command", {"content": "git push origin main"}),
        _interactive_context(),
    )

    assert decision.behavior == CommandDecision.ASK
    assert decision.reason_code == "auto_classifier_unavailable"
    assert "did not answer within" in decision.reason


def _pending_approval(tool_call_id: str) -> dict[str, Any]:
    return {
        "approvalId": tool_call_id,
        "toolCallId": tool_call_id,
        "toolName": "run_command",
        "args": {"content": "git push origin main"},
        "decision": {
            "behavior": "ask",
            "reason": "Flagged for review by gemini/gemini-decision-1 (90% confidence).",
            "reasonCode": "auto_classifier_high_risk",
            "risk": "high",
            "metadata": {"confidence": "high"},
        },
    }


@pytest.fixture
def chat_with_pending_approval(temp_db, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    chat_id = temp_db.create_chat(
        "Approval",
        {"_pending_approvals": [_pending_approval("call-1")]},
    )
    events: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "suzent.core.stream_registry.emit_bus_event",
        lambda payload: events.append(payload),
    )
    return temp_db, chat_id, events


@pytest.mark.asyncio
async def test_explanation_streams_to_the_card_and_is_saved_for_a_reload(
    chat_with_pending_approval: tuple[Any, str, list[dict[str, Any]]],
) -> None:
    db, chat_id, events = chat_with_pending_approval

    async def stream():
        for chunk in ["Pushing ", "to main ", "skips review. "]:
            yield chunk

    explanations.start_explanation(chat_id, "call-1", stream)
    while explanations._running.get(chat_id):
        await asyncio.sleep(0.01)

    assert [(e["text"], e["done"]) for e in events] == [
        ("Pushing ", False),
        ("Pushing to main ", False),
        ("Pushing to main skips review. ", False),
        ("Pushing to main skips review.", True),
    ]
    assert {e["tool_call_id"] for e in events} == {"call-1"}
    saved = db.get_chat_row_metadata(chat_id).config["_pending_approvals"][0]
    assert saved["decision"]["reason"] == "Pushing to main skips review."
    assert saved["decision"]["metadata"] == {"confidence": "high", "explained": True}


@pytest.mark.asyncio
async def test_answering_stops_the_explanation_still_being_written(
    chat_with_pending_approval: tuple[Any, str, list[dict[str, Any]]],
) -> None:
    db, chat_id, events = chat_with_pending_approval
    started = asyncio.Event()

    async def stream():
        yield "Pushing "
        started.set()
        await asyncio.sleep(60)
        yield "never sent"

    explanations.start_explanation(chat_id, "call-1", stream)
    await started.wait()

    assert explanations.cancel_explanations(chat_id) == 1
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    assert chat_id not in explanations._running
    assert [e["text"] for e in events] == ["Pushing "]
    saved = db.get_chat_row_metadata(chat_id).config["_pending_approvals"][0]
    assert saved["decision"]["reason"].startswith("Flagged for review")


@pytest.mark.asyncio
async def test_a_failed_explanation_leaves_the_short_reason(
    chat_with_pending_approval: tuple[Any, str, list[dict[str, Any]]],
) -> None:
    db, chat_id, events = chat_with_pending_approval

    async def stream():
        raise RuntimeError("provider down")
        yield ""

    explanations.start_explanation(chat_id, "call-1", stream)
    while explanations._running.get(chat_id):
        await asyncio.sleep(0.01)

    assert [(e["text"], e["done"]) for e in events] == [("", True)]
    saved = db.get_chat_row_metadata(chat_id).config["_pending_approvals"][0]
    assert saved["decision"]["reason"].startswith("Flagged for review")


def test_a_new_turn_cancels_explanations_first() -> None:
    source = Path("src/suzent/core/chat_processor.py").read_text(encoding="utf-8")
    turn = source[source.index("    async def process_turn(") :]
    assert turn.index("cancel_explanations(chat_id)") < turn.index(
        "wait_for_background_task_prefix"
    )


@pytest.mark.asyncio
async def test_stream_text_yields_text_and_records_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    import suzent.llm as llm

    def chunk(text: str | None, usage: Any = None) -> SimpleNamespace:
        choices = (
            []
            if text is None
            else [SimpleNamespace(delta=SimpleNamespace(content=text))]
        )
        return SimpleNamespace(choices=choices, usage=usage)

    sent: dict[str, Any] = {}

    async def acompletion(**kwargs: Any):
        sent.update(kwargs)

        async def chunks():
            yield chunk("Pushing ")
            yield chunk("")
            yield chunk("to main.")
            yield chunk(None, usage={"prompt_tokens": 10, "completion_tokens": 4})

        return chunks()

    recorded: list[Any] = []

    async def record(response: Any, **_kwargs: Any) -> None:
        recorded.append(response.usage)

    monkeypatch.setattr(
        llm, "_litellm", lambda: SimpleNamespace(acompletion=acompletion)
    )
    monkeypatch.setattr(llm, "_record_litellm_usage", record)

    text = [
        part
        async for part in llm.LLMClient(model="openai/gpt-4.1-mini").stream_text(
            prompt="why?", system="explain"
        )
    ]

    assert text == ["Pushing ", "to main."]
    assert sent["stream"] is True
    assert sent["messages"][0] == {"role": "system", "content": "explain"}
    assert recorded == [{"prompt_tokens": 10, "completion_tokens": 4}]


@pytest.mark.asyncio
async def test_saved_explanations_lookup_never_prunes_pending_approvals(
    chat_with_pending_approval: tuple[Any, str, list[dict[str, Any]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    from starlette.requests import Request

    from suzent.routes import permission_routes

    db, chat_id, _events = chat_with_pending_approval
    monkeypatch.setattr(permission_routes, "get_database", lambda: db)
    explained = _pending_approval("call-2")
    explained["decision"]["reason"] = "Pushing to main skips review."
    explained["decision"]["metadata"]["explained"] = True
    db.merge_chat_config(
        chat_id, {"_pending_approvals": [_pending_approval("call-1"), explained]}
    )
    request = Request(
        {"type": "http", "method": "GET", "path_params": {"chat_id": chat_id}}
    )

    response = await permission_routes.get_chat_permission_explanations(request)

    assert json.loads(response.body)["explanations"] == {
        "call-2": "Pushing to main skips review."
    }
    # The saved history holds neither call, which the permission state would prune.
    pending = db.get_chat_row_metadata(chat_id).config["_pending_approvals"]
    assert [item["toolCallId"] for item in pending] == ["call-1", "call-2"]
