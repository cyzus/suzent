"""pygit2 must import where the system has no CA certificates."""

import os
import subprocess
import sys

import pytest

_NO_CERTIFICATES = {
    "SSL_CERT_FILE": "/nonexistent/cert.pem",
    "SSL_CERT_DIR": "/nonexistent/certs",
}


def _run(code: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **_NO_CERTIFICATES}
    return subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True
    )


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has its own store")
def test_pygit2_imports_without_system_certificates() -> None:
    result = _run(
        "import os; from suzent.libgit2 import pygit2; "
        "print(pygit2.__version__, os.environ['SSL_CERT_FILE'])"
    )

    assert result.returncode == 0, result.stderr
    # What the process hands to the agent's commands is as it was.
    assert result.stdout.split()[1] == _NO_CERTIFICATES["SSL_CERT_FILE"]


def test_nothing_imports_pygit2_directly() -> None:
    from pathlib import Path

    import suzent

    root = Path(suzent.__file__).parent
    direct = [
        str(path.relative_to(root))
        for path in root.rglob("*.py")
        if path.name != "libgit2.py"
        and any(
            line.strip().startswith(("import pygit2", "from pygit2"))
            for line in path.read_text(encoding="utf-8").splitlines()
        )
    ]

    assert direct == []
