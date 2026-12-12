# Suzent custom agent for Harbor and Runta Evaluations (FrontierHarness Arena).
# Suzent: https://github.com/cyzus/suzent, Apache License 2.0.
# Harbor interfaces are used under Harbor's license.
"""Run Suzent in a Harbor task environment and export its run as ATIF v1.8.

One self-contained file, as Runta Evaluations expects. Each trial installs Suzent
from GitHub at SUZENT_REF and runs the task with ``suzent run``. Suzent talks to
the model through its OpenAI-compatible provider, pointed at a small logging
proxy from the installed checkout (``examples/harbor/usage_proxy.py``). The
proxy forwards every request unchanged, except that it adds the run's
``reasoning_effort`` when Suzent did not set one: Suzent has no switch that
sends a level such as ``max`` on this route.

Suzent also follows the general evaluation rules in ``eval_rules.md`` next to
this file (``suzent run --append-instructions``): follow written requirements
literally, add nothing they don't call for, check the result against them, and
do the work without looking up or installing a solution. The rules name no
task. The agent keyword ``eval_rules=false`` leaves them out.

Suzent is given Harbor's agent timeout, less a margin for the export, as its
time budget (``suzent run --time-budget``), so it paces itself and stops before
Harbor would kill it. The agent keyword ``time_budget_sec`` sets it directly.

The trajectory is rebuilt from Suzent's own conversation log, which records
every model response with its parts (text, thinking, tool calls) and its token
usage, and every tool result with the ID of the call it answers.

The task text is uploaded to a file and fed to ``suzent run`` on stdin, so it
appears on no command line the model's own ``pkill -f`` could match.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import tempfile
import time
import tomllib
import uuid
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

from harbor.agents.base import BaseAgent
from harbor.agents.capabilities import AgentCapabilities
from harbor.models.model_api_format import ModelApiFormat
from harbor.models.trajectories import Trajectory

try:
    from harbor.agents.agent_auth_resolution import ModelConnectionSpec
except ImportError:
    from harbor.agents.model_connection import ModelConnectionSpec

# A full commit: GitHub refuses an abbreviated one in a single-commit fetch.
SUZENT_REF = "main"
REPO_URL = "https://github.com/cyzus/suzent"
SRC = "$HOME/suzent-src"
LOGS = "/logs/agent"
PROXY_PORT = 8899
TOOLS = (
    "ReadFileTool,WriteFileTool,EditFileTool,GlobTool,GrepTool,"
    "RunCommandTool,StartCommandTool,CheckCommandTool,StopCommandTool"
)
SETUP_TIMEOUT_SEC = 1800
DOWNLOAD_TIMEOUT_SEC = 60
CLEANUP_TIMEOUT_SEC = 30
EVAL_RULES = f"{SRC}/examples/harbor/eval_rules.md"
# The task reaches suzent on stdin from this file, never on a command line:
# a model's own `pkill -f <word from the task>` would otherwise match and kill
# the shell running suzent.
TASK_FILE = "/tmp/suzent-task.md"
# Held back from Harbor's agent timeout for exporting the run after Suzent stops.
BUDGET_MARGIN_SEC = 45
ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
REF_PATTERN = re.compile(r"[0-9A-Za-z][0-9A-Za-z._/-]*")


class Provider(NamedTuple):
    base_url: str
    key_envs: tuple[str, ...]


# OpenAI-compatible endpoints a bare `provider/model` name can resolve to.
PROVIDERS = {
    "openai": Provider("https://api.openai.com/v1", ("OPENAI_API_KEY",)),
    "fireworks_ai": Provider(
        "https://api.fireworks.ai/inference/v1",
        ("FIREWORKS_API_KEY", "FIREWORKS_AI_API_KEY"),
    ),
    "deepseek": Provider("https://api.deepseek.com/v1", ("DEEPSEEK_API_KEY",)),
    "moonshot": Provider("https://api.moonshot.ai/v1", ("MOONSHOT_API_KEY",)),
    "zai": Provider("https://api.z.ai/api/paas/v4", ("ZAI_API_KEY", "ZHIPUAI_API_KEY")),
    "openrouter": Provider("https://openrouter.ai/api/v1", ("OPENROUTER_API_KEY",)),
    "together_ai": Provider("https://api.together.xyz/v1", ("TOGETHER_API_KEY",)),
}
ALIASES = {"fireworks": "fireworks_ai", "together": "together_ai", "zhipuai": "zai"}


class Target(NamedTuple):
    model: str  # Suzent's model ID, always on its OpenAI-compatible provider
    base_url: str
    api_key: str
    key_source: str


class SuzentConfigurationError(ValueError):
    pass


def resolve_target(model_name: str | None, kwargs: dict, get_env) -> Target:
    """Map Harbor's model connection settings onto Suzent's OpenAI provider."""
    name = (model_name or "").strip()
    if not name:
        raise SuzentConfigurationError("Pass a model, for example fireworks_ai/<model>")
    api_format = kwargs.get("model_api_format")
    api_format = getattr(api_format, "value", api_format)
    if api_format not in (None, "", ModelApiFormat.OPENAI_CHAT_COMPLETIONS.value):
        raise SuzentConfigurationError(
            f"Suzent speaks OpenAI chat completions only, not {api_format!r}"
        )
    provider, model = None, name
    head, _, rest = name.partition("/")
    head = ALIASES.get(head.lower(), head.lower())
    if rest and head in PROVIDERS:
        provider, model = head, rest
    base_url = (kwargs.get("base_url") or kwargs.get("api_base") or "").strip()
    if not base_url and provider is None:
        holders = [
            slug
            for slug, spec in PROVIDERS.items()
            if any(get_env(k) for k in spec.key_envs)
        ]
        if len(holders) == 1:
            provider = holders[0]
    if not base_url and provider is not None:
        prefix = re.sub(r"[^A-Z0-9]", "_", provider.upper())
        base_url = (
            get_env(f"{prefix}_BASE_URL") or PROVIDERS[provider].base_url
        ).strip()
    if not base_url:
        raise SuzentConfigurationError(
            f"Set base_url for {name!r}; its provider is unknown"
        )
    if urlsplit(base_url).scheme not in ("http", "https"):
        raise SuzentConfigurationError("base_url must be an http(s) URL")
    key_name = (kwargs.get("model_api_key_name") or "").strip()
    if key_name:
        if not ENV_NAME.fullmatch(key_name):
            raise SuzentConfigurationError("model_api_key_name must be a variable name")
        names = [key_name]
    else:
        names = [*(PROVIDERS[provider].key_envs if provider else ()), "OPENAI_API_KEY"]
    for env_name in names:
        value = get_env(env_name)
        if value:
            return Target(f"openai/{model}", base_url, value, env_name)
    raise SuzentConfigurationError(
        f"No API key for {name!r}; looked for {', '.join(names)}"
    )


def install_script(ref: str) -> str:
    target = shlex.quote(ref)
    return f"""set -eu
if command -v apt-get >/dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq && apt-get install -y -qq curl git ca-certificates >/dev/null
elif command -v apk >/dev/null 2>&1; then apk add --no-cache curl git bash ca-certificates
fi
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
mkdir -p "{SRC}" && cd "{SRC}" && git init -q
git fetch -q --depth 1 {REPO_URL} {target} && git checkout -q FETCH_HEAD || {{
  git fetch -q {REPO_URL} '+refs/heads/*:refs/remotes/origin/*' && git checkout -q {target}; }}
uv sync --frozen --no-dev --python 3.12
"""


# Collects every conversation log into one file the controller can download.
_BUNDLE = (
    "import json,pathlib,sys;d=pathlib.Path.home()/'.suzent'/'chats';"
    "o={p.stem:p.read_text(errors='replace') for p in sorted(d.glob('*.jsonl'))} if d.is_dir() else {};"
    "pathlib.Path(sys.argv[1]).write_text(json.dumps(o))"
)


def _positive(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _task_timeout(task_toml: Path) -> float | None:
    try:
        task = tomllib.loads(task_toml.read_text())
    except (OSError, ValueError):
        return None
    return _positive((task.get("agent") or {}).get("timeout_sec"))


def agent_timeout_sec(logs_dir: Path | None, environment_dir: Any) -> float | None:
    """The agent timeout Harbor enforces on this trial, worked out as Harbor does."""
    config: Any = {}
    if logs_dir is not None:
        try:
            config = json.loads((Path(logs_dir).parent / "config.json").read_text())
        except (OSError, ValueError):
            config = {}
    if not isinstance(config, dict):
        config = {}
    agent = config.get("agent") or {}
    base = _positive(agent.get("override_timeout_sec"))
    if base is None:
        tomls = []
        if environment_dir:
            tomls.append(Path(environment_dir).parent / "task.toml")
        if task_path := (config.get("task") or {}).get("path"):
            tomls.append(Path(task_path) / "task.toml")
        base = next(
            (sec for toml in tomls if (sec := _task_timeout(toml)) is not None), None
        )
    if base is None:
        return None
    multiplier = config.get("agent_timeout_multiplier")
    if multiplier is None:
        multiplier = config.get("timeout_multiplier")
    max_sec = _positive(agent.get("max_timeout_sec")) or float("inf")
    return min(base, max_sec) * (_positive(multiplier) or 1.0)


def run_script(
    target: Target,
    cwd: str,
    effort: str | None,
    time_budget: int | None = None,
    eval_rules: bool = True,
) -> str:
    """The task command; the key arrives only in the command's environment."""
    url = urlsplit(target.base_url)
    origin = f"{url.scheme}://{url.netloc}"
    defaults = json.dumps({"reasoning_effort": effort} if effort else {})
    settings = (
        f"MODEL_OPTIONS:\n  - {json.dumps(target.model)}\nSANDBOX_ENABLED: false\n"
    )
    py, suzent = f"{SRC}/.venv/bin/python", f"{SRC}/.venv/bin/suzent"
    budget = f" --time-budget {time_budget}" if time_budget else ""
    rules = f' --append-instructions "{EVAL_RULES}"' if eval_rules else ""
    return f"""set -u
export PATH="$HOME/.local/bin:$PATH" SUZENT_SECRET_BACKEND=encrypted_sqlite
export OPENAI_BASE_URL={shlex.quote(f"http://127.0.0.1:{PROXY_PORT}{url.path.rstrip('/')}")}
export SUZENT_PROXY_BODY_DEFAULTS={shlex.quote(defaults)}
mkdir -p {LOGS} "$HOME/.suzent/config"
printf %s {shlex.quote(settings)} > "$HOME/.suzent/config/local.yaml"
"{py}" "{SRC}/examples/harbor/usage_proxy.py" {PROXY_PORT} {LOGS}/suzent-usage.jsonl \
  {shlex.quote(origin)} > {LOGS}/usage-proxy.log 2>&1 &
proxy=$!
"{suzent}" run --json --permission-mode full_access --cwd {shlex.quote(cwd)} \
  --model {shlex.quote(target.model)} --tools {TOOLS} --no-code-mode \
  --keep-background-processes{budget}{rules} \
  < {TASK_FILE} > {LOGS}/suzent.json 2> {LOGS}/suzent.log
status=$?
kill "$proxy" 2>/dev/null
"{py}" -c {shlex.quote(_BUNDLE)} {LOGS}/suzent-chats.json || true
exit "$status"
"""


def replay_history(log_text: str) -> tuple[list[dict], dict]:
    """Rebuild the final message history from a conversation log's operations."""
    history: list[dict] = []
    created: dict = {}
    for line in log_text.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        kind, data = event.get("type"), event.get("data") or {}
        if kind == "chat.created":
            created = data
        elif kind == "history.append":
            history.append(data)
        elif kind == "history.splice":
            start = data["start"]
            history[start : start + data["delete"]] = data.get("insert") or []
        elif kind in ("history.set", "history.replace"):
            history = list(data.get("messages") or [])
    return history, created


def _text(value: Any) -> str:
    return (
        value
        if isinstance(value, str)
        else json.dumps(value, ensure_ascii=False, default=str)
    )


def _arguments(raw: Any) -> tuple[dict, bool]:
    if isinstance(raw, dict):
        return raw, True
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, ValueError):
        parsed = None
    if isinstance(parsed, dict):
        return parsed, True
    return {"raw_arguments": _text(raw)}, False


def history_to_steps(
    history: list[dict], effort: str | None
) -> tuple[list[dict], list[str]]:
    """One step per user prompt and per model response, results on their calls."""
    steps: list[dict] = []
    calls: dict[str, dict] = {}
    warnings: list[str] = []
    for message in history:
        parts = message.get("parts") or []
        if message.get("kind") == "response":
            texts = [
                p.get("content") or "" for p in parts if p.get("part_kind") == "text"
            ]
            thoughts = [
                p.get("content") or ""
                for p in parts
                if p.get("part_kind") == "thinking"
            ]
            step: dict[str, Any] = {"source": "agent", "message": "".join(texts)}
            if any(thoughts):
                step["reasoning_content"] = "\n".join(t for t in thoughts if t)
            if message.get("model_name"):
                step["model_name"] = message["model_name"]
            if effort:
                step["reasoning_effort"] = effort
            if message.get("timestamp"):
                step["timestamp"] = message["timestamp"]
            tool_calls = []
            for part in parts:
                if part.get("part_kind") != "tool-call":
                    continue
                call_id = part.get("tool_call_id") or f"call-{uuid.uuid4().hex[:12]}"
                arguments, parsed = _arguments(part.get("args"))
                call = {
                    "tool_call_id": call_id,
                    "function_name": part.get("tool_name") or "unknown",
                    "arguments": arguments,
                }
                if not parsed:
                    call["extra"] = {"arguments_unparsed": True}
                if call_id in calls:
                    warnings.append(f"Repeated tool call ID {call_id}")
                tool_calls.append(call)
                calls[call_id] = step
            if tool_calls:
                step["tool_calls"] = tool_calls
            usage = message.get("usage") or {}
            if usage:
                step["metrics"] = {
                    "prompt_tokens": usage.get("input_tokens"),
                    "completion_tokens": usage.get("output_tokens"),
                    "cached_tokens": usage.get("cache_read_tokens"),
                    "extra": {"reasoning_tokens": usage.get("output_reasoning_tokens")},
                }
            extra = {
                k: message[k]
                for k in ("finish_reason", "provider_response_id", "state")
                if message.get(k)
            }
            if extra:
                step["extra"] = extra
            steps.append(step)
            continue
        for part in parts:
            kind = part.get("part_kind")
            if kind == "user-prompt":
                content = part.get("content")
                steps.append(
                    {
                        "source": "user",
                        "message": _text(content),
                        **(
                            {"timestamp": part["timestamp"]}
                            if part.get("timestamp")
                            else {}
                        ),
                    }
                )
            elif kind in ("tool-return", "retry-prompt"):
                call_id = part.get("tool_call_id")
                result = {
                    "content": _text(part.get("content")),
                    "extra": {"part_kind": kind, "tool_name": part.get("tool_name")},
                }
                if part.get("outcome"):
                    result["extra"]["outcome"] = part["outcome"]
                owner = calls.get(call_id)
                if owner is None:
                    warnings.append(f"Tool result without a recorded call: {call_id}")
                    owner = {
                        "source": "system",
                        "message": f"Result for an unrecorded call {call_id}",
                    }
                    steps.append(owner)
                else:
                    result["source_call_id"] = call_id
                owner.setdefault("observation", {"results": []})["results"].append(
                    result
                )
    return steps, warnings


def build_trajectory(
    chats: dict[str, str],
    instruction: str,
    version: str,
    model: str | None,
    effort: str | None,
    chat_id: str | None,
) -> dict:
    """The main chat as the trajectory, any other chats as subagents."""
    main_id = chat_id if chat_id in chats else next(iter(chats), None)
    trajectories, warnings = [], []
    for current, text in chats.items():
        history, created = replay_history(text)
        steps, notes = history_to_steps(history, effort)
        warnings += [f"{current}: {note}" for note in notes]
        if current == main_id and not any(
            s["source"] == "user" and s["message"] == instruction for s in steps
        ):
            steps.insert(0, {"source": "user", "message": instruction})
        for number, step in enumerate(steps, 1):
            step["step_id"] = number
        metrics = [s["metrics"] for s in steps if s.get("metrics")]
        final = {"total_steps": len(steps)}
        for target, source in (
            ("total_prompt_tokens", "prompt_tokens"),
            ("total_completion_tokens", "completion_tokens"),
            ("total_cached_tokens", "cached_tokens"),
        ):
            values = [m[source] for m in metrics if m.get(source) is not None]
            if values:
                final[target] = sum(values)
        trajectories.append(
            {
                "schema_version": "ATIF-v1.8",
                "session_id": current,
                "trajectory_id": current,
                "agent": {
                    "name": "suzent",
                    "version": version,
                    "model_name": model,
                    "extra": {"title": created.get("title")},
                },
                "steps": steps
                or [
                    {
                        "step_id": 1,
                        "source": "system",
                        "message": "Suzent recorded no messages.",
                    }
                ],
                "final_metrics": final,
            }
        )
    main = next((t for t in trajectories if t["session_id"] == main_id), None)
    if main is None:
        main = new_trajectory(str(uuid.uuid4()), version, model, instruction)
        main["extra"]["export_status"] = "unavailable"
        main["extra"]["reason"] = "Suzent left no conversation log"
        return main
    children = [t for t in trajectories if t is not main]
    if children:
        main["subagent_trajectories"] = children
    main["notes"] = (
        "Per-step metrics come from each recorded model response; tokens of model calls Suzent made outside this history (such as summaries) are not included."
    )
    main["extra"] = {"export_status": "complete", "warnings": warnings}
    return main


def new_trajectory(
    session_id: str, version: str, model: str | None, instruction: str
) -> dict:
    return {
        "schema_version": "ATIF-v1.8",
        "session_id": session_id,
        "trajectory_id": session_id,
        "agent": {"name": "suzent", "version": version, "model_name": model},
        "steps": [{"step_id": 1, "source": "user", "message": instruction}],
        "extra": {"export_status": "pending"},
    }


def save_trajectory(logs_dir: Path, trace: dict) -> None:
    document = Trajectory.model_validate(trace).to_json_dict()
    try:
        from harbor.utils.trajectory_validator import TrajectoryValidator

        validator = TrajectoryValidator()
        if not validator.validate(document):
            raise ValueError("; ".join(validator.get_errors())[:2000])
    except ImportError:
        pass
    logs_dir.mkdir(parents=True, exist_ok=True)
    path = logs_dir / "trajectory.json"
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def _tail(text: Any, secret: str | None = None) -> str:
    value = str(text or "").strip()[-2000:]
    if secret:
        value = value.replace(secret, "***")
    return value or "no output"


def _failure(message: str) -> Exception:
    try:
        from harbor.agents.installed.base import NonZeroAgentExitCodeError

        return NonZeroAgentExitCodeError(message)
    except (ImportError, TypeError):
        return RuntimeError(message)


async def _exec(environment, command: str, **options):
    try:
        return await environment.exec(command, **options)
    except TypeError:
        if "user" not in options:
            raise
        options.pop("user")
        return await environment.exec(command, **options)


class CustomAgent(BaseAgent):
    capabilities = AgentCapabilities(base_url=True, reasoning_effort=True, atif=True)
    MODEL_CONNECTION = ModelConnectionSpec(
        supported_api_formats=[ModelApiFormat.OPENAI_CHAT_COMPLETIONS],
        base_url_destination_names={"default": None},
    )

    def __init__(self, *args, **kwargs):
        self._suzent_kwargs = kwargs.copy()
        super().__init__(*args, **kwargs)

    @staticmethod
    def name() -> str:
        return "suzent"

    def version(self) -> str:
        ref = (
            self._suzent_kwargs.get("version") or self._env("SUZENT_REF") or SUZENT_REF
        ).strip()
        if not REF_PATTERN.fullmatch(ref):
            raise SuzentConfigurationError(
                "The Suzent version must be a branch, tag or commit"
            )
        return ref

    def _env(self, name: str) -> str | None:
        for source in (getattr(self, "_extra_env", None) or {}, os.environ):
            if name in source:
                return source[name]
        return None

    def _effort(self) -> str | None:
        effort = self._suzent_kwargs.get("reasoning_effort")
        options = getattr(self, "options", None)
        effort = effort or getattr(options, "reasoning_effort", None)
        return str(getattr(effort, "value", effort)) if effort else None

    async def setup(self, environment) -> None:
        result = await _exec(
            environment,
            install_script(self.version()),
            user="root",
            timeout_sec=SETUP_TIMEOUT_SEC,
        )
        if result.return_code != 0:
            raise RuntimeError(
                "Suzent installation failed: " + _tail(result.stderr or result.stdout)
            )

    def _eval_rules(self) -> bool:
        value = self._suzent_kwargs.get("eval_rules", True)
        return str(value).strip().lower() not in {"0", "false", "no", "off"}

    @staticmethod
    async def _upload_task(environment, instruction: str) -> None:
        with tempfile.TemporaryDirectory(prefix="suzent-task-") as directory:
            local = Path(directory) / "task.md"
            local.write_text(instruction, encoding="utf-8")
            await environment.upload_file(local, TASK_FILE)

    def _time_budget(self, environment, entered: float) -> int | None:
        """Seconds Suzent may take, ending before Harbor's own timeout does."""
        timeout = _positive(self._suzent_kwargs.get("time_budget_sec"))
        if timeout is None:
            timeout = agent_timeout_sec(
                self.logs_dir, getattr(environment, "environment_dir", None)
            )
            if timeout is None:
                return None
            timeout -= BUDGET_MARGIN_SEC
        budget = timeout - (time.monotonic() - entered)
        return max(1, int(budget))

    async def run(self, instruction: str, environment, context) -> None:
        entered = time.monotonic()
        model = getattr(self, "model_name", None)
        trace = new_trajectory(str(uuid.uuid4()), self.version(), model, instruction)
        save_trajectory(self.logs_dir, trace)
        target = resolve_target(model, self._suzent_kwargs, self._env)
        located = await environment.exec("pwd")
        cwd = (str(located.stdout or "").strip().splitlines() or [""])[-1].strip()
        if located.return_code != 0 or not cwd.startswith("/"):
            raise RuntimeError("Cannot find the task working directory")
        started, failure = False, None
        try:
            started = True
            budget = self._time_budget(environment, entered)
            await self._upload_task(environment, instruction)
            result = await environment.exec(
                run_script(
                    target,
                    cwd,
                    self._effort(),
                    budget,
                    self._eval_rules(),
                ),
                cwd=cwd,
                env={"OPENAI_API_KEY": target.api_key},
            )
            if result.return_code != 0:
                raise _failure(
                    f"suzent run exited {result.return_code}: "
                    + _tail(result.stderr or result.stdout, target.api_key)
                )
        except asyncio.CancelledError as error:
            failure = error
            await self._stop(environment)
            raise
        except BaseException as error:
            failure = error
            raise
        finally:
            if started:
                await self._export(environment, context, instruction, model, failure)

    async def _stop(self, environment) -> None:
        """Stop Suzent after a cancellation, without waiting long."""
        try:
            await asyncio.wait_for(
                environment.exec(
                    "pkill -f '.venv/bin/suzent' || true; pkill -f usage_proxy.py || true"
                ),
                CLEANUP_TIMEOUT_SEC,
            )
        except BaseException as error:  # Cleanup must not mask the cancellation.
            self.logger.warning(
                "Suzent cleanup after cancellation failed: %s", type(error).__name__
            )

    async def _export(
        self, environment, context, instruction: str, model: str | None, failure
    ) -> None:
        status = "failed" if failure else "completed"
        try:
            async with asyncio.timeout(DOWNLOAD_TIMEOUT_SEC):
                chats, summary = await self._download(environment)
            self._record(context, summary)
            trace = build_trajectory(
                chats,
                instruction,
                self.version(),
                model,
                self._effort(),
                summary.get("chat_id"),
            )
            if (
                failure is not None
                and trace["extra"].get("export_status") == "complete"
            ):
                trace["extra"]["export_status"] = "partial"
        except BaseException as error:
            if isinstance(error, asyncio.CancelledError) and failure is None:
                raise
            self.logger.error("Suzent ATIF export failed: %s", type(error).__name__)
            trace = new_trajectory(
                str(uuid.uuid4()), self.version(), model, instruction
            )
            trace["extra"].update(
                export_status="unavailable", export_error_type=type(error).__name__
            )
        trace["extra"]["execution_status"] = status
        if failure is not None:
            trace["extra"]["failure_type"] = type(failure).__name__
        save_trajectory(self.logs_dir, trace)

    async def _download(self, environment) -> tuple[dict[str, str], dict]:
        chats, summary = {}, {}
        with tempfile.TemporaryDirectory(prefix="suzent-atif-") as directory:
            for name in ("suzent-chats.json", "suzent.json"):
                local = Path(directory) / name
                try:
                    await environment.download_file(f"{LOGS}/{name}", local)
                    text = local.read_text(errors="replace")
                except (OSError, FileNotFoundError, RuntimeError) as error:
                    self.logger.warning(
                        "Cannot download %s: %s", name, type(error).__name__
                    )
                    continue
                try:
                    parsed = json.loads(text) if text.strip() else {}
                except ValueError:
                    continue
                if name == "suzent-chats.json" and isinstance(parsed, dict):
                    chats = parsed
                elif isinstance(parsed, dict):
                    summary = parsed
        return chats, summary

    @staticmethod
    def _record(context, summary: dict) -> None:
        usage = summary.get("usage") if isinstance(summary.get("usage"), dict) else None
        if usage:
            # Suzent's input total already includes cached tokens, as Harbor's does.
            context.n_input_tokens = usage.get("input_tokens")
            context.n_cache_tokens = usage.get("cache_read_tokens")
            context.n_output_tokens = usage.get("output_tokens")
        metadata = dict(getattr(context, "metadata", None) or {})
        metadata["suzent"] = {
            key: summary.get(key)
            for key in (
                "chat_id",
                "is_error",
                "error",
                "denied_tools",
                "usage",
                "stop_reason",
            )
        }
        context.metadata = metadata
