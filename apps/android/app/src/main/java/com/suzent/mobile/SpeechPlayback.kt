package com.suzent.mobile

import org.json.JSONObject

enum class SpeechClipState { IDLE, QUEUED, LOADING, PLAYING, FAILED }

data class SpeechClip(val chatId: String, val item: MediaItem, val volume: Float = 1f)

/**
 * Serializes TTS and inline audio playback on the phone, mirroring desktop's SpeechQueue:
 * automatic clips queue in FIFO order and play once per media id, while manual taps play
 * immediately even when autoplay is turned off.
 */
class SpeechPlaybackQueue(
    private val onStart: (SpeechClip) -> Unit,
    private val onCancel: () -> Unit,
    private val onChange: (Map<String, SpeechClipState>) -> Unit = {},
) {
    private val queue = ArrayDeque<SpeechClip>()
    private val automaticIds = mutableSetOf<String>()
    private val seen = mutableSetOf<String>()
    private val states = mutableMapOf<String, SpeechClipState>()
    private var active: SpeechClip? = null
    private var activeAutomatic = false

    var autoplayEnabled: Boolean = true
        private set

    var chatId: String? = null
        private set

    fun state(mediaId: String): SpeechClipState = states[mediaId] ?: SpeechClipState.IDLE

    fun snapshot(): Map<String, SpeechClipState> = states.toMap()

    fun isSeen(mediaId: String): Boolean = mediaId in seen

    /** Marks historical or already-present speech clips as seen so they never autoplay. */
    fun seed(ids: Collection<String>) {
        seen.addAll(ids)
    }

    fun enqueue(clip: SpeechClip, automatic: Boolean = false) {
        val id = clip.item.id
        if (automatic) {
            if (!seen.add(id)) return
            if (!autoplayEnabled) return
            if (chatId != null && clip.chatId != chatId) return
            if (active?.item?.id == id || queue.any { it.item.id == id }) return
            automaticIds.add(id)
            queue.addLast(clip)
            states[id] = SpeechClipState.QUEUED
            notifyChange()
            advance()
            return
        }
        seen.add(id)
        if (active?.item?.id == id) return
        queue.removeAll { it.item.id == id }
        automaticIds.remove(id)
        active?.let { current ->
            states.remove(current.item.id)
            active = null
            activeAutomatic = false
            onCancel()
        }
        queue.addFirst(clip)
        states[id] = SpeechClipState.QUEUED
        notifyChange()
        advance()
    }

    fun toggle(clip: SpeechClip) {
        when (state(clip.item.id)) {
            SpeechClipState.PLAYING, SpeechClipState.LOADING, SpeechClipState.QUEUED -> stop(clip.item.id)
            SpeechClipState.IDLE, SpeechClipState.FAILED -> enqueue(clip, automatic = false)
        }
    }

    fun stop(mediaId: String) {
        queue.removeAll { it.item.id == mediaId }
        automaticIds.remove(mediaId)
        val wasActive = active?.item?.id == mediaId
        if (wasActive) {
            active = null
            activeAutomatic = false
            onCancel()
        }
        states.remove(mediaId)
        notifyChange()
        if (wasActive) advance()
    }

    /** Stops active and pending playback while preserving seen ids (background, voice call, leaving view). */
    fun stopAll() {
        val hadActive = active != null
        val hadPending = queue.isNotEmpty() || states.values.any {
            it == SpeechClipState.PLAYING || it == SpeechClipState.LOADING || it == SpeechClipState.QUEUED
        }
        active = null
        activeAutomatic = false
        queue.clear()
        automaticIds.clear()
        states.entries.removeAll {
            it.value == SpeechClipState.PLAYING || it.value == SpeechClipState.LOADING || it.value == SpeechClipState.QUEUED
        }
        if (hadActive) onCancel()
        if (hadActive || hadPending) notifyChange()
    }

    /** Resets queue, states and seen ids when switching to a different conversation. */
    fun reset(chatId: String? = null) {
        val hadActive = active != null
        active = null
        activeAutomatic = false
        queue.clear()
        automaticIds.clear()
        states.clear()
        seen.clear()
        this.chatId = chatId
        if (hadActive) onCancel()
        notifyChange()
    }

    fun markPlaying(mediaId: String) {
        if (active?.item?.id != mediaId) return
        if (states[mediaId] == SpeechClipState.PLAYING) return
        states[mediaId] = SpeechClipState.PLAYING
        notifyChange()
    }

    fun complete(mediaId: String, failed: Boolean = false) {
        if (active?.item?.id != mediaId) return
        active = null
        activeAutomatic = false
        if (failed) states[mediaId] = SpeechClipState.FAILED else states.remove(mediaId)
        notifyChange()
        advance()
    }

    fun setAutoplay(enabled: Boolean) {
        autoplayEnabled = enabled
        if (enabled) return
        // Preserve seen ids so re-enabling never replays an earlier result.
        // Only automatic jobs are cancelled; manual playback keeps going.
        var changed = false
        val iterator = queue.iterator()
        while (iterator.hasNext()) {
            val item = iterator.next()
            if (item.item.id in automaticIds) {
                iterator.remove()
                automaticIds.remove(item.item.id)
                states.remove(item.item.id)
                changed = true
            }
        }
        if (active != null && activeAutomatic) {
            val currentId = active!!.item.id
            active = null
            activeAutomatic = false
            states.remove(currentId)
            onCancel()
            notifyChange()
            advance()
        } else if (changed) {
            notifyChange()
        }
    }

    private fun advance() {
        if (active != null || queue.isEmpty()) return
        val next = queue.removeFirst()
        active = next
        activeAutomatic = automaticIds.remove(next.item.id)
        states[next.item.id] = SpeechClipState.LOADING
        notifyChange()
        onStart(next)
    }

    private fun notifyChange() {
        onChange(states.toMap())
    }
}

private fun parseSpeechMetadata(output: String): JSONObject? {
    if (output.isBlank()) return null
    var current: Any = output
    repeat(3) {
        when (current) {
            is JSONObject -> return current.optJSONObject("metadata")
            is String -> current = runCatching { JSONObject(current as String) }.getOrElse { return null }
            else -> return null
        }
    }
    return (current as? JSONObject)?.optJSONObject("metadata")
}

/** Whether a speak tool's audio clip is allowed to autoplay by the host's settings. */
fun shouldAutoplaySpeech(part: MessagePart, item: MediaItem): Boolean {
    if (part.type != "tool" || part.toolName != "speak" || item.kind != "audio") return false
    item.autoplay?.let { return it }
    val metadata = parseSpeechMetadata(part.output) ?: return true
    return if (metadata.has("autoplay")) metadata.optBoolean("autoplay", true) else true
}

/** Playback volume (0..1) reported by the host's speak tool, defaulting to full volume. */
fun speechVolume(part: MessagePart, item: MediaItem): Float {
    item.volume?.let { return it.coerceIn(0f, 1f) }
    val metadata = parseSpeechMetadata(part.output)
    val raw = metadata?.opt("volume") as? Number ?: return 1f
    return raw.toFloat().coerceIn(0f, 1f)
}

/** Speak audio items in a turn's parts, in order, with their resolved host autoplay and volume. */
fun speechClipsFromParts(chatId: String, parts: List<MessagePart>): List<Pair<SpeechClip, Boolean>> {
    val result = mutableListOf<Pair<SpeechClip, Boolean>>()
    val seen = mutableSetOf<String>()
    for (part in parts) {
        if (part.type != "tool" || part.toolName != "speak") continue
        for (item in part.media) {
            if (item.kind != "audio" || !seen.add(item.id)) continue
            result.add(SpeechClip(chatId, item, speechVolume(part, item)) to shouldAutoplaySpeech(part, item))
        }
    }
    return result
}

fun speechClipsFromMessages(chatId: String, messages: List<ChatMessage>): List<Pair<SpeechClip, Boolean>> {
    val result = mutableListOf<Pair<SpeechClip, Boolean>>()
    val seen = mutableSetOf<String>()
    for (message in messages) {
        for ((clip, autoplay) in speechClipsFromParts(chatId, message.parts)) {
            if (seen.add(clip.item.id)) result.add(clip to autoplay)
        }
    }
    return result
}

fun speechMediaIds(messages: List<ChatMessage>): List<String> =
    speechClipsFromMessages("", messages).map { it.first.item.id }
