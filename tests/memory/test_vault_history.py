"""The vault's local history: one commit per piece of work, git kept outside."""

from pathlib import Path

import pytest

from suzent.memory.vault_history import VaultHistory, tidy_up_message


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
