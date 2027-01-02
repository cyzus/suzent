import AVFoundation
import Speech
import SwiftUI

enum RecognitionMode: String, CaseIterable {
    case automatic, system, tinyASR
    static let key = "dictation.recognition"
}

@MainActor @Observable final class HoldDictation {
    fileprivate var session: DictationSession?
    enum Action: Equatable { case send, edit, cancel }
    var action: Action = .send
    var field = false

    func slide(_ dx: CGFloat) {
        guard active, !released else { return }
        if dx <= -46 { action = .cancel }
        else if dx >= 46 { action = .edit }
        else if abs(dx) <= 32 || (dx < 0 && action == .edit) || (dx > 0 && action == .cancel) {
            action = .send
        }
    }
    var released = false
    var notice: LocalizedStringKey?
    var missing: DictationPack?

    var active: Bool { session != nil }

    func appending(_ text: String, to draft: String) -> String {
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
        notice = nil
    }
}

struct DictationHint: View {
    let hold: HoldDictation

    var body: some View {
        Group {
            if hold.released {
                Text("Finishing dictation…")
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
    let onTap: (() -> Void)?
    let onResult: (String, Bool) -> Void
    @State private var pending: Task<Void, Never>?
    @AppStorage(RecognitionMode.key) private var mode: RecognitionMode = .automatic
    @Environment(\.scenePhase) private var phase
    @GestureState private var touching = false
    @State private var tracking = false

    var body: some View {
        Group {
            if onTap != nil {
                Text("Tap to type · Hold to talk").font(.subheadline).lineLimit(1).minimumScaleFactor(0.8)
                    .frame(maxWidth: .infinity, minHeight: 44)
            } else {
                Image(systemName: "mic").font(.system(size: 19)).frame(width: 44, height: 44)
            }
        }
            .foregroundStyle(Color.suzentMuted)
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 0, coordinateSpace: .global)
                .updating($touching) { _, state, _ in state = true }
                .onChanged { value in
                    if !tracking && !hold.active {
                        tracking = true
                        if onTap == nil { begin() }
                        else {
                            pending = Task { @MainActor in
                                try? await Task.sleep(for: .milliseconds(300))
                                if !Task.isCancelled && tracking { begin() }
                            }
                        }
                    }
                    guard tracking else { return }
                    if !hold.active && hypot(value.translation.width, value.translation.height) > 12 {
                        pending?.cancel()
                        pending = nil
                    }
                    hold.slide(value.translation.width)
                }
                .onEnded { value in
                    guard tracking else { return }
                    tracking = false
                    let tapped = pending != nil && !hold.active
                    pending?.cancel()
                    pending = nil
                    if tapped { onTap?(); return }
                    hold.slide(value.translation.width)
                    if hold.action == .cancel { cancel() }
                    else { release() }
                })
            .onChange(of: touching) {
                if !touching && tracking { cancel() }
            }
            .accessibilityLabel("Hold to dictate")
            .accessibilityAddTraits(.isButton)
            .accessibilityAction { if hold.active { release() } else if let onTap { onTap() } else { begin() } }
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
        hold.field = onTap != nil
        hold.action = .send
        hold.session = DictationSession()
    }

    private func release() {
        guard let session = hold.session else { return }
        hold.released = true
        session.stop()
        if session.done { finish(session) }
    }

    private func finish(_ session: DictationSession) {
        let result = session.text.trimmingCharacters(in: .whitespacesAndNewlines)
        hold.cancel()
        if let pack = session.missing { hold.missing = pack }
        else if !result.isEmpty { onResult(result, hold.action == .send && session.finalized) }
        else { hold.notice = session.status }
    }

    private func cancel() {
        pending?.cancel()
        pending = nil
        tracking = false
        hold.cancel()
    }
}

struct DictationOverlay: View {
    let hold: HoldDictation
    @State private var started = Date()
    @State private var transcriptHeight: CGFloat = 0
    @Environment(\.verticalSizeClass) private var sizeClass

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    private var compact: Bool { sizeClass == .compact }
    private let ink = Color(uiColor: .suzentAdaptive(light: 0x303035, dark: 0xE4E4E7))
    private let paper = Color(uiColor: .suzentAdaptive(light: 0xF6F6F7, dark: 0x18181B))
    private let selected = Color(uiColor: .suzentAdaptive(light: 0xDCDCE0, dark: 0x414148))
    private let surface = Color(uiColor: .suzentAdaptive(light: 0xFFFFFF, dark: 0x29292E))
    private let cancelFill = Color(uiColor: .suzentAdaptive(light: 0xF9E0DF, dark: 0x592F34))
    private let cancelInk = Color(uiColor: .suzentAdaptive(light: 0x992C2B, dark: 0xFFCECA))

    var body: some View {
        GeometryReader { bounds in
            if let session = hold.session {
                VStack(spacing: 0) {
                    Spacer(minLength: 0)
                    HStack(spacing: 6) {
                        GreetingCube(engaged: false).frame(width: 34, height: 34)
                        Text(started, style: .timer).monospacedDigit().fixedSize()
                    }
                    .foregroundStyle(Color.suzentMuted).font(.subheadline)
                    transcript(session, limit: max(32, bounds.size.height - (compact ? 192 : 320)))
                        .frame(maxWidth: 550).padding(.horizontal, 24).padding(.top, compact ? 4 : 16)
                    Spacer(minLength: 0)
                    guidance(session)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .suzentFeedback(.selection, trigger: hold.action)
            }
        }
        .background(paper.opacity(0.98).ignoresSafeArea())
        .allowsHitTesting(false)
    }

    private func transcript(_ session: DictationSession, limit: CGFloat) -> some View {
        let content = Group {
            if session.text.isEmpty {
                Text(session.listening ? "Speak now…" : session.status).foregroundStyle(Color.suzentMuted)
            } else {
                Text(verbatim: session.text).foregroundStyle(ink)
            }
        }
        .font(compact ? .title3 : .system(size: 24)).fontWeight(.medium).lineSpacing(6)
        .frame(maxWidth: .infinity, alignment: .leading)
        .fixedSize(horizontal: false, vertical: true)

        return ScrollViewReader { reader in
            ScrollView {
                content
                    .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { transcriptHeight = $0 }
                    .id("transcript")
            }
            .frame(height: min(limit, max(compact ? 32 : 140, transcriptHeight)))
            .onChange(of: session.text) { reader.scrollTo("transcript", anchor: .bottom) }
            .onChange(of: transcriptHeight) { reader.scrollTo("transcript", anchor: .bottom) }
        }
    }

    private func target(_ action: HoldDictation.Action) -> some View {
        let edit = action == .edit
        let active = hold.action == action
        let diameter: CGFloat = compact ? 52 : 72
        return VStack(spacing: 3) {
            Image(systemName: edit ? "pencil" : "xmark").font(.system(size: 19))
            if !compact { Text(edit ? LocalizedStringKey("Edit") : "Cancel").font(.caption) }
        }
        .frame(width: diameter, height: diameter)
        .foregroundStyle(active && !edit ? cancelInk : ink)
        .background(active ? (edit ? selected : cancelFill) : surface, in: Circle())
        .overlay(Circle().stroke(Color.suzentHairline, lineWidth: 1))
        .scaleEffect(active && !reduceMotion ? 1.1 : 1)
    }

    private var releaseLabel: LocalizedStringKey {
        switch hold.action {
        case .send: "Release to send"
        case .cancel: "Release to cancel"
        case .edit: "Release to edit"
        }
    }

    private func guidance(_ session: DictationSession) -> some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                target(.cancel)
                HStack(spacing: 3) {
                    ForEach(0..<19, id: \.self) { index in
                        let level = session.levels[index + 24]
                        Capsule().fill(Color.suzentMuted)
                            .frame(maxWidth: 4)
                            .frame(height: 3 + CGFloat(level) * 32)
                            .animation(reduceMotion ? nil : .linear(duration: 0.07), value: level)
                    }
                }.frame(maxWidth: .infinity)
                target(.edit)
            }
            .padding(.horizontal, 32).frame(maxWidth: 480).frame(height: compact ? 60 : 92)
            Text(releaseLabel).font(.headline).foregroundStyle(ink)
                .contentTransition(.opacity)
                .frame(maxWidth: .infinity).padding(.top, compact ? 16 : 26)
                .frame(height: compact ? 74 : 116, alignment: .top)
                .background(DispatchArc().fill(hold.action == .send ? selected : surface).ignoresSafeArea(edges: .bottom))
        }
        .animation(reduceMotion ? nil : .easeOut(duration: 0.14), value: hold.action)
    }
}

private struct DispatchArc: Shape {
    func path(in rect: CGRect) -> Path {
        Path { path in
            path.move(to: CGPoint(x: 0, y: rect.height * 0.26))
            path.addQuadCurve(to: CGPoint(x: rect.width, y: rect.height * 0.26),
                              control: CGPoint(x: rect.midX, y: -rect.height * 0.22))
            path.addLine(to: CGPoint(x: rect.width, y: rect.height))
            path.addLine(to: CGPoint(x: 0, y: rect.height))
            path.closeSubpath()
        }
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
    var finalized = false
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
                if !stopped {
                    do { try await system(recognizer) }
                    catch { if !text.isEmpty { throw error } }
                }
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
            finalized = !text.isEmpty
            status = text.isEmpty ? "No speech detected" : "Release to send"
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
            sink.finish(throwing: Failure.unavailable)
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
        guard let pack = DictationPack.selected(UserDefaults.standard.string(forKey: DictationPack.preference))
        else { throw Failure.unavailable }
        guard pack.installed else {
            missing = pack
            status = "Download a language pack to dictate offline."
            return
        }
        let recognizer = NativeDictation()
        let stream = try capture()
        status = "Listening with TinyASR…"
        try await recognizer.open(pack)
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

    func open(_ pack: DictationPack) throws {
        let language = pack.code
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
