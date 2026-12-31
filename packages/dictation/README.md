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

Use stable Rust via rustup, Python 3 and Git. The Gradle and XcodeGen
projects run `native_build.py`. Provision the targets for the platform first.

```sh
# Android
sdkmanager 'ndk;28.2.13676358'
rustup target add aarch64-linux-android thumbv7neon-linux-androideabi x86_64-linux-android i686-linux-android

# iOS on macOS
rustup target add aarch64-apple-ios aarch64-apple-ios-sim x86_64-apple-ios
```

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

## Models and tests

The first build fetches the pinned Apache-licensed [TinyASR](https://github.com/dkaraush/tinyasr)
sources, two model packs and Silero VAD. Downloaded and cached model archives
are checked against SHA-256. Set `TINYASR_CACHE` to override the archive cache.
The models occupy about 85 MiB uncompressed. See [NOTICE.txt](NOTICE.txt).

Run the following host checks from the repository root on Linux. On macOS
use the .dylib instead of .so. The optional speech test takes raw mono
16 kHz PCM16LE and a phrase expected in the final transcript.

```sh
python3 packages/dictation/native_build.py host /tmp/TinyASR
cd packages/dictation/native
cargo test --release --locked
cargo build --release --locked
python3 ../test_native.py target/release/libsuzent_dictation.so /tmp/TinyASR en
python3 ../test_native.py target/release/libsuzent_dictation.so /tmp/TinyASR zh-Hans /tmp/sample.pcm 语音识别
```

On hardware test both paths offline after opening a chat. Deny Speech
Recognition but allow Microphone on iOS, or use Android without an installed
on-device speech service. Check preview revisions, final punctuation, draft
preservation on cancel, microphone release on backgrounding and cold start time.
