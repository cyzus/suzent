import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from suzent.routes import sandbox_routes


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "sample.py"
    monkeypatch.setattr(
        sandbox_routes,
        "_get_resolver_for_request",
        lambda *args, **kwargs: SimpleNamespace(resolve=lambda _: path),
    )
    return path


@pytest.mark.parametrize(
    ("bom", "encoding"),
    [
        (b"", "utf-8"),
        (b"\xef\xbb\xbf", "utf-8"),
        (b"\xff\xfe", "utf-16-le"),
        (b"\xfe\xff", "utf-16-be"),
        (b"\xff\xfe\x00\x00", "utf-32-le"),
        (b"\x00\x00\xfe\xff", "utf-32-be"),
    ],
)
async def test_save_checks_revision_and_preserves_encoding(
    target: Path, bom: bytes, encoding: str
) -> None:
    request = SimpleNamespace(
        headers={}, query_params={"chat_id": "chat", "path": "sample.py", "editor": "1"}
    )
    target.write_bytes(bom + "hello\r\n".encode(encoding))
    read = await sandbox_routes.read_sandbox_file(request)
    snapshot = json.loads(read.body)
    assert snapshot["content"] == "hello\r\n"
    request.headers["if-none-match"] = f'"{snapshot["revision"]}"'
    assert (await sandbox_routes.read_sandbox_file(request)).status_code == 304
    request.json = AsyncMock(
        return_value={
            "path": "sample.py",
            "content": "new\r\n",
            "expected_revision": snapshot["revision"],
        }
    )
    assert (await sandbox_routes.write_sandbox_file(request)).status_code == 200
    assert target.read_bytes() == bom + "new\r\n".encode(encoding)
    target.write_bytes(b"agent changes")
    assert (await sandbox_routes.write_sandbox_file(request)).status_code == 409
    assert target.read_bytes() == b"agent changes"
    target.unlink()
    assert (await sandbox_routes.write_sandbox_file(request)).status_code == 409
    assert not target.exists()


@pytest.mark.parametrize("raw", [b"\xff", b"abc\x00def"])
async def test_binary_has_no_editable_snapshot(target: Path, raw: bytes) -> None:
    target.write_bytes(raw)
    request = SimpleNamespace(
        headers={}, query_params={"chat_id": "chat", "path": "sample.py", "editor": "1"}
    )
    response = await sandbox_routes.read_sandbox_file(request)
    assert json.loads(response.body) == (
        {"unsupported_encoding": True} if raw == b"\xff" else {"is_binary": True}
    )
