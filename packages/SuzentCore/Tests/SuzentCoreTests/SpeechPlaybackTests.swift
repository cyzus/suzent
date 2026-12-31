import Foundation
import Testing
@testable import SuzentCore

private func speechItem(_ id: String, name: String = "speech.wav", autoplay: Bool? = true, volume: Float? = 1) -> MediaItem {
    MediaItem(id: id, kind: "audio", name: name, autoplay: autoplay, volume: volume)
}

@Test func speechQueueSerializesAutomaticClipsAndAllowsManualReplay() {
    var queue = SpeechPlaybackQueue()
    queue.reset(chatID: "chat-1")
    let a = SpeechClip(chatID: "chat-1", item: speechItem(String(repeating: "a", count: 32)))
    let b = SpeechClip(chatID: "chat-1", item: speechItem(String(repeating: "b", count: 32)))

    let first = queue.enqueue(a, automatic: true)
    #expect(first.started == a)
    #expect(!first.cancelled)
    #expect(queue.state(for: a.item.id) == .loading)

    queue.markPlaying(a.item.id)
    #expect(queue.state(for: a.item.id) == .playing)

    let second = queue.enqueue(b, automatic: true)
    #expect(second.started == nil)
    #expect(queue.state(for: b.item.id) == .queued)

    // Duplicate automatic enqueue is ignored.
    let duplicate = queue.enqueue(a, automatic: true)
    #expect(duplicate.started == nil)

    let afterA = queue.complete(a.item.id)
    #expect(afterA.started == b)
    #expect(queue.state(for: a.item.id) == .idle)
    #expect(queue.state(for: b.item.id) == .loading)
    queue.markPlaying(b.item.id)
    #expect(queue.state(for: b.item.id) == .playing)

    let afterB = queue.complete(b.item.id)
    #expect(afterB.started == nil)
    #expect(queue.state(for: b.item.id) == .idle)

    // Re-enqueuing automatically does not replay, while manual replay works.
    let reAuto = queue.enqueue(a, automatic: true)
    #expect(reAuto.started == nil)
    let replay = queue.enqueue(a, automatic: false)
    #expect(replay.started == a)
}

@Test func seededHistoryNeverAutoplays() {
    var queue = SpeechPlaybackQueue()
    let old = SpeechClip(chatID: "chat-1", item: speechItem(String(repeating: "1", count: 32)))
    let fresh = SpeechClip(chatID: "chat-1", item: speechItem(String(repeating: "2", count: 32)))
    queue.reset(chatID: "chat-1")
    queue.seed([old.item.id])

    let oldResult = queue.enqueue(old, automatic: true)
    #expect(oldResult.started == nil)
    let freshResult = queue.enqueue(fresh, automatic: true)
    #expect(freshResult.started == fresh)
}

@Test func disablingAutoplayCancelsAutomaticClipsButKeepsManualPlayback() {
    var queue = SpeechPlaybackQueue()
    queue.reset(chatID: "chat-1")
    let auto1 = SpeechClip(chatID: "chat-1", item: speechItem(String(repeating: "1", count: 32)))
    let auto2 = SpeechClip(chatID: "chat-1", item: speechItem(String(repeating: "2", count: 32)))
    let manual = SpeechClip(chatID: "chat-1", item: speechItem(String(repeating: "3", count: 32)))

    _ = queue.enqueue(auto1, automatic: true)
    _ = queue.enqueue(auto2, automatic: true)
    let off = queue.setAutoplay(false)
    #expect(off.cancelled)
    #expect(queue.state(for: auto1.item.id) == .idle)
    #expect(queue.state(for: auto2.item.id) == .idle)

    // Unseen clip while off is marked seen and does not play when re-enabled.
    let skipped = queue.enqueue(manual, automatic: true)
    #expect(skipped.started == nil)
    _ = queue.setAutoplay(true)
    let stillSkipped = queue.enqueue(manual, automatic: true)
    #expect(stillSkipped.started == nil)

    // Manual playback stays active when autoplay is turned off.
    let manualStart = queue.enqueue(manual, automatic: false)
    #expect(manualStart.started == manual)
    #expect(queue.state(for: manual.item.id) == .loading)
    queue.markPlaying(manual.item.id)
    let offDuringManual = queue.setAutoplay(false)
    #expect(!offDuringManual.cancelled)
    #expect(queue.state(for: manual.item.id) == .playing)
}

@Test func stopAllAndResetPreserveOrClearSeenAndIgnoreStaleCompletions() {
    var queue = SpeechPlaybackQueue()
    queue.reset(chatID: "chat-1")
    let a = SpeechClip(chatID: "chat-1", item: speechItem(String(repeating: "a", count: 32)))
    let b = SpeechClip(chatID: "chat-1", item: speechItem(String(repeating: "b", count: 32)))

    _ = queue.enqueue(a, automatic: true)
    _ = queue.enqueue(b, automatic: true)
    let stoppedAll = queue.stopAll()
    #expect(stoppedAll.cancelled)
    #expect(queue.isSeen(a.item.id))
    #expect(queue.isSeen(b.item.id))
    let staleComplete = queue.complete(a.item.id)
    #expect(staleComplete.started == nil)

    _ = queue.reset(chatID: "chat-2")
    #expect(!queue.isSeen(a.item.id))
    let wrongChat = queue.enqueue(a, automatic: true)
    #expect(wrongChat.started == nil)
}

@Test func manualToggleSwitchesImmediatelyAndStopsActive() {
    var queue = SpeechPlaybackQueue()
    let a = SpeechClip(chatID: "chat-1", item: speechItem(String(repeating: "a", count: 32)))
    let b = SpeechClip(chatID: "chat-1", item: speechItem(String(repeating: "b", count: 32)))

    let started = queue.toggle(a)
    #expect(started.started == a)
    #expect(queue.state(for: a.item.id) == .loading)
    queue.markPlaying(a.item.id)
    let switched = queue.toggle(b)
    #expect(switched.cancelled)
    #expect(switched.started == b)
    #expect(queue.state(for: a.item.id) == .idle)
    #expect(queue.state(for: b.item.id) == .loading)

    let stopped = queue.toggle(b)
    #expect(stopped.cancelled)
    #expect(stopped.started == nil)
    #expect(queue.state(for: b.item.id) == .idle)
}

@Test func liveToolMediaEventAndSpeechMetadataResolution() throws {
    let id = "0123456789abcdef0123456789abcdef"
    var buffer = LiveActivityBuffer()
    let start = try JSONDecoder().decode(StreamEvent.self, from: Data("""
        {"type":"TOOL_CALL_START","toolCallId":"tc1","toolCallName":"speak"}
        """.utf8))
    let result = try JSONDecoder().decode(StreamEvent.self, from: Data("""
        {"type":"TOOL_CALL_RESULT","toolCallId":"tc1","content":"{\\"success\\":true,\\"metadata\\":{\\"autoplay\\":true,\\"volume\\":0.6}}"}
        """.utf8))
    let mediaEvent = try JSONDecoder().decode(StreamEvent.self, from: Data("""
        {"type":"CUSTOM","name":"tool_media","value":{"toolCallId":"tc1","media":[{"id":"\(id)","kind":"audio","name":"speech.wav","autoplay":false,"volume":0.5}]}}
        """.utf8))
    buffer.consume(start)
    buffer.consume(result)
    buffer.consume(mediaEvent)
    let drained = buffer.drain()
    let parts = try #require(drained)
    let part = try #require(parts.first)
    let media = try #require(part.media?.first)
    #expect(media.autoplay == false)
    #expect(media.volume == 0.5)
    #expect(!shouldAutoplaySpeech(part: part, item: media))
    #expect(speechVolume(part: part, item: media) == 0.5)

    // Older desktop fallback without autoplay/volume on MediaItem.
    let legacyItem = MediaItem(id: id, kind: "audio", name: "speech.wav")
    var legacyDisabled = MessagePart(type: "tool", toolName: "speak", output: #"{"success":true,"metadata":{"autoplay":false,"volume":0.4}}"#)
    legacyDisabled.media = [legacyItem]
    #expect(!shouldAutoplaySpeech(part: legacyDisabled, item: legacyItem))
    #expect(abs(speechVolume(part: legacyDisabled, item: legacyItem) - 0.4) < 0.001)

    var legacyEnabled = MessagePart(type: "tool", toolName: "speak", output: #"{"success":true,"metadata":{}}"#)
    legacyEnabled.media = [legacyItem]
    #expect(shouldAutoplaySpeech(part: legacyEnabled, item: legacyItem))

    // Audio from send_file never autoplays.
    var sentAudio = MessagePart(type: "tool", toolName: "send_file")
    sentAudio.media = [legacyItem]
    #expect(!shouldAutoplaySpeech(part: sentAudio, item: legacyItem))
}
