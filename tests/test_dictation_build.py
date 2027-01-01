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


@pytest.mark.parametrize("mode", ["metadata", "android", "desktop"])
def test_catalog_only(
    builder: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    import json

    monkeypatch.setattr(builder, "CACHE", tmp_path / "cache")
    out = tmp_path / "TinyASR"

    def stage_engine(target: str, dest: Path) -> None:
        if mode == "desktop":
            dest.mkdir()
            (dest / "suzent-dictation").touch()

    monkeypatch.setattr(builder, "install_native", stage_engine)
    builder.build(mode, out)
    if mode == "android":
        out = out / "assets/TinyASR"
    expected = {"models.json", "NOTICE.txt"}
    if mode == "desktop":
        expected.add("suzent-dictation")
    assert {entry.name for entry in out.iterdir()} == expected
    catalog = json.loads((out / "models.json").read_text())
    source = json.loads((builder.HERE / "catalog.json").read_text(encoding="utf-8"))
    files = catalog["files"]
    assert len(source["languages"]) == 94
    assert len(source["files"]) == 37
    assert set(files) == {f"{pack}.tzf" for pack in source["files"]} | {
        "silero_vad.onnx"
    }
    assert set(source["languages"].values()) == set(source["files"])
    for pack, info in source["files"].items():
        languages = [code for code, name in source["languages"].items() if name == pack]
        assert files[f"{pack}.tzf"] == {**info, "languages": languages}
        assert len(bytes.fromhex(info["sha256"])) == 32
    assert builder.REV in catalog["base"]
    assert all(
        0 < entry["archiveSize"] < entry["size"] for entry in catalog["files"].values()
    )
