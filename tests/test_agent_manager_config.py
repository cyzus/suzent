"""Chat clients cannot switch memory off."""

from suzent.agent_manager import build_agent_config


def test_a_client_memory_switch_is_ignored():
    config = build_agent_config(
        {"memory_enabled": False, "tools": []}, from_client=True
    )

    assert "memory_enabled" not in config


def test_internal_runs_can_still_turn_memory_off():
    config = build_agent_config({"memory_enabled": False, "tools": []})

    assert config["memory_enabled"] is False
