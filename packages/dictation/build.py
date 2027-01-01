"""Stage the native engine and catalog without downloading speech models."""

import json
import hashlib
import os
import platform
import zipfile
from pathlib import Path
import shutil
import sys
import tempfile
import urllib.request

HERE = Path(__file__).resolve().parent
REV = "c2e03f26442ab2e4b9e14c3919a85eede2f86d84"
FILES = {
    "silero_vad.onnx": (
        2204103,
        1936861,
        "4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13",
    ),
    "zh.tzf": (
        49852403,
        37248441,
        "5c381dab6ed388ac485c957835e3fe0d67edaebf00c98163b0666dabab478eea",
    ),
    "en-es-it-pt.tzf": (
        36923569,
        32201841,
        "7f2dcfcf16abd076769291aff538afa48ae08697c1ec69b90c7b9896f28b2e20",
    ),
}
CACHE = Path(os.getenv("TINYASR_CACHE", Path.home() / ".cache/suzent/tinyasr" / REV))


TAG = "tinyasr-v5"


def artifact(name: str, digest: str, base: str) -> Path:
    path = CACHE / Path(name).name
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
        return path
    url = f"{base}/{name}"
    with urllib.request.urlopen(url, timeout=180) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Wrong checksum for {name}")
    with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, path)
    return path


def desktop_target() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64"}.get(machine, machine)
    return f"{system}-{arch}"


def install_native(target: str, out: Path) -> None:
    hashes = {}
    for line in (HERE / "SHA256SUMS").read_text().splitlines():
        digest, filename = line.split()
        hashes[filename] = digest
    name = f"{target}.zip"
    if name not in hashes:
        raise ValueError(f"Unsupported dictation target: {target}")
    archive = artifact(
        name, hashes[name], f"https://github.com/cyzus/suzent/releases/download/{TAG}"
    )
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(out)


def build(mode: str, out: Path) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    if mode == "ios":
        install_native("ios", out)
        return
    if mode == "android":
        install_native("android", out)
        out = out / "assets/TinyASR"
    elif mode == "desktop":
        install_native(desktop_target(), out)
        if os.name != "nt":
            (out / "suzent-dictation").chmod(0o755)
    elif mode != "metadata":
        raise ValueError(mode)

    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "base": f"https://raw.githubusercontent.com/dkaraush/tinyasr/{REV}/models/",
        "files": {
            name: {"size": size, "archiveSize": archive_size, "sha256": digest}
            for name, (size, archive_size, digest) in FILES.items()
        },
    }
    if mode == "desktop":
        models = json.loads((HERE / "desktop-models.json").read_text(encoding="utf-8"))
        for pack, entry in models["files"].items():
            entry["languages"] = [
                code for code, model in models["languages"].items() if model == pack
            ]
            manifest["files"][f"{pack}.tzf"] = entry
    (out / "models.json").write_text(json.dumps(manifest), encoding="utf-8")
    shutil.copyfile(HERE / "NOTICE.txt", out / "NOTICE.txt")


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]))
