import json
import shutil
import subprocess
from pathlib import Path

import pytest

from suzent.memory import vault_history, vault_remote
from suzent.memory.vault_history import VaultHistory
from suzent.memory.vault_remote import VaultRemote

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def _write(vault: Path, rel: str, text: str) -> None:
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture(autouse=True)
def system_git(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SUZENT_GIT_DIR", "/nonexistent")


@pytest.fixture
def origin(tmp_path: Path) -> str:
    bare = tmp_path / "origin.git"
    subprocess.run(
        ["git", "init", "--quiet", "--bare", "-b", "main", str(bare)], check=True
    )
    return str(bare)


async def _computer(tmp_path: Path, name: str, pages: dict[str, str]) -> VaultRemote:
    vault = tmp_path / name / "vault"
    for rel, text in pages.items():
        _write(vault, rel, text)
    history = VaultHistory(vault, tmp_path / name / "notebook.git", device=name)
    await history.start()
    return VaultRemote(history, tmp_path / name / "vault-sync.json")


def _log(remote: VaultRemote, rev: str = "HEAD") -> list[str]:
    done = subprocess.run(
        ["git", "log", "--format=%an|%s", rev],
        env={**remote.history.shell_env(), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.splitlines()


@pytest.fixture
def as_device(monkeypatch: pytest.MonkeyPatch):
    def use(name: str) -> None:
        monkeypatch.setattr(vault_remote, "device_name", lambda: name)

    return use


async def test_first_computer_pushes_and_second_joins(tmp_path, origin, as_device):
    as_device("DESK")
    desk = await _computer(tmp_path, "DESK", {"Tea.md": "Oolong\n", "Kai.md": "Kai\n"})
    report = await desk.connect(origin)
    assert (report.outcome, report.sent, report.received) == ("synced", True, False)
    assert desk.status()["ahead"] == 0

    as_device("LAPTOP")
    laptop = await _computer(
        tmp_path, "LAPTOP", {"Tea.md": "Green tea\n", "Rome.md": "Rome\n"}
    )
    report = await laptop.connect(origin)

    vault = laptop.history.vault
    assert report.received and report.sent
    assert report.merged_by == "copies"
    assert (vault / "Kai.md").read_text() == "Kai\n"
    assert (vault / "Tea.md").read_text() == "Green tea\n"
    [copy] = report.conflict_copies
    assert copy.startswith("Tea (DESK conflicted copy ")
    assert (vault / copy).read_text() == "Oolong\n"
    subjects = [line.split("|")[1] for line in _log(laptop)]
    assert subjects.count("Start vault history") == 2
    assert laptop.history.share_state


async def test_edits_on_both_computers_merge_and_reach_each_other(
    tmp_path, origin, as_device
):
    as_device("DESK")
    desk = await _computer(tmp_path, "DESK", {"Tea.md": "one\ntwo\nthree\nfour\n"})
    await desk.connect(origin)
    as_device("LAPTOP")
    laptop = await _computer(tmp_path, "LAPTOP", {})
    await laptop.connect(origin)
    assert (laptop.history.vault / "Tea.md").read_text() == "one\ntwo\nthree\nfour\n"

    _write(laptop.history.vault, "Tea.md", "ONE\ntwo\nthree\nfour\n")
    assert (await laptop.sync()).sent
    as_device("DESK")
    _write(desk.history.vault, "Tea.md", "one\ntwo\nthree\nFOUR\n")
    report = await desk.sync()

    assert (report.received, report.sent, report.merged_by) == (True, True, "git")
    assert (desk.history.vault / "Tea.md").read_text() == "ONE\ntwo\nthree\nFOUR\n"
    as_device("LAPTOP")
    report = await laptop.sync()
    assert (report.received, report.sent, report.merged_by) == (True, False, None)
    assert (laptop.history.vault / "Tea.md").read_text() == "ONE\ntwo\nthree\nFOUR\n"


async def _same_line_conflict(tmp_path, origin, as_device):
    as_device("DESK")
    desk = await _computer(tmp_path, "DESK", {"Tea.md": "Likes oolong\n"})
    await desk.connect(origin)
    as_device("LAPTOP")
    laptop = await _computer(tmp_path, "LAPTOP", {})
    await laptop.connect(origin)
    _write(laptop.history.vault, "Tea.md", "Likes green tea\n")
    await laptop.sync()
    as_device("DESK")
    _write(desk.history.vault, "Tea.md", "Likes black tea\n")
    return desk


async def test_agent_settles_a_same_line_conflict(tmp_path, origin, as_device):
    desk = await _same_line_conflict(tmp_path, origin, as_device)
    seen = []

    async def agent(paths: list[str]) -> bool:
        seen.append(paths)
        _write(
            desk.history.vault, "Tea.md", "Likes black tea\n\n## History\n- green tea\n"
        )
        desk._git("add", "Tea.md")
        desk._git("commit", "--no-edit", "--quiet")
        return True

    report = await desk.sync(merge_agent=agent)

    assert seen == [["Tea.md"]]
    assert report.merged_by == "agent"
    assert report.conflict_copies == []
    assert desk.status()["ahead"] == 0
    assert "## History" in (desk.history.vault / "Tea.md").read_text()


async def test_markers_left_by_the_agent_become_conflict_copies(
    tmp_path, origin, as_device
):
    desk = await _same_line_conflict(tmp_path, origin, as_device)

    async def careless(paths: list[str]) -> bool:
        desk._git("add", "Tea.md")
        desk._git("commit", "--no-edit", "--quiet")
        return True

    report = await desk.sync(merge_agent=careless)

    vault = desk.history.vault
    assert report.merged_by == "copies"
    assert (vault / "Tea.md").read_text() == "Likes black tea\n"
    [copy] = report.conflict_copies
    assert "LAPTOP conflicted copy" in copy
    assert (vault / copy).read_text() == "Likes green tea\n"
    assert desk.status()["ahead"] == 0


async def test_without_an_agent_the_conflict_is_kept_as_two_copies(
    tmp_path, origin, as_device
):
    desk = await _same_line_conflict(tmp_path, origin, as_device)

    report = await desk.sync()

    assert report.merged_by == "copies"
    assert len(report.conflict_copies) == 1
    assert not (desk.history.git_dir / "MERGE_HEAD").exists()


async def test_state_merges_without_judgement(tmp_path, origin, as_device):
    as_device("DESK")
    desk = await _computer(tmp_path, "DESK", {"Tea.md": "x\n"})
    await desk.connect(origin)
    as_device("LAPTOP")
    laptop = await _computer(tmp_path, "LAPTOP", {})
    await laptop.connect(origin)

    _write(laptop.history.vault, ".state/lint.json", json.dumps({"last": "2026-12-03"}))
    _write(laptop.history.vault, ".state/rejected.jsonl", '{"a": 1}\n')
    await laptop.sync()
    as_device("DESK")
    _write(desk.history.vault, ".state/lint.json", json.dumps({"last": "2026-12-01"}))
    _write(desk.history.vault, ".state/rejected.jsonl", '{"b": 2}\n')
    report = await desk.sync()

    state = desk.history.vault / ".state"
    assert report.merged_by == "git"
    assert report.conflict_copies == []
    assert json.loads((state / "lint.json").read_text())["last"] == "2026-12-03"
    assert set((state / "rejected.jsonl").read_text().splitlines()) == {
        '{"a": 1}',
        '{"b": 2}',
    }


async def test_outside_commits_leave_state_for_suzent(tmp_path, origin, as_device):
    as_device("DESK")
    desk = await _computer(tmp_path, "DESK", {"Tea.md": "x\n"})
    await desk.connect(origin)
    history = desk.history

    _write(history.vault, "Tea.md", "edited in Obsidian\n")
    _write(history.vault, ".state/devices/DESK/logs/2026-12-03.md", "- a fact\n")
    await history.record_outside_changes()
    outside = await history.show("HEAD")
    await history.commit("Chat: tea")
    chat = await history.show("HEAD")

    assert outside[0].author == "Outside Suzent"
    assert ".state/" not in outside[1] and "Tea.md" in outside[1]
    assert ".state/devices/DESK/logs/2026-12-03.md" in chat[1]


async def test_keys_stop_the_push_until_allowed(tmp_path, origin, as_device):
    as_device("DESK")
    desk = await _computer(tmp_path, "DESK", {"Tea.md": "x\n"})
    await desk.connect(origin)
    key = "sk-ant-api03-" + "A" * 40
    _write(desk.history.vault, "Keys.md", f"my key is {key}\n")

    report = await desk.sync()
    assert report.outcome == "blocked"
    [hit] = report.secrets
    assert (hit.path, hit.kind) == ("Keys.md", "Anthropic API key")
    assert desk.status()["ahead"] == 1
    assert desk.status()["blocked"]

    assert (await desk.sync(push_secrets=True)).sent
    _write(desk.history.vault, "Other.md", "unrelated\n")
    assert (await desk.sync()).sent


async def test_large_files_stay_out_of_the_history(tmp_path, monkeypatch, as_device):
    monkeypatch.setattr(vault_history, "MAX_FILE_BYTES", 10)
    as_device("DESK")
    desk = await _computer(tmp_path, "DESK", {"Tea.md": "x\n"})
    _write(desk.history.vault, "video.mp4", "0123456789abcdef")

    await desk.history.commit("Chat")

    assert desk.history.too_large == ["video.mp4"]
    assert "video.mp4" not in desk.history.tracked_paths()


async def test_refuses_a_vault_with_its_own_git(tmp_path, origin, as_device):
    as_device("DESK")
    desk = await _computer(tmp_path, "DESK", {"Tea.md": "x\n"})
    (desk.history.vault / ".git").mkdir()

    with pytest.raises(vault_remote.RemoteError) as e:
        await desk.connect(origin)
    assert e.value.code == "vault_has_git"
    assert desk.url is None


async def test_unreachable_remote_rolls_back(tmp_path, as_device):
    as_device("DESK")
    desk = await _computer(tmp_path, "DESK", {"Tea.md": "x\n"})

    report = await desk.connect(str(tmp_path / "missing.git"))

    assert report.outcome == "error"
    assert desk.url is None
    assert not desk.history.share_state


async def test_disconnect_stops_sharing_state(tmp_path, origin, as_device):
    as_device("DESK")
    desk = await _computer(tmp_path, "DESK", {"Tea.md": "x\n"})
    _write(desk.history.vault, ".state/lint.json", "{}")
    await desk.connect(origin)
    assert ".state/lint.json" in desk.history.tracked_paths()

    await desk.disconnect()

    assert desk.url is None
    assert ".state/lint.json" not in desk.history.tracked_paths()
    assert (desk.history.vault / ".state/lint.json").exists()


async def test_an_abandoned_merge_is_merged_again_with_copies(
    tmp_path, origin, as_device
):
    desk = await _same_line_conflict(tmp_path, origin, as_device)

    async def gives_up(paths: list[str]) -> bool:
        desk._git("merge", "--abort")
        return True

    report = await desk.sync(merge_agent=gives_up)

    assert report.merged_by == "copies"
    assert len(report.conflict_copies) == 1
    assert desk.status()["ahead"] == 0


async def test_keys_written_by_a_merge_are_caught(tmp_path, origin, as_device):
    desk = await _same_line_conflict(tmp_path, origin, as_device)
    key = "sk-ant-api03-" + "B" * 40

    async def agent(paths: list[str]) -> bool:
        _write(desk.history.vault, "Tea.md", f"Likes black tea\nkey {key}\n")
        desk._git("add", "Tea.md")
        desk._git("commit", "--no-edit", "--quiet")
        return True

    report = await desk.sync(merge_agent=agent)

    assert report.outcome == "blocked"
    assert [h.path for h in report.secrets] == ["Tea.md"]


async def test_keys_brought_in_by_a_merge_are_not_flagged_again(
    tmp_path, origin, as_device
):
    as_device("DESK")
    desk = await _computer(tmp_path, "DESK", {"Tea.md": "x\n"})
    await desk.connect(origin)
    as_device("LAPTOP")
    laptop = await _computer(tmp_path, "LAPTOP", {})
    await laptop.connect(origin)
    _write(laptop.history.vault, "Keys.md", "sk-ant-api03-" + "C" * 40 + "\n")
    assert (await laptop.sync(push_secrets=True)).sent

    as_device("DESK")
    _write(desk.history.vault, "Other.md", "mine\n")
    report = await desk.sync()

    assert report.outcome == "synced" and report.sent
