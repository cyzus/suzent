# Mobile dictation

The microphone beside the message field opens a private preview. Stop and
insert to append the transcript to the current draft. Cancel discards it.
Recording is limited to three minutes. The voice conversation button and
desktop transcription service are independent.

Both apps request on-device speech recognition only. If the system recognizer
is unavailable or fails before producing text, wait for “Listening with
TinyASR…” before speaking. Audio from a failed system session is not replayed.
TinyASR uses the phone language for Simplified or Traditional Chinese,
English, Spanish, Italian or Portuguese, defaulting to English for other
locales. It needs a WebView with WebAssembly SIMD support. No audio is sent
to Telegram, a speech service or the paired Suzent server during dictation.

## Building and testing

Gradle and XcodeGen projects call `build.py` with Python 3. The first build
downloads the pinned [TinyASR](https://github.com/dkaraush/tinyasr) WASM,
two model packs and Silero VAD. SHA-256 checks cover cached files as well.
Set `TINYASR_CACHE` to a prepopulated directory for an offline build.
The generated assets occupy about 115 MiB before app compression. See
[NOTICE.txt](NOTICE.txt) for licenses and attribution.

Run from the repository root with Node 22 or newer.

```sh
python3 packages/dictation/build.py /tmp/TinyASR
node packages/dictation/test.mjs /tmp/TinyASR zh-Hans
node packages/dictation/test.mjs /tmp/TinyASR en
```

For a speech test, pass a raw 16 kHz mono signed little-endian PCM16 file
and optionally a phrase to check in the final transcript. Use several seconds
of speech so there is time to produce a partial result.

```sh
ffmpeg -i sample.wav -ar 16000 -ac 1 -f s16le /tmp/sample.pcm
node packages/dictation/test.mjs /tmp/TinyASR zh-Hans /tmp/sample.pcm 语音识别
```

On hardware, check both paths with the network disabled after opening a chat.
On iOS deny Speech Recognition but allow Microphone to exercise TinyASR.
On Android use a device without an installed on-device recognition service.
Check partial updates, final punctuation, draft preservation on cancel, and
microphone release when backgrounding. Measure cold start time, peak memory
and finalization delay on target phones before enabling other platforms.

## Desktop preview

From `frontend/`, run `npm run prepare:dictation` before starting Vite or
building the desktop frontend. This stages the verified models in the ignored
`public/TinyASR/` directory. Clean builds without those resources retain the
existing server-only behavior.

In Voice settings, choose a TinyASR language under Dictation. The selection
stays on this device. Click the composer microphone, speak, then insert the
text or press Escape to discard it. Local mode sends PCM to a dedicated worker
and never uploads it, including when initialization or transcription fails.
Select the configured dictation model to return to server transcription.

### Standalone Chinese microphone test

After preparing desktop assets, run the following from the repository root.

```sh
python3 packages/dictation/preview/generate.py /tmp/Suzent-TinyASR.html
```

Open the generated page in Chrome or Edge. Click 启用麦克风 and grant access,
then use 开始听写 several times. Stop and cancel should mute the existing
track. Click 关闭麦克风 to release it. The page also releases it on page exit.
This permission flow is specific to the standalone preview. The desktop
composer still releases its microphone after each recording.
