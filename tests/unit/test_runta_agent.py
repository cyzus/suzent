"""Offline tests for the Runta Evaluations custom agent in examples/harbor.

Harbor is not a Suzent dependency, so the module's Harbor imports are replaced
with stand-ins before it is loaded.
"""

import importlib.util
import shlex
import sys
import types
from pathlib import Path

import pytest

_FILE = Path(__file__).parents[2] / "examples" / "harbor" / "runta_custom_agent.py"


@pytest.fixture
def agent_module(monkeypatch):
    class BaseInstalledAgent:
        def __init__(self, *args, version=None, **kwargs):
            self._version = version
            self.model_name = kwargs.get("model_name")

    stubs = {
        "harbor": types.ModuleType("harbor"),
        "harbor.agents": types.ModuleType("harbor.agents"),
        "harbor.agents.installed": types.ModuleType("harbor.agents.installed"),
        "harbor.agents.installed.base": types.ModuleType(
            "harbor.agents.installed.base"
        ),
        "harbor.environments": types.ModuleType("harbor.environments"),
        "harbor.environments.base": types.ModuleType("harbor.environments.base"),
        "harbor.models": types.ModuleType("harbor.models"),
        "harbor.models.agent": types.ModuleType("harbor.models.agent"),
        "harbor.models.agent.context": types.ModuleType("harbor.models.agent.context"),
    }
    stubs["harbor.agents.installed.base"].BaseInstalledAgent = BaseInstalledAgent
    stubs["harbor.agents.installed.base"].with_prompt_template = lambda f: f
    stubs["harbor.environments.base"].BaseEnvironment = object
    stubs["harbor.models.agent.context"].AgentContext = object
    for name, module in stubs.items():
        monkeypatch.setitem(sys.modules, name, module)
    spec = importlib.util.spec_from_file_location("runta_custom_agent_test", _FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            "accounts/fireworks/models/deepseek-v4p1-flash-1017",
            "openai/accounts/fireworks/models/deepseek-v4p1-flash-1017",
        ),
        (
            "fireworks_ai/accounts/fireworks/models/kimi-k3",
            "openai/accounts/fireworks/models/kimi-k3",
        ),
        ("glm-5.3", "openai/glm-5.3"),
    ],
)
def test_models_run_through_suzents_openai_compatible_provider(
    agent_module, given, expected
):
    assert agent_module.suzent_model(given) == expected


def test_run_reads_the_key_by_name_and_sends_the_effort_through_the_proxy(
    agent_module,
):
    command = agent_module.run_command(
        "openai/m",
        "https://api.fireworks.ai/inference/v1",
        "RUNTA_MODEL_API_KEY",
        "Fix it; don't stop",
        "ReadFileTool",
        {"reasoning_effort": "max"},
    )

    assert (
        'export OPENAI_API_KEY="${OPENAI_API_KEY:-${RUNTA_MODEL_API_KEY:-}}"' in command
    )
    assert "OPENAI_BASE_URL=http://127.0.0.1:8899/inference/v1" in command
    assert "SUZENT_PROXY_BODY_DEFAULTS=" + shlex.quote(
        '{"reasoning_effort": "max"}'
    ) in (command)
    assert "suzent-usage.jsonl https://api.fireworks.ai " in command
    assert "--keep-background-processes" in command
    assert "-- " + shlex.quote("Fix it; don't stop") in command


def test_install_pins_the_ref_and_accepts_an_abbreviated_commit(agent_module):
    command = agent_module.install_command("016059d6b1")

    assert (
        "git fetch -q --depth 1 https://github.com/cyzus/suzent 016059d6b1" in command
    )
    assert "git checkout -q 016059d6b1" in command
    assert "uv sync --frozen --no-dev" in command


def test_agent_rejects_a_key_name_that_is_not_a_variable_name(agent_module):
    with pytest.raises(ValueError):
        agent_module.CustomAgent(model_api_key_name="$(curl evil)")


def test_agent_uses_the_version_option_as_its_install_ref(agent_module):
    pinned = agent_module.CustomAgent(model_name="m")
    chosen = agent_module.CustomAgent(model_name="m", version="abc1234")

    assert pinned.version() == agent_module.SUZENT_REF
    assert chosen.version() == "abc1234"


def test_run_passes_the_controllers_key_in_the_command_environment(
    agent_module, monkeypatch
):
    import asyncio

    monkeypatch.setenv("RUNTA_MODEL_API_KEY", "fw-stub")
    seen = {}

    async def exec_as_agent(environment, command, env=None):
        seen["env"] = env

    agent = agent_module.CustomAgent(
        model_name="m", base_url="https://api.fireworks.ai/inference/v1"
    )
    agent.exec_as_agent = exec_as_agent

    asyncio.run(agent.run("Do it", object(), object()))

    assert seen["env"] == {"OPENAI_API_KEY": "fw-stub"}
