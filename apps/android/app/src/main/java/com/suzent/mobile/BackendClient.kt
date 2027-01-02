package com.suzent.mobile

import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit
import java.util.TimeZone
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import okhttp3.ConnectionPool
import okhttp3.Callback
import okhttp3.Response
import okhttp3.Call
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.buffer
import okio.sink
import org.json.JSONArray
import org.json.JSONObject

/**
 * Talks to one desktop, directly at [backend] or, when [relay] is set, through an end-to-end
 * encrypted tunnel over the user's relay. A relay-backed client is given [RelayRoute.placeholder]
 * as its backend; none of its requests reach the network as plain HTTP.
 */
class BackendClient(val backend: Backend, private val token: String, probeOnly: Boolean = false, deviceTrust: DeviceTrust? = null, val relay: RelayRoute? = null) : MobileClient {
    init {
        require(deviceTrust == null || backend.origin.isHttps) { "Device trust requires HTTPS" }
        require(relay == null || (deviceTrust == null && backend.origin == RelayRoute.placeholder)) { "Relay clients use the relay placeholder" }
    }
    private val tunnel: RelayTunnel? = relay?.let {
        val timeoutMs = if (probeOnly) ReconnectTimeouts.PROBE_TIMEOUT_MS else 15_000L
        RelayTunnel(
            it,
            OkHttpClient.Builder().connectTimeout(timeoutMs, TimeUnit.MILLISECONDS).readTimeout(0, TimeUnit.SECONDS)
                .pingInterval(20, TimeUnit.SECONDS).build(),
            handshakeTimeoutMillis = timeoutMs,
        )
    }
    private val http = OkHttpClient.Builder().followRedirects(false).followSslRedirects(false)
        // Mutations and voice handshakes must not inherit idle sockets from polling.
        // Keep reads pooled; never replay a non-idempotent write to recover a socket.
        .connectionPool(ConnectionPool(0, 1, TimeUnit.SECONDS))
        .retryOnConnectionFailure(false)
        .connectTimeout(if (probeOnly) ReconnectTimeouts.PROBE_TIMEOUT_MS else 15_000L, TimeUnit.MILLISECONDS)
        .readTimeout(if (probeOnly) ReconnectTimeouts.PROBE_TIMEOUT_MS else 90_000L, TimeUnit.MILLISECONDS)
        .callTimeout(if (probeOnly) ReconnectTimeouts.PROBE_TIMEOUT_MS else 0L, TimeUnit.MILLISECONDS)
        .apply { deviceTrust?.configure(this) }
        .apply { tunnel?.let { addInterceptor(RelayInterceptor(it)) } }.build()
    private val reads = http.newBuilder().connectionPool(ConnectionPool()).retryOnConnectionFailure(true).build()
    @Volatile private var liveCall: Call? = null

    private fun request(path: String, body: JSONObject? = null): Request = Request.Builder()
        .url(backend.endpoint(path)).apply { if (token.isNotEmpty()) header("Authorization", "Bearer $token") }
        .apply { if (body != null) post(body.toString().toRequestBody("application/json".toMediaType())) }
        .build()

    private suspend fun json(method: String, path: String, body: JSONObject? = null): JSONObject = execute(
        request(path).newBuilder().method(method, body?.toString()?.toRequestBody("application/json".toMediaType())).build(), http)

    @Volatile private var sharedResources = false

    private fun request(call: ResourceRequest): Request {
        val url = backend.endpoint(call.path(sharedResources)).newBuilder().apply {
            call.query.forEach { (key, value) -> addQueryParameter(key, value) }
        }.build()
        return request(call.path(sharedResources), call.body).newBuilder().url(url)
            .method(call.method, call.body?.toString()?.toRequestBody("application/json".toMediaType())).build()
    }

    private suspend fun json(call: ResourceRequest): JSONObject = execute(request(call), if (call.readOnly) reads else http)

    override val resourceAPI: ResourceClient get() = ResourceClient { json(it) }

    // `readOnly` marks a POST that only reads, so a stale pooled connection can be retried safely.
    private suspend fun json(path: String, body: JSONObject? = null, readOnly: Boolean = body == null): JSONObject =
        execute(request(path, body), if (readOnly) reads else http)

    private data class RawResponse(val code: Int, val body: String?, val etag: String?)

    private suspend fun executeRaw(request: Request, transport: OkHttpClient, allowNotModified: Boolean = false): RawResponse = withContext(Dispatchers.IO) {
        suspendCancellableCoroutine { continuation ->
            val call = transport.newCall(request)
            continuation.invokeOnCancellation {
                transport.dispatcher.executorService.execute { call.cancel() }
            }
            call.enqueue(object : Callback {
                override fun onFailure(call: Call, error: IOException) {
                    continuation.resumeWithException(error)
                }
                override fun onResponse(call: Call, response: Response) {
                    runCatching {
                        response.use {
                            if (allowNotModified && it.code == 304) {
                                RawResponse(304, null, it.header("ETag"))
                            } else {
                                if (!it.isSuccessful) throw HttpFailure(it.code)
                                RawResponse(it.code, it.body?.string() ?: throw IOException("Empty response"), it.header("ETag"))
                            }
                        }
                    }.fold(continuation::resume, continuation::resumeWithException)
                }
            })
        }
    }

    private suspend fun execute(request: Request, transport: OkHttpClient): JSONObject =
        JSONObject(requireNotNull(executeRaw(request, transport).body))

    class HttpFailure(val code: Int) : IOException("HTTP $code")

    var supportsPairingRepair = false
    var supportsInstallationId = false
        private set
    var supportsIdentity = false
        private set
    var supportsPqKey = false
        private set
    var supportsPushAlerts = false
        private set
    /** `push_alerts: 2`: the phone picks the optional `reply` and `inbox` categories. */
    var supportsAlertCategories = false
        private set

    suspend fun capabilities() {
        try {
            val value = json("mobile/capabilities")
            validateMobileCapabilities(value, pairing = true)
            supportsPairingRepair = value.optInt("pairing_repair") == 1
            supportsInstallationId = value.optInt("installation_id") == 1
            supportsIdentity = value.optInt("identity") == 1
            supportsPqKey = value.optInt("pq_key") == 1
            supportsPushAlerts = value.optInt("push_alerts") >= 1
            supportsAlertCategories = value.optInt("push_alerts") >= 2
        }
        catch (failure: HttpFailure) {
            if (failure.code == 404 || failure.code == 405) throw PairingFailure(PairingFailure.Reason.INCOMPATIBLE)
            throw failure
        } catch (_: org.json.JSONException) { throw PairingFailure(PairingFailure.Reason.INCOMPATIBLE) }
    }
    override var supportsAttachments = false
        private set

    override var supportsMailbox = false
        private set
    override var supportsMailboxUnread = false
        private set
    override var supportsMailboxItem = false
        private set
    override var sessionMailboxUnreadCount: Int? = null
        private set
    override var supportsScheduledTasks = false
        private set

    override var supportsChatOverview = false
        private set

    override var supportsSurfaces = false
        private set

    override var supportsSteer = false
        private set

    /** Sends may say the phone's time zone; an older desktop rejects the field. */
    private var supportsTimeZone = false
    private val timeZone: String? get() = if (supportsTimeZone) TimeZone.getDefault().id.take(64) else null

    /** The Node connection accepts this phone's own credential, with no second approval. */
    var supportsPhoneNode = false
        private set

    override var supportsToolDetail = false
        private set

    override suspend fun toolDetail(chatId: String, toolCallId: String): ToolDetail =
        resourceAPI.toolDetail(chatId, toolCallId).let { ToolDetail(it.args, it.output, it.truncated == true) }

    override var supportsArtifacts = false
        private set
    override var supportsArtifactThumbs = false
        private set

    override var supportsChatStates = false
        private set

    override suspend fun chatBoard(): List<ChatBoardRow> = regentBoard().chats
    override suspend fun regentBoard(): RegentBoard = RegentBoard.parse(json(ResourceRequests.chatStates()))

    override suspend fun artifacts(): List<Artifact> = when (val fetched = fetchArtifacts(null)) {
        is ArtifactsFetch.Updated -> fetched.items
        ArtifactsFetch.NotModified -> throw IOException("Unexpected 304")
    }

    override suspend fun fetchArtifacts(ifNoneMatch: String?): ArtifactsFetch {
        val req = request(ResourceRequests.artifacts()).newBuilder().apply {
            if (!ifNoneMatch.isNullOrBlank()) header("If-None-Match", ifNoneMatch)
        }.build()
        val raw = executeRaw(req, reads, allowNotModified = !ifNoneMatch.isNullOrBlank())
        if (raw.code == 304) return ArtifactsFetch.NotModified
        val body = requireNotNull(raw.body)
        val items = withContext(Dispatchers.Default) {
            WireApiArtifacts.fromJson(JSONObject(body)).items.map(Artifact::from)
        }
        return ArtifactsFetch.Updated(items, raw.etag)
    }

    override suspend fun artifactRange(id: String, offset: Long, length: Int): FilePart {
        require(id.matches(Regex("^[0-9a-f]{32}$")))
        return range(ResourceRequests.artifactFile(id), offset, length)
    }

    override suspend fun mediaRange(chatId: String, mediaId: String, offset: Long, length: Int): FilePart {
        require(!chatId.contains('/') && chatId != "." && chatId != "..")
        require(mediaId.matches(Regex("^[0-9a-f]{32}$")))
        return range(ResourceRequests.media(chatId, mediaId), offset, length)
    }

    private suspend fun range(resource: ResourceRequest, offset: Long, length: Int): FilePart = withContext(Dispatchers.IO) {
        val call = reads.newCall(request(resource).newBuilder().header("Range", "bytes=$offset-${offset + length - 1}").build())
        currentCoroutineContext()[kotlinx.coroutines.Job]?.invokeOnCompletion { if (it != null) call.cancel() }
        call.execute().use { response ->
            // A plain 200 would be the whole file, which is what asking for a range avoids.
            if (response.code != 206) throw HttpFailure(response.code)
            val total = response.header("Content-Range")?.substringAfterLast('/')?.toLongOrNull() ?: throw IOException("Range without a length")
            FilePart((response.body ?: throw IOException("Empty response")).bytes(), total)
        }
    }

    override suspend fun artifactFile(id: String, destination: File, maxWidth: Int?, progress: (Float?) -> Unit) = withContext(Dispatchers.IO) {
        require(id.matches(Regex("^[0-9a-f]{32}$")))
        val call = reads.newCall(request(ResourceRequests.artifactFile(id, WireArtifactFileQuery(maxWidth))))
        val partial = File(destination.parentFile, destination.name + ".part")
        try {
            currentCoroutineContext()[kotlinx.coroutines.Job]?.invokeOnCompletion { if (it != null) call.cancel() }
            call.execute().use { response ->
                if (!response.isSuccessful) throw HttpFailure(response.code)
                val body = response.body ?: throw IOException("Empty response")
                val total = body.contentLength()
                progress(if (total > 0) 0f else null)
                partial.sink().buffer().use { sink ->
                    val source = body.source()
                    var received = 0L
                    while (true) {
                        val read = source.read(sink.buffer, 64 * 1024L)
                        if (read == -1L) break
                        sink.emitCompleteSegments()
                        received += read
                        if (total > 0) progress((received.toFloat() / total).coerceAtMost(1f))
                    }
                }
            }
            if (!partial.renameTo(destination)) throw IOException("Could not keep downloaded file")
        } finally {
            partial.delete()
        }
    }

    var supportsVoice = false
        private set

    /** The desktop creates a new call's chat itself and drops it if the call sends nothing. */
    var supportsVoiceNewChat = false
        private set

    /** An empty [chatId] lets the desktop create the call's chat (in [projectId]) and name it in `ready`. */
    fun voiceSocket(chatId: String, listener: WebSocketListener, projectId: String? = null): WebSocket {
        val builder = backend.endpoint(ResourceRequests.voice().path(sharedResources)).newBuilder()
        if (chatId.isNotEmpty()) builder.addQueryParameter("chat_id", chatId)
        else if (!projectId.isNullOrEmpty()) builder.addQueryParameter("project_id", projectId)
        val url = builder.build()
        val voice = request(ResourceRequests.voice()).newBuilder().url(url).build()
        return tunnel?.webSocket(voice, listener) ?: http.newWebSocket(voice, listener)
    }

    private var supportsPagination = false
    override var supportsMessagePagination = false
        private set

    /** The relay route the desktop offered in its session, if it has a relay switched on. */
    var sessionRelay: RelayRoute? = null
        private set

    /** Where the desktop answers directly right now, if it serves its own TLS listener. */
    var sessionDirect: DirectRoute? = null
        private set

    override suspend fun session(): ClientDevice {
        val value = json(ResourceRequests.session())
        validateMobileCapabilities(value)
        sharedResources = value.optInt("resource_api") == 1
        supportsAttachments = value.optInt("attachments") == 1
        supportsMailbox = value.optInt("mailbox") == 1
        supportsMailboxUnread = value.optInt("mailbox_unread") == 1
        supportsMailboxItem = value.optInt("mailbox_item") == 1
        sessionMailboxUnreadCount = if (value.has("mailbox_unread_count") && !value.isNull("mailbox_unread_count")) value.optInt("mailbox_unread_count") else null
        supportsScheduledTasks = value.optInt("scheduled_tasks") == 1
        supportsPagination = value.optInt("chat_pagination") == 1
        supportsMessagePagination = value.optInt("message_pagination") == 1
        supportsVoice = value.optInt("voice") == 1
        supportsVoiceNewChat = value.optInt("voice_new_chat") == 1
        supportsChatOverview = value.optInt("chat_overview") == 1
        supportsChatStates = value.optInt("chat_states") == 1
        supportsSurfaces = value.optInt("surfaces") == 1
        supportsSteer = value.optInt("steer") == 1
        supportsTimeZone = value.optInt("time_zone") == 1
        supportsPhoneNode = value.optInt("phone_node") == 1
        supportsToolDetail = value.optInt("tool_detail") == 1
        supportsArtifacts = value.optInt("artifacts") == 1
        supportsArtifactThumbs = value.optInt("artifact_thumbs") == 1
        sessionRelay = RelayRoute.parse(value.optJSONObject("relay"), BuildConfig.DEBUG)
        sessionDirect = DirectRoute.parse(value.optJSONObject("direct"))
        return ClientDevice.parse(value.getJSONObject("device"))
            .copy(desktopName = value.optString("desktop_name").take(100).ifBlank { null },
                desktopKey = value.optString("device_key").ifBlank { null })
    }
    suspend fun pairingPreview(invitation: PairingInvitation): PairingPreview = PairingPreview.parse(
        json("mobile/pairing/preview", JSONObject().put("pairing_id", invitation.id)), invitation)

    suspend fun claim(invitation: PairingInvitation, name: String, confirmPermissions: Boolean = false, repairProof: String? = null, rotate: Boolean = false, installationId: String? = null, identityKey: PhoneKey? = null): JSONObject = json("mobile/pairing/claim",
        JSONObject().put("pairing_id", invitation.id).put("invitation", invitation.secret)
            .put("display_name", name).put("platform", "android").apply {
                if (confirmPermissions) put("confirm_permissions", true); repairProof?.let { put("repair_proof", it); put("rotate", rotate) }; installationId?.let { put("installation_id", it) }
                identityKey?.let { put("device_key", it.publicHex); put("key_proof", it.proof("claim", invitation.id)) }
            })
    suspend fun collect(id: String, pickupSecret: String): JSONObject = json("mobile/pairing/collect",
        JSONObject().put("pairing_id", id).put("pickup_secret", pickupSecret))

    suspend fun confirmPairing() { json("mobile/client/pairing/confirm", JSONObject()) }
    suspend fun forgetPairing() { json("mobile/client/pairing/forget", JSONObject()) }
    /** [events] is only sent to a desktop that understands categories; an older one would reject it. */
    suspend fun setPushSendToken(sendToken: String, events: List<String>) {
        val body = JSONObject().put("send_token", sendToken)
        if (supportsAlertCategories) body.put("events", JSONArray(events))
        json("PUT", "mobile/client/push", body)
    }
    suspend fun clearPushSendToken() { json("DELETE", "mobile/client/push") }
    /** The user's other computers this phone can connect to directly; empty when it can't. */
    suspend fun computers(): List<OtherComputer> {
        if (!sharedResources) return emptyList()
        return try { OtherComputer.parseList(json("api/v1/computers")) }
        catch (failure: HttpFailure) { if (failure.code in setOf(403, 404, 405)) emptyList() else throw failure }
    }
    /** An invitation to pair with one of the user's other computers, in the form its QR code takes. */
    suspend fun computerInvitation(id: String): String =
        json("api/v1/computers/${java.net.URLEncoder.encode(id, "UTF-8")}/invitation", JSONObject()).getString("payload")
    suspend fun identity(): IdentityStatus = IdentityStatus.parse(json("mobile/client/identity"))
    suspend fun joinIdentity(key: PhoneKey, deviceId: String): IdentityStatus = IdentityStatus.parse(json("mobile/client/identity/join",
        JSONObject().put("device_key", key.publicHex).put("key_proof", key.proof("join", deviceId))))

    suspend fun announcePqKey(key: PhoneKey) { json("mobile/client/identity/pq-key", JSONObject().put("pq", key.pqAnnouncement())) }

    override suspend fun chatPage(query: ChatPageQuery, offset: Int, limit: Int): ChatPage {
        if (!supportsPagination) return super.chatPage(query, offset, limit)
        return ChatPage.parse(json(ResourceRequests.chatPage(WireChatPageRequest(query.kind, query.value, offset, limit))))
    }

    override suspend fun navigationMetadata(): NavigationMetadata {
        if (!supportsPagination) return super.navigationMetadata()
        val value = json(ResourceRequests.navigation())
        val array = value.getJSONArray("projects")
        return NavigationMetadata(value.optJSONObject("regent")?.let(Chat::parse), (0 until array.length()).map {
            val project = array.getJSONObject(it)
            Project(project.getString("id"), project.getString("name"), project.getInt("chatCount"), project.optBoolean("running"), project.optBoolean("unread"))
        })
    }
    override suspend fun chatStatuses(ids: List<String>): List<Chat> {
        if (ids.isEmpty()) return emptyList()
        if (!supportsPagination) return super.chatStatuses(ids)
        return ids.chunked(100).flatMap { batch ->
            val array = json(ResourceRequests.chatStatuses(WireChatStatusRequest(batch))).getJSONArray("chats")
            (0 until array.length()).map { Chat.parse(array.getJSONObject(it)) }
        }
    }

    override suspend fun chats(): List<Chat> {
        val array = json(ResourceRequests.chats()).getJSONArray("chats")
        return (0 until array.length()).map { Chat.parse(array.getJSONObject(it)) }
    }
    override suspend fun mailboxPage(category: String, offset: Int): MailboxPage {
        val raw = executeRaw(request(ResourceRequests.mailboxPage(WireMailboxPageRequest(offset, 50, category))), reads)
        val body = requireNotNull(raw.body)
        return withContext(Dispatchers.Default) { MailboxPage.parse(JSONObject(body)) }
    }

    override suspend fun mailboxItemPayload(id: Int): String =
        resourceAPI.mailboxItem(id.toString()).payload

    override suspend fun readMailbox(ids: List<Int>?, all: Boolean): Int? {
        val response = json(ResourceRequests.readMailbox(WireMailboxReadRequest(ids ?: emptyList(), all)))
        return if (response.has("unread") && !response.isNull("unread")) response.optInt("unread") else null
    }

    override suspend fun unreadMailbox(ids: List<Int>): Int? {
        val response = json(ResourceRequests.unreadMailbox(WireMailboxUnreadRequest(ids)))
        return if (response.has("unread") && !response.isNull("unread")) response.optInt("unread") else null
    }

    override suspend fun scheduledTasks(): List<ScheduledTask> {
        if (!supportsScheduledTasks) return emptyList()
        val array = json(ResourceRequests.scheduledTasks()).getJSONArray("tasks")
        return (0 until array.length()).map { ScheduledTask.parse(array.getJSONObject(it)) }
    }
    override suspend fun projects(): List<Project> {
        val array = json(ResourceRequests.projects()).getJSONArray("projects")
        return (0 until array.length()).map { val item = array.getJSONObject(it); Project(item.getString("id"), item.getString("name")) }
    }
    override suspend fun modelCatalog(refresh: Boolean): ModelCatalog = ModelCatalog.parse(
        json(if (refresh) ResourceRequests.refreshModels(WireEmptyRequest()) else ResourceRequests.models()))

    override suspend fun starModel(model: String, starred: Boolean): ModelCatalog = ModelCatalog.parse(
        json(ResourceRequests.starModel(WireStarModelRequest(model, starred))))

    override suspend fun composer(): Chat = Chat.parse(json(ResourceRequests.composer()))

    override suspend fun create(title: String, projectId: String?): Chat = Chat.parse(
        json(ResourceRequests.createChat(WireCreateRequest(title, projectId))))

    override suspend fun manageChat(id: String, action: String, value: String?) {
        json(ResourceRequests.manageChat(WireManageRequest(id, action, value)))
    }

    override suspend fun messageAction(id: String, index: Int, action: String, text: String?, model: String?): String {
        val result = json(ResourceRequests.messageAction(WireMessageActionRequest(id, timeZone, action, index, text, model)))
        return result.optString("chat_id", id)
    }

    override suspend fun markRead(id: String) { json(ResourceRequests.markRead(id, WireEmptyRequest())) }

    override suspend fun answerSurface(id: String, surfaceId: String, answer: Map<String, Any?>) {
        json(ResourceRequests.answerSurface(WireSurfaceAnswerRequest(id, surfaceId, answer)))
    }

    override suspend fun overview(id: String): ChatOverview {
        require(!id.contains('/') && id != "." && id != "..")
        return ChatOverview.parse(json(ResourceRequests.overview(id)))
    }

    override suspend fun setRegentHeartbeat(enabled: Boolean) {
        json(ResourceRequests.setRegentHeartbeat(WireRegentHeartbeatRequest(enabled)))
    }

    override suspend fun cancelRegentWakeup(jobId: Int) {
        json(ResourceRequests.cancelRegentWakeup(WireRegentWakeupCancelRequest(jobId)))
    }
    override suspend fun chat(id: String): Chat = chat(id, includeModels = true)
    override suspend fun chat(id: String, includeModels: Boolean): Chat =
        (fetchChat(id, includeModels = includeModels) as ChatFetch.Updated).chat

    override suspend fun fetchChat(
        id: String,
        includeModels: Boolean,
        limit: Int?,
        before: Int?,
        ifNoneMatch: String?,
    ): ChatFetch {
        val started = System.nanoTime()
        val query = WireChatDetailQuery(
            includeModels = if (includeModels) null else false,
            limit = if (supportsMessagePagination) limit else null,
            before = if (supportsMessagePagination) before else null,
        )
        val built = request(ResourceRequests.chat(id, query)).let { req ->
            if (ifNoneMatch != null) req.newBuilder().header("If-None-Match", ifNoneMatch).build() else req
        }
        val raw = executeRaw(built, reads, allowNotModified = ifNoneMatch != null)
        if (raw.code == 304) return ChatFetch.NotModified
        val received = System.nanoTime()
        val rawJson = requireNotNull(raw.body)
        val result = withContext(Dispatchers.Default) { Chat.parse(JSONObject(rawJson)) }
        if (BuildConfig.DEBUG) runCatching {
            android.util.Log.d("SuzentPerformance",
                "chat fetch_ms=${(received - started) / 1_000_000} decode_ms=${(System.nanoTime() - received) / 1_000_000} bytes=${rawJson.length} messages=${result.messages.size}")
        }
        return ChatFetch.Updated(result, raw.etag, rawJson)
    }
    override suspend fun media(chatId: String, mediaId: String, destination: File) = withContext(Dispatchers.IO) {
        require(!chatId.contains('/') && chatId != "." && chatId != "..")
        require(mediaId.matches(Regex("^[0-9a-f]{32}$")))
        val call = reads.newCall(request(ResourceRequests.media(chatId, mediaId)))
        val partial = File(destination.parentFile, destination.name + ".part")
        try {
            currentCoroutineContext()[kotlinx.coroutines.Job]?.invokeOnCompletion { if (it != null) call.cancel() }
            call.execute().use { response ->
                if (!response.isSuccessful) throw HttpFailure(response.code)
                val body = response.body ?: throw IOException("Empty response")
                partial.sink().buffer().use { it.writeAll(body.source()) }
            }
            if (!partial.renameTo(destination)) throw IOException("Could not keep downloaded media")
        } finally {
            partial.delete()
        }
    }
    override suspend fun upload(id: String, attachments: List<PendingAttachment>): List<String> {
        require(!id.contains('/') && id != "." && id != "..")
        val form = MultipartBody.Builder().setType(MultipartBody.FORM).apply {
            attachments.forEach { addFormDataPart("files", it.name, it.file.asRequestBody(it.mimeType.toMediaTypeOrNull())) }
        }.build()
        val url = backend.endpoint(ResourceRequests.upload().path(sharedResources)).newBuilder().addQueryParameter("chat_id", id).build()
        val request = Request.Builder().url(url).apply { if (token.isNotEmpty()) header("Authorization", "Bearer $token") }.post(form).build()
        val issued = execute(request, http).getJSONArray("attachments")
        return (0 until issued.length()).map { issued.getJSONObject(it).getString("id") }
    }

    override suspend fun send(id: String, text: String, model: String?, attachments: List<String>) {
        val call = ResourceRequests.send(WireSendRequest(id, timeZone, text, model, UUID.randomUUID().toString(), attachments))
        try { json(call) }
        catch (failure: Exception) {
            if (failure is HttpFailure || failure is CancellationException) throw failure
            json(call)
        }
    }

    override suspend fun approvals(id: String): ApprovalState {
        require(!id.contains('/') && id != "." && id != "..")
        val value = json(ResourceRequests.approvals(id))
        val pending = value.getJSONArray("pending")
        return ApprovalState((0 until pending.length()).map { ApprovalRequest.parse(pending.getJSONObject(it)) }, value.optBoolean("isRunning"))
    }
    override suspend fun decideApprovals(id: String, pending: List<ApprovalRequest>, choices: Map<String, String>) {
        val decisions = pending.map { WireApprovalChoice(id, it.id, choices.getValue(it.id), it.kind) }
        json(ResourceRequests.decideApprovals(WireApprovalBatch(id, decisions)))
    }

    override suspend fun stop(id: String) { json(ResourceRequests.stop(WireChatRequest(id))) }

    override suspend fun steer(id: String, text: String, model: String?) {
        json(ResourceRequests.steer(WireSteerRequest(id, timeZone, text, model)))
    }

    override suspend fun observe(id: String, event: suspend (JSONObject) -> Unit) = observe(id, null, event)

    override suspend fun observe(id: String, activity: LiveActivityBuffer?, event: suspend (JSONObject) -> Unit) = withContext(Dispatchers.IO) {
        var recovery = activity?.recovery() ?: StreamRecovery()
        repeat(5) { attempt ->
            currentCoroutineContext().ensureActive()
            val call = http.newCall(request(ResourceRequests.observe(WireObserveRequest(id)).copy(body = recovery.request(id))))
            liveCall = call
            try {
                call.execute().use { response ->
                    if (!response.isSuccessful) {
                        throw HttpFailure(response.code)
                    }
                    if (response.code == 204) return@withContext
                    if (response.body?.contentType()?.subtype != "event-stream") throw IOException("Invalid stream")
                    val source = response.body?.source() ?: throw IOException("Empty stream")
                    val decoder = SSEDecoder()
                    while (!call.isCanceled()) {
                        val line = source.readUtf8Line() ?: break
                        val payload = decoder.consume(line) ?: continue
                        val events = recovery.consume(JSONObject(payload))
                        activity?.applyFrame(events, recovery)
                        events.forEach { event(it) }
                        if (recovery.ended) break
                    }
                    if (call.isCanceled()) throw CancellationException("Observer detached")
                    if (recovery.ended) {
                        if (recovery.superseded) recovery = StreamRecovery()
                        else if (recovery.persisted) return@withContext
                        else throw StreamRejected("Response was not saved")
                    } else throw IOException("Interrupted stream")
                }
            } catch (error: Exception) {
                if (call.isCanceled() || error is CancellationException) throw CancellationException("Observer detached", error)
                if (error is HttpFailure && error.code < 500) throw error
                if (error is StreamRejected || attempt == 4) throw error
            } finally { if (liveCall === call) liveCall = null }
            delay(250L * (1L shl attempt))
        }
        throw IOException("Interrupted stream")
    }

    private class StreamRejected(message: String) : IOException(message)

    fun node(listener: WebSocketListener): WebSocket {
        val request = Request.Builder().url(backend.endpoint("ws/node")).build()
        return tunnel?.webSocket(request, listener) ?: http.newWebSocket(request, listener)
    }

    fun cancelNode(socket: WebSocket) {
        http.dispatcher.executorService.execute { socket.cancel() }
    }

    override fun cancelLive() {
        val call = liveCall ?: return
        http.dispatcher.executorService.execute { call.cancel() }
    }
    override fun dropIdleConnections() {
        http.dispatcher.executorService.execute {
            tunnel?.dropIdleLink()
            reads.connectionPool.evictAll()
        }
    }
    override fun close() {
        // TLS shutdown can write close_notify, including when evicting an idle socket.
        http.dispatcher.executorService.execute {
            tunnel?.close()
            http.dispatcher.cancelAll()
            http.connectionPool.evictAll()
            reads.connectionPool.evictAll()
        }
    }
}

/** [label] is the agent's own wording for the choice; empty when it gave none. */
data class ApprovalAction(val id: String, val behavior: String, val label: String = "")
data class ApprovalRequest(val id: String, val kind: String, val toolName: String, val args: String, val reason: String, val actions: List<ApprovalAction>) {
    companion object {
        fun parse(value: JSONObject): ApprovalRequest {
            val actions = value.getJSONArray("actions")
            return ApprovalRequest(value.getString("id"), value.getString("kind"), value.getString("tool_name"), value.getString("args"), value.optString("reason"),
                (0 until actions.length()).map { val action = actions.getJSONObject(it); ApprovalAction(action.getString("id"), action.getString("behavior"), action.optString("label")) })
        }
    }
}
data class ApprovalState(val pending: List<ApprovalRequest>, val running: Boolean)
