"""Build the network-free ASR resources, never fetching at runtime."""

import base64
import gzip
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tempfile
import urllib.request

HERE = Path(__file__).resolve().parent
REV = "c2e03f26442ab2e4b9e14c3919a85eede2f86d84"
FILES = {
    "web/tinyasr.wasm": "feaf674f85b66ff80243397f3c10f103d5eef92ffae277490601ea45af2eb0e7",
    "models/silero_vad.onnx.gz": "4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13",
    "models/zh.tzf.gz": "5c381dab6ed388ac485c957835e3fe0d67edaebf00c98163b0666dabab478eea",
    "models/en-es-it-pt.tzf.gz": "7f2dcfcf16abd076769291aff538afa48ae08697c1ec69b90c7b9896f28b2e20",
}
CACHE = Path(os.getenv("TINYASR_CACHE", Path.home() / ".cache/suzent/tinyasr" / REV))


def artifact(name):
    path = CACHE / Path(name).name
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == FILES[name]:
        return path
    url = f"https://raw.githubusercontent.com/dkaraush/tinyasr/{REV}/{name}"
    with urllib.request.urlopen(url, timeout=180) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != FILES[name]:
        raise ValueError(f"Wrong checksum for {name}")
    with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, path)
    return path


def build(out, native=False):
    CACHE.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    for name in FILES:
        if native:
            if name.endswith(".gz"):
                path = artifact(name)
                with gzip.open(path) as src, (out / path.stem).open("wb") as dest:
                    shutil.copyfileobj(src, dest)
            continue
        path = artifact(name)
        if name.endswith(".wasm"):
            wasm = base64.b64encode(path.read_bytes()).decode()
            (out / "runtime.js").write_text(f'const wasm = "{wasm}";')
        else:
            data = gzip.decompress(path.read_bytes())
            with (out / (path.stem + ".js")).open("wb") as script:
                script.write(f"beginAsset({len(data)});\n".encode())
                for offset in range(0, len(data), 98304):
                    chunk = base64.b64encode(data[offset : offset + 98304])
                    script.write(b'writeAsset("' + chunk + b'");\n')
    shutil.copyfile(HERE / "NOTICE.txt", out / "NOTICE.txt")
    if native:
        return
    for file in ("engine.js", "worker.js"):
        shutil.copyfile(HERE / file, out / file)


if __name__ == "__main__":
    build(Path(sys.argv[1]), native="--native" in sys.argv)
