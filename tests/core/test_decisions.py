from typing import Literal

import pytest
from pydantic import BaseModel, Field

from suzent.core import decisions


class Verdict(BaseModel):
    """Whether a message needs the user."""

    handling: Literal["reply", "ignore"] = Field(description="What should happen?")
    urgent: bool = Field(description="Is it urgent?")


@pytest.mark.asyncio
async def test_decide_returns_typed_answers_with_confidence(fake_decision_model):
    model = fake_decision_model(lambda _key, options: options[-1], confidence=0.7)

    decided = await decisions.decide(
        Verdict, "The build is on fire", instructions="Triage.", model=model
    )

    assert decided.output == Verdict(handling="ignore", urgent=True)
    assert decided.confidence_of("handling") == pytest.approx(0.7)
    assert decided.model_id == "fake-decider"
    [request] = model.requests
    assert request.state == "The build is on fire"
    assert set(request.questions) == {"handling", "urgent"}


@pytest.mark.asyncio
async def test_decide_is_none_without_a_configured_model(monkeypatch):
    monkeypatch.setattr(decisions, "configured_decision_model", lambda: None)

    assert await decisions.decide(Verdict, "x", instructions="Triage.") is None


@pytest.mark.asyncio
async def test_decide_is_none_when_the_model_fails(fake_decision_model):
    model = fake_decision_model(fail=True)

    assert (
        await decisions.decide(Verdict, "x", instructions="Triage.", model=model)
        is None
    )


@pytest.mark.asyncio
async def test_decide_logs_timeout_explicitly(monkeypatch, fake_decision_model):
    import asyncio

    warnings: list[str] = []

    class SlowDecisionModel(fake_decision_model):
        async def decide(self, request, model_settings):
            await asyncio.sleep(1.0)
            return await super().decide(request, model_settings)

    monkeypatch.setattr(decisions, "DECIDE_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(
        decisions.logger,
        "warning",
        lambda message, *args: warnings.append(message.format(*args)),
    )

    result = await decisions.decide(
        Verdict, "x", instructions="Triage.", model=SlowDecisionModel()
    )

    assert result is None
    assert warnings and "timed out" in warnings[0]


@pytest.mark.asyncio
async def test_decide_builds_decision_model_off_the_event_loop(
    monkeypatch, fake_decision_model
):
    import asyncio
    import threading

    entered = threading.Event()
    release = threading.Event()
    loop_thread_id = threading.get_ident()
    build_thread_ids: list[int] = []

    def slow_create_decision_model(_model_id: str):
        build_thread_ids.append(threading.get_ident())
        entered.set()
        assert release.wait(5), "create_decision_model was never released"
        return fake_decision_model(lambda _key, options: options[0], confidence=0.9)

    monkeypatch.setattr(decisions, "configured_decision_model", lambda: "acme/decider")
    monkeypatch.setattr(
        "suzent.core.model_factory.create_decision_model", slow_create_decision_model
    )

    task = asyncio.create_task(decisions.decide(Verdict, "x", instructions="Triage."))
    await asyncio.to_thread(entered.wait, 3)

    # Event loop must remain responsive while create_decision_model runs.
    ticks = 0
    for _ in range(3):
        await asyncio.sleep(0.01)
        ticks += 1
    assert ticks == 3

    release.set()
    decided = await task
    assert decided is not None
    assert build_thread_ids and build_thread_ids[0] != loop_thread_id
