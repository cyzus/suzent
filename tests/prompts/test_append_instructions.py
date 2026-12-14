from unittest.mock import MagicMock, patch

import pytest

import suzent.agent_manager as am


def _base_instructions(config: dict, saved: str = "") -> str:
    captured: dict = {}

    def fake_register(agent, **kwargs):
        captured["base_instructions"] = kwargs.get("base_instructions")

    with (
        patch.object(am.CONFIG, "instructions", saved),
        patch.object(am, "create_pydantic_ai_model", return_value=MagicMock()),
        patch.object(am, "get_enabled_models_from_db", return_value=["test/model"]),
        patch.object(am, "_build_mcp_servers", return_value=[]),
        patch.object(am, "Agent", lambda model, **kwargs: MagicMock()),
        patch.object(am, "register_dynamic_instructions", fake_register),
    ):
        am.create_agent({"model": "test/model", **config})
    return captured["base_instructions"]


@pytest.mark.parametrize(
    ("saved", "expected"),
    [
        ("", "Check your work."),
        ("Answer in French.", "Answer in French.\n\nCheck your work."),
    ],
)
def test_appended_instructions_follow_the_users_own(saved, expected):
    assert (
        _base_instructions({"append_instructions": "Check your work."}, saved)
        == expected
    )


def test_without_appended_instructions_the_users_own_stand_alone():
    assert _base_instructions({}, "Answer in French.") == "Answer in French."
