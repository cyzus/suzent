import AVFoundation
import Speech
import SwiftUI
import WebKit

struct DictationButton: View {
    @Binding var draft: String
    @State private var presented = false

    var body: some View {
        Button { presented = true } label: {
            Image(systemName: "mic").font(.system(size: 19)).foregroundStyle(Color.suzentMuted)
                .frame(width: 44, height: 44)
        }
        .buttonStyle(.plain).accessibilityLabel("Dictate message")
        .sheet(isPresented: $presented) {
            DictationSheet { text in
                if let last = draft.last, last.isLetter || last.isNumber,
                   let first = text.first, first.isASCII, first.isLetter || first.isNumber {
                    draft.append(" ")
                }
                draft += text
            }
            .presentationDetents([.medium, .large])
        }
    }
}

private struct DictationSheet: View {
    let insert: (String) -> Void
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    @State private var session = DictationSession()

    var body: some View {
        NavigationStack {
            VStack(spacing: 16) {
                Text(session.status).foregroundStyle(.secondary)
                ScrollViewReader { reader in
                    ScrollView {
                        Text(session.text).frame(maxWidth: .infinity, alignment: .leading).id("preview")
                    }.onChange(of: session.text) { reader.scrollTo("preview", anchor: .bottom) }
                }
                if session.listening {
                    Button("Stop dictation") { session.stop() }.buttonStyle(.borderedProminent)
                } else if session.done && !session.text.isEmpty {
                    Button("Insert into draft") {
                        insert(session.text)
                        dismiss()
                    }.buttonStyle(.borderedProminent)
                }
            }
            .padding()
            .background {
                if let browser = session.browser {
                    RecognizerView(browser: browser).frame(width: 1, height: 1).accessibilityHidden(true)
                }
            }
            .navigationTitle("Dictate message").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } } }
        }
        .task { await session.run() }
        .onChange(of: phase) { if phase == .background { session.stop(); dismiss() } }
        .onReceive(NotificationCenter.default.publisher(for: AVAudioSession.interruptionNotification)) { _ in
            session.stop()
        }
        .onDisappear { session.stop() }
    }
}

private struct RecognizerView: UIViewRepresentable {
    let browser: WKWebView
    func makeUIView(context: Context) -> WKWebView { browser }
    func updateUIView(_ view: WKWebView, context: Context) {}
}

@MainActor @Observable private final class DictationSession {
    var text = ""
    var status: LocalizedStringKey = "Preparing dictation…"
    var browser: WKWebView?
    var listening = false
    var done = false
    private var endCapture: (() -> Void)?
    private var stopped = false
    private enum Failure: Error { case unavailable }

    func stop() {
        stopped = true
        if listening { status = "Finishing dictation…" }
        listening = false
        endCapture?()
        endCapture = nil
    }

    func run() async {
        guard await AVAudioApplication.requestRecordPermission() else {
            status = "Allow microphone access in Settings to use voice."
            return
        }
        let audio = AVAudioSession.sharedInstance()
        defer {
            stop()
            browser?.stopLoading()
            browser = nil
            try? audio.setActive(false, options: .notifyOthersOnDeactivation)
            done = true
        }
        do {
            try Task.checkCancellation()
            try audio.setCategory(.record, mode: .measurement)
            try audio.setActive(true)
            if let recognizer = SFSpeechRecognizer(), recognizer.supportsOnDeviceRecognition,
               recognizer.isAvailable, await authorized() {
                try Task.checkCancellation()
                try? await system(recognizer)
            }
            try Task.checkCancellation()
            if text.isEmpty && !stopped { try await offline() }
            stop()
            status = text.isEmpty ? "No speech detected" : "Review your transcript"
        } catch {
            stop()
            status = "Dictation interrupted"
        }
    }

    private func authorized() async -> Bool {
        await withCheckedContinuation { continuation in
            SFSpeechRecognizer.requestAuthorization { @Sendable value in continuation.resume(returning: value == .authorized) }
        }
    }

    private func capture() throws -> AsyncStream<Data> {
        guard !stopped else { throw Failure.unavailable }
        let engine = AVAudioEngine()
        let input = engine.inputNode.outputFormat(forBus: 0)
        guard input.sampleRate > 0, input.channelCount > 0 else { throw Failure.unavailable }
        let (stream, sink) = AsyncStream<Data>.makeStream()
        let converter = try VoiceCapture(input: input, rate: 16000, continuation: sink)
        engine.inputNode.installTap(onBus: 0, bufferSize: 2048, format: nil) { @Sendable buffer, _ in
            converter.capture(buffer)
        }
        try engine.start()
        listening = true
        let timer = Task {
            try await Task.sleep(for: .seconds(180))
            stop()
        }
        endCapture = {
            timer.cancel()
            engine.stop()
            engine.inputNode.removeTap(onBus: 0)
            sink.finish()
        }
        return stream
    }

    private func system(_ recognizer: SFSpeechRecognizer) async throws {
        let request = SFSpeechAudioBufferRecognitionRequest()
        request.requiresOnDeviceRecognition = true
        request.shouldReportPartialResults = true
        let (updates, sink) = AsyncThrowingStream<String, Error>.makeStream()
        let task = recognizer.recognitionTask(with: request) { @Sendable result, error in
            if let result {
                sink.yield(result.bestTranscription.formattedString)
                if result.isFinal { sink.finish() }
            }
            if let error { sink.finish(throwing: error) }
        }
        defer { task.cancel() }
        guard let format = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true)
        else { throw Failure.unavailable }
        let stream = try capture()
        status = "Listening on device…"
        let feed = Task {
            for await data in stream {
                let count = AVAudioFrameCount(data.count / 2)
                guard let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: count),
                      let samples = buffer.int16ChannelData?[0] else { continue }
                buffer.frameLength = count
                data.copyBytes(to: UnsafeMutableRawBufferPointer(start: samples, count: data.count))
                request.append(buffer)
            }
            request.endAudio()
            try await Task.sleep(for: .seconds(5))
            sink.finish()
        }
        defer {
            feed.cancel()
            endCapture?()
            endCapture = nil
            listening = false
        }
        for try await value in updates { text = value.trimmingCharacters(in: .whitespacesAndNewlines) }
    }

    private func offline() async throws {
        status = "Loading offline model…"
        let language = Locale.preferredLanguages.first ?? "en"
        let code = language.components(separatedBy: "-")[0]
        let lang = code == "zh" ? (language.contains("Hant") ? "zh-Hant" : "zh-Hans")
            : (["es", "it", "pt"].contains(code) ? code : "en")
        guard let root = Bundle.main.resourceURL?.appendingPathComponent("TinyASR") else {
            throw Failure.unavailable
        }
        let view = WKWebView()
        browser = view
        let engine = try String(contentsOf: root.appendingPathComponent("engine.js"), encoding: .utf8)
        _ = try await evaluate("\(engine)\nstartMobile('\(lang)')", in: view)
        let deadline = ContinuousClock.now + .seconds(60)
        let model = code == "zh" ? "zh.tzf" : "en-es-it-pt.tzf"
        for name in ["tinyasr.wasm", "silero_vad.onnx", model, "ready"] {
            while try await evaluate("state", in: view) == "loading" {
                guard ContinuousClock.now < deadline else { throw Failure.unavailable }
                try await Task.sleep(for: .milliseconds(25))
            }
            guard try await evaluate("state", in: view) == name else { throw Failure.unavailable }
            if name == "ready" { break }
            let data = try Data(contentsOf: root.appendingPathComponent(name), options: .mappedIfSafe)
            _ = try await evaluate("beginAsset(\(data.count))", in: view)
            let size = 256 * 1024
            for offset in stride(from: 0, to: data.count, by: size) {
                try Task.checkCancellation()
                let chunk = data[offset..<min(offset + size, data.count)].base64EncodedString()
                _ = try await evaluate("writeAsset('\(chunk)')", in: view)
            }
            _ = try await evaluate("finishAsset()", in: view)
        }
        try Task.checkCancellation()
        let stream = try capture()
        status = "Listening with TinyASR…"
        for await data in stream {
            try Task.checkCancellation()
            text = try await evaluate("push('\(data.base64EncodedString())')", in: view)
        }
        try Task.checkCancellation()
        text = try await evaluate("finish()", in: view)
    }

    private func evaluate(_ script: String, in view: WKWebView) async throws -> String {
        try await withCheckedThrowingContinuation { continuation in
            view.evaluateJavaScript(script) { value, error in
                if let text = value as? String { continuation.resume(returning: text) }
                else { continuation.resume(throwing: error ?? Failure.unavailable) }
            }
        }
    }
}
