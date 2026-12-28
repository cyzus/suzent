import asyncio
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from suzent.tools.ask_question_tool import (
    AskQuestionTool,
    QuestionItem,
    _build_component,
)
from suzent.tools.filesystem.glob_tool import GlobTool
from suzent.tools.filesystem.grep_tool import GrepTool
from suzent.tools.recall.memory_tools import MemorySearchTool
from suzent.tools.render_ui_tool import RenderUITool
from suzent.tools.webpage_tool import WebpageTool
from suzent.tools.websearch_tool import WebSearchTool


class _DummyResolver:
    def __init__(self, sandbox_enabled=False):
        self.sandbox_enabled = sandbox_enabled
        self.find_files_calls = []

    def find_files(self, pattern, path):
        self.find_files_calls.append((pattern, path))
        return []


class _DummyMemoryManager:
    async def search_memories(self, query, limit, chat_id, user_id, kinds=None):
        return [
            {
                "content": "remember the test",
                "created_at": None,
                "metadata": {"tags": ["test"]},
                "similarity": 0.91,
                "importance": 0.7,
            }
        ]

    async def get_core_memory(self, chat_id, user_id):
        return {"persona": "old", "user": "", "facts": "", "context": ""}


class _DummyGrepResolver:
    def __init__(self, files, sandbox_enabled=False):
        self._files = files
        self.sandbox_enabled = sandbox_enabled

    def find_files(self, pattern, path):
        return self._files


class _DummyRipgrepResolver(_DummyGrepResolver):
    def resolve(self, path):
        return self._files[0][0].parent if self._files else path

    def to_virtual_path(self, path):
        return f"/workspace/{path.name}"


class _DummyVirtualRootResolver(_DummyRipgrepResolver):
    def __init__(self, roots):
        super().__init__([], sandbox_enabled=True)
        self._roots = roots

    def get_virtual_roots(self):
        return self._roots

    def to_virtual_path(self, path):
        for virtual_root, host_root in self._roots:
            try:
                relative = path.relative_to(host_root)
            except ValueError:
                continue
            return str((Path(virtual_root) / relative).as_posix())
        return None


@pytest.mark.asyncio
async def test_glob_tool_returns_structured_result(tmp_path):
    tool = GlobTool()
    tool._resolver = _DummyResolver()
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            sandbox_enabled=False,
            custom_volumes=[],
            workspace_root=str(tmp_path),
            path_resolver=None,
        )
    )

    result = tool.forward(ctx, pattern="*.py", path=str(tmp_path))

    assert result.success
    assert result.metadata["match_count"] == 0


@pytest.mark.asyncio
async def test_glob_tool_no_match_includes_recursive_hint(tmp_path):
    tool = GlobTool()
    tool._resolver = _DummyResolver()
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            sandbox_enabled=False,
            custom_volumes=[],
            workspace_root=str(tmp_path),
            path_resolver=None,
        )
    )

    result = tool.forward(ctx, pattern="*edit*.py", path=str(tmp_path))

    assert result.success
    assert "non-recursive" in result.message
    assert "**/*edit*.py" in result.message


@pytest.mark.asyncio
async def test_grep_tool_skips_large_files(tmp_path):
    large_file = tmp_path / "huge.py"
    large_file.write_bytes(b"a" * (2 * 1024 * 1024 + 10))

    tool = GrepTool()
    tool._resolver = _DummyGrepResolver([(large_file, str(large_file))])
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            sandbox_enabled=False,
            custom_volumes=[],
            workspace_root=str(tmp_path),
            path_resolver=tool._resolver,
        )
    )

    result = tool.forward(ctx, pattern="def edit_file", path=str(tmp_path))

    assert result.success
    assert result.metadata["scanned_files"] == 0
    assert result.metadata["skipped_large_files"] == 1


@pytest.mark.asyncio
async def test_grep_tool_reports_capped_scan(tmp_path):
    files = []
    for i in range(5001):
        p = tmp_path / f"f_{i}.py"
        p.write_text("print('x')\n", encoding="utf-8")
        files.append((p, str(p)))

    tool = GrepTool()
    tool._resolver = _DummyGrepResolver(files)
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            sandbox_enabled=False,
            custom_volumes=[],
            workspace_root=str(tmp_path),
            path_resolver=tool._resolver,
        )
    )

    result = tool.forward(ctx, pattern="def edit_file", path=str(tmp_path))

    assert result.success
    assert result.metadata["capped"] is True
    assert "scan capped" in result.message


def test_grep_tool_uses_ripgrep_json_output(tmp_path, monkeypatch):
    source = tmp_path / "example.py"
    source.write_text("needle\n", encoding="utf-8")
    tool = GrepTool()
    tool._resolver = _DummyRipgrepResolver([(source, str(source))])
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            sandbox_enabled=False,
            custom_volumes=[],
            workspace_root=str(tmp_path),
            path_resolver=tool._resolver,
        )
    )
    events = [
        {
            "type": "match",
            "data": {
                "path": {"text": str(source)},
                "lines": {"text": "needle\n"},
                "line_number": 1,
            },
        },
        {"type": "summary", "data": {"stats": {"searches": 1}}},
    ]

    monkeypatch.setattr(tool, "_ripgrep_checked", True)
    monkeypatch.setattr(tool, "_ripgrep_path", "rg")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 0, "\n".join(json.dumps(event) for event in events), ""
        ),
    )

    result = tool.forward(ctx, pattern="needle", path=str(tmp_path))

    assert result.success
    assert result.metadata["engine"] == "ripgrep"
    assert result.metadata["match_count"] == 1
    assert result.metadata["scanned_files"] == 1
    assert str(source) in result.message


def test_grep_tool_preserves_ripgrep_search_semantics(tmp_path, monkeypatch):
    source = tmp_path / "example.py"
    source.write_text("needle\n", encoding="utf-8")
    tool = GrepTool()
    tool._resolver = _DummyRipgrepResolver([(source, str(source))])
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            sandbox_enabled=False,
            custom_volumes=[],
            workspace_root=str(tmp_path),
            path_resolver=tool._resolver,
        )
    )
    captured_args = []

    def fake_run(args, **kwargs):
        captured_args.extend(args)
        return subprocess.CompletedProcess(args, 1, "", "")

    monkeypatch.setattr(tool, "_ripgrep_checked", True)
    monkeypatch.setattr(tool, "_ripgrep_path", "rg")
    monkeypatch.setattr(subprocess, "run", fake_run)

    result = tool.forward(ctx, pattern="needle", path=str(tmp_path))

    assert result.success
    assert result.metadata["engine"] == "ripgrep"
    assert "--hidden" in captured_args
    assert "--no-ignore" not in captured_args
    assert "!**/node_modules/**" in captured_args


def test_grep_tool_ripgrep_respects_gitignore_and_explicit_targets(
    tmp_path, monkeypatch
):
    import pygit2
    import shutil
    from suzent.tools.filesystem.path_resolver import PathResolver

    repo = tmp_path / "repo"
    repo.mkdir()
    pygit2.init_repository(str(repo))
    (repo / ".gitignore").write_text(
        "/.uv-cache-service/\n*.log\n",
        encoding="utf-8",
    )
    (repo / "src").mkdir()
    src_file = repo / "src" / "app.py"
    src_file.write_text("needle\n", encoding="utf-8")
    (repo / ".github").mkdir()
    hidden_file = repo / ".github" / "ci.yml"
    hidden_file.write_text("needle\n", encoding="utf-8")
    (repo / ".uv-cache-service").mkdir()
    cache_file = repo / ".uv-cache-service" / "cached.py"
    cache_file.write_text("needle\n", encoding="utf-8")
    log_file = repo / "debug.log"
    log_file.write_text("needle\n", encoding="utf-8")
    (repo / "node_modules" / "pkg").mkdir(parents=True)
    nm_file = repo / "node_modules" / "pkg" / "index.js"
    nm_file.write_text("needle\n", encoding="utf-8")

    resolver = PathResolver(
        chat_id="chat-1",
        sandbox_enabled=False,
        sandbox_data_path=str(tmp_path / "sandbox"),
        workspace_root=str(repo),
        cwd=str(repo),
    )
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            sandbox_enabled=False,
            custom_volumes=[],
            workspace_root=str(repo),
            cwd=str(repo),
            path_resolver=resolver,
        )
    )

    # First verify argument construction regardless of host rg availability.
    captured_calls = []
    real_run = subprocess.run

    def capture_run(args, **kwargs):
        captured_calls.append(list(args))
        return subprocess.CompletedProcess(args, 1, "", "")

    tool = GrepTool()
    monkeypatch.setattr(tool, "_ripgrep_checked", True)
    monkeypatch.setattr(tool, "_ripgrep_path", "rg")
    monkeypatch.setattr(subprocess, "run", capture_run)

    tool.forward(ctx, pattern="needle")
    assert "--no-ignore" not in captured_calls[-1]
    assert "--hidden" in captured_calls[-1]
    assert "!**/node_modules/**" in captured_calls[-1]

    tool.forward(ctx, pattern="needle", path=".uv-cache-service")
    assert "--no-ignore" in captured_calls[-1]

    tool.forward(ctx, pattern="needle", path="node_modules")
    assert "!**/node_modules/**" not in captured_calls[-1]

    # Exercise real ripgrep when present on the host.
    rg_bin = shutil.which("rg")
    if rg_bin:
        monkeypatch.setattr(subprocess, "run", real_run)
        monkeypatch.setattr(tool, "_ripgrep_path", rg_bin)

        root_res = tool.forward(ctx, pattern="needle")
        assert root_res.success
        assert root_res.metadata["engine"] == "ripgrep"
        matched_paths = {m["path"] for m in root_res.metadata["matches"]}
        assert str(src_file.resolve()) in matched_paths
        assert str(hidden_file.resolve()) in matched_paths
        assert str(cache_file.resolve()) not in matched_paths
        assert str(log_file.resolve()) not in matched_paths
        assert str(nm_file.resolve()) not in matched_paths

        cache_res = tool.forward(ctx, pattern="needle", path=".uv-cache-service")
        assert cache_res.success
        assert str(cache_file.resolve()) in {
            m["path"] for m in cache_res.metadata["matches"]
        }

        nm_res = tool.forward(ctx, pattern="needle", path="node_modules")
        assert nm_res.success
        assert str(nm_file.resolve()) in {m["path"] for m in nm_res.metadata["matches"]}


def test_grep_tool_python_fallback_respects_gitignore_and_explicit_targets(
    tmp_path, monkeypatch
):
    import pygit2
    from suzent.tools.filesystem.path_resolver import PathResolver

    repo = tmp_path / "repo"
    repo.mkdir()
    pygit2.init_repository(str(repo))
    (repo / ".gitignore").write_text(
        "/.uv-cache-service/\n*.log\n",
        encoding="utf-8",
    )
    (repo / "src").mkdir()
    src_file = repo / "src" / "app.py"
    src_file.write_text("needle\n", encoding="utf-8")
    (repo / ".github").mkdir()
    hidden_file = repo / ".github" / "ci.yml"
    hidden_file.write_text("needle\n", encoding="utf-8")
    (repo / ".uv-cache-service").mkdir()
    cache_file = repo / ".uv-cache-service" / "cached.py"
    cache_file.write_text("needle\n", encoding="utf-8")
    log_file = repo / "debug.log"
    log_file.write_text("needle\n", encoding="utf-8")
    (repo / "node_modules" / "pkg").mkdir(parents=True)
    nm_file = repo / "node_modules" / "pkg" / "index.js"
    nm_file.write_text("needle\n", encoding="utf-8")

    resolver = PathResolver(
        chat_id="chat-1",
        sandbox_enabled=False,
        sandbox_data_path=str(tmp_path / "sandbox"),
        workspace_root=str(repo),
        cwd=str(repo),
    )
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            sandbox_enabled=False,
            custom_volumes=[],
            workspace_root=str(repo),
            cwd=str(repo),
            path_resolver=resolver,
        )
    )

    tool = GrepTool()
    monkeypatch.setattr(tool, "_ripgrep_checked", True)
    monkeypatch.setattr(tool, "_ripgrep_path", None)

    root_res = tool.forward(ctx, pattern="needle")
    assert root_res.success
    assert root_res.metadata["engine"] == "python"
    matched_paths = {m["path"] for m in root_res.metadata["matches"]}
    assert str(src_file.resolve()) in matched_paths
    assert str(hidden_file.resolve()) in matched_paths
    assert str(cache_file.resolve()) not in matched_paths
    assert str(log_file.resolve()) not in matched_paths
    assert str(nm_file.resolve()) not in matched_paths

    cache_res = tool.forward(ctx, pattern="needle", path=".uv-cache-service")
    assert cache_res.success
    assert str(cache_file.resolve()) in {
        m["path"] for m in cache_res.metadata["matches"]
    }

    nm_res = tool.forward(ctx, pattern="needle", path="node_modules")
    assert nm_res.success
    assert str(nm_file.resolve()) in {m["path"] for m in nm_res.metadata["matches"]}


def test_grep_tool_distinguishes_ripgrep_timeout_from_unavailable(
    tmp_path, monkeypatch
):
    from suzent.tools.filesystem import grep_tool

    source = tmp_path / "example.py"
    source.write_text("needle\n", encoding="utf-8")
    tool = GrepTool()
    tool._resolver = _DummyRipgrepResolver([(source, str(source))])
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            sandbox_enabled=False,
            custom_volumes=[],
            workspace_root=str(tmp_path),
            path_resolver=tool._resolver,
        )
    )
    warnings: list[str] = []
    monkeypatch.setattr(grep_tool.logger, "warning", lambda msg: warnings.append(msg))
    monkeypatch.setattr(tool, "_ripgrep_checked", True)
    monkeypatch.setattr(tool, "_ripgrep_path", "rg")

    def raise_timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 10)

    monkeypatch.setattr(subprocess, "run", raise_timeout)
    res_timeout = tool.forward(ctx, pattern="needle", path=str(tmp_path))
    assert res_timeout.success
    assert res_timeout.metadata["engine"] == "python"
    assert any("timed out" in w and "unavailable" not in w for w in warnings)

    warnings.clear()

    def raise_oserror(*args, **kwargs):
        raise FileNotFoundError("rg missing")

    monkeypatch.setattr(subprocess, "run", raise_oserror)
    res_oserror = tool.forward(ctx, pattern="needle", path=str(tmp_path))
    assert res_oserror.success
    assert res_oserror.metadata["engine"] == "python"
    assert any("unavailable" in w and "timed out" not in w for w in warnings)


def test_grep_tool_searches_all_virtual_roots_for_slash_path(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    shared = tmp_path / "shared"
    workspace.mkdir()
    shared.mkdir()
    shared_file = shared / "memory.md"
    shared_file.write_text("needle\n", encoding="utf-8")

    tool = GrepTool()
    tool._resolver = _DummyVirtualRootResolver(
        [("/workspace", workspace), ("/shared", shared)]
    )
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            sandbox_enabled=True,
            custom_volumes=[],
            workspace_root=str(workspace),
            path_resolver=tool._resolver,
        )
    )
    captured_args = []
    events = [
        {
            "type": "match",
            "data": {
                "path": {"text": str(shared_file)},
                "lines": {"text": "needle\n"},
                "line_number": 1,
            },
        },
        {"type": "summary", "data": {"stats": {"searches": 2}}},
    ]

    def fake_run(args, **kwargs):
        captured_args.extend(args)
        return subprocess.CompletedProcess(
            args, 0, "\n".join(json.dumps(event) for event in events), ""
        )

    monkeypatch.setattr(tool, "_ripgrep_checked", True)
    monkeypatch.setattr(tool, "_ripgrep_path", "rg")
    monkeypatch.setattr(subprocess, "run", fake_run)

    result = tool.forward(ctx, pattern="needle", path="/")

    assert result.success
    assert result.metadata["engine"] == "ripgrep"
    assert str(workspace.resolve()) in captured_args
    assert str(shared.resolve()) in captured_args
    assert "/shared/memory.md" in result.message


def test_grep_tool_falls_back_when_ripgrep_rejects_regex(tmp_path, monkeypatch):
    source = tmp_path / "example.py"
    source.write_text("needle\n", encoding="utf-8")
    tool = GrepTool()
    tool._resolver = _DummyRipgrepResolver([(source, str(source))])
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            sandbox_enabled=False,
            custom_volumes=[],
            workspace_root=str(tmp_path),
            path_resolver=tool._resolver,
        )
    )
    monkeypatch.setattr(tool, "_ripgrep_checked", True)
    monkeypatch.setattr(tool, "_ripgrep_path", "rg")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 2, "", "error"),
    )

    result = tool.forward(ctx, pattern="needle", path=str(tmp_path))

    assert result.success
    assert result.metadata["engine"] == "python"
    assert result.metadata["match_count"] == 1


@pytest.mark.asyncio
async def test_memory_tools_return_structured_results():
    manager = _DummyMemoryManager()
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            memory_manager=manager,
            user_id="user-1",
            chat_id="chat-1",
        )
    )

    search_result = await MemorySearchTool().forward(ctx, query="test", limit=5)
    assert search_result.success
    assert search_result.metadata["match_count"] == 1


def test_ask_question_fields_never_share_a_name():
    questions = [
        QuestionItem(question="用哪个数据库？"),
        QuestionItem(question="要不要备份？"),
        QuestionItem(question="Which day?"),
        QuestionItem(question="Which day?!"),
    ]

    names = [field["name"] for field in _build_component(questions)["fields"]]

    assert names == ["用哪个数据库？", "要不要备份？", "which_day", "which_day_2"]


@pytest.mark.asyncio
async def test_ask_question_tool_headless_returns_result():
    tool = AskQuestionTool()
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            a2ui_queue=None,
            interaction_profile="interactive",
            social_context={},
        )
    )

    result = await tool.forward(
        ctx,
        questions=[QuestionItem(question="Preferred language?")],
    )

    assert result.success
    assert result.metadata["questions"][0]["question"] == "Preferred language?"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("profile", "social_context"),
    [("subagent", {}), ("headless", {}), ("interactive", {"platform": "telegram"})],
)
async def test_ask_question_tool_does_not_wait_without_a_person(
    profile: str, social_context: dict
):
    tool = AskQuestionTool()
    queue: asyncio.Queue = asyncio.Queue()
    ctx = SimpleNamespace(
        deps=SimpleNamespace(
            chat_id="chat-1",
            a2ui_queue=queue,
            interaction_profile=profile,
            social_context=social_context,
        )
    )

    result = await asyncio.wait_for(
        tool.forward(ctx, questions=[QuestionItem(question="Preferred language?")]),
        timeout=1,
    )

    assert result.success
    assert "Preferred language?" in result.message
    assert queue.empty()


@pytest.mark.asyncio
async def test_render_ui_tool_headless_returns_result():
    tool = RenderUITool()
    ctx = SimpleNamespace(deps=SimpleNamespace(a2ui_queue=None))

    result = await tool.forward(
        ctx,
        surface_id="test-surface",
        component={"type": "text", "content": "hello"},
    )

    assert not result.success
    assert result.metadata["surface_id"] == "test-surface"
    assert "Canvas not available" in result.message


@pytest.mark.asyncio
async def test_webpage_tool_wraps_result(monkeypatch):
    async def _fetch(url):
        return {"url": url, "title": "title", "content": "# title"}

    monkeypatch.setattr("suzent.tools.webpage_tool._make_fetcher", lambda: _fetch)

    ctx = SimpleNamespace(deps=SimpleNamespace(citation_manager=None))
    result = await WebpageTool().forward(ctx, url="https://example.com")

    assert result.success
    assert result.metadata["url"] == "https://example.com"


@pytest.mark.asyncio
async def test_websearch_tool_can_be_mocked(monkeypatch):
    tool = WebSearchTool()

    async def fake_ddgs(query, category, max_results, time_range, page):
        from suzent.tools.base import ToolResult

        return ToolResult.success_result(
            "ok",
            metadata={
                "query": query,
                "category": category,
                "max_results": max_results,
                "time_range": time_range,
                "page": page,
            },
        )

    monkeypatch.setattr(tool, "_search_with_ddgs", fake_ddgs)

    ctx = SimpleNamespace(deps=SimpleNamespace(citation_manager=None))
    result = await tool.forward(
        ctx, query="test", categories="general", max_results=3, time_range="day", page=1
    )

    assert result.success
    assert result.metadata["query"] == "test"
