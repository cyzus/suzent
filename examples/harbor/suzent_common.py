"""Shared logic for the Harbor and Pier agents that run Suzent in a container.

Standard library only: Harbor and Pier import their agents inside their own
isolated environments, where Suzent's dependencies are not installed.
"""

import functools
import json
import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

REPO_URL = "https://github.com/cyzus/suzent"
SOURCE_DIR = "$HOME/suzent-src"
SUZENT = f"{SOURCE_DIR}/.venv/bin/suzent"
PYTHON = f"{SOURCE_DIR}/.venv/bin/python"
LOGS_DIR = "/logs/agent"
SUMMARY_FILE = "suzent.json"
USAGE_LOG_FILE = "suzent-usage.jsonl"
PROXY_PORT = 8899
_OPENAI_BASE_URL = "https://api.openai.com/v1"

_PATH = 'export PATH="$HOME/.local/bin:$PATH"; '

# Every tool definition is resent on each model call, so a terminal coding
# task runs with file and shell tools only.
CODING_TOOLS = (
    "ReadFileTool,WriteFileTool,EditFileTool,GlobTool,GrepTool,"
    "RunCommandTool,StartCommandTool,CheckCommandTool,StopCommandTool"
)

ROOT_INSTALL_COMMAND = (
    "if command -v apt-get >/dev/null 2>&1; then"
    " apt-get update && apt-get install -y curl git ca-certificates;"
    " elif command -v apk >/dev/null 2>&1; then"
    " apk add --no-cache curl git bash ca-certificates;"
    " elif command -v dnf >/dev/null 2>&1; then dnf install -y curl git;"
    " elif command -v yum >/dev/null 2>&1; then yum install -y curl git;"
    " fi"
)


_PROVIDERS_FILE = Path(__file__).resolve().parents[2] / "config" / "providers.json"


@functools.cache
def _credential_names() -> dict[str, tuple[str, ...]]:
    """Variable names Suzent reads a provider's credentials from, by provider id
    and alias (`zai` and `zhipuai` share one list). Empty outside a checkout."""
    try:
        catalog = json.loads(_PROVIDERS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    providers = catalog.get("providers", catalog)
    entries = providers if isinstance(providers, list) else []
    names: dict[str, tuple[str, ...]] = {}
    for entry in entries:
        keys = tuple(entry.get("env_keys") or ())
        for name in (entry.get("id"), *entry.get("aliases", ())):
            if name and keys:
                names[name] = keys
    return names


def provider_env_names(provider: str) -> tuple[str, ...]:
    """The runner's variables a provider needs, and no others."""
    default = provider.upper().replace("-", "_")
    keys = _credential_names().get(provider) or (f"{default}_API_KEY",)
    return tuple(dict.fromkeys((*keys, f"{default}_BASE_URL")))


@dataclass(frozen=True)
class ModelRoute:
    """How a benchmark's model name reaches a provider through Suzent."""

    model: str
    # Where the provider is served, and the Suzent setting that can point the
    # provider somewhere else. Without the setting the provider is reached
    # directly, so its calls cannot be logged one by one.
    base_url: str | None = None
    base_url_env: str | None = None
    env: dict[str, str] = field(default_factory=dict)
    # The runner's own variables this provider needs. Anything else in the
    # runner's environment belongs to other services and stays out of the
    # task container.
    forwarded_env: tuple[str, ...] = ()

    @property
    def host(self) -> str | None:
        return urlsplit(self.base_url).hostname if self.base_url else None


def resolve_model(model_name: str | None, environ: Mapping[str, str]) -> ModelRoute:
    """Translate a runner's model name into Suzent's `<provider>/<model>` ID."""
    if not model_name:
        raise ValueError("Pass a model with -m, for example moonshot/kimi-k3")
    provider, _, model_id = model_name.partition("/")
    match provider:
        case "fireworks_ai":
            # Runners name models by LiteLLM route. Suzent has no Fireworks
            # provider, so the route runs through its OpenAI-compatible one.
            env = {}
            if key := environ.get("FIREWORKS_API_KEY"):
                env["OPENAI_API_KEY"] = key
            return ModelRoute(
                model=f"openai/{model_id}",
                base_url="https://api.fireworks.ai/inference/v1",
                base_url_env="OPENAI_BASE_URL",
                env=env,
            )
        case "moonshot":
            # Suzent's own default, the mainland platform. Keys are not shared
            # between Moonshot's regions, so the region is the caller's choice.
            return ModelRoute(
                model=model_name,
                base_url=environ.get("MOONSHOT_BASE_URL")
                or "https://api.moonshot.cn/v1",
                base_url_env="MOONSHOT_BASE_URL",
                forwarded_env=("MOONSHOT_API_KEY",),
            )
        case "openai":
            base_url = environ.get("OPENAI_BASE_URL") or _OPENAI_BASE_URL
            # Suzent routes prompt caching per conversation only when it sees
            # OpenAI's own host, so that endpoint is never put behind the proxy.
            first_party = urlsplit(base_url).hostname == "api.openai.com"
            return ModelRoute(
                model=model_name,
                base_url=base_url,
                base_url_env=None if first_party else "OPENAI_BASE_URL",
                forwarded_env=("OPENAI_API_KEY",),
            )
        case _:
            return ModelRoute(
                model=model_name, forwarded_env=provider_env_names(provider)
            )


def checkout_command(ref: str | None, repo_url: str = REPO_URL) -> str:
    """Shell command that fetches ``ref`` into the current git repository.

    A bare fetch takes a branch, a tag or a full commit, so one path pins all
    three. GitHub refuses an abbreviated commit there, so that one falls back
    to fetching every branch and checking the commit out locally.
    """
    target = shlex.quote(ref or "main")
    return (
        f"((git fetch -q --depth 1 {repo_url} {target} && git checkout -q FETCH_HEAD)"
        f" || (git fetch -q {repo_url} '+refs/heads/*:refs/remotes/origin/*'"
        f" && git checkout -q {target}))"
    )


def install_command(ref: str | None) -> str:
    """Shell command that installs Suzent at ``ref`` for the current user."""
    return (
        "set -euo pipefail; "
        "curl -LsSf https://astral.sh/uv/install.sh | sh; "
        f"{_PATH}"
        f'mkdir -p "{SOURCE_DIR}" && cd "{SOURCE_DIR}" && '
        f"git init -q && {checkout_command(ref)} && "
        "uv sync --frozen --no-dev --python 3.12"
    )


def run_env(route: ModelRoute, environ: Mapping[str, str]) -> dict[str, str]:
    """Environment for the run: provider credentials, and the proxy when used."""
    env = {key: environ[key] for key in route.forwarded_env if key in environ}
    env.update(route.env)
    if route.base_url and route.base_url_env:
        path = urlsplit(route.base_url).path
        env[route.base_url_env] = f"http://127.0.0.1:{PROXY_PORT}{path}"
    # A container has no OS keychain for Suzent's default secret store.
    env["SUZENT_SECRET_BACKEND"] = "encrypted_sqlite"
    return env


def run_command(
    route: ModelRoute, instruction: str, tools: str, code_mode: bool
) -> str:
    """Shell command that runs one task and leaves its evidence in LOGS_DIR."""
    # Pinning MODEL_OPTIONS makes the requested model the only one Suzent may
    # use, so a typo fails the run instead of falling back silently.
    settings = (
        f"MODEL_OPTIONS:\n  - {json.dumps(route.model)}\nSANDBOX_ENABLED: false\n"
    )
    proxy_start = proxy_stop = ""
    if route.base_url and route.base_url_env:
        origin = urlsplit(route.base_url)
        proxy_start = (
            f"{PYTHON} {SOURCE_DIR}/examples/harbor/usage_proxy.py {PROXY_PORT} "
            f"{LOGS_DIR}/{USAGE_LOG_FILE} "
            f"{shlex.quote(f'{origin.scheme}://{origin.netloc}')} "
            f"> {LOGS_DIR}/usage-proxy.log 2>&1 & proxy=$!; "
        )
        proxy_stop = "kill $proxy 2>/dev/null; wait $proxy 2>/dev/null; "
    return (
        'mkdir -p "$HOME/.suzent/config" && '
        f"printf %s {shlex.quote(settings)} "
        '> "$HOME/.suzent/config/local.yaml"; '
        f"{_PATH}{proxy_start}"
        f"{SUZENT} run --json --permission-mode full_access "
        f"--model {shlex.quote(route.model)} --tools {shlex.quote(tools)} "
        f"{'--code-mode' if code_mode else '--no-code-mode'} "
        # A task can ask for a server left running for the verifier.
        "--keep-background-processes "
        f"-- {shlex.quote(instruction)} "
        f"> {LOGS_DIR}/{SUMMARY_FILE} 2> {LOGS_DIR}/suzent.log; "
        "status=$?; "
        f"{proxy_stop}"
        f'cp -r "$HOME/.suzent/chats" {LOGS_DIR}/chats 2>/dev/null; '
        "exit $status"
    )


def read_usage(logs_dir: Path) -> dict[str, int] | None:
    """Token totals Suzent printed for the run, or None without a summary."""
    try:
        summary = json.loads((logs_dir / SUMMARY_FILE).read_text())
    except (OSError, json.JSONDecodeError):
        return None
    usage = summary.get("usage")
    return usage if isinstance(usage, dict) else None


def as_bool(value: bool | str) -> bool:
    """Agent kwargs given on a runner's command line arrive as strings."""
    return str(value).lower() in ("true", "1", "yes", "on")
