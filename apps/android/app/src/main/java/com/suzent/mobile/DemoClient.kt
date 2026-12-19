package com.suzent.mobile

import java.io.File
import java.time.Instant
import java.util.Locale
import java.util.UUID
import kotlinx.coroutines.delay
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import org.json.JSONArray
import org.json.JSONObject

/** A local workspace with scripted replies. It has no HTTP client, model key, or pairing token. */
class DemoClient(fixture: String, private val storage: File? = null, language: String = Locale.getDefault().language,
                 private val streamDurationMillis: Long = 4000,
                 /** Opens a bundled sample file by asset name; without it the demo lists no files. */
                 private val asset: ((String) -> java.io.InputStream)? = null) : MobileClient {
    private data class Run(val id: String = UUID.randomUUID().toString(), var text: String,
        var started: Long = System.nanoTime(), var pending: Boolean, val tool: Boolean,
        var decision: Boolean? = null, var visible: Int = 0)
    private val strings = JSONObject(fixture).getJSONObject(if (language.startsWith("zh")) "zh" else "en")
    private var records = JSONArray(strings.getJSONArray("chats").toString())
    private val runs = mutableMapOf<String, Run>()
    private val uploads = mutableMapOf<String, Pair<String, JSONObject>>()
    override val supportsAttachments = true
    override val supportsScheduledTasks = true
    override val supportsChatOverview = true
    override val supportsChatStates = true
    private val boardResolved = mutableMapOf<String, Boolean>()

    /** Sample board rows stamped relative to when the demo opened; resolving one moves it to Resolved. */
    override suspend fun chatBoard(): List<ChatBoardRow> {
        val present = objects(records).associateBy { it.getString("id") }
        return objects(strings.optJSONArray("board") ?: JSONArray()).mapNotNull { fixture ->
            val row = JSONObject(fixture.toString())
            val id = row.getString("chatId")
            val record = present[id] ?: return@mapNotNull null
            row.put("title", record.optString("title"))
            row.put("lastActiveAt", opened.minusSeconds(60L * row.optInt("minutesAgo")).toString()); row.remove("minutesAgo")
            if (runs.containsKey(id)) row.put("state", "running")
            when (boardResolved[id]) {
                true -> { row.put("state", "resolved"); row.remove("waitingKind"); row.remove("waitingReason") }
                false -> if (row.optString("state") == "resolved") row.put("state", "idle")
                null -> {}
            }
            ChatBoardRow.parse(row)
        }
    }
    override val supportsSurfaces = true
    override val supportsSteer = true
    override val supportsToolDetail = true
    override val supportsMailbox = true
    override val supportsMailboxUnread = true
    override val supportsMailboxItem = true
    private val mailboxRead = mutableMapOf<Int, Boolean>()
    private val opened = Instant.now()

    /** Sample inbox events stamped relative to when the demo opened, so they fall under today, yesterday and earlier. */
    override suspend fun mailboxPage(category: String, offset: Int): MailboxPage {
        val all = objects(strings.optJSONArray("mailbox") ?: JSONArray()).map { fixture ->
            val item = JSONObject(fixture.toString())
            val id = item.getInt("id")
            val created = opened.minusSeconds(60L * item.optInt("minutesAgo")).toString()
            val read = mailboxRead[id] ?: item.optBoolean("read")
            item.put("createdAt", created).put("readAt", if (read) created else JSONObject.NULL)
            item.remove("minutesAgo"); item.remove("read")
            MailboxItem.parse(item)
        }
        val items = all.filter { item ->
            when (category) {
                "notifications" -> item.status == "notified"
                "agent" -> item.sourceKind == "agent_inbox"
                "external" -> item.sourceKind != "agent_inbox"
                else -> true
            }
        }
        return MailboxPage(items.drop(offset).take(50), all.count { it.unread }, items.size > offset + 50)
    }

    override suspend fun readMailbox(ids: List<Int>?, all: Boolean): Int? {
        val every = objects(strings.optJSONArray("mailbox") ?: JSONArray()).map { it.getInt("id") }
        (if (all) every else ids.orEmpty()).forEach { mailboxRead[it] = true }
        return mailboxPage("all", 0).unread
    }

    override suspend fun unreadMailbox(ids: List<Int>): Int? {
        ids.forEach { mailboxRead[it] = false }
        return mailboxPage("all", 0).unread
    }

    override suspend fun mailboxItemPayload(id: Int): String {
        val item = objects(strings.optJSONArray("mailbox") ?: JSONArray()).firstOrNull { it.optInt("id") == id }
            ?: throw BackendClient.HttpFailure(404)
        return item.optString("payload")
    }
    override suspend fun toolDetail(chatId: String, toolCallId: String): ToolDetail {
        delay(400)
        val detail = strings.optJSONObject("toolDetails")?.optJSONObject(toolCallId) ?: throw BackendClient.HttpFailure(404)
        return ToolDetail(detail.getString("args"), detail.getString("output"))
    }
    override val supportsArtifacts = true
    override suspend fun artifacts(): List<Artifact> {
        val open = asset ?: return emptyList()
        val now = System.currentTimeMillis() / 1000.0
        return DEMO_FILES.mapIndexed { index, (name, chatId) ->
            val record = objects(records).firstOrNull { it.optString("id") == chatId }
            val size = open("demo-file-$name").use { it.readBytes().size.toLong() }
            val extension = name.substringAfterLast('.')
            Artifact(id = "%032x".format(index + 1), name = name,
                kind = if (extension == "png") "image" else "file",
                contentType = DEMO_TYPES[extension] ?: "application/octet-stream", size = size,
                modified = now - 3600.0 * (index + 1), projectId = record?.optString("projectId") ?: "demo-home",
                projectName = record?.optString("projectName")?.ifBlank { null },
                chatId = chatId.takeIf { record != null }, chatTitle = record?.optString("title"))
        }
    }
    override suspend fun artifactFile(id: String, destination: File, maxWidth: Int?, progress: (Float?) -> Unit) {
        val open = asset ?: throw BackendClient.HttpFailure(404)
        val name = DEMO_FILES.getOrNull(id.toInt(16) - 1)?.first ?: throw BackendClient.HttpFailure(404)
        val bytes = open("demo-file-$name").use { it.readBytes() }
        // Paced like a slow link, so the preview's progress shows offline too.
        for (step in 1..5) { delay(120); progress(step / 5f) }
        destination.writeBytes(bytes)
    }
    val prompts: List<String> get() = listOf(label("prompt"), label("tool_prompt"))

    /** A sample identity for the demo's identity page: several devices, some online, one of them this phone. */
    val identity: DemoIdentity? get() {
        val sample = strings.optJSONObject("identity") ?: return null
        val roster = IdentityRoster.parse(sample.optJSONObject("roster")) ?: return null
        val presence = sample.optJSONObject("status")
        val status = presence?.keys()?.asSequence()?.mapNotNull { key ->
            runCatching { key to DevicePresence.valueOf(presence.getString(key).uppercase()) }.getOrNull()
        }?.toMap().orEmpty()
        return DemoIdentity(roster, sample.optJSONObject("phones")?.optString("android")?.ifEmpty { null },
            sample.optString("desktop").ifEmpty { null }, status)
    }

    init {
        if (storage?.exists() == true) {
            val saved = JSONObject(storage.readText())
            require(saved.getInt("version") == 1)
            records = saved.getJSONArray("chats")
            objects(records).forEach { item ->
                Chat.parse(item)
                if (item.optBoolean("isRunning")) {
                    item.getJSONArray("messages").put(message("assistant", label("interrupted"), item.optString("model")))
                    item.put("isRunning", false)
                }
            }
        }
    }

    override fun close() {}
    override fun cancelLive() {}

    fun reset() {
        runs.clear(); uploads.clear(); mailboxRead.clear(); boardResolved.clear()
        records = JSONArray(strings.getJSONArray("chats").toString())
        save()
    }

    override suspend fun session() = ClientDevice("offline-demo", "Suzent Demo",
        ClientPermissions(emptyList(), true, true, true, true, approveTools = true, manageChats = true))
    override suspend fun projects(): List<Project> = objects(strings.getJSONArray("projects")).map { Project(it.getString("id"), it.getString("name")) }
    override suspend fun scheduledTasks(): List<ScheduledTask> = objects(strings.getJSONArray("tasks")).map(ScheduledTask::parse)

    override suspend fun chats(): List<Chat> {
        runs.keys.toList().forEach(::advance)
        // Sample chats carry an age relative to when the demo opened; chats used since carry their own time.
        // Ages come from the fixture by id, so a demo saved before they existed still shows them.
        val ages = objects(strings.getJSONArray("chats")).filter { it.has("minutesAgo") }
            .associate { it.getString("id") to it.getInt("minutesAgo") }
        // Newest first, as the desktop lists them, so the times read in order.
        return objects(records).map { item ->
            val stamped = item.opt("updatedAt") as? String
                ?: ages[item.getString("id")]?.let { opened.minusSeconds(60L * it).toString() }
            val chat = Chat.parse(item)
            // The desktop sends a summary of the latest message; the demo makes its own from the sample thread.
            val latest = chat.messages.lastOrNull { it.role in setOf("user", "assistant") && it.content.isNotBlank() }?.content
            chat.copy(messages = emptyList(), updatedAt = stamped, lastMessage = latest)
        }.sortedByDescending { chat -> chat.updatedAt?.let { runCatching { java.time.OffsetDateTime.parse(it).toInstant() }.getOrNull() } ?: Instant.MIN }
    }
    override suspend fun composer() = Chat("", "", false, emptyList(), "demo-home", label("home"), label("model"), models())
    override suspend fun create(title: String, projectId: String?): Chat {
        val project = objects(strings.getJSONArray("projects")).firstOrNull { it.getString("id") == (projectId ?: "demo-home") }
            ?: throw BackendClient.HttpFailure(400)
        val item = JSONObject().put("id", UUID.randomUUID().toString()).put("title", title).put("messages", JSONArray())
            .put("updatedAt", Instant.now().toString())
            .put("isRunning", false).put("projectId", project.getString("id")).put("projectName", project.getString("name"))
            .put("model", label("model")).put("models", JSONArray(models()))
        records = JSONArray(listOf(item) + objects(records)); save()
        return Chat.parse(item)
    }
    override suspend fun markRead(id: String) { record(id).put("unreadCount", 0).optJSONObject("regent")?.put("unread", 0); save() }
    override suspend fun chat(id: String): Chat { advance(id); return Chat.parse(record(id)) }
    /** The demo never asks a blocking question, so there is nothing to answer. */
    override suspend fun answerSurface(id: String, surfaceId: String, answer: Map<String, Any?>) {}
    /** Only the trip conversation carries a sample plan; the rest show an empty one. */
    override suspend fun overview(id: String): ChatOverview =
        ChatOverview.parse(if (id == "demo-trip") strings.getJSONObject("overview") else JSONObject())

    override suspend fun manageChat(id: String, action: String, value: String?) {
        advance(id)
        val item = record(id)
        if (runs.containsKey(id)) throw BackendClient.HttpFailure(409)
        when (action) {
            "pin", "unpin" -> item.put("pinned", action == "pin")
            "resolve", "reopen" -> boardResolved[id] = action == "resolve"
            "rename" -> { require(!value.isNullOrBlank()); item.put("title", value) }
            "move" -> {
                val project = objects(strings.getJSONArray("projects")).firstOrNull { it.getString("id") == value }
                    ?: throw BackendClient.HttpFailure(400)
                item.put("projectId", value).put("projectName", project.getString("name"))
            }
            "delete" -> records = JSONArray(objects(records).filter { it.getString("id") != id })
            else -> throw BackendClient.HttpFailure(400)
        }
        save()
    }

    override suspend fun upload(id: String, attachments: List<PendingAttachment>): List<String> {
        record(id); require(attachments.size <= MAX_ATTACHMENTS)
        return attachments.map { item ->
            val token = UUID.randomUUID().toString()
            uploads[token] = id to JSONObject().put("filename", item.name).put("mime_type", item.mimeType)
            token
        }
    }

    override suspend fun send(id: String, text: String, model: String?, attachments: List<String>) {
        advance(id)
        val item = record(id)
        if (runs.containsKey(id)) throw BackendClient.HttpFailure(409)
        require(text.isNotBlank() || attachments.isNotEmpty())
        require(attachments.all { uploads[it]?.first == id })
        if (model != null) { require(model in models()); item.put("model", model) }
        val messages = item.getJSONArray("messages")
        messages.put(message("user", text).put("files", JSONArray(attachments.map { uploads.getValue(it).second })))
        if (messages.length() == 1 && text.isNotEmpty()) item.put("title", text.take(60))
        item.put("updatedAt", Instant.now().toString())
        val tool = item.optString("platform") != "focal" && matches(text, "keywords_tool")
        val reply = label(if (item.optString("platform") == "focal") "regent_reply" else if (attachments.isNotEmpty()) "attachment" else if (matches(text, "keywords_trip")) "plan" else "generic")
        runs[id] = Run(text = reply, pending = tool, tool = tool)
        item.put("isRunning", true)
        attachments.forEach(uploads::remove)
        records = JSONArray(listOf(item) + objects(records).filter { it.getString("id") != id })
        save()
    }

    override suspend fun approvals(id: String): ApprovalState {
        record(id); advance(id)
        val run = runs[id]
        return ApprovalState(if (run?.pending == true) listOf(approval(run)) else emptyList(), run != null)
    }
    override suspend fun decideApprovals(id: String, pending: List<ApprovalRequest>, choices: Map<String, String>) {
        val run = runs[id] ?: throw BackendClient.HttpFailure(409)
        val action = choices[run.id]
        require(run.pending && pending.map { it.id } == listOf(run.id) && action in listOf("allow", "reject"))
        run.pending = false; run.decision = action == "allow"
        run.text = label(if (action == "allow") "allowed" else "denied"); run.started = System.nanoTime()
    }
    override suspend fun stop(id: String) {
        record(id)
        val run = runs[id] ?: return
        run.text = run.text.take(run.visible) + label("stopped")
        finish(id)
    }

    override suspend fun steer(id: String, text: String, model: String?) {
        stop(id)
        send(id, text, model, emptyList())
    }

    override suspend fun messageAction(id: String, index: Int, action: String, text: String?, model: String?): String {
        val item = record(id)
        advance(id)
        require(!runs.containsKey(id))
        val messages = objects(item.getJSONArray("messages"))
        require(index in messages.indices)
        if (action == "fork") {
            val target = create(item.getString("title") + " · " + label("branch"), item.opt("projectId") as? String)
            record(target.id).put("messages", JSONArray(messages.take(index + 1)))
            save(); return target.id
        }
        require(action in listOf("edit", "retry"))
        val user = messages.indexOfLast { it.optString("role") == "user" }
        require(user >= 0)
        val original = messages[user]
        val outgoing = if (action == "edit") text.orEmpty() else original.optString("content")
        val issued = objects(original.optJSONArray("files") ?: JSONArray()).map { file ->
            val token = UUID.randomUUID().toString(); uploads[token] = id to file; token
        }
        item.put("messages", JSONArray(messages.take(user)))
        send(id, outgoing, model, issued)
        return id
    }

    override suspend fun observe(id: String, event: suspend (JSONObject) -> Unit) {
        val initial = runs[id]?.copy() ?: return
        var emitted = 0
        var decision: Boolean? = null
        event(JSONObject().put("type", "STREAM_RESET"))
        event(JSONObject().put("type", "THINKING_TEXT_MESSAGE_CONTENT").put("delta", label("reasoning")))
        event(JSONObject().put("type", "THINKING_END"))
        if (initial.tool) event(JSONObject().put("type", "CUSTOM").put("name", "tool_approval_request")
            .put("value", JSONObject().put("toolCallId", initial.id).put("toolName", label("approval_tool")).put("args", label("approval_args"))))
        while (true) {
            currentCoroutineContext().ensureActive()
            val run = runs[id]?.copy()?.takeIf { it.id == initial.id } ?: break
            if (run.pending) { delay(80); continue }
            if (run.tool && run.decision != decision) {
                decision = run.decision
                event(JSONObject().put("type", "CUSTOM").put("name", "tool_approval_result")
                    .put("value", JSONObject().put("toolCallId", run.id).put("status", if (run.decision == true) "executed" else "rejected")
                        .put("output", label(if (run.decision == true) "allowed" else "denied"))))
            }
            val count = ((System.nanoTime() - run.started) / 1_000_000.0 / streamDurationMillis.coerceAtLeast(1) * run.text.length).toInt().coerceIn(0, run.text.length)
            if (count > emitted) {
                event(JSONObject().put("type", "TEXT_MESSAGE_CONTENT").put("messageId", run.id).put("delta", run.text.substring(emitted, count)))
                emitted = count
                runs[id]?.visible = count
            }
            if (count >= run.text.length) { finish(id); break }
            delay(60)
        }
    }

    private fun advance(id: String) {
        val run = runs[id] ?: return
        if (!run.pending && (System.nanoTime() - run.started) / 1_000_000 >= streamDurationMillis) finish(id)
    }
    private fun finish(id: String) {
        val run = runs.remove(id) ?: return
        val item = record(id)
        val parts = JSONArray().put(JSONObject().put("type", "reasoning").put("text", label("reasoning")).put("state", "completed"))
        if (run.tool) parts.put(JSONObject().put("type", "tool").put("toolCallId", run.id).put("toolName", label("approval_tool"))
            .put("args", label("approval_args")).put("output", label(if (run.decision == null) "stopped" else if (run.decision == true) "allowed" else "denied"))
            .put("state", if (run.decision == true) "completed" else "error"))
        val source = JSONObject().put("id", "demo-source").put("type", "web").put("title", label("source_title"))
            .put("url", label("source_url")).put("snippet", label("source_snippet"))
        parts.put(JSONObject().put("type", "text").put("text", run.text).put("citationSources", JSONArray().put(source)))
        val elapsed = ((System.nanoTime() - run.started) / 1_000_000_000.0).coerceAtLeast(0.0)
        val finished = Instant.now()
        item.getJSONArray("messages").put(message("assistant", run.text, item.optString("model")).put("parts", parts)
            .put("_streaming_run_id", run.id).put("run_started_at", finished.minusMillis((elapsed * 1000).toLong()).toString())
            .put("run_finished_at", finished.toString()).put("run_active_seconds", elapsed))
        item.put("isRunning", false); save()
    }
    private fun approval(run: Run) = ApprovalRequest(run.id, "tool", label("approval_tool"), label("approval_args"), label("approval_reason"),
        listOf(ApprovalAction("allow", "allow"), ApprovalAction("reject", "deny")))
    private fun label(key: String): String = strings.getString(key)
    private fun matches(text: String, key: String) = strings.getJSONArray(key).let { keys ->
        (0 until keys.length()).any { text.lowercase(Locale.ROOT).contains(keys.getString(it)) }
    }
    private fun models() = listOf(label("model"), label("alternate_model"))
    private fun record(id: String): JSONObject = objects(records).firstOrNull { it.getString("id") == id } ?: throw BackendClient.HttpFailure(404)
    private fun message(role: String, text: String, model: String? = null) = JSONObject().put("role", role).put("content", text)
        .put("timestamp", Instant.now().toString()).apply { if (model != null) put("model", model) }
    private fun objects(array: JSONArray): List<JSONObject> = (0 until array.length()).map(array::getJSONObject)
    private fun save() {
        val target = storage ?: return
        target.parentFile?.mkdirs()
        val temporary = File(target.path + ".tmp")
        temporary.writeText(JSONObject().put("version", 1).put("chats", records).toString())
        check(temporary.renameTo(target)) { "Could not save demo workspace" }
    }
}

/** Sample files bundled beside demo.json, with the conversation that "made" each one. */
private val DEMO_FILES = listOf(
    "tram-28-route.png" to "demo-trip",
    "lisbon-itinerary.pdf" to "demo-trip",
    "azulejo-palette.png" to "demo-trip",
    "weekend-budget.csv" to "demo-trip",
    "tomorrow-priorities.md" to "demo-note",
)
private val DEMO_TYPES = mapOf("png" to "image/png", "pdf" to "application/pdf", "csv" to "text/csv", "md" to "text/markdown")
