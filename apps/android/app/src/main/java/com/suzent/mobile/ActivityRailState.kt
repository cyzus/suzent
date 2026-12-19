package com.suzent.mobile

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

/**
 * Whether an activity rail is open.
 *
 * A missing choice keeps the rail collapsed, matching desktop. Remembering the choice on the conversation, not on the row,
 * keeps a collapse across token updates and across the row leaving the screen.
 * Approval still forces the rail open so the request is not hidden.
 */
fun railExpanded(choice: Boolean?, live: Boolean, current: Boolean, waiting: Boolean): Boolean =
    waiting || (choice ?: false)

/** A new stream gets a new generation so it does not inherit the previous rail's collapse. */
fun nextStreamGeneration(generation: Int, wasStreaming: Boolean, streaming: Boolean): Pair<Int, Boolean> =
    if (streaming && !wasStreaming) (generation + 1) to true else generation to streaming

fun railScope(chatId: String, messageKey: String): String = "$chatId#$messageKey"

fun railChunkKey(chunk: List<MessagePart>, index: Int): String {
    val first = chunk.firstOrNull()
    val stable = first?.toolCallId?.takeIf { it.isNotEmpty() } ?: first?.messageId?.takeIf { it.isNotEmpty() }
    return stable ?: "i$index"
}

/** Choices for one chat. Callers replace the whole object when the chat changes. */
class RailChoices {
    private val values = mutableMapOf<String, Boolean>()

    fun choice(key: String): Boolean? = values[key]

    fun set(key: String, expanded: Boolean) {
        values[key] = expanded
    }
}

enum class ActivityTone { Idle, Streaming, Waiting, Failed }

/**
 * The header speaks for the turn. A failure paints it only when every tool
 * settled in failure. A stream, or a mix of successes and failures, keeps its
 * own color; the failed row carries the error.
 */
fun activityHeaderTone(parts: List<MessagePart>, live: Boolean, current: Boolean): ActivityTone {
    val waiting = parts.any { it.state == "approval-requested" && it.output.isEmpty() }
    val running = live && current && parts.any { it.state == "running" || it.type == "reasoning" }
    if (waiting) return ActivityTone.Waiting
    if (running) return ActivityTone.Streaming
    val tools = parts.filter { it.type == "tool" }
    val failed = tools.count { activityFailed(it) }
    if (tools.isNotEmpty() && failed == tools.size) return ActivityTone.Failed
    return ActivityTone.Idle
}

fun activityItemTone(failed: Boolean, pending: Boolean, active: Boolean): ActivityTone = when {
    failed -> ActivityTone.Failed
    pending -> ActivityTone.Waiting
    active -> ActivityTone.Streaming
    else -> ActivityTone.Idle
}

/** Streaming uses the theme's text color. Link blue is not an activity state. */
fun activityToneToken(tone: ActivityTone): String = when (tone) {
    ActivityTone.Idle -> "muted"
    ActivityTone.Streaming -> "text"
    ActivityTone.Waiting -> "warning"
    ActivityTone.Failed -> "danger"
}

/**
 * Holds a finished live turn until the transcript that replaces it has been laid out, then names the saved reply
 * that should fold its work away (foldIndex >= 0: the newest assistant reply). Plain fields, read during composition: the hold must start in the same frame the
 * live parts clear, before any effect could run.
 */
class LiveHandoff {
    private var held: List<MessagePart> = emptyList()
    private var messagesWhileLive: Any? = null
    var holding by mutableStateOf(false)
        private set
    var foldIndex by mutableIntStateOf(-1)

    /** The parts to show as the live turn: the stream's own, or the finished turn while its transcript is prepared. */
    @Suppress("UNUSED_PARAMETER")
    fun parts(live: List<MessagePart>, messages: List<ChatMessage>, preparedSource: Any?, tick: Int): List<MessagePart> {
        if (live.isNotEmpty()) {
            held = live; messagesWhileLive = messages
            if (holding) holding = false
            return live
        }
        if (held.isEmpty()) return live
        // Nothing new to lay out, or the layout of the new transcript is in: hand over.
        if (messages === messagesWhileLive || preparedSource === messages) {
            release(fold = messages !== messagesWhileLive)
            return live
        }
        if (!holding) holding = true
        return held
    }

    fun giveUp() { release(fold = false) }

    private fun release(fold: Boolean) {
        held = emptyList(); messagesWhileLive = null
        if (holding) holding = false
        if (fold) foldIndex = 0
    }
}
