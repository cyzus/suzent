from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from suzent.core.agent_deps import AgentDeps
from suzent.tools.shell.bash_tool import (
    ShellCommandBackend,
    _build_windows_powershell_cmd,
    _resolve_windows_shell,
)
from suzent.tools.shell.host_process_registry import (
    HostProcessRegistry,
    _HostProcess,
    _trim_incomplete_utf8,
)
from suzent.tools.shell.shell_tools import (
    CheckCommandTool,
    RunCommandTool,
    StartCommandTool,
)

SAMPLE = "中文测试 — 破折号与表情 🚀🎉"


def _ctx(tmp_path: Path):
    deps = SimpleNamespace(
        chat_id="chat-utf8",
        sandbox_enabled=False,
        workspace_root=str(tmp_path),
        cwd=str(tmp_path),
        custom_volumes=[],
        path_resolver=None,
        tool_approval_policy={},
        tool_permission_policies={},
    )
    return SimpleNamespace(deps=deps, tool_call_approved=True)


def _available_windows_shells() -> list[str]:
    if os.name != "nt":
        return []
    shells = [name for name in ("powershell", "pwsh") if shutil.which(name)]
    return shells or ["powershell"]


def _decode_inline_payload(cmd: list[str]) -> str:
    match = re.search(r"FromBase64String\('([A-Za-z0-9+/=]+)'\)", cmd[4])
    assert match is not None, f"Expected inline Base64 loader in: {cmd[4]}"
    return base64.b64decode(match.group(1)).decode("utf-8")


# ---------------------------------------------------------------------------
# Cross-platform unit tests (run on every OS in CI)
# ---------------------------------------------------------------------------


def test_windows_powershell_cmd_is_pure_ascii_and_initializes_utf8() -> None:
    raw = f'Write-Output "{SAMPLE}"\nWrite-Output \'single "double" \\path\\\''
    cmd, script_path = _build_windows_powershell_cmd(raw, shell="powershell")

    assert script_path is None
    assert cmd[:4] == ["powershell", "-NoProfile", "-NonInteractive", "-Command"]
    wrapper = cmd[4]
    assert wrapper.isascii()
    for token in (
        "UTF8Encoding($false)",
        "[Console]::InputEncoding",
        "[Console]::OutputEncoding",
        "$OutputEncoding",
        "$PSDefaultParameterValues['Out-File:Encoding']",
        "$PSDefaultParameterValues['Set-Content:Encoding']",
        "$PSDefaultParameterValues['Add-Content:Encoding']",
        "$PSDefaultParameterValues['Get-Content:Encoding']",
    ):
        assert token in wrapper
    assert _decode_inline_payload(cmd).startswith(raw + "\n")


def test_resolve_windows_shell_prefers_pwsh_then_falls_back(monkeypatch) -> None:
    monkeypatch.setattr(
        "suzent.tools.shell.bash_tool.shutil.which",
        lambda name: (
            r"C:\Program Files\PowerShell\7\pwsh.exe" if name == "pwsh" else None
        ),
    )
    assert _resolve_windows_shell() == r"C:\Program Files\PowerShell\7\pwsh.exe"

    monkeypatch.setattr(
        "suzent.tools.shell.bash_tool.shutil.which",
        lambda _name: None,
    )
    assert _resolve_windows_shell() == "powershell"


def test_windows_powershell_cmd_uses_temp_utf8_file_for_large_commands() -> None:
    raw = f'Write-Output "{SAMPLE}"\n' * 10
    cmd, script_path = _build_windows_powershell_cmd(
        raw,
        shell="powershell",
        inline_limit=32,
    )

    assert script_path is not None
    try:
        assert script_path.exists()
        assert script_path.read_text(encoding="utf-8").startswith(raw + "\n")
        assert "ReadAllText(" in cmd[4]
        assert "Remove-Item" in cmd[4]
    finally:
        script_path.unlink(missing_ok=True)


def test_host_env_sets_python_utf8_mode(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr("suzent.config.CONFIG.shell_env", None)
    tool = RunCommandTool()
    tool.workspace_root = str(tmp_path)

    env = tool._get_host_env()

    assert env["PYTHONIOENCODING"] == "utf-8"
    assert env["PYTHONUTF8"] == "1"


def test_trim_incomplete_utf8_preserves_multibyte_boundaries() -> None:
    cjk = "中文".encode("utf-8")  # 6 bytes (3 + 3)
    emoji = "🚀".encode("utf-8")  # 4 bytes

    assert _trim_incomplete_utf8(cjk[:1]) == b""
    assert _trim_incomplete_utf8(cjk[:2]) == b""
    assert _trim_incomplete_utf8(cjk[:3]) == cjk[:3]
    assert _trim_incomplete_utf8(cjk[:4]) == cjk[:3]
    assert _trim_incomplete_utf8(cjk[:5]) == cjk[:3]
    assert _trim_incomplete_utf8(cjk) == cjk

    assert _trim_incomplete_utf8(b"hi" + emoji[:1]) == b"hi"
    assert _trim_incomplete_utf8(b"hi" + emoji[:2]) == b"hi"
    assert _trim_incomplete_utf8(b"hi" + emoji[:3]) == b"hi"
    assert _trim_incomplete_utf8(b"hi" + emoji) == b"hi" + emoji

    # Invalid byte sequences must not stall offset advancement.
    assert _trim_incomplete_utf8(b"\xff\x80") == b"\xff\x80"
    assert _trim_incomplete_utf8(b"\x80\x80\x80\x80") == b"\x80\x80\x80\x80"


def test_host_process_read_output_does_not_corrupt_split_utf8(tmp_path: Path) -> None:
    output_file = tmp_path / "stream.log"
    payload = SAMPLE.encode("utf-8")
    proc = _HostProcess(process=None, output_file=output_file, chat_id="chat-utf8")  # type: ignore[arg-type]

    # Simulate incremental flushes landing mid-codepoint (1 byte at a time).
    offset = 0
    collected: list[str] = []
    for end in range(1, len(payload) + 1):
        output_file.write_bytes(payload[:end])
        text, offset = proc.read_output(offset, complete=False)
        collected.append(text)

    tail, offset = proc.read_output(offset, complete=True)
    collected.append(tail)

    assert "".join(collected) == SAMPLE
    assert offset == len(payload)


def test_host_process_read_output_flushes_truncated_utf8_on_complete(
    tmp_path: Path,
) -> None:
    output_file = tmp_path / "eof.log"
    truncated = "中文".encode("utf-8")[:-1]
    output_file.write_bytes(truncated)
    proc = _HostProcess(process=None, output_file=output_file, chat_id="chat-utf8")  # type: ignore[arg-type]

    partial, offset = proc.read_output(0, complete=False)
    assert partial == "中"
    assert offset == 3

    final, end_offset = proc.read_output(offset, complete=True)
    assert final == "\ufffd"
    assert end_offset == len(truncated)


def test_agent_deps_shell_type_reports_powershell_on_windows_even_with_shell_env(
    monkeypatch,
) -> None:
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setenv("SHELL", "/usr/bin/bash")
    assert AgentDeps().shell_type == "powershell"


# ---------------------------------------------------------------------------
# Live Windows PowerShell integration tests (Windows PowerShell 5.1 & pwsh 7)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell integration test")
@pytest.mark.parametrize("shell", _available_windows_shells())
def test_windows_powershell_utf8_roundtrip_io_pipe_and_redirection(
    shell: str, tmp_path: Path
) -> None:
    py = sys.executable
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}

    def run_ps(content: str, *, creationflags: int = 0) -> subprocess.CompletedProcess:
        cmd, script_path = _build_windows_powershell_cmd(content, shell=shell)
        try:
            return subprocess.run(
                cmd,
                cwd=tmp_path,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                env=env,
                creationflags=creationflags,
                timeout=30,
            )
        finally:
            if script_path is not None:
                script_path.unlink(missing_ok=True)

    # 1. Direct stdout + here-string + nested quotes + backslashes + CREATE_NO_WINDOW
    r = run_ps(
        f"@'\n{SAMPLE}\nsingle 'q' and \"double\" \\path\\\n'@",
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert r.returncode == 0
    assert r.stderr == b""
    assert r.stdout.decode("utf-8").splitlines() == [
        SAMPLE,
        "single 'q' and \"double\" \\path\\",
    ]

    # 2. Pipe into native executable ($OutputEncoding must be UTF-8, not us-ascii)
    r = run_ps(
        f'"{SAMPLE}" | & "{py}" -c "import sys; print(sys.stdin.read().strip())"'
    )
    assert r.returncode == 0
    assert r.stderr == b""
    assert r.stdout.decode("utf-8").strip() == SAMPLE

    # 3. Native executable arguments with Unicode + PowerShell quote preservation
    r = run_ps(f'& "{py}" -c "import sys; print(sys.argv[1])" "{SAMPLE}"')
    assert r.returncode == 0
    assert r.stderr == b""
    assert r.stdout.decode("utf-8").strip() == SAMPLE

    # Quotes inside single-quoted PowerShell strings are never stripped by CLI parsing
    r = run_ps(f"Write-Output 'single \"double\" {SAMPLE}'")
    assert r.returncode == 0
    assert r.stderr == b""
    assert r.stdout.decode("utf-8").strip() == f'single "double" {SAMPLE}'

    if shell == "pwsh":
        # PowerShell 7+ also preserves embedded double quotes passed to native commands
        r = run_ps(
            f'& "{py}" -c "import sys; print(sys.argv[1])" \'single "double" {SAMPLE}\''
        )
        assert r.returncode == 0
        assert r.stderr == b""
        assert r.stdout.decode("utf-8").strip() == f'single "double" {SAMPLE}'

    # 4. File redirection (`>` and `>>`) + Out-File + Set-Content + Add-Content + Get-Content
    r = run_ps(
        f'"{SAMPLE}" > redir.txt\n'
        f'"{SAMPLE}" >> redir.txt\n'
        f'"{SAMPLE}" | Out-File outfile.txt\n'
        f'Set-Content -Path setc.txt -Value "{SAMPLE}"\n'
        f'Add-Content -Path setc.txt -Value "{SAMPLE}"\n'
        'Write-Output ("GC_REDIR=" + ((Get-Content redir.txt) -join "|"))\n'
        'Write-Output ("GC_SETC=" + ((Get-Content setc.txt) -join "|"))\n'
    )
    assert r.returncode == 0
    assert r.stderr == b""
    lines = r.stdout.decode("utf-8").splitlines()
    assert f"GC_REDIR={SAMPLE}|{SAMPLE}" in lines
    assert f"GC_SETC={SAMPLE}|{SAMPLE}" in lines

    for filename, expected_lines in (
        ("redir.txt", [SAMPLE, SAMPLE]),
        ("outfile.txt", [SAMPLE]),
        ("setc.txt", [SAMPLE, SAMPLE]),
    ):
        raw_bytes = (tmp_path / filename).read_bytes()
        if shell == "pwsh":
            assert not raw_bytes.startswith(b"\xef\xbb\xbf")
        assert raw_bytes.decode("utf-8-sig").splitlines() == expected_lines

    # 5. Get-Content reading a BOM-less UTF-8 file created externally
    (tmp_path / "external.txt").write_text(SAMPLE, encoding="utf-8")
    r = run_ps("Get-Content -Raw external.txt")
    assert r.returncode == 0
    assert r.stdout.decode("utf-8").strip() == SAMPLE

    # 6. PYTHONUTF8=1 ensures Python open() without encoding= writes UTF-8
    r = run_ps(f"& \"{py}\" -c \"open('py_default.txt', 'w').write('{SAMPLE}')\"")
    assert r.returncode == 0
    assert (tmp_path / "py_default.txt").read_bytes() == SAMPLE.encode("utf-8")


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell integration test")
@pytest.mark.parametrize("shell", _available_windows_shells())
def test_windows_powershell_exit_code_and_large_script_fallback(
    shell: str, tmp_path: Path
) -> None:
    py = sys.executable

    def run_ps(content: str, *, inline_limit: int = 24_000):
        cmd, script_path = _build_windows_powershell_cmd(
            content, shell=shell, inline_limit=inline_limit
        )
        proc = subprocess.run(
            cmd,
            cwd=tmp_path,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=30,
        )
        return proc, script_path

    p, _ = run_ps(f'& "{py}" -c "import sys; sys.exit(2)"')
    assert p.returncode == 2

    p, _ = run_ps("exit 7")
    assert p.returncode == 7

    p, _ = run_ps('throw "boom"')
    assert p.returncode == 1

    p, _ = run_ps("Get-Item 'C:\\nonexistent_suzent_path_987654321'")
    assert p.returncode == 1

    p, _ = run_ps(
        f'& "{py}" -c "import sys; sys.stderr.write(\'note\\n\'); sys.exit(0)"'
    )
    assert p.returncode == 0

    p, _ = run_ps(f'& "{py}" -c "import sys; sys.exit(3)" # trailing comment')
    assert p.returncode == 3

    # Force temp-file fallback and confirm UTF-8 output + automatic file cleanup.
    large_script = f'Write-Output "{SAMPLE}"'
    p, script_path = run_ps(large_script, inline_limit=4)
    assert script_path is not None
    assert p.returncode == 0
    assert p.stdout.decode("utf-8").strip() == SAMPLE
    assert not script_path.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell integration test")
def test_run_command_and_background_command_preserve_utf8_on_windows(
    tmp_path: Path,
) -> None:
    from suzent.core.background_commands import get_background_commands

    ctx = _ctx(tmp_path)
    py = sys.executable

    # Default RunCommandTool path (_execute_with_yield)
    res_yield = RunCommandTool().forward(
        ctx,
        content=(
            f'"{SAMPLE}" > pr_body.md\n'
            f'"{SAMPLE}" | & "{py}" -c "import sys; print(sys.stdin.read().strip())"'
        ),
        description="Verify Windows PowerShell UTF-8 pipe and redirection",
    )
    assert res_yield.success
    assert res_yield.metadata["returncode"] == 0
    assert SAMPLE in res_yield.message
    assert (tmp_path / "pr_body.md").read_text(encoding="utf-8-sig").strip() == SAMPLE

    # Explicit timeout path (_execute_on_host)
    res_sync = ShellCommandBackend().forward(
        ctx,
        content=f'Write-Output "{SAMPLE}"',
        description="Verify sync host execution UTF-8 output",
        timeout=30,
    )
    assert res_sync.success
    assert res_sync.metadata["returncode"] == 0
    assert SAMPLE in res_sync.message

    # Background path (StartCommandTool + CheckCommandTool)
    started = StartCommandTool().forward(
        ctx,
        content=f'Write-Output "{SAMPLE}"',
        description="Verify background host execution UTF-8 output",
    )
    assert started.success
    proc_id = started.metadata["process_id"]
    try:
        offset = 0
        chunks: list[str] = []
        done = False
        for _ in range(100):
            polled = CheckCommandTool().forward(ctx, command_id=proc_id, offset=offset)
            assert polled.success
            chunks.append(polled.message)
            offset = polled.metadata["next_offset"]
            if polled.metadata["done"]:
                done = True
                assert polled.metadata["exit_code"] == 0
                break
            import time

            time.sleep(0.1)
        assert done
        assert SAMPLE in "\n".join(chunks)
    finally:
        HostProcessRegistry().evict("chat-utf8", proc_id)
        get_background_commands().cancel("chat-utf8", proc_id)
