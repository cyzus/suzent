"""Offline tests for the Runta / Harbor custom agent in examples/harbor.

Harbor is not a Suzent dependency, so its imports are replaced with small
stand-ins before the module is loaded. Trajectory validation against Harbor's
real models is covered by running the agent under Harbor itself.
"""

import asyncio
import enum
import importlib.util
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest

_FILE = Path(__file__).parents[2] / "examples" / "harbor" / "runta_custom_agent.py"
_URL = "https://api.fireworks.ai/inference/v1"


@pytest.fixture
def agent_module(monkeypatch):
    class BaseAgent:
        def __init__(self, logs_dir=None, model_name=None, **kwargs):
            self.logs_dir = Path(logs_dir) if logs_dir else None
            self.model_name = model_name
            self._extra_env = kwargs.get("extra_env") or {}
            self.logger = types.SimpleNamespace(
                warning=lambda *a: None, error=lambda *a: None
            )

    class ModelApiFormat(enum.Enum):
        OPENAI_CHAT_COMPLETIONS = "openai_chat_completions"
        OPENAI_RESPONSES = "openai_responses"

    class Trajectory:
        @staticmethod
        def model_validate(data):
            return types.SimpleNamespace(to_json_dict=lambda: data)

    modules = {
        name: types.ModuleType(name)
        for name in (
            "harbor",
            "harbor.agents",
            "harbor.agents.base",
            "harbor.agents.capabilities",
            "harbor.agents.agent_auth_resolution",
            "harbor.models",
            "harbor.models.model_api_format",
            "harbor.models.trajectories",
        )
    }
    modules["harbor.agents.base"].BaseAgent = BaseAgent
    modules["harbor.agents.capabilities"].AgentCapabilities = lambda **kw: kw
    modules["harbor.agents.agent_auth_resolution"].ModelConnectionSpec = lambda **kw: kw
    modules["harbor.models.model_api_format"].ModelApiFormat = ModelApiFormat
    modules["harbor.models.trajectories"].Trajectory = Trajectory
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    spec = importlib.util.spec_from_file_location("runta_custom_agent_test", _FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _env(values):
    return values.get


def test_explicit_endpoint_and_key_name_win(agent_module):
    target = agent_module.resolve_target(
        "accounts/fireworks/models/x",
        {"base_url": _URL, "model_api_key_name": "RUNTA_MODEL_API_KEY"},
        _env({"RUNTA_MODEL_API_KEY": "k1", "OPENAI_API_KEY": "other"}),
    )

    assert target == (
        "openai/accounts/fireworks/models/x",
        _URL,
        "k1",
        "RUNTA_MODEL_API_KEY",
    )


def test_provider_prefixed_names_use_that_providers_endpoint_and_key(agent_module):
    target = agent_module.resolve_target(
        "fireworks_ai/accounts/fireworks/models/x",
        {},
        _env({"FIREWORKS_API_KEY": "fw"}),
    )

    assert target.model == "openai/accounts/fireworks/models/x"
    assert target.base_url == _URL
    assert (target.api_key, target.key_source) == ("fw", "FIREWORKS_API_KEY")


def test_a_bare_name_uses_the_only_provider_with_a_key(agent_module):
    target = agent_module.resolve_target(
        "deepseek-chat", {}, _env({"DEEPSEEK_API_KEY": "d"})
    )

    assert target.base_url == "https://api.deepseek.com/v1"
    assert target.model == "openai/deepseek-chat"


@pytest.mark.parametrize(
    ("name", "kwargs", "env", "message"),
    [
        (
            "m",
            {"base_url": _URL, "model_api_format": "openai_responses"},
            {},
            "chat completions",
        ),
        ("m", {}, {}, "base_url"),
        ("m", {"base_url": _URL, "model_api_key_name": "MISSING"}, {}, "MISSING"),
        ("m", {"base_url": _URL, "model_api_key_name": "$(x)"}, {}, "variable name"),
        ("m", {"base_url": "file:///etc"}, {}, "http"),
    ],
)
def test_unusable_connections_fail_clearly(agent_module, name, kwargs, env, message):
    with pytest.raises(agent_module.SuzentConfigurationError, match=message):
        agent_module.resolve_target(name, kwargs, _env(env))


def test_the_run_script_never_contains_the_key(agent_module):
    target = agent_module.Target("openai/m", _URL, "secret-key-123", "K")

    script = agent_module.run_script(target, "/app", "max")

    assert "secret-key-123" not in script
    assert "OPENAI_BASE_URL=http://127.0.0.1:8899/inference/v1" in script
    assert """SUZENT_PROXY_BODY_DEFAULTS='{"reasoning_effort": "max"}'""" in script
    assert "--cwd /app" in script
    assert f"< {agent_module.TASK_FILE} >" in script
    subprocess.run(["bash", "-n", "-c", script], check=True)


def test_install_accepts_branches_and_abbreviated_commits(agent_module):
    script = agent_module.install_script("016059d6b1")

    assert "git fetch -q --depth 1 https://github.com/cyzus/suzent 016059d6b1" in script
    assert "git checkout -q 016059d6b1" in script
    subprocess.run(["bash", "-n", "-c", script], check=True)


def _log(*events):
    return "\n".join(json.dumps({"type": kind, "data": data}) for kind, data in events)


def _response(parts, usage=None, **extra):
    return {
        "kind": "response",
        "parts": parts,
        "usage": usage,
        "model_name": "m",
        **extra,
    }


_CHAT = _log(
    ("chat.created", {"title": "[run] Fix"}),
    (
        "history.append",
        {
            "kind": "request",
            "parts": [{"part_kind": "user-prompt", "content": "Fix it"}],
        },
    ),
    (
        "history.append",
        _response(
            [
                {"part_kind": "thinking", "content": "Look first"},
                {"part_kind": "text", "content": "Checking."},
                {
                    "part_kind": "tool-call",
                    "tool_name": "run_command",
                    "args": '{"content": "ls"}',
                    "tool_call_id": "c1",
                },
                {
                    "part_kind": "tool-call",
                    "tool_name": "read_file",
                    "args": "not json",
                    "tool_call_id": "c2",
                },
            ],
            {"input_tokens": 100, "output_tokens": 10, "cache_read_tokens": 40},
        ),
    ),
    (
        "history.append",
        {
            "kind": "request",
            "parts": [
                {
                    "part_kind": "tool-return",
                    "tool_name": "run_command",
                    "content": "a.txt",
                    "tool_call_id": "c1",
                },
                {
                    "part_kind": "retry-prompt",
                    "tool_name": "read_file",
                    "content": "bad args",
                    "tool_call_id": "c2",
                },
                {
                    "part_kind": "tool-return",
                    "tool_name": "x",
                    "content": "lost",
                    "tool_call_id": "zz",
                },
            ],
        },
    ),
    ("history.append", _response([{"part_kind": "text", "content": "stale"}])),
    (
        "history.splice",
        {
            "start": 3,
            "delete": 1,
            "insert": [
                _response(
                    [{"part_kind": "text", "content": "Done."}],
                    {"input_tokens": 150, "output_tokens": 5, "cache_read_tokens": 100},
                )
            ],
        },
    ),
)


def test_trajectory_links_results_to_their_calls_and_sums_usage(agent_module):
    trace = agent_module.build_trajectory(
        {"chat-1": _CHAT}, "Fix it", "abc", "m", "max", "chat-1"
    )

    steps = trace["steps"]
    assert [s["source"] for s in steps] == ["user", "agent", "system", "agent"]
    assert [s["step_id"] for s in steps] == [1, 2, 3, 4]
    first = steps[1]
    assert first["reasoning_content"] == "Look first"
    assert first["reasoning_effort"] == "max"
    assert [c["tool_call_id"] for c in first["tool_calls"]] == ["c1", "c2"]
    assert first["tool_calls"][1]["arguments"] == {"raw_arguments": "not json"}
    assert [r["source_call_id"] for r in first["observation"]["results"]] == [
        "c1",
        "c2",
    ]
    assert "source_call_id" not in steps[2]["observation"]["results"][0]
    assert steps[3]["message"] == "Done."
    assert trace["final_metrics"] == {
        "total_steps": 4,
        "total_prompt_tokens": 250,
        "total_completion_tokens": 15,
        "total_cached_tokens": 140,
    }
    assert trace["extra"]["export_status"] == "complete"
    assert any("zz" in warning for warning in trace["extra"]["warnings"])


def test_other_chats_become_subagent_trajectories(agent_module):
    trace = agent_module.build_trajectory(
        {"main": _CHAT, "child": _CHAT}, "Fix it", "abc", "m", None, "main"
    )

    assert [t["trajectory_id"] for t in trace["subagent_trajectories"]] == ["child"]


def test_a_missing_log_gives_an_unavailable_export(agent_module):
    trace = agent_module.build_trajectory({}, "Fix it", "abc", "m", None, None)

    assert trace["extra"]["export_status"] == "unavailable"
    assert trace["steps"] == [{"step_id": 1, "source": "user", "message": "Fix it"}]


class _Environment:
    def __init__(self, run_code=0, files=None, hang=False):
        self.run_code, self.files, self.hang = run_code, files or {}, hang
        self.commands, self.envs, self.uploads = [], [], {}

    async def upload_file(self, source, target):
        self.uploads[target] = Path(source).read_text()

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        self.commands.append(command)
        self.envs.append(env)
        if command == "pwd":
            return types.SimpleNamespace(return_code=0, stdout="/app\n", stderr="")
        if "run --json" in command:
            if self.hang:
                await asyncio.sleep(60)
            return types.SimpleNamespace(
                return_code=self.run_code, stdout="", stderr="boom secret-key"
            )
        return types.SimpleNamespace(return_code=0, stdout="", stderr="")

    async def download_file(self, source, target):
        name = source.rsplit("/", 1)[-1]
        if name not in self.files:
            raise FileNotFoundError(source)
        Path(target).write_text(self.files[name])


def _agent(module, tmp_path):
    return module.CustomAgent(
        logs_dir=tmp_path,
        model_name="m",
        base_url=_URL,
        model_api_key_name="K",
        reasoning_effort="max",
        extra_env={"K": "secret-key"},
    )


def _context():
    return types.SimpleNamespace(metadata=None)


def _saved(tmp_path):
    return json.loads((tmp_path / "trajectory.json").read_text())


def test_a_run_passes_the_key_in_the_environment_and_records_usage(
    agent_module, tmp_path
):
    files = {
        "suzent-chats.json": json.dumps({"chat-1": _CHAT}),
        "suzent.json": json.dumps(
            {
                "chat_id": "chat-1",
                "usage": {
                    "input_tokens": 250,
                    "output_tokens": 15,
                    "cache_read_tokens": 140,
                },
            }
        ),
    }
    environment, context = _Environment(files=files), _context()

    asyncio.run(_agent(agent_module, tmp_path).run("Fix it", environment, context))

    run_env = environment.envs[
        environment.commands.index(
            next(c for c in environment.commands if "run --json" in c)
        )
    ]
    assert run_env == {"OPENAI_API_KEY": "secret-key"}
    assert (
        context.n_input_tokens,
        context.n_output_tokens,
        context.n_cache_tokens,
    ) == (250, 15, 140)
    saved = _saved(tmp_path)
    assert saved["extra"]["execution_status"] == "completed"
    assert saved["extra"]["export_status"] == "complete"


def test_the_task_reaches_suzent_on_stdin_and_on_no_command_line(
    agent_module, tmp_path
):
    environment = _Environment(files={"suzent-chats.json": json.dumps({})})
    task = "Kill every vim benchmark, then write :wq"

    asyncio.run(_agent(agent_module, tmp_path).run(task, environment, _context()))

    assert environment.uploads == {agent_module.TASK_FILE: task}
    assert not any("vim benchmark" in command for command in environment.commands)
    run = next(c for c in environment.commands if "run --json" in c)
    assert f"< {agent_module.TASK_FILE} >" in run


def test_a_failed_run_raises_without_the_key_and_keeps_the_history(
    agent_module, tmp_path
):
    environment = _Environment(
        run_code=3, files={"suzent-chats.json": json.dumps({"chat-1": _CHAT})}
    )

    with pytest.raises(Exception) as raised:
        asyncio.run(
            _agent(agent_module, tmp_path).run("Fix it", environment, _context())
        )

    assert "exited 3" in str(raised.value)
    assert "secret-key" not in str(raised.value)
    saved = _saved(tmp_path)
    assert saved["extra"]["export_status"] == "partial"
    assert saved["extra"]["execution_status"] == "failed"


def test_missing_artifacts_mark_the_export_unavailable(agent_module, tmp_path):
    asyncio.run(
        _agent(agent_module, tmp_path).run("Fix it", _Environment(), _context())
    )

    assert _saved(tmp_path)["extra"]["export_status"] == "unavailable"


def test_cancellation_stops_suzent_and_propagates(agent_module, tmp_path):
    environment = _Environment(hang=True)

    async def cancel_soon():
        task = asyncio.create_task(
            _agent(agent_module, tmp_path).run("Fix it", environment, _context())
        )
        await asyncio.sleep(0.05)
        task.cancel()
        await task

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(cancel_soon())

    assert any("pkill" in command for command in environment.commands)
    assert _saved(tmp_path)["extra"]["failure_type"] == "CancelledError"


def _trial(tmp_path, config=None, timeout_sec=600):
    task = tmp_path / "task"
    (task / "environment").mkdir(parents=True)
    (task / "task.toml").write_text(f"[agent]\ntimeout_sec = {timeout_sec}\n")
    trial = tmp_path / "trial"
    (trial / "agent").mkdir(parents=True)
    if config is not None:
        (trial / "config.json").write_text(json.dumps(config))
    return trial / "agent", task


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({}, 600),
        ({"timeout_multiplier": 2.0}, 1200),
        ({"timeout_multiplier": 2.0, "agent_timeout_multiplier": 0.5}, 300),
        ({"agent": {"override_timeout_sec": 300}}, 300),
        ({"agent": {"max_timeout_sec": 400}, "timeout_multiplier": 1.5}, 600),
    ],
)
def test_agent_timeout_is_worked_out_as_harbor_does(
    agent_module, tmp_path, config, expected
):
    logs_dir, task = _trial(tmp_path, config)

    from_environment = agent_module.agent_timeout_sec(logs_dir, task / "environment")
    from_config = agent_module.agent_timeout_sec(
        logs_dir.parent.parent / "other" / "agent", None
    )
    (logs_dir.parent / "config.json").write_text(
        json.dumps({**config, "task": {"path": str(task)}})
    )

    assert from_environment == expected
    assert from_config is None
    assert agent_module.agent_timeout_sec(logs_dir, None) == expected


def _run_command(environment):
    return next(c for c in environment.commands if "run --json" in c)


def test_a_run_is_given_harbors_timeout_less_a_margin(agent_module, tmp_path):
    logs_dir, task = _trial(tmp_path, {"task": {"path": str(tmp_path / "task")}})
    environment = _Environment()
    environment.environment_dir = task / "environment"

    asyncio.run(_agent(agent_module, logs_dir).run("Fix it", environment, _context()))

    budget = int(_run_command(environment).split("--time-budget ")[1].split()[0])
    assert 600 - agent_module.BUDGET_MARGIN_SEC - 2 <= budget
    assert budget <= 600 - agent_module.BUDGET_MARGIN_SEC


def test_a_run_takes_an_explicit_time_budget(agent_module, tmp_path):
    environment = _Environment()
    agent = agent_module.CustomAgent(
        logs_dir=tmp_path,
        model_name="m",
        base_url=_URL,
        model_api_key_name="K",
        extra_env={"K": "secret-key"},
        time_budget_sec="300",
    )

    asyncio.run(agent.run("Fix it", environment, _context()))

    assert "--time-budget 299 " in _run_command(environment) or (
        "--time-budget 300 " in _run_command(environment)
    )


def test_a_run_without_a_known_timeout_has_no_budget(agent_module, tmp_path):
    environment = _Environment()

    asyncio.run(_agent(agent_module, tmp_path).run("Fix it", environment, _context()))

    assert "--time-budget" not in _run_command(environment)


def test_the_run_script_appends_the_evaluation_rules(agent_module):
    target = agent_module.Target("openai/m", _URL, "k", "K")

    script = agent_module.run_script(target, "/app", "max")
    bare = agent_module.run_script(target, "/app", "max", eval_rules=False)

    assert f'--append-instructions "{agent_module.EVAL_RULES}"' in script
    assert "--append-instructions" not in bare
    subprocess.run(["bash", "-n", "-c", script], check=True)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, True), ("false", False), ("0", False), ("true", True)],
)
def test_eval_rules_can_be_turned_off(agent_module, value, expected):
    agent = agent_module.CustomAgent.__new__(agent_module.CustomAgent)
    agent._suzent_kwargs = {} if value is None else {"eval_rules": value}

    assert agent._eval_rules() is expected


def test_the_evaluation_rules_name_no_task():
    from pathlib import Path

    rules = (
        Path(__file__).resolve().parents[2] / "examples/harbor/eval_rules.md"
    ).read_text(encoding="utf-8")

    for task_word in ("chess", "stockfish", "vim", "wq", "normaliz", "mnist", "csv"):
        assert task_word not in rules.lower()
