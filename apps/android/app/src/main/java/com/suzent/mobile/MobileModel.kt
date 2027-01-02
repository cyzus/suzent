package com.suzent.mobile

import android.app.Application
import android.graphics.Bitmap
import android.net.Uri
import android.os.SystemClock
import android.provider.Settings
import android.util.LruCache
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject

class MobileModel(application: Application) : AndroidViewModel(application) {
    private var originState by mutableStateOf("")
    // Declared before init: the origin setter reads it while init restores the saved desktop.
    private val mailboxArchivePreferences by lazy { getApplication<Application>().getSharedPreferences("mailbox_archive", android.content.Context.MODE_PRIVATE) }
    var origin: String
        get() = originState
        set(value) { if (value != originState) { originState = value; loadMailboxArchive() } }
    var invitationText by mutableStateOf("")
    var pairingInvitation by mutableStateOf<PairingInvitation?>(null)
    var pairingPreview by mutableStateOf<PairingPreview?>(null)
    var pairingStatus by mutableStateOf<String?>(null)
    var awaitingDesktop by mutableStateOf(false)
    var device by mutableStateOf<ClientDevice?>(null)
    var canReconnect by mutableStateOf(false)
    var reconnecting by mutableStateOf(false)
    var reconnectStage by mutableStateOf(0)
        private set
    var reconnectStatus by mutableStateOf<String?>(null)
        private set
    private var reconnectJob: Job? = null
    private var reconnectDebounceJob: Job? = null
    private var reconnectEpoch = 0L
    private val reconnectBackoff = ReconnectBackoff()
    private val networkMonitor = DefaultNetworkMonitor(application) {
        viewModelScope.launch(Dispatchers.Main.immediate) { handleNetworkChange() }
    }
    private var pairingJob: Job? = null
    var mailbox by mutableStateOf(MailboxPage())
    var mailboxChats by mutableStateOf<Map<String, Chat>>(emptyMap())
    var mailboxSupported by mutableStateOf(false)
    var mailboxCategory by mutableStateOf("all")
    var mailboxScope by mutableStateOf(MailboxScope.ALL)
    var mailboxUnreadSupported by mutableStateOf(false)
    var mailboxItemSupported by mutableStateOf(false)
    var mailboxUnreadCount by mutableStateOf(0)
    var mailboxVisible by mutableStateOf(false)
    /** Latest event ids of threads archived on this phone; a newer event brings the thread back. */
    var mailboxArchived by mutableStateOf<Set<Int>>(emptySet())
    var mailboxUndo by mutableStateOf<MailboxUndo?>(null)
    var mailboxLoading by mutableStateOf(false)
        private set
    var mailboxOffset by mutableStateOf(0)
    var mailboxBusy by mutableStateOf(false)
    var mailboxError by mutableStateOf<String?>(null)
    private var mailboxRevision = 0
    private var mailboxMutation = 0
    private val mailboxPayloads = mutableMapOf<Int, String>()
    var scheduledTasks by mutableStateOf<List<ScheduledTask>>(emptyList())
        private set
    /** Regent's board of chats by where they stand; empty when the desktop doesn't serve it. */
    private var regentBoard by mutableStateOf(RegentBoard())
    val board get() = regentBoard.chats
    val nextSteps get() = regentBoard.nextSteps
    private val supportsStepActions get() = regentBoard.stepActions && device?.permissions?.allChats == true
    val canStartStep get() = supportsStepActions && device?.permissions?.send == true
    val regentRunning get() = streaming || selected?.running == true
    val canDismissStep get() = supportsStepActions && device?.permissions?.manageChats == true
    var pendingStep by mutableStateOf<Int?>(null)
        private set

    fun dismissStep(step: RegentStep, onSuccess: () -> Unit) {
        val api = client ?: return
        if (busy || pendingStep != null || !canDismissStep || step !in nextSteps) return
        pendingStep = step.id
        viewModelScope.launch {
            try {
                check(api.resourceAPI.dismissRegentStep(WireRegentStepRequest(step.id)).ok != false)
                if (client === api) {
                    regentBoard = regentBoard.copy(nextSteps = nextSteps.filterNot { it.id == step.id })
                    onSuccess()
                    refreshNow(poll = true)
                }
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) { if (client === api) handle(failure) }
            finally { pendingStep = null }
        }
    }

    fun canReplyTo(row: ChatBoardRow): Boolean {
        val permissions = device?.permissions ?: return false
        return permissions.send && (permissions.allChats || row.chatId in permissions.chatIds)
    }

    fun answerTodo(row: ChatBoardRow, option: Int, edited: String?, onSuccess: () -> Unit) {
        val answer = row.todo?.answer(option, edited) ?: return
        if (!canReplyTo(row) || row.chatId.isBlank() || board.none { it.chatId == row.chatId && it.todo == row.todo }) {
            error = text(R.string.regent_step_unavailable)
            return
        }
        submit(answer.text, emptyList(), fromDraft = false, answer = answer, targetId = row.chatId) {
            if (it) onSuccess()
        }
    }

    var projects by mutableStateOf<List<Project>>(emptyList())
    var modelCatalog by mutableStateOf<ModelCatalog?>(null)
    var modelCatalogBusy by mutableStateOf(false)
    private var modelCatalogGeneration: Int? = null
    var modelCatalogError by mutableStateOf<String?>(null)
    var selectedModel by mutableStateOf<String?>(null)
    private val modelPreferences = application.getSharedPreferences("model_preferences", android.content.Context.MODE_PRIVATE)

    var sentVersion by mutableStateOf(0)
    var openedVersion by mutableStateOf(0)
    var openingChatId by mutableStateOf<String?>(null)
        private set
    var loadingOlderMessages by mutableStateOf(false)
        private set
    var pinnedVersion by mutableStateOf(0)
    var pairingVersion by mutableStateOf(0)
    private val drafts = mutableMapOf<String, String>()
    var chatPages by mutableStateOf<Map<ChatPageQuery, ChatPage>>(emptyMap())
        private set
    var loadingPages by mutableStateOf<Set<ChatPageQuery>>(emptySet())
        private set
    private var navigationRevision = 0
    var navigationVersion by mutableStateOf(0)
        private set
    private var lastNavigationRefresh = 0L

    fun pageChats(query: ChatPageQuery): List<Chat> {
        val byId = chats.associateBy { it.id }
        return chatPages[query]?.chats.orEmpty().mapNotNull { byId[it.id] }
    }
    suspend fun loadPage(query: ChatPageQuery, more: Boolean = false) {
        val api = client ?: return
        if (query in loadingPages || !more && query in chatPages) return
        val offset = if (more) chatPages[query]?.nextOffset ?: return else 0
        val current = generation
        val revision = navigationRevision
        loadingPages = loadingPages + query
        try {
            val page = api.chatPage(query, offset, 30)
            currentCoroutineContext().ensureActive()
            if (current != generation || revision != navigationRevision) return
            if (query.kind == "search") chatPages = chatPages.filterKeys { it.kind != "search" || it == query }
            chatPages = chatPages + (query to if (more) chatPages[query]?.appending(page) ?: page else page)
            mergeNavigationChats(page.chats)
            val retained = chatPages.values.flatMap { it.chats.map { chat -> chat.id } }.toSet()
            chats = chats.filter { it.isRegent || it.id == selected?.id || it.id in retained }
        } catch (failure: CancellationException) { throw failure }
        catch (failure: Exception) { if (current == generation && revision == navigationRevision) handle(failure) }
        finally { if (revision == navigationRevision) loadingPages = loadingPages - query }
    }
    private fun mergeNavigationChats(updates: List<Chat>) {
        val ids = updates.map { it.id }.toSet()
        chats = chats.filterNot { it.id in ids } + updates
    }
    private fun applyNavigation(initial: InitialNavigation) {
        navigationRevision++
        navigationVersion++
        loadingPages = emptySet()
        chatPages = mapOf(ChatPageQuery() to initial.recent, ChatPageQuery("pinned") to initial.pinned)
        chats = initial.chats
        projects = initial.metadata.projects
        lastNavigationRefresh = System.currentTimeMillis()
    }
    private suspend fun refreshNavigation(api: MobileClient, poll: Boolean) {
        val current = generation
        val revision = navigationRevision
        if (!poll || chatPages.isEmpty()) {
            val initial = api.initialNavigation()
            if (current != generation || revision != navigationRevision) return
            applyNavigation(initial)
        } else {
            val requested = chats.map { it.id }.toSet()
            val updates = api.chatStatuses(requested.toList())
            if (current != generation || revision != navigationRevision) return
            chats = chats.filterNot { it.id in requested } + updates
            // Collapsed projects have no loaded rows, so their running and unread marks come from metadata.
            val metadata = api.navigationMetadata()
            if (current != generation || revision != navigationRevision) return
            projects = metadata.projects
            metadata.regent?.let { mergeNavigationChats(listOf(it)) }
            if (System.currentTimeMillis() - lastNavigationRefresh >= 60_000) {
                val recentIds = chatPages[ChatPageQuery()]?.chats?.map { it.id }
                val pinnedIds = chatPages[ChatPageQuery("pinned")]?.chats?.map { it.id }
                fun ChatPage?.isSinglePage() = this == null || nextOffset == 30 || (nextOffset == null && total <= 30)
                val recent = if (chatPages[ChatPageQuery()] != null && chatPages[ChatPageQuery()].isSinglePage()) api.chatPage(ChatPageQuery()) else null
                val pinned = if (chatPages[ChatPageQuery("pinned")].isSinglePage()) api.chatPage(ChatPageQuery("pinned")) else null
                if (current != generation || revision != navigationRevision) return
                if (recent != null && ChatPageQuery() !in loadingPages && chatPages[ChatPageQuery()]?.chats?.map { it.id } == recentIds) {
                    chatPages = chatPages + (ChatPageQuery() to recent); mergeNavigationChats(recent.chats)
                }
                if (pinned != null && ChatPageQuery("pinned") !in loadingPages && chatPages[ChatPageQuery("pinned")]?.chats?.map { it.id } == pinnedIds) {
                    chatPages = chatPages + (ChatPageQuery("pinned") to pinned); mergeNavigationChats(pinned.chats)
                }
                lastNavigationRefresh = System.currentTimeMillis()
            }
        }
    }

    var chats by mutableStateOf<List<Chat>>(emptyList())
    var selected by mutableStateOf<Chat?>(null)
    var draft by mutableStateOf("")
    var attachments by mutableStateOf<List<PendingAttachment>>(emptyList())
    var attachmentsSupported by mutableStateOf(false)
    var regentVisible = false
    private var chatVisibleState by mutableStateOf(false)
    /** The open conversation is on screen, so its finished replies count as read. */
    var chatVisible: Boolean
        get() = chatVisibleState
        set(value) {
            if (chatVisibleState == value) return
            chatVisibleState = value
            if (!value) speech.stopAll()
        }
    var liveParts by mutableStateOf<List<MessagePart>>(emptyList())
    var liveCitationSources by mutableStateOf<List<CitationSource>>(emptyList())
    var pendingApprovals by mutableStateOf<List<ApprovalRequest>>(emptyList())
    var approvalChoices by mutableStateOf<Map<String, String>>(emptyMap())
    var approvalBusy by mutableStateOf(false)
    var checkingApprovals by mutableStateOf(false)
        private set
    private var approvalEpoch = 0L
    private var decidedApprovalIds: Set<String> = emptySet()
    var error by mutableStateOf<String?>(null)
    /** The last refresh could not reach the computer; polling keeps trying and clears it. */
    var connectionStalled by mutableStateOf(false)
        private set
    var busy by mutableStateOf(false)
    /** Loading the demo keeps the welcome screen up instead of the pairing progress view. */
    var startingDemo by mutableStateOf(false)
        private set
    var streaming by mutableStateOf(false)
    /**
     * Following a turn that was already running, before its snapshot has landed. Its parts are not
     * known yet, so the reply must not read as "nothing streamed" and replay the opening animation.
     */
    var attaching by mutableStateOf(false)
        private set
    var isDemo by mutableStateOf(false)
        private set
    var demoPrompts by mutableStateOf<List<String>>(emptyList())
        private set
    /** The demo's sample identity, so its star chart can be tried without a computer. */
    var demoIdentity by mutableStateOf<DemoIdentity?>(null)
        private set
    var connected by mutableStateOf(false)
    /** Only a desktop that cannot use this phone's own credential needs the switch and a second approval. */
    var nodeAutomatic by mutableStateOf(false)
        private set
    var nodeEnabled by mutableStateOf(false)
    var nodeStatus by mutableStateOf(text(R.string.node_off))
    /** The agent's question that is on screen now. */
    var locationRequest by mutableStateOf<LocationRequest?>(null)
        private set
    private val pushAlerts = PushAlerts.get(application)
    /** The connected desktop can send alerts and this build has Firebase options. */
    var pushAlertsSupported by mutableStateOf(false)
        private set
    var pushAlertsOn by mutableStateOf(false)
        private set
    var pushAlertsBusy by mutableStateOf(false)
        private set
    /** The connected desktop lets this phone choose the optional reply and inbox alerts. */
    var pushCategoriesSupported by mutableStateOf(false)
        private set
    /** False for a subscription saved before categories existed: it has no send token to repeat, and the desktop holds no categories for it. */
    var pushCategoriesEditable by mutableStateOf(false)
        private set
    var pushRepliesOn by mutableStateOf(true)
        private set
    var pushInboxOn by mutableStateOf(false)
        private set
    private val store = CredentialStore(application)
    private val identityStore = PhoneIdentityStore(application)
    /** The user's identity as the newest roster this phone keeps shows it. */
    /** The user's other computers, as the paired computer lists them, that this phone can pair with directly. */
    var otherComputers by mutableStateOf<List<OtherComputer>>(emptyList())
        private set
    /** The roster key of the computer this phone is pairing with from the device list. */
    var connectingComputer by mutableStateOf<String?>(null)
        private set
    var identity by mutableStateOf(runCatching { IdentityRoster.parse(identityStore.roster()) }.getOrNull())
        private set
    /** Where this phone stands in the identity on the connected desktop ("joined", "pending", "declined", "none", "revoked"); null until it answers. */
    var identityStatus by mutableStateOf<String?>(null)
        private set
    /** This phone's device key, to find it in the roster. */
    var phoneKey by mutableStateOf(runCatching { identityStore.key().publicHex }.getOrNull())
        private set
    private var identityMembers by mutableStateOf<Map<String, String>>(emptyMap())
    private var desktopKeys by mutableStateOf<Map<String, String>>(emptyMap())
    var desktops by mutableStateOf(SavedDesktops())
        private set
    /** The saved desktop being probed before a switch; the current one stays usable meanwhile. */
    var checkingDesktop by mutableStateOf<String?>(null)
        private set
    private var switchJob: Job? = null
    private var repairActive = false
    private val connection: Connection? get() = desktops.active?.connection
    private var client: MobileClient? = null
    private val connectionUpgrade = ConnectionUpgrade<BackendClient>(viewModelScope)
    private var identitySyncedAt = 0L
    // Previously captured clients may still serve polling requests or the device socket.
    private val retiredClients = mutableListOf<MobileClient>()
    val voice = VoiceSession(application, viewModelScope, { error = text(it) }, { refresh() },
        onChatBound = { bindVoiceChat(it) }, onEnded = { settleVoiceChat() })
    val speech = SpeechPlaybackController(application, viewModelScope) { chatId, item -> mediaFile(chatId, item) }
        .apply { setAutoplay(AppPreferences.autoplaySpeech) }
    private var seedSpeechOnNextRefresh = false

    fun setAutoplaySpeech(enabled: Boolean) {
        AppPreferences.autoplaySpeech = enabled
        speech.setAutoplay(enabled)
    }

    private fun canAutoplaySpeech(chatId: String): Boolean =
        foreground && chatVisible && selected?.id == chatId && !voice.active

    private fun handleSpeechTranscript(chatId: String, saved: Chat, allowAutoplay: Boolean) {
        val shouldPlay = allowAutoplay && !seedSpeechOnNextRefresh && canAutoplaySpeech(chatId)
        seedSpeechOnNextRefresh = false
        if (shouldPlay) speech.enqueueAutomaticMessages(chatId, saved.messages)
        else speech.seedMessages(saved.messages)
    }
    // A call started from a new conversation: the composer it started from and
    // the chat the desktop created for it once the call is ready.
    private var voiceComposer: Chat? = null
    private var voiceChatId: String? = null
    val voiceSupported: Boolean get() = (client as? BackendClient)?.supportsVoice == true
    val overviewSupported: Boolean get() = client?.supportsChatOverview == true
    val supportsBoard: Boolean get() = client?.supportsChatStates == true

    /** The plan and context panel reads on demand; null while unavailable. */
    suspend fun overview(chatId: String): ChatOverview? {
        val api = client?.takeIf { it.supportsChatOverview && chatId.isNotEmpty() } ?: return null
        return try { api.overview(chatId) } catch (failure: CancellationException) { throw failure } catch (_: Exception) { null }
    }

    suspend fun setRegentHeartbeat(enabled: Boolean): Boolean {
        val api = client?.takeIf { device?.permissions?.manageChats == true } ?: return false
        return try {
            api.setRegentHeartbeat(enabled)
            true
        } catch (failure: CancellationException) { throw failure }
        catch (failure: Exception) { handle(failure); false }
    }

    suspend fun cancelRegentWakeup(jobId: Int): Boolean {
        val api = client?.takeIf { device?.permissions?.manageChats == true } ?: return false
        return try {
            api.cancelRegentWakeup(jobId)
            true
        } catch (failure: CancellationException) { throw failure }
        catch (failure: Exception) { handle(failure); false }
    }

    suspend fun markMailboxItemRead(id: Int): Boolean {
        val api = client ?: return false
        return try {
            api.readMailbox(listOf(id), all = false)
            mailbox = mailbox.copy(
                items = mailbox.items.map { if (it.id == id) it.copy(readAt = it.readAt ?: "read") else it },
                unread = (mailbox.unread - 1).coerceAtLeast(0),
            )
            true
        } catch (failure: CancellationException) { throw failure }
        catch (failure: Exception) { handle(failure); false }
    }

    suspend fun resolveQueuedChat(chatId: String): Boolean {
        val api = client?.takeIf { device?.permissions?.manageChats == true } ?: return false
        val current = generation
        return try {
            api.manageChat(chatId, "resolve")
            if (api.supportsChatStates) {
                val rows = runCatching { api.regentBoard() }.getOrNull()
                if (rows != null && generation == current) regentBoard = rows
            }
            true
        } catch (failure: CancellationException) { throw failure }
        catch (failure: Exception) { if (generation == current) handle(failure); false }
    }

    private val mediaDownloads = mutableMapOf<String, kotlinx.coroutines.Deferred<java.io.File?>>()

    /** A tool's image, video or audio, downloaded once into the cache; null when it can't be fetched. */
    suspend fun mediaFile(chatId: String, item: MediaItem): java.io.File? {
        val api = client ?: return null
        // Ids are per desktop path, so each desktop keeps its own folder.
        val desktop = Integer.toHexString((desktops.activeId ?: "demo").hashCode())
        val directory = java.io.File(getApplication<Application>().cacheDir, "media/$desktop").apply { mkdirs() }
        // The original name, so a shared file arrives as report.pdf rather than an id.
        val file = java.io.File(java.io.File(directory, item.id).apply { mkdirs() }, item.safeName)
        if (file.isFile) return file
        val download = synchronized(mediaDownloads) {
            mediaDownloads.getOrPut(file.path) {
                viewModelScope.async(Dispatchers.IO) {
                    try { api.media(chatId, item.id, file); file }
                    catch (failure: CancellationException) { throw failure }
                    catch (_: Exception) { null }
                    finally { synchronized(mediaDownloads) { mediaDownloads.remove(file.path) } }
                }
            }
        }
        return download.await()
    }

    var files by mutableStateOf<List<Artifact>>(emptyList())
        private set
    /** The conversations behind [files] that this phone may open. */
    var fileChats by mutableStateOf<Map<String, Chat>>(emptyMap())
        private set
    var filesLoading by mutableStateOf(false)
        private set
    var filesLoaded by mutableStateOf(false)
        private set
    var filesError by mutableStateOf<String?>(null)
        private set
    /** Whether the connected desktop lists its files; false until the first refresh asks. */
    var filesSupported by mutableStateOf(false)
        private set
    var artifactThumbsSupported by mutableStateOf(false)
        private set
    private var filesRevision = 0
    private var filesEtag: String? = null
    private val fileThumbnailCache = LruCache<String, Bitmap>(120)
    private val fileThumbnailGate = Semaphore(4)

    fun refreshFiles(): Job = viewModelScope.launch {
        val api = client
        filesSupported = api?.supportsArtifacts == true
        artifactThumbsSupported = api?.supportsArtifactThumbs == true
        if (api == null || !api.supportsArtifacts) { files = emptyList(); fileChats = emptyMap(); filesEtag = null; filesLoaded = api != null; return@launch }
        val revision = ++filesRevision
        filesLoading = true
        try {
            when (val fetched = api.fetchArtifacts(filesEtag)) {
                ArtifactsFetch.NotModified -> {
                    if (revision != filesRevision) return@launch
                    filesError = null; filesLoaded = true
                }
                is ArtifactsFetch.Updated -> {
                    if (revision != filesRevision) return@launch
                    files = fetched.items; filesEtag = fetched.etag; filesError = null; filesLoaded = true
                }
            }
        } catch (failure: CancellationException) { throw failure }
        catch (failure: Exception) {
            if (revision != filesRevision) return@launch
            filesError = text(R.string.files_sync_error)
            if (failure is BackendClient.HttpFailure && failure.code == 401) handle(failure)
        } finally {
            if (revision == filesRevision) filesLoading = false
        }
    }

    /** A listed file, downloaded once into the cache; null when it can't be fetched. */
    suspend fun artifactFile(item: Artifact, progress: (Float?) -> Unit = {}): java.io.File? {
        val api = client ?: return null
        val desktop = Integer.toHexString((cacheDesktopId ?: "demo").hashCode())
        val directory = java.io.File(getApplication<Application>().cacheDir, "media/$desktop/files/${item.id}").apply { mkdirs() }
        val file = java.io.File(directory, item.media.safeName)
        if (file.isFile) return file
        val download = synchronized(mediaDownloads) {
            mediaDownloads.getOrPut(file.path) {
                viewModelScope.async(Dispatchers.IO) {
                    try { api.artifactFile(item.id, file, maxWidth = null, progress = progress); file }
                    catch (failure: CancellationException) { throw failure }
                    catch (_: Exception) { null }
                    finally { synchronized(mediaDownloads) { mediaDownloads.remove(file.path) } }
                }
            }
        }
        return download.await()
    }

    /** Cached grid thumbnail for an image artifact; uses server-side `?w=` thumbnails with bounded concurrency. */
    suspend fun artifactThumbnail(item: Artifact, maxSide: Int = 480): Bitmap? {
        if (!item.isImage) return null
        val desktop = Integer.toHexString((cacheDesktopId ?: "demo").hashCode())
        val cacheKey = "$desktop/${item.id}/$maxSide"
        synchronized(fileThumbnailCache) { fileThumbnailCache.get(cacheKey) }?.let { return it }

        // Reuse the full cached file if it was already downloaded for fullscreen preview.
        val fullFile = java.io.File(getApplication<Application>().cacheDir, "media/$desktop/files/${item.id}/${item.media.safeName}")
        if (fullFile.isFile) {
            val decoded = withContext(Dispatchers.IO) { decodeImage(fullFile, maxSide) }
            if (decoded != null) synchronized(fileThumbnailCache) { fileThumbnailCache.put(cacheKey, decoded) }
            return decoded
        }

        val api = client ?: return null
        val thumbDir = java.io.File(getApplication<Application>().cacheDir, "media/$desktop/file-thumbs/${item.id}").apply { mkdirs() }
        val thumbFile = java.io.File(thumbDir, "w$maxSide.img")
        val ready = if (thumbFile.isFile) {
            thumbFile
        } else {
            val maxWidth = if (artifactThumbsSupported) maxSide else null
            val download = synchronized(mediaDownloads) {
                mediaDownloads.getOrPut(thumbFile.path) {
                    viewModelScope.async(Dispatchers.IO) {
                        fileThumbnailGate.withPermit {
                            try { api.artifactFile(item.id, thumbFile, maxWidth = maxWidth); thumbFile }
                            catch (failure: CancellationException) { throw failure }
                            catch (_: Exception) { null }
                            finally { synchronized(mediaDownloads) { mediaDownloads.remove(thumbFile.path) } }
                        }
                    }
                }
            }
            download.await()
        } ?: return null
        val decoded = withContext(Dispatchers.IO) { decodeImage(ready, maxSide) }
        if (decoded != null) synchronized(fileThumbnailCache) { fileThumbnailCache.put(cacheKey, decoded) }
        return decoded
    }

    private val videoCoverCache = LruCache<String, MediaCover>(40)

    /** A tool's video, played from the desktop unless [mediaFile] has already kept it. */
    internal fun mediaVideo(chatId: String, item: MediaItem): VideoSource? {
        val api = client ?: return null
        val folder = java.io.File(getApplication<Application>().cacheDir, "media/${Integer.toHexString((desktops.activeId ?: "demo").hashCode())}/${item.id}")
        return VideoSource(java.io.File(folder, item.safeName), folder) { offset, length -> api.mediaRange(chatId, item.id, offset, length) }
    }

    /** A listed video, played from the desktop unless [artifactFile] has already kept it. */
    internal fun artifactVideo(item: Artifact): VideoSource? {
        val api = client ?: return null
        val media = java.io.File(getApplication<Application>().cacheDir, "media/${Integer.toHexString((cacheDesktopId ?: "demo").hashCode())}")
        return VideoSource(java.io.File(media, "files/${item.id}/${item.media.safeName}"), java.io.File(media, "file-thumbs/${item.id}")) { offset, length ->
            api.artifactRange(item.id, offset, length)
        }
    }

    /** Cached grid cover for a video artifact. */
    internal suspend fun artifactVideoCover(item: Artifact): MediaCover? {
        val key = "${cacheDesktopId ?: "demo"}/${item.id}"
        videoCoverCache.get(key)?.let { return it }
        return artifactVideo(item)?.cover()?.also { videoCoverCache.put(key, it) }
    }

    private val toolDetails = object : LinkedHashMap<String, ToolDetail>(16, .75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, ToolDetail>?): Boolean = size > 8
    }

    /** The whole call behind a shortened history entry; null when the desktop cannot send it. */
    suspend fun toolDetail(chatId: String, toolCallId: String): ToolDetail? {
        val api = client?.takeIf { it.supportsToolDetail } ?: return null
        val key = "$chatId/$toolCallId"
        toolDetails[key]?.let { return it }
        return try { api.toolDetail(chatId, toolCallId).also { toolDetails[key] = it } }
        catch (failure: CancellationException) { throw failure }
        catch (_: Exception) { null }
    }

    val voiceUnavailableReason: Int? get() = when {
        isDemo -> R.string.voice_demo_unavailable
        !voiceSupported -> R.string.voice_setup_required
        device?.permissions?.send != true || device?.permissions?.stop != true -> R.string.voice_grant_required
        selected?.id?.isEmpty() == true && device?.permissions?.createChats != true -> R.string.composer_create_required
        else -> null
    }

    fun startVoice() {
        voiceUnavailableReason?.let { error = text(it); return }
        val api = client as? BackendClient ?: return
        val chat = selected ?: return
        if (!voiceSupported || busy || streaming || device?.permissions?.send != true || device?.permissions?.stop != true) return
        error = null
        val current = generation
        voiceComposer = null; voiceChatId = null
        speech.stopAll()
        voice.start {
            var id = chat.id
            if (id.isEmpty()) {
                check(device?.permissions?.createChats == true)
                if (api.supportsVoiceNewChat) {
                    // The desktop creates the chat and drops it again if the call
                    // never hands anything to Suzent, so no empty chat is left behind.
                    check(current == generation)
                    voiceComposer = chat
                    return@start VoiceTarget(api, "", chat.projectId)
                }
                busy = true
                val created = try { api.create(text(R.string.voice_conversation), chat.projectId) } finally { busy = false }
                currentCoroutineContext().ensureActive()
                check(current == generation)
                selected = created
                chats = listOf(created) + chats
                id = created.id
            }
            VoiceTarget(api, id)
        }
    }

    private fun bindVoiceChat(id: String) {
        val composer = voiceComposer ?: return
        if (selected?.id != composer.id || selected?.projectId != composer.projectId) return
        voiceChatId = id
        val bound = composer.copy(id = id, title = text(R.string.voice_conversation), messages = emptyList())
        selected = bound
        chats = listOf(bound) + chats.filterNot { it.id == id }
    }

    /** Ask the desktop whether it kept the call's chat; if not, go back to the new conversation. */
    private fun settleVoiceChat() {
        val id = voiceChatId ?: return
        val composer = voiceComposer ?: return
        voiceChatId = null; voiceComposer = null
        val api = client ?: return
        val current = generation
        viewModelScope.launch {
            for (wait in longArrayOf(500, 1_500, 3_000, 5_000)) {
                delay(wait)
                if (current != generation) return@launch
                try {
                    if (api.chat(id, includeModels = false).messages.isNotEmpty()) return@launch
                } catch (failure: CancellationException) { throw failure }
                catch (failure: BackendClient.HttpFailure) {
                    if (failure.code != 404 && failure.code != 403) continue
                    chats = chats.filterNot { it.id == id }
                    if (selected?.id == id) selected = composer
                    return@launch
                } catch (_: Exception) { continue }
            }
        }
    }

    private var streamJob: Job? = null
    private var openChatJob: Job? = null
    private var olderMessagesJob: Job? = null
    private var socket: WebSocket? = null
    private var foreground = false
    private var generation = 0
    private val chatCache = ChatCache(application.cacheDir)
    private val cacheDesktopId: String? get() = if (isDemo && SwitchTest.enabled) "bench" else if (isDemo) null else desktops.activeId
    fun seedTest(chat: Chat) { chatCache.putMemory("bench", chat.id, chat, null) }

    // Callers wanting the same conversation at the same time share one tail-window download,
    // and revalidations send If-None-Match so unchanged chats return 304 with zero payload.
    private var detailFetch: Triple<String, Boolean, Deferred<ChatFetch>>? = null
    private val detailFetchedAt = mutableMapOf<String, Long>()
    private var prefetchJob: Job? = null
    private val preparedCache = object : LinkedHashMap<String, PreparedMessages>(12, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, PreparedMessages>?): Boolean = size > 12
    }

    internal fun cachedPrepared(chat: Chat, liveTools: Set<String>, liveShown: Boolean): PreparedMessages? = synchronized(preparedCache) {
        preparedCache[chat.id]?.takeIf {
            it.source === chat.messages && it.indexOffset == chat.messageOffset &&
                it.liveTools == liveTools && it.liveShown == liveShown
        }
    }

    internal fun rememberPrepared(prepared: PreparedMessages) {
        synchronized(preparedCache) { preparedCache[prepared.chatId] = prepared }
    }

    private fun prefetchRecentChats(api: MobileClient, desktopId: String) {
        prefetchJob?.cancel()
        val ids = buildList<String> {
            chats.firstOrNull { it.isRegent && it.id.isNotEmpty() }?.id?.let(::add)
            chats.forEach { if (it.id.isNotEmpty() && !it.isRegent) add(it.id) }
        }.distinct().filter { it != selected?.id }.take(PREFETCH_CHAT_COUNT)
        if (ids.isEmpty()) return
        val gate = Semaphore(2)
        prefetchJob = viewModelScope.launch(Dispatchers.IO) {
            coroutineScope {
                ids.forEach { id ->
                    launch {
                        gate.withPermit {
                            if (chatCache.getMemory(desktopId, id) != null) return@withPermit
                            val disk = chatCache.getDisk(desktopId, id)
                            if (disk != null) {
                                chatCache.putMemory(desktopId, id, disk.chat, disk.etag)
                                rememberPrepared(PreparedMessages(id, disk.chat.messages, presentMessages(disk.chat.messages, emptySet(), disk.chat.messageOffset), disk.chat.messageOffset))
                            }
                            try {
                                when (val fetched = api.fetchChat(id, includeModels = false, limit = INITIAL_MESSAGE_LIMIT, ifNoneMatch = disk?.etag)) {
                                    is ChatFetch.Updated -> {
                                        chatCache.putMemory(desktopId, id, fetched.chat, fetched.etag)
                                        fetched.rawJson?.let { chatCache.putDisk(desktopId, id, fetched.etag, it) }
                                        rememberPrepared(PreparedMessages(id, fetched.chat.messages, presentMessages(fetched.chat.messages, emptySet(), fetched.chat.messageOffset), fetched.chat.messageOffset))
                                    }
                                    ChatFetch.NotModified -> {}
                                }
                            } catch (cancelled: CancellationException) {
                                throw cancelled
                            } catch (_: Exception) {
                                // Best-effort background warmup; never disturb the active screen.
                            }
                        }
                    }
                }
            }
        }
    }

    private suspend fun fetchChat(
        api: MobileClient,
        id: String,
        includeModels: Boolean = false,
        ifNoneMatch: String? = null,
    ): ChatFetch {
        if (id.startsWith("bench-")) { delay(5000); return ChatFetch.NotModified }
        detailFetch?.let { (pending, withModels, job) ->
            if (pending == id && (withModels || !includeModels) && job.isActive) return job.await()
        }
        val desktopId = cacheDesktopId
        val etag = ifNoneMatch ?: desktopId?.let { chatCache.getMemory(it, id)?.etag }
        val job = viewModelScope.async {
            val result = api.fetchChat(
                id,
                includeModels = includeModels,
                limit = INITIAL_MESSAGE_LIMIT,
                ifNoneMatch = if (includeModels) null else etag,
            )
            detailFetchedAt[id] = SystemClock.elapsedRealtime()
            if (result is ChatFetch.Updated && desktopId != null && result.rawJson != null) {
                viewModelScope.launch(Dispatchers.IO) {
                    chatCache.putDisk(desktopId, id, result.etag, result.rawJson)
                }
            }
            result
        }
        detailFetch = Triple(id, includeModels, job)
        return job.await()
    }

    private fun applyFetchedChat(existing: Chat?, result: ChatFetch.Updated): Chat {
        val merged = mergeChatWindow(existing, result.chat)
        cacheDesktopId?.let { desktopId ->
            chatCache.putMemory(desktopId, merged.id, merged, result.etag)
        }
        return merged
    }

    private fun fetchedWithin(id: String, millis: Long): Boolean =
        detailFetchedAt[id]?.let { SystemClock.elapsedRealtime() - it < millis } == true

    private companion object {
        const val INITIAL_MESSAGE_LIMIT = 40
        const val OLDER_MESSAGE_LIMIT = 40
        const val PREFETCH_CHAT_COUNT = 6
    }

    private fun text(id: Int, vararg args: Any): String = getApplication<Application>().getString(id, *args)

    private fun relayClient(route: RelayRoute, token: String, probeOnly: Boolean = false) =
        BackendClient(Backend(RelayRoute.placeholder), token, probeOnly, relay = route)

    init {
        AttachmentFiles.clear(application)
        try { desktops = store.load() } catch (_: Exception) { error = text(R.string.secure_error) }
        origin = connection?.origin.orEmpty()
        canReconnect = connection?.clientProtocol == 1
        viewModelScope.launch {
            if (desktops.activeId in pushAlerts.refresh()) desktops.activeId?.let(::showPushAlerts)
        }
        networkMonitor.start()
    }

    fun startDemo() {
        if (busy || streaming) return
        busy = true
        startingDemo = true
        viewModelScope.launch {
            try {
                val app = getApplication<Application>()
                val demo = withContext(Dispatchers.IO) {
                    DemoClient(app.assets.open("demo.json").bufferedReader().use { it.readText() },
                        java.io.File(app.filesDir, "offline-demo/workspace.json"), asset = { app.assets.open(it) })
                }
                val session = demo.session()
                val navigation = demo.initialNavigation()
                val taskList = demo.scheduledTasks()
                val composer = demo.composer()
                clearSession()
                error = null
                client = demo
                isDemo = true
                demoPrompts = demo.prompts
                demoIdentity = demo.identity
                origin = "demo://offline"
                canReconnect = false
                device = session
                attachmentsSupported = true
                mailboxSupported = demo.supportsMailbox
                mailboxUnreadSupported = demo.supportsMailboxUnread
                mailboxItemSupported = demo.supportsMailboxItem
                artifactThumbsSupported = false
                applyNavigation(navigation); scheduledTasks = taskList
                regentBoard = runCatching { demo.regentBoard() }.getOrDefault(RegentBoard())
                selected = composer
                connected = true
                openedVersion++
            } catch (failure: CancellationException) { throw failure }
            catch (_: Exception) { error = text(R.string.demo_load_error) }
            finally { busy = false; startingDemo = false }
        }
    }

    fun resetDemo() {
        val demo = client as? DemoClient ?: return
        if (busy) return
        generation++
        streamJob?.cancel(); streaming = false; liveParts = emptyList()
        suspendedChats.clear()
        activityBuffer = null
        liveCitationSources = emptyList()
        checkingApprovals = false
        pendingApprovals = emptyList(); approvalChoices = emptyMap(); approvalBusy = false; decidedApprovalIds = emptySet(); approvalEpoch++; drafts.clear(); draft = ""; error = null
        discardAttachments(); discardQueues()
        viewModelScope.launch {
            try {
                demo.reset()
                selected = demo.composer()
                selectedModel = null
                refreshNow()
                openedVersion++
            } catch (failure: CancellationException) { throw failure }
            catch (_: Exception) { error = text(R.string.demo_load_error) }
        }
    }

    fun exitDemo() {
        if (!isDemo || busy) return
        clearSession()
        isDemo = false; demoPrompts = emptyList(); demoIdentity = null; error = null
    }

    /** Repairing re-pairs the active desktop; otherwise a scanned desktop that is already saved is recognised by its identity. */
    fun beginPairing(repairActive: Boolean) { this.repairActive = repairActive }

    /**
     * Pairs this phone directly with one of the user's other computers: the paired computer asks it for an
     * invitation, and the phone then pairs as if it had scanned that computer's QR code.
     */
    fun connectComputer(device: IdentityRoster.Device) {
        val computer = computerFor(device) ?: return
        val api = client as? BackendClient ?: return
        if (busy || streaming || connectingComputer != null || checkingDesktop != null) return
        connectingComputer = device.key
        error = null
        viewModelScope.launch {
            val payload = try { api.computerInvitation(computer.id) }
            catch (failure: CancellationException) { connectingComputer = null; throw failure }
            catch (_: Exception) {
                connectingComputer = null
                error = text(R.string.computer_connect_failed, computer.name)
                return@launch
            }
            beginPairing(repairActive = false)
            stageInvitation(payload, confirm = true)
            // Nothing started: the invitation could not be read.
            if (!busy) connectingComputer = null
        }
    }

    fun computerFor(device: IdentityRoster.Device): OtherComputer? =
        otherComputers.firstOrNull { it.deviceKey.equals(device.key, ignoreCase = true) }

    fun stageInvitation(value: String, confirm: Boolean = false) {
        if (busy) return
        val invitation = try { PairingInvitation.parse(value, BuildConfig.DEBUG) }
        catch (failure: Exception) { handle(failure); return }
        cancelReconnect()
        invitationText = ""
        pairingInvitation = null
        pairingPreview = null
        error = null
        busy = true
        val current = generation
        pairingStatus = text(R.string.pairing_recognized_connecting)
        pairingJob = viewModelScope.launch {
            try {
                val selected = try {
                    resolvePairingInvitation(invitation) { origin ->
                        val trust = invitation.tls ?: invitation.tlsFingerprint?.let { DeviceTrust.fetch(origin, it) }
                        val probe = BackendClient(Backend.parse(origin, BuildConfig.DEBUG), "", probeOnly = true, deviceTrust = trust)
                        try {
                            probe.capabilities()
                            trust to if (invitation.phoneConfirmation) probe.pairingPreview(invitation) else null
                        } finally { probe.close() }
                    }
                } catch (failure: PairingFailure) {
                    // No direct address answered: try the desktop's relay, if it offered one.
                    val relay = invitation.relay
                    if (relay == null || failure.reason == PairingFailure.Reason.EXPIRED) throw failure
                    val probe = relayClient(relay, "", probeOnly = true)
                    try {
                        probe.capabilities()
                        invitation.copy(viaRelay = true) to (invitation.tls to if (invitation.phoneConfirmation) probe.pairingPreview(invitation) else null)
                    } catch (error: CancellationException) { throw error }
                    catch (_: Exception) { throw failure }
                    finally { probe.close() }
                }
                if (current == generation) { pairingPreview = selected.second.second; pairingInvitation = selected.first.copy(tls = selected.second.first) }
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) { if (current == generation) handle(failure) }
            finally { if (current == generation) { busy = false; pairingStatus = null; pairingJob = null } }
            // The user chose this computer from their own devices, so there is nothing left to confirm.
            if (confirm && current == generation) {
                if (pairingInvitation != null) approveDestination() else connectingComputer = null
            }
        }
    }

    fun cancelPairing() {
        connectingComputer = null
        pairingJob?.cancel()
        pairingJob = null
        pairingStatus = null
        pairingInvitation = null
        awaitingDesktop = false
        pairingPreview = null
        generation++
        busy = false
    }

    fun approveDestination() {
        val invitation = pairingInvitation ?: return
        if (busy) return
        cancelReconnect()
        busy = true
        error = null
        val current = generation
        pairingStatus = text(R.string.pairing_sending)
        pairingJob = viewModelScope.launch {
            val bootstrap = invitation.relay?.takeIf { invitation.viaRelay }?.let { relayClient(it, "") }
                ?: BackendClient(Backend.parse(invitation.origin, BuildConfig.DEBUG), "", deviceTrust = invitation.tls)
            val bootstrapOrigin = if (invitation.viaRelay) invitation.origin else bootstrap.backend.origin.toString()
            val target = if (repairActive) desktops.active else desktops.matching(invitation)
            val known = target?.connection
            val desktopName = pairingPreview?.desktopName
            try {
                bootstrap.capabilities()
                val previous = known?.hostToken?.takeIf { bootstrap.supportsPairingRepair }
                val deviceName = pairingDeviceName(android.os.Build.MODEL) {
                    Settings.Global.getString(getApplication<Application>().contentResolver, Settings.Global.DEVICE_NAME)
                }
                val claim = bootstrap.claim(invitation, deviceName,
                    confirmPermissions = invitation.phoneConfirmation && pairingPreview != null,
                    repairProof = previous?.let { pairingRepairProof(it, invitation, "phone") },
                    rotate = known?.origin != bootstrapOrigin,
                    installationId = store.installationId().takeIf { bootstrap.supportsInstallationId },
                    // Pairing never waits on the identity: without a key the phone pairs as before.
                    identityKey = if (bootstrap.supportsIdentity) runCatching { identityStore.key() }.getOrNull() else null)
                val recognized = previous != null && claim.optString("server_proof") == pairingRepairProof(previous, invitation, "desktop")
                require(!claim.has("server_proof") || recognized)
                if (generation != current) return@launch
                if (!invitation.phoneConfirmation) awaitingDesktop = true
                pairingStatus = text(R.string.pairing_finishing)
                while (System.currentTimeMillis() / 1000.0 < claim.getDouble("expires_at")) {
                    currentCoroutineContext().ensureActive()
                    val result = bootstrap.collect(invitation.id, claim.getString("pickup_secret"))
                    if (generation != current) return@launch
                    when (result.getString("status")) {
                        "denied" -> throw PairingFailure(PairingFailure.Reason.DENIED)
                        "approved" -> {
                            val reused = result.optBoolean("reused")
                            require(!reused || (recognized && known?.origin == bootstrapOrigin))
                            val credential = if (reused) requireNotNull(previous) else result.getString("token")
                            require(credential.isNotEmpty())
                            result.optJSONObject("identity")?.optJSONObject("roster")?.let { roster ->
                                runCatching { identityStore.saveRoster(roster) }
                            }
                            val saved = Connection(Backend.parse(invitation.origin, BuildConfig.DEBUG).origin.toString(),
                                credential, nodeToken = if (recognized) known?.nodeToken.orEmpty() else "", clientProtocol = 1, previousToken = if (recognized && !reused) previous.orEmpty() else "",
                                previousOrigin = if (recognized && !reused) known?.origin.orEmpty() else "",
                                origins = invitation.origins, tls = invitation.tls, previousTLS = known?.tls, previousOrigins = known?.origins.orEmpty(),
                                relay = invitation.relay ?: known?.relay,
                                lastRoute = if (invitation.viaRelay) PreferredRoute.RELAY else PreferredRoute.DIRECT)
                            val name = desktopName ?: target?.name ?: defaultDesktopName(saved.origin)
                            val desktop = target?.copy(name = name, connection = saved) ?: SavedDesktop.create(name, saved)
                            var updated = desktops.upserting(desktop)
                            // With nothing connected the new desktop must be the one the reconnect screen offers.
                            if (!connected) updated = updated.copy(activeId = desktop.id)
                            persist(updated)
                            if (!connected) { origin = saved.origin; canReconnect = true }
                            val pendingReconnect = reconnectJob
                            cancelReconnect()
                            pendingReconnect?.join()
                            try { activate(desktop.id) }
                            catch (failure: BackendClient.HttpFailure) {
                                // The generic handler forgets the active desktop, which may still be another one.
                                if (failure.code != 401 || desktops.activeId == desktop.id) throw failure
                                removeDesktop(desktop.id)
                                error = text(R.string.desktop_access_revoked, desktop.name)
                                pairingInvitation = null
                                busy = false; awaitingDesktop = false; pairingStatus = null
                                return@launch
                            }
                            pairingVersion++
                            pairingInvitation = null
                            busy = false; awaitingDesktop = false; pairingStatus = null
                            return@launch
                        }
                        "pending" -> {
                            if (invitation.phoneConfirmation) throw PairingFailure(PairingFailure.Reason.INCOMPATIBLE)
                            delay(1000)
                        }
                        else -> throw PairingFailure(PairingFailure.Reason.INVALID)
                    }
                }
                throw PairingFailure(PairingFailure.Reason.EXPIRED)
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) {
                if (generation == current) { pairingInvitation = null; handle(failure) }
            } finally {
                bootstrap.close()
                if (generation == current) { busy = false; awaitingDesktop = false; pairingStatus = null; connectingComputer = null; pairingJob = null }
            }
        }
    }

    /**
     * Connects to a saved desktop and only then makes it the active one, so a desktop that cannot be
     * reached never tears down the session already open.
     */
    private suspend fun activate(id: String) {
        connectionUpgrade.cancel()
        var saved = requireNotNull(desktops.desktop(id)).connection
        var viaRelay = false
        reconnectStage = 0
        reconnectStatus = text(R.string.reconnect_finding)
        val relay = saved.relay
        val route = resolveConnectionRoute(
            listOf(saved.origin) + saved.origins,
            relay != null,
            preferred = saved.lastRoute,
            probeTimeoutMs = ReconnectTimeouts.PROBE_TIMEOUT_MS,
        ) { route ->
            val probe = when (route) {
                is ConnectionRoute.Direct -> BackendClient(Backend.parse(route.origin, BuildConfig.DEBUG), "", probeOnly = true, deviceTrust = saved.tls)
                ConnectionRoute.Relay -> relayClient(requireNotNull(relay), "", probeOnly = true)
            }
            try { probe.capabilities() } finally { probe.close() }
        }
        when (route) {
            is ConnectionRoute.Direct -> saved = saved.copy(origin = route.origin, lastRoute = PreferredRoute.DIRECT)
            ConnectionRoute.Relay -> {
                viaRelay = true
                saved = saved.copy(lastRoute = PreferredRoute.RELAY)
            }
        }
        require(saved.clientProtocol == 1)
        reconnectStage = 2
        reconnectStatus = text(R.string.reconnect_verifying)
        val candidate = saved.relay?.takeIf { viaRelay }?.let { relayClient(it, saved.hostToken) }
            ?: BackendClient(Backend.parse(saved.origin, BuildConfig.DEBUG), saved.hostToken, deviceTrust = saved.tls)
        try {
            if (saved.previousToken.isNotEmpty()) {
                try { withTimeout(ReconnectTimeouts.SESSION_CHECK_TIMEOUT_MS) { candidate.confirmPairing() } }
                catch (failure: BackendClient.HttpFailure) {
                    if (failure.code != 401) throw failure
                    currentCoroutineContext().ensureActive()
                    val restored = saved.copy(origin = saved.previousOrigin.ifEmpty { saved.origin }, hostToken = saved.previousToken, previousToken = "", previousOrigin = "", tls = saved.previousTLS, previousTLS = null, origins = saved.previousOrigins, previousOrigins = emptyList())
                    persist(desktops.updating(id, restored))
                    candidate.close(); activate(id); return
                }
                val confirmed = saved.copy(previousToken = "", previousOrigin = "", previousTLS = null, previousOrigins = emptyList())
                currentCoroutineContext().ensureActive()
                persist(desktops.updating(id, confirmed))
                saved = confirmed
            } else {
                // A grant replacing a forgotten one stays provisional until confirmed, so activation
                // must not succeed without it. Confirming a finalized grant is a no-op.
                withTimeout(ReconnectTimeouts.SESSION_CHECK_TIMEOUT_MS) { candidate.confirmPairing() }
            }
            val session = withTimeout(ReconnectTimeouts.SESSION_CHECK_TIMEOUT_MS) {
                candidate.capabilities()
                candidate.session()
            }
            reconnectStage = 3
            reconnectStatus = text(R.string.reconnect_syncing)
            val (navigation, taskList, initialChat) = coroutineScope {
                val nav = async { candidate.initialNavigation() }
                val tasks = async { candidate.scheduledTasks() }
                val comp = async { candidate.composer() }
                Triple(nav.await(), tasks.await(), comp.await())
            }
            currentCoroutineContext().ensureActive()
            if (desktops.desktop(id) == null) throw CancellationException("desktop forgotten")
            if (id != desktops.activeId || connected) resetSession()
            // A desktop that switched its relay on (or reset it) since pairing hands over the new route.
            if (candidate.sessionRelay != null && candidate.sessionRelay != saved.relay) saved = saved.copy(relay = candidate.sessionRelay)
            // Its address changes with its network, so every session refreshes where to find it directly.
            candidate.sessionDirect?.let { saved = saved.following(it, viaRelay) }
            var updated = desktops.updating(id, saved).copy(activeId = id)
            session.desktopName?.takeIf { it.isNotBlank() }?.let { updated = updated.renaming(id, it) }
            persist(updated); origin = saved.origin; canReconnect = true
            rememberDesktopKey(id, session)
            client?.close()
            client = candidate
            connectionStalled = false
            mailboxSupported = candidate.supportsMailbox
            mailboxUnreadSupported = candidate.supportsMailboxUnread
            mailboxItemSupported = candidate.supportsMailboxItem
            artifactThumbsSupported = candidate.supportsArtifactThumbs
            candidate.sessionMailboxUnreadCount?.let { mailboxUnreadCount = it }
            mailbox = MailboxPage(); mailboxLoading = false; mailboxOffset = 0; mailboxRevision++; mailboxPayloads.clear()
            device = session
            attachmentsSupported = candidate.supportsAttachments
            pushAlertsSupported = candidate.supportsPushAlerts && pushAlerts.available
            pushCategoriesSupported = candidate.supportsAlertCategories
            showPushAlerts(id)
            if (candidate.supportsAlertCategories) pushAlerts.syncCategories(id, candidate)
            applyNavigation(navigation)
            scheduledTasks = taskList
            selected = initialChat
            speech.reset(initialChat.id.ifEmpty { null })
            speech.seedMessages(initialChat.messages)
            restoreModel(initialChat)
            connected = true
            nodeAutomatic = candidate.supportsPhoneNode
            if (nodeAutomatic && foreground) startNode()
            syncIdentity(candidate, id, session.id)
            prefetchRecentChats(candidate, id)
            if (viaRelay) startDirectUpgrade(id, saved, candidate)
        } catch (failure: Exception) { candidate.close(); throw failure }
    }

    /**
     * Keeps this phone's copy of the user's device list, and asks a computer it paired with before
     * it had a device key to add it, at most once a day and never after the user said no there.
     */
    private fun syncIdentity(client: BackendClient, desktopId: String, deviceId: String) {
        if (!client.supportsIdentity) return
        identitySyncedAt = SystemClock.elapsedRealtime()
        viewModelScope.launch {
            try {
                val status = client.identity()
                var answer = status.status
                when (status.status) {
                    "joined" -> {
                        status.roster?.let(identityStore::saveRoster)
                        identity = IdentityRoster.parse(identityStore.roster())
                        otherComputers = runCatching { client.computers() }.getOrDefault(emptyList())
                        if (client.supportsPqKey && !identityStore.pqKeyAnnounced(desktopId)) {
                            client.announcePqKey(identityStore.key())
                            identityStore.markPqKeyAnnounced(desktopId)
                        }
                    }
                    "none" -> if (identityStore.shouldAskToJoin(desktopId)) {
                        answer = client.joinIdentity(identityStore.key(), deviceId).status
                        // Renewing would drop this phone from identities that still list the old key.
                        if (answer == "revoked" && !identityStore.memberElsewhere(desktopId)) {
                            val renewed = identityStore.renewKey()
                            phoneKey = renewed.publicHex
                            answer = client.joinIdentity(renewed, deviceId).status
                        }
                        identityStore.markAskedToJoin(desktopId)
                    }
                }
                val member = if (status.status == "joined") IdentityRoster.parse(status.roster)?.userKey else null
                identityStore.setMemberIdentity(desktopId, member)
                identityMembers = identityMembers - desktopId + listOfNotNull(member?.let { desktopId to it })
                if (desktops.activeId == desktopId) identityStatus = answer
            } catch (failure: CancellationException) { throw failure }
            catch (_: Exception) {
                // The identity is optional; a computer that refuses (a phone with some chats only) is fine.
            }
        }
    }

    private fun startDirectUpgrade(id: String, saved: Connection, relayed: BackendClient) {
        val deviceId = device?.id
        connectionUpgrade.start(
            prepare = {
                val route = resolveConnectionRoute(listOf(saved.origin) + saved.origins, false) { route ->
                    val origin = (route as ConnectionRoute.Direct).origin
                    val probe = BackendClient(Backend.parse(origin, BuildConfig.DEBUG), "", probeOnly = true, deviceTrust = saved.tls)
                    try { probe.capabilities() } finally { probe.close() }
                } as ConnectionRoute.Direct
                val direct = BackendClient(Backend.parse(route.origin, BuildConfig.DEBUG), saved.hostToken, deviceTrust = saved.tls)
                try {
                    withTimeout(5000) {
                        direct.capabilities()
                        check(direct.session().id == deviceId)
                    }
                    direct
                } catch (failure: Exception) { direct.close(); throw failure }
            },
            isCurrent = {
                foreground && connected && !isDemo && desktops.activeId == id &&
                    client === relayed && connection?.hostToken == saved.hostToken
            },
            isIdle = { !busy && !streaming && !voice.active && !approvalBusy && !stopInFlight && checkingDesktop == null },
            validate = { direct ->
                withTimeout(5000) { check(direct.session().id == deviceId) }
            },
            install = { direct ->
                val latest = requireNotNull(desktops.desktop(id)).connection
                val updated = latest.copy(origin = direct.backend.origin.toString(), lastRoute = PreferredRoute.DIRECT)
                persist(desktops.updating(id, updated))
                origin = updated.origin
                retiredClients.add(relayed)
                client = direct
            },
            discard = { it.close() },
        )
    }

    fun connect() {
        if (isDemo || connected) return
        val id = desktops.activeId ?: return
        if (!canReconnect || checkingDesktop != null || (busy && !reconnecting)) return
        reconnectDebounceJob?.cancel()
        reconnectDebounceJob = null
        val epoch = ++reconnectEpoch
        val previous = reconnectJob
        previous?.cancel()
        reconnectJob = viewModelScope.launch {
            try {
                previous?.join()
                if (epoch != reconnectEpoch || isDemo || connected || !canReconnect ||
                    desktops.activeId != id || checkingDesktop != null || (busy && !reconnecting)) return@launch
                busy = true
                reconnecting = true
                error = null
                var retryAttempt = 0
                while (currentCoroutineContext().isActive && foreground && !connected && epoch == reconnectEpoch) {
                    if (desktops.desktop(id) == null || desktops.activeId != id) return@launch
                    try {
                        withTimeout(ReconnectTimeouts.ACTIVATE_TIMEOUT_MS) { activate(id) }
                        return@launch
                    } catch (failure: Exception) {
                        if (epoch != reconnectEpoch) return@launch
                        when (classifyReconnectError(failure)) {
                            ReconnectFailureDisposition.CANCELLED -> throw failure
                            ReconnectFailureDisposition.AUTH_REVOKED -> {
                                forget()
                                error = text(R.string.access_revoked)
                                return@launch
                            }
                            ReconnectFailureDisposition.AUTH_FORBIDDEN,
                            ReconnectFailureDisposition.NON_RETRYABLE -> {
                                handle(failure)
                                return@launch
                            }
                            ReconnectFailureDisposition.RETRYABLE -> {
                                if (!foreground) return@launch
                                reconnectStage = 0
                                reconnectStatus = text(R.string.connection_retrying)
                                val waitMs = reconnectBackoff.delayMillis(retryAttempt++)
                                delay(waitMs)
                            }
                        }
                    }
                }
            } finally {
                if (reconnectJob === currentCoroutineContext()[Job]) {
                    busy = false; reconnecting = false; reconnectStatus = null; reconnectStage = 0; reconnectJob = null
                }
            }
        }
    }

    private fun scheduleReconnect() {
        if (isDemo || !foreground || !canReconnect) return
        val id = desktops.activeId ?: return
        if (pairingJob?.isActive == true || checkingDesktop != null) return
        reconnectDebounceJob?.cancel()
        reconnectDebounceJob = null
        val epoch = ++reconnectEpoch
        val previous = reconnectJob
        previous?.cancel()
        reconnectDebounceJob = viewModelScope.launch {
            delay(ReconnectTimeouts.DEBOUNCE_MS)
            if (!foreground || epoch != reconnectEpoch) return@launch
            previous?.join()
            if (!foreground || epoch != reconnectEpoch || isDemo ||
                pairingJob?.isActive == true || checkingDesktop != null ||
                desktops.activeId != id || !canReconnect) return@launch
            reconnectDebounceJob = null
            if (!connected) {
                connect()
            } else {
                recoverConnectedSession(id)
            }
        }
    }

    private fun handleNetworkChange() {
        if (!foreground || isDemo || desktops.activeId == null || !canReconnect) return
        client?.dropIdleConnections()
        scheduleReconnect()
    }

    /**
     * Checks and recovers an already-open session without resetting the open chat, drafts, or queue.
     * Falls back across direct/relay routes and retries with exponential backoff while in the foreground.
     */
    private fun recoverConnectedSession(id: String) {
        if (isDemo || !foreground || !connected || desktops.activeId != id ||
            pairingJob?.isActive == true || checkingDesktop != null) return
        reconnectDebounceJob?.cancel()
        reconnectDebounceJob = null
        val epoch = ++reconnectEpoch
        val previous = reconnectJob
        previous?.cancel()
        reconnectJob = viewModelScope.launch {
            try {
                previous?.join()
                if (!foreground || !connected || isDemo || epoch != reconnectEpoch || desktops.activeId != id) return@launch
                val activeClient = client as? BackendClient ?: return@launch
                val currentGen = generation
                activeClient.dropIdleConnections()
                val initialOk = try {
                    withTimeout(ReconnectTimeouts.SESSION_CHECK_TIMEOUT_MS) { activeClient.session() }
                    if (!foreground || !connected || generation != currentGen || epoch != reconnectEpoch || desktops.activeId != id) return@launch
                    connectionStalled = false
                    refreshOnce(activeClient, currentGen, poll = false)
                    if (!foreground || !connected || generation != currentGen || epoch != reconnectEpoch) return@launch
                    selected?.takeIf { it.running }?.let { chat -> if (!streaming) observe(chat.id) }
                    resumeNode()
                    val saved = desktops.desktop(id)?.connection
                    if (activeClient.relay != null && saved != null) startDirectUpgrade(id, saved, activeClient)
                    true
                } catch (failure: Exception) {
                    if (epoch != reconnectEpoch) return@launch
                    when (classifyReconnectError(failure)) {
                        ReconnectFailureDisposition.CANCELLED -> throw failure
                        ReconnectFailureDisposition.AUTH_REVOKED -> {
                            forget()
                            error = text(R.string.access_revoked)
                            return@launch
                        }
                        ReconnectFailureDisposition.AUTH_FORBIDDEN -> {
                            handle(failure, R.string.refresh_forbidden)
                            return@launch
                        }
                        ReconnectFailureDisposition.NON_RETRYABLE -> {
                            handle(failure, R.string.refresh_error)
                            return@launch
                        }
                        ReconnectFailureDisposition.RETRYABLE -> {
                            connectionStalled = true
                            false
                        }
                    }
                }
                if (initialOk) return@launch

                val failedWasDirect = activeClient.relay == null
                var retryAttempt = 0
                while (currentCoroutineContext().isActive && foreground && connected && !isDemo &&
                    epoch == reconnectEpoch && desktops.activeId == id) {
                    val saved = desktops.desktop(id)?.connection ?: return@launch
                    val preferred = if (retryAttempt == 0 && failedWasDirect && saved.relay != null) {
                        PreferredRoute.RELAY
                    } else {
                        saved.lastRoute
                    }
                    try {
                        rebindConnectedClient(id, preferred)
                        return@launch
                    } catch (failure: Exception) {
                        if (epoch != reconnectEpoch) return@launch
                        when (classifyReconnectError(failure)) {
                            ReconnectFailureDisposition.CANCELLED -> throw failure
                            ReconnectFailureDisposition.AUTH_REVOKED -> {
                                forget()
                                error = text(R.string.access_revoked)
                                return@launch
                            }
                            ReconnectFailureDisposition.AUTH_FORBIDDEN -> {
                                handle(failure, R.string.refresh_forbidden)
                                return@launch
                            }
                            ReconnectFailureDisposition.NON_RETRYABLE -> {
                                handle(failure, R.string.refresh_error)
                                return@launch
                            }
                            ReconnectFailureDisposition.RETRYABLE -> {
                                if (!foreground) return@launch
                                connectionStalled = true
                                val waitMs = reconnectBackoff.delayMillis(retryAttempt++)
                                delay(waitMs)
                            }
                        }
                    }
                }
            } finally {
                if (reconnectJob === currentCoroutineContext()[Job]) reconnectJob = null
            }
        }
    }

    private suspend fun rebindConnectedClient(id: String, preferredRoute: PreferredRoute?) {
        var saved = desktops.desktop(id)?.connection ?: throw CancellationException("desktop missing")
        var viaRelay = false
        val relay = saved.relay
        val route = resolveConnectionRoute(
            listOf(saved.origin) + saved.origins,
            relay != null,
            preferred = preferredRoute,
            probeTimeoutMs = ReconnectTimeouts.PROBE_TIMEOUT_MS,
        ) { route ->
            val probe = when (route) {
                is ConnectionRoute.Direct -> BackendClient(Backend.parse(route.origin, BuildConfig.DEBUG), "", probeOnly = true, deviceTrust = saved.tls)
                ConnectionRoute.Relay -> relayClient(requireNotNull(relay), "", probeOnly = true)
            }
            try { probe.capabilities() } finally { probe.close() }
        }
        when (route) {
            is ConnectionRoute.Direct -> saved = saved.copy(origin = route.origin, lastRoute = PreferredRoute.DIRECT)
            ConnectionRoute.Relay -> {
                viaRelay = true
                saved = saved.copy(lastRoute = PreferredRoute.RELAY)
            }
        }
        val candidate = saved.relay?.takeIf { viaRelay }?.let { relayClient(it, saved.hostToken) }
            ?: BackendClient(Backend.parse(saved.origin, BuildConfig.DEBUG), saved.hostToken, deviceTrust = saved.tls)
        var installed = false
        try {
            val session = withTimeout(ReconnectTimeouts.SESSION_CHECK_TIMEOUT_MS) {
                candidate.capabilities()
                candidate.session()
            }
            val expectedDeviceId = device?.id
            if (expectedDeviceId != null && session.id != expectedDeviceId) {
                throw IllegalStateException("Unexpected desktop device")
            }
            // Do not swap the transport underneath an active send/approval/voice call.
            while (busy || voice.active || approvalBusy || stopInFlight || checkingDesktop != null) {
                delay(150)
                currentCoroutineContext().ensureActive()
            }
            currentCoroutineContext().ensureActive()
            if (!foreground || !connected || isDemo || desktops.activeId != id || desktops.desktop(id) == null) {
                throw CancellationException("session changed")
            }
            if (candidate.sessionRelay != null && candidate.sessionRelay != saved.relay) saved = saved.copy(relay = candidate.sessionRelay)
            candidate.sessionDirect?.let { saved = saved.following(it, viaRelay) }
            persist(desktops.updating(id, saved))
            origin = saved.origin
            if (streaming) {
                client?.cancelLive()
                streamJob?.cancel()
                streaming = false
                liveParts = emptyList()
            }
            client?.let(retiredClients::add)
            client = candidate
            installed = true
            connectionStalled = false
            pushAlertsSupported = candidate.supportsPushAlerts && pushAlerts.available
            pushCategoriesSupported = candidate.supportsAlertCategories
            val currentGen = generation
            refreshOnce(candidate, currentGen, poll = false)
            if (!foreground || !connected || generation != currentGen) return
            selected?.takeIf { it.running }?.let { chat -> if (!streaming) observe(chat.id) }
            resumeNode()
            if (viaRelay) startDirectUpgrade(id, saved, candidate)
        } catch (failure: Exception) {
            if (!installed) candidate.close()
            throw failure
        }
    }

    fun cancelReconnect() {
        reconnectEpoch++
        reconnectDebounceJob?.cancel()
        reconnectDebounceJob = null
        reconnectJob?.cancel()
    }

    private fun handle(failure: Exception, fallback: Int = R.string.request_error) {
        if (BuildConfig.DEBUG) {
            // Class names and the failing frame only: messages can carry hosts or tokens.
            val frame = failure.stackTrace.firstOrNull { it.className.startsWith("com.suzent") }
            val status = (failure as? BackendClient.HttpFailure)?.code
            android.util.Log.d("SuzentNetwork", "Request failure: ${failure.javaClass.simpleName}${status?.let { " $it" } ?: ""} / ${failure.cause?.javaClass?.simpleName ?: "-"} at ${frame?.let { "${it.fileName}:${it.lineNumber}" } ?: "?"}")
        }
        if (failure is BackendClient.HttpFailure && failure.code == 401) {
            forget()
            error = text(R.string.access_revoked)
        } else if (failure is PairingFailure) {
            error = text(when (failure.reason) {
                PairingFailure.Reason.INVALID -> R.string.pairing_invalid
                PairingFailure.Reason.INCOMPATIBLE -> R.string.pairing_incompatible
                PairingFailure.Reason.EXPIRED -> R.string.pairing_expired
                PairingFailure.Reason.DENIED -> R.string.pairing_denied
                PairingFailure.Reason.SECURE_CONNECTION -> R.string.pairing_secure_connection
                PairingFailure.Reason.UNREACHABLE -> R.string.pairing_unreachable
            })
        } else { error = text(fallback) }
    }

    suspend fun watchNavigation() {
        while (currentCoroutineContext().isActive && connected) {
            if (foreground && !busy && reconnectJob?.isActive != true) refreshNow(poll = true)
            delay(10000)
        }
    }

    fun refresh(): Job = viewModelScope.launch { refreshNow(quiet = false) }

    fun refreshMailbox(): Job = viewModelScope.launch { refreshMailboxNow() }

    private suspend fun resolveMailboxChats(page: MailboxPage, api: MobileClient): Map<String, Chat> {
        page.chats?.let { return it.associateBy { chat -> chat.id } }
        return api.chatStatuses(page.items.mapNotNull { it.chatId }.distinct()).associateBy { it.id }
    }

    private suspend fun refreshMailboxNow() {
        val api = client ?: return
        if (!mailboxSupported || mailboxBusy || mailboxLoading) return
        val current = generation
        val revision = ++mailboxRevision
        mailboxLoading = true
        try {
            val category = mailboxCategory
            val page = api.mailboxPage(category, 0)
            val targets = resolveMailboxChats(page, api)
            if (current != generation || revision != mailboxRevision) return
            val merged = if (mailboxOffset > 0 && mailbox.items.isNotEmpty() && category == mailboxCategory) {
                mergeMailboxRefresh(mailbox, page).also { result ->
                    mailboxOffset = if (result.items.size > page.items.size) result.items.size else 0
                }
            } else {
                mailboxOffset = 0
                page
            }
            mailbox = merged; mailboxUnreadCount = merged.unread; mailboxChats = mailboxChats + targets; mailboxError = null
        } catch (failure: CancellationException) { throw failure }
        catch (failure: Exception) {
            if (current != generation || revision != mailboxRevision) return
            mailboxError = text(R.string.mailbox_sync_error)
            if (failure is BackendClient.HttpFailure && failure.code == 401) handle(failure)
        } finally { if (revision == mailboxRevision) mailboxLoading = false }
    }

    fun loadMoreMailbox() {
        val api = client ?: return
        if (!mailboxSupported || mailboxBusy || mailboxLoading || !mailbox.hasMore) return
        val current = generation
        val revision = ++mailboxRevision
        mailboxLoading = true
        val nextOffset = mailbox.items.size
        viewModelScope.launch {
            try {
                val category = mailboxCategory
                val page = api.mailboxPage(category, nextOffset)
                val targets = page.chats?.associateBy { it.id } ?: run {
                    val missing = page.items.mapNotNull { it.chatId }.distinct().filter { it !in mailboxChats }
                    api.chatStatuses(missing).associateBy { it.id }
                }
                if (current != generation || revision != mailboxRevision) return@launch
                mailbox = mergeMailboxPage(mailbox, page)
                mailboxUnreadCount = mailbox.unread
                mailboxOffset = mailbox.items.size
                mailboxChats = mailboxChats + targets
                mailboxError = null
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) {
                if (current != generation || revision != mailboxRevision) return@launch
                mailboxError = text(R.string.mailbox_sync_error)
                if (failure is BackendClient.HttpFailure && failure.code == 401) handle(failure)
            } finally { if (revision == mailboxRevision) mailboxLoading = false }
        }
    }

    suspend fun loadMailboxPayload(item: MailboxItem): String? {
        if (!item.needsPayloadFetch) return item.payload
        mailboxPayloads[item.id]?.let { return it }
        val api = client ?: return item.payload
        if (!mailboxItemSupported) return item.payload
        return try {
            val full = api.mailboxItemPayload(item.id)
            mailboxPayloads[item.id] = full
            full
        } catch (failure: CancellationException) { throw failure }
        catch (_: Exception) { null }
    }

    fun changeMailbox(category: String = mailboxCategory, offset: Int = 0) {
        mailboxRevision++; mailboxLoading = false
        mailboxCategory = category; mailboxOffset = offset.coerceAtLeast(0)
        mailbox = MailboxPage()
        refreshMailbox()
    }

    fun unreadMailbox(ids: List<Int>) {
        val api = client ?: return
        if (!mailboxSupported || !mailboxUnreadSupported || mailboxBusy || ids.isEmpty()) return
        val current = generation
        mailboxRevision++; mailboxLoading = false; mailboxBusy = true
        val mutation = ++mailboxMutation
        val previous = mailbox
        val previousUnread = mailboxUnreadCount
        val targetSet = ids.toSet()
        val newlyUnread = mailbox.items.count { it.id in targetSet && it.status == "notified" && it.readAt != null }
        val optimisticItems = mailbox.items.map { item ->
            if (item.id in targetSet && item.status == "notified") item.copy(readAt = null) else item
        }
        val optimisticUnread = mailboxUnreadCount + newlyUnread
        mailbox = mailbox.copy(items = optimisticItems, unread = optimisticUnread)
        mailboxUnreadCount = optimisticUnread
        viewModelScope.launch {
            try {
                var serverUnread: Int? = null
                for (batch in ids.chunked(100)) {
                    if (current != generation || mailboxMutation != mutation) return@launch
                    api.unreadMailbox(batch)?.let { serverUnread = it }
                }
                if (current != generation || mailboxMutation != mutation) return@launch
                serverUnread?.let {
                    mailbox = mailbox.copy(unread = it)
                    mailboxUnreadCount = it
                }
                mailboxError = null
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) {
                if (current == generation && mailboxMutation == mutation) {
                    mailbox = previous
                    mailboxUnreadCount = previousUnread
                    mailboxError = text(R.string.mailbox_unread_error)
                    if (failure is BackendClient.HttpFailure && failure.code == 401) handle(failure)
                }
            } finally { if (mailboxMutation == mutation) mailboxBusy = false }
        }
    }

    /** Hides a thread on this phone only and marks it read; the desktop keeps it. Undo stays offered for four seconds. */
    fun archiveMailbox(thread: MailboxThread, undoMillis: Long = 4000) {
        val undo = MailboxUndo(thread.latest.id, thread.unreadIds)
        mailboxArchived = mailboxArchived + undo.latest
        saveMailboxArchive()
        mailboxUndo = undo
        viewModelScope.launch {
            delay(undoMillis)
            if (mailboxUndo?.token == undo.token) mailboxUndo = null
        }
        if (undo.unread.isNotEmpty()) {
            val current = generation
            viewModelScope.launch {
                if (awaitMailboxIdle(current) && undo.latest in mailboxArchived) readMailbox(undo.unread)
            }
        }
    }

    fun undoMailboxArchive() {
        val undo = mailboxUndo ?: return
        mailboxUndo = null
        mailboxArchived = mailboxArchived - undo.latest
        saveMailboxArchive()
        if (undo.unread.isNotEmpty() && mailboxUnreadSupported) {
            val current = generation
            viewModelScope.launch { if (awaitMailboxIdle(current)) unreadMailbox(undo.unread) }
        }
    }

    /** Archive and undo queue behind a running read or unread, which would otherwise drop them at its busy guard. */
    private suspend fun awaitMailboxIdle(current: Int): Boolean {
        while (mailboxBusy && current == generation) delay(50)
        return current == generation
    }

    private fun loadMailboxArchive() {
        mailboxArchived = mailboxArchivePreferences.getStringSet(origin, null).orEmpty().mapNotNull(String::toIntOrNull).toSet()
    }

    private fun saveMailboxArchive() {
        mailboxArchivePreferences.edit().putStringSet(origin, mailboxArchived.sorted().takeLast(500).map(Int::toString).toSet()).apply()
    }

    fun readMailbox(ids: List<Int>? = null) {
        val api = client ?: return
        if (!mailboxSupported || mailboxBusy) return
        val current = generation
        mailboxRevision++; mailboxLoading = false; mailboxBusy = true
        val mutation = ++mailboxMutation
        val previous = mailbox
        val previousUnread = mailboxUnreadCount
        val stamp = java.time.Instant.now().toString()
        val optimisticItems: List<MailboxItem>
        val optimisticUnread: Int
        if (ids != null) {
            val targetSet = ids.toSet()
            val markedCount = mailbox.items.count { it.id in targetSet && it.unread }
            optimisticItems = mailbox.items.map { item ->
                if (item.id in targetSet && item.unread) item.copy(readAt = stamp) else item
            }
            optimisticUnread = (mailboxUnreadCount - markedCount).coerceAtLeast(0)
        } else {
            optimisticItems = mailbox.items.map { item -> if (item.unread) item.copy(readAt = stamp) else item }
            optimisticUnread = 0
        }
        mailbox = mailbox.copy(items = optimisticItems, unread = optimisticUnread)
        mailboxUnreadCount = optimisticUnread
        viewModelScope.launch {
            try {
                var serverUnread: Int? = null
                if (ids == null) serverUnread = api.readMailbox(null, true)
                else for (batch in ids.chunked(100)) {
                    if (current != generation || mailboxMutation != mutation) return@launch
                    api.readMailbox(batch, false)?.let { serverUnread = it }
                }
                if (current != generation || mailboxMutation != mutation) return@launch
                serverUnread?.let {
                    mailbox = mailbox.copy(unread = it)
                    mailboxUnreadCount = it
                }
                mailboxError = null
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) {
                if (current == generation && mailboxMutation == mutation) {
                    mailbox = previous
                    mailboxUnreadCount = previousUnread
                    mailboxError = text(R.string.mailbox_read_error)
                    if (failure is BackendClient.HttpFailure && failure.code == 401) handle(failure)
                }
            } finally { if (mailboxMutation == mutation) mailboxBusy = false }
        }
    }

    /**
     * Syncs the open session; retryable network/5xx errors mark the connection stalled and hand off
     * to foreground recovery with exponential backoff, while 401/403 and other 4xx stop immediately.
     */
    private suspend fun refreshNow(poll: Boolean = false, quiet: Boolean = poll) {
        val api = client ?: return
        val current = generation
        try {
            refreshOnce(api, current, poll)
            if (current == generation && client === api) connectionStalled = false
        } catch (failure: Exception) {
            if (BuildConfig.DEBUG && failure !is CancellationException) {
                val status = failure.message?.takeIf { it.matches(Regex("HTTP [0-9]{3}")) }
                android.util.Log.d("SuzentNetwork", "Refresh failure: ${failure.javaClass.simpleName} / ${status ?: failure.cause?.javaClass?.simpleName ?: "transport"}")
            }
            when (classifyReconnectError(failure)) {
                ReconnectFailureDisposition.CANCELLED -> throw failure
                ReconnectFailureDisposition.AUTH_REVOKED -> {
                    if (current == generation && client === api) {
                        forget()
                        error = text(R.string.access_revoked)
                    }
                }
                ReconnectFailureDisposition.AUTH_FORBIDDEN -> {
                    if (current == generation && client === api) handle(failure, R.string.refresh_forbidden)
                }
                ReconnectFailureDisposition.NON_RETRYABLE -> {
                    if (current == generation && client === api) handle(failure, R.string.refresh_error)
                }
                ReconnectFailureDisposition.RETRYABLE -> {
                    if (current != generation || client !== api) return
                    connectionStalled = true
                    if (!quiet) error = text(R.string.refresh_unreachable)
                    if (foreground && !isDemo && reconnectJob?.isActive != true) {
                        desktops.activeId?.let(::recoverConnectedSession)
                    }
                }
            }
        }
    }

    private suspend fun refreshOnce(api: MobileClient, current: Int, poll: Boolean) {
        val session = api.session()
        val scopeChanged = device?.permissions?.allChats != session.permissions.allChats || device?.permissions?.chatIds != session.permissions.chatIds
        if (current != generation) return
        nodeAutomatic = (api as? BackendClient)?.supportsPhoneNode == true
        resumeNode()
        if (scopeChanged) { mailbox = MailboxPage(); mailboxLoading = false; mailboxOffset = 0; mailboxRevision++; mailboxPayloads.clear() }
        mailboxSupported = api.supportsMailbox
        mailboxUnreadSupported = api.supportsMailboxUnread
        mailboxItemSupported = api.supportsMailboxItem
        artifactThumbsSupported = api.supportsArtifactThumbs
        if (!mailboxSupported) { mailbox = MailboxPage(); mailboxUnreadCount = 0 }
        else api.sessionMailboxUnreadCount?.let { mailboxUnreadCount = it }
        val shouldSyncMailbox = mailboxSupported && (mailboxVisible || api.sessionMailboxUnreadCount == null)
        val taskList = coroutineScope {
            val mailboxJob = if (shouldSyncMailbox) launch { refreshMailboxNow() } else null
            val navJob = launch { refreshNavigation(api, poll && !scopeChanged) }
            val tasksDeferred = async { api.scheduledTasks() }
            // The board only reorders chats the list already has, so a failed fetch keeps the last one.
            val boardDeferred = async {
                if (!api.supportsChatStates) RegentBoard()
                else try { api.regentBoard() } catch (failure: CancellationException) { throw failure } catch (_: Exception) { null }
            }
            mailboxJob?.join()
            navJob.join()
            // A narrowed scope must not keep showing withdrawn chats from the last board.
            val rows = boardDeferred.await() ?: if (scopeChanged) RegentBoard() else null
            if (rows != null && current == generation) regentBoard = rows
            tasksDeferred.await()
        }
        if (current != generation) return
        device = session
        desktops.activeId?.let { id ->
            rememberDesktopKey(id, session)
            // Picks up the computer's answer to a join request, and later name, device and permission changes.
            val identityDue = !poll || identityStatus == "pending" || SystemClock.elapsedRealtime() - identitySyncedAt >= 60_000
            (api as? BackendClient)?.takeIf { identityDue }?.let { syncIdentity(it, id, session.id) }
        }
        attachmentsSupported = api.supportsAttachments
        scheduledTasks = taskList
        val id = selected?.id
        if (!id.isNullOrEmpty() && !streaming) {
            val shown = selected
            // While a conversation stays idle or stays running, its history only changes through the
            // live stream, so a poll checks its status and re-downloads it at most once a minute.
            // Unread activity means a turn finished between polls: fetch it before clearing the count.
            val unseen = chats.any { it.id == id && it.unread > 0 }
            if (poll && shown != null && !shown.isRegent && !unseen && fetchedWithin(id, 60_000)) {
                val status = api.chatStatuses(listOf(id)).firstOrNull()
                if (status != null && status.running == shown.running) {
                    if (current == generation && selected?.id == id && !streaming) {
                        seedSpeechOnNextRefresh = false
                        selected = shown.copy(title = status.title.ifEmpty { shown.title }, pinned = status.pinned)
                        if (chatVisible && foreground) clearUnread(api, id)
                        if (status.running) observe(id)
                    }
                    return
                }
            }
            when (val fetched = fetchChat(api, id, includeModels = !poll && shown?.models.isNullOrEmpty())) {
                ChatFetch.NotModified -> {
                    if (current == generation && selected?.id == id && !streaming) {
                        seedSpeechOnNextRefresh = false
                        if (chatVisible && foreground) clearUnread(api, id)
                        if (shown?.running == true) observe(id)
                    }
                }
                is ChatFetch.Updated -> {
                    val chat = applyFetchedChat(shown, fetched)
                    if (current == generation && selected?.id == id && !streaming) {
                        selected = chat
                        handleSpeechTranscript(id, chat, allowAutoplay = poll)
                        if (chatVisible && foreground) clearUnread(api, id)
                        if (chat.isRegent && regentVisible && (chat.regent?.unread ?: 0) > 0) api.markRead(id)
                        if (current == generation && selected?.id == id && chat.running && !streaming) observe(id)
                    }
                }
            }
        } else if (id.isNullOrEmpty()) {
            seedSpeechOnNextRefresh = false
        }
    }

    /** Desktop counts each finished turn as unread until someone views the conversation. */
    private suspend fun clearUnread(api: MobileClient, id: String) {
        if (chats.none { it.id == id && it.unread > 0 && !it.isRegent }) return
        try { api.markRead(id) }
        catch (failure: CancellationException) { throw failure }
        catch (_: Exception) { return }
        chats = chats.map { if (it.id == id) it.copy(unread = 0) else it }
    }

    fun manageChat(chat: Chat, action: String, value: String? = null) {
        val api = client ?: return
        if (busy || device?.permissions?.manageChats != true) return
        busy = true
        val current = generation
        viewModelScope.launch {
            try {
                api.manageChat(chat.id, action, value)
                if (generation != current) return@launch
                if (action == "delete") {
                    drafts.remove(chat.id)
                    cacheDesktopId?.let { chatCache.remove(it, chat.id) }
                    suspendedChats.remove(cacheDesktopId to chat.id)
                    synchronized(preparedCache) { preparedCache.remove(chat.id) }
                    queues.of(chat.id).flatMap { it.attachments }.forEach { it.file.delete() }
                    queues = queues.clear(chat.id)
                    chats = chats.filterNot { it.id == chat.id }
                    if (selected?.id == chat.id) {
                        streamJob?.cancel(); api.cancelLive()
                        speech.reset(null)
                        selected = null; streaming = false
                        activityBuffer = null
                        liveCitationSources = emptyList()
                        liveParts = emptyList(); pendingApprovals = emptyList(); draft = ""; discardAttachments()
                    }
                }
                refreshNavigation(api, false)
                if (generation != current) return@launch
                val listing = chats
                if (action == "pin" && listing.any { it.id == chat.id && it.pinned }) pinnedVersion++
                listing.firstOrNull { it.id == selected?.id }?.let { updated ->
                    selected = selected?.copy(title = updated.title, projectId = updated.projectId, projectName = updated.projectName, pinned = updated.pinned)
                }
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) { if (generation == current) handle(failure) }
            finally { busy = false }
        }
    }

    /** Resolves a board chat for the user, or reopens it. The row moves at once and goes back if the desktop refuses. */
    fun resolveBoardChat(chatId: String, resolved: Boolean) {
        val api = client ?: return
        if (device?.permissions?.manageChats != true) return
        val previous = board
        val row = previous.firstOrNull { it.chatId == chatId } ?: return
        val updated = previous.map {
            if (it.chatId != chatId) it
            else it.copy(state = if (resolved) ChatBoardRow.State.RESOLVED else ChatBoardRow.State.IDLE, waitingKind = null, waitingReason = null, todo = null)
        }
        regentBoard = regentBoard.copy(chats = updated)
        val current = generation
        viewModelScope.launch {
            try {
                api.manageChat(row.chatId, if (resolved) "resolve" else "reopen")
                val rows = api.regentBoard()
                if (generation == current) regentBoard = rows
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) { if (generation == current) { regentBoard = regentBoard.copy(chats = previous); handle(failure) } }
        }
    }

    private data class SuspendedChat(
        val chat: Chat, val parts: List<MessagePart>, val sources: List<CitationSource>,
        val activity: LiveActivityBuffer?, val approvals: List<ApprovalRequest>,
    )
    private val suspendedChats = linkedMapOf<Pair<String?, String>, SuspendedChat>()
    private var activityBuffer: LiveActivityBuffer? = null

    private fun suspendChat() {
        val chat = selected ?: return
        val key = cacheDesktopId to chat.id
        suspendedChats.remove(key)
        if (chat.id.isNotEmpty() && (liveParts.isNotEmpty() || pendingApprovals.isNotEmpty())) {
            suspendedChats[key] = SuspendedChat(chat, liveParts, liveCitationSources, activityBuffer, pendingApprovals)
            if (suspendedChats.size > 4) suspendedChats.remove(suspendedChats.keys.first())
        }
        activityBuffer = null
        liveCitationSources = emptyList()
        approvalBusy = false
        approvalChoices = emptyMap()
        checkingApprovals = false
    }

    private fun reconcileActivity(chat: Chat) {
        if (chat.running) observe(chat.id)
        else if (!streaming) {
            liveParts = emptyList()
            liveCitationSources = emptyList()
            activityBuffer = null
        }
    }

    fun open(chat: Chat) {
        if (busy) return
        openChatJob?.cancel()
        olderMessagesJob?.cancel()
        loadingOlderMessages = false
        voice.stop()
        speech.reset(chat.id)
        seedSpeechOnNextRefresh = false
        selected?.id?.let { drafts[it] = draft }
        suspendChat()
        val resume = suspendedChats.remove(cacheDesktopId to chat.id)
        generation++
        client?.cancelLive()
        streamJob?.cancel()
        streaming = false
        pendingApprovals = resume?.approvals.orEmpty()
        checkingApprovals = pendingApprovals.isNotEmpty()
        decidedApprovalIds = emptySet()
        approvalEpoch++
        if (chat.id != selected?.id) discardAttachments()
        val desktopId = cacheDesktopId
        val memCached = desktopId?.let { chatCache.getMemory(it, chat.id) }
        val instant = when {
            memCached != null -> memCached.chat.copy(
                title = chat.title.ifEmpty { memCached.chat.title },
                pinned = chat.pinned,
                running = chat.running || memCached.chat.running,
            )
            resume != null -> resume.chat
            selected?.id == chat.id && selected?.messages?.isNotEmpty() == true -> selected
            else -> null
        }
        selected = instant ?: chat
        instant?.let { speech.seedMessages(it.messages) }
        var hadCachedContent = instant != null
        openingChatId = if (hadCachedContent) null else chat.id
        if (hadCachedContent) openedVersion++
        val openingGeneration = generation
        selectedModel = modelPreferences.getString("chatModel.$origin.${chat.id}", null)
        draft = drafts[chat.id].orEmpty()
        liveParts = resume?.parts.orEmpty()
        liveCitationSources = resume?.sources.orEmpty()
        activityBuffer = resume?.activity
        openChatJob = viewModelScope.launch {
            try {
                val api = client ?: return@launch
                val current = openingGeneration
                var cachedEtag = if (memCached != null) memCached.etag else null
                if (!hadCachedContent && desktopId != null) {
                    val diskCached = withContext(Dispatchers.IO) { chatCache.getDisk(desktopId, chat.id) }
                    if (current == generation && selected?.id == chat.id && diskCached != null) {
                        cachedEtag = diskCached.etag
                        selected = diskCached.chat.copy(
                            title = chat.title.ifEmpty { diskCached.chat.title },
                            pinned = chat.pinned,
                            running = chat.running || diskCached.chat.running,
                        )
                        speech.seedMessages(diskCached.chat.messages)
                        hadCachedContent = true
                        openingChatId = null
                        openedVersion++
                    }
                }
                when (val fetched = fetchChat(api, chat.id, includeModels = selectedModel != null, ifNoneMatch = cachedEtag)) {
                    ChatFetch.NotModified -> {
                        if (current == generation && selected?.id == chat.id) {
                            openingChatId = null
                            val shown = selected ?: return@launch
                            reconcileActivity(shown)
                            if (shown.isRegent) api.markRead(shown.id) else clearUnread(api, shown.id)
                            if (current != generation || selected?.id != shown.id) return@launch
                            chats = chats.map { if (it.id == shown.id) shown.copy(messages = emptyList(), unread = 0) else it }
                        }
                    }
                    is ChatFetch.Updated -> {
                        if (current == generation && selected?.id == chat.id) {
                            val saved = applyFetchedChat(selected, fetched)
                            selected = saved
                            speech.seedMessages(saved.messages)
                            restoreModel(saved)
                            openingChatId = null
                            if (!hadCachedContent) openedVersion++
                            reconcileActivity(saved)
                            if (saved.isRegent) api.markRead(saved.id) else clearUnread(api, saved.id)
                            if (current != generation || selected?.id != saved.id) return@launch
                            chats = chats.map { if (it.id == saved.id) saved.copy(messages = emptyList(), unread = 0) else it }
                        }
                    }
                }
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) { if (openingGeneration == generation) handle(failure) }
            finally { if (openingGeneration == generation) openingChatId = null }
        }
    }

    fun loadOlderMessages() {
        val api = client ?: return
        val currentChat = selected ?: return
        if (currentChat.id.isEmpty() || !currentChat.hasOlderMessages || loadingOlderMessages || busy) return
        val currentGeneration = generation
        val requestedChatId = currentChat.id
        val requestedBefore = currentChat.messageOffset
        loadingOlderMessages = true
        olderMessagesJob = viewModelScope.launch {
            try {
                val result = api.fetchChat(
                    requestedChatId,
                    includeModels = false,
                    limit = OLDER_MESSAGE_LIMIT,
                    before = requestedBefore,
                )
                if (result is ChatFetch.Updated && currentGeneration == generation) {
                    val latest = selected
                    if (latest != null && latest.id == requestedChatId && latest.messageOffset == requestedBefore) {
                        val merged = prependOlderMessages(latest, result.chat)
                        speech.seedMessages(result.chat.messages)
                        selected = merged
                        cacheDesktopId?.let { desktopId ->
                            val existingEtag = chatCache.getMemory(desktopId, requestedChatId)?.etag
                            chatCache.putMemory(desktopId, requestedChatId, merged, existingEtag)
                        }
                    }
                }
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) { if (currentGeneration == generation) handle(failure) }
            finally { if (currentGeneration == generation) loadingOlderMessages = false }
        }
    }

    fun messageAction(message: DisplayMessage, action: String, text: String? = null) {
        val api = client ?: return
        val id = selected?.id?.takeIf { it.isNotEmpty() } ?: return
        if (busy || streaming) return
        busy = true
        viewModelScope.launch {
            try {
                val target = api.messageAction(id, message.messageIndex, action, text, selectedModel)
                cacheDesktopId?.let { chatCache.remove(it, target) }
                val fetched = api.fetchChat(target, includeModels = false, limit = INITIAL_MESSAGE_LIMIT)
                val chat = (fetched as? ChatFetch.Updated)?.let { applyFetchedChat(null, it) } ?: api.chat(target, includeModels = false)
                busy = false
                open(chat)
                refreshNow()
            } catch (failure: Exception) { handle(failure) }
            finally { busy = false }
        }
    }

    fun loadModelCatalog(refresh: Boolean = false, toggling: String? = null): Job = viewModelScope.launch {
        val api = client ?: return@launch
        if (isDemo || (modelCatalogBusy && modelCatalogGeneration == generation)) return@launch
        val current = generation
        if (modelCatalogGeneration != current) modelCatalog = null
        modelCatalogBusy = true
        modelCatalogGeneration = current
        modelCatalogError = null
        try {
            val catalog = if (toggling != null) api.starModel(toggling, toggling !in (modelCatalog?.starredModels ?: emptySet()))
                else api.modelCatalog(refresh)
            if (current != generation) return@launch
            modelCatalog = catalog
            if (selectedModel != null && selectedModel !in catalog.models) selectModel(null)
            selected?.takeIf { it.model != null }?.let { selected = it.copy(models = catalog.models) }
        } catch (failure: CancellationException) { throw failure }
        catch (failure: Exception) {
            if (current != generation) return@launch
            if (failure is BackendClient.HttpFailure && failure.code in listOf(404, 405)) modelCatalog = null
            else {
                modelCatalogError = text(R.string.model_catalog_error)
                if (failure is BackendClient.HttpFailure && failure.code == 401) handle(failure)
            }
        } finally { if (current == generation) modelCatalogBusy = false }
    }

    fun selectModel(model: String?) {
        selectedModel = model
        modelPreferences.edit().putString("lastModel.$origin", model).apply()
        selected?.id?.takeIf { it.isNotEmpty() }?.let { id ->
            modelPreferences.edit().putString("chatModel.$origin.$id", model).apply()
        }
    }

    private fun restoreModel(chat: Chat) {
        val key = if (chat.id.isEmpty()) "lastModel.$origin" else "chatModel.$origin.${chat.id}"
        val remembered = modelPreferences.getString(key, null)
        selectedModel = remembered?.takeIf { it in chat.models }
        // Once the backend acknowledges a pending choice, let future desktop changes win.
        if (chat.id.isNotEmpty() && (remembered == chat.model || selectedModel == null)) {
            modelPreferences.edit().remove(key).apply()
            selectedModel = null
        }
    }

    fun create(projectId: String? = null) {
        val api = client ?: return
        if (busy || device?.permissions?.createChats != true) return
        voice.stop()
        val current = generation
        busy = true
        viewModelScope.launch {
            try {
                selected?.id?.let { drafts[it] = draft }
                val composer = api.composer()
                if (current != generation) return@launch
                suspendChat()
                generation++
                api.cancelLive()
                streamJob?.cancel()
                streamJob = null
                streaming = false
                pendingApprovals = emptyList(); approvalChoices = emptyMap()
                decidedApprovalIds = emptySet(); approvalEpoch++
                liveParts = emptyList()
                speech.reset(null)
                selected = if (projectId == null) composer else composer.copy(projectId = projectId, projectName = projects.firstOrNull { it.id == projectId }?.name)
                restoreModel(composer)
                draft = ""
                discardAttachments()
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) { handle(failure) }
            finally { busy = false }
        }
    }

    fun attach(uris: List<Uri>) {
        val room = MAX_ATTACHMENTS - attachments.size
        if (uris.isEmpty() || busy) return
        if (room <= 0) { error = text(R.string.attachment_limit, MAX_ATTACHMENTS); return }
        if (uris.size > room) error = text(R.string.attachment_limit, MAX_ATTACHMENTS)
        val context = getApplication<Application>()
        viewModelScope.launch {
            try {
                val copied = withContext(Dispatchers.IO) { uris.take(room).map { AttachmentFiles.copy(context, it) } }
                attachments = (attachments + copied).take(MAX_ATTACHMENTS)
            } catch (failure: CancellationException) { throw failure }
            catch (_: Exception) { error = text(R.string.attachment_read_error) }
        }
    }

    fun attachCaptured(attachment: PendingAttachment) {
        if (attachments.size >= MAX_ATTACHMENTS) { attachment.file.delete(); error = text(R.string.attachment_limit, MAX_ATTACHMENTS); return }
        attachments = attachments + attachment
    }

    fun removeAttachment(attachment: PendingAttachment) {
        attachments = attachments - attachment
        attachment.file.delete()
    }

    private fun discardAttachments() {
        attachments.forEach { it.file.delete() }
        attachments = emptyList()
    }

    private fun discardQueues() {
        queues.attachments.forEach { it.file.delete() }
        queues = MessageQueues()
    }

    fun send() = submit(draft.trim(), attachments, fromDraft = true)

    fun startStep(step: RegentStep, message: String, onSuccess: () -> Unit) {
        if (!canStartStep || selected?.isRegent != true || regentRunning || !validSuggestionText(message)) return
        submit(message, emptyList(), fromDraft = false, step = step.takeIf { it.message == message }) {
            if (it) onSuccess()
        }
    }

    fun sendPrompt(text: String) {
        val trimmed = text.trim()
        if (trimmed.isNotEmpty()) submit(trimmed, emptyList(), fromDraft = false)
    }

    var queues by mutableStateOf(MessageQueues())
        private set
    val queued: List<QueuedMessage> get() = queues.of(selected?.id)
    /** Whether typed text can redirect the running turn here, rather than only wait in the queue. */
    val redirectSupported: Boolean get() = client?.supportsSteer == true && device?.permissions?.stop == true

    /** Holds the composer's message until this conversation's running turn ends. */
    fun queue() {
        val id = selected?.id?.takeIf { it.isNotEmpty() } ?: return
        val text = draft.trim()
        if (busy || (text.isEmpty() && attachments.isEmpty()) || device?.permissions?.send != true) return
        queues = queues.add(id, QueuedMessage(text, attachments))
        attachments = emptyList()
        draft = ""; drafts.remove(id)
    }

    fun removeQueued(item: QueuedMessage) {
        val id = selected?.id ?: return
        item.attachments.forEach { it.file.delete() }
        queues = queues.remove(id, item.id)
    }

    fun clearQueued() {
        val id = selected?.id ?: return
        queued.flatMap { it.attachments }.forEach { it.file.delete() }
        queues = queues.clear(id)
    }

    /** Redirects the running turn with the composer's text, like Enter mid-turn on desktop; attachments stay put. */
    fun redirect() = steer(draft.trim(), fromDraft = true)

    /** Pulls one message out of line and redirects with it now; its attachments go back to the composer. */
    fun redirectQueued(item: QueuedMessage) {
        val id = selected?.id ?: return
        if (busy || item.text.isEmpty() || item !in queued) return
        // Its attachments must fit beside the composer's, or one set would be dropped.
        if (item.attachments.size + attachments.size > MAX_ATTACHMENTS) { error = text(R.string.attachment_limit, MAX_ATTACHMENTS); return }
        queues = queues.remove(id, item.id)
        attachments = item.attachments + attachments
        steer(item.text, fromDraft = false) { delivered -> if (!delivered) restore(item.copy(attachments = emptyList())) }
    }

    /** Sends the next queued message once this conversation is idle; called whenever that may have changed. */
    fun releaseQueued() {
        val chat = selected ?: return
        val next = queues.of(chat.id).firstOrNull() ?: return
        if (busy || streaming || chat.running || pendingApprovals.isNotEmpty() || approvalBusy || !foreground) return
        queues = queues.remove(chat.id, next.id)
        submit(next.text, next.attachments, fromDraft = false) { delivered -> if (!delivered) restore(next) }
    }

    // A message that could not go out returns to the composer, never back into the queue, so a failing
    // desktop is not retried in a loop and nothing typed is lost.
    private fun restore(item: QueuedMessage) {
        draft = listOf(item.text, draft).filter { it.isNotBlank() }.joinToString("\n\n")
        // Never truncated: a composer over the limit is refused on send, and the person chooses what to drop.
        attachments = item.attachments + attachments
    }

    private fun steer(message: String, fromDraft: Boolean, done: (Boolean) -> Unit = {}) {
        val api = client ?: return done(false)
        val id = selected?.id?.takeIf { it.isNotEmpty() } ?: return done(false)
        if (busy || message.isEmpty() || device?.permissions?.send != true || !redirectSupported) return done(false)
        var delivered = false
        seedSpeechOnNextRefresh = false
        busy = true
        error = null
        val current = generation
        viewModelScope.launch {
            try {
                api.steer(id, message, selectedModel)
                if (current != generation) return@launch
                delivered = true
                if (fromDraft) { draft = ""; drafts.remove(id) }
                sentVersion++
                // The interrupted turn's stream is retired so its partial reply stays on screen and the redirect streams fresh.
                val previous = streamJob?.takeIf { it.isActive }
                api.cancelLive(); previous?.cancelAndJoin()
                if (current != generation || selected?.id != id) return@launch
                val partial = if (previous != null) interruptedReply(liveParts, selectedModel ?: selected?.model) else null
                liveParts = emptyList()
                selected?.let { chat ->
                    val updated = chat.copy(running = true, messages = chat.messages + listOfNotNull(partial) + ChatMessage("user", message))
                    selected = updated
                    cacheDesktopId?.let { chatCache.putMemory(it, id, updated, etag = null) }
                }
                chats = chats.map { if (it.id == id) it.copy(running = true) else it }
                if (foreground) observe(id, attaching = false)
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) { if (current == generation) handle(failure, R.string.send_unknown) }
            finally { if (current == generation) busy = false; done(delivered) }
        }
    }

    val surfacesSupported: Boolean get() = client?.supportsSurfaces == true

    /**
     * A button or form on a surface: a blocked question gets its answer, anything else is sent like a message.
     * [done] reports whether it was delivered, so a form can be used again after a failure.
     */
    fun act(surface: A2UISurface, action: String, context: Map<String, Any?>, done: (Boolean) -> Unit = {}) {
        val api = client ?: return done(false)
        val id = selected?.id?.takeIf { it.isNotEmpty() } ?: return done(false)
        if (device?.permissions?.send != true) return done(false)
        if (surface.deferred) {
            val current = generation
            viewModelScope.launch {
                try {
                    api.answerSurface(id, surface.id, deferredAnswer(context))
                    liveParts = liveParts.filterNot { it.type == "a2ui" && it.surface?.id == surface.id }
                    done(true)
                } catch (failure: CancellationException) { throw failure }
                catch (failure: Exception) { if (current == generation) handle(failure, R.string.surface_answer_failed); done(false) }
            }
            return
        }
        val text = if (action == "submit_question") questionAnswerText(context, text(R.string.surface_skipped)) else canvasActionMessage(action, context, surface.id)
        if (text.isNotEmpty()) submit(text, emptyList(), fromDraft = false, done = done) else done(false)
    }

    private fun submit(message: String, outgoing: List<PendingAttachment>, fromDraft: Boolean,
                       step: RegentStep? = null, answer: RegentAnswer? = null, targetId: String? = null,
                       done: (Boolean) -> Unit = {}) {
        val api = client ?: return done(false)
        var id = targetId ?: selected?.id ?: return done(false)
        val background = id != selected?.id
        if (busy || (!background && streaming) || (message.isEmpty() && outgoing.isEmpty()) || device?.permissions?.send != true) return done(false)
        if (step != null) {
            if (step !in nextSteps) {
                error = text(R.string.regent_step_unavailable)
                return done(false)
            }
            if (!canStartStep || selected?.isRegent != true || regentRunning || pendingStep != null) {
                error = text(R.string.request_error)
                return done(false)
            }
            pendingStep = step.id
        }
        var delivered = false
        if (!background) seedSpeechOnNextRefresh = false
        busy = true
        error = null
        val current = generation
        viewModelScope.launch {
            try {
                if (id.isEmpty()) {
                    if (device?.permissions?.createChats != true) return@launch
                    val created = api.create(text(R.string.mobile_conversation), selected?.projectId)
                    if (current != generation) return@launch
                    selected = created
                    id = created.id
                    speech.reset(id)
                    seedSpeechOnNextRefresh = false
                    modelPreferences.edit().putString("chatModel.$origin.$id", selectedModel).apply()
                    chats = listOf(created) + chats
                }
                val issued = if (outgoing.isEmpty()) emptyList() else api.upload(id, outgoing)
                if (current != generation) return@launch
                when {
                    step != null -> check(api.resourceAPI.startRegentStep(WireRegentStepRequest(step.id)).ok != false)
                    answer != null && answer.unchanged && regentBoard.todoActions ->
                        check(api.resourceAPI.answerRegentTodo(WireRegentTodoRequest(answer.todoId, answer.index)).ok != false)
                    else -> api.send(id, message, if (background) null else selectedModel, issued)
                }
                if (current != generation) return@launch
                if (step != null) regentBoard = regentBoard.copy(nextSteps = nextSteps.filterNot { it.id == step.id })
                if (answer != null) {
                    regentBoard = regentBoard.copy(chats = board.map {
                        if (it.chatId == id && it.todo?.id == answer.todoId) it.copy(state = ChatBoardRow.State.RUNNING,
                            waitingKind = null, waitingReason = null, todo = null) else it
                    })
                    // A reply from Regent's board belongs to a different chat. Leave the visible turn alone.
                    if (background) {
                        chats = chats.map { if (it.id == id) it.copy(running = true) else it }
                        delivered = true
                        return@launch
                    }
                }
                if (fromDraft) { draft = ""; drafts.remove(id) }
                outgoing.forEach { it.file.delete() }
                attachments = attachments - outgoing.toSet()
                sentVersion++
                selected?.takeIf { it.id == id }?.let { chat ->
                    val updated = chat.copy(running = true, messages = chat.messages + ChatMessage("user", message,
                        files = outgoing.map { FileAttachment(it.name, it.mimeType) }))
                    selected = updated
                    cacheDesktopId?.let { chatCache.putMemory(it, id, updated, etag = null) }
                }
                chats = chats.map { if (it.id == id) it.copy(running = true) else it }
                delivered = true
                if (foreground) observe(id, attaching = false)
            } catch (failure: CancellationException) { throw failure }
            catch (failure: BackendClient.HttpFailure) {
                if (current == generation) {
                    if (step != null && (failure.code == 410 || failure.code == 404)) {
                        regentBoard = regentBoard.copy(nextSteps = nextSteps.filterNot { it.id == step.id })
                        error = text(R.string.regent_step_unavailable)
                    } else if (answer != null && failure.code in listOf(410, 404)) {
                        regentBoard = regentBoard.copy(chats = board.map {
                            if (it.chatId == id && it.todo?.id == answer.todoId) it.copy(todo = null) else it
                        })
                        error = text(R.string.regent_step_unavailable)
                    } else if (failure.code == 409 && !background) {
                        // Another run (e.g. a background Regent wake-up) is already in flight:
                        // attach to its stream immediately instead of leaving a generic failure.
                        selected?.takeIf { it.id == id }?.let { selected = it.copy(running = true) }
                        chats = chats.map { if (it.id == id) it.copy(running = true) else it }
                        if (foreground) observe(id, attaching = true)
                        error = text(R.string.send_conflict_attaching)
                    } else handle(failure, R.string.send_unknown)
                }
            }
            catch (failure: Exception) { if (current == generation) handle(failure, R.string.send_unknown) }
            finally {
                if (step != null) pendingStep = null
                if (current == generation) { busy = false; pairingStatus = null }
                done(delivered)
            }
        }
    }

    private fun observe(id: String, attaching: Boolean = true) {
        val api = client ?: return
        if (streaming || !foreground) return
        val current = generation
        streaming = true
        val previous = activityBuffer.takeIf { attaching && liveParts.isNotEmpty() }
        if (previous == null) {
            liveParts = emptyList()
            liveCitationSources = emptyList()
        }
        this.attaching = attaching
        streamJob = viewModelScope.launch {
            val buffer = previous?.let { withContext(Dispatchers.Default) { it.fork() } } ?: LiveActivityBuffer()
            if (current != generation) return@launch
            activityBuffer = buffer
            val received = java.util.concurrent.atomic.AtomicBoolean(false)
            fun publishActivity() {
                val seen = received.get()
                val next = buffer.drain()
                val nextSources = buffer.citationSources()
                next?.let { parts ->
                    liveParts = parts
                    if (canAutoplaySpeech(id)) speech.enqueueAutomatic(id, parts)
                }
                if (liveCitationSources != nextSources) liveCitationSources = nextSources
                // An empty drain can be a snapshot caught between its reset and its events; a quiet
                // tick after it means the run really has nothing to show yet.
                if (seen && next?.isEmpty() != true) this@MobileModel.attaching = false
            }
            val publisher = launch {
                while (isActive) {
                    delay(50)
                    if (current == generation && foreground) publishActivity()
                }
            }
            try {
                // The local demo owns main-thread state; the network client can collect
                // into the synchronized buffer without a UI-thread hop for every token.
                withContext(if (api is DemoClient) Dispatchers.Main.immediate else Dispatchers.Default) {
                    api.observe(id, buffer) { event ->
                        received.set(true)
                        if (event.optString("type") == "RUN_ERROR") withContext(Dispatchers.Main) {
                            if (current == generation && foreground) error = text(R.string.task_error)
                        }
                    }
                }
                publisher.cancel()
                if (current == generation && foreground) publishActivity()
                // Only throttle silent background probes (attaching == true). After an explicit
                // send (attaching == false), a fast turn may finish before /live attaches (204),
                // so always refresh the transcript immediately.
                if (current != generation || !foreground) return@launch
                if (attaching && previous == null && !received.get() && fetchedWithin(id, 10_000)) return@launch
                when (val fetched = fetchChat(api, id, includeModels = false)) {
                    ChatFetch.NotModified -> {
                        if (current == generation && selected?.id == id) {
                            liveParts = emptyList()
                            liveCitationSources = emptyList()
                        }
                    }
                    is ChatFetch.Updated -> {
                        if (current == generation && selected?.id == id) {
                            val saved = applyFetchedChat(selected, fetched)
                            selected = saved
                            handleSpeechTranscript(id, saved, allowAutoplay = true)
                            chats = chats.map { if (it.id == saved.id) saved.copy(messages = emptyList(), unread = it.unread) else it }
                            liveParts = emptyList()
                            liveCitationSources = emptyList()
                        }
                    }
                }
            } catch (error: CancellationException) { throw error }
            catch (failure: Exception) { if (current == generation && foreground) handle(failure, R.string.stream_error) }
            finally {
                publisher.cancel()
                if (current == generation) {
                    if (foreground && liveParts.isNotEmpty()) publishActivity()
                    if (liveParts.isEmpty()) activityBuffer = null
                    streaming = false
                    this@MobileModel.attaching = false
                }
            }
        }
    }

    suspend fun watchApprovals(id: String) {
        if (id.startsWith("bench-")) return
        if (id.isEmpty()) return
        checkingApprovals = pendingApprovals.isNotEmpty()
        val current = generation
        var previousRunning = false
        var previousPending = false
        while (currentCoroutineContext().isActive && selected?.id == id && generation == current) {
            if (foreground && !approvalBusy) {
                try {
                    val api = client ?: return
                    val pollEpoch = approvalEpoch
                    val state = api.approvals(id)
                    currentCoroutineContext().ensureActive()
                    if (selected?.id != id || generation != current) return
                    if (!approvalBusy && approvalEpoch == pollEpoch) {
                        val serverIds = state.pending.mapTo(mutableSetOf()) { it.id }
                        decidedApprovalIds = decidedApprovalIds.intersect(serverIds)
                        val visiblePending = state.pending.filterNot { it.id in decidedApprovalIds }
                        if (visiblePending != pendingApprovals) approvalChoices = emptyMap()
                        pendingApprovals = visiblePending
                        checkingApprovals = false
                        if (state.running && !streaming) {
                            // A turn this phone did not start (sent from the desktop, or a trigger): its prompt is already
                            // in the transcript, so load that before following the stream, as opening a running chat does.
                            if (!previousRunning && !fetchedWithin(id, 3_000)) {
                                val fetched = fetchChat(api, id, includeModels = false)
                                if (selected?.id != id || generation != current) return
                                if (fetched is ChatFetch.Updated && !streaming) {
                                    val saved = applyFetchedChat(selected, fetched)
                                    selected = saved
                                    handleSpeechTranscript(id, saved, allowAutoplay = true)
                                    liveParts = emptyList()
                                }
                            }
                            if (!streaming) observe(id)
                        }
                        if (!state.running && !streaming && (previousRunning || previousPending && visiblePending.isEmpty()) && !fetchedWithin(id, 3_000)) {
                            val fetched = fetchChat(api, id, includeModels = false)
                            if (selected?.id == id && generation == current && !streaming) {
                                if (fetched is ChatFetch.Updated) {
                                    val saved = applyFetchedChat(selected, fetched)
                                    selected = saved
                                    handleSpeechTranscript(id, saved, allowAutoplay = true)
                                }
                                liveParts = emptyList()
                            }
                        }
                        previousRunning = state.running; previousPending = visiblePending.isNotEmpty()
                    }
                } catch (failure: CancellationException) { throw failure }
                catch (failure: Exception) {
                    if (generation != current || selected?.id != id) return
                    if (failure is BackendClient.HttpFailure && failure.code in listOf(401, 403, 404)) {
                        pendingApprovals = emptyList()
                        checkingApprovals = false
                        if (failure.code != 404) handle(failure)
                        return
                    }
                }
            }
            delay(2500)
        }
    }

    fun chooseApproval(item: ApprovalRequest, action: ApprovalAction) {
        val id = selected?.id ?: return
        val api = client ?: return
        if (checkingApprovals || approvalBusy || device?.permissions?.approveTools != true || item !in pendingApprovals || action !in item.actions) return
        approvalChoices = approvalChoices + (item.id to action.id)
        if (!pendingApprovals.all { approvalChoices.containsKey(it.id) }) return
        val pending = pendingApprovals
        val choices = approvalChoices
        val current = generation
        approvalBusy = true
        approvalEpoch++
        viewModelScope.launch {
            try {
                api.decideApprovals(id, pending, choices)
                if (current == generation && selected?.id == id) {
                    approvalEpoch++
                    decidedApprovalIds = decidedApprovalIds + pending.map { it.id }
                    pendingApprovals = emptyList()
                    if (pending.all { it.kind == "tool" }) {
                        selected?.takeIf { it.id == id }?.let { chat -> selected = chat.copy(running = true) }
                        chats = chats.map { if (it.id == id) it.copy(running = true) else it }
                        observe(id)
                    }
                }
            } catch (failure: CancellationException) { throw failure }
            catch (failure: Exception) { if (current == generation) handle(failure, R.string.approval_refresh) }
            finally { if (current == generation) { approvalBusy = false; approvalChoices = emptyMap() } }
        }
    }

    var stopInFlight by mutableStateOf(false)
        private set

    fun stop() {
        if (stopInFlight || device?.permissions?.stop != true) return
        val api = client ?: return
        val id = selected?.id ?: return
        stopInFlight = true
        viewModelScope.launch {
            try { api.stop(id) } catch (failure: Exception) { handle(failure) }
            finally { stopInFlight = false }
        }
    }

    fun setForeground(active: Boolean) {
        foreground = active
        if (!active) {
            connectionUpgrade.cancel()
            voice.stop()
            speech.stopAll()
            cancelReconnect()
            client?.cancelLive()
            streamJob?.cancel()
            streaming = false
            liveParts = emptyList()
            disconnectNode()
        } else {
            seedSpeechOnNextRefresh = true
            if (isDemo) {
                viewModelScope.launch {
                    refreshNow(quiet = true)
                    selected?.takeIf { it.running }?.let { chat -> observe(chat.id) }
                }
                return
            }
            // Sockets idle while the app slept may be dead without knowing it yet.
            client?.dropIdleConnections()
            if (desktops.activeId != null && canReconnect) {
                scheduleReconnect()
            }
        }
    }

    /** The caller has already asked for notification permission. */
    fun setPushAlerts(enabled: Boolean) {
        val api = client as? BackendClient ?: return
        val id = desktops.activeId ?: return
        if (isDemo || pushAlertsBusy || (enabled && !pushAlertsSupported)) return
        pushAlertsBusy = true
        error = null
        viewModelScope.launch {
            try {
                if (enabled) pushAlerts.enable(id, api) else pushAlerts.disable(id, api)
            } catch (failure: CancellationException) { throw failure }
            catch (_: Exception) { error = text(R.string.push_alerts_error) }
            finally {
                if (desktops.activeId == id) showPushAlerts(id)
                pushAlertsBusy = false
            }
        }
    }

    fun setPushReplies(enabled: Boolean) { setPushCategories(enabled, pushInboxOn) }

    fun setPushInbox(enabled: Boolean) { setPushCategories(pushRepliesOn, enabled) }

    private fun setPushCategories(replies: Boolean, inbox: Boolean) {
        val api = client as? BackendClient ?: return
        val id = desktops.activeId ?: return
        if (isDemo || pushAlertsBusy || !pushAlertsOn || !pushCategoriesSupported || !pushCategoriesEditable) return
        pushAlertsBusy = true
        error = null
        pushRepliesOn = replies; pushInboxOn = inbox
        viewModelScope.launch {
            try { pushAlerts.setCategories(id, api, replies, inbox) }
            catch (failure: CancellationException) { throw failure }
            catch (_: Exception) { error = text(R.string.push_alerts_error) }
            finally {
                if (desktops.activeId == id) showPushAlerts(id)
                pushAlertsBusy = false
            }
        }
    }

    private fun showPushAlerts(desktopId: String) {
        val subscription = pushAlerts.subscription(desktopId)
        pushAlertsOn = subscription != null
        pushCategoriesEditable = subscription?.sendToken != null
        pushRepliesOn = pushCategoriesEditable && subscription?.replies == true
        pushInboxOn = pushCategoriesEditable && subscription?.inbox == true
    }

    /** A tapped alert opens the desktop it came from, if that desktop is still paired. */
    fun openAlert(subscriptionId: String) {
        val id = pushAlerts.desktopFor(subscriptionId) ?: return
        if (id != desktops.activeId) switchDesktop(id)
    }

    fun toggleNode(enabled: Boolean) {
        if (isDemo) return
        nodeEnabled = enabled
        if (enabled && foreground) startNode() else disconnectNode()
    }

    private fun disconnectNode() {
        socket?.let { (client as? BackendClient)?.cancelNode(it) }
        socket = null
        locationRequest = null
        nodeStatus = text(if (nodeEnabled) R.string.node_offline else R.string.node_off)
    }

    /** Reconnects a Node that dropped; refreshes call this while the app is open. */
    private fun resumeNode() {
        if ((nodeAutomatic || nodeEnabled) && foreground && socket == null) startNode()
    }

    fun replyLocation(answer: JSONObject) { socket?.send(answer.toString()) }

    fun closeLocation() { locationRequest = null }

    private fun startNode() {
        if (isDemo) return
        disconnectNode()
        val api = client as? BackendClient ?: return
        val saved = connection ?: return
        val desktopId = desktops.activeId ?: return
        nodeStatus = text(R.string.node_connecting)
        socket = api.node(object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                viewModelScope.launch {
                    if (socket !== webSocket || !foreground) { api.cancelNode(webSocket); return@launch }
                    webSocket.send(NodeProtocol.connect("Suzent Android", "android", if (nodeAutomatic) saved.hostToken else saved.nodeToken).toString())
                }
            }
            override fun onMessage(webSocket: WebSocket, text: String) {
                viewModelScope.launch {
                    if (socket !== webSocket || !foreground) return@launch
                    try {
                        val message = JSONObject(text)
                        when (message.optString("type")) {
                            "pending" -> nodeStatus = text(R.string.node_pending, message.optString("pairing_code"))
                            "connected" -> {
                                val credential = message.optString("device_token")
                                if (credential.isNotEmpty()) {
                                    desktops.desktop(desktopId)?.let { persist(desktops.updating(desktopId, it.connection.copy(nodeToken = credential))) }
                                }
                                nodeStatus = text(R.string.node_online)
                            }
                            "error" -> { disconnectNode(); nodeStatus = text(R.string.node_error) }
                            else -> {
                                val request = LocationRequest.parse(message)
                                val reply = when {
                                    request == null -> NodeProtocol.reply(message, "android")
                                    request.reason.isEmpty() -> request.refused(LocationRefusal.NO_REASON)
                                    locationRequest != null -> request.refused(LocationRefusal.BUSY)
                                    else -> { locationRequest = request; null }
                                }
                                reply?.let { webSocket.send(it.toString()) }
                            }
                        }
                    } catch (_: Exception) { disconnectNode(); nodeStatus = text(R.string.node_error) }
                }
            }
            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                viewModelScope.launch {
                    if (socket === webSocket) { disconnectNode(); nodeStatus = text(R.string.node_error) }
                }
            }
            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(code, null)
                viewModelScope.launch {
                    if (socket === webSocket) { disconnectNode(); nodeStatus = text(R.string.node_error) }
                }
            }
        })
    }

    /** Keeps the current desktop open until the other one answers; a desktop that cannot be reached is reported, not switched to. */
    fun switchDesktop(id: String) {
        val desktop = desktops.desktop(id) ?: return
        if (isDemo || streaming || checkingDesktop != null) return
        if (id == desktops.activeId && connected) return
        if (!connected) {
            // Nothing open to protect: abandon the reconnect in progress and try this desktop instead.
            viewModelScope.launch {
                // A second tap must also cancel the attempt the first tap started, or two desktops race.
                cancelReconnect()
                while (true) { val pending = reconnectJob ?: break; pending.cancel(); pending.join() }
                if (busy || connected) return@launch
                persist(desktops.copy(activeId = id)); origin = desktop.connection.origin
                canReconnect = desktop.connection.clientProtocol == 1
                connect()
            }
            return
        }
        if (busy) return
        checkingDesktop = id
        error = null
        val pendingRecovery = reconnectJob
        cancelReconnect()
        switchJob = viewModelScope.launch {
            try {
                pendingRecovery?.join()
                withTimeout(ReconnectTimeouts.ACTIVATE_TIMEOUT_MS) { activate(id) }
            }
            catch (_: TimeoutCancellationException) { error = text(R.string.desktop_unreachable, desktop.name) }
            catch (failure: CancellationException) { throw failure }
            catch (failure: BackendClient.HttpFailure) {
                if (failure.code == 401) { removeDesktop(id); error = text(R.string.desktop_access_revoked, desktop.name) }
                else error = text(R.string.desktop_unreachable, desktop.name)
            }
            catch (_: Exception) { error = text(R.string.desktop_unreachable, desktop.name) }
            finally { checkingDesktop = null; switchJob = null }
        }
    }

    fun forget() { desktops.activeId?.let(::forgetDesktop) ?: exitDemo() }

    /** Forgetting the open desktop moves on to the next saved one, if any. */
    /** Whether the desktop belongs to the identity this phone is in, as it last said. */
    private fun rememberDesktopKey(id: String, session: ClientDevice) {
        val key = session.desktopKey ?: return
        if (desktopKey(id) == key) return
        identityStore.setDesktopKey(id, key)
        desktopKeys = desktopKeys + (id to key)
    }

    fun desktopKey(id: String): String? = desktopKeys[id] ?: identityStore.desktopKey(id)

    /**
     * Whether the desktop is one of the user's computers: in the roster by its device key, or, for a
     * desktop too old to name its key, a computer that said this phone is in its identity.
     */
    fun isInIdentity(desktop: SavedDesktop): Boolean {
        val roster = identity ?: return false
        desktopKey(desktop.id)?.let { key -> return roster.device(key)?.isPhone == false }
        return (identityMembers[desktop.id] ?: identityStore.memberIdentity(desktop.id)) == roster.userKey
    }

    /**
     * The user's computers this phone has not paired with. Left empty while a computer of theirs
     * does not name its key, since that computer could be any of them.
     */
    val identityComputersElsewhere: List<IdentityRoster.Device> get() {
        val roster = identity ?: return emptyList()
        val saved = desktops.desktops
        if (saved.any { desktopKey(it.id) == null && isInIdentity(it) }) return emptyList()
        val paired = saved.mapNotNull { desktop -> desktopKey(desktop.id)?.let { roster.device(it)?.key } }.toSet()
        return roster.devices.filter { !it.isPhone && it.key !in paired }
    }

    /** This phone's own entry in the roster, once a computer has added it. */
    val identityPhone: IdentityRoster.Device? get() = phoneKey?.let { identity?.device(it) }

    fun forgetDesktop(id: String) {
        if (isDemo) { exitDemo(); return }
        chatCache.clearDesktop(id)
        identityStore.setMemberIdentity(id, null)
        identityMembers = identityMembers - id
        identityStore.setDesktopKey(id, null)
        desktopKeys = desktopKeys - id
        desktops.desktop(id)?.let { revokeOnDesktop(it.connection) }
        // A switch still checking this desktop would otherwise activate an id that is no longer saved.
        if (checkingDesktop == id) switchJob?.cancel()
        if (id != desktops.activeId) { removeDesktop(id); return }
        switchJob?.cancel()
        removeDesktop(id)
        clearSession()
        if (canReconnect) connect()
    }

    /** Best effort: otherwise the desktop keeps a grant no phone holds, and the next scan adds another. */
    private fun revokeOnDesktop(saved: Connection) {
        viewModelScope.launch {
            val revoker = try { BackendClient(Backend.parse(saved.origin, BuildConfig.DEBUG), saved.hostToken, deviceTrust = saved.tls) }
                catch (_: Exception) { return@launch }
            try { revoker.forgetPairing() } catch (failure: CancellationException) { throw failure } catch (_: Exception) { }
            finally { revoker.close() }
        }
    }

    private fun removeDesktop(id: String) {
        pushAlerts.forget(id)
        try { persist(desktops.removing(id)) } catch (_: Exception) { error = text(R.string.secure_error) }
    }

    private fun persist(value: SavedDesktops) {
        desktops = value
        store.save(value)
    }

    /** Drops everything that belongs to the open desktop's session; credentials stay. */
    private fun resetSession() {
        connectionUpgrade.cancel()
        identityStatus = null
        otherComputers = emptyList()
        retiredClients.forEach { it.close() }
        retiredClients.clear()
        voice.stop()
        speech.reset(null)
        scheduledTasks = emptyList()
        regentBoard = RegentBoard()
        mailbox = MailboxPage(); mailboxLoading = false; mailboxChats = emptyMap(); mailboxSupported = false; mailboxOffset = 0; mailboxCategory = "all"
        mailboxScope = MailboxScope.ALL; mailboxUnreadSupported = false; mailboxItemSupported = false; mailboxUnreadCount = 0; mailboxVisible = false; mailboxUndo = null; mailboxPayloads.clear()
        mailboxBusy = false; mailboxError = null; mailboxRevision++; mailboxMutation++
        files = emptyList(); fileChats = emptyMap(); filesLoading = false; filesLoaded = false; filesError = null; filesSupported = false; artifactThumbsSupported = false; filesEtag = null; filesRevision++
        synchronized(fileThumbnailCache) { fileThumbnailCache.evictAll() }
        projects = emptyList(); modelCatalog = null; modelCatalogBusy = false; modelCatalogError = null; selectedModel = null; drafts.clear(); discardAttachments(); discardQueues(); attachmentsSupported = false
        pendingApprovals = emptyList(); approvalChoices = emptyMap(); approvalBusy = false; decidedApprovalIds = emptySet(); approvalEpoch++
        generation++
        nodeAutomatic = false
        nodeEnabled = false
        disconnectNode()
        pushAlertsSupported = false; pushAlertsOn = false; pushCategoriesSupported = false; pushCategoriesEditable = false
        openChatJob?.cancel(); openChatJob = null; openingChatId = null
        olderMessagesJob?.cancel(); olderMessagesJob = null; loadingOlderMessages = false
        prefetchJob?.cancel(); prefetchJob = null
        synchronized(preparedCache) { preparedCache.clear() }
        suspendedChats.clear()
        activityBuffer = null
        liveCitationSources = emptyList()
        checkingApprovals = false
        detailFetch = null; detailFetchedAt.clear()
        streamJob?.cancel()
        client?.close()
        client = null
        connectionStalled = false
        connected = false
        selected = null
        chats = emptyList()
        chatPages = emptyMap(); loadingPages = emptySet(); navigationRevision++
        device = null
        draft = ""
        streaming = false
        liveParts = emptyList()
    }

    private fun clearSession() {
        pairingJob?.cancel()
        cancelReconnect()
        resetSession()
        busy = false
        canReconnect = connection?.clientProtocol == 1
        pairingInvitation = null
        awaitingDesktop = false
        invitationText = ""
        origin = connection?.origin.orEmpty()
    }

    override fun onCleared() {
        networkMonitor.stop()
        cancelReconnect()
        connectionUpgrade.cancel()
        retiredClients.forEach { it.close() }
        retiredClients.clear()
        voice.stop(); speech.release(); disconnectNode(); client?.close()
    }
}

/** The last archive, which the inbox offers to undo. */
data class MailboxUndo(val latest: Int, val unread: List<Int>, val token: Long = System.nanoTime())
