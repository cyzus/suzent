"""A vault shared through a file-sync folder: conflict copies and placeholders."""

import json
from pathlib import Path

import pytest

from suzent.memory import memory_context, sync_conflicts
from suzent.memory.markdown_store import MarkdownMemoryStore
from suzent.memory.sync_conflicts import (
    atomic_write_text,
    conflict_original,
    find_conflict_copies,
    reconcile,
)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def vault(tmp_path, monkeypatch):
    monkeypatch.setattr(sync_conflicts, "device_name", lambda: "LAPTOP-ONE")
    root = tmp_path / "vault"
    root.mkdir()
    return root


@pytest.mark.parametrize(
    "name",
    [
        "page (Suzy's conflicted copy 2026-12-01).md",
        "page (conflicted copy 2026-12-01 101112).md",
        "page.sync-conflict-20261201-153045-ABCDEFG.md",
        "page (冲突副本 2026-12-01).md",
    ],
)
def test_services_that_name_the_conflict_are_recognised(vault, name):
    _write(vault / "page.md", "a\n")
    copy = _write(vault / name, "b\n")

    assert conflict_original(copy, set()) == vault / "page.md"


def test_a_onedrive_copy_counts_only_for_a_known_device(vault):
    _write(vault / "my-page.md", "a\n")
    _write(vault / "notes.md", "a\n")
    onedrive = _write(vault / "my-page-DESKTOP-TWO-1.md", "b\n")
    ordinary = _write(vault / "notes-API.md", "a different page\n")

    assert conflict_original(onedrive, {"desktop-two"}) == vault / "my-page.md"
    assert conflict_original(ordinary, {"desktop-two"}) is None


def test_a_numbered_copy_needs_matching_content(vault):
    _write(vault / "Chapter.md", "intro to the book and its plan\n")
    unrelated = _write(vault / "Chapter 2.md", "completely other text 12345\n")
    _write(vault / "user.md", "- likes tea\n- lives in London\n")
    icloud = _write(vault / "user 2.md", "- likes tea\n- lives in Paris\n")

    assert conflict_original(unrelated, set()) is None
    assert conflict_original(icloud, set()) == vault / "user.md"


def test_registered_devices_are_known_to_every_computer(vault):
    sync_conflicts.register_device(vault)
    _write(vault / sync_conflicts.DEVICES_DIR / "DESKTOP-TWO", "")

    assert {"laptop-one", "desktop-two"} <= sync_conflicts.known_devices(vault)


def test_reconcile_merges_append_only_files_and_leaves_pages(vault):
    _write(vault / "log.md", "## a\n")
    _write(vault / "log (conflicted copy 2026-12-01).md", "## a\n## b\n")
    _write(vault / ".state" / "rejected.jsonl", '{"content": "x"}\n')
    _write(
        vault / ".state" / "rejected.sync-conflict-20261201-153045-ABCDEFG.jsonl",
        '{"content": "y"}\n',
    )
    _write(vault / "same.md", "same\n")
    _write(vault / "same (conflicted copy).md", "same\n")
    _write(vault / "page.md", "mine\n")
    page_copy = _write(vault / "page (conflicted copy).md", "theirs\n")

    remaining = reconcile(vault)

    assert [c.copy for c in remaining] == [page_copy]
    assert (vault / "log.md").read_text(encoding="utf-8") == "## a\n## b\n"
    rejected = (vault / ".state" / "rejected.jsonl").read_text(encoding="utf-8")
    assert [json.loads(ln)["content"] for ln in rejected.splitlines()] == ["x", "y"]
    assert not (vault / "same (conflicted copy).md").exists()
    assert not (vault / "log (conflicted copy 2026-12-01).md").exists()


def test_an_emptied_copy_is_deleted(vault):
    _write(vault / "page.md", "merged\n")
    copy = _write(vault / "page (conflicted copy).md", "")

    assert reconcile(vault) == []
    assert not copy.exists()


def test_other_tools_folders_are_not_scanned(vault):
    _write(vault / ".obsidian" / "page.md", "a\n")
    _write(vault / ".obsidian" / "page (conflicted copy).md", "b\n")

    assert find_conflict_copies(vault) == []


def test_pages_leave_out_copies_hidden_files_and_core_files(tmp_path, monkeypatch):
    monkeypatch.setattr(sync_conflicts, "device_name", lambda: "LAPTOP-ONE")
    store = MarkdownMemoryStore(
        base_dir=str(tmp_path / "memory"), notebook_dir=str(tmp_path / "vault")
    )
    vault = store.notebook_dir
    _write(vault / "2_Wiki" / "tea.md", "tea\n")
    _write(vault / "2_Wiki" / "tea (conflicted copy).md", "coffee\n")
    _write(vault / ".trash" / "old.md", "old\n")
    _write(vault / ".tea.md.123.tmp", "half\n")
    _write(vault / "log.md", "x\n")
    for name in ("MEMORY.md", "user.md", "persona.md"):
        _write(vault / "sovereign-brain" / name, "x\n")
    skills = vault / "sovereign-brain" / "skills"
    _write(skills / "brew" / "SKILL.md", "---\nname: brew\n---\n")
    _write(skills / "brew" / "references" / "steps.md", "x\n")
    _write(skills / "ideas" / "notes.md", "a note\n")

    assert [store.notebook_rel(p) for p in store.list_notebook_pages()] == [
        "2_Wiki/tea.md",
        "sovereign-brain/skills/ideas/notes.md",
    ]


def test_atomic_write_replaces_whole_and_leaves_no_temp(tmp_path):
    target = _write(tmp_path / "MEMORY.md", "old\n")

    atomic_write_text(target, "new\n")

    assert target.read_text(encoding="utf-8") == "new\n"
    assert [p.name for p in tmp_path.iterdir()] == ["MEMORY.md"]


def test_atomic_write_preserves_exact_newlines(tmp_path):
    lf_target = tmp_path / "lf.md"
    crlf_target = tmp_path / "crlf.md"

    atomic_write_text(lf_target, "line1\nline2\n")
    atomic_write_text(crlf_target, "line1\r\nline2\r\n")

    assert lf_target.read_bytes() == b"line1\nline2\n"
    assert crlf_target.read_bytes() == b"line1\r\nline2\r\n"


def test_an_icloud_stub_is_a_placeholder(tmp_path):
    stub = _write(tmp_path / ".page.md.icloud", "")

    assert sync_conflicts.is_cloud_placeholder(stub)
    assert not sync_conflicts.is_cloud_placeholder(_write(tmp_path / "p.md", "x"))


def test_the_dream_brief_lists_page_copies_to_merge():
    roots = memory_context.DreamRoots("/mnt/notebook")
    brief = memory_context.build_dream_instructions(
        roots,
        start="2026-11-30",
        end="2026-12-01",
        confirmations="   (none pending)",
        revisits="   (none due)",
        conflicts=memory_context.format_lines_block(
            ["/mnt/notebook/page (conflicted copy).md -> /mnt/notebook/page.md"]
        ),
    )

    assert "Sync conflict copies" in brief
    assert "/mnt/notebook/page (conflicted copy).md -> /mnt/notebook/page.md" in brief
