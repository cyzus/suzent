package com.suzent.mobile

import org.json.JSONObject

private val regentReactions = setOf("👍", "❤️", "👀", "✅", "🎉", "😂", "🤔", "🙏", "")
private val chatLinkTools = setOf("agent_dispatch", "mailbox")

data class LinkedChat(val id: String, val title: String? = null)

/**
 * Incrementally extracts message strings from partial JSON args of `send_message`,
 * e.g. `{"messages": ["First", "Second in prog`. Drops incomplete trailing escape
 * sequences and stops safely if any non-string element appears.
 */
fun extractStreamingRegentMessages(rawArgs: String?): List<String> {
    if (rawArgs.isNullOrEmpty()) return emptyList()
    val len = rawArgs.length
    var i = 0

    fun skipWs() {
        while (i < len && (rawArgs[i] == ' ' || rawArgs[i] == '\t' || rawArgs[i] == '\n' || rawArgs[i] == '\r')) i++
    }

    fun scanString(): Pair<String, Boolean>? {
        if (i >= len || rawArgs[i] != '"') return null
        i++
        val out = StringBuilder()
        while (i < len) {
            val ch = rawArgs[i]
            if (ch == '"') { i++; return out.toString() to true }
            if (ch == '\\') {
                if (i + 1 >= len) { i = len; return out.toString() to false }
                when (val esc = rawArgs[i + 1]) {
                    '"', '\\', '/' -> { out.append(esc); i += 2 }
                    'b' -> { out.append('\b'); i += 2 }
                    'f' -> { out.append('\u000C'); i += 2 }
                    'n' -> { out.append('\n'); i += 2 }
                    'r' -> { out.append('\r'); i += 2 }
                    't' -> { out.append('\t'); i += 2 }
                    'u' -> {
                        if (i + 6 > len) { i = len; return out.toString() to false }
                        val hex = rawArgs.substring(i + 2, i + 6)
                        val code = hex.toIntOrNull(16) ?: return null
                        if (code in 0xD800..0xDBFF) {
                            val rem = len - (i + 6)
                            if (rem < 6) {
                                val tail = rawArgs.substring(i + 6)
                                val validPrefix = tail.isEmpty() || tail == "\\" ||
                                    (tail.startsWith("\\u") && tail.drop(2).all { it.isDigit() || it.lowercaseChar() in 'a'..'f' })
                                if (validPrefix) { i = len; return out.toString() to false }
                                return null
                            }
                            if (rawArgs[i + 6] != '\\' || rawArgs[i + 7] != 'u') return null
                            val low = rawArgs.substring(i + 8, i + 12).toIntOrNull(16) ?: return null
                            if (low !in 0xDC00..0xDFFF) return null
                            val combined = 0x10000 + ((code - 0xD800) shl 10) + (low - 0xDC00)
                            out.append(Character.toChars(combined))
                            i += 12
                        } else if (code in 0xDC00..0xDFFF) {
                            return null
                        } else {
                            out.append(code.toChar())
                            i += 6
                        }
                    }
                    else -> return null
                }
            } else {
                out.append(ch)
                i++
            }
        }
        return out.toString() to false
    }

    fun skipValue(): Boolean {
        skipWs()
        if (i >= len) return false
        val ch = rawArgs[i]
        if (ch == '"') return scanString()?.second == true
        if (ch == '{' || ch == '[') {
            val open = ch
            val close = if (ch == '{') '}' else ']'
            var depth = 0
            while (i < len) {
                val c = rawArgs[i]
                if (c == '"') {
                    if (scanString()?.second != true) return false
                    continue
                }
                if (c == open) depth++
                else if (c == close) {
                    depth--
                    if (depth == 0) { i++; return true }
                }
                i++
            }
            return false
        }
        while (i < len && rawArgs[i] != ',' && rawArgs[i] != '}' && rawArgs[i] != ']') i++
        return i < len
    }

    skipWs()
    if (i >= len || rawArgs[i] != '{') return emptyList()
    i++

    while (i < len) {
        skipWs()
        if (i >= len || rawArgs[i] == '}') return emptyList()
        if (rawArgs[i] == ',') { i++; continue }
        val key = scanString() ?: return emptyList()
        if (!key.second) return emptyList()
        skipWs()
        if (i >= len || rawArgs[i] != ':') return emptyList()
        i++
        skipWs()
        if (key.first != "messages") {
            if (!skipValue()) return emptyList()
            continue
        }
        if (i >= len || rawArgs[i] != '[') return emptyList()
        i++
        val messages = mutableListOf<String>()
        while (i < len) {
            skipWs()
            if (i >= len || rawArgs[i] == ']') break
            if (rawArgs[i] == ',') { i++; continue }
            val item = scanString() ?: return emptyList()
            if (item.first.isNotBlank()) messages.add(item.first)
            if (!item.second) break
        }
        return messages
    }
    return emptyList()
}

private fun isQuietStreamingPrefix(text: String, suppressQuietPrefix: Boolean): Boolean {
    if (!suppressQuietPrefix) return false
    val trimmed = text.trim()
    return trimmed.isNotEmpty() && "HEARTBEAT_OK".startsWith(trimmed)
}

private fun regentMetadata(part: MessagePart): JSONObject? {
    if (part.type != "tool" || part.state !in listOf("completed", "") || part.outcome.isNotEmpty()) return null
    val result = runCatching { JSONObject(part.output) }.getOrNull() ?: return null
    return if (result.opt("success") == true) result.optJSONObject("metadata") else null
}

/** Every distinct local session linked by completed `agent_dispatch` or `mailbox` tool calls, in order. */
fun linkedChatsFromParts(parts: List<MessagePart>): List<LinkedChat> {
    val seen = mutableSetOf<String>()
    val links = mutableListOf<LinkedChat>()
    for (part in normalizeParts(parts)) {
        if (part.type != "tool" || canonicalActivityTool(part.toolName) !in chatLinkTools) continue
        val meta = regentMetadata(part) ?: continue
        val id = (meta.opt("agent_id") as? String)?.takeIf { it.isNotEmpty() } ?: continue
        val rawTitle = meta.opt("agent_title") as? String ?: continue
        if (seen.add(id)) {
            links.add(LinkedChat(id, rawTitle.trim().takeIf { it.isNotEmpty() }))
        }
    }
    return links
}

fun regentReaction(parts: List<MessagePart>): String? = normalizeParts(parts).mapNotNull { part ->
    if (part.toolName == "react_to_message") (regentMetadata(part)?.opt("regent_reaction") as? String)?.takeIf { it in regentReactions } else null
}.lastOrNull()

fun regentDisplayParts(parts: List<MessagePart>, live: Boolean = false, suppressQuietPrefix: Boolean = live): List<MessagePart> = normalizeParts(parts).flatMap { part ->
    val text = part.text.trim()
    when {
        part.type == "text" && (isQuietReply(text) || isQuietStreamingPrefix(text, suppressQuietPrefix)) -> emptyList()
        part.toolName == "send_message" && regentMetadata(part)?.optJSONArray("regent_messages") != null -> {
            val items = regentMetadata(part)!!.getJSONArray("regent_messages")
            val texts = (0 until items.length()).map { items.opt(it) }
            if (texts.isNotEmpty() && texts.all { it is String && it.isNotBlank() }) texts.mapIndexedNotNull { index, item ->
                val value = item as String
                if (isQuietReply(value)) null else MessagePart("text", text = value, messageId = "${part.toolCallId}:$index", regentBubble = true)
            } else listOf(part)
        }
        part.toolName == "react_to_message" && regentReaction(listOf(part)) != null -> emptyList()
        part.toolName in listOf("send_message", "react_to_message") && part.state == "running" && part.output.isEmpty() -> {
            if (live && part.toolName == "send_message" && part.args.isNotEmpty()) {
                extractStreamingRegentMessages(part.args).mapIndexedNotNull { index, item ->
                    if (isQuietReply(item) || isQuietStreamingPrefix(item, suppressQuietPrefix)) null
                    else MessagePart("text", text = item, messageId = "${part.toolCallId.ifEmpty { "send" }}:$index", regentBubble = true)
                }
            } else emptyList()
        }
        else -> listOf(part)
    }
}

fun regentMessages(rows: List<DisplayMessage>, liveParts: List<MessagePart> = emptyList()): List<DisplayMessage> {
    val result = mutableListOf<DisplayMessage>()
    var userIndex: Int? = null
    for (row in rows) {
        if (row.role == "user") { userIndex = result.size; result.add(row); continue }
        // Background wake-ups, including a reply that carries its trigger, never react to an earlier user turn.
        if (row.role in listOf("system_triggered", "trigger") || row.triggers.isNotEmpty()) userIndex = null
        userIndex?.let { index -> regentReaction(row.parts)?.let { result[index] = result[index].copy(reaction = it) } }
        val parts = regentDisplayParts(row.parts)
        if (parts.isNotEmpty()) result.add(row.copy(parts = parts))
        else if (row.triggers.isNotEmpty()) result.add(row.copy(role = "system_triggered", parts = emptyList()))
    }
    userIndex?.let { index -> regentReaction(liveParts)?.let { result[index] = result[index].copy(reaction = it) } }
    // A run of background reminders reads as one stack rather than a row and a message gap each.
    val stacked = mutableListOf<DisplayMessage>()
    for (row in result) {
        val previous = stacked.lastOrNull()
        // Rows citing different sources stay apart: a stack renders every entry against one source list.
        if (previous != null && previous.isReminderRow() && row.isReminderRow() && row.citationSources == previous.citationSources)
            stacked[stacked.lastIndex] = previous.copy(triggers = previous.reminderEntries() + row.reminderEntries(), timestamp = row.timestamp)
        else stacked.add(row)
    }
    return stacked
}

private fun DisplayMessage.isReminderRow(): Boolean = role in listOf("system_triggered", "trigger")

private fun DisplayMessage.reminderEntries(): List<TriggerEntry> = triggers.ifEmpty { listOf(TriggerEntry(parseTrigger(text), timestamp)) }
