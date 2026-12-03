"""The vault's local history: one commit per piece of work, git kept outside."""

import os
import shutil
import subprocess
from pathlib import Path

import pygit2
import pytest

from suzent.memory.vault_history import HistoryError, VaultHistory, tidy_up_message


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def vault(tmp_path):
    vault = tmp_path / "OneDrive" / "Vault"
    _write(vault / "2_Wiki" / "tea.md", "black\n")
    return vault


@pytest.fixture
def history(tmp_path, vault):
    return VaultHistory(vault, tmp_path / "data" / "notebook.git", device="DESK")


async def test_the_first_start_records_the_vault_and_keeps_git_out_of_it(
    history, vault
):
    await history.start()

    assert not (vault / ".git").exists()
    [first] = await history.log()
    assert first.subject == "Start vault history"
    assert first.author == "Suzent"


async def test_outside_edits_are_committed_apart_from_suzent_work(history, vault):
    await history.start()
    _write(vault / "2_Wiki" / "tea.md", "green\n")
    await history.record_outside_changes()
    _write(vault / "2_Wiki" / "coffee.md", "none\n")
    await history.commit("Chat: drinks", trailers={"Chat": "c1"})

    newest, outside, _ = await history.log()
    assert (newest.subject, newest.author) == ("Chat: drinks", "Suzent")
    assert (outside.subject, outside.author) == (
        "Changed outside Suzent",
        "Outside Suzent",
    )


async def test_nothing_changed_makes_no_commit(history):
    await history.start()

    assert await history.commit("Chat: idle") is None
    assert len(await history.log()) == 1


async def test_per_computer_state_and_tool_folders_stay_out(history, vault):
    _write(vault / ".state" / "devices" / "DESK" / "logs" / "2026-12-01.md", "- a\n")
    _write(vault / ".obsidian" / "workspace.json", "{}")
    await history.start()

    assert history.tracked_paths() == ["2_Wiki/tea.md"]


async def test_a_deleted_page_leaves_the_history(history, vault):
    await history.start()
    (vault / "2_Wiki" / "tea.md").unlink()

    assert await history.commit("Chat: tidy") is not None
    assert history.tracked_paths() == []


async def test_moving_the_vault_is_recorded_as_one_commit(tmp_path, history, vault):
    await history.start()
    moved = tmp_path / "Elsewhere"
    _write(moved / "2_Wiki" / "tea.md", "black\n")
    _write(moved / "2_Wiki" / "milk.md", "no\n")

    again = VaultHistory(moved, history.git_dir)
    await again.start()

    newest = (await again.log())[0]
    assert newest.subject == f"Move the vault to {moved.resolve()}"


def test_a_tidy_up_commit_carries_its_summary_and_watermark():
    message, trailers = tidy_up_message(
        {
            "ran": True,
            "phase": "ingest",
            "advanced": True,
            "watermark": "2026-11-30",
            "summary": "Added tea, updated user",
        }
    )

    assert message == "Tidy-up: Added tea, updated user"
    assert trailers == {"Watermark": "2026-11-30"}


def test_a_stopped_tidy_up_says_so():
    message, _ = tidy_up_message(
        {"ran": True, "phase": "ingest", "advanced": False, "summary": "timed out"}
    )

    assert message == "Tidy-up stopped: timed out"


async def test_the_history_of_one_page_and_its_diff(history, vault):
    await history.start()
    _write(vault / "2_Wiki" / "tea.md", "green\n")
    _write(vault / "2_Wiki" / "coffee.md", "none\n")
    await history.commit("Update tea, add coffee")

    [newest, first] = await history.log(path="2_Wiki/tea.md")
    commit, patch = await history.show(newest.sha, "2_Wiki/tea.md")

    assert commit.subject == "Update tea, add coffee"
    assert "-black\n+green" in patch
    assert "coffee" not in patch
    assert first.subject == "Start vault history"


async def test_uncommitted_changes_show_in_the_diff(history, vault):
    await history.start()
    _write(vault / "2_Wiki" / "milk.md", "oat\n")

    assert "+oat" in await history.diff()


async def test_a_page_can_be_put_back_and_history_only_grows(history, vault):
    await history.start()
    _write(vault / "2_Wiki" / "tea.md", "wrong\n")
    _write(vault / "2_Wiki" / "new.md", "x\n")
    await history.commit("Bad edit")

    assert await history.restore("HEAD~1", "2_Wiki/tea.md") == "restored"
    assert await history.restore("HEAD~1", "2_Wiki/new.md") == "removed"
    await history.commit("Undo the bad edit")

    assert (vault / "2_Wiki" / "tea.md").read_text(encoding="utf-8") == "black\n"
    assert [c.subject for c in await history.log()] == [
        "Undo the bad edit",
        "Bad edit",
        "Start vault history",
    ]


async def test_a_decision_with_no_file_change_can_be_committed(history):
    await history.start()

    assert await history.commit("Skip 2 candidates") is None
    assert await history.commit("Skip 2 candidates", allow_empty=True) is not None


@pytest.mark.parametrize("path", ["../outside.md", ".state/devices/DESK/x.md", "/etc"])
def test_paths_outside_the_kept_history_are_refused(history, path):
    with pytest.raises(HistoryError):
        history.rel_path(path)


async def test_the_agent_tool_reads_and_commits(monkeypatch, history, vault):
    from suzent.memory import vault_history
    from suzent.tools.recall.vault_history_tool import VaultHistoryTool

    monkeypatch.setattr(vault_history, "_history", history)
    await history.start()
    tool = VaultHistoryTool()
    _write(vault / "2_Wiki" / "tea.md", "green\n")

    diff = await tool.forward(None, "diff", path="/mnt/notebook/2_Wiki/tea.md")
    done = await tool.forward(None, "commit", message="Tea is green now")
    log = await tool.forward(None, "log")
    bad = await tool.forward(None, "file", path="../x.md", rev="HEAD")

    assert "+green" in diff.message
    assert done.success
    assert "Suzent: Tea is green now" in log.message
    assert not bad.success


async def test_each_finished_tidy_up_closes_with_its_summary(monkeypatch, history):
    from suzent.core.dream_runner import DreamRunner
    from suzent.memory import vault_history

    monkeypatch.setattr(vault_history, "_history", history)
    await history.start()
    runner = DreamRunner()

    async def run(result):
        return result

    await runner._in_history(
        run({"ran": True, "phase": "ingest", "advanced": True, "summary": "Tea"})
    )
    await runner._in_history(
        run({"ran": True, "phase": "ingest", "advanced": False, "summary": "timeout"})
    )

    assert [c.subject for c in await history.log()] == [
        "Tidy-up stopped: timeout",
        "Tidy-up: Tea",
        "Start vault history",
    ]


@pytest.mark.skipif(shutil.which("git") is None, reason="needs the git command")
async def test_plain_git_in_the_vault_uses_the_history(history, vault):
    await history.start()
    _write(vault / "2_Wiki" / "tea.md", "green\n")
    env = {**os.environ, **history.shell_env()}

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args],
            cwd=vault,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    git("add", "-A")
    git("commit", "-q", "-m", "Tea is green now")

    assert not (vault / ".git").exists()
    newest = (await history.log())[0]
    assert (newest.subject, newest.author) == ("Tea is green now", "Suzent")


async def test_history_a_run_rewrote_is_joined_back(history, vault):
    await history.start()
    _write(vault / "2_Wiki" / "tea.md", "green\n")
    await history.commit("Tea is green")
    before = await history.head()
    repo = history._repo
    first = repo.revparse_single("HEAD~1")
    repo.reset(first.id, pygit2.enums.ResetMode.SOFT)

    kept = await history.keep_history(before)

    assert kept is not None
    assert [c.subject for c in await history.log(3)][:2] == [
        "Keep the history a tidy-up rewrote",
        "Tea is green",
    ]
    assert await history.keep_history(await history.head()) is None


async def test_only_a_tidy_ups_own_commits_count_as_its_work(history, vault):
    await history.start()
    before = await history.head()
    _write(vault / "index.md", "chat\n")
    await history.commit("Chat: drinks", trailers={"Chat": "c1"})
    _write(vault / "2_Wiki" / "tea.md", "obsidian\n")
    await history.record_outside_changes()

    assert await history.own_commits_since(before) == 0

    await history.commit("Skip 2 candidates", allow_empty=True)

    assert await history.own_commits_since(before) == 1


async def test_restoring_a_binary_file_keeps_its_bytes(history, vault):
    data = b"\x89PNG\r\n\x1a\n\xff\xfe"
    (vault / "4_Assets").mkdir()
    (vault / "4_Assets" / "logo.png").write_bytes(data)
    await history.start()
    (vault / "4_Assets" / "logo.png").write_bytes(b"broken")
    await history.commit("Break the logo")

    await history.restore("HEAD~1", "4_Assets/logo.png")

    assert (vault / "4_Assets" / "logo.png").read_bytes() == data


async def test_a_stopped_runs_edits_are_set_aside_but_others_stay(history, vault):
    await history.start()
    _write(vault / "2_Wiki" / "tea.md", "half done\n")
    _write(vault / "2_Wiki" / "new.md", "half new\n")
    _write(vault / "2_Wiki" / "mine.md", "typed in Obsidian\n")

    ref = await history.set_aside(
        "Tidy-up stopped: timed out", {"2_Wiki/tea.md", "2_Wiki/new.md"}
    )

    assert ref and ref.startswith("refs/suzent/set-aside/")
    assert (vault / "2_Wiki" / "tea.md").read_text(encoding="utf-8") == "black\n"
    assert not (vault / "2_Wiki" / "new.md").exists()
    assert (vault / "2_Wiki" / "mine.md").exists()
    kept = history._repo.revparse_single(ref).peel(pygit2.Commit)
    assert kept.tree["2_Wiki/tea.md"].data == b"half done\n"


async def test_a_stopped_tidy_up_sets_its_own_edits_aside(monkeypatch, history, vault):
    from suzent.core.dream_runner import DreamRunner
    from suzent.memory import vault_history

    monkeypatch.setattr(vault_history, "_history", history)
    await history.start()
    runner = DreamRunner()

    async def run():
        _write(vault / "2_Wiki" / "tea.md", "half done\n")
        runner._touched_paths.add("2_Wiki/tea.md")
        return {"ran": True, "phase": "ingest", "advanced": False, "summary": "late"}

    await runner._in_history(run())

    assert (vault / "2_Wiki" / "tea.md").read_text(encoding="utf-8") == "black\n"
    assert (await history.log())[0].subject == "Tidy-up stopped: late"
