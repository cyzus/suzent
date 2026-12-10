"""Suzent as a Runta Evaluations custom external agent.

FrontierHarness Arena runs on Runta Evaluations, which takes one pasted Python
file that exports ``CustomAgent``. This is that file, so unlike the Harbor and
Pier agents beside it, it repeats what it needs instead of importing
``suzent_common``.

Each trial installs Suzent from GitHub at ``SUZENT_REF``, starts the usage proxy
from that checkout, and runs the task with ``suzent run``. Runta passes the
model's base URL, the name of the environment variable holding the provider key
(read inside the container, never on the controller), and ``reasoning_effort``
as an agent option. Suzent has no switch that sends an effort level such as
``max`` on an OpenAI-compatible route, so the proxy adds it to every request.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from harbor.agents.installed.base import BaseInstalledAgent, with_prompt_template
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

try:
    from harbor.agents.capabilities import AgentCapabilities
except ImportError:  # Older Harbor declares capabilities with flags instead.
    AgentCapabilities = None
try:
    from harbor.agents.model_connection import ModelConnectionSpec
except ImportError:
    try:
        from harbor.agents.agent_auth_resolution import ModelConnectionSpec
    except ImportError:
        ModelConnectionSpec = None

# A full commit: GitHub refuses an abbreviated one in a single-commit fetch.
SUZENT_REF = "main"
REPO_URL = "https://github.com/cyzus/suzent"
SOURCE_DIR = "$HOME/suzent-src"
SUZENT = f"{SOURCE_DIR}/.venv/bin/suzent"
PYTHON = f"{SOURCE_DIR}/.venv/bin/python"
LOGS_DIR = "/logs/agent"
PROXY_PORT = 8899
CODING_TOOLS = (
    "ReadFileTool,WriteFileTool,EditFileTool,GlobTool,GrepTool,"
    "RunCommandTool,StartCommandTool,CheckCommandTool,StopCommandTool"
)
DEFAULT_KEY_NAME = "RUNTA_MODEL_API_KEY"
_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _model_connection() -> Any:
    """Harbor forwards the provider's connection to the agent unchanged.

    Runta's Harbor spells this ``passthrough=True``; releases without that
    option pass the connection through by default.
    """
    try:
        return ModelConnectionSpec(default_provider="openai", passthrough=True)
    except TypeError:
        return ModelConnectionSpec(default_provider="openai")


def suzent_model(model_name: str) -> str:
    """Suzent's ID for a model reached through an OpenAI-compatible endpoint."""
    model = model_name.strip()
    head, _, rest = model.partition("/")
    if head in ("fireworks_ai", "openai") and rest:
        model = rest
    return f"openai/{model}"


def install_command(ref: str) -> str:
    """Install uv and Suzent at ``ref`` for the current user."""
    target = shlex.quote(ref)
    return (
        "set -euo pipefail; "
        "curl -LsSf https://astral.sh/uv/install.sh | sh; "
        'export PATH="$HOME/.local/bin:$PATH"; '
        f'mkdir -p "{SOURCE_DIR}" && cd "{SOURCE_DIR}" && git init -q && '
        f"((git fetch -q --depth 1 {REPO_URL} {target} && git checkout -q FETCH_HEAD)"
        f" || (git fetch -q {REPO_URL} '+refs/heads/*:refs/remotes/origin/*'"
        f" && git checkout -q {target})) && "
        "uv sync --frozen --no-dev --python 3.12"
    )


def run_command(
    model: str,
    base_url: str,
    key_name: str,
    instruction: str,
    tools: str,
    body_defaults: dict[str, Any],
) -> str:
    """Run one task with Suzent behind the usage proxy, leaving logs in LOGS_DIR."""
    origin = urlsplit(base_url)
    settings = f"MODEL_OPTIONS:\n  - {json.dumps(model)}\nSANDBOX_ENABLED: false\n"
    return (
        # The key arrives in the command's environment from the controller;
        # Runta may instead set it in the container under the name it passed.
        f'export OPENAI_API_KEY="${{OPENAI_API_KEY:-${{{key_name}:-}}}}"; '
        f"export OPENAI_BASE_URL=http://127.0.0.1:{PROXY_PORT}{origin.path}; "
        "export SUZENT_SECRET_BACKEND=encrypted_sqlite; "
        f"export SUZENT_PROXY_BODY_DEFAULTS={shlex.quote(json.dumps(body_defaults))}; "
        f'mkdir -p {LOGS_DIR} "$HOME/.suzent/config" && '
        f'printf %s {shlex.quote(settings)} > "$HOME/.suzent/config/local.yaml"; '
        'export PATH="$HOME/.local/bin:$PATH"; '
        f"{PYTHON} {SOURCE_DIR}/examples/harbor/usage_proxy.py {PROXY_PORT} "
        f"{LOGS_DIR}/suzent-usage.jsonl "
        f"{shlex.quote(f'{origin.scheme}://{origin.netloc}')} "
        f"> {LOGS_DIR}/usage-proxy.log 2>&1 & proxy=$!; "
        f"{SUZENT} run --json --permission-mode full_access "
        f"--model {shlex.quote(model)} --tools {shlex.quote(tools)} "
        "--no-code-mode --keep-background-processes "
        f"-- {shlex.quote(instruction)} "
        f"> {LOGS_DIR}/suzent.json 2> {LOGS_DIR}/suzent.log; "
        "status=$?; kill $proxy 2>/dev/null; "
        f'cp -r "$HOME/.suzent/chats" {LOGS_DIR}/chats 2>/dev/null; '
        "exit $status"
    )


class CustomAgent(BaseInstalledAgent):
    """Installs Suzent in the task container and runs one task with it."""

    if AgentCapabilities is not None:
        capabilities = AgentCapabilities(base_url=True, reasoning_effort=True)
    if ModelConnectionSpec is not None:
        MODEL_CONNECTION = _model_connection()

    def __init__(
        self,
        *args: Any,
        reasoning_effort: str | None = None,
        tools: str | None = None,
        **kwargs: Any,
    ) -> None:
        # Read before the base class sees them; these are names, never secrets.
        self._base_url = kwargs.get("base_url")
        key_name = kwargs.get("model_api_key_name") or DEFAULT_KEY_NAME
        if not _ENV_NAME.fullmatch(key_name):
            raise ValueError("model_api_key_name must be an environment variable name")
        self._key_name = key_name
        self._reasoning_effort = reasoning_effort
        self._tools = tools or CODING_TOOLS
        super().__init__(*args, **kwargs)

    @staticmethod
    def name() -> str:
        return "suzent"

    def _ref(self) -> str:
        # Harbor keeps a `version` agent option here; the pinned ref otherwise.
        return getattr(self, "_version", None) or SUZENT_REF

    def version(self) -> str | None:
        return self._ref()

    def _exec_root(self, environment: BaseEnvironment, command: str, **kw: Any):
        runner = getattr(self, "exec_as_root", None) or self.exec_as_agent
        return runner(environment, command=command, **kw)

    async def install(self, environment: BaseEnvironment) -> None:
        await self._exec_root(
            environment,
            "if command -v apt-get >/dev/null 2>&1; then"
            " apt-get update -qq && apt-get install -y -qq curl git ca-certificates;"
            " elif command -v apk >/dev/null 2>&1; then"
            " apk add --no-cache curl git bash ca-certificates; fi",
        )
        await self.exec_as_agent(environment, command=install_command(self._ref()))

    @with_prompt_template
    async def run(
        self,
        instruction: str,
        environment: BaseEnvironment,
        context: AgentContext,
    ) -> None:
        if not self._base_url:
            raise ValueError("Select a model provider with a base URL for Suzent")
        defaults: dict[str, Any] = {}
        if self._reasoning_effort:
            defaults["reasoning_effort"] = self._reasoning_effort
        key = self._provider_key()
        await self.exec_as_agent(
            environment,
            command=run_command(
                suzent_model(self.model_name or ""),
                self._base_url,
                self._key_name,
                instruction,
                self._tools,
                defaults,
            ),
            env={"OPENAI_API_KEY": key} if key else None,
        )

    def _provider_key(self) -> str | None:
        """The provider key as the controller holds it, if it holds one."""
        get_env = getattr(self, "_get_env", None)
        if get_env is not None:
            return get_env(self._key_name)
        return os.environ.get(self._key_name)

    def populate_context_post_run(self, context: AgentContext) -> None:
        summary_file = Path(self.logs_dir) / "suzent.json"
        try:
            usage = json.loads(summary_file.read_text()).get("usage") or {}
        except (OSError, ValueError):
            self.logger.warning(f"No usable Suzent summary in {self.logs_dir}")
            return
        # Harbor counts cached tokens inside the input total, as Suzent does.
        context.n_input_tokens = usage.get("input_tokens")
        context.n_output_tokens = usage.get("output_tokens")
        context.n_cache_tokens = usage.get("cache_read_tokens")
