import Foundation

public enum SpeechClipState: String, Sendable, Equatable {
    case idle, queued, loading, playing, failed
}

public struct SpeechClip: Sendable, Equatable {
    public let chatID: String
    public let item: MediaItem
    public let volume: Float

    public init(chatID: String, item: MediaItem, volume: Float = 1) {
        self.chatID = chatID
        self.item = item
        self.volume = min(max(volume, 0), 1)
    }
}

public struct SpeechQueueEffects: Sendable, Equatable {
    public var cancelled: Bool
    public var started: SpeechClip?

    public init(cancelled: Bool = false, started: SpeechClip? = nil) {
        self.cancelled = cancelled
        self.started = started
    }
}

/// Serializes TTS and inline audio playback on the phone, mirroring desktop's SpeechQueue:
/// automatic clips queue in FIFO order and play once per media id, while manual taps play
/// immediately even when autoplay is turned off.
public struct SpeechPlaybackQueue: Sendable {
    private var queue: [SpeechClip] = []
    private var automaticIDs: Set<String> = []
    private var seen: Set<String> = []
    public private(set) var states: [String: SpeechClipState] = [:]
    private var active: SpeechClip?
    private var activeAutomatic = false

    public private(set) var autoplayEnabled: Bool
    public private(set) var chatID: String?

    public init(autoplayEnabled: Bool = true) {
        self.autoplayEnabled = autoplayEnabled
    }

    public func state(for mediaID: String) -> SpeechClipState {
        states[mediaID] ?? .idle
    }

    public func isSeen(_ mediaID: String) -> Bool {
        seen.contains(mediaID)
    }

    public var isActive: Bool {
        active != nil
    }

    /// Marks historical or already-present speech clips as seen so they never autoplay.
    public mutating func seed(_ ids: [String]) {
        for id in ids { seen.insert(id) }
    }

    @discardableResult
    public mutating func enqueue(_ clip: SpeechClip, automatic: Bool = false) -> SpeechQueueEffects {
        let id = clip.item.id
        if automatic {
            guard seen.insert(id).inserted else { return SpeechQueueEffects() }
            guard autoplayEnabled else { return SpeechQueueEffects() }
            if let chatID, clip.chatID != chatID { return SpeechQueueEffects() }
            if active?.item.id == id || queue.contains(where: { $0.item.id == id }) {
                return SpeechQueueEffects()
            }
            automaticIDs.insert(id)
            queue.append(clip)
            states[id] = .queued
            return advance()
        }

        seen.insert(id)
        if active?.item.id == id { return SpeechQueueEffects() }
        queue.removeAll { $0.item.id == id }
        automaticIDs.remove(id)
        var cancelled = false
        if let current = active {
            states.removeValue(forKey: current.item.id)
            active = nil
            activeAutomatic = false
            cancelled = true
        }
        queue.insert(clip, at: 0)
        states[id] = .queued
        var effects = advance()
        effects.cancelled = cancelled
        return effects
    }

    @discardableResult
    public mutating func toggle(_ clip: SpeechClip) -> SpeechQueueEffects {
        switch state(for: clip.item.id) {
        case .playing, .loading, .queued:
            return stop(clip.item.id)
        case .idle, .failed:
            return enqueue(clip, automatic: false)
        }
    }

    @discardableResult
    public mutating func stop(_ mediaID: String) -> SpeechQueueEffects {
        queue.removeAll { $0.item.id == mediaID }
        automaticIDs.remove(mediaID)
        let wasActive = active?.item.id == mediaID
        if wasActive {
            active = nil
            activeAutomatic = false
        }
        states.removeValue(forKey: mediaID)
        if wasActive {
            var effects = advance()
            effects.cancelled = true
            return effects
        }
        return SpeechQueueEffects()
    }

    /// Stops active and pending playback while preserving seen ids (background, voice call, leaving view).
    @discardableResult
    public mutating func stopAll() -> SpeechQueueEffects {
        let hadActive = active != nil
        active = nil
        activeAutomatic = false
        queue.removeAll()
        automaticIDs.removeAll()
        states = states.filter { $0.value != .playing && $0.value != .loading && $0.value != .queued }
        return SpeechQueueEffects(cancelled: hadActive)
    }

    /// Resets queue, states and seen ids when switching to a different conversation.
    @discardableResult
    public mutating func reset(chatID: String? = nil) -> SpeechQueueEffects {
        let hadActive = active != nil
        active = nil
        activeAutomatic = false
        queue.removeAll()
        automaticIDs.removeAll()
        states.removeAll()
        seen.removeAll()
        self.chatID = chatID
        return SpeechQueueEffects(cancelled: hadActive)
    }

    public mutating func markPlaying(_ mediaID: String) {
        guard active?.item.id == mediaID, states[mediaID] != .playing else { return }
        states[mediaID] = .playing
    }

    @discardableResult
    public mutating func complete(_ mediaID: String, failed: Bool = false) -> SpeechQueueEffects {
        guard active?.item.id == mediaID else { return SpeechQueueEffects() }
        active = nil
        activeAutomatic = false
        if failed { states[mediaID] = .failed } else { states.removeValue(forKey: mediaID) }
        return advance()
    }

    @discardableResult
    public mutating func setAutoplay(_ enabled: Bool) -> SpeechQueueEffects {
        autoplayEnabled = enabled
        guard !enabled else { return SpeechQueueEffects() }
        // Preserve seen ids so re-enabling never replays an earlier result.
        // Only automatic jobs are cancelled; manual playback keeps going.
        queue.removeAll { clip in
            guard automaticIDs.contains(clip.item.id) else { return false }
            automaticIDs.remove(clip.item.id)
            states.removeValue(forKey: clip.item.id)
            return true
        }
        if let current = active, activeAutomatic {
            states.removeValue(forKey: current.item.id)
            active = nil
            activeAutomatic = false
            var effects = advance()
            effects.cancelled = true
            return effects
        }
        return SpeechQueueEffects()
    }

    private mutating func advance() -> SpeechQueueEffects {
        guard active == nil, !queue.isEmpty else { return SpeechQueueEffects() }
        let next = queue.removeFirst()
        active = next
        activeAutomatic = automaticIDs.remove(next.item.id) != nil
        states[next.item.id] = .loading
        return SpeechQueueEffects(started: next)
    }
}

private struct SpeechMetadataPayload: Decodable {
    let autoplay: Bool?
    let volume: Double?
}

private struct SpeechEnvelopePayload: Decodable {
    let metadata: SpeechMetadataPayload?
}

private func parseSpeechMetadata(_ output: String?) -> SpeechMetadataPayload? {
    guard var current = output, !current.isEmpty else { return nil }
    let decoder = JSONDecoder()
    for _ in 0..<3 {
        let data = Data(current.utf8)
        if let envelope = try? decoder.decode(SpeechEnvelopePayload.self, from: data),
           let metadata = envelope.metadata {
            return metadata
        }
        guard let unwrapped = try? decoder.decode(String.self, from: data) else { return nil }
        current = unwrapped
    }
    return nil
}

/// Whether a speak tool's audio clip is allowed to autoplay by the host's settings.
public func shouldAutoplaySpeech(part: MessagePart, item: MediaItem) -> Bool {
    guard part.type == "tool", part.toolName == "speak", item.kind == "audio" else { return false }
    if let autoplay = item.autoplay { return autoplay }
    return parseSpeechMetadata(part.output)?.autoplay ?? true
}

/// Playback volume (0..1) reported by the host's speak tool, defaulting to full volume.
public func speechVolume(part: MessagePart, item: MediaItem) -> Float {
    if let volume = item.volume { return min(max(volume, 0), 1) }
    guard let volume = parseSpeechMetadata(part.output)?.volume, volume.isFinite else { return 1 }
    return Float(min(max(volume, 0), 1))
}

/// Speak audio items in a turn's parts, in order, with their resolved host autoplay and volume.
public func speechClips(chatID: String, parts: [MessagePart]) -> [(clip: SpeechClip, autoplay: Bool)] {
    var result: [(SpeechClip, Bool)] = []
    var seen = Set<String>()
    for part in parts where part.type == "tool" && part.toolName == "speak" {
        for item in part.media ?? [] where item.isValid && item.kind == "audio" && seen.insert(item.id).inserted {
            let clip = SpeechClip(chatID: chatID, item: item, volume: speechVolume(part: part, item: item))
            result.append((clip, shouldAutoplaySpeech(part: part, item: item)))
        }
    }
    return result
}

public func speechClips(chatID: String, messages: [ChatMessage]) -> [(clip: SpeechClip, autoplay: Bool)] {
    var result: [(SpeechClip, Bool)] = []
    var seen = Set<String>()
    for message in messages {
        for entry in speechClips(chatID: chatID, parts: message.parts) where seen.insert(entry.clip.item.id).inserted {
            result.append(entry)
        }
    }
    return result
}

public func speechMediaIDs(messages: [ChatMessage]) -> [String] {
    speechClips(chatID: "", messages: messages).map(\.clip.item.id)
}
