package com.suzent.mobile

import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import org.json.JSONArray
import org.json.JSONObject

data class Backend(val origin: HttpUrl) {
    companion object {
        fun parse(raw: String, allowHttp: Boolean = false): Backend {
            val url = requireNotNull(raw.trim().toHttpUrlOrNull())
            require(url.isHttps || allowHttp)
            require(url.username.isEmpty() && url.password.isEmpty())
            require(url.encodedPath == "/" && url.query == null && url.fragment == null)
            return Backend(url)
        }
    }
    fun endpoint(path: String): HttpUrl = origin.newBuilder().addPathSegments(path).build()
}

data class FileAttachment(val filename: String, val mimeType: String, val media: MediaItem? = null)
data class ChatMessage(val role: String, val content: String, val parts: List<MessagePart> = emptyList(),
    val name: String = "", val toolCallId: String = "", val model: String? = null, val timestamp: String? = null,
    val files: List<FileAttachment> = emptyList(), val runTimings: List<RunTiming> = emptyList(),
    val runID: String? = null, val runStartedAt: String? = null, val runFinishedAt: String? = null,
    val runActiveSeconds: Double? = null, val lastActivityAt: String? = null,
    /** Who a prompt came from when someone other than the person typed it here (an ACP client, a chat app). */
    val sender: String? = null, val channel: String? = null, val context: String? = null,
    /** The reply still streaming, as the desktop last saved it; the live stream shows the same turn. */
    val streamingDraft: Boolean = false)
data class RegentStatus(
    val waiting: Int = 0,
    val unread: Int = 0,
    val lastMessageAt: String? = null,
    val running: Int = 0,
    val lastMessage: String? = null,
    val hasBlockingWait: Boolean = false,
)

data class Chat(val id: String, val title: String, val running: Boolean, val messages: List<ChatMessage>,
    val projectId: String? = null, val projectName: String? = null, val model: String? = null, val models: List<String> = emptyList(), val pinned: Boolean = false, val platform: String? = null, val parentChatId: String? = null, val regent: RegentStatus? = null, val unread: Int = 0,
    /** When the chat last changed; older desktops omit it. */
    val updatedAt: String? = null,
    /** The desktop's plain-text summary of the latest message, for the list. */
    val lastMessage: String? = null,
    /** The external agent an ACP chat runs on; null for Suzent's own runtime. */
    val acpAgent: String? = null,
    /** The conversation this one was branched from, when this phone may open it. */
    val forkedFromId: String? = null, val forkedFromTitle: String? = null,
    /** Message window metadata when the desktop supports paginated transcripts. */
    val totalMessages: Int? = null, val messageOffset: Int = 0, val hasMoreMessages: Boolean = false) {
    val isRegent: Boolean get() = platform == "focal"
    val hasOlderMessages: Boolean get() = hasMoreMessages && messageOffset > 0
    companion object {
        fun parse(json: JSONObject): Chat {
            val messages = json.optJSONArray("messages") ?: JSONArray()
            return Chat(json.getString("id"), json.optString("title"), json.optBoolean("isRunning"),
                (0 until messages.length()).mapNotNull { index ->
                    val item = messages.optJSONObject(index) ?: return@mapNotNull null
                    val parts = item.optJSONArray("parts") ?: JSONArray()
                    val files = item.optJSONArray("files") ?: JSONArray()
                    ChatMessage(item.optString("role", "assistant"), item.opt("content") as? String ?: "",
                        (0 until parts.length()).mapNotNull { partIndex ->
                            val part = parts.optJSONObject(partIndex) ?: return@mapNotNull null
                            val sources = part.optJSONArray("citationSources") ?: JSONArray()
                            MessagePart(part.optString("type"), part.optString("text"), part.optString("toolName"),
                                part.optString("args"), part.optString("output"), part.optString("toolCallId"), part.optString("state"),
                                outcome = part.opt("outcome") as? String ?: "", truncated = part.optBoolean("truncated"),
                                surface = part.optJSONObject("surface")?.let(A2UISurface::parse),
                                media = part.optJSONArray("media")?.let { items -> (0 until items.length()).mapNotNull { mediaIndex ->
                                    items.optJSONObject(mediaIndex)?.let { item -> MediaItem(item.optString("id"), item.optString("kind"), item.optString("name")) }
                                        ?.takeIf { it.id.matches(Regex("^[0-9a-f]{32}$")) && it.kind in setOf("image", "video", "audio", "file") }
                                } } ?: emptyList(),
                                citationSources = (0 until sources.length()).mapNotNull { sourceIndex ->
                                    sources.optJSONObject(sourceIndex)?.let { source -> CitationSource(
                                        source.optString("id"), source.optString("type"), source.optString("title"),
                                        source.optString("url"), source.optString("snippet"), source.optString("favicon")) }
                                })
                        }, item.optString("name"), item.optString("tool_call_id"), item.opt("model") as? String, item.opt("timestamp") as? String,
                        (0 until files.length()).mapNotNull { fileIndex ->
                            files.optJSONObject(fileIndex)?.let { file -> FileAttachment(file.optString("filename"), file.optString("mime_type"),
                                file.optJSONObject("media")?.let { MediaItem(it.optString("id"), it.optString("kind"), it.optString("name")) }
                                    ?.takeIf { it.id.matches(Regex("^[0-9a-f]{32}$")) && it.kind == "image" }) }
                        }, runTimings = item.optJSONArray("run_timings")?.let { runs -> (0 until runs.length()).mapNotNull { runs.optJSONObject(it)?.let(RunTiming::parse) } } ?: emptyList(),
                        runID = item.opt("_streaming_run_id") as? String, runStartedAt = item.opt("run_started_at") as? String,
                        runFinishedAt = item.opt("run_finished_at") as? String, runActiveSeconds = (item.opt("run_active_seconds") as? Number)?.toDouble(),
                        lastActivityAt = item.opt("turn_last_activity_at") as? String,
                        sender = item.optJSONObject("metadata")?.optString("sender")?.takeIf(String::isNotBlank),
                        channel = item.optJSONObject("metadata")?.optString("channel")?.takeIf(String::isNotBlank),
                        context = item.optJSONObject("metadata")?.optString("context")?.takeIf(String::isNotBlank),
                        streamingDraft = item.optBoolean("_streaming_draft"))
                }, projectId = json.opt("projectId") as? String, projectName = json.opt("projectName") as? String,
                regent = json.optJSONObject("regent")?.let {
                    RegentStatus(
                        waiting = it.optInt("waiting"),
                        unread = it.optInt("unread"),
                        lastMessageAt = it.opt("lastMessageAt") as? String,
                        running = it.optInt("running"),
                        lastMessage = (it.opt("lastMessage") as? String)?.takeIf(String::isNotBlank),
                        hasBlockingWait = it.optBoolean("hasBlockingWait"),
                    )
                },
                platform = json.opt("platform") as? String, parentChatId = json.opt("parentChatId") as? String,
                updatedAt = json.opt("updatedAt") as? String,
                lastMessage = (json.opt("lastMessage") as? String)?.takeIf(String::isNotBlank),
                pinned = json.optBoolean("pinned"), unread = json.optInt("unreadCount"), model = json.opt("model") as? String, models = json.optJSONArray("models")?.let { a -> (0 until a.length()).map { a.getString(it) } } ?: emptyList(),
                acpAgent = (json.opt("acpAgentName") as? String)?.takeIf { json.optString("runtime") == "acp" && it.isNotBlank() },
                forkedFromId = (json.opt("forkedFromChatId") as? String)?.takeIf(String::isNotBlank),
                forkedFromTitle = json.opt("forkedFromChatTitle") as? String,
                totalMessages = if (json.has("totalMessages") && !json.isNull("totalMessages")) json.optInt("totalMessages") else null,
                messageOffset = json.optInt("messageOffset", 0),
                hasMoreMessages = json.optBoolean("hasMoreMessages", false))
        }
    }
}

data class ScheduledTask(val id: String, val name: String, val chatId: String?, val active: Boolean,
    val running: Boolean, val nextRunAt: String?, val lastRunAt: String?, val hasError: Boolean,
    val chatUpdatedAt: String? = null, val lastRunFinishedAt: String? = null) {
    companion object {
        fun parse(json: JSONObject): ScheduledTask = ScheduledTask(json.getString("id"), json.getString("name"),
            json.opt("chatId") as? String, json.getBoolean("active"), json.optBoolean("isRunning"),
            json.opt("nextRunAt") as? String, json.opt("lastRunAt") as? String, json.optBoolean("hasError"),
            json.opt("chatUpdatedAt") as? String, json.opt("lastRunFinishedAt") as? String)
    }
}

data class RegentTodo(val id: Int, val kind: String, val title: String, val outcome: String?, val options: List<String>) {
    fun draft(option: String, after: String): String {
        val quote = "> $title\n\n"
        for (previous in options) {
            val reply = quote + previous
            if (after == reply || after.endsWith("\n\n$reply")) return after.removeSuffix(reply) + quote + option
        }
        return (if (after.isEmpty()) "" else "$after\n\n") + quote + option
    }

    companion object {
        fun parse(value: JSONObject): RegentTodo {
            val options = value.optJSONArray("options") ?: JSONArray()
            return RegentTodo(value.optInt("id"), value.optString("kind"), value.optString("title"),
                value.opt("outcome") as? String, (0 until options.length()).mapNotNull { options.opt(it) as? String })
        }
    }
}

data class RegentStep(val id: Int, val title: String, val why: String, val projectName: String?) {
    val message: String get() {
        val reason = if (projectName.isNullOrBlank()) why else "$projectName: $why"
        return "$title\n\n> $reason"
    }

    fun appendTo(draft: String): String {
        val text = message
        if (draft.isBlank()) return text
        if (("\n\n$draft\n\n").contains("\n\n$text\n\n")) return draft
        return "$draft\n\n$text"
    }

    fun matchesDraft(draft: String, hasAttachments: Boolean): Boolean = !hasAttachments && draft == message
}

data class RegentBoard(val chats: List<ChatBoardRow> = emptyList(), val nextSteps: List<RegentStep> = emptyList(),
                       val stepActions: Boolean = false) {
    companion object {
        fun parse(json: JSONObject): RegentBoard {
            val steps = json.optJSONArray("nextSteps") ?: JSONArray()
            return RegentBoard(ChatBoardRow.parseList(json), (0 until steps.length()).mapNotNull { index ->
                val step = steps.optJSONObject(index) ?: return@mapNotNull null
                RegentStep(step.optInt("id"), step.optString("title"), step.optString("why"), step.opt("projectName") as? String)
            }, stepActions = json.optBoolean("stepActions"))
        }
    }
}

/** One chat on Regent's board: where it stands for the user, as the desktop's left board shows it. */
data class ChatBoardRow(
    val chatId: String,
    val title: String,
    val projectName: String?,
    val state: State,
    /** question, approval, task (blocked) or reply. */
    val waitingKind: String?,
    val waitingReason: String?,
    val summary: String?,
    val lastActiveAt: String?,
    val openTasks: Int,
    val doneTasks: Int,
    val projectId: String? = null,
    val todo: RegentTodo? = null,
    val resolvedAt: String? = null,
    val prNumber: Int? = null,
) {
    enum class State { WAITING, RUNNING, IDLE, RESOLVED }

    /** A question or an approval stops the chat outright, so it sorts ahead of other waits. */
    val blocksChat: Boolean get() = waitingKind == "question" || waitingKind == "approval"

    companion object {
        fun parse(json: JSONObject): ChatBoardRow? {
            val state = runCatching { State.valueOf(json.optString("state").uppercase()) }.getOrNull() ?: return null
            val id = json.optString("chatId").ifEmpty { return null }
            return ChatBoardRow(id, json.optString("title"), json.opt("projectName") as? String, state,
                json.opt("waitingKind") as? String, json.opt("waitingReason") as? String, json.opt("summary") as? String,
                json.opt("lastActiveAt") as? String, json.optInt("openTasks"), json.optInt("doneTasks"),
                projectId = (json.opt("projectId") as? String)?.takeIf(String::isNotBlank),
                todo = json.optJSONObject("todo")?.let(RegentTodo::parse),
                resolvedAt = json.opt("resolvedAt") as? String,
                prNumber = json.optJSONObject("pr")?.optInt("number")?.takeIf { it > 0 })
        }

        fun parseList(json: JSONObject): List<ChatBoardRow> = json.optJSONArray("chats")?.let { rows ->
            (0 until rows.length()).mapNotNull { rows.optJSONObject(it)?.let(::parse) }
        }.orEmpty()
    }
}

/** A conversation's plan and context headline, as the desktop sidebar overview shows them. */
data class ChatOverview(
    val goal: Goal?,
    val tasks: List<PlanTask>,
    val context: Context,
    val workQueue: List<WorkChat>? = null,
    val regentPanel: RegentPanel? = null,
) {
    data class WorkChat(
        val chatId: String,
        val title: String,
        val projectName: String?,
        val state: String,
        val waitingKind: String?,
        val waitingReason: String?,
        val summary: String?,
        val projectId: String? = null,
        val lastActiveAt: String? = null,
        val openTasks: Int = 0,
        val doneTasks: Int = 0,
    ) {
        val blocksChat: Boolean get() = waitingKind == "question" || waitingKind == "approval"
    }
    data class RegentPanel(
        val heartbeat: Heartbeat?,
        val wakeups: List<Wakeup>,
        val mailboxUnread: Int,
        val mailboxPreview: List<MailboxPreview>,
    ) {
        data class Heartbeat(val enabled: Boolean, val intervalMinutes: Int?, val running: Boolean)
        data class Wakeup(val id: Int, val name: String, val kind: String, val schedule: String, val nextRunAt: String?, val lastError: String?)
        data class MailboxPreview(val id: Int, val title: String, val summary: String?, val createdAt: String?)
    }
    data class Goal(val objective: String, val status: String, val turnsElapsed: Int?, val maxTurns: Int?)
    data class PlanTask(val id: String, val title: String, val activeForm: String?, val status: String) {
        val isDone: Boolean get() = status == "completed" || status == "cancelled"
    }
    data class Category(val id: String, val tokens: Int)
    data class Context(val usedTokens: Int?, val limit: Int?, val percent: Double?, val reserveTokens: Int?, val categories: List<Category>)

    val completedCount: Int get() = tasks.count { it.status == "completed" }

    companion object {
        private fun JSONObject.optIntOrNull(key: String): Int? = if (isNull(key)) null else optInt(key)

        fun parse(json: JSONObject): ChatOverview {
            val goal = json.optJSONObject("goal")?.let {
                Goal(it.getString("objective"), it.getString("status"), it.optIntOrNull("turnsElapsed"), it.optIntOrNull("maxTurns"))
            }
            val taskArray = json.optJSONArray("tasks") ?: JSONArray()
            val tasks = (0 until taskArray.length()).map {
                val task = taskArray.getJSONObject(it)
                PlanTask(task.getString("id"), task.getString("title"), task.opt("activeForm") as? String, task.optString("status", "pending"))
            }
            val context = json.optJSONObject("context") ?: JSONObject()
            val categoryArray = context.optJSONArray("categories") ?: JSONArray()
            val categories = (0 until categoryArray.length()).map {
                val category = categoryArray.getJSONObject(it)
                Category(category.getString("id"), category.getInt("tokens"))
            }
            val workQueue = json.optJSONArray("workQueue")?.let { rows ->
                (0 until rows.length()).mapNotNull { index ->
                    rows.optJSONObject(index)?.let { row ->
                        WorkChat(
                            chatId = row.optString("chatId"),
                            title = row.optString("title"),
                            projectName = row.opt("projectName") as? String,
                            state = row.optString("state"),
                            waitingKind = row.opt("waitingKind") as? String,
                            waitingReason = row.opt("waitingReason") as? String,
                            summary = row.opt("summary") as? String,
                            projectId = row.opt("projectId") as? String,
                            lastActiveAt = row.opt("lastActiveAt") as? String,
                            openTasks = row.optInt("openTasks"),
                            doneTasks = row.optInt("doneTasks"),
                        )
                    }?.takeIf { it.chatId.isNotEmpty() && it.state in setOf("waiting", "running") }
                }
            }
            val regentPanel = json.optJSONObject("regentPanel")?.let { panel ->
                val hb = panel.optJSONObject("heartbeat")?.let {
                    RegentPanel.Heartbeat(it.optBoolean("enabled"), it.optIntOrNull("intervalMinutes"), it.optBoolean("running"))
                }
                val wakeupsArr = panel.optJSONArray("wakeups") ?: JSONArray()
                val wakeups = (0 until wakeupsArr.length()).mapNotNull { idx ->
                    wakeupsArr.optJSONObject(idx)?.let { w ->
                        RegentPanel.Wakeup(
                            id = w.optInt("id"),
                            name = w.optString("name"),
                            kind = w.optString("kind", "reminder"),
                            schedule = w.optString("schedule"),
                            nextRunAt = w.opt("nextRunAt") as? String,
                            lastError = w.opt("lastError") as? String,
                        )
                    }?.takeIf { it.id > 0 }
                }
                val mailArr = panel.optJSONArray("mailboxPreview") ?: JSONArray()
                val mail = (0 until mailArr.length()).mapNotNull { idx ->
                    mailArr.optJSONObject(idx)?.let { m ->
                        RegentPanel.MailboxPreview(
                            id = m.optInt("id"),
                            title = m.optString("title"),
                            summary = (m.opt("summary") as? String)?.takeIf(String::isNotBlank),
                            createdAt = m.opt("createdAt") as? String,
                        )
                    }?.takeIf { it.id > 0 }
                }
                RegentPanel(hb, wakeups, panel.optInt("mailboxUnread"), mail)
            }
            return ChatOverview(
                goal,
                tasks,
                Context(context.optIntOrNull("usedTokens"), context.optIntOrNull("limit"),
                    if (context.isNull("percent")) null else context.optDouble("percent"), context.optIntOrNull("reserveTokens"), categories),
                workQueue,
                regentPanel,
            )
        }
    }
}

/** [running] and [unread] cover the whole project, so a collapsed one still shows activity. */
data class Project(val id: String, val name: String, val chatCount: Int? = null, val running: Boolean = false, val unread: Boolean = false)

class SSEDecoder {
    private val lines = mutableListOf<String>()
    fun consume(raw: String): String? {
        val line = raw.removeSuffix("\r")
        if (line.isEmpty()) {
            val payload = if (lines.isEmpty()) null else lines.joinToString("\n")
            lines.clear()
            return payload
        }
        if (line.startsWith("data:")) lines.add(line.drop(5).removePrefix(" "))
        return null
    }
}

object NodeProtocol {
    fun connect(name: String, platform: String, token: String): JSONObject = JSONObject()
        .put("type", "connect").put("display_name", name).put("platform", platform)
        .put("device_token", token).put("capabilities", JSONArray().put(JSONObject()
            .put("name", "device.status").put("description", "Foreground device availability")
            .put("params_schema", JSONObject()))
            .put(JSONObject().put("name", "location.get")
                .put("description", "Ask the user to share where this phone is, once. They see the reason and may decline.")
                .put("params_schema", JSONObject().put("reason", "str, required: why, in the user's language")
                    .put("precise", "bool: exact position; otherwise about 1 km"))
                .put("timeout", LocationRequest.TIMEOUT_SECONDS)))

    fun reply(message: JSONObject, platform: String): JSONObject? = when (message.optString("type")) {
        "ping" -> JSONObject().put("type", "pong")
        "invoke" -> if (!message.has("request_id")) null else {
            val result = JSONObject().put("type", "result").put("request_id", message.getString("request_id"))
            if (message.optString("command") == "device.status") {
                result.put("success", true).put("result", JSONObject().put("platform", platform).put("foreground", true))
            } else result.put("success", false).put("error", "Unsupported capability")
        }
        else -> null
    }
}


data class ModelCatalog(val models: List<String>, val starredModels: Set<String>, val canManage: Boolean) {
    companion object {
        fun parse(value: JSONObject) = ModelCatalog(value.getJSONArray("models").let { list ->
            (0 until list.length()).map { list.getString(it) }
        }, value.getJSONArray("starredModels").let { list ->
            (0 until list.length()).map { list.getString(it) }.toSet()
        }, value.getBoolean("canManage"))
    }
}
