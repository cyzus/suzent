package com.suzent.mobile

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SpeechPlaybackTest {
    private fun item(id: String, name: String = "speech.wav", autoplay: Boolean? = true, volume: Float? = 1f) =
        MediaItem(id, "audio", name, autoplay, volume)

    @Test
    fun serializesAutomaticClipsDeduplicatesAndAllowsManualReplay() {
        val started = mutableListOf<String>()
        var cancels = 0
        val queue = SpeechPlaybackQueue(
            onStart = { started.add(it.item.id) },
            onCancel = { cancels++ },
        )
        queue.reset("chat-1")
        val a = SpeechClip("chat-1", item("a".repeat(32)))
        val b = SpeechClip("chat-1", item("b".repeat(32)))

        queue.enqueue(a, automatic = true)
        queue.enqueue(b, automatic = true)
        queue.enqueue(a, automatic = true)

        assertEquals(listOf(a.item.id), started)
        assertEquals(SpeechClipState.LOADING, queue.state(a.item.id))
        assertEquals(SpeechClipState.QUEUED, queue.state(b.item.id))

        queue.markPlaying(a.item.id)
        assertEquals(SpeechClipState.PLAYING, queue.state(a.item.id))

        queue.complete(a.item.id)
        assertEquals(listOf(a.item.id, b.item.id), started)
        assertEquals(SpeechClipState.IDLE, queue.state(a.item.id))
        assertEquals(SpeechClipState.LOADING, queue.state(b.item.id))
        queue.markPlaying(b.item.id)
        assertEquals(SpeechClipState.PLAYING, queue.state(b.item.id))

        queue.complete(b.item.id)
        assertEquals(SpeechClipState.IDLE, queue.state(b.item.id))

        // Automatic enqueue of an already seen clip does not replay.
        queue.enqueue(a, automatic = true)
        assertEquals(2, started.size)

        // Manual replay works anytime.
        queue.enqueue(a, automatic = false)
        assertEquals(listOf(a.item.id, b.item.id, a.item.id), started)
        assertEquals(0, cancels)
    }

    @Test
    fun seededHistoryNeverAutoplays() {
        val started = mutableListOf<String>()
        val queue = SpeechPlaybackQueue(onStart = { started.add(it.item.id) }, onCancel = {})
        val old = SpeechClip("chat-1", item("1".repeat(32)))
        val fresh = SpeechClip("chat-1", item("2".repeat(32)))
        queue.reset("chat-1")
        queue.seed(listOf(old.item.id))

        queue.enqueue(old, automatic = true)
        assertTrue(started.isEmpty())

        queue.enqueue(fresh, automatic = true)
        assertEquals(listOf(fresh.item.id), started)
    }

    @Test
    fun disablingAutoplayStopsAutomaticClipsWithoutInterruptingManualPlayback() {
        val started = mutableListOf<String>()
        var cancels = 0
        val queue = SpeechPlaybackQueue(
            onStart = { started.add(it.item.id) },
            onCancel = { cancels++ },
        )
        queue.reset("chat-1")
        val auto1 = SpeechClip("chat-1", item("1".repeat(32)))
        val auto2 = SpeechClip("chat-1", item("2".repeat(32)))
        val manual = SpeechClip("chat-1", item("3".repeat(32)))

        queue.enqueue(auto1, automatic = true)
        queue.enqueue(auto2, automatic = true)
        queue.setAutoplay(false)

        assertEquals(1, cancels)
        assertEquals(SpeechClipState.IDLE, queue.state(auto1.item.id))
        assertEquals(SpeechClipState.IDLE, queue.state(auto2.item.id))

        // Unseen clip arriving while autoplay is off is recorded as seen and not replayed when re-enabled.
        queue.enqueue(manual, automatic = true)
        assertEquals(1, started.size)
        queue.setAutoplay(true)
        queue.enqueue(manual, automatic = true)
        assertEquals(1, started.size)

        // Manual playback keeps playing when autoplay is turned off.
        queue.enqueue(manual, automatic = false)
        assertEquals(SpeechClipState.LOADING, queue.state(manual.item.id))
        queue.markPlaying(manual.item.id)
        assertEquals(SpeechClipState.PLAYING, queue.state(manual.item.id))
        queue.setAutoplay(false)
        assertEquals(1, cancels)
        assertEquals(SpeechClipState.PLAYING, queue.state(manual.item.id))
    }

    @Test
    fun resetAndStopAllCancelPlaybackAndIgnoreLateCompletions() {
        val started = mutableListOf<String>()
        var cancels = 0
        val queue = SpeechPlaybackQueue(
            onStart = { started.add(it.item.id) },
            onCancel = { cancels++ },
        )
        queue.reset("chat-1")
        val a = SpeechClip("chat-1", item("a".repeat(32)))
        val b = SpeechClip("chat-1", item("b".repeat(32)))

        queue.enqueue(a, automatic = true)
        queue.enqueue(b, automatic = true)
        queue.stopAll()
        assertEquals(1, cancels)
        assertEquals(SpeechClipState.IDLE, queue.state(a.item.id))
        assertEquals(SpeechClipState.IDLE, queue.state(b.item.id))
        assertTrue(queue.isSeen(a.item.id))
        assertTrue(queue.isSeen(b.item.id))

        // Stale completion after stopAll does not advance.
        queue.complete(a.item.id)
        assertEquals(1, started.size)

        // Reset clears seen ids and switches active chat.
        queue.reset("chat-2")
        assertFalse(queue.isSeen(a.item.id))
        queue.enqueue(a, automatic = true)
        assertEquals(1, started.size) // Wrong chatId ignored.
    }

    @Test
    fun manualToggleSwitchesClipsImmediatelyAndStopsActive() {
        val started = mutableListOf<String>()
        var cancels = 0
        val queue = SpeechPlaybackQueue(
            onStart = { started.add(it.item.id) },
            onCancel = { cancels++ },
        )
        val a = SpeechClip("chat-1", item("a".repeat(32)))
        val b = SpeechClip("chat-1", item("b".repeat(32)))

        queue.toggle(a)
        assertEquals(SpeechClipState.LOADING, queue.state(a.item.id))
        queue.markPlaying(a.item.id)
        assertEquals(SpeechClipState.PLAYING, queue.state(a.item.id))

        queue.toggle(b)
        assertEquals(1, cancels)
        assertEquals(SpeechClipState.IDLE, queue.state(a.item.id))
        assertEquals(SpeechClipState.LOADING, queue.state(b.item.id))

        queue.toggle(b)
        assertEquals(2, cancels)
        assertEquals(SpeechClipState.IDLE, queue.state(b.item.id))
    }

    @Test
    fun speechMetadataAndLiveToolMediaParsing() {
        val id = "0123456789abcdef0123456789abcdef"
        val buffer = LiveActivityBuffer()
        buffer.consume(JSONObject().put("type", "TOOL_CALL_START").put("toolCallId", "tc1").put("toolCallName", "speak"))
        buffer.consume(
            JSONObject().put("type", "TOOL_CALL_RESULT").put("toolCallId", "tc1")
                .put("content", """{"success":true,"metadata":{"autoplay":true,"volume":0.6}}"""),
        )
        buffer.consume(
            JSONObject().put("type", "CUSTOM").put("name", "tool_media").put(
                "value",
                JSONObject().put("toolCallId", "tc1").put(
                    "media",
                    JSONArray().put(
                        JSONObject().put("id", id).put("kind", "audio").put("name", "speech.wav")
                            .put("autoplay", false).put("volume", 0.5),
                    ),
                ),
            ),
        )
        val parts = requireNotNull(buffer.drain())
        val part = parts.single()
        val media = part.media.single()
        assertEquals(false, media.autoplay)
        assertEquals(0.5f, media.volume)
        assertFalse(shouldAutoplaySpeech(part, media))
        assertEquals(0.5f, speechVolume(part, media))

        // Older desktop fallback: autoplay/volume absent on media item, read from output metadata.
        val legacyItem = MediaItem(id, "audio", "speech.wav")
        val legacyDisabled = MessagePart("tool", toolName = "speak", output = """{"success":true,"metadata":{"autoplay":false,"volume":0.4}}""", media = listOf(legacyItem))
        assertFalse(shouldAutoplaySpeech(legacyDisabled, legacyItem))
        assertEquals(0.4f, speechVolume(legacyDisabled, legacyItem))

        val legacyEnabled = MessagePart("tool", toolName = "speak", output = """{"success":true,"metadata":{}}""", media = listOf(legacyItem))
        assertTrue(shouldAutoplaySpeech(legacyEnabled, legacyItem))

        // Audio from send_file never autoplays.
        val sentAudio = MessagePart("tool", toolName = "send_file", media = listOf(legacyItem))
        assertFalse(shouldAutoplaySpeech(sentAudio, legacyItem))
    }
}
