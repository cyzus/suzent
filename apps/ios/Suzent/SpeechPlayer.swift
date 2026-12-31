import AVFoundation
import Combine
import Foundation
import Observation
import SuzentCore

/// AVPlayer-backed queue that drives inline audio and automatic TTS playback on iOS.
@MainActor @Observable final class SpeechPlaybackController {
    private(set) var states: [String: SpeechClipState] = [:]

    @ObservationIgnored var loadFile: (@MainActor (String, MediaItem) async -> URL?)?

    @ObservationIgnored private var queue: SpeechPlaybackQueue
    @ObservationIgnored private var player: AVPlayer?
    @ObservationIgnored private var loadTask: Task<Void, Never>?
    @ObservationIgnored private var statusTask: Task<Void, Never>?
    @ObservationIgnored private var endObserver: NSObjectProtocol?
    @ObservationIgnored private var failObserver: NSObjectProtocol?
    @ObservationIgnored private var interruptionObserver: NSObjectProtocol?
    @ObservationIgnored private var routeObserver: NSObjectProtocol?
    @ObservationIgnored private var activeToken: UInt64 = 0
    @ObservationIgnored private var audioSessionActive = false

    init(autoplayEnabled: Bool = true) {
        self.queue = SpeechPlaybackQueue(autoplayEnabled: autoplayEnabled)
    }

    func state(for mediaID: String) -> SpeechClipState {
        states[mediaID] ?? .idle
    }

    func setAutoplay(_ enabled: Bool) {
        apply(queue.setAutoplay(enabled))
    }

    func seed(_ ids: [String]) {
        queue.seed(ids)
    }

    func seedMessages(_ messages: [ChatMessage]) {
        queue.seed(speechMediaIDs(messages: messages))
    }

    func enqueueAutomatic(chatID: String, parts: [MessagePart]) {
        for entry in speechClips(chatID: chatID, parts: parts) {
            if entry.autoplay {
                apply(queue.enqueue(entry.clip, automatic: true))
            } else {
                queue.seed([entry.clip.item.id])
            }
        }
    }

    func enqueueAutomaticMessages(chatID: String, messages: [ChatMessage]) {
        for entry in speechClips(chatID: chatID, messages: messages) {
            if entry.autoplay {
                apply(queue.enqueue(entry.clip, automatic: true))
            } else {
                queue.seed([entry.clip.item.id])
            }
        }
    }

    func toggle(chatID: String, item: MediaItem) {
        let clip = SpeechClip(chatID: chatID, item: item, volume: item.volume ?? 1)
        apply(queue.toggle(clip))
    }

    func stop(_ mediaID: String) {
        apply(queue.stop(mediaID))
    }

    func stopAll() {
        apply(queue.stopAll())
    }

    func reset(chatID: String? = nil) {
        apply(queue.reset(chatID: chatID))
    }

    private func apply(_ effects: SpeechQueueEffects) {
        states = queue.states
        if effects.cancelled { cancelActive(deactivateSession: effects.started == nil) }
        if let started = effects.started {
            startClip(started)
        } else if !queue.isActive {
            deactivateAudioSession()
        }
    }

    private func startClip(_ clip: SpeechClip) {
        activeToken &+= 1
        let token = activeToken
        loadTask?.cancel()
        loadTask = Task { [weak self] in
            guard let self, let loader = self.loadFile else { return }
            let url = await loader(clip.chatID, clip.item)
            guard !Task.isCancelled, self.activeToken == token else { return }
            guard let url, FileManager.default.fileExists(atPath: url.path) else {
                self.finish(clip.item.id, token: token, failed: true)
                return
            }
            self.playFile(url, clip: clip, token: token)
        }
    }

    private func playFile(_ url: URL, clip: SpeechClip, token: UInt64) {
        releasePlayer()
        activateAudioSession()
        let item = AVPlayerItem(url: url)
        let ready = AVPlayer(playerItem: item)
        ready.volume = clip.volume
        player = ready

        let clipID = clip.item.id
        endObserver = NotificationCenter.default.addObserver(
            forName: AVPlayerItem.didPlayToEndTimeNotification,
            object: item,
            queue: .main
        ) { [weak self] _ in
            Task { @MainActor in self?.finish(clipID, token: token, failed: false) }
        }
        failObserver = NotificationCenter.default.addObserver(
            forName: AVPlayerItem.failedToPlayToEndTimeNotification,
            object: item,
            queue: .main
        ) { [weak self] _ in
            Task { @MainActor in self?.finish(clipID, token: token, failed: true) }
        }
        statusTask = Task { [weak self] in
            for await status in item.publisher(for: \.status).values {
                guard !Task.isCancelled else { return }
                switch status {
                case .readyToPlay:
                    self?.markPlaying(clipID, token: token)
                case .failed:
                    self?.finish(clipID, token: token, failed: true)
                    return
                default:
                    break
                }
            }
        }
        ready.play()
    }

    private func markPlaying(_ mediaID: String, token: UInt64) {
        guard activeToken == token else { return }
        queue.markPlaying(mediaID)
        states = queue.states
    }

    private func finish(_ mediaID: String, token: UInt64, failed: Bool) {
        guard activeToken == token else { return }
        releasePlayer()
        apply(queue.complete(mediaID, failed: failed))
    }

    private func cancelActive(deactivateSession: Bool) {
        activeToken &+= 1
        loadTask?.cancel()
        loadTask = nil
        releasePlayer()
        if deactivateSession { deactivateAudioSession() }
    }

    private func releasePlayer() {
        statusTask?.cancel()
        statusTask = nil
        if let endObserver { NotificationCenter.default.removeObserver(endObserver); self.endObserver = nil }
        if let failObserver { NotificationCenter.default.removeObserver(failObserver); self.failObserver = nil }
        player?.pause()
        player = nil
    }

    private func activateAudioSession() {
        if !audioSessionActive {
            let session = AVAudioSession.sharedInstance()
            try? session.setCategory(.playback, mode: .spokenAudio)
            try? session.setActive(true)
            audioSessionActive = true
        }
        if interruptionObserver == nil {
            interruptionObserver = NotificationCenter.default.addObserver(
                forName: AVAudioSession.interruptionNotification,
                object: nil,
                queue: .main
            ) { [weak self] note in
                let rawType = (note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt) ?? 0
                guard rawType == AVAudioSession.InterruptionType.began.rawValue else { return }
                Task { @MainActor in self?.stopAll() }
            }
        }
        if routeObserver == nil {
            routeObserver = NotificationCenter.default.addObserver(
                forName: AVAudioSession.routeChangeNotification,
                object: nil,
                queue: .main
            ) { [weak self] note in
                let rawReason = (note.userInfo?[AVAudioSessionRouteChangeReasonKey] as? UInt) ?? 0
                guard rawReason == AVAudioSession.RouteChangeReason.oldDeviceUnavailable.rawValue else { return }
                Task { @MainActor in self?.stopAll() }
            }
        }
    }

    private func deactivateAudioSession() {
        if let interruptionObserver { NotificationCenter.default.removeObserver(interruptionObserver); self.interruptionObserver = nil }
        if let routeObserver { NotificationCenter.default.removeObserver(routeObserver); self.routeObserver = nil }
        if audioSessionActive {
            audioSessionActive = false
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        }
    }
}
