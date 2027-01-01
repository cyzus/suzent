import AVFoundation
import Speech
import SwiftUI

enum RecognitionMode: String, CaseIterable {
    case automatic, system, tinyASR
    static let key = "dictation.recognition"
}

@MainActor @Observable final class HoldDictation {
    fileprivate var session: DictationSession?
    var armed = false
    var released = false
    var notice: LocalizedStringKey?
    var missing: DictationPack?

    var active: Bool { session != nil }

    func preview(_ draft: String) -> String {
        guard let text = session?.text.trimmingCharacters(in: .whitespacesAndNewlines), !text.isEmpty else { return draft }
        if let last = draft.last, last.isLetter || last.isNumber,
           let first = text.first, first.isASCII, first.isLetter || first.isNumber {
            return draft + " " + text
        }
        return draft + text
    }

    func cancel() {
        session?.stop()
        session = nil
        released = false
        armed = false
        notice = nil
    }
}

struct DictationHint: View {
    let hold: HoldDictation

    var body: some View {
        Group {
            if hold.armed {
                Text("Release to cancel").foregroundStyle(Color.red)
            } else if hold.released {
                Text("Finishing dictation…")
            } else if let session = hold.session {
                HStack {
                    Text(session.status)
                    Spacer()
                    Text("Slide up to cancel")
                }
            } else if let notice = hold.notice {
                Text(notice).task {
                    try? await Task.sleep(for: .seconds(4))
                    if !Task.isCancelled { hold.notice = nil }
                }
            }
        }
        .font(.caption).foregroundStyle(Color.suzentMuted).padding(.horizontal, 12)
    }
}

struct DictationButton: View {
    let hold: HoldDictation
    @Binding var draft: String
    @AppStorage(RecognitionMode.key) private var mode: RecognitionMode = .automatic
    @Environment(\.scenePhase) private var phase
    @GestureState private var touching = false
    @State private var tracking = false

    var body: some View {
        Image(systemName: hold.active ? "mic.fill" : "mic")
            .font(.system(size: 19))
            .foregroundStyle(hold.armed ? Color.red : hold.active ? Color.suzentLink : Color.suzentMuted)
            .frame(width: 44, height: 44)
            .background(hold.active ? (hold.armed ? Color.red : Color.suzentLink).opacity(0.12) : Color.clear, in: Circle())
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 0, coordinateSpace: .global)
                .updating($touching) { _, state, _ in state = true }
                .onChanged { value in
                    if !tracking && !hold.active {
                        tracking = true
                        begin()
                    }
                    if tracking { hold.armed = value.translation.height <= -64 }
                }
                .onEnded { value in
                    guard tracking else { return }
                    tracking = false
                    if value.translation.height <= -64 { hold.cancel() }
                    else { release() }
                })
            .onChange(of: touching) {
                if !touching && tracking { tracking = false; hold.cancel() }
            }
            .accessibilityLabel("Hold to dictate")
            .accessibilityAddTraits(.isButton)
            .accessibilityAction { if hold.active { release() } else { begin() } }
            .suzentFeedback(trigger: hold.active) { _, active in active ? .impact(weight: .light) : nil }
            .task(id: hold.session.map { ObjectIdentifier($0) }) {
                guard let session = hold.session else { return }
                await session.run(mode: mode)
                guard !Task.isCancelled, hold.session === session else { return }
                if hold.released { finish(session) }
            }
            .sheet(isPresented: Binding(get: { hold.missing != nil }, set: { if !$0 { hold.missing = nil } })) {
                if let pack = hold.missing {
                    NavigationStack {
                        Form {
                            Text("Download a language pack to dictate offline.")
                            DictationPacks(requested: pack) {
                                hold.missing = nil
                                hold.notice = "Hold to dictate"
                            }
                        }
                        .toolbar { Button("Cancel") { hold.missing = nil } }
                    }.presentationDetents([.medium, .large])
                }
            }
            .onChange(of: phase) { if phase == .background { cancel() } }
            .onReceive(NotificationCenter.default.publisher(for: AVAudioSession.interruptionNotification)) { _ in cancel() }
            .onDisappear { cancel(); hold.missing = nil }
    }

    private func begin() {
        hold.notice = nil
        hold.session = DictationSession()
    }

    private func release() {
        guard let session = hold.session else { return }
        hold.armed = false
        hold.released = true
        session.stop()
        if session.done { finish(session) }
    }

    private func finish(_ session: DictationSession) {
        let result = hold.preview(draft)
        hold.cancel()
        if let pack = session.missing { hold.missing = pack }
        else if result != draft { draft = result }
        else { hold.notice = session.status }
    }

    private func cancel() {
        tracking = false
        hold.cancel()
    }
}

struct DictationOverlay: View {
    let hold: HoldDictation
    @State private var started = Date()
    @State private var transcriptHeight: CGFloat = 0
    @Environment(\.verticalSizeClass) private var sizeClass

    private var accent: Color { hold.armed ? .red : .suzentText }
    private var compact: Bool { sizeClass == .compact }
    private var gap: CGFloat { compact ? 8 : 20 }

    var body: some View {
        GeometryReader { bounds in
            if let session = hold.session {
                let shape = RoundedRectangle(cornerRadius: MobileRadius.card)
                VStack(spacing: gap) {
                    HStack {
                        Image(systemName: "mic.fill").foregroundStyle(accent)
                        Text(session.listening ? session.status : "Dictation")
                        Spacer()
                        Text(started, style: .timer).monospacedDigit()
                    }
                    .foregroundStyle(Color.suzentMuted).font(.subheadline.weight(.medium))
                    transcript(session, limit: bounds.size.height * 0.55)
                    guidance(session)
                }
                .padding(.horizontal, 20).padding(.vertical, gap)
                .background(Color.suzentSurface, in: shape)
                .overlay(shape.stroke(hold.armed ? accent : Color.suzentHairline, lineWidth: 1))
                .shadow(color: Color.suzentShadow.opacity(0.12), radius: 8, y: 2)
                .frame(maxWidth: 600)
                .padding(.horizontal, 12).padding(.vertical, 10)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottom)
                .animation(.easeOut(duration: 0.15), value: hold.armed)
                .suzentFeedback(.selection, trigger: hold.armed)
            }
        }
        .background(Color.black.opacity(0.38).ignoresSafeArea())
        .allowsHitTesting(false)
    }

    private func transcript(_ session: DictationSession, limit: CGFloat) -> some View {
        let content = Group {
            if session.text.isEmpty {
                Text(session.listening ? "Speak now…" : session.status).foregroundStyle(Color.suzentMuted)
            } else {
                Text(verbatim: session.text).foregroundStyle(hold.armed ? Color.suzentMuted : Color.suzentText)
            }
        }
        .font(compact ? .title3 : .title2).fontWeight(.medium).lineSpacing(6)
        .frame(maxWidth: .infinity, alignment: .leading)
        .fixedSize(horizontal: false, vertical: true)

        return ScrollViewReader { reader in
            ScrollView {
                content
                    .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { transcriptHeight = $0 }
                    .id("transcript")
            }
            .frame(height: min(limit, max(compact ? 32 : 94, transcriptHeight)))
            .onChange(of: session.text) { reader.scrollTo("transcript", anchor: .bottom) }
            .onChange(of: transcriptHeight) { reader.scrollTo("transcript", anchor: .bottom) }
        }
    }

    private func guidance(_ session: DictationSession) -> some View {
        VStack(spacing: 3) {
            Text(hold.armed ? LocalizedStringKey("Release to cancel") : "Release to insert")
                .font(.headline).foregroundStyle(accent)
            HStack(spacing: 4) {
                Image(systemName: hold.armed ? "chevron.down" : "chevron.up")
                Text(hold.armed ? LocalizedStringKey("Slide back to keep dictating") : "Slide up to cancel")
            }
            .font(.subheadline).foregroundStyle(Color.suzentMuted)
            HStack(spacing: 3) {
                ForEach(session.levels.indices, id: \.self) { index in
                    let level = session.levels[index]
                    Capsule().fill(accent.opacity(0.4 + level * 0.6))
                        .frame(maxWidth: 4)
                        .frame(height: 4 + CGFloat(level) * (compact ? 16 : 36))
                }
            }
            .frame(height: compact ? 22 : 42)
            .padding(.top, gap)
        }
        .padding(.vertical, compact ? 6 : 14)
        .frame(maxWidth: .infinity)
        .background(accent.opacity(hold.armed ? 0.1 : 0.05), in: RoundedRectangle(cornerRadius: MobileRadius.control))
    }
}

@MainActor @Observable private final class DictationSession {
    var levels = Array(repeating: 0.0, count: 43)
    private var lastMeter = ContinuousClock.now

    private func meter(_ data: Data) {
        guard lastMeter.duration(to: .now) >= .milliseconds(70) else { return }
        lastMeter = .now
        levels.removeFirst()
        levels.append(VoiceCapture.level(data))
    }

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

    func run(mode: RecognitionMode) async {
        defer { done = true }
        guard await AVAudioApplication.requestRecordPermission() else {
            status = "Allow microphone access in Settings to use voice."
            return
        }
        guard !stopped, !Task.isCancelled else {
            status = "Hold to dictate"
            return
        }
        let audio = AVAudioSession.sharedInstance()
        defer {
            stop()
            try? audio.setActive(false, options: .notifyOthersOnDeactivation)
        }
        do {
            try Task.checkCancellation()
            try audio.setCategory(.record, mode: .measurement)
            try audio.setActive(true)
            if mode != .tinyASR, let recognizer = SFSpeechRecognizer(), recognizer.supportsOnDeviceRecognition,
               recognizer.isAvailable, await authorized() {
                try Task.checkCancellation()
                if !stopped { try? await system(recognizer) }
            }
            try Task.checkCancellation()
            if text.isEmpty && !stopped {
                guard mode != .system else {
                    status = "System recognition unavailable. Try Automatic or TinyASR."
                    return
                }
                try await offline()
            }
            stop()
            if missing != nil { return }
            status = text.isEmpty ? "No speech detected" : "Release to insert"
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
                meter(data)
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
        let stream = try capture()
        status = "Listening with TinyASR…"
        try await recognizer.open(lang)
        try Task.checkCancellation()
        for await data in stream {
            try Task.checkCancellation()
            meter(data)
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
