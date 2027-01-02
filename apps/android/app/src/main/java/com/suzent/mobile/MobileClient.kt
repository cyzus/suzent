package com.suzent.mobile

import java.io.File
import org.json.JSONObject

/** Conversation operations shared by the real transport and the offline demonstration. */
interface MobileClient {
    val resourceAPI: ResourceClient get() = ResourceClient { throw UnsupportedOperationException() }
    val supportsMailbox: Boolean get() = false
    suspend fun mailboxPage(category: String, offset: Int): MailboxPage = MailboxPage()
    val supportsMailboxItem: Boolean get() = false
    suspend fun mailboxItemPayload(id: Int): String = throw UnsupportedOperationException()
    val sessionMailboxUnreadCount: Int? get() = null
    suspend fun readMailbox(ids: List<Int>?, all: Boolean): Int? = throw UnsupportedOperationException()
    /** The desktop can mark inbox notifications unread again. */
    val supportsMailboxUnread: Boolean get() = false
    suspend fun unreadMailbox(ids: List<Int>): Int? = throw UnsupportedOperationException()
    val supportsAttachments: Boolean
    val supportsScheduledTasks: Boolean
    val supportsChatOverview: Boolean
    /** Whether the desktop serves Regent's board of chats by where they stand. */
    val supportsChatStates: Boolean get() = false
    /** Regent's board: the shared chats that are waiting, running or recently active, newest first. */
    suspend fun regentBoard(): RegentBoard = RegentBoard(chatBoard())
    suspend fun chatBoard(): List<ChatBoardRow> = throw UnsupportedOperationException()
    val supportsSurfaces: Boolean
    val supportsSteer: Boolean
    fun close()
    fun cancelLive()
    /** Drops connections nothing is using, so the next request dials afresh. */
    fun dropIdleConnections() {}
    suspend fun session(): ClientDevice
    suspend fun chats(): List<Chat>
    suspend fun chatPage(query: ChatPageQuery, offset: Int = 0, limit: Int = 30): ChatPage = localChatPage(chats(), query, offset, limit)
    suspend fun navigationMetadata(): NavigationMetadata {
        val rows = chats()
        return NavigationMetadata(rows.firstOrNull { it.isRegent }, projects().map { project ->
            val members = rows.filter { it.projectId == project.id && !it.isRegent }
            project.copy(chatCount = members.count { !it.isScheduled && !it.pinned },
                running = members.any { it.running }, unread = members.any { it.unread > 0 })
        })
    }
    suspend fun chatStatuses(ids: List<String>): List<Chat> = chats().filter { it.id in ids.toSet() }
    suspend fun projects(): List<Project>
    suspend fun scheduledTasks(): List<ScheduledTask>
    suspend fun modelCatalog(refresh: Boolean = false): ModelCatalog = throw UnsupportedOperationException()
    suspend fun starModel(model: String, starred: Boolean): ModelCatalog = throw UnsupportedOperationException()
    suspend fun composer(): Chat
    suspend fun create(title: String, projectId: String? = null): Chat
    suspend fun chat(id: String): Chat
    suspend fun chat(id: String, includeModels: Boolean): Chat = chat(id)
    val supportsMessagePagination: Boolean get() = false
    suspend fun fetchChat(
        id: String,
        includeModels: Boolean = true,
        limit: Int? = null,
        before: Int? = null,
        ifNoneMatch: String? = null,
    ): ChatFetch = ChatFetch.Updated(chat(id, includeModels), null)
    suspend fun markRead(id: String)
    suspend fun overview(id: String): ChatOverview
    suspend fun setRegentHeartbeat(enabled: Boolean): Unit = throw UnsupportedOperationException()
    suspend fun cancelRegentWakeup(jobId: Int): Unit = throw UnsupportedOperationException()
    suspend fun manageChat(id: String, action: String, value: String? = null)
    suspend fun messageAction(id: String, index: Int, action: String, text: String? = null, model: String? = null): String
    suspend fun upload(id: String, attachments: List<PendingAttachment>): List<String>
    suspend fun send(id: String, text: String, model: String? = null, attachments: List<String> = emptyList())
    suspend fun stop(id: String)
    /** Interrupts the running turn and continues it with [text]; a turn that already ended simply gets [text] next. */
    suspend fun steer(id: String, text: String, model: String? = null)
    suspend fun approvals(id: String): ApprovalState
    suspend fun answerSurface(id: String, surfaceId: String, answer: Map<String, Any?>)
    suspend fun decideApprovals(id: String, pending: List<ApprovalRequest>, choices: Map<String, String>)
    suspend fun observe(id: String, event: suspend (JSONObject) -> Unit)
    suspend fun observe(id: String, activity: LiveActivityBuffer?, event: suspend (JSONObject) -> Unit) =
        observe(id) { activity?.consume(it); event(it) }
    /** Downloads a tool's image, video or audio into [destination]. */
    suspend fun media(chatId: String, mediaId: String, destination: File): Unit = throw UnsupportedOperationException()
    /** Part of a tool's video, as [artifactRange] reads a listed file. */
    suspend fun mediaRange(chatId: String, mediaId: String, offset: Long, length: Int): FilePart = throw UnsupportedOperationException()
    /** Whether a shortened tool call in the history can be fetched whole. */
    val supportsToolDetail: Boolean get() = false
    suspend fun toolDetail(chatId: String, toolCallId: String): ToolDetail = throw UnsupportedOperationException()
    /** Whether the desktop lists the files its agent made, for the Files tab. */
    val supportsArtifacts: Boolean get() = false
    val supportsArtifactThumbs: Boolean get() = false
    suspend fun artifacts(): List<Artifact> = throw UnsupportedOperationException()
    suspend fun fetchArtifacts(ifNoneMatch: String? = null): ArtifactsFetch = ArtifactsFetch.Updated(artifacts(), null)
    /** Downloads one listed file (or resized image thumbnail when [maxWidth] is set) into [destination]. */
    suspend fun artifactFile(id: String, destination: File, maxWidth: Int? = null, progress: (Float?) -> Unit = {}): Unit = throw UnsupportedOperationException()
    /** Part of one listed file, so a video plays without the whole download. */
    suspend fun artifactRange(id: String, offset: Long, length: Int): FilePart = throw UnsupportedOperationException()
}

/** Some bytes of a file on the desktop, and how long the whole file is. */
class FilePart(val bytes: ByteArray, val total: Long)

/** Result of a conditional artifacts listing fetch. */
sealed interface ArtifactsFetch {
    data class Updated(val items: List<Artifact>, val etag: String?) : ArtifactsFetch
    data object NotModified : ArtifactsFetch
}

/** A file the desktop's agent made or sent, as the Files tab lists it. */
data class Artifact(val id: String, val name: String, val kind: String, val contentType: String, val size: Long,
    val modified: Double, val projectId: String, val projectName: String? = null, val chatId: String? = null,
    val chatTitle: String? = null) {
    val isImage: Boolean get() = kind == "image"
    val isVideo: Boolean get() = kind == "video"
    val media: MediaItem get() = MediaItem(id, kind, name)

    companion object {
        fun from(wire: WireApiArtifact) = Artifact(wire.id, wire.name, wire.kind, wire.contentType, wire.size.toLong(),
            wire.modified, wire.projectId, wire.projectName, wire.chatId, wire.chatTitle)
    }
}

/** A tool call's whole input and output, for one the history shortened. */
data class ToolDetail(val args: String, val output: String, val truncated: Boolean = false)

/** Result of a conditional or paginated chat fetch. */
sealed interface ChatFetch {
    data class Updated(val chat: Chat, val etag: String?, val rawJson: String? = null) : ChatFetch
    data object NotModified : ChatFetch
}
