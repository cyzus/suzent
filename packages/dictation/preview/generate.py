"""Bundle the standalone Chinese microphone test page with local assets."""

import html
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parents[2] / "frontend" / "public"
MODELS = PUBLIC / "TinyASR"


def generate(output: Path) -> None:
    files = [
        MODELS / "runtime.js",
        MODELS / "engine.js",
        MODELS / "zh.tzf.js",
        MODELS / "silero_vad.onnx.js",
        PUBLIC / "voice-capture-worklet.js",
    ]
    tags = [
        f'<script type="text/plain" data-src="{file.name}">{file.read_text(encoding="utf-8")}</script>'
        for file in files
    ]
    worker = (MODELS / "worker.js").read_text(encoding="utf-8")
    tags.append(f'<script type="text/plain" id="worker">{worker}</script>')
    notice = html.escape((MODELS / "NOTICE.txt").read_text(encoding="utf-8"))
    template = (HERE / "zh-CN.html").read_text(encoding="utf-8")
    page = template.replace("%%notice%%", notice).replace("%%scripts%%", "".join(tags))
    output.write_text(page, encoding="utf-8")


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
