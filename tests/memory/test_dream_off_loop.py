"""The dream's vault scans must not hold the event loop.

A vault in a cloud-synced folder (OneDrive, iCloud) can hold online-only pages, and
reading one blocks until it downloads. Read on the event loop, that froze every HTTP
route for minutes. Each test makes page reads slow and checks that a concurrent
coroutine keeps running while the scan does.
"""

import asyncio
import time
from pathlib import Path

import pytest

from suzent.core.dream_runner import DreamRunner
from suzent.memory import memory_context, memory_map
from suzent.memory.markdown_store import MarkdownMemoryStore

SLOW_READ_S = 0.3
MAX_STALL_S = 0.2


class _Mgr:
    def __init__(self, store):
        self.markdown_store = store


@pytest.fixture
def store(tmp_path):
    return MarkdownMemoryStore(
        base_dir=tmp_path, notebook_dir=str(tmp_path / "notebook")
    )


@pytest.fixture
def slow_vault(store, monkeypatch):
    """Two personal pages whose reads block like an online-only file does."""
    for name in ("alpha", "beta"):
        path = store.notebook_dir / "people" / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"---\ntype: personal\nstale_after: 2000-01-01\n---\n# {name}\n",
            encoding="utf-8",
        )

    real_read_text = Path.read_text
    vault = store.notebook_dir

    def _slow_read_text(self, *args, **kwargs):
        if self.suffix == ".md" and self.is_relative_to(vault / "people"):
            time.sleep(SLOW_READ_S)
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", _slow_read_text)
    return store


async def _longest_stall(work):
    """Run *work* beside a 10 ms heartbeat; return its result and the longest gap."""
    gaps: list[float] = []
    done = asyncio.Event()

    async def _heartbeat() -> None:
        last = time.monotonic()
        while not done.is_set():
            await asyncio.sleep(0.01)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    beat = asyncio.create_task(_heartbeat())
    await asyncio.sleep(0)
    try:
        result = await work
    finally:
        done.set()
        await beat
    return result, max(gaps, default=0.0)


@pytest.mark.asyncio
async def test_the_revisit_scan_runs_off_the_loop(slow_vault, monkeypatch):
    runner = DreamRunner()
    seen: dict[str, str] = {}

    async def _fake_agent(chat_id, system_prompt, message, git_env=None):
        seen["message"] = message
        return "ok"

    async def _no_findings(_mgr):
        return memory_context.format_lines_block([])

    runner._run_forked_agent = _fake_agent
    runner._lint_findings_block = _no_findings
    monkeypatch.setattr(DreamRunner, "_git_shell_env", staticmethod(lambda: None))

    summary, stall = await _longest_stall(
        runner._run_agent(_Mgr(slow_vault), "0000-00-00", "2026-12-08", [])
    )

    assert summary == "ok"
    # The slow pages were really read, and made it into the brief.
    assert "people/alpha.md" in seen["message"]
    assert "people/beta.md" in seen["message"]
    assert stall < MAX_STALL_S


@pytest.mark.asyncio
async def test_the_lint_scan_runs_off_the_loop(slow_vault):
    findings, stall = await _longest_stall(
        memory_map.lint_store(slow_vault, max_lines=200)
    )

    assert isinstance(findings, list)
    assert stall < MAX_STALL_S


@pytest.mark.asyncio
async def test_the_page_snapshot_runs_off_the_loop(store, monkeypatch):
    """The proof-of-work snapshot stats every page; a stalled stat must not freeze."""
    runner = DreamRunner()

    def _slow_state(_mgr):
        time.sleep(SLOW_READ_S)
        return {}

    async def _fake_lint_agent(_mgr):
        return "ok"

    async def _no_chat(*_a, **_kw):
        return None

    runner._content_pages_state = _slow_state
    runner._run_lint_agent = _fake_lint_agent
    runner._reset_dream_chat = _no_chat
    runner._schedule_reindex = lambda _mgr: None

    result, stall = await _longest_stall(runner._run_lint_once(_Mgr(store)))

    assert result["ok"] is True
    assert stall < MAX_STALL_S
