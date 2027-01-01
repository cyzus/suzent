import ast
from pathlib import Path
import io
import hashlib
import pytest
from types import ModuleType


@pytest.fixture
def builder(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from packages.dictation import build

    return build


def test_checked_cache(
    builder: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(builder, "CACHE", tmp_path)
    path = tmp_path / "ios.zip"
    path.write_bytes(b"corrupt")
    digest = hashlib.sha256(b"verified").hexdigest()
    response = io.BytesIO(b"verified")
    monkeypatch.setattr(
        builder.urllib.request, "urlopen", lambda *args, **kwargs: response
    )
    assert (
        builder.artifact(path.name, digest, "https://example.org").read_bytes()
        == b"verified"
    )
    assert response.closed
    assert builder.artifact(path.name, digest, "https://example.org") == path


def test_reject_unverified_archive(
    builder: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(builder, "CACHE", tmp_path)
    monkeypatch.setattr(
        builder.urllib.request,
        "urlopen",
        lambda *args, **kwargs: io.BytesIO(b"invalid"),
    )
    with pytest.raises(ValueError, match="Wrong checksum"):
        builder.build("android", tmp_path / "app")
    assert not list(tmp_path.iterdir())


def test_xcode_system_python_syntax(builder: ModuleType) -> None:
    ast.parse(Path(builder.__file__).read_text(), feature_version=(3, 9))


def test_catalog_only(
    builder: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    monkeypatch.setattr(builder, "CACHE", tmp_path / "cache")
    out = tmp_path / "TinyASR"
    builder.build("metadata", out)
    assert {entry.name for entry in out.iterdir()} == {"models.json", "NOTICE.txt"}
    catalog = json.loads((out / "models.json").read_text())
    assert set(catalog["files"]) == {"zh.tzf", "en-es-it-pt.tzf", "silero_vad.onnx"}
    assert builder.REV in catalog["base"]
    assert all(
        0 < entry["archiveSize"] < entry["size"] for entry in catalog["files"].values()
    )
