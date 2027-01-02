package com.suzent.mobile

data class PreparedMessages(
    val chatId: String, val source: List<ChatMessage>, val rows: List<DisplayMessage>, val indexOffset: Int = 0,
    val liveTools: Set<String> = emptySet(), val liveShown: Boolean = false,
)

data class CitationSource(
    val id: String, val type: String, val title: String, val url: String = "",
    val snippet: String = "", val favicon: String = "",
)

data class MessagePart(
    val type: String, val text: String = "", val toolName: String = "",
    val args: String = "", val output: String = "", val toolCallId: String = "",
    val state: String = "", val messageId: String = "", val citationSources: List<CitationSource> = emptyList(), val outcome: String = "", val regentBubble: Boolean = false,
    val surface: A2UISurface? = null,
    val media: List<MediaItem> = emptyList(),
    /** The history shortened this call's input or output; the whole call is fetched when opened. */
    val truncated: Boolean = false,
    /** An incoming message the backend already stored as a row of its own. */
    val persisted: Boolean = false,
)

/** An image, video or audio file a tool made, fetched from the desktop by its opaque id. */
data class MediaItem(
    val id: String,
    val kind: String,
    val name: String,
    val autoplay: Boolean? = null,
    val volume: Float? = null,
) {
    val extension: String get() = name.substringAfterLast('.', "").lowercase().filter { it.isLetterOrDigit() }.take(5)
    val safeName: String get() = name.replace(Regex("[/\\\\:\u0000]"), "_").trim('.', ' ').take(120)
        .ifEmpty { "file.${extension.ifEmpty { "bin" }}" }

    companion object {
        fun parse(json: org.json.JSONObject): MediaItem? {
            val id = json.optString("id")
            val kind = json.optString("kind")
            if (!id.matches(Regex("^[0-9a-f]{32}$")) || kind !in setOf("image", "video", "audio", "file")) return null
            val autoplay = if (json.has("autoplay") && !json.isNull("autoplay")) json.opt("autoplay") as? Boolean else null
            val volume = (json.opt("volume") as? Number)?.toFloat()?.coerceIn(0f, 1f)
            return MediaItem(id, kind, json.optString("name"), autoplay, volume)
        }
    }
}

data class DisplayMessage(val role: String, val parts: List<MessagePart>, val citationSources: List<CitationSource> = emptyList(),
    val model: String? = null, val timestamp: String? = null, val messageIndex: Int = 0, val files: List<FileAttachment> = emptyList(), val reaction: String? = null, val workedSeconds: Int? = null, val firstMessageIndex: Int? = null,
    /** On a trigger row, the merged run it stands for; on a reply, the run it answers. */
    val triggers: List<TriggerEntry> = emptyList(),
    /** For a prompt someone else sent: who, through what, and the background the agent was shown with it. */
    val sentBy: String? = null, val sentVia: String? = null, val context: String? = null,
    /** A Regent hand-off: whether the text is the person's own words Regent passed on, and what Regent added. */
    val forwarded: Boolean = false, val regentNote: String? = null) {
    val text: String get() = parts.filter { it.type == "text" }.joinToString("\n\n") { it.text }
}

data class SystemReminder(val content: String, val title: String, val body: String) {
    val initiallyCollapsed: Boolean get() = body.length > 600 || body.split('\n').size > 8
}

fun systemReminder(text: String): SystemReminder? {
    val clean = text.replace(Regex("""<!--\s*suzent-agent-inbox:[\s\S]*?-->""", RegexOption.IGNORE_CASE), "").trim()
    if (clean.isEmpty()) return null
    val lines = clean.split('\n')
    val first = lines.first().trim()
    val title = Regex("""^\*\*(.+?)\*\*$""").matchEntire(first)?.groupValues?.get(1)?.trim() ?: first
    return SystemReminder(clean, title, lines.drop(1).joinToString("\n").trim())
}

enum class TriggerKind { Agent, Scheduled, Goal, Other }

/** What started a turn without the user, read the way desktop's triggerRows.ts reads it. */
data class ParsedTrigger(val kind: TriggerKind, val source: String, val body: String, val key: String, val reference: String? = null)

data class TriggerEntry(val trigger: ParsedTrigger, val timestamp: String?)

private val inboxMarker = Regex("""<!--\s*suzent-agent-inbox:[\s\S]*?-->""", RegexOption.IGNORE_CASE)
private val agentHeader = Regex("""^\[Agent message from (.+) \(([^)\n]+)\)]\s*""")
private val scheduledHeader = Regex("""^\*\*Scheduled Task:\s*(.+?)\*\*\s*""")
private val goalHeader = Regex("""^\[Goal mode]\s*""")

fun parseTrigger(text: String): ParsedTrigger {
    val raw = text.replace(inboxMarker, "").trim()
    agentHeader.find(raw)?.let { match ->
        val reference = match.groupValues[2].trim()
        return ParsedTrigger(TriggerKind.Agent, match.groupValues[1].trim(), raw.substring(match.range.last + 1).trim(), "agent:$reference", reference)
    }
    scheduledHeader.find(raw)?.let { match ->
        val source = match.groupValues[1].trim()
        return ParsedTrigger(TriggerKind.Scheduled, source, raw.substring(match.range.last + 1).trim(), "scheduled:$source")
    }
    goalHeader.find(raw)?.let { match -> return ParsedTrigger(TriggerKind.Goal, "", raw.substring(match.range.last + 1).trim(), "goal") }
    val lines = raw.split('\n')
    val first = lines.first().trim()
    val source = (Regex("""^\*\*(.+?)\*\*$""").matchEntire(first)?.groupValues?.get(1) ?: first).trim()
    return ParsedTrigger(TriggerKind.Other, source, lines.drop(1).joinToString("\n").trim(), "other:$source")
}

/** Regent's last message as one readable line: a relayed agent message reads as its sender and first line, never its raw header. */
fun regentPreview(text: String): String {
    if (isQuietReply(text.removeSuffix("..."))) return ""
    val trigger = parseTrigger(text)
    return when (trigger.kind) {
        TriggerKind.Agent -> listOf(trigger.source, triggerPreview(trigger.body)).filter(String::isNotEmpty).joinToString(" · ")
        TriggerKind.Scheduled, TriggerKind.Goal -> triggerPreview(trigger.body).ifEmpty { trigger.source }
        else -> triggerPreview(text.replace(inboxMarker, "").trim())
    }
}

/** The body's first line as plain text. Headings often repeat the sender, so prose wins over them. */
fun triggerPreview(body: String): String {
    val lines = body.split('\n').map(String::trim).filter { it.isNotEmpty() && !Regex("""^[-*_=#\s]+$""").matches(it) }
    val line = lines.firstOrNull { !it.startsWith("#") } ?: lines.firstOrNull() ?: return ""
    return line.replace(Regex("""^#+\s*"""), "").replace(Regex("""^[-*+>]\s+"""), "")
        .replace(Regex("""\*\*(.+?)\*\*"""), "$1").replace(Regex("""`([^`]+)`"""), "$1")
        .replace(Regex("""\[([^\]]+)]\([^)]*\)"""), "$1").trim()
}

enum class TriggerAlert { Blocked, Waiting, Failed }

/** Only session notification headers carry status. Leave ordinary message text alone. */
val ParsedTrigger.alert: TriggerAlert?
    get() {
        if (kind != TriggerKind.Agent) return null
        val header = body.substringBefore('\n').trimEnd()
        if (!header.endsWith('.')) return null
        return when {
            header.startsWith("Task blocked in project ") -> TriggerAlert.Blocked
            header.startsWith("Session waiting on the user in project ") -> TriggerAlert.Waiting
            header.startsWith("Session run failed in project ") -> TriggerAlert.Failed
            else -> null
        }
    }

/** Mirrors is_quiet_reply in suzent/core/heartbeat.py: the token a background turn answers with when it has nothing to report. */
fun isQuietReply(text: String): Boolean {
    val trimmed = text.trim()
    val token = "HEARTBEAT_OK"
    val aside = when {
        trimmed.startsWith(token) -> trimmed.removePrefix(token)
        trimmed.endsWith(token) -> trimmed.removeSuffix(token)
        else -> return false
    }
    return aside.trim().length <= 300
}

private fun DisplayMessage.isTrigger(): Boolean = role in listOf("system_triggered", "trigger")

/** A reply the user sees nothing of: only reasoning or a quiet token. */
fun isSilentReply(row: DisplayMessage): Boolean = row.role == "assistant" && row.files.isEmpty() &&
    row.parts.all { it.type == "reasoning" || (it.type == "text" && (it.text.isBlank() || isQuietReply(it.text))) }

/**
 * Fold background triggers into as few rows as possible, like desktop's buildTriggerPlan:
 * repeats of one trigger that got no reply merge into one row, and a run the agent answered
 * moves onto that answer.
 */
fun foldTriggers(rows: List<DisplayMessage>): List<DisplayMessage> {
    val result = mutableListOf<DisplayMessage>()
    var index = 0
    while (index < rows.size) {
        val row = rows[index]
        if (!row.isTrigger()) { result.add(row); index++; continue }
        val run = mutableListOf<TriggerEntry>()
        var last: DisplayMessage
        var cursor = index
        var silentAfterLast: Boolean
        while (true) {
            last = rows[cursor]
            val trigger = parseTrigger(last.text)
            run.add(TriggerEntry(trigger, last.timestamp))
            var next = cursor + 1
            while (next < rows.size && isSilentReply(rows[next])) next++
            silentAfterLast = next > cursor + 1
            cursor = next
            val following = rows.getOrNull(next)
            if (following == null || !following.isTrigger() || parseTrigger(following.text).key != trigger.key) break
        }
        val reply = rows.getOrNull(cursor)
        if (!silentAfterLast && reply != null && reply.role in listOf("assistant", "tool")) {
            result.add(reply.copy(triggers = run))
            index = cursor + 1
        } else {
            result.add(last.copy(triggers = run))
            index = cursor
        }
    }
    return result
}

private class CitationPattern(val regex: Regex, val needsKnownIds: Boolean = false)

// Models that skip the marker write a joined `citet0_src_1` or copy the `[t0_src_1]`
// label tools print, so those count only when every id resolves. They run first so
// their links are never re-read as brackets. ASCII lookarounds stand in for \b, which
// ICU treats as Unicode-aware and would reject `\u8bf4\u660ecitet0_src_1`.
private val citationPatterns = listOf(
    CitationPattern(Regex("""(?<![A-Za-z0-9_])cite((?:t\d+_src_\d+)(?:\s*,\s*t\d+_src_\d+)*)(?![A-Za-z0-9_])"""), needsKnownIds = true),
    CitationPattern(Regex("""\[((?:[A-Za-z0-9_]+_src_\d+)(?:\s*,\s*[A-Za-z0-9_]+_src_\d+)*)]"""), needsKnownIds = true),
    CitationPattern(Regex("\\[\\[cite:\\s*([^\\]\\n]+?)\\s*]]", RegexOption.IGNORE_CASE)),
    CitationPattern(Regex("\ue200cite\ue202([^\ue201]+)\ue201", RegexOption.IGNORE_CASE)),
    CitationPattern(Regex("\ufffccite\ufffc([A-Za-z0-9_,\\s\ufffc]+)\ufffc", RegexOption.IGNORE_CASE)),
    CitationPattern(Regex("\\bcite[-:]((?:t\\d+_src_\\d+)(?:\\s*,\\s*t\\d+_src_\\d+)*)\\b", RegexOption.IGNORE_CASE)),
)

private fun citationIds(match: MatchResult): List<String> =
    match.groupValues[1].split(',', '\ue202', '\ufffc').map(String::trim).filter(String::isNotEmpty)

fun markdownWithCitationLinks(text: String, sources: List<CitationSource>, badges: Boolean = false): String {
    val byId = sources.associateBy { it.id }
    var occurrence = 0
    return citationPatterns.fold(text) { current, pattern ->
        pattern.regex.replace(current) { match ->
            val ids = citationIds(match)
            if (pattern.needsKnownIds && !ids.all(byId::containsKey)) return@replace match.value
            val primary = ids.firstNotNullOfOrNull(byId::get) ?: return@replace ""
            val suffix = if (ids.size > 1) " +${ids.size - 1}" else ""
            val host = runCatching { java.net.URI(primary.url).host?.removePrefix("www.") }.getOrNull()
            val name = if (badges) (host ?: primary.title.ifEmpty { primary.id }) else primary.title.ifEmpty { primary.id }
            val compact = if (badges && name.length > 26) name.take(26) + "…" else name
            val label = (if (badges) "↗  " else "") + compact.replace("]", "\\]") + suffix
            val scheme = runCatching { java.net.URI(primary.url).scheme?.lowercase() }.getOrNull()
            val target = if (badges) "suzent-citation://sources/" + ids.joinToString(",") { java.net.URLEncoder.encode(it, "UTF-8") } + "#badge-${occurrence++}" else primary.url.replace(">", "%3E")
            if (scheme in listOf("http", "https")) "[$label](<$target>)" else label
        }
    }
}

private fun citationSourceIds(text: String): Set<String> = citationPatterns.flatMap { pattern ->
    pattern.regex.findAll(text).flatMap(::citationIds).toList()
}.toSet()

/** [hideDrafts] while a live turn is shown: it replays the whole run, so the saved draft of it would show twice. */
fun presentMessages(messages: List<ChatMessage>, liveToolIds: Set<String> = emptySet(), indexOffset: Int = 0, hideDrafts: Boolean = false): List<DisplayMessage> {
    val indexedSources = messages.flatMapIndexed { index, message ->
        message.parts.flatMap { part -> part.citationSources.map { index to it } }
    }
    val representedTools = messages.flatMap { it.parts }.filter { it.type == "tool" }
        .map { it.toolCallId }.filter { it.isNotEmpty() }.toSet()
    val rows = messages.mapIndexedNotNull { messageIndex, message ->
        val absIndex = indexOffset + messageIndex
        if (PresentationTokens.compactionSummaryMarkers.any { message.content.contains(it) }) return@mapIndexedNotNull null
        if (hideDrafts && message.streamingDraft && message.role == "assistant") return@mapIndexedNotNull null
        if (message.role == "tool" && (message.toolCallId in representedTools || message.toolCallId in liveToolIds)) return@mapIndexedNotNull null
        val rawParts = when {
            message.role == "tool" -> listOf(MessagePart("tool", toolName = message.name, output = message.content, toolCallId = message.toolCallId))
            message.parts.isEmpty() -> listOf(MessagePart("text", text = message.content))
            else -> message.parts.filter { it.type != "tool" || it.toolCallId !in liveToolIds }
        }
        val visibleParts = if (message.role in listOf("system_triggered", "trigger")) rawParts.map {
            if (it.type == "text") it.copy(text = systemReminder(it.text)?.content.orEmpty()) else it
        } else rawParts
        val parts = normalizeParts(visibleParts)
        if (parts.isEmpty() && message.files.isEmpty()) null else {
            val localSources = rawParts.flatMap { it.citationSources }
            val referencedIds = if (indexedSources.isEmpty()) emptySet() else parts.flatMap { citationSourceIds(it.text) }.toSet()
            val nearbySources = referencedIds.mapNotNull { id ->
                indexedSources.filter { it.second.id == id }.minByOrNull { kotlin.math.abs(it.first - messageIndex) }?.second
            }
            val regentRequest = if (message.role in listOf("system_triggered", "trigger")) parseRegentRequest(message.content) else null
            if (regentRequest != null) DisplayMessage("user", listOf(MessagePart("text", text = regentRequest.text)), emptyList(), message.model, message.timestamp, absIndex, message.files,
                sentBy = REGENT_NAME, forwarded = regentRequest.quoted, regentNote = regentRequest.note)
            else DisplayMessage(message.role, parts, (localSources + nearbySources).distinctBy { it.id }, message.model, message.timestamp, absIndex, message.files,
                sentBy = message.sender, sentVia = message.channel, context = message.context)
        }
    }
    val grouped = mutableListOf<DisplayMessage>()
    rows.forEach { row ->
        val previous = grouped.lastOrNull()
        // Only tool/reasoning tails continue a reply; text and rendered surfaces end it.
        if (previous != null && previous.role in listOf("assistant", "tool") && row.role in listOf("assistant", "tool") &&
            previous.parts.lastOrNull()?.type in listOf("tool", "reasoning") &&
            messages.subList(previous.messageIndex - indexOffset + 1, row.messageIndex - indexOffset + 1).none { it.role in listOf("system_triggered", "trigger") }) {
            grouped[grouped.lastIndex] = DisplayMessage(
                if (previous.role == "assistant" || row.role == "assistant") "assistant" else "tool",
                normalizeParts(previous.parts + row.parts), (previous.citationSources + row.citationSources).distinctBy { it.id },
                row.model ?: previous.model, row.timestamp ?: previous.timestamp, row.messageIndex, firstMessageIndex = previous.firstMessageIndex ?: previous.messageIndex)
        } else grouped.add(row)
    }
    val legacy = legacyWorkedSeconds(messages)
    return foldTriggers(grouped.map { row ->
        val localStart = (row.firstMessageIndex ?: row.messageIndex) - indexOffset
        val localEnd = row.messageIndex - indexOffset
        val span = messages.subList(localStart, localEnd + 1)
        if (row.role in listOf("assistant", "tool")) row.copy(workedSeconds = if (hasRecordedTiming(span)) recordedWorkedSeconds(span) else legacy[localEnd]) else row
    })
}

/** A reply that is only work: it was stopped, or paused, before it said anything. */
fun isWorkOnly(row: DisplayMessage): Boolean = row.role in listOf("assistant", "tool") && row.files.isEmpty() && row.parts.isNotEmpty() &&
    row.parts.all { it.type in listOf("tool", "reasoning") && it.media.isEmpty() }

/**
 * The saved reply a live turn carries on, if any. A run that pauses for an approval is saved without closing text and
 * goes on as a new run; [presentMessages] joins the two once both are saved, so while the second streams they are
 * shown as one turn too, not as a finished reply above it.
 */
fun continuedReply(rows: List<DisplayMessage>, live: List<MessagePart>): DisplayMessage? = rows.lastOrNull()?.takeIf { row ->
    row.role in listOf("assistant", "tool") && row.parts.lastOrNull()?.type in listOf("tool", "reasoning") &&
        live.isNotEmpty() && live.none { it.type == "incoming-message" }
}

fun normalizeParts(parts: List<MessagePart>): List<MessagePart> {
    val result = mutableListOf<MessagePart>()
    parts.forEach { part ->
        if (part.type == "citation-sources") return@forEach
        if (part.type in listOf("text", "reasoning") && part.text.isBlank()) return@forEach
        if (part.type == "tool" && part.toolName.lowercase() in PresentationTokens.ignoredToolNames) return@forEach
        val index = if (part.type == "tool" && part.toolCallId.isNotEmpty()) result.indexOfFirst { it.type == "tool" && it.toolCallId == part.toolCallId } else -1
        if (index < 0) result.add(part) else {
            val old = result[index]
            result[index] = part.copy(toolName = part.toolName.ifEmpty { old.toolName }, args = part.args.ifEmpty { old.args }, output = part.output.ifEmpty { old.output }, state = part.state.ifEmpty { old.state }, outcome = part.outcome.ifEmpty { old.outcome })
        }
    }
    return result
}

private val blockTypes = setOf("text", "a2ui", "incoming-message")

const val REGENT_NAME = "Regent"
private val regentRequestHeader = Regex("""^\[Agent message from [^\n]*\(focal-suzent\)]\s*""")

/** The words Regent sent a session, which the session shows as the person's own request (desktop `focalRequestText`). */
fun regentRequestText(content: String): String? {
    val raw = content.trim()
    if (!regentRequestHeader.containsMatchIn(raw)) return null
    return raw.replace(regentRequestHeader, "").replace(inboxMarker, "").trim().ifEmpty { null }
}

/**
 * Drop a live message the transcript already shows: a message that starts a turn is stored as its own row
 * before the run, and the run announces it too in case the transcript has not loaded it yet.
 */
fun withoutStoredTriggers(parts: List<MessagePart>, messages: List<ChatMessage>): List<MessagePart> {
    if (parts.none { it.type == "incoming-message" && it.persisted }) return parts
    // Only this turn's rows: an earlier turn with the same text (a recurring task) keeps its own.
    val stored = messages.takeLastWhile { it.role in listOf("system_triggered", "trigger") || it.streamingDraft }
        .filter { !it.streamingDraft }.map { it.content }.toMutableList()
    return parts.filterNot { it.type == "incoming-message" && it.persisted && stored.remove(it.text) }
}

/** A hand-off from Regent: the person's own words when Regent passed them on, else Regent's, and Regent's note. */
data class RegentRequest(val text: String, val quoted: Boolean, val note: String?)

// Mirrors USER_WORDS_HEADER / REGENT_NOTE_HEADER in tools/focal/dispatch.py.
private const val USER_WORDS_HEADER = "[The user's own words to Regent]\n"
private const val REGENT_NOTE_HEADER = "\n[Regent's note]\n"

/** Split a hand-off from Regent into the person's words and Regent's note (desktop `parseFocalRequest`). */
fun parseRegentRequest(content: String): RegentRequest? {
    val text = regentRequestText(content) ?: return null
    if (!text.startsWith(USER_WORDS_HEADER)) return RegentRequest(text, quoted = false, note = null)
    val body = text.removePrefix(USER_WORDS_HEADER)
    val split = body.indexOf(REGENT_NOTE_HEADER)
    val words = (if (split >= 0) body.substring(0, split) else body).trim()
    val note = if (split >= 0) body.substring(split + REGENT_NOTE_HEADER.length).trim() else ""
    if (words.isEmpty()) return RegentRequest(note.ifEmpty { text }, quoted = false, note = null)
    return RegentRequest(words, quoted = true, note = note.ifEmpty { null })
}

// Parts are normalized at the history or live-publication boundary.
fun activityChunks(parts: List<MessagePart>): List<List<MessagePart>> {
    val chunks = mutableListOf<MutableList<MessagePart>>()
    parts.forEach { part ->
        if (part.type == "citation-sources" || (part.type in listOf("text", "reasoning") && part.text.isBlank())) return@forEach
        // A surface is a block of its own, like text; tools and reasoning around it keep their own rails.
        if (part.type in blockTypes || chunks.isEmpty() || chunks.last().last().type in blockTypes) chunks.add(mutableListOf(part))
        else chunks.last().add(part)
    }
    return chunks
}

private val activityPathDetailKeys = setOf("file_path", "path", "filePath", "filename")
private val activityDetailKeys = listOf("description", "file_path", "path", "filePath", "filename", "query", "pattern", "command", "url")

/** Last path segment for both POSIX and Windows separators, matching desktop `toolSummary.ts:basename`. */
fun activityBasename(path: String): String {
    val trimmed = path.trim()
    val stripped = trimmed.trimEnd('/', '\\')
    return stripped.split('/', '\\').lastOrNull { it.isNotEmpty() } ?: trimmed
}

/** True when the primary detail shown by [activityToolLabel] came from a file-path argument. */
fun activityToolIsFilePath(part: MessagePart): Boolean {
    val args = runCatching { org.json.JSONObject(part.args) }.getOrNull() ?: return false
    val key = activityDetailKeys.firstOrNull { (args.opt(it) as? String)?.trim()?.isNotEmpty() == true } ?: return false
    return key in activityPathDetailKeys
}

fun activityToolLabel(part: MessagePart): String {
    val name = canonicalActivityTool(part.toolName).replace('_', ' ')
    val args = runCatching { org.json.JSONObject(part.args) }.getOrNull()
    val entry = activityDetailKeys.firstNotNullOfOrNull { key ->
        (args?.opt(key) as? String)?.trim()?.takeIf(String::isNotEmpty)?.let { key to it }
    } ?: return name
    val (key, raw) = entry
    val firstLine = raw.lineSequence().first()
    val detail = if (key in activityPathDetailKeys) activityBasename(firstLine) else firstLine
    return "$name: ${detail.take(80)}"
}

fun activityStepCount(parts: List<MessagePart>): Int = parts.withIndex().count { (index, part) ->
    part.type == "tool" || (part.type == "reasoning" && (index == 0 || parts[index - 1].type != "reasoning"))
}

private val activityCategories = mapOf(
    "run_command" to "commands", "start_command" to "commands",
    "web_search" to "searches", "glob_search" to "searches", "grep_search" to "searches", "memory_search" to "searches", "session_search" to "searches",
    "webpage_fetch" to "web", "browser_action" to "web",
    "agent" to "delegated", "agent_list" to "agents", "agent_read" to "agents", "agent_send" to "agents", "agent_stop" to "agents",
    "create_tasks" to "tasks", "update_task" to "tasks", "list_tasks" to "tasks", "manage_goal" to "tasks",
    "memory_update" to "memory", "update_notes" to "memory", "skill_execute" to "skills",
)

/** Desktop's summarizeActivity (activitySummary.ts): one count per category, in first-seen order. */
fun activitySummary(parts: List<MessagePart>, live: Boolean): List<Pair<String, Int>> {
    val counts = linkedMapOf<String, Int>()
    val files = mapOf("read" to mutableSetOf<String>(), "changed" to mutableSetOf())
    for (part in parts.filter { it.type == "tool" }) {
        val name = canonicalActivityTool(part.toolName)
        val args by lazy { runCatching { org.json.JSONObject(part.args) }.getOrNull() }
        val category = when {
            activityFailed(part) -> "failed"
            live && part.state == "running" -> "running"
            name == "agent_dispatch" -> if (args?.opt("agent_id") == "new") "delegated" else "agents"
            name in activityCategories -> activityCategories.getValue(name)
            name in listOf("read_file", "write_file", "edit_file") -> {
                val path = listOf("file_path", "path", "filePath", "filename").firstNotNullOfOrNull {
                    (args?.opt(it) as? String)?.trim()?.takeIf(String::isNotEmpty)
                }
                if (path == null) "other" else {
                    val kind = if (name == "read_file") "read" else "changed"
                    if (!files.getValue(kind).add(path.replace('\\', '/').removePrefix("./"))) continue
                    kind
                }
            }
            else -> "other"
        }
        counts[category] = (counts[category] ?: 0) + 1
    }
    // "Other" only reads right beside something it is other than.
    val others = counts["other"]
    if (others != null && counts.keys.all { it in listOf("other", "failed", "running") }) {
        counts.remove("other")
        counts["tools"] = others
    }
    return counts.toList()
}

fun canonicalActivityTool(tool: String): String {
    val name = tool.trim().substringAfterLast("__").replace(Regex("([a-z0-9])([A-Z])"), "$1_$2")
        .replace(Regex("[\\s-]+"), "_").lowercase()
    return when (name) {
        "read" -> "read_file"
        "write" -> "write_file"
        "edit", "multiedit", "notebookedit" -> "edit_file"
        "bash", "bash_execute", "shell" -> "run_command"
        "glob" -> "glob_search"
        "grep" -> "grep_search"
        "websearch" -> "web_search"
        "bashoutput", "process_manage" -> "check_command"
        "killshell" -> "stop_command"
        "webfetch", "web_fetch" -> "webpage_fetch"
        "task" -> "agent"
        "todowrite" -> "create_tasks"
        else -> name
    }
}

class LiveActivityBuffer {
    private val parts = mutableListOf<MessagePart>()
    private val sources = LinkedHashMap<String, CitationSource>()
    private var textId = ""
    private var reasonIndex = -1
    private val startedArgs = mutableSetOf<String>()
    private var dirty = false
    private var cursor = StreamRecovery()

    // A detached reader may still have frames in flight. Never share its mutable
    // accumulator with the new connection or advance past a partially applied reset.
    @Synchronized fun fork() = LiveActivityBuffer().also {
        it.parts.addAll(parts)
        it.sources.putAll(sources)
        it.textId = textId
        it.reasonIndex = reasonIndex
        it.startedArgs.addAll(startedArgs)
        it.dirty = true
        it.cursor = cursor.cursor()
    }

    @Synchronized fun recovery() = cursor.cursor()

    @Synchronized fun applyFrame(events: List<org.json.JSONObject>, recovery: StreamRecovery) {
        events.forEach { consume(it) }
        cursor = recovery.cursor()
    }

    @Synchronized fun drain(): List<MessagePart>? = if (!dirty) null else normalizeParts(parts).also { dirty = false }
    @Synchronized fun citationSources(): List<CitationSource> = sources.values.toList()
    @Synchronized fun consume(event: org.json.JSONObject) {
        val type = event.optString("type")
        val id = event.optString("toolCallId")
        val delta = event.optString("delta")
        fun tool(update: (MessagePart) -> MessagePart) {
            if (id.isEmpty()) return
            var index = parts.indexOfFirst { it.type == "tool" && it.toolCallId == id }
            if (index < 0) { index = parts.size; parts.add(MessagePart("tool", toolCallId = id, state = "running")) }
            parts[index] = update(parts[index])
        }
        when (type) {
            "STREAM_RESET" -> { parts.clear(); sources.clear(); startedArgs.clear(); reasonIndex = -1; textId = "" }
            "TEXT_MESSAGE_START" -> { textId = event.optString("messageId"); parts.add(MessagePart("text", messageId = textId)) }
            "TEXT_MESSAGE_CONTENT" -> {
                val index = parts.indexOfLast { it.type == "text" && it.messageId == event.optString("messageId", textId) }
                if (index < 0) parts.add(MessagePart("text", delta, messageId = event.optString("messageId", textId)))
                else parts[index] = parts[index].copy(text = parts[index].text + delta)
            }
            "THINKING_START", "THINKING_TEXT_MESSAGE_START", "REASONING_START", "REASONING_MESSAGE_START" -> {
                if (reasonIndex < 0 || parts[reasonIndex].state != "running") { reasonIndex = parts.size; parts.add(MessagePart("reasoning", state = "running")) }
            }
            "THINKING_TEXT_MESSAGE_CONTENT", "REASONING_MESSAGE_CONTENT", "REASONING_MESSAGE_CHUNK" -> {
                if (reasonIndex < 0) { reasonIndex = parts.size; parts.add(MessagePart("reasoning", state = "running")) }
                parts[reasonIndex] = parts[reasonIndex].copy(text = parts[reasonIndex].text + delta)
            }
            "THINKING_END", "THINKING_TEXT_MESSAGE_END", "REASONING_END", "REASONING_MESSAGE_END" -> {
                if (reasonIndex >= 0) parts[reasonIndex] = parts[reasonIndex].copy(state = "completed")
                reasonIndex = -1
            }
            "TOOL_CALL_START" -> { startedArgs.remove(id); tool { it.copy(toolName = event.optString("toolCallName"), state = "running") } }
            "TOOL_CALL_ARGS" -> tool { it.copy(args = (if (startedArgs.add(id)) "" else it.args) + delta) }
            "TOOL_CALL_RESULT" -> tool { it.copy(output = (event.opt("content") ?: event.opt("output") ?: event.opt("result") ?: "").toString(), state = "completed", outcome = event.opt("outcome") as? String ?: "") }
            "CUSTOM" -> {
                val value = event.optJSONObject("value") ?: return
                when (event.optString("name")) {
                    "a2ui.render" -> {
                        val surface = A2UISurface.parse(value)
                        // A later render of the same id replaces the earlier one in place.
                        val index = parts.indexOfFirst { it.type == "a2ui" && it.surface?.id == surface.id }
                        if (index >= 0) parts[index] = parts[index].copy(surface = surface) else parts.add(MessagePart("a2ui", surface = surface))
                    }
                    "a2ui.resolved" -> parts.removeAll { it.type == "a2ui" && it.surface?.deferred == true && it.surface.id == value.optString("surfaceId") }
                    "model_recovery" -> {
                        while (parts.isNotEmpty()) {
                            val last = parts.last()
                            val unfinishedCall = last.type == "tool" && last.state == "running" && last.output.isEmpty()
                            if (last.type != "text" && last.type != "reasoning" && !unfinishedCall) break
                            if (last.type == "tool" && last.toolCallId.isNotEmpty()) startedArgs.remove(last.toolCallId)
                            parts.removeAt(parts.lastIndex)
                        }
                        reasonIndex = -1
                    }
                    "incoming_message" -> {
                        val content = value.optString("content")
                        if (content.isNotEmpty()) parts.add(MessagePart("incoming-message", text = content, persisted = value.optBoolean("persisted"))) else return
                    }
                    "heartbeat_ok" -> parts.removeAll { it.type == "text" }
                    "citation_sources" -> {
                        val sourcesArray = value.optJSONArray("sources") ?: return
                        val incoming = (0 until sourcesArray.length()).mapNotNull { idx ->
                            sourcesArray.optJSONObject(idx)?.let { src ->
                                CitationSource(
                                    src.optString("id"), src.optString("type"), src.optString("title"),
                                    src.optString("url"), src.optString("snippet"), src.optString("favicon")
                                )
                            }
                        }
                        if (incoming.isEmpty()) return
                        incoming.forEach { sources[it.id] = it }
                    }
                    "tool_call_outcome" -> {
                        val toolId = value.optString("toolCallId")
                        val index = parts.indexOfLast { it.type == "tool" && it.toolCallId == toolId }
                        if (index >= 0) parts[index] = parts[index].copy(outcome = value.opt("outcome") as? String ?: "")
                        else return
                    }
                    "tool_media" -> {
                        val toolId = value.optString("toolCallId")
                        val items = value.optJSONArray("media")?.let { array ->
                            (0 until array.length()).mapNotNull { idx -> array.optJSONObject(idx)?.let(MediaItem::parse) }
                        }.orEmpty()
                        val index = parts.indexOfLast { it.type == "tool" && it.toolCallId == toolId }
                        if (index >= 0 && items.isNotEmpty()) parts[index] = parts[index].copy(media = items)
                        else return
                    }
                    "tool_approval_request" -> {
                        val toolId = value.optString("toolCallId")
                        val index = parts.indexOfFirst { it.type == "tool" && it.toolCallId == toolId }
                        val part = (if (index >= 0) parts[index] else MessagePart("tool", toolCallId = toolId)).copy(toolName = value.optString("toolName"), args = value.opt("args")?.toString() ?: "", state = "approval-requested")
                        if (index < 0) parts.add(part) else parts[index] = part
                    }
                    "tool_approval_result" -> {
                        val index = parts.indexOfFirst { it.type == "tool" && it.toolCallId == value.optString("toolCallId") }
                        if (index >= 0) parts[index] = parts[index].copy(output = (value.opt("output") ?: value.opt("content") ?: value.opt("result") ?: "").toString(), state = if (value.optString("status") == "executed") "completed" else "error")
                    }
                    else -> return
                }
            }
            else -> return
        }
        dirty = true
    }
}

fun showAssemblyBadge(parts: List<MessagePart>, streaming: Boolean): Boolean =
    streaming && parts.none { it.type != "text" || it.text.isNotBlank() }

enum class BotPlacement { None, Assembly, Rail, Footer }

fun botPlacement(parts: List<MessagePart>, live: Boolean, latest: Boolean, regent: Boolean): BotPlacement {
    if (regent) return BotPlacement.None
    val pending = parts.any { it.type == "tool" && it.state == "approval-requested" && it.output.isEmpty() }
    if (!live && !latest && !pending) return BotPlacement.None
    if (showAssemblyBadge(parts, live)) return BotPlacement.Assembly
    val content = parts.filterNot { it.type in listOf("citation-sources", "incoming-message") || it.type == "text" && it.text.isBlank() }
    if (pending || live && content.lastOrNull()?.type in listOf("tool", "reasoning")) return BotPlacement.Rail
    return BotPlacement.Footer
}

private val listPreviewLead = Regex("""^(#{1,6}|[-*+>]|\d+[.)])\s+""")
private val listPreviewMarks = Regex("""\*\*|__|`""")
private val listPreviewLink = Regex("""\[([^\]]*)\]\([^)]*\)""")

/**
 * One quiet line of a chat's latest message for the list: Markdown marks flattened away, headings and table rows
 * dropped when body text follows them, and each line closed as a sentence so lines do not run together.
 */
fun chatListPreview(text: String?): String? {
    val lines = text?.lines().orEmpty().mapNotNull { raw ->
        var trimmed = raw.trim()
        // A table row reads as a heading would: kept only when nothing else is said, and its pipes dropped.
        if (trimmed.startsWith("|")) {
            val cells = trimmed.split("|").map(String::trim).filter { cell -> cell.isNotEmpty() && cell.any { it !in "-: " } }
            if (cells.isEmpty()) return@mapNotNull null
            trimmed = "# " + cells.joinToString(", ")
        }
        val line = trimmed.replaceFirst(listPreviewLead, "").replace(listPreviewMarks, "").replace(listPreviewLink, "$1").trim()
        if (line.isEmpty()) null else line to trimmed.startsWith("#")
    }
    val body = if (lines.any { !it.second }) lines.filter { !it.second } else lines
    if (body.isEmpty()) return null
    val result = StringBuilder()
    body.forEachIndexed { index, (line, _) ->
        result.lastOrNull()?.let { if (!it.isWide()) result.append(' ') }
        result.append(line)
        val last = line.last()
        if (index < body.lastIndex && last !in ".!?:;,。！？：；，…") result.append(if (last.isWide()) '。' else '.')
    }
    return result.toString()
}

/** CJK and full-width text, which runs on without spaces. */
private fun Char.isWide(): Boolean = code >= 0x2E80
