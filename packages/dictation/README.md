# Native dictation

The microphone beside the message field starts a dictation preview. Stop to
insert text into the draft, or cancel to discard. Recordings are limited to
three minutes. Voice conversations keep their own microphone controls.

## Mobile

iOS and Android try on-device system recognition first. If it is unavailable
or cannot start, wait for “Listening with TinyASR…” before speaking. Audio
from a failed system session is not replayed. The phone locale selects
Simplified or Traditional Chinese, Spanish, Italian, Portuguese or English
(the default for other locales).

The Swift actor calls a C ABI in a static Rust library. Kotlin calls JNI in
a shared library for the device ABI. Both stream mono PCM16LE at 16 kHz
on background threads. Each recording owns its decoder, model and transcript.
A final flush revises the last partial result. Cancelling drops the session.

Gradle downloads the four JNI libraries during preBuild. XcodeGen stages the
static XCFramework in apps/ios/Vendor before project generation. Regenerate the
project after updating the pins. Xcode bundles the models at build time.
Both builds need Python 3.9+ and network access on the first run.

## Desktop

Run `npm run prepare:dictation` in `frontend/` on the target desktop OS and
architecture before starting or packaging Electron. This stages the Rust
helper and models in the ignored `apps/desktop/resources/TinyASR/` directory.
Without this step the default build keeps the configured transcription service.

In Voice settings choose a TinyASR language under Dictation. The selection
stays on this computer. Local mode uses an isolated process per recording,
with PCM on stdin and partial and final transcripts on stdout. Audio never
goes to the server, including on failure. Switch back to the configured model
to use the server again.

## Publishing and updating

Only the [TinyASR workflow](../../.github/workflows/tinyasr.yml) builds Rust.
Push a fresh `tinyasr-v*` tag at the reviewed source commit. After all targets
pass, the workflow creates a GitHub prerelease. Verify the release assets
against the workflow log, copy SHA256SUMS here and update TAG in build.py.
Desktop targets are Windows x64 and Linux and macOS on x64 and arm64.
iOS supports arm64 devices and arm64 and x64 simulators.

The application build verifies SHA-256 for both downloads and cache hits.
The [TinyASR](https://github.com/dkaraush/tinyasr) model archives and Silero
VAD are pinned separately from the platform binaries. Set TINYASR_CACHE to
override the archive cache. The models occupy about 85 MiB uncompressed.
See [NOTICE.txt](NOTICE.txt).

## Tests

After preparing desktop dictation, run `npm test` in apps/desktop.
Set SUZENT_TEST_PCM to a raw 16 kHz mono PCM16LE Chinese recording and
SUZENT_TEST_PHRASE to a phrase expected in the final transcript to test speech.
The default test covers silence and a short final frame.

On hardware test both paths offline after opening a chat. Deny Speech
Recognition but allow Microphone on iOS, or use Android without an installed
on-device speech service. Check preview revisions, final punctuation, draft
preservation on cancel, microphone release on backgrounding and cold start time.
