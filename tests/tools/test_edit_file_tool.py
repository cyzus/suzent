from types import SimpleNamespace

from suzent.tools.base import ToolErrorCode
from suzent.tools.filesystem.edit_file_tool import EditFileTool


class _Resolver:
    def resolve(self, path):
        from pathlib import Path

        return Path(path)


def _ctx(tmp_path):
    deps = SimpleNamespace(
        path_resolver=_Resolver(),
        chat_id="test-chat",
        sandbox_enabled=False,
        custom_volumes=[],
        workspace_root=str(tmp_path),
    )
    return SimpleNamespace(deps=deps)


def test_rejects_noop_replacement(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("hello", encoding="utf-8")

    result = EditFileTool().forward(
        _ctx(tmp_path), str(file_path), "hello", "hello", replace_all=False
    )

    assert not result.success
    assert result.error_code == ToolErrorCode.NO_OP_CHANGE
    assert "identical" in result.message


def test_rejects_ambiguous_single_replace(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("foo\nfoo\n", encoding="utf-8")

    result = EditFileTool().forward(
        _ctx(tmp_path), str(file_path), "foo", "bar", replace_all=False
    )

    assert not result.success
    assert result.error_code == ToolErrorCode.AMBIGUOUS_MATCH
    assert "Found 2 matches" in result.message
    assert file_path.read_text(encoding="utf-8") == "foo\nfoo\n"


def test_replace_all_updates_all_matches(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("foo\nfoo\n", encoding="utf-8")

    result = EditFileTool().forward(
        _ctx(tmp_path), str(file_path), "foo", "bar", replace_all=True
    )

    assert result.success
    assert "Replaced 2 occurrence(s)" in result.message
    assert file_path.read_text(encoding="utf-8") == "bar\nbar\n"


def test_preserves_utf16_encoding(tmp_path):
    file_path = tmp_path / "sample-utf16.txt"
    file_path.write_text("alpha beta", encoding="utf-16")

    result = EditFileTool().forward(
        _ctx(tmp_path), str(file_path), "beta", "gamma", replace_all=False
    )

    assert result.success
    assert "Replaced 1 occurrence(s)" in result.message
    assert file_path.read_text(encoding="utf-16") == "alpha gamma"


def test_normalizes_inserted_newlines_to_crlf(tmp_path):
    file_path = tmp_path / "sample-crlf.txt"
    file_path.write_text("start\r\nend\r\n", encoding="utf-8", newline="")

    result = EditFileTool().forward(
        _ctx(tmp_path), str(file_path), "start", "a\nb", replace_all=False
    )

    assert result.success
    assert "Replaced 1 occurrence(s)" in result.message
    with open(file_path, "r", encoding="utf-8", newline="") as handle:
        assert handle.read() == "a\r\nb\r\nend\r\n"


def test_reports_changed_line_counts(tmp_path):
    file_path = tmp_path / "sample.txt"
    file_path.write_text("a\nb\nc\n", encoding="utf-8")

    result = EditFileTool().forward(
        _ctx(tmp_path), str(file_path), "b\n", "B1\nB2\n", replace_all=False
    )

    assert result.success
    assert result.metadata["added_lines"] == 2
    assert result.metadata["removed_lines"] == 1


def test_reports_counts_even_when_file_is_too_large_for_inline_diff(tmp_path):
    file_path = tmp_path / "big.txt"
    file_path.write_text("x" * 300 * 1024 + "\nold\n", encoding="utf-8")

    result = EditFileTool().forward(
        _ctx(tmp_path), str(file_path), "old", "new", replace_all=False
    )

    assert result.success
    assert "old_content" not in result.metadata
    assert (result.metadata["added_lines"], result.metadata["removed_lines"]) == (1, 1)


def test_counts_stay_exact_in_files_full_of_repeated_lines(tmp_path):
    file_path = tmp_path / "repeated.txt"
    file_path.write_text("same\n" * 250 + "target\n" + "same\n" * 249, encoding="utf-8")

    result = EditFileTool().forward(
        _ctx(tmp_path), str(file_path), "target", "changed", replace_all=False
    )

    assert result.success
    assert (result.metadata["added_lines"], result.metadata["removed_lines"]) == (1, 1)


def test_parallel_edits_to_one_file_all_land(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    file_path = tmp_path / "sample.txt"
    names = [f"<{i:02d}>" for i in range(16)]
    file_path.write_text("\n".join(names * 200) + "\n", encoding="utf-8")
    ctx = _ctx(tmp_path)

    def edit(name: str):
        return EditFileTool().forward(
            ctx, str(file_path), name, f"[{name[1:3]}]", replace_all=True
        )

    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        results = list(pool.map(edit, names))

    assert [r.error_code for r in results if not r.success] == []
    content = file_path.read_text(encoding="utf-8")
    assert "<" not in content
    assert content.count("[07]") == 200
