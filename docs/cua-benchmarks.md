# Desktop benchmarks

From the repository root use the project Python environment, Pillow and Playwright (`python -m playwright install chromium`). Set `PYTHONPATH=src` (`$env:PYTHONPATH="$pwd/src"` on PowerShell). Use the same machine, revision and browser for comparisons, recording any changes. These are manual scripts, not CI jobs.

## Offline

`python scripts/benchmark_cua_local.py --task all > results.json`

Choose `l1` for warmed temporary chat reads (0/10/50/150 MiB nominal synthetic text, 5 full reads vs 20 permission checks) and synthetic gradient PNG decoding, resizing and JPEG/thumbnail production. Allow several GB of free RAM and temporary space. `canvas` runs 20 deterministic trials per scenario in headless Chromium. The real reactive loop sees browser screenshots but a deterministic pixel selector and Playwright input replace the model and native driver. A static target and a changing background should result in hits; a moved or covered target must not receive a click. Use `--strict` to fail on incorrect results; reporting mode permits pre-fix comparisons. Compare `correct`, `hits` and `clicks` before comparing p50 and nearest-rank p95 milliseconds. No model calls or real desktop capture.

## Opt-in model run (A1 Cups only)

Obtain [MiniSkydive](https://github.com/MiG-NJU/MiniSkydive) separately; tested with commit `55382bfa4b0734debf00c2dde039a44ac342f878`. Use only trusted local Arena files. The browser is offline but the selected provider receives the game prompt and images. Calls can cost money. Use an enabled vision model supporting structured responses and a new output directory outside the repo:

```sh
python scripts/benchmark_arena.py /path/to/MiniSkydive/skydive-arena --task A1 --model PROVIDER/MODEL --allow-model --interval-ms 210 --max-calls 60 --seconds 390 --out /tmp/arena-new-run
```

The interval is a delay after capture, not guaranteed FPS. Budgets limit decision iterations and inference time, not billing or browser setup/export. If exhausted early, results may not be available. `calls.json` records completed decisions, seconds and reported tokens. `export.json` is the official browser export; `final.png` is the result screen. Do not commit outputs. Only the visible setup prompt, screenshots and recent keys inform decisions. This is a model adapter, not native Windows control, Live, or the complete Suzent planner.

Historical single-run reference (before CLI packaging): GPT-6.1 Terra via ChatGPT, Agent ladder A1-official-v1, 1280×800, default settings: 45/1000, 1 correct, 8 wrong, 1 timeout, 26 requests. Not an aggregate score or a regression threshold.
