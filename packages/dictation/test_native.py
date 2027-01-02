"""Exercise the same C ABI as Swift with silence or an optional PCM16LE recording."""

import ctypes as c
import json
from pathlib import Path
import sys
import time


def run_stream(library, root, language, recording=None, expected=""):
    lib = c.CDLL(library)
    lib.suzent_asr_open.argtypes = [
        c.c_char_p,
        c.c_size_t,
        c.c_char_p,
        c.c_size_t,
        c.c_char_p,
    ]
    lib.suzent_asr_open.restype = c.c_void_p
    lib.suzent_asr_step.argtypes = [c.c_void_p, c.c_char_p, c.c_size_t]
    lib.suzent_asr_step.restype = c.c_char_p
    lib.suzent_asr_close.argtypes = [c.c_void_p]
    lib.suzent_asr_close.restype = None
    catalog = json.loads(
        Path(__file__).with_name("catalog.json").read_text(encoding="utf-8")
    )
    pack = catalog["languages"][language]
    model = (Path(root) / f"{pack}.tzf").read_bytes()
    vad = (Path(root) / "silero_vad.onnx").read_bytes()
    pcm = Path(recording).read_bytes() if recording else bytes(32000)
    assert len(pcm) % 2 == 0
    for cancel in (True, False):
        start = time.monotonic()
        handle = lib.suzent_asr_open(
            model, len(model), vad, len(vad), language.encode()
        )
        assert handle
        ready = time.monotonic()
        try:
            if cancel:
                assert lib.suzent_asr_step(handle, pcm, min(320, len(pcm))) is not None
                continue
            live = False
            previous = b""
            for pos in range(0, len(pcm), 3200):
                chunk = pcm[pos : pos + 3200]
                text = lib.suzent_asr_step(handle, chunk, len(chunk))
                assert text is not None
                if text != previous:
                    print("partial", text.decode())
                    previous = text
                live |= bool(text)
            final = lib.suzent_asr_step(handle, None, 0)
            assert final is not None
            print(
                language,
                final.decode(),
                f"load {ready - start:.3f}s, decode {time.monotonic() - ready:.3f}s, audio {len(pcm) / 32000:.3f}s",
            )
            assert live == bool(recording)
            assert bool(final) == bool(recording)
            assert expected in final.decode()
            assert lib.suzent_asr_step(handle, None, 0) is None
        finally:
            lib.suzent_asr_close(handle)


if __name__ == "__main__":
    run_stream(*sys.argv[1:])
