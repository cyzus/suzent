from __future__ import annotations

import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

from suzent.core import git_pr_capture as cap


def test_extract_opened_prs_basic_and_chained_failure() -> None:
    cmd = "gh pr create --title 'Fix sidebar' --body 'Details' && gh pr checks --watch"
    out = "Creating pull request for feat/x into main\nhttps://github.com/cyzus/suzent/pull/1100\nchecks failed\n"
    prs = cap.extract_opened_prs(cmd, out)
    assert prs == [
        {
            "owner": "cyzus",
            "repo": "suzent",
            "number": 1100,
            "url": "https://github.com/cyzus/suzent/pull/1100",
        }
    ]


def test_extract_opened_prs_ignores_quotes_comments_heredocs_and_lists() -> None:
    # Quoted command text must not trigger
    assert (
        cap.extract_opened_prs(
            'echo "gh pr create"',
            "https://github.com/cyzus/suzent/pull/1100\n",
        )
        == []
    )
    # Commented command must not trigger
    assert (
        cap.extract_opened_prs(
            "# gh pr create\necho hi",
            "https://github.com/cyzus/suzent/pull/1100\n",
        )
        == []
    )
    # Heredoc body mentioning `gh pr create` must not trigger
    heredoc_cmd = "cat <<'EOF'\ngh pr create\nEOF"
    assert (
        cap.extract_opened_prs(
            heredoc_cmd,
            "https://github.com/cyzus/suzent/pull/1100\n",
        )
        == []
    )
    # Mixed with `gh pr list` must be rejected
    assert (
        cap.extract_opened_prs(
            "gh pr list && gh pr create --fill",
            "https://github.com/cyzus/suzent/pull/1099\nhttps://github.com/cyzus/suzent/pull/1100\n",
        )
        == []
    )
    # Pre-existing PR number referenced in another segment is filtered out
    assert cap.extract_opened_prs(
        "gh pr view 1099 && gh pr create --fill",
        "https://github.com/cyzus/suzent/pull/1099\nhttps://github.com/cyzus/suzent/pull/1100\n",
    ) == [
        {
            "owner": "cyzus",
            "repo": "suzent",
            "number": 1100,
            "url": "https://github.com/cyzus/suzent/pull/1100",
        }
    ]
    # More PR URLs than create invocations is dropped as ambiguous
    assert (
        cap.extract_opened_prs(
            "gh pr create --fill",
            "https://github.com/cyzus/suzent/pull/1099\nhttps://github.com/cyzus/suzent/pull/1100\n",
        )
        == []
    )


def test_extract_pr_mutation_detects_push_and_pr_actions_but_skips_dry_run() -> None:
    assert cap.extract_pr_mutation("git push -u origin feat/x") == {"kind": "git_push"}
    assert cap.extract_pr_mutation("git -C D:/repo push origin HEAD") == {
        "kind": "git_push"
    }
    assert cap.extract_pr_mutation("git push --dry-run origin feat/x") is None
    assert cap.extract_pr_mutation("git push -n origin feat/x") is None
    assert cap.extract_pr_mutation('echo "git push"') is None
    assert cap.extract_pr_mutation(
        "gh pr merge 1100 --squash",
        "Merged https://github.com/cyzus/suzent/pull/1100",
    ) == {
        "kind": "pr_merge",
        "owner": "cyzus",
        "repo": "suzent",
        "number": 1100,
    }


def test_long_git_config_values_are_scanned_in_linear_time() -> None:
    """A ``git -c`` value once took the push search exponentially long.

    ``git -c user.email=<16 chars> commit`` took 15 s and every two more
    characters four times that, holding the GIL and freezing the server.
    """
    value = "user.email=" + "a" * 4000
    commands = [
        f"git -c {value} commit -m x && echo push",
        f"git -c {value} worktree list && echo push",
        f"git --git-dir={'b' * 4000} status && echo push",
        f'git -c "{value}" -c {value} commit -m push',
    ]
    started = time.perf_counter()
    for command in commands:
        assert cap.extract_pr_mutation(command) is None
        assert cap.extract_created_worktrees(command, cwd=".") == []
    assert time.perf_counter() - started < 1.0
    assert cap.extract_pr_mutation(f"git -c {value} push origin HEAD") == {
        "kind": "git_push"
    }
    assert cap.extract_pr_mutation(
        "git -c 'user.name=A B' -c core.hooksPath=/dev/null push"
    ) == {"kind": "git_push"}


def test_extract_created_worktrees_handles_flags_and_relative_paths(
    tmp_path: Path,
) -> None:
    wt = tmp_path / "wt-feat"
    cmd = f'git worktree add -b feat/demo "{wt}" origin/main'
    assert cap.extract_created_worktrees(cmd) == [str(wt.resolve())]

    rel = cap.extract_created_worktrees(
        "git worktree add -b feat/rel ../wt-rel main",
        cwd=str(tmp_path / "main-repo"),
    )
    assert rel == [str((tmp_path / "wt-rel").resolve())]

    after_cd = cap.extract_created_worktrees(
        "cd repo && git worktree add -b feat/cd ../wt-after-cd main",
        cwd=str(tmp_path),
    )
    assert after_cd == [str((tmp_path / "wt-after-cd").resolve())]

    with_git_c = cap.extract_created_worktrees(
        "git -C repo worktree add -b feat/git-c ../wt-git-c main",
        cwd=str(tmp_path),
    )
    assert with_git_c == [str((tmp_path / "wt-git-c").resolve())]

    with_quoted_git_c = cap.extract_created_worktrees(
        'git -C "my repo" worktree add -b feat/spaced "../wt spaced" main',
        cwd=str(tmp_path),
    )
    assert with_quoted_git_c == [str((tmp_path / "wt spaced").resolve())]
    assert cap.extract_pr_mutation('git -C "my repo" push origin HEAD') == {
        "kind": "git_push"
    }


def test_extract_opened_prs_handles_windows_crlf_output() -> None:
    out = "Creating pull request...\r\nhttps://github.com/cyzus/suzent/pull/1108\r\n"
    assert cap.extract_opened_prs("gh pr create --fill", out) == [
        {
            "owner": "cyzus",
            "repo": "suzent",
            "number": 1108,
            "url": "https://github.com/cyzus/suzent/pull/1108",
        }
    ]
    assert cap.extract_standalone_pr_url_lines(out) == [
        "https://github.com/cyzus/suzent/pull/1108"
    ]


def test_observe_shell_pr_activity_records_pr_bubbles_to_parent_and_emits(
    monkeypatch,
) -> None:
    chats: dict[str, dict] = {
        "child-chat": {"parent_chat_id": "parent-chat"},
        "parent-chat": {},
    }
    emitted: list[dict] = []
    invalidated: list[dict] = []

    class FakeDB:
        def get_chat(self, chat_id: str, **_kwargs):
            if chat_id not in chats:
                return None
            return SimpleNamespace(id=chat_id, config=dict(chats[chat_id]))

        def merge_chat_config(self, chat_id: str, updates: dict):
            chats[chat_id].update(updates)
            return True

    monkeypatch.setattr("suzent.database.get_database", lambda: FakeDB())
    monkeypatch.setattr(
        "suzent.core.stream_registry.emit_bus_event",
        lambda payload: emitted.append(payload),
    )
    monkeypatch.setattr(
        "suzent.core.git_pr_status.invalidate_pr_cache",
        lambda **kwargs: invalidated.append(kwargs),
    )

    # Non-PR command returns None with zero DB or bus activity
    assert cap.observe_shell_pr_activity("child-chat", "pytest -q", "ok") is None
    assert not emitted

    result = cap.observe_shell_pr_activity(
        "child-chat",
        "gh pr create --title 'Slab snap'",
        "https://github.com/cyzus/suzent/pull/1100\n",
        exit_code=0,
    )
    assert result is not None
    assert len(result["opened_prs"]) == 1
    assert chats["child-chat"]["linked_prs"][0]["number"] == 1100
    assert chats["parent-chat"]["linked_prs"][0]["number"] == 1100
    assert any(e["chat_id"] == "child-chat" and e.get("force_refresh") for e in emitted)
    assert any(
        e["chat_id"] == "parent-chat" and e.get("force_refresh") for e in emitted
    )
    assert invalidated == [{"owner": "cyzus", "repo": "suzent", "number": 1100}]


def test_observe_shell_pr_activity_records_valid_manual_worktree(
    tmp_path: Path, monkeypatch
) -> None:
    repo = tmp_path / "main-repo"
    repo.mkdir()
    subprocess.run(
        ["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    (repo / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "README.md"], cwd=repo, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True
    )
    wt = tmp_path / "manual-wt"
    subprocess.run(
        ["git", "worktree", "add", "-b", "feat/manual", str(wt)],
        cwd=repo,
        check=True,
        capture_output=True,
    )

    chats: dict[str, dict] = {"chat-1": {}}
    emitted: list[dict] = []

    class FakeDB:
        def get_chat(self, chat_id: str, **_kwargs):
            return SimpleNamespace(id=chat_id, config=dict(chats[chat_id]))

        def merge_chat_config(self, chat_id: str, updates: dict):
            chats[chat_id].update(updates)
            return True

    monkeypatch.setattr("suzent.database.get_database", lambda: FakeDB())
    monkeypatch.setattr(
        "suzent.core.stream_registry.emit_bus_event",
        lambda payload: emitted.append(payload),
    )

    cap.observe_shell_pr_activity(
        "chat-1",
        f'git worktree add -b feat/manual "{wt}"',
        "Preparing worktree",
        exit_code=0,
        cwd=str(repo),
    )
    assert chats["chat-1"]["linked_worktrees"] == [str(wt.resolve())]
    assert any(e["chat_id"] == "chat-1" for e in emitted)


def test_acp_tool_extraction_skips_non_shell_and_captures_shell(monkeypatch) -> None:
    seen: list[tuple] = []
    monkeypatch.setattr(
        cap,
        "observe_shell_pr_activity",
        lambda chat_id, cmd, out, **kw: seen.append((chat_id, cmd, out, kw)) or None,
    )
    assert (
        cap.observe_acp_tool_pr_activity(
            "chat-1", "read_file", '{"path": "a.py"}', "content"
        )
        is None
    )
    assert seen == []

    cap.observe_acp_tool_pr_activity(
        "chat-1",
        "Bash",
        '{"command": "gh pr create --fill"}',
        "https://github.com/cyzus/suzent/pull/1100\n",
    )
    assert len(seen) == 1
    assert seen[0][1] == "gh pr create --fill"


def test_background_command_preserves_pr_url_past_output_truncation(
    monkeypatch,
) -> None:
    from suzent.core.background_commands import BackgroundCommands

    captured: list[dict] = []
    monkeypatch.setattr(
        cap,
        "observe_shell_pr_activity",
        lambda chat_id, cmd, out, **kw: captured.append(
            {"chat_id": chat_id, "prs": cap.extract_opened_prs(cmd, out)}
        ),
    )

    bg = BackgroundCommands()
    bg.register(
        "chat-bg",
        "proc-1",
        "Create PR and watch checks",
        "host",
        command="gh pr create --fill && gh pr checks --watch",
        initial_output="Creating pull request...\nhttps://github.com/cyzus/suzent/pu",
    )
    # Complete the split PR URL line across chunks, then emit >8KB of noisy logs.
    bg.observe(
        "chat-bg",
        "proc-1",
        {"output": "ll/1105\n" + ("log line\n" * 600), "offset": 5000, "done": False},
    )
    bg.observe(
        "chat-bg",
        "proc-1",
        {
            "output": ("more logs\n" * 600),
            "offset": 12000,
            "done": True,
            "exit_code": 0,
        },
    )

    assert len(captured) == 1
    assert captured[0]["prs"] == [
        {
            "owner": "cyzus",
            "repo": "suzent",
            "number": 1105,
            "url": "https://github.com/cyzus/suzent/pull/1105",
        }
    ]


def test_concurrent_parent_pr_bubbling_preserves_all_entries(monkeypatch) -> None:
    import threading
    import time

    chats: dict[str, dict] = {
        "child-a": {"parent_chat_id": "parent"},
        "child-b": {"parent_chat_id": "parent"},
        "parent": {},
    }

    class SlowFakeDB:
        def get_chat(self, chat_id: str, **_kwargs):
            snap = dict(chats[chat_id])
            if chat_id == "parent":
                time.sleep(0.03)
            return SimpleNamespace(id=chat_id, config=snap)

        def merge_chat_config(self, chat_id: str, updates: dict):
            chats[chat_id].update(updates)
            return True

    monkeypatch.setattr("suzent.database.get_database", lambda: SlowFakeDB())
    monkeypatch.setattr("suzent.core.stream_registry.emit_bus_event", lambda _p: None)
    monkeypatch.setattr(
        "suzent.core.git_pr_status.invalidate_pr_cache", lambda **_k: None
    )

    barrier = threading.Barrier(2)

    def worker(chat_id: str, number: int) -> None:
        barrier.wait()
        cap.observe_shell_pr_activity(
            chat_id,
            "gh pr create --fill",
            f"https://github.com/cyzus/suzent/pull/{number}\n",
            exit_code=0,
        )

    t1 = threading.Thread(target=worker, args=("child-a", 1101))
    t2 = threading.Thread(target=worker, args=("child-b", 1102))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    parent_numbers = {pr["number"] for pr in chats["parent"].get("linked_prs", [])}
    assert parent_numbers == {1101, 1102}
