import AVFoundation
import Speech
import SwiftUI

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
    @State private var offlineAttempt = 0

    var body: some View {
        NavigationStack {
            VStack(spacing: 16) {
                Text(session.status).foregroundStyle(.secondary)
                if let pack = session.missing {
                    DictationPacks(requested: pack) {
                        session = DictationSession()
                        offlineAttempt += 1
                    }
                }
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
            .navigationTitle("Dictate message").navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } } }
        }
        .task(id: offlineAttempt) { await session.run(offlineOnly: offlineAttempt > 0) }
        .onChange(of: phase) { if phase == .background { session.stop(); dismiss() } }
        .onReceive(NotificationCenter.default.publisher(for: AVAudioSession.interruptionNotification)) { _ in
            session.stop()
        }
        .onDisappear { session.stop() }
    }
}

@MainActor @Observable private final class DictationSession {
    var text = ""
    var status: LocalizedStringKey = "Preparing dictation…"
    var listening = false
    var done = false
    var missing: DictationPack?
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

    func run(offlineOnly: Bool) async {
        guard await AVAudioApplication.requestRecordPermission() else {
            status = "Allow microphone access in Settings to use voice."
            return
        }
        let audio = AVAudioSession.sharedInstance()
        defer {
            stop()
            try? audio.setActive(false, options: .notifyOthersOnDeactivation)
            done = true
        }
        do {
            try Task.checkCancellation()
            try audio.setCategory(.record, mode: .measurement)
            try audio.setActive(true)
            if !offlineOnly, let recognizer = SFSpeechRecognizer(), recognizer.supportsOnDeviceRecognition,
               recognizer.isAvailable, await authorized() {
                try Task.checkCancellation()
                try? await system(recognizer)
            }
            try Task.checkCancellation()
            if text.isEmpty && !stopped { try await offline() }
            stop()
            if missing != nil { return }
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
        let pack: DictationPack = code == "zh" ? .chinese : .western
        guard pack.installed else {
            missing = pack
            status = "Download a language pack to dictate offline."
            return
        }
        let recognizer = NativeDictation()
        try await recognizer.open(lang)
        try Task.checkCancellation()
        let stream = try capture()
        status = "Listening with TinyASR…"
        for await data in stream {
            try Task.checkCancellation()
            text = try await recognizer.step(data)
        }
        try Task.checkCancellation()
        text = try await recognizer.step(nil)
    }
}

// The actor keeps model loading and decoding off the main actor and serializes
// access to Rust's borrowed UTF-8 output, including during cancellation.
private actor NativeDictation {
    private enum Failure: Error { case unavailable }

    private final class Handle {
        let pointer: OpaquePointer
        init(_ pointer: OpaquePointer) { self.pointer = pointer }
        deinit { suzent_asr_close(pointer) }
    }
    private var handle: Handle?

    func open(_ language: String) throws {
        let pack: DictationPack = language.hasPrefix("zh") ? .chinese : .western
        let modelURL = DictationPack.file(pack.rawValue)
        let vadURL = DictationPack.file(DictationPack.vad)
        let model = try Data(contentsOf: modelURL, options: .mappedIfSafe)
        let vad = try Data(contentsOf: vadURL, options: .mappedIfSafe)
        let result = model.withUnsafeBytes { (m: UnsafeRawBufferPointer) in
            vad.withUnsafeBytes { (v: UnsafeRawBufferPointer) in
                suzent_asr_open(m.bindMemory(to: UInt8.self).baseAddress, m.count,
                                v.bindMemory(to: UInt8.self).baseAddress, v.count, language)
            }
        }
        guard let result else { throw Failure.unavailable }
        handle = Handle(result)
    }

    func step(_ pcm: Data?) throws -> String {
        guard let handle else { throw Failure.unavailable }
        let result: UnsafePointer<CChar>?
        if let pcm {
            result = pcm.withUnsafeBytes { (bytes: UnsafeRawBufferPointer) in
                suzent_asr_step(handle.pointer, bytes.bindMemory(to: UInt8.self).baseAddress, bytes.count)
            }
        } else {
            result = suzent_asr_step(handle.pointer, nil, 0)
        }
        guard let result else { throw Failure.unavailable }
        return String(cString: result)
    }
}
