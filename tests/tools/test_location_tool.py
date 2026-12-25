"""get_location waits for the phone and passes on no more than was asked for."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from suzent.a2ui import pending
from suzent.core.message_origin import MessageOrigin
from suzent.memory.extraction_queue import _actions
from suzent.tools.location_tool import GetLocationTool

PHONE = MessageOrigin(platform="ios", can_share_location=True)
FIXTURES = json.loads(
    (
        Path(__file__).parents[2] / "packages/mobile-contract/surface-fixtures.json"
    ).read_text()
)


def _deps(**overrides: Any) -> SimpleNamespace:
    values: dict[str, Any] = {
        "chat_id": "chat",
        "message_origin": PHONE,
        "interaction_profile": "interactive",
        "social_context": None,
        "a2ui_queue": asyncio.Queue(),
        "run_clock": None,
    }
    return SimpleNamespace(**{**values, **overrides})


async def _ask(answer: dict[str, Any], precise: bool = False) -> tuple[Any, str]:
    deps = _deps()
    call = asyncio.create_task(
        GetLocationTool().forward(
            SimpleNamespace(deps=deps), reason="To find cafes near you", precise=precise
        )
    )
    surface = await asyncio.wait_for(deps.a2ui_queue.get(), 1)
    assert pending.resolve("chat", surface["id"], answer)
    result = await asyncio.wait_for(call, 1)
    assert not pending.resolve("chat", surface["id"], answer)
    return surface, result.message


async def test_card_says_why_and_how_exact() -> None:
    surface, _ = await _ask({"status": "declined"}, precise=True)
    assert surface["deferred"] is True
    assert surface["component"] == {
        "type": "location_request",
        "reason": "To find cafes near you",
        "precise": True,
    }


@pytest.mark.parametrize(
    "case", FIXTURES["location_answers"], ids=lambda case: case["name"]
)
async def test_phone_answers_are_understood(case: dict[str, Any]) -> None:
    _, message = await _ask(case["answer"], case["precise"])
    assert f"Latitude {case['answer']['latitude']}" in message
    assert f"about {case['answer']['accuracy_m']} m" in message


async def test_approximate_request_drops_an_exact_answer() -> None:
    _, message = await _ask(
        {
            "status": "shared",
            "latitude": 38.722252,
            "longitude": -9.139337,
            "accuracy_m": 5,
        }
    )
    assert message == "Latitude 38.72, longitude -9.14, accurate to about 1000 m."


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ({"status": "declined"}, "chose not to share"),
        ({"status": "shared"}, "could not get a location"),
        ({"status": "shared", "latitude": 95, "longitude": 0}, "could not get"),
        ({"answer": "hello"}, "could not get"),
    ],
)
async def test_no_position_tells_the_agent_what_to_do(
    answer: dict[str, Any], expected: str
) -> None:
    assert expected in (await _ask(answer))[1]


@pytest.mark.parametrize(
    "overrides",
    [
        {"message_origin": None},
        {"message_origin": MessageOrigin()},
        {"message_origin": MessageOrigin(platform="ios")},
        {"interaction_profile": "goal"},
        {"social_context": {"platform": "telegram"}},
        {"a2ui_queue": None},
    ],
)
async def test_nothing_is_asked_where_no_phone_can_answer(
    overrides: dict[str, Any],
) -> None:
    deps = _deps(**overrides)
    result = await GetLocationTool().forward(SimpleNamespace(deps=deps), reason="Why")
    assert not result.success
    assert deps.a2ui_queue is None or deps.a2ui_queue.empty()


def test_memory_never_sees_the_position() -> None:
    part = {"type": "tool", "args": {}, "output": "Latitude 38.72"}
    message = {
        "parts": [
            {**part, "toolName": "get_location"},
            {**part, "toolName": "read_file"},
        ]
    }
    location, other = _actions(message)
    assert "38.72" not in json.dumps(location)
    assert "38.72" in json.dumps(other)
