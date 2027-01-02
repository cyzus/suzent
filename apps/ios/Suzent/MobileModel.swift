import Foundation
import os
import SwiftUI
import SuzentCore
import UserNotifications

/// Caps concurrent thumbnail downloads so a grid scroll never saturates HTTP or the relay tunnel.
private actor DownloadGate {
    private let limit: Int
    private var active = 0
    private var waiters: [CheckedContinuation<Void, Never>] = []

    init(limit: Int = 4) { self.limit = max(1, limit) }

    func run<T: Sendable>(_ work: @Sendable () async -> T) async -> T {
        await acquire()
        defer { release() }
        return await work()
    }

    private func acquire() async {
        if active < limit {
            active += 1
            return
        }
        await withCheckedContinuation { continuation in
            waiters.append(continuation)
        }
    }

    private func release() {
        if !waiters.isEmpty {
            let next = waiters.removeFirst()
            next.resume()
        } else {
            active = max(0, active - 1)
        }
    }
}

@MainActor @Observable final class MobileModel {
    var origin = "" { didSet { if origin != oldValue { loadMailboxArchive() } } }
    var invitationText = ""
    var pairingInvitation: PairingInvitation?
    var pairingPreview: PairingPreview?
    var pairingStatus: String?
    var awaitingDesktop = false
    var device: ClientDevice?
    /// The user's identity as the newest roster this phone keeps shows it.
    /// The user's other computers, as the paired computer lists them, that this phone can pair with directly.
    private(set) var otherComputers: [OtherComputer] = []
    /// The roster key of the computer this phone is pairing with from the device list.
    private(set) var connectingComputer: String?
    private(set) var identity: IdentityRoster? = PhoneIdentityStore.roster().flatMap(IdentityRoster.init(json:))
    /// Where this phone stands in the identity on the connected desktop ("joined", "pending",
    /// "declined", "none", "unavailable"); nil until that desktop answers.
    private(set) var identityStatus: String?
    /// This phone's device key, to find it in the roster.
    private(set) var phoneKey = (try? PhoneIdentityStore.key())?.publicHex
    private var identityRevision = 0
    private var identitySupported = false
    private var pqKeySupported = false
    private var identitySyncedAt = Date.distantPast
    var canReconnect = false
    var reconnecting = false
    var reconnectStage = 0
    var reconnectStatus: String?
    @ObservationIgnored private var reconnectTask: Task<Void, Never>?
    @ObservationIgnored private var reconnectDebounceTask: Task<Void, Never>?
    @ObservationIgnored private var reconnectGeneration: UInt64 = 0
    @ObservationIgnored private let reconnectBackoff = ReconnectBackoff()
    @ObservationIgnored private let networkObserver = NetworkPathObserver()
    private var pairingTask: Task<Void, Never>?
    var chatPages: [ChatPageQuery: ChatPage] = [:]
    var loadingPages: Set<ChatPageQuery> = []
    private var navigationRevision = UUID()
    var navigationVersion = 0
    private var lastNavigationRefresh = Date.distantPast

    func pageChats(_ query: ChatPageQuery) -> [Chat] {
        let byID = Dictionary(chats.map { ($0.id, $0) }, uniquingKeysWith: { _, new in new })
        return (chatPages[query]?.chats ?? []).compactMap { byID[$0.id] }
    }

    func loadPage(_ query: ChatPageQuery, more: Bool = false) async {
        guard let client, !loadingPages.contains(query) else { return }
        if !more && chatPages[query] != nil { return }
        let offset = more ? chatPages[query]?.nextOffset : 0
        guard let offset else { return }
        let current = generation
        let revision = navigationRevision
        loadingPages.insert(query)
        defer { if revision == navigationRevision { loadingPages.remove(query) } }
        do {
            let page = try await client.chatPage(query, offset: offset, limit: 30)
            guard current == generation, revision == navigationRevision, !Task.isCancelled else { return }
            if query.kind == "search" {
                chatPages = chatPages.filter { $0.key.kind != "search" || $0.key == query }
            }
            chatPages[query] = more ? chatPages[query]?.appending(page) ?? page : page
            mergeNavigationChats(page.chats)
            let retained = Set(chatPages.values.flatMap { $0.chats.map(\.id) })
            chats.removeAll { !$0.isRegent && $0.id != selected?.id && !retained.contains($0.id) }
        } catch is CancellationError { }
        catch { if current == generation && revision == navigationRevision { handle(error) } }
    }

    private func mergeNavigationChats(_ updates: [Chat]) {
        let ids = Set(updates.map(\.id))
        chats = chats.filter { !ids.contains($0.id) } + updates
    }

    private func applyNavigation(_ initial: InitialNavigation) {
        navigationRevision = UUID()
        navigationVersion += 1
        loadingPages = []
        chatPages = [ChatPageQuery(): initial.recent, ChatPageQuery("pinned"): initial.pinned]
        chats = initial.chats
        projects = initial.metadata.projects
        lastNavigationRefresh = Date()
    }

    private func refreshNavigation(_ client: any MobileClient, poll: Bool) async throws {
        let current = generation
        let revision = navigationRevision
        if !poll || chatPages.isEmpty {
            let initial = try await client.initialNavigation()
            guard current == generation, revision == navigationRevision else { return }
            applyNavigation(initial)
        } else {
            let requested = Set(chats.map(\.id))
            let updates = try await client.chatStatuses(Array(requested))
            guard current == generation, revision == navigationRevision else { return }
            chats = chats.filter { !requested.contains($0.id) } + updates
            // Collapsed projects have no loaded rows, so their running and unread marks come from metadata.
            let metadata = try await client.navigationMetadata()
            guard current == generation, revision == navigationRevision else { return }
            projects = metadata.projects
            if let regent = metadata.regent { mergeNavigationChats([regent]) }
            if Date().timeIntervalSince(lastNavigationRefresh) >= 60 {
                let recentIDs = chatPages[ChatPageQuery()]?.chats.map(\.id)
                let pinnedIDs = chatPages[ChatPageQuery("pinned")]?.chats.map(\.id)
                let isSinglePage: (ChatPage?) -> Bool = { page in
                    page.map { $0.nextOffset == 30 || ($0.nextOffset == nil && $0.total <= 30) } ?? true
                }
                let recent = chatPages[ChatPageQuery()] != nil && isSinglePage(chatPages[ChatPageQuery()])
                    ? try await client.chatPage(ChatPageQuery(), offset: 0, limit: 30) : nil
                let pinned = isSinglePage(chatPages[ChatPageQuery("pinned")])
                    ? try await client.chatPage(ChatPageQuery("pinned"), offset: 0, limit: 30) : nil
                guard current == generation, revision == navigationRevision else { return }
                if let recent, !loadingPages.contains(ChatPageQuery()), chatPages[ChatPageQuery()]?.chats.map(\.id) == recentIDs {
                    chatPages[ChatPageQuery()] = recent; mergeNavigationChats(recent.chats)
                }
                if let pinned, !loadingPages.contains(ChatPageQuery("pinned")), chatPages[ChatPageQuery("pinned")]?.chats.map(\.id) == pinnedIDs {
                    chatPages[ChatPageQuery("pinned")] = pinned; mergeNavigationChats(pinned.chats)
                }
                lastNavigationRefresh = Date()
            }
        }
    }

    var chats: [Chat] = []
    var projects: [Project] = []
    var scheduledTasks: [ScheduledTask] = []
    var mailbox: MailboxPage = .empty
    var mailboxChats: [String: Chat] = [:]
    var mailboxSupported = false
    var mailboxCategory = "all"
    var mailboxScope: MailboxScope = .all
    var mailboxUnreadSupported = false
    var mailboxItemSupported = false
    var mailboxUnreadCount = 0
    var mailboxVisible = false
    /// Latest event ids of threads archived on this phone; a newer event brings the thread back.
    var mailboxArchived: Set<Int> = []
    var mailboxUndo: MailboxUndo?
    var mailboxLoading = false
    var mailboxOffset = 0
    var mailboxBusy = false
    var mailboxError: String?
    private var mailboxRevision = UUID()
    private var mailboxMutation = UUID()
    @ObservationIgnored private var mailboxPayloads: [Int: String] = [:]

    var modelCatalog: ModelCatalog?
    var modelCatalogBusy = false
    private var modelCatalogGeneration: UUID?
    var modelCatalogError: String?
    var selectedModel: String?
    var sentVersion = 0
    var openedVersion = 0
    private(set) var transcriptVersion = 0
    private(set) var openingChatID: String?
    private(set) var loadingOlderMessages = false
    var pinnedVersion = 0
    var pairingVersion = 0
    @ObservationIgnored private var drafts: [String: String] = [:]
    var selected: Chat?
    var draft = ""
    var attachments: [PendingAttachment] = []
    var attachmentsSupported = false
    var voiceSupported = false
    var voiceNewChatSupported = false
    // A call started from a new conversation: the composer it started from and
    // the chat the desktop created for it once the call is ready.
    @ObservationIgnored private var voiceComposer: Chat?
    @ObservationIgnored private var voiceChatID: String?
    var overviewSupported = false
    /// Regent's board of chats by where they stand; empty when the desktop doesn't serve it.
    private var regentBoard = RegentBoard()
    var board: [ChatBoardRow] { regentBoard.chats }
    var nextSteps: [RegentStep] { regentBoard.nextSteps ?? [] }

    private var supportsStepActions: Bool { regentBoard.stepActions == true && device?.permissions.allChats == true }
    var canStartStep: Bool { supportsStepActions && device?.permissions.send == true }
    var canDismissStep: Bool { supportsStepActions && device?.permissions.manageChats == true }
    private(set) var pendingStep: Int?

    func sendStep(_ step: RegentStep, text: String) async -> Bool {
        guard selected?.isRegent == true, canStartStep, nextSteps.contains(step) else { return false }
        return await submit(text, outgoing: [], fromDraft: false, step: text == step.message ? step : nil)
    }

    func dismissStep(_ step: RegentStep) async -> Bool {
        guard let client, !busy, pendingStep == nil, nextSteps.contains(step), canDismissStep else { return false }
        let current = generation
        pendingStep = step.id
        defer { pendingStep = nil }
        do {
            try await client.dismissRegentStep(step.id)
            guard current == generation else { return false }
            regentBoard.nextSteps?.removeAll { $0.id == step.id }
            return true
        } catch {
            if current == generation {
                handle(error)
                if let board = try? await client.regentBoard(), current == generation { regentBoard = board }
            }
            return false
        }
    }

    func canReply(to row: ChatBoardRow) -> Bool {
        guard let permissions = device?.permissions else { return false }
        return permissions.send && (permissions.allChats || permissions.chatIds.contains(row.id))
    }

    func answerTodo(_ row: ChatBoardRow, option: Int, text: String) async -> Bool {
        guard let client, !busy, canReply(to: row), !text.isEmpty, !text.hasPrefix("/"),
              let todo = row.todo, todo.options.indices.contains(option),
              board.contains(where: { $0.id == row.id && $0.todo == todo }) else { return false }
        let choice = regentBoard.todoActions == true && text == todo.options[option]
            ? (id: todo.id, option: option) : nil
        let current = generation
        if selected?.id == row.id {
            guard await submit(text, outgoing: [], fromDraft: false, choice: choice) else { return false }
        } else {
            // A board reply must not switch chats or disturb the current draft and attachments.
            busy = true
            defer { busy = false }
            do {
                if let choice { try await client.answerRegentTodo(choice.id, option: choice.option) }
                else { try await client.send(text, chatID: row.id, model: nil, attachments: []) }
            } catch {
                guard generation == current else { return false }
                handle(error)
                if let board = try? await client.regentBoard(), generation == current { regentBoard = board }
                return false
            }
        }
        guard generation == current else { return false }
        if let index = board.firstIndex(where: { $0.id == row.id }) {
            regentBoard.chats[index].clearTodo(todo.id)
        }
        return true
    }

    var boardSupported = false
    var surfacesSupported = false
    var steerSupported = false
    var toolDetailSupported = false
    var artifactsSupported = false
    var artifactThumbsSupported = false
    private(set) var desktopFiles: [DesktopFile] = []
    private(set) var desktopFilesLoaded = false
    private(set) var desktopFilesFailed = false
    @ObservationIgnored private var desktopFilesETag: String?
    @ObservationIgnored private let fileThumbnailCache: NSCache<NSString, UIImage> = {
        let cache = NSCache<NSString, UIImage>()
        cache.countLimit = 120
        return cache
    }()
    @ObservationIgnored private let thumbnailGate = DownloadGate(limit: 4)
    @ObservationIgnored private let videoCovers: NSCache<NSString, VideoCover> = {
        let cache = NSCache<NSString, VideoCover>()
        cache.countLimit = 40
        return cache
    }()
    @ObservationIgnored private let videoCoverGate = DownloadGate(limit: 2)
    private(set) var queues = MessageQueues()
    private var releasing = false
    let voice = VoiceSession()
    let speech = SpeechPlaybackController(autoplayEnabled: StoredPreference.autoplaySpeechDefault)
    @ObservationIgnored private var seedSpeechOnNextRefresh = false

    func setAutoplaySpeech(_ enabled: Bool) {
        speech.setAutoplay(enabled)
    }

    private func canAutoplaySpeech(_ chatID: String) -> Bool {
        foreground && chatVisible && selected?.id == chatID && !voice.active
    }

    private func handleSpeechTranscript(chatID: String, saved: Chat, allowAutoplay: Bool) {
        let shouldPlay = allowAutoplay && !seedSpeechOnNextRefresh && canAutoplaySpeech(chatID)
        seedSpeechOnNextRefresh = false
        let messages = saved.messages ?? []
        if shouldPlay { speech.enqueueAutomaticMessages(chatID: chatID, messages: messages) }
        else { speech.seedMessages(messages) }
    }

    var voiceUnavailableReason: String? {
        if isDemo { return String(localized: "Voice is unavailable in the offline demo. Connect to your desktop to talk with Suzent.") }
        if !voiceSupported { return String(localized: "Update and restart your desktop, then configure a realtime model in Settings → Voice & audio.") }
        if device?.permissions.send != true || device?.permissions.stop != true {
            return String(localized: "Enable Send messages and Stop responses for this phone in desktop Settings → Devices.")
        }
        if selected?.id.isEmpty == true && device?.permissions.createChats != true {
            return String(localized: "Enable Create conversations for this phone, or open an existing conversation.")
        }
        return nil
    }

    /// The plan and context panel reads on demand; nil while unavailable.
    func overview(_ chatID: String) async -> ChatOverview? {
        guard overviewSupported, !chatID.isEmpty, let client else { return nil }
        return try? await client.overview(chatID)
    }

    func setRegentHeartbeat(_ enabled: Bool) async -> Bool {
        guard let client, device?.permissions.manageChats == true else { return false }
        do {
            try await client.setRegentHeartbeat(enabled)
            return true
        } catch {
            handle(error)
            return false
        }
    }

    func cancelRegentWakeup(_ jobID: Int) async -> Bool {
        guard let client, device?.permissions.manageChats == true else { return false }
        do {
            try await client.cancelRegentWakeup(jobID)
            return true
        } catch {
            handle(error)
            return false
        }
    }

    func markMailboxItemRead(_ id: Int) async -> Bool {
        guard let client else { return false }
        do {
            try await client.readMailbox(ids: [id], all: false)
            await refreshMailbox()
            return true
        } catch {
            handle(error)
            return false
        }
    }

    func resolveQueuedChat(_ chatID: String) async -> Bool {
        guard let client, device?.permissions.manageChats == true else { return false }
        let current = generation
        do {
            try await client.manageChat(chatID, action: "resolve", value: nil)
            if boardSupported, let rows = try? await client.regentBoard(), generation == current { regentBoard = rows }
            return true
        } catch {
            if generation == current { handle(error) }
            return false
        }
    }

    @ObservationIgnored private var toolDetails: [String: ToolDetail] = [:]
    @ObservationIgnored private var toolDetailOrder: [String] = []

    /// The whole call behind a shortened history entry; nil when the desktop cannot send it.
    func toolDetail(_ chatID: String, toolCallID: String) async -> ToolDetail? {
        guard toolDetailSupported, let client else { return nil }
        let key = "\(chatID)/\(toolCallID)"
        if let cached = toolDetails[key] { return cached }
        guard let detail = try? await client.toolDetail(chatID, toolCallID: toolCallID) else { return nil }
        toolDetails[key] = detail
        toolDetailOrder.append(key)
        if toolDetailOrder.count > 8 { toolDetails[toolDetailOrder.removeFirst()] = nil }
        return detail
    }

    @ObservationIgnored private var mediaDownloads: [URL: Task<URL?, Never>] = [:]

    /// A tool's image, video or audio, downloaded once into Caches; nil when it can't be fetched.
    func mediaFile(_ chatID: String, item: MediaItem) async -> URL? {
        guard item.isValid, let client else { return nil }
        guard let directory = cacheFolder("media", item.id) else { return nil }
        // The original name, so a shared file arrives as report.pdf rather than an id.
        let file = directory.appendingPathComponent(item.safeName)
        if FileManager.default.fileExists(atPath: file.path) { return file }
        if let running = mediaDownloads[file] { return await running.value }
        let task = Task<URL?, Never> {
            do {
                try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
                try await client.media(chatID, mediaID: item.id, to: file)
                return file
            } catch { return nil }
        }
        mediaDownloads[file] = task
        let result = await task.value
        mediaDownloads[file] = nil
        return result
    }

    /// A per-desktop folder in Caches: ids are per desktop path, so each desktop keeps its own.
    private func cacheFolder(_ area: String, _ id: String) -> URL? {
        let desktop = String((store.activeId ?? "demo").utf8.reduce(UInt64(14_695_981_039_346_656_037)) { ($0 ^ UInt64($1)) &* 1_099_511_628_211 }, radix: 16)
        guard let caches = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first else { return nil }
        return caches.appendingPathComponent("\(area)/\(desktop)/\(id)", isDirectory: true)
    }

    func refreshDesktopFiles() async {
        guard artifactsSupported, let client else {
            desktopFiles = []; desktopFilesETag = nil; desktopFilesLoaded = true; desktopFilesFailed = false
            return
        }
        let current = generation
        do {
            switch try await client.fetchDesktopFiles(ifNoneMatch: desktopFilesETag) {
            case .notModified:
                guard current == generation else { return }
                desktopFilesFailed = false
            case .updated(let files, let etag):
                guard current == generation else { return }
                desktopFiles = files; desktopFilesETag = etag; desktopFilesFailed = false
            }
        } catch {
            guard current == generation else { return }
            desktopFilesFailed = true
        }
        desktopFilesLoaded = true
    }

    @ObservationIgnored private var fileDownloads: [URL: Task<URL?, Never>] = [:]

    /// One of the desktop's files, downloaded once into Caches; nil when it can't be fetched.
    func desktopFileURL(_ item: DesktopFile, progress: @escaping @Sendable (Double) -> Void = { _ in }) async -> URL? {
        guard item.media.isValid, let client, let directory = cacheFolder("files", item.id) else { return nil }
        let file = directory.appendingPathComponent(item.media.safeName)
        if FileManager.default.fileExists(atPath: file.path) { return file }
        if let running = fileDownloads[file] { return await running.value }
        let task = Task<URL?, Never> {
            do {
                try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
                try await client.desktopFile(item.id, to: file, maxWidth: nil, progress: progress)
                return file
            } catch { return nil }
        }
        fileDownloads[file] = task
        let result = await task.value
        fileDownloads[file] = nil
        return result
    }

    /// Cached grid thumbnail for an image artifact; uses server-side `?w=` thumbnails with bounded concurrency.
    func desktopThumbnail(_ item: DesktopFile, maxSide: Int = 480) async -> UIImage? {
        guard item.isImage, item.media.isValid else { return nil }
        let cacheKey = "\(store.activeId ?? "demo")/\(item.id)/\(maxSide)" as NSString
        if let hit = fileThumbnailCache.object(forKey: cacheKey) { return hit }

        // If the full original is already cached on disk, decode from it without another network request.
        if let fullDir = cacheFolder("files", item.id) {
            let fullFile = fullDir.appendingPathComponent(item.media.safeName)
            if FileManager.default.fileExists(atPath: fullFile.path) {
                let decoded = await Task.detached(priority: .utility) { downsampledImage(fullFile, maxSide: maxSide) }.value
                if let decoded { fileThumbnailCache.setObject(decoded, forKey: cacheKey) }
                return decoded
            }
        }

        guard let client, let thumbDir = cacheFolder("file-thumbs", item.id) else { return nil }
        let thumbFile = thumbDir.appendingPathComponent("w\(maxSide).img")
        let diskURL: URL?
        if FileManager.default.fileExists(atPath: thumbFile.path) {
            diskURL = thumbFile
        } else if let running = fileDownloads[thumbFile] {
            diskURL = await running.value
        } else {
            let maxWidth = artifactThumbsSupported ? maxSide : nil
            let gate = thumbnailGate
            let task = Task<URL?, Never> {
                await gate.run {
                    do {
                        try FileManager.default.createDirectory(at: thumbDir, withIntermediateDirectories: true)
                        try await client.desktopFile(item.id, to: thumbFile, maxWidth: maxWidth, progress: { _ in })
                        return thumbFile
                    } catch { return nil }
                }
            }
            fileDownloads[thumbFile] = task
            diskURL = await task.value
            fileDownloads[thumbFile] = nil
        }
        guard let url = diskURL, !Task.isCancelled else { return nil }
        let decoded = await Task.detached(priority: .utility) { downsampledImage(url, maxSide: maxSide) }.value
        if let decoded { fileThumbnailCache.setObject(decoded, forKey: cacheKey) }
        return decoded
    }

    /// A tool's video, played from the computer unless `mediaFile` has already kept it.
    func mediaVideo(_ chatID: String, item: MediaItem) -> VideoSource? {
        guard item.isValid, let client, let folder = cacheFolder("media", item.id) else { return nil }
        return VideoSource(item: item, local: folder.appendingPathComponent(item.safeName), coverFolder: folder) { offset, length in
            try await client.mediaRange(chatID, mediaID: item.id, offset: offset, length: length)
        }
    }

    /// A listed video, played from the computer unless `desktopFileURL` has already kept it.
    func desktopVideo(_ file: DesktopFile) -> VideoSource? {
        guard file.media.isValid, let client, let folder = cacheFolder("files", file.id),
              let covers = cacheFolder("file-thumbs", file.id) else { return nil }
        return VideoSource(item: file.media, local: folder.appendingPathComponent(file.media.safeName), coverFolder: covers) { offset, length in
            try await client.desktopFileRange(file.id, offset: offset, length: length)
        }
    }

    /// Cached grid cover for a video artifact.
    func desktopVideoCover(_ file: DesktopFile) async -> VideoCover? {
        guard file.isVideo, let source = desktopVideo(file) else { return nil }
        let key = "\(store.activeId ?? "demo")/\(file.id)" as NSString
        if let hit = videoCovers.object(forKey: key) { return hit }
        let cover = await videoCoverGate.run { await source.cover() }
        if let cover { videoCovers.setObject(cover, forKey: key) }
        return cover
    }

    func startVoice() {
        if let reason = voiceUnavailableReason { error = reason; return }
        guard voiceSupported, !busy, !streaming, device?.permissions.send == true,
              device?.permissions.stop == true, let client = client as? SuzentClient,
              let chat = selected else { return }
        let current = generation
        error = nil
        voice.onError = { [weak self] message in self?.error = message }
        voice.onRefresh = { [weak self] in Task { await self?.refresh() } }
        voice.onChatBound = { [weak self] id in self?.bindVoiceChat(id) }
        voice.onEnded = { [weak self] in self?.settleVoiceChat() }
        voiceComposer = nil; voiceChatID = nil
        speech.stopAll()
        voice.start { [weak self] in
            guard let self, self.generation == current else { throw CancellationError() }
            var id = chat.id
            if id.isEmpty {
                guard self.device?.permissions.createChats == true else { throw CancellationError() }
                if self.voiceNewChatSupported {
                    // The desktop creates the chat and drops it again if the call
                    // never hands anything to Suzent, so no empty chat is left behind.
                    self.voiceComposer = chat
                    return try client.voiceSocket(chatID: "", projectID: chat.projectId)
                }
                self.busy = true
                defer { self.busy = false }
                let created = try await client.createChat(title: String(localized: "Voice conversation"), projectID: chat.projectId)
                try Task.checkCancellation()
                guard self.generation == current else { throw CancellationError() }
                self.selected = created
                self.chats.insert(created, at: 0)
                id = created.id
            }
            return try client.voiceSocket(chatID: id)
        }
    }

    private func bindVoiceChat(_ id: String) {
        guard let composer = voiceComposer, selected?.id == composer.id,
              selected?.projectId == composer.projectId else { return }
        voiceChatID = id
        var bound = Chat(id: id, title: String(localized: "Voice conversation"))
        bound.messages = []
        bound.projectId = composer.projectId
        bound.projectName = composer.projectName
        bound.model = composer.model
        bound.models = composer.models
        selected = bound
        chats.removeAll { $0.id == id }
        chats.insert(bound, at: 0)
    }

    /// Ask the desktop whether it kept the call's chat; if not, go back to the new conversation.
    private func settleVoiceChat() {
        guard let id = voiceChatID, let composer = voiceComposer,
              let client = client as? SuzentClient else { return }
        voiceChatID = nil; voiceComposer = nil
        let current = generation
        Task { [weak self] in
            for wait in [0.5, 1.5, 3.0, 5.0] {
                try? await Task.sleep(for: .seconds(wait))
                guard let self, self.generation == current else { return }
                do {
                    let messages = try await client.chat(id, includeModels: false).messages ?? []
                    if !messages.isEmpty { return }
                } catch ClientError.http(let code) where code == 404 || code == 403 {
                    self.chats.removeAll { $0.id == id }
                    if self.selected?.id == id { self.selected = composer }
                    return
                } catch {
                    continue
                }
            }
        }
    }
    var liveParts: [MessagePart] = []
    var liveCitationSources: [CitationSource] = []
    var regentVisible = false
    /// The open conversation is on screen, so its finished replies count as read.
    var chatVisible = false {
        didSet {
            if oldValue != chatVisible, !chatVisible { speech.stopAll() }
        }
    }
    var pendingApprovals: [ApprovalRequest] = []
    var approvalChoices: [String: String] = [:]
    var approvalBusy = false
    private(set) var checkingApprovals = false
    private var approvalEpoch = 0
    private var decidedApprovalIds: Set<String> = []
    var error: String?
    /// The last refresh could not reach the computer; polling keeps trying and clears it.
    private(set) var connectionStalled = false
    var busy = false
    /// Loading the demo keeps the welcome screen up instead of the pairing progress view.
    private(set) var startingDemo = false
    var streaming = false
    /// Following a turn that was already running, before its snapshot has landed. Its parts are not
    /// known yet, so the reply must not read as "nothing streamed" and replay the opening animation.
    private(set) var attaching = false
    var stopInFlight = false
    var isDemo = false
    var demoPrompts: [String] = []
    /// The demo's sample identity, so its star chart can be tried without a computer.
    private(set) var demoIdentity: DemoIdentity?
    var connected = false
    /// Only a desktop that cannot use this phone's own credential needs the switch and a second approval.
    var nodeAutomatic = false
    var nodeEnabled = false
    var nodeStatus = String(localized: "Off")
    var pushAlertsSupported = false
    var alertCategoriesSupported = false
    private(set) var alertRecords = PushStore.load()
    private(set) var alertsBusy = false
    var alertsNotice: String?
    var activeAlertRecord: PushSubscriptionRecord? { activeDesktopId.flatMap { alertRecords[$0] } }
    var alertsEnabled: Bool { activeAlertRecord != nil }
    @ObservationIgnored private let forwarder = PushForwarder()
    private static let log = Logger(subsystem: "com.suzent.mobile", category: "alerts")
    private var store = SavedDesktops()
    var desktops: [SavedDesktop] { store.desktops }
    var activeDesktopId: String? { store.activeId }
    var activeDesktop: SavedDesktop? { store.active }
    /// The desktop a switch is probing; the current session stays usable until it succeeds.
    var checkingDesktopId: String?
    private var repairActive = false
    private var connection: Connection? { store.active?.connection }
    private var client: (any MobileClient)?
    private let connectionUpgrade = ConnectionUpgrade<SuzentClient>()
    // Previously captured clients may still serve polling requests or the device socket.
    private var retiredClients: [SuzentClient] = []
    private var streamTask: Task<Void, Never>?
    private var openingRequest: Task<ChatFetch, Error>?
    @ObservationIgnored private var olderMessagesTask: Task<Void, Never>?
    private var nodeTask: Task<Void, Never>?
    private var socket: (any MobileSocket)?
    private let locationPrompt = LocationPrompt()
    /// None of the invitation's origins answered, so pairing goes through the desktop's relay.
    private var pairingViaRelay = false
    private var generation = UUID()
    private var foreground = true
    @ObservationIgnored private let chatCache = ChatCache.default
    @ObservationIgnored private var detailFetch: (id: String, includeModels: Bool, task: Task<ChatFetch, Error>)?
    @ObservationIgnored private var detailFetchedAt: [String: Date] = [:]
    @ObservationIgnored private var prefetchTask: Task<Void, Never>?
    private var cacheDesktopID: String? { isDemo && SwitchTest.enabled ? "bench" : (isDemo ? nil : store.activeId) }
    func seedTest(_ chat: Chat) { chatCache.putMemory(desktopID: "bench", chatID: chat.id, chat: chat, etag: nil) }
    private static let initialMessageLimit = 40
    private static let olderMessageLimit = 40
    private static let prefetchChatCount = 6

    private func prefetchRecentChats(_ client: any MobileClient, desktopID: String) {
        prefetchTask?.cancel()
        var ordered: [String] = []
        if let regentID = chats.first(where: { $0.isRegent && !$0.id.isEmpty })?.id { ordered.append(regentID) }
        for chat in chats where !chat.id.isEmpty && !chat.isRegent {
            if !ordered.contains(chat.id) { ordered.append(chat.id) }
            if ordered.count >= Self.prefetchChatCount + 1 { break }
        }
        let currentID = selected?.id
        let ids = Array(ordered.filter { $0 != currentID }.prefix(Self.prefetchChatCount))
        guard !ids.isEmpty else { return }
        let cache = chatCache
        let limit = Self.initialMessageLimit
        prefetchTask = Task.detached(priority: .utility) {
            for batchStart in stride(from: 0, to: ids.count, by: 2) {
                if Task.isCancelled { break }
                let batch = Array(ids[batchStart..<min(batchStart + 2, ids.count)])
                await withTaskGroup(of: Void.self) { group in
                    for id in batch {
                        group.addTask {
                            guard !Task.isCancelled else { return }
                            if cache.getMemory(desktopID: desktopID, chatID: id) != nil { return }
                            let disk = cache.getDisk(desktopID: desktopID, chatID: id)
                            if let disk {
                                cache.putMemory(desktopID: desktopID, chatID: id, chat: disk.chat, etag: disk.etag)
                            }
                            do {
                                let result = try await client.fetchChat(
                                    id,
                                    includeModels: false,
                                    limit: limit,
                                    before: nil,
                                    ifNoneMatch: disk?.etag
                                )
                                if case .updated(let chat, let etag, let rawData) = result {
                                    cache.putMemory(desktopID: desktopID, chatID: id, chat: chat, etag: etag)
                                    if let rawData {
                                        cache.putDisk(desktopID: desktopID, chatID: id, etag: etag, rawData: rawData)
                                    }
                                }
                            } catch {
                                // Best-effort background warmup; never disturb the active screen.
                            }
                        }
                    }
                }
            }
        }
    }

    private func fetchChat(
        _ client: any MobileClient,
        id: String,
        includeModels: Bool = false,
        ifNoneMatch: String? = nil
    ) async throws -> ChatFetch {
        if id.hasPrefix("bench-") { try await Task.sleep(for: .seconds(5)); return .notModified }
        if let pending = detailFetch,
           pending.id == id,
           pending.includeModels || !includeModels,
           !pending.task.isCancelled {
            return try await pending.task.value
        }
        let desktopID = cacheDesktopID
        let cache = chatCache
        let etag = ifNoneMatch ?? desktopID.flatMap { cache.getMemory(desktopID: $0, chatID: id)?.etag }
        let limit = Self.initialMessageLimit
        let task = Task<ChatFetch, Error> {
            let result = try await client.fetchChat(
                id,
                includeModels: includeModels,
                limit: limit,
                before: nil,
                ifNoneMatch: includeModels ? nil : etag
            )
            if case .updated(_, let newEtag, let rawData) = result, let desktopID, let rawData {
                Task.detached(priority: .utility) {
                    cache.putDisk(desktopID: desktopID, chatID: id, etag: newEtag, rawData: rawData)
                }
            }
            return result
        }
        detailFetch = (id, includeModels, task)
        defer { if detailFetch?.id == id && detailFetch?.includeModels == includeModels { detailFetch = nil } }
        let result = try await task.value
        detailFetchedAt[id] = Date()
        return result
    }

    private func applyFetchedChat(existing: Chat?, chat: Chat, etag: String?) -> Chat {
        let merged = mergeChatWindow(existing: existing, incoming: chat)
        if let desktopID = cacheDesktopID {
            chatCache.putMemory(desktopID: desktopID, chatID: merged.id, chat: merged, etag: etag)
        }
        return merged
    }

    private func fetchedWithin(_ id: String, seconds: TimeInterval) -> Bool {
        guard let at = detailFetchedAt[id] else { return false }
        return Date().timeIntervalSince(at) < seconds
    }

    init() {
        AttachmentStaging.clear()
        speech.loadFile = { [weak self] chatID, item in
            await self?.mediaFile(chatID, item: item)
        }
        do {
            try CredentialStore.clearIfFromPreviousInstall()
            store = try CredentialStore.load()
            if store.active == nil { store.activeId = store.desktops.first?.id }
            if let saved = connection {
                origin = saved.origin
                canReconnect = saved.clientProtocol == 1
            }
        } catch { self.error = error.localizedDescription }
        RemoteNotifications.shared.onToken = { [weak self] token in
            Task { await self?.refreshPushSubscriptions(token) }
        }
        RemoteNotifications.shared.onOpen = { [weak self] subscriptionID in
            Task { await self?.openAlert(subscriptionID) }
        }
        networkObserver.start { [weak self] in
            Task { @MainActor [weak self] in
                self?.handleNetworkChange()
            }
        }
    }

    deinit {
        networkObserver.stop()
    }

    private var allowsHTTP: Bool {
        #if DEBUG
        return true
        #else
        return false
        #endif
    }

    func startDemo() async {
        guard !busy, !streaming else { return }
        busy = true
        startingDemo = true
        defer { busy = false; startingDemo = false }
        do {
            let directory = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                       appropriateFor: nil, create: true)
            let demo = try DemoClient(storageURL: directory.appendingPathComponent("OfflineDemo/workspace.json"))
            let session = try await demo.clientSession()
            let navigation = try await demo.initialNavigation()
            let taskList = try await demo.scheduledTasks()
            let composer = try await demo.composer()
            clearSession()
            error = nil
            client = demo
            isDemo = true
            demoPrompts = demo.prompts
            demoIdentity = demo.identity
            origin = "demo://offline"
            canReconnect = false
            device = session.device
            attachmentsSupported = true
            overviewSupported = true
            surfacesSupported = true
            steerSupported = true
            toolDetailSupported = true
            artifactsSupported = true
            boardSupported = true
            regentBoard = (try? await demo.regentBoard()) ?? RegentBoard()
            mailboxSupported = session.mailbox == 1
            mailboxUnreadSupported = session.supportsMailboxUnread
            mailboxItemSupported = true
            artifactThumbsSupported = false
            applyNavigation(navigation); scheduledTasks = taskList
            selected = composer
            connected = true
            openedVersion += 1
        } catch { self.error = error.localizedDescription }
    }

    func resetDemo() async {
        guard let demo = client as? DemoClient, !busy else { return }
        generation = UUID()
        streamTask?.cancel(); streaming = false; liveParts = []
        clearSwitchCache()
        pendingApprovals = []; approvalChoices = [:]; approvalBusy = false; decidedApprovalIds = []; approvalEpoch += 1; drafts = [:]; draft = ""; error = nil
        discardAttachments(); discardQueues()
        do {
            try demo.reset()
            selected = try await demo.composer()
            selectedModel = nil
            await refresh()
            openedVersion += 1
        } catch { self.error = error.localizedDescription }
    }

    func exitDemo() {
        guard isDemo, !busy else { return }
        clearSession()
        isDemo = false; demoPrompts = []; demoIdentity = nil; error = nil
    }

    func stageInvitation(_ text: String) {
        guard !busy else { return }
        let invitation: PairingInvitation
        do { invitation = try PairingInvitation.parse(text, allowHTTP: allowsHTTP) }
        catch { handle(error); return }
        invitationText = ""
        pairingInvitation = nil
        pairingPreview = nil
        pairingViaRelay = false
        error = nil
        cancelReconnect()
        busy = true
        let current = generation
        let allowHTTP = allowsHTTP
        pairingStatus = String(localized: "QR code recognized. Connecting to your desktop…")
        pairingTask = Task {
            defer { if generation == current { busy = false; pairingStatus = nil; pairingTask = nil } }
            do {
                let selected: (invitation: PairingInvitation, value: (DeviceTrust?, PairingPreview?))
                var viaRelay = false
                do {
                    selected = try await invitation.resolving { origin -> (DeviceTrust?, PairingPreview?) in
                        var trust = invitation.tls
                        if trust == nil, let fingerprint = invitation.tlsFingerprint {
                            trust = try await DeviceTrust.fetch(origin: origin, fingerprint: fingerprint)
                        }
                        let probe = try SuzentClient(backend: try Backend(origin, allowHTTP: allowHTTP), token: "", probeOnly: true, deviceTrust: trust)
                        defer { probe.close() }
                        _ = try await probe.capabilities()
                        return (trust, invitation.phoneConfirmation ? try await probe.pairingPreview(invitation) : nil)
                    }
                } catch let direct {
                    guard let relay = invitation.relay else { throw direct }
                    try Task.checkCancellation()
                    do {
                        let probe = try SuzentClient(relay: relay, token: "", probeOnly: true)
                        defer { probe.close() }
                        _ = try await probe.capabilities()
                        selected = (invitation, (invitation.tls, invitation.phoneConfirmation ? try await probe.pairingPreview(invitation) : nil))
                        viaRelay = true
                    } catch {
                        try Task.checkCancellation()
                        throw direct
                    }
                }
                guard generation == current, !Task.isCancelled else { return }
                pairingViaRelay = viaRelay
                pairingPreview = selected.value.1
                var resolved = selected.invitation
                resolved.tls = selected.value.0
                pairingInvitation = resolved
            } catch { if generation == current, !Task.isCancelled { handle(error) } }
        }
    }

    /// Pairs this phone directly with one of the user's other computers: the paired computer asks it for an
    /// invitation, and the phone then pairs as if it had scanned that computer's QR code.
    func connectComputer(_ device: IdentityRoster.Device) async {
        guard let computer = computer(for: device), let api = client as? SuzentClient,
              !busy, !streaming, connectingComputer == nil, checkingDesktopId == nil else { return }
        connectingComputer = device.key
        defer { connectingComputer = nil }
        error = nil
        let payload: String
        do { payload = try await api.computerInvitation(id: computer.id) }
        catch {
            self.error = String(localized: "Couldn't connect to \(computer.name). Check that it's on and try again.")
            return
        }
        beginPairing(repairActive: false)
        stageInvitation(payload)
        await pairingTask?.value
        // The user chose this computer from their own devices, so there is nothing left to confirm.
        guard pairingInvitation != nil else { return }
        approveDestination()
        await pairingTask?.value
    }

    func computer(for device: IdentityRoster.Device) -> OtherComputer? {
        otherComputers.first { $0.deviceKey?.caseInsensitiveCompare(device.key) == .orderedSame }
    }

    func cancelPairing() {
        pairingTask?.cancel()
        pairingTask = nil
        pairingStatus = nil
        pairingInvitation = nil
        awaitingDesktop = false
        pairingPreview = nil
        busy = false
        generation = UUID()
    }

    /// Repairing the active desktop reuses its credential; otherwise a saved desktop matching the invitation is the target.
    func beginPairing(repairActive: Bool) {
        self.repairActive = repairActive
        error = nil
    }

    func approveDestination() {
        guard let invitation = pairingInvitation, !busy else { return }
        busy = true
        error = nil
        let current = generation
        let target = repairActive ? store.active : store.matching(invitation)
        let existing = target?.connection
        let previewName = pairingPreview?.desktopName
        let viaRelay = pairingViaRelay
        cancelReconnect()
        pairingTask = Task {
            var savedID = target?.id
            defer { if generation == current { busy = false; awaitingDesktop = false; pairingStatus = nil; pairingTask = nil } }
            pairingStatus = String(localized: "Sending connection request…")
            do {
                let backend = try Backend(invitation.origin, allowHTTP: allowsHTTP)
                let bootstrap: SuzentClient
                if viaRelay, let relay = invitation.relay {
                    bootstrap = try SuzentClient(relay: relay, token: "")
                } else {
                    bootstrap = try SuzentClient(backend: backend, token: "", deviceTrust: invitation.tls)
                }
                defer { bootstrap.close() }
                let capabilities = try await bootstrap.capabilities()
                let previous = capabilities.pairingRepair == 1 ? existing?.hostToken : nil
                try Task.checkCancellation()
                let claim = try await bootstrap.claim(invitation, name: UIDevice.current.name,
                                                      confirmPermissions: invitation.phoneConfirmation && pairingPreview != nil,
                                                      repairProof: previous.map { pairingRepairProof(token: $0, invitation: invitation, side: "phone") },
                                                      rotate: existing?.origin != backend.url.absoluteString,
                                                      installationID: capabilities.installationId == 1 ? try? CredentialStore.installationID() : nil,
                                                      // Pairing never waits on the identity: without a key the phone pairs as before.
                                                      identityKey: capabilities.identity == 1 ? try? PhoneIdentityStore.key() : nil)
                let recognized = previous.map { claim.serverProof == pairingRepairProof(token: $0, invitation: invitation, side: "desktop") } ?? false
                if claim.serverProof != nil && !recognized { throw ClientError.invalidResponse }
                guard generation == current else { return }
                if !invitation.phoneConfirmation { awaitingDesktop = true }
                pairingStatus = String(localized: "Finishing connection…")
                while Date().timeIntervalSince1970 < claim.expiresAt {
                    try Task.checkCancellation()
                    let result = try await bootstrap.collect(pairingID: invitation.pairingId, pickupSecret: claim.pickupSecret)
                    guard generation == current else { return }
                    if result.status == "denied" { throw PairingError.denied }
                    if result.status == "approved" {
                        if result.reused == true && (!recognized || existing?.origin != backend.url.absoluteString) { throw ClientError.invalidResponse }
                        guard let token = result.reused == true ? previous : result.token, !token.isEmpty, result.device != nil else {
                            throw ClientError.invalidResponse
                        }
                        if let roster = result.identityRoster { try? PhoneIdentityStore.saveRoster(roster) }
                        let saved = Connection(origins: invitation.origins, tls: invitation.tls, previousOrigins: existing?.origins, previousTLS: existing?.tls, origin: backend.url.absoluteString, hostToken: token, nodeToken: recognized ? existing?.nodeToken ?? "" : "", clientProtocol: 1,
                                               previousToken: recognized && result.reused != true ? previous : nil,
                                               previousOrigin: recognized && result.reused != true ? existing?.origin : nil,
                                               relay: invitation.relay,
                                               lastRoute: viaRelay ? .relay : .direct)
                        let id = target?.id ?? UUID().uuidString
                        var next = store
                        next.upsert(SavedDesktop(id: id, name: previewName ?? target?.name ?? saved.host, connection: saved))
                        // Without a live session there is nothing to keep, so the new credential becomes the reconnect target at once.
                        if !connected || next.activeId == nil { next.activeId = id }
                        try CredentialStore.save(next)
                        store = next
                        savedID = id
                        if store.activeId == id { origin = saved.origin; canReconnect = true }
                        let pendingReconnect = reconnectTask
                        cancelReconnect()
                        await pendingReconnect?.value
                        try await activate(id, saved)
                        repairActive = false
                        busy = false; awaitingDesktop = false; pairingStatus = nil
                        pairingVersion += 1
                        pairingInvitation = nil
                        return
                    }
                    guard result.status == "pending", !invitation.phoneConfirmation else { throw ClientError.invalidResponse }
                    try await Task.sleep(for: .seconds(1))
                }
                throw PairingError.expired
            } catch {
                if !Task.isCancelled, generation == current {
                    pairingInvitation = nil
                    if case ClientError.http(401) = error { revoke(savedID) } else { handle(error) }
                }
            }
        }
    }

    /// Builds the session on a separate client and swaps it in only once everything has loaded,
    /// so a failed switch leaves the current desktop untouched.
    private func activate(_ id: String, _ stored: Connection) async throws {
        connectionUpgrade.cancel()
        var saved = stored
        var throughRelay: RelayRoute?
        reconnectStage = 0
        reconnectStatus = String(localized: "Finding a connection")
        let trust = saved.tls
        let relay = saved.relay
        let allowHTTP = allowsHTTP
        let route = try await resolveConnectionRoute(
            origins: [saved.origin] + (saved.origins ?? []),
            hasRelay: relay != nil,
            preferred: saved.lastRoute,
            probeTimeout: ReconnectTimeouts.probe
        ) { route in
            let probe: SuzentClient
            switch route {
            case .direct(let origin):
                probe = try SuzentClient(backend: try Backend(origin, allowHTTP: allowHTTP), token: "", probeOnly: true, deviceTrust: trust)
            case .relay:
                guard let relay else { throw PairingError.unreachable }
                probe = try SuzentClient(relay: relay, token: "", probeOnly: true)
            }
            defer { probe.close() }
            _ = try await probe.capabilities()
        }
        switch route {
        case .direct(let origin):
            saved.origin = origin
            saved.lastRoute = .direct
        case .relay:
            throughRelay = relay
            saved.lastRoute = .relay
        }
        guard saved.clientProtocol == 1 else { throw PairingError.incompatible }
        reconnectStage = 2
        reconnectStatus = String(localized: "Verifying connection")
        let candidate: SuzentClient
        if let throughRelay {
            candidate = try SuzentClient(relay: throughRelay, token: saved.hostToken)
        } else {
            candidate = try SuzentClient(backend: try Backend(saved.origin, allowHTTP: allowsHTTP), token: saved.hostToken, deviceTrust: saved.tls)
        }
        do {
            if let previous = saved.previousToken {
                var restored = saved
                do { try await withConnectionTimeout(ReconnectTimeouts.sessionCheck) { try await candidate.confirmPairing() } }
                catch ClientError.http(401) {
                    try Task.checkCancellation()
                    restored = Connection(origins: saved.previousOrigins, tls: saved.previousTLS, origin: saved.previousOrigin ?? saved.origin, hostToken: previous, nodeToken: saved.nodeToken, clientProtocol: 1, relay: saved.relay, lastRoute: saved.lastRoute)
                    try storeConnection(id, restored)
                    if store.activeId == id { origin = restored.origin }
                    candidate.close(); try await activate(id, restored); return
                }
                restored.previousToken = nil
                restored.previousOrigin = nil
                restored.previousTLS = nil
                restored.previousOrigins = nil
                try Task.checkCancellation()
                try storeConnection(id, restored)
                saved = restored
            } else {
                // A grant replacing a forgotten one stays provisional until confirmed, so activation
                // must not succeed without it. Confirming a finalized grant is a no-op.
                try await withConnectionTimeout(ReconnectTimeouts.sessionCheck) { try await candidate.confirmPairing() }
            }
            let (capabilities, session) = try await withConnectionTimeout(ReconnectTimeouts.sessionCheck) {
                let caps = try await candidate.capabilities()
                let sess = try await candidate.clientSession()
                return (caps, sess)
            }
            let identitySupported = capabilities.identity == 1
            let pqKeySupported = capabilities.pqKey == 1
            reconnectStage = 3
            reconnectStatus = String(localized: "Syncing desktop")
            async let navigationTask = candidate.initialNavigation()
            async let taskListTask: [ScheduledTask] = session.supportsScheduledTasks ? candidate.scheduledTasks() : []
            async let initialChatTask = candidate.composer()
            let (navigation, taskList, initialChat) = try await (navigationTask, taskListTask, initialChatTask)
            try Task.checkCancellation()
            guard store.desktop(id) != nil else { throw CancellationError() }
            saved.relay = session.relay?.validated(allowHTTP: allowsHTTP)
            // Its address changes with its network, so every session refreshes where to find it directly.
            if let direct = session.direct { saved.follow(direct, viaRelay: throughRelay != nil) }
            var next = store
            next.update(id, connection: saved)
            if let name = session.desktopName { next.rename(id, to: name) }
            rememberDesktopKey(id, session)
            let switching = next.activeId != id
            next.activeId = id
            try CredentialStore.save(next)
            if switching { resetSessionState() }
            store = next
            origin = saved.origin
            canReconnect = true
            retiredClients.forEach { $0.close() }
            retiredClients = []
            client?.close()
            client = candidate
            connectionStalled = false
            mailboxSupported = session.mailbox == 1
            mailboxUnreadSupported = session.supportsMailboxUnread
            mailboxItemSupported = session.supportsMailboxItem
            if let unread = session.mailboxUnreadCount { mailboxUnreadCount = unread }
            mailbox = .empty; mailboxLoading = false; mailboxOffset = 0; mailboxRevision = UUID(); mailboxPayloads = [:]
            device = session.device
            attachmentsSupported = session.supportsAttachments
            voiceSupported = session.voice == 1
            voiceNewChatSupported = session.supportsVoiceNewChat
            overviewSupported = session.supportsChatOverview
            surfacesSupported = session.supportsSurfaces
            steerSupported = session.supportsSteer
            toolDetailSupported = session.supportsToolDetail
            artifactsSupported = session.supportsArtifacts
            artifactThumbsSupported = session.supportsArtifactThumbs
            applyNavigation(navigation)
            scheduledTasks = taskList
            selected = initialChat
            speech.reset(chatID: initialChat.id.isEmpty ? nil : initialChat.id)
            speech.seedMessages(initialChat.messages ?? [])
            restoreModel(initialChat)
            connected = true
            nodeAutomatic = session.supportsPhoneNode
            if nodeAutomatic { startNode() }
            self.identitySupported = identitySupported
            self.pqKeySupported = pqKeySupported
            pushAlertsSupported = capabilities.supportsPushAlerts
            alertCategoriesSupported = capabilities.supportsAlertCategories
            alertsNotice = nil
            if alertCategoriesSupported { resendAlertCategories(id, candidate) }
            syncIdentity(candidate, desktopID: id, deviceID: session.device.deviceId)
            prefetchRecentChats(candidate, desktopID: id)
            if throughRelay != nil { startDirectUpgrade(id, saved, candidate) }
        } catch { candidate.close(); throw error }
    }

    /// Keeps this phone's copy of the user's device list, and asks a computer it paired with before
    /// it had a device key to add it, at most once a day and never after the user said no there.
    private func syncIdentity(_ client: SuzentClient, desktopID: String, deviceID: String) {
        guard identitySupported else { return }
        identitySyncedAt = Date()
        Task {
            // The identity is optional; a computer that refuses (a phone with some chats only) is fine.
            guard let status = try? await client.identity() else { return }
            var answer = status.status
            switch status.status {
            case "joined":
                if let roster = status.roster { try? PhoneIdentityStore.saveRoster(roster) }
                identity = PhoneIdentityStore.roster().flatMap(IdentityRoster.init(json:))
                otherComputers = (try? await client.computers()) ?? []
                if #available(iOS 26, *), pqKeySupported, !PhoneIdentityStore.pqKeyAnnounced(desktopID),
                   let key = try? PhoneIdentityStore.key(), (try? await client.announcePqKey(key: key)) != nil {
                    PhoneIdentityStore.markPqKeyAnnounced(desktopID)
                }
            case "none" where PhoneIdentityStore.shouldAskToJoin(desktopID):
                guard let key = try? PhoneIdentityStore.key(),
                      var asked = try? await client.joinIdentity(key: key, deviceID: deviceID) else { break }
                // Renewing would drop this phone from identities that still list the old key.
                if asked.status == "revoked", !PhoneIdentityStore.memberElsewhere(desktopID),
                   let renewed = try? PhoneIdentityStore.renewKey() {
                    phoneKey = renewed.publicHex
                    // Without the cooldown the next sync asks again with the renewed key.
                    guard let again = try? await client.joinIdentity(key: renewed, deviceID: deviceID) else { break }
                    asked = again
                }
                PhoneIdentityStore.markAskedToJoin(desktopID)
                answer = asked.status
            default:
                break
            }
            let member = status.status == "joined" ? status.roster.flatMap(IdentityRoster.init(json:))?.userKey : nil
            PhoneIdentityStore.setMemberIdentity(desktopID, userKey: member)
            identityRevision += 1
            if store.activeId == desktopID { identityStatus = answer }
        }
    }

    private func rememberDesktopKey(_ id: String, _ session: ClientSession) {
        guard let key = session.deviceKey, PhoneIdentityStore.desktopKey(id) != key else { return }
        PhoneIdentityStore.setDesktopKey(id, key: key)
        identityRevision += 1
    }

    /// Whether the desktop is one of the user's computers: in the roster by its device key, or, for a
    /// desktop too old to name its key, a computer that said this phone is in its identity.
    func isInIdentity(_ desktop: SavedDesktop) -> Bool {
        _ = identityRevision
        guard let identity else { return false }
        if let key = PhoneIdentityStore.desktopKey(desktop.id) {
            return identity.device(key).map { !$0.isPhone } ?? false
        }
        return PhoneIdentityStore.memberIdentity(desktop.id) == identity.userKey
    }

    /// The user's computers this phone has not paired with. Left empty while a computer of theirs
    /// does not name its key, since that computer could be any of them.
    var identityComputersElsewhere: [IdentityRoster.Device] {
        _ = identityRevision
        guard let identity else { return [] }
        let keys = desktops.map { PhoneIdentityStore.desktopKey($0.id) }
        if zip(desktops, keys).contains(where: { $1 == nil && isInIdentity($0) }) { return [] }
        let paired = Set(keys.compactMap { $0.flatMap { identity.device($0)?.id } })
        return identity.devices.filter { !$0.isPhone && !paired.contains($0.id) }
    }

    /// This phone's own entry in the roster, once a computer has added it.
    var identityPhone: IdentityRoster.Device? { phoneKey.flatMap { identity?.device($0) } }

    private func startDirectUpgrade(_ id: String, _ saved: Connection, _ relayed: SuzentClient) {
        let allowHTTP = allowsHTTP
        let deviceID = device?.deviceId
        connectionUpgrade.start(
            prepare: {
                let route = try await resolveConnectionRoute(origins: [saved.origin] + (saved.origins ?? []), hasRelay: false) { route in
                    guard case .direct(let origin) = route else { throw PairingError.unreachable }
                    let probe = try SuzentClient(backend: try Backend(origin, allowHTTP: allowHTTP), token: "", probeOnly: true, deviceTrust: saved.tls)
                    defer { probe.close() }
                    _ = try await probe.capabilities()
                }
                guard case .direct(let origin) = route else { throw PairingError.unreachable }
                let direct = try SuzentClient(backend: try Backend(origin, allowHTTP: allowHTTP), token: saved.hostToken, deviceTrust: saved.tls)
                do {
                    try await withConnectionTimeout(.seconds(5)) {
                        _ = try await direct.capabilities()
                        let session = try await direct.clientSession()
                        guard session.device.deviceId == deviceID else { throw ClientError.invalidResponse }
                    }
                    return direct
                } catch { direct.close(); throw error }
            },
            isCurrent: { [weak self] in
                guard let self else { return false }
                return foreground && connected && !isDemo && store.activeId == id &&
                    (client as? SuzentClient) === relayed && connection?.hostToken == saved.hostToken
            },
            isIdle: { [weak self] in
                guard let self else { return false }
                return !busy && !streaming && !voice.active && !approvalBusy && !stopInFlight && checkingDesktopId == nil
            },
            validate: { direct in
                try await withConnectionTimeout(.seconds(5)) {
                    let session = try await direct.clientSession()
                    guard session.device.deviceId == deviceID else { throw ClientError.invalidResponse }
                }
            },
            install: { [weak self] direct in
                guard let self, var latest = store.desktop(id)?.connection else { throw CancellationError() }
                latest.origin = direct.backend.url.absoluteString
                latest.lastRoute = .direct
                try storeConnection(id, latest)
                origin = latest.origin
                retiredClients.append(relayed)
                client = direct
            },
            discard: { $0.close() }
        )
    }

    private func storeConnection(_ id: String, _ connection: Connection) throws {
        var next = store
        next.update(id, connection: connection)
        try CredentialStore.save(next)
        store = next
    }

    func connect(keepingError: Bool = false) async {
        guard !isDemo, !connected else { return }
        guard let id = store.activeId, connection != nil, canReconnect else { return }
        guard checkingDesktopId == nil, !(busy && !reconnecting) else { return }
        reconnectDebounceTask?.cancel()
        reconnectDebounceTask = nil
        reconnectGeneration += 1
        let gen = reconnectGeneration
        let previous = reconnectTask
        previous?.cancel()
        await previous?.value
        guard !Task.isCancelled, reconnectGeneration == gen, !isDemo, !connected,
              store.activeId == id, canReconnect, checkingDesktopId == nil, !(busy && !reconnecting) else { return }
        busy = true
        reconnecting = true
        if !keepingError { error = nil }
        let attempt = Task {
            var retryAttempt = 0
            while !Task.isCancelled && self.foreground && !self.connected && self.reconnectGeneration == gen {
                guard let currentConnection = self.store.desktop(id)?.connection, self.store.activeId == id else { return }
                do {
                    try await withConnectionTimeout(ReconnectTimeouts.activate) {
                        try await self.activate(id, currentConnection)
                    }
                    return
                } catch {
                    guard !Task.isCancelled, self.reconnectGeneration == gen else { return }
                    switch classifyReconnectError(error) {
                    case .cancelled:
                        return
                    case .authRevoked:
                        self.revoke(id)
                        return
                    case .authForbidden, .nonRetryable:
                        self.handle(error)
                        return
                    case .retryable:
                        guard self.foreground else { return }
                        self.reconnectStage = 0
                        self.reconnectStatus = String(localized: "Reconnecting…")
                        let wait = self.reconnectBackoff.delay(forAttempt: retryAttempt)
                        retryAttempt += 1
                        do { try await Task.sleep(for: wait) } catch { return }
                    }
                }
            }
        }
        reconnectTask = attempt
        await withTaskCancellationHandler {
            await attempt.value
        } onCancel: { attempt.cancel() }
        releaseReconnect(attempt)
    }

    private func scheduleReconnect() {
        guard !isDemo, foreground, let id = store.activeId, canReconnect else { return }
        guard pairingTask == nil, checkingDesktopId == nil else { return }
        reconnectDebounceTask?.cancel()
        reconnectDebounceTask = nil
        reconnectGeneration += 1
        let gen = reconnectGeneration
        let previous = reconnectTask
        previous?.cancel()
        reconnectDebounceTask = Task { [weak self] in
            do { try await Task.sleep(for: ReconnectTimeouts.debounce) } catch { return }
            guard let self, !Task.isCancelled, self.foreground, self.reconnectGeneration == gen else { return }
            await previous?.value
            guard !Task.isCancelled, self.foreground, self.reconnectGeneration == gen,
                  !self.isDemo, self.pairingTask == nil, self.checkingDesktopId == nil,
                  self.store.activeId == id, self.canReconnect else { return }
            self.reconnectDebounceTask = nil
            if !self.connected {
                await self.connect(keepingError: false)
            } else {
                await self.recoverConnectedSession(id: id)
            }
        }
    }

    private func handleNetworkChange() {
        guard foreground, !isDemo, store.activeId != nil, canReconnect else { return }
        client?.dropIdleConnections()
        scheduleReconnect()
    }

    /// Checks and recovers an already-open session without resetting the open chat, drafts, or queue.
    /// Falls back across direct/relay routes and retries with exponential backoff while in the foreground.
    private func recoverConnectedSession(id: String) async {
        guard !isDemo, foreground, connected, store.activeId == id,
              pairingTask == nil, checkingDesktopId == nil else { return }
        reconnectDebounceTask?.cancel()
        reconnectDebounceTask = nil
        reconnectGeneration += 1
        let gen = reconnectGeneration
        let previous = reconnectTask
        previous?.cancel()
        let attempt = Task { [weak self] in
            guard let self else { return }
            await previous?.value
            guard !Task.isCancelled, self.foreground, self.connected, !self.isDemo,
                  self.reconnectGeneration == gen, self.store.activeId == id else { return }
            guard let activeClient = self.client as? SuzentClient else { return }
            let currentGen = self.generation
            activeClient.dropIdleConnections()
            do {
                _ = try await withConnectionTimeout(ReconnectTimeouts.sessionCheck) {
                    try await activeClient.clientSession()
                }
                guard !Task.isCancelled, self.foreground, self.connected, self.generation == currentGen,
                      self.reconnectGeneration == gen, self.store.activeId == id else { return }
                self.connectionStalled = false
                try await self.refreshOnce(activeClient, current: currentGen, poll: false)
                guard !Task.isCancelled, self.foreground, self.connected, self.generation == currentGen,
                      self.reconnectGeneration == gen else { return }
                if let chat = self.selected, chat.isRunning == true, !self.streaming {
                    self.observe(chat.id, client: activeClient)
                }
                self.resumeNode()
                if activeClient.relay != nil, let saved = self.store.desktop(id)?.connection {
                    self.startDirectUpgrade(id, saved, activeClient)
                }
                return
            } catch {
                guard !Task.isCancelled, self.reconnectGeneration == gen else { return }
                switch classifyReconnectError(error) {
                case .cancelled:
                    return
                case .authRevoked:
                    self.revoke(id)
                    return
                case .authForbidden:
                    self.error = String(localized: "Couldn't refresh: this phone is no longer allowed to see some of it.")
                    return
                case .nonRetryable:
                    self.handle(error)
                    return
                case .retryable:
                    self.connectionStalled = true
                }
            }

            let failedWasDirect = activeClient.relay == nil
            var retryAttempt = 0
            while !Task.isCancelled && self.foreground && self.connected && !self.isDemo
                    && self.reconnectGeneration == gen && self.store.activeId == id {
                guard let saved = self.store.desktop(id)?.connection else { return }
                let preferred: PreferredRoute? = (retryAttempt == 0 && failedWasDirect && saved.relay != nil)
                    ? .relay : saved.lastRoute
                do {
                    try await self.rebindConnectedClient(id: id, preferredRoute: preferred)
                    return
                } catch {
                    guard !Task.isCancelled, self.reconnectGeneration == gen else { return }
                    switch classifyReconnectError(error) {
                    case .cancelled:
                        return
                    case .authRevoked:
                        self.revoke(id)
                        return
                    case .authForbidden:
                        self.error = String(localized: "Couldn't refresh: this phone is no longer allowed to see some of it.")
                        return
                    case .nonRetryable:
                        self.handle(error)
                        return
                    case .retryable:
                        guard self.foreground else { return }
                        self.connectionStalled = true
                        let wait = self.reconnectBackoff.delay(forAttempt: retryAttempt)
                        retryAttempt += 1
                        do { try await Task.sleep(for: wait) } catch { return }
                    }
                }
            }
        }
        reconnectTask = attempt
        await withTaskCancellationHandler {
            await attempt.value
        } onCancel: { attempt.cancel() }
        if reconnectTask == attempt { reconnectTask = nil }
    }

    private func rebindConnectedClient(id: String, preferredRoute: PreferredRoute?) async throws {
        guard var saved = store.desktop(id)?.connection else { throw CancellationError() }
        var throughRelay: RelayRoute?
        let trust = saved.tls
        let relay = saved.relay
        let allowHTTP = allowsHTTP
        let route = try await resolveConnectionRoute(
            origins: [saved.origin] + (saved.origins ?? []),
            hasRelay: relay != nil,
            preferred: preferredRoute,
            probeTimeout: ReconnectTimeouts.probe
        ) { route in
            let probe: SuzentClient
            switch route {
            case .direct(let origin):
                probe = try SuzentClient(backend: try Backend(origin, allowHTTP: allowHTTP), token: "", probeOnly: true, deviceTrust: trust)
            case .relay:
                guard let relay else { throw PairingError.unreachable }
                probe = try SuzentClient(relay: relay, token: "", probeOnly: true)
            }
            defer { probe.close() }
            _ = try await probe.capabilities()
        }
        switch route {
        case .direct(let origin):
            saved.origin = origin
            saved.lastRoute = .direct
        case .relay:
            throughRelay = relay
            saved.lastRoute = .relay
        }
        let candidate: SuzentClient
        if let throughRelay {
            candidate = try SuzentClient(relay: throughRelay, token: saved.hostToken)
        } else {
            candidate = try SuzentClient(backend: try Backend(saved.origin, allowHTTP: allowsHTTP), token: saved.hostToken, deviceTrust: saved.tls)
        }
        var installed = false
        do {
            let (capabilities, session) = try await withConnectionTimeout(ReconnectTimeouts.sessionCheck) {
                let caps = try await candidate.capabilities()
                let sess = try await candidate.clientSession()
                return (caps, sess)
            }
            if let expectedDeviceID = device?.deviceId, session.device.deviceId != expectedDeviceID {
                throw ClientError.invalidResponse
            }
            // Do not swap the transport underneath an active send/approval/voice call.
            while !Task.isCancelled && (busy || voice.active || approvalBusy || stopInFlight || checkingDesktopId != nil) {
                try await Task.sleep(for: .milliseconds(150))
            }
            try Task.checkCancellation()
            guard foreground, connected, !isDemo, store.activeId == id, store.desktop(id) != nil else {
                throw CancellationError()
            }
            if let updatedRelay = session.relay?.validated(allowHTTP: allowsHTTP) { saved.relay = updatedRelay }
            if let direct = session.direct { saved.follow(direct, viaRelay: throughRelay != nil) }
            try storeConnection(id, saved)
            origin = saved.origin
            if streaming {
                streamTask?.cancel()
                streaming = false
                liveParts = []
            }
            if let previousClient = client as? SuzentClient { retiredClients.append(previousClient) }
            client = candidate
            installed = true
            connectionStalled = false
            identitySupported = capabilities.identity == 1
            pqKeySupported = capabilities.pqKey == 1
            pushAlertsSupported = capabilities.supportsPushAlerts
            alertCategoriesSupported = capabilities.supportsAlertCategories
            let currentGen = generation
            try await refreshOnce(candidate, current: currentGen, poll: false)
            guard !Task.isCancelled, foreground, connected, generation == currentGen else { return }
            if let chat = selected, chat.isRunning == true, !streaming {
                observe(chat.id, client: candidate)
            }
            resumeNode()
            if throughRelay != nil { startDirectUpgrade(id, saved, candidate) }
        } catch {
            if !installed { candidate.close() }
            throw error
        }
    }

    /// A switch to another desktop may have cancelled this attempt and taken over; the newer attempt keeps the busy state.
    private func releaseReconnect(_ attempt: Task<Void, Never>) {
        guard reconnectTask == attempt else { return }
        busy = false; reconnecting = false; reconnectStatus = nil; reconnectStage = 0; reconnectTask = nil
    }

    /// Probes the target with the reconnect timeouts and keeps the current desktop if it cannot be reached.
    func switchDesktop(_ id: String) async {
        guard !isDemo, let target = store.desktop(id) else { return }
        if connected && id == store.activeId { return }
        let idle = !connected
        reconnectDebounceTask?.cancel()
        reconnectDebounceTask = nil
        reconnectGeneration += 1
        if idle, reconnecting, let pending = reconnectTask {
            guard checkingDesktopId != id else { return }
            // Nothing open to protect: abandon the attempt in progress and try this desktop instead.
            pending.cancel()
            await pending.value
            // A later tap may already have taken over while this one waited.
            guard !connected, reconnectTask == nil || reconnectTask == pending else { return }
        } else {
            if let pending = reconnectTask {
                pending.cancel()
                await pending.value
            }
            guard checkingDesktopId == nil, !busy else { return }
        }
        checkingDesktopId = id
        if idle { busy = true; reconnecting = true }
        error = nil
        let attempt = Task {
            do {
                try await withConnectionTimeout(ReconnectTimeouts.activate) { try await self.activate(id, target.connection) }
            } catch {
                guard !Task.isCancelled else { return }
                if case ClientError.http(401) = error {
                    forgetDesktop(id, reconnectNext: false)
                    self.error = String(localized: "Access to \(target.name) was revoked or expired. Pair it again.")
                } else { self.error = String(localized: "Couldn't reach \(target.name)") }
            }
        }
        reconnectTask = attempt
        await withTaskCancellationHandler {
            await attempt.value
        } onCancel: { attempt.cancel() }
        guard reconnectTask == attempt else {
            if checkingDesktopId == id { checkingDesktopId = nil }
            return
        }
        checkingDesktopId = nil
        if idle { releaseReconnect(attempt) } else { reconnectTask = nil }
    }

    func cancelReconnect() {
        reconnectGeneration += 1
        reconnectDebounceTask?.cancel()
        reconnectDebounceTask = nil
        reconnectTask?.cancel()
    }

    private func handle(_ failure: Error) {
        if case ClientError.http(401) = failure { revoke(store.activeId) }
        else { error = failure.localizedDescription }
    }

    private func revoke(_ id: String?) {
        if isDemo { exitDemo() } else if let id { forgetDesktop(id) }
        error = String(localized: "Access was revoked or expired. Pair this phone again.")
    }

    func watchNavigation() async {
        while !Task.isCancelled && connected {
            if foreground && !busy && reconnectTask == nil {
                await refresh(poll: true)
            }
            do { try await Task.sleep(for: .seconds(10)) } catch { return }
        }
    }

    /// Syncs the open session; retryable network/5xx errors mark the connection stalled and hand off
    /// to foreground recovery with exponential backoff, while 401/403 and other 4xx stop immediately.
    func refresh(poll: Bool = false, quiet: Bool? = nil) async {
        guard let client else { return }
        let current = generation
        do {
            try await refreshOnce(client, current: current, poll: poll)
            if generation == current { connectionStalled = false }
        } catch {
            guard generation == current, !Task.isCancelled else { return }
            switch classifyReconnectError(error) {
            case .cancelled:
                return
            case .authRevoked:
                revoke(store.activeId)
            case .authForbidden:
                self.error = String(localized: "Couldn't refresh: this phone is no longer allowed to see some of it.")
            case .nonRetryable:
                handle(error)
            case .retryable:
                connectionStalled = true
                if !(quiet ?? poll) {
                    self.error = String(localized: "Can't reach your computer right now. Suzent keeps trying in the background.")
                }
                if foreground && !isDemo, let id = store.activeId, reconnectTask == nil {
                    Task { [weak self] in await self?.recoverConnectedSession(id: id) }
                }
            }
        }
    }

    private func refreshOnce(_ client: any MobileClient, current: UUID, poll: Bool) async throws {
        let session = try await client.clientSession()
        let scopeChanged = device?.permissions.allChats != session.device.permissions.allChats || device?.permissions.chatIds != session.device.permissions.chatIds
        guard current == generation else { return }
        if scopeChanged { mailbox = .empty; mailboxLoading = false; mailboxOffset = 0; mailboxRevision = UUID(); mailboxPayloads = [:] }
        mailboxSupported = session.mailbox == 1
        mailboxUnreadSupported = session.supportsMailboxUnread
        mailboxItemSupported = session.supportsMailboxItem
        if !mailboxSupported { mailbox = .empty; mailboxUnreadCount = 0 }
        else if let unread = session.mailboxUnreadCount { mailboxUnreadCount = unread }
        let shouldSyncMailbox = mailboxSupported && (mailboxVisible || session.mailboxUnreadCount == nil)
        async let mailboxSync: Void = shouldSyncMailbox ? refreshMailbox() : ()
        async let navSync: Void = refreshNavigation(client, poll: poll && !scopeChanged)
        async let taskListSync: [ScheduledTask] = session.supportsScheduledTasks ? client.scheduledTasks() : []
        // The board only reorders chats the list already has, so a failed fetch keeps the last one.
        async let boardSync: RegentBoard? = session.supportsChatStates ? try? client.regentBoard() : RegentBoard()
        _ = await mailboxSync
        try await navSync
        let taskList = try await taskListSync
        let boardRows = await boardSync
        guard generation == current else { return }
        boardSupported = session.supportsChatStates
        // A narrowed scope must not keep showing withdrawn chats from the last board.
        if let boardRows { regentBoard = boardRows } else if scopeChanged { regentBoard = RegentBoard() }
        device = session.device
        attachmentsSupported = session.supportsAttachments
        voiceSupported = session.voice == 1
        voiceNewChatSupported = session.supportsVoiceNewChat
        overviewSupported = session.supportsChatOverview
        surfacesSupported = session.supportsSurfaces
        steerSupported = session.supportsSteer
        toolDetailSupported = session.supportsToolDetail
        artifactsSupported = session.supportsArtifacts
        artifactThumbsSupported = session.supportsArtifactThumbs
        nodeAutomatic = session.supportsPhoneNode
        resumeNode()
        scheduledTasks = taskList
        if !isDemo, let id = store.activeId {
            rememberDesktopKey(id, session)
            // Picks up the computer's answer to a join request, and later name, device and permission changes.
            let identityDue = !poll || identityStatus == "pending" || Date().timeIntervalSince(identitySyncedAt) >= 60
            if identityDue, let client = client as? SuzentClient {
                syncIdentity(client, desktopID: id, deviceID: session.device.deviceId)
            }
        }
        if !isDemo, let id = store.activeId, let name = session.desktopName, store.active?.name != name {
            var next = store
            next.rename(id, to: name)
            if (try? CredentialStore.save(next)) != nil { store = next }
        }
        if let id = selected?.id, !id.isEmpty, !streaming {
            let shown = selected
            let unseen = chats.contains { $0.id == id && ($0.unreadCount ?? 0) > 0 }
            if poll, let shown, !shown.isRegent, !unseen, fetchedWithin(id, seconds: 60) {
                if let status = try await client.chatStatuses([id]).first, status.isRunning == shown.isRunning {
                    guard generation == current, selected?.id == id, !streaming else { return }
                    seedSpeechOnNextRefresh = false
                    var updated = shown
                    if !status.title.isEmpty { updated.title = status.title }
                    updated.pinned = status.pinned
                    selected = updated
                    if chatVisible, foreground { await clearUnread(id, client: client) }
                    if status.isRunning == true { observe(id, client: client) }
                    return
                }
            }
            let fetched = try await fetchChat(client, id: id, includeModels: !poll && (shown?.models ?? []).isEmpty)
            guard generation == current, selected?.id == id, !streaming else { return }
            switch fetched {
            case .notModified:
                seedSpeechOnNextRefresh = false
                if chatVisible, foreground { await clearUnread(id, client: client) }
                if shown?.isRunning == true { observe(id, client: client) }
            case .updated(let rawChat, let etag, _):
                let chat = applyFetchedChat(existing: shown, chat: rawChat, etag: etag)
                selected = chat
                handleSpeechTranscript(chatID: id, saved: chat, allowAutoplay: poll)
                transcriptVersion += 1
                if chatVisible, foreground { await clearUnread(id, client: client) }
                if chat.isRegent && regentVisible && (chat.regent?.unread ?? 0) > 0 { try await client.markRead(id) }
                if current == generation && selected?.id == id && chat.isRunning == true { observe(id, client: client) }
            }
        } else if selected?.id.isEmpty != false {
            seedSpeechOnNextRefresh = false
        }
    }

    private func resolveMailboxChats(for page: MailboxPage, client: any MobileClient) async throws -> [String: Chat] {
        if let inlined = page.chats {
            return Dictionary(inlined.map { ($0.id, $0) }, uniquingKeysWith: { _, latest in latest })
        }
        let ids = Array(Set(page.items.compactMap(\.chatId)))
        let targets = try await client.chatStatuses(ids)
        return Dictionary(targets.map { ($0.id, $0) }, uniquingKeysWith: { _, latest in latest })
    }

    func refreshMailbox() async {
        guard let client, mailboxSupported, !mailboxBusy, !mailboxLoading else { return }
        let current = generation
        let revision = UUID()
        mailboxRevision = revision
        mailboxLoading = true
        defer { if mailboxRevision == revision { mailboxLoading = false } }
        do {
            let category = mailboxCategory
            let page = try await client.mailboxPage(category: category, offset: 0)
            let targets = try await resolveMailboxChats(for: page, client: client)
            guard current == generation, revision == mailboxRevision else { return }
            let merged: MailboxPage
            if mailboxOffset > 0 && !mailbox.items.isEmpty && category == mailboxCategory {
                merged = mergeMailboxRefresh(mailbox, with: page)
                mailboxOffset = merged.items.count > page.items.count ? merged.items.count : 0
            } else {
                merged = page
                mailboxOffset = 0
            }
            mailbox = merged
            mailboxUnreadCount = merged.unread
            mailboxChats = mailboxChats.merging(targets) { _, latest in latest }
            mailboxError = nil
        } catch {
            guard current == generation, revision == mailboxRevision else { return }
            mailboxError = String(localized: "Could not sync inbox. Pull to refresh and try again.")
            if case ClientError.http(401) = error { handle(error) }
        }
    }

    func loadMoreMailbox() async {
        guard let client, mailboxSupported, !mailboxBusy, !mailboxLoading, mailbox.hasMore else { return }
        let current = generation
        let revision = UUID()
        mailboxRevision = revision
        mailboxLoading = true
        defer { if mailboxRevision == revision { mailboxLoading = false } }
        let nextOffset = mailbox.items.count
        do {
            let category = mailboxCategory
            let page = try await client.mailboxPage(category: category, offset: nextOffset)
            let targets: [String: Chat]
            if let inlined = page.chats {
                targets = Dictionary(inlined.map { ($0.id, $0) }, uniquingKeysWith: { _, latest in latest })
            } else {
                let missing = Array(Set(page.items.compactMap(\.chatId)).subtracting(mailboxChats.keys))
                let fetched = try await client.chatStatuses(missing)
                targets = Dictionary(fetched.map { ($0.id, $0) }, uniquingKeysWith: { _, latest in latest })
            }
            guard current == generation, revision == mailboxRevision else { return }
            mailbox = mergeMailboxPage(mailbox, appending: page)
            mailboxUnreadCount = mailbox.unread
            mailboxOffset = mailbox.items.count
            mailboxChats = mailboxChats.merging(targets) { _, latest in latest }
            mailboxError = nil
        } catch {
            guard current == generation, revision == mailboxRevision else { return }
            mailboxError = String(localized: "Could not sync inbox. Pull to refresh and try again.")
            if case ClientError.http(401) = error { handle(error) }
        }
    }

    func loadMailboxPayload(_ item: MailboxItem) async -> String? {
        if !item.needsPayloadFetch { return item.payload }
        if let cached = mailboxPayloads[item.id] { return cached }
        guard let client, mailboxItemSupported else { return item.payload }
        do {
            let full = try await client.mailboxItemPayload(item.id)
            mailboxPayloads[item.id] = full
            return full
        } catch {
            return nil
        }
    }

    func changeMailbox(category: String? = nil, offset: Int = 0) async {
        mailboxRevision = UUID(); mailboxLoading = false
        if let category { mailboxCategory = category }
        mailboxOffset = max(0, offset)
        mailbox = .empty
        await refreshMailbox()
    }

    func unreadMailbox(_ ids: [Int]) async {
        guard let client, mailboxSupported, mailboxUnreadSupported, !mailboxBusy, !ids.isEmpty else { return }
        let current = generation
        mailboxRevision = UUID()
        mailboxLoading = false
        let mutation = UUID()
        mailboxMutation = mutation
        mailboxBusy = true
        let previous = mailbox
        let previousUnread = mailboxUnreadCount
        let targetSet = Set(ids)
        let newlyUnread = mailbox.items.filter { targetSet.contains($0.id) && $0.status == "notified" && $0.readAt != nil }.count
        let optimisticItems = mailbox.items.map { item in
            targetSet.contains(item.id) && item.status == "notified" ? item.withReadAt(nil) : item
        }
        let optimisticUnread = mailboxUnreadCount + newlyUnread
        mailbox = MailboxPage(items: optimisticItems, unread: optimisticUnread, hasMore: mailbox.hasMore, chats: mailbox.chats)
        mailboxUnreadCount = optimisticUnread
        defer { if mailboxMutation == mutation { mailboxBusy = false } }
        do {
            var serverUnread: Int?
            for start in stride(from: 0, to: ids.count, by: 100) {
                guard current == generation, mailboxMutation == mutation else { return }
                if let count = try await client.unreadMailbox(ids: Array(ids.dropFirst(start).prefix(100))) {
                    serverUnread = count
                }
            }
            guard current == generation, mailboxMutation == mutation else { return }
            if let serverUnread {
                mailbox = MailboxPage(items: mailbox.items, unread: serverUnread, hasMore: mailbox.hasMore, chats: mailbox.chats)
                mailboxUnreadCount = serverUnread
            }
            mailboxError = nil
        } catch {
            guard current == generation, mailboxMutation == mutation else { return }
            mailbox = previous
            mailboxUnreadCount = previousUnread
            mailboxError = String(localized: "Could not mark inbox messages unread. Please try again.")
            if case ClientError.http(401) = error { handle(error) }
        }
    }

    /// Hides a thread on this phone only and marks it read; the desktop keeps it. Undo stays offered for four seconds.
    func archiveMailbox(_ thread: MailboxThread) async {
        let undo = MailboxUndo(latest: thread.latest.id, unread: thread.unreadIds)
        mailboxArchived.insert(undo.latest)
        saveMailboxArchive()
        mailboxUndo = undo
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(UIAccessibility.isVoiceOverRunning ? 10 : 4))
            if self?.mailboxUndo?.token == undo.token { self?.mailboxUndo = nil }
        }
        guard !undo.unread.isEmpty, await awaitMailboxIdle(), mailboxArchived.contains(undo.latest) else { return }
        await readMailbox(undo.unread)
    }

    func undoMailboxArchive() async {
        guard let undo = mailboxUndo else { return }
        mailboxUndo = nil
        mailboxArchived.remove(undo.latest)
        saveMailboxArchive()
        guard !undo.unread.isEmpty, mailboxUnreadSupported, await awaitMailboxIdle() else { return }
        await unreadMailbox(undo.unread)
    }

    /// Archive and undo queue behind a running read or unread, which would otherwise drop them at its busy guard.
    private func awaitMailboxIdle() async -> Bool {
        let current = generation
        while mailboxBusy && current == generation { try? await Task.sleep(for: .milliseconds(50)) }
        return current == generation
    }

    private var mailboxArchiveKey: String { "suzent.mailboxArchived.\(origin)" }

    private func loadMailboxArchive() {
        mailboxArchived = Set(UserDefaults.standard.array(forKey: mailboxArchiveKey) as? [Int] ?? [])
    }

    private func saveMailboxArchive() {
        UserDefaults.standard.set(Array(mailboxArchived.sorted().suffix(500)), forKey: mailboxArchiveKey)
    }

    func readMailbox(_ ids: [Int]? = nil) async {
        guard let client, mailboxSupported, !mailboxBusy else { return }
        let current = generation
        mailboxRevision = UUID()
        mailboxLoading = false
        let mutation = UUID()
        mailboxMutation = mutation
        mailboxBusy = true
        let previous = mailbox
        let previousUnread = mailboxUnreadCount
        let stamp = ISO8601DateFormatter().string(from: Date())
        let optimisticItems: [MailboxItem]
        let optimisticUnread: Int
        if let ids {
            let targetSet = Set(ids)
            let markedCount = mailbox.items.filter { targetSet.contains($0.id) && $0.unread }.count
            optimisticItems = mailbox.items.map { item in
                targetSet.contains(item.id) && item.unread ? item.withReadAt(stamp) : item
            }
            optimisticUnread = max(0, mailboxUnreadCount - markedCount)
        } else {
            optimisticItems = mailbox.items.map { item in item.unread ? item.withReadAt(stamp) : item }
            optimisticUnread = 0
        }
        mailbox = MailboxPage(items: optimisticItems, unread: optimisticUnread, hasMore: mailbox.hasMore, chats: mailbox.chats)
        mailboxUnreadCount = optimisticUnread
        defer { if mailboxMutation == mutation { mailboxBusy = false } }
        do {
            var serverUnread: Int?
            if let ids {
                for start in stride(from: 0, to: ids.count, by: 100) {
                    guard current == generation, mailboxMutation == mutation else { return }
                    if let count = try await client.readMailbox(ids: Array(ids.dropFirst(start).prefix(100)), all: false) {
                        serverUnread = count
                    }
                }
            } else {
                serverUnread = try await client.readMailbox(ids: nil, all: true)
            }
            guard current == generation, mailboxMutation == mutation else { return }
            if let serverUnread {
                mailbox = MailboxPage(items: mailbox.items, unread: serverUnread, hasMore: mailbox.hasMore, chats: mailbox.chats)
                mailboxUnreadCount = serverUnread
            }
            mailboxError = nil
        } catch {
            guard current == generation, mailboxMutation == mutation else { return }
            mailbox = previous
            mailboxUnreadCount = previousUnread
            mailboxError = String(localized: "Could not mark inbox messages read. Please try again.")
            if case ClientError.http(401) = error { handle(error) }
        }
    }

    func manageChat(_ chat: Chat, action: String, value: String? = nil) async {
        guard let client, !busy, device?.permissions.manageChats == true else { return }
        busy = true
        defer { busy = false }
        let current = generation
        do {
            try await client.manageChat(chat.id, action: action, value: value)
            guard generation == current else { return }
            if action == "delete" {
                drafts.removeValue(forKey: chat.id)
                if let desktopID = cacheDesktopID { chatCache.remove(desktopID: desktopID, chatID: chat.id) }
                suspendedChats.removeAll { $0.chat.id == chat.id }
                prepared.removeAll { $0.id == chat.id }
                queues.of(chat.id).flatMap(\.attachments).forEach { try? FileManager.default.removeItem(at: $0.url) }
                queues.clear(chat.id)
                chats.removeAll { $0.id == chat.id }
                if selected?.id == chat.id {
                    streamTask?.cancel()
                    speech.reset(chatID: nil)
                    selected = nil
                    streaming = false
                    activityBuffer = nil
                    liveCitationSources = []
                    liveParts = []; pendingApprovals = []; draft = ""; discardAttachments()
                }
            }
            try await refreshNavigation(client, poll: false)
            guard generation == current else { return }
            if boardSupported, let rows = try? await client.regentBoard(), generation == current { regentBoard = rows }
            let listing = chats
            if action == "pin", listing.contains(where: { $0.id == chat.id && $0.pinned == true }) { pinnedVersion += 1 }
            if let updated = listing.first(where: { $0.id == selected?.id }) {
                selected?.title = updated.title
                selected?.projectId = updated.projectId
                selected?.projectName = updated.projectName
                selected?.pinned = updated.pinned
            }
        } catch { if generation == current { handle(error) } }
    }

    /// Resolves a board chat for the user, or reopens it. The row moves at once and goes back if the desktop refuses.
    func resolveBoardChat(_ chatID: String, resolved: Bool) async {
        guard let client, device?.permissions.manageChats == true,
              let index = board.firstIndex(where: { $0.chatId == chatID }) else { return }
        let previous = board
        let row = board[index]
        regentBoard.chats[index] = ChatBoardRow(chatId: row.chatId, title: row.title, projectId: row.projectId, projectName: row.projectName,
                                    state: resolved ? .resolved : .idle, summary: row.summary, lastActiveAt: row.lastActiveAt,
                                    openTasks: row.openTasks, doneTasks: row.doneTasks)
        let current = generation
        do {
            try await client.manageChat(chatID, action: resolved ? "resolve" : "reopen", value: nil)
            let rows = try await client.regentBoard()
            guard generation == current else { return }
            regentBoard = rows
        } catch {
            guard generation == current else { return }
            regentBoard.chats = previous
            handle(error)
        }
    }

    private struct SuspendedChat {
        let chat: Chat
        let parts: [MessagePart]
        let sources: [CitationSource]
        let activity: LiveActivityAccumulator?
        let approvals: [ApprovalRequest]
    }
    @ObservationIgnored private var suspendedChats: [SuspendedChat] = []
    @ObservationIgnored private var activityBuffer: LiveActivityAccumulator?

    private struct Prepared {
        let id: String
        let source: [ChatMessage]
        let offset: Int
        let tools: Set<String>
        let live: Bool
        let rows: [DisplayMessage]
    }
    @ObservationIgnored private var prepared: [Prepared] = []
    let markdownCache = ChatMarkdownCache()

    func cachedRows(_ chat: Chat, tools: Set<String>, live: Bool) -> [DisplayMessage]? {
        prepared.first {
            $0.id == chat.id && $0.offset == (chat.messageOffset ?? 0) && $0.live == live &&
                $0.tools == tools && $0.source == (chat.messages ?? [])
        }?.rows
    }

    func rememberRows(_ rows: [DisplayMessage], chat: Chat, tools: Set<String>, live: Bool) {
        guard selected?.id == chat.id else { return }
        prepared.removeAll { $0.id == chat.id }
        prepared.append(Prepared(id: chat.id, source: chat.messages ?? [], offset: chat.messageOffset ?? 0,
                                 tools: tools, live: live, rows: rows))
        if prepared.count > 8 { prepared.removeFirst() }
    }

    private func clearSwitchCache() {
        prepared = []
        markdownCache.clear()
        suspendedChats = []
        activityBuffer = nil
        liveCitationSources = []
        checkingApprovals = false
    }

    private func suspendChat() {
        if let chat = selected, !chat.id.isEmpty, !liveParts.isEmpty || !pendingApprovals.isEmpty {
            suspendedChats.append(SuspendedChat(chat: chat, parts: liveParts, sources: liveCitationSources,
                                                activity: activityBuffer, approvals: pendingApprovals))
            if suspendedChats.count > 4 { suspendedChats.removeFirst() }
        }
        activityBuffer = nil
        liveCitationSources = []
        approvalBusy = false
        approvalChoices = [:]
        checkingApprovals = false
    }

    private func reconcileActivity(_ chat: Chat, client: any MobileClient) {
        if chat.isRunning == true { observe(chat.id, client: client) }
        else if !streaming {
            liveParts = []
            liveCitationSources = []
            activityBuffer = nil
        }
    }

    func open(_ chat: Chat) async {
        guard let client, !busy else { return }
        openingRequest?.cancel()
        olderMessagesTask?.cancel()
        loadingOlderMessages = false
        voice.stop()
        speech.reset(chatID: chat.id)
        seedSpeechOnNextRefresh = false
        if let id = selected?.id { drafts[id] = draft }
        suspendChat()
        let resume = suspendedChats.firstIndex { $0.chat.id == chat.id }.map { suspendedChats.remove(at: $0) }
        generation = UUID()
        streamTask?.cancel()
        streaming = false
        pendingApprovals = resume?.approvals ?? []
        checkingApprovals = !pendingApprovals.isEmpty
        decidedApprovalIds = []
        approvalEpoch += 1
        if chat.id != selected?.id { discardAttachments() }
        let desktopID = cacheDesktopID
        let memCached = desktopID.flatMap { chatCache.getMemory(desktopID: $0, chatID: chat.id) }
        var instant: Chat?
        var cachedEtag: String?
        if var cached = memCached?.chat {
            if !chat.title.isEmpty { cached.title = chat.title }
            if let pinned = chat.pinned { cached.pinned = pinned }
            if chat.isRunning == true { cached.isRunning = true }
            instant = cached
            cachedEtag = memCached?.etag
        } else if let resume {
            instant = resume.chat
        } else if selected?.id == chat.id, !(selected?.messages ?? []).isEmpty {
            instant = selected
        }
        selected = instant ?? chat
        if let instant { speech.seedMessages(instant.messages ?? []) }
        var hadCachedContent = instant != nil
        openingChatID = hadCachedContent ? nil : chat.id
        if hadCachedContent {
            transcriptVersion += 1
            openedVersion += 1
        }
        selectedModel = UserDefaults.standard.string(forKey: "suzent.chatModel.\(origin).\(chat.id)")
        draft = drafts[chat.id] ?? ""
        liveParts = resume?.parts ?? []
        liveCitationSources = resume?.sources ?? []
        activityBuffer = resume?.activity
        let current = generation
        let needsModelOptions = selectedModel != nil
        defer { if current == generation { openingChatID = nil; openingRequest = nil } }
        do {
            if !hadCachedContent, let desktopID {
                let cache = chatCache
                let chatID = chat.id
                let diskCached = await Task.detached(priority: .userInitiated) {
                    cache.getDisk(desktopID: desktopID, chatID: chatID)
                }.value
                guard current == generation, selected?.id == chat.id, !Task.isCancelled else { return }
                if let diskCached {
                    var hydrated = diskCached.chat
                    if !chat.title.isEmpty { hydrated.title = chat.title }
                    if let pinned = chat.pinned { hydrated.pinned = pinned }
                    if chat.isRunning == true { hydrated.isRunning = true }
                    cachedEtag = diskCached.etag
                    selected = hydrated
                    speech.seedMessages(hydrated.messages ?? [])
                    hadCachedContent = true
                    openingChatID = nil
                    transcriptVersion += 1
                    openedVersion += 1
                }
            }
            let etagForRequest = cachedEtag
            let request = Task<ChatFetch, Error> {
                try await self.fetchChat(client, id: chat.id, includeModels: needsModelOptions, ifNoneMatch: etagForRequest)
            }
            openingRequest = request
            let fetched = try await withTaskCancellationHandler {
                try await request.value
            } onCancel: {
                request.cancel()
            }
            guard current == generation, selected?.id == chat.id else { return }
            switch fetched {
            case .notModified:
                openingChatID = nil
                guard let shown = selected else { return }
                reconcileActivity(shown, client: client)
                if shown.isRegent { try await client.markRead(shown.id) } else { await clearUnread(shown.id, client: client) }
                guard current == generation, selected?.id == shown.id else { return }
                syncRunning(shown)
            case .updated(let rawChat, let etag, _):
                let saved = applyFetchedChat(existing: selected, chat: rawChat, etag: etag)
                selected = saved
                speech.seedMessages(saved.messages ?? [])
                restoreModel(saved)
                openingChatID = nil
                transcriptVersion += 1
                if !hadCachedContent { openedVersion += 1 }
                reconcileActivity(saved, client: client)
                if saved.isRegent { try await client.markRead(saved.id) } else { await clearUnread(saved.id, client: client) }
                guard current == generation, selected?.id == saved.id else { return }
                syncRunning(saved)
            }
        } catch { if current == generation { handle(error) } }
    }

    func loadOlderMessages() {
        guard let client, let currentChat = selected, !currentChat.id.isEmpty,
              currentChat.hasOlderMessages, !loadingOlderMessages, !busy else { return }
        let currentGeneration = generation
        let requestedChatID = currentChat.id
        let requestedBefore = currentChat.messageOffset ?? 0
        guard requestedBefore > 0 else { return }
        loadingOlderMessages = true
        olderMessagesTask = Task { [weak self] in
            guard let self else { return }
            defer { if self.generation == currentGeneration { self.loadingOlderMessages = false } }
            do {
                let result = try await client.fetchChat(
                    requestedChatID,
                    includeModels: false,
                    limit: Self.olderMessageLimit,
                    before: requestedBefore,
                    ifNoneMatch: nil
                )
                guard !Task.isCancelled, self.generation == currentGeneration else { return }
                if case .updated(let older, _, _) = result,
                   let latest = self.selected,
                   latest.id == requestedChatID,
                   (latest.messageOffset ?? 0) == requestedBefore {
                    let merged = prependOlderMessages(current: latest, older: older)
                    self.speech.seedMessages(older.messages ?? [])
                    self.selected = merged
                    self.transcriptVersion += 1
                    if let desktopID = self.cacheDesktopID {
                        let existingEtag = self.chatCache.getMemory(desktopID: desktopID, chatID: requestedChatID)?.etag
                        self.chatCache.putMemory(desktopID: desktopID, chatID: requestedChatID, chat: merged, etag: existingEtag)
                    }
                }
            } catch is CancellationError {
            } catch {
                if self.generation == currentGeneration { self.handle(error) }
            }
        }
    }

    func messageAction(_ message: DisplayMessage, action: String, text: String? = nil) async {
        guard let client, let id = selected?.id, !id.isEmpty, !busy, !streaming else { return }
        busy = true
        defer { busy = false }
        do {
            let target = try await client.messageAction(id, index: message.messageIndex, action: action, text: text, model: selectedModel)
            if let desktopID = cacheDesktopID { chatCache.remove(desktopID: desktopID, chatID: target) }
            let fetched = try await client.fetchChat(target, includeModels: false, limit: Self.initialMessageLimit, before: nil, ifNoneMatch: nil)
            let chat: Chat
            if case .updated(let updated, let etag, _) = fetched {
                chat = applyFetchedChat(existing: nil, chat: updated, etag: etag)
            } else {
                chat = try await client.chat(target, includeModels: false)
            }
            busy = false
            await open(chat)
            await refresh()
        } catch { handle(error) }
    }

    func loadModelCatalog(refresh: Bool = false, toggling modelID: String? = nil) async {
        guard let client, !isDemo, !modelCatalogBusy || modelCatalogGeneration != generation else { return }
        let current = generation
        if modelCatalogGeneration != current { modelCatalog = nil }
        modelCatalogBusy = true
        modelCatalogGeneration = current
        modelCatalogError = nil
        defer { if generation == current { modelCatalogBusy = false } }
        do {
            let catalog: ModelCatalog
            if let modelID {
                catalog = try await client.starModel(modelID, starred: !(modelCatalog?.starredModels.contains(modelID) ?? false))
            } else {
                catalog = try await client.modelCatalog(refresh: refresh)
            }
            guard generation == current, !Task.isCancelled else { return }
            modelCatalog = catalog
            if let selectedModel, !catalog.models.contains(selectedModel) { selectModel(nil) }
            if selected?.model != nil { selected?.models = catalog.models }
        } catch is CancellationError {
        } catch ClientError.http(let code) where code == 404 || code == 405 {
            if generation == current { modelCatalog = nil }
        } catch {
            guard generation == current else { return }
            modelCatalogError = String(localized: "Could not update models. Try again.")
            if case ClientError.http(401) = error { handle(error) }
        }
    }

    func selectModel(_ model: String?) {
        selectedModel = model
        UserDefaults.standard.set(model, forKey: "suzent.lastModel.\(origin)")
        if let id = selected?.id, !id.isEmpty {
            UserDefaults.standard.set(model, forKey: "suzent.chatModel.\(origin).\(id)")
        }
    }

    private func restoreModel(_ chat: Chat) {
        let key = chat.id.isEmpty ? "suzent.lastModel.\(origin)" : "suzent.chatModel.\(origin).\(chat.id)"
        let remembered = UserDefaults.standard.string(forKey: key)
        selectedModel = remembered.flatMap { (chat.models ?? []).contains($0) ? $0 : nil }
        // Once the backend acknowledges a pending choice, let future desktop changes win.
        if !chat.id.isEmpty, remembered == chat.model || selectedModel == nil {
            UserDefaults.standard.removeObject(forKey: key)
            selectedModel = nil
        }
    }

    func createChat(projectID: String? = nil) async {
        guard let client, device?.permissions.createChats == true, !busy else { return }
        voice.stop()
        let current = generation
        seedSpeechOnNextRefresh = false
        busy = true
        defer { busy = false }
        do {
            if let id = selected?.id { drafts[id] = draft }
            var chat = try await client.composer()
            guard generation == current else { return }
            if let projectID {
                chat.projectId = projectID
                chat.projectName = projects.first { $0.id == projectID }?.name
            }
            suspendChat()
            generation = UUID()
            streamTask?.cancel()
            streamTask = nil
            streaming = false
            pendingApprovals = []; approvalChoices = [:]
            decidedApprovalIds = []; approvalEpoch += 1
            liveParts = []
            speech.reset(chatID: nil)
            selected = chat
            restoreModel(chat)
            draft = ""
            discardAttachments()
        } catch { handle(error) }
    }

    func stage(_ load: @escaping @Sendable () async throws -> [PendingAttachment]) async {
        guard !busy else { return }
        do {
            let staged = try await load()
            let room = max(0, maxAttachments - attachments.count)
            attachments += staged.prefix(room)
            staged.dropFirst(room).forEach { try? FileManager.default.removeItem(at: $0.url) }
            if staged.count > room { error = String(localized: "You can attach up to \(maxAttachments) items per message.") }
        } catch {
            self.error = String(localized: "That item could not be read. Try attaching it again.")
        }
    }

    func removeAttachment(_ attachment: PendingAttachment) {
        attachments.removeAll { $0.id == attachment.id }
        try? FileManager.default.removeItem(at: attachment.url)
    }

    private func discardAttachments() {
        attachments.forEach { try? FileManager.default.removeItem(at: $0.url) }
        attachments = []
    }

    private func discardQueues() {
        queues.attachments.forEach { try? FileManager.default.removeItem(at: $0.url) }
        queues = MessageQueues()
    }

    func send() async {
        _ = await submit(draft.trimmingCharacters(in: .whitespacesAndNewlines), outgoing: attachments, fromDraft: true)
    }

    func sendPrompt(_ text: String) async {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        _ = await submit(trimmed, outgoing: [], fromDraft: false)
    }

    var queued: [QueuedMessage] { queues.of(selected?.id) }
    /// Whether typed text can redirect the running turn here, rather than only wait in the queue.
    var redirectSupported: Bool { steerSupported && device?.permissions.stop == true }

    /// Holds the composer's message until this conversation's running turn ends.
    func queue() {
        guard let id = selected?.id, !id.isEmpty, !busy, device?.permissions.send == true else { return }
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty || !attachments.isEmpty else { return }
        queues.add(QueuedMessage(text: text, attachments: attachments), to: id)
        attachments = []
        draft = ""; drafts[id] = nil
    }

    func removeQueued(_ item: QueuedMessage) {
        guard let id = selected?.id else { return }
        item.attachments.forEach { try? FileManager.default.removeItem(at: $0.url) }
        queues.remove(item.id, from: id)
    }

    func clearQueued() {
        guard let id = selected?.id else { return }
        queued.flatMap(\.attachments).forEach { try? FileManager.default.removeItem(at: $0.url) }
        queues.clear(id)
    }

    /// Redirects the running turn with the composer's text, like Enter mid-turn on desktop; attachments stay put.
    func redirect() async {
        _ = await steer(draft.trimmingCharacters(in: .whitespacesAndNewlines), fromDraft: true)
    }

    /// Pulls one message out of line and redirects with it now; its attachments go back to the composer.
    func redirectQueued(_ item: QueuedMessage) async {
        guard let id = selected?.id, !busy, !item.text.isEmpty, queued.contains(item) else { return }
        // Its attachments must fit beside the composer's, or one set would be dropped.
        guard item.attachments.count + attachments.count <= maxAttachments else {
            error = String(localized: "You can attach up to \(maxAttachments) items per message."); return
        }
        queues.remove(item.id, from: id)
        attachments = item.attachments + attachments
        if !(await steer(item.text, fromDraft: false)) { restore(QueuedMessage(text: item.text)) }
    }

    /// Sends the next queued message once this conversation is idle; called whenever that may have changed.
    /// The send runs in a task the model owns: the view's trigger is cancelled by the very state changes the send makes.
    func releaseQueued() {
        guard let chat = selected, let next = queues.of(chat.id).first else { return }
        guard !releasing, !busy, !streaming, chat.isRunning != true, pendingApprovals.isEmpty, !approvalBusy, foreground else { return }
        queues.remove(next.id, from: chat.id)
        releasing = true
        Task {
            defer { releasing = false }
            if !(await submit(next.text, outgoing: next.attachments, fromDraft: false)) { restore(next) }
        }
    }

    // A message that could not go out returns to the composer, never back into the queue, so a failing
    // desktop is not retried in a loop and nothing typed is lost.
    private func restore(_ item: QueuedMessage) {
        draft = [item.text, draft].filter { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }.joined(separator: "\n\n")
        // Never truncated: a composer over the limit is refused on send, and the person chooses what to drop.
        attachments = item.attachments + attachments
    }

    private func steer(_ text: String, fromDraft: Bool) async -> Bool {
        guard let client, redirectSupported, device?.permissions.send == true, let id = selected?.id, !id.isEmpty,
              !busy, !text.isEmpty else { return false }
        busy = true
        error = nil
        defer { busy = false }
        let current = generation
        do {
            try await client.steer(text, chatID: id, model: selectedModel)
            guard generation == current else { return true }
            if fromDraft { draft = ""; drafts[id] = nil }
            sentVersion += 1
            // The interrupted turn's stream is retired so its partial reply stays on screen and the redirect streams fresh.
            let watching = streaming
            let previous = streamTask
            previous?.cancel()
            await previous?.value
            guard generation == current, selected?.id == id else { return true }
            streaming = false
            let partial = watching ? interruptedReply(liveParts, model: selectedModel ?? selected?.model) : nil
            liveParts = []
            if var chat = selected {
                chat.messages = (chat.messages ?? []) + [partial].compactMap { $0 } + [ChatMessage(role: "user", content: text)]
                chat.isRunning = true
                selected = chat
                transcriptVersion += 1
                if let desktopID = cacheDesktopID { chatCache.putMemory(desktopID: desktopID, chatID: id, chat: chat, etag: nil) }
                syncRunning(chat)
            }
            if foreground { observe(id, client: client, attaching: false) }
            return true
        } catch {
            if case ClientError.http(401) = error { handle(error) }
            else { self.error = String(localized: "Send could not be confirmed. Check the conversation before trying again.") }
            return false
        }
    }

    /// A button or form on a surface: a blocked question gets its answer, anything else is sent like a message.
    /// Returns whether the answer was delivered, so a form can be used again after a failure.
    func act(on surface: A2UISurface, action: String, context: [String: JSONValue]) async -> Bool {
        guard let client, device?.permissions.send == true, let id = selected?.id, !id.isEmpty else { return false }
        if surface.isDeferred {
            do {
                try await client.answerSurface(id, surfaceID: surface.id, answer: deferredAnswer(context))
                liveParts.removeAll { $0.type == "a2ui" && $0.surface?.id == surface.id }
                return true
            } catch {
                if case ClientError.http(401) = error { handle(error) }
                else { self.error = String(localized: "The answer could not be delivered. The question may have expired.") }
                return false
            }
        }
        let text = action == "submit_question" ? questionAnswerText(context, skipped: String(localized: "(skipped)"))
            : canvasActionMessage(action: action, context: context, surfaceID: surface.id)
        guard !text.isEmpty else { return false }
        return await submit(text, outgoing: [], fromDraft: false)
    }

    private func submit(_ text: String, outgoing: [PendingAttachment], fromDraft: Bool,
                        step: RegentStep? = nil, choice: (id: Int, option: Int)? = nil) async -> Bool {
        guard let client, device?.permissions.send == true, var id = selected?.id, !busy, !streaming else { return false }
        guard !text.isEmpty || !outgoing.isEmpty else { return false }
        if let step {
            guard canStartStep, selected?.isRegent == true, selected?.isRunning != true,
                  pendingStep == nil, nextSteps.contains(step) else {
                error = String(localized: "This suggestion is no longer available. Your draft is still here.")
                return false
            }
            pendingStep = step.id
        }
        let current = generation
        seedSpeechOnNextRefresh = false
        busy = true
        error = nil
        defer {
            busy = false
            if step != nil { pendingStep = nil }
        }
        do {
            if id.isEmpty {
                guard device?.permissions.createChats == true else { return false }
                let created = try await client.createChat(title: String(localized: "Mobile conversation"), projectID: selected?.projectId)
                selected = created
                id = created.id
                speech.reset(chatID: id)
                seedSpeechOnNextRefresh = false
                UserDefaults.standard.set(selectedModel, forKey: "suzent.chatModel.\(origin).\(id)")
                chats.insert(created, at: 0)
            }
            let issued = outgoing.isEmpty ? [] : try await client.upload(outgoing, chatID: id)
            if let step {
                try await client.startRegentStep(step.id)
                guard current == generation else { return false }
                regentBoard.nextSteps?.removeAll { $0.id == step.id }
            } else if let choice {
                try await client.answerRegentTodo(choice.id, option: choice.option)
                guard current == generation else { return false }
            } else {
                try await client.send(text, chatID: id, model: selectedModel, attachments: issued)
            }
            if fromDraft { draft = ""; drafts[id] = nil }
            outgoing.forEach { try? FileManager.default.removeItem(at: $0.url) }
            attachments.removeAll { item in outgoing.contains { $0.id == item.id } }
            sentVersion += 1
            if var chat = selected, chat.id == id {
                chat.messages = (chat.messages ?? []) + [ChatMessage(role: "user", content: text,
                    files: outgoing.map { FileAttachment(filename: $0.name, mimeType: $0.mimeType) })]
                chat.isRunning = true
                selected = chat
                transcriptVersion += 1
                if let desktopID = cacheDesktopID { chatCache.putMemory(desktopID: desktopID, chatID: id, chat: chat, etag: nil) }
                syncRunning(chat)
            }
            if foreground { observe(id, client: client, attaching: false) }
            return true
        } catch {
            if case ClientError.http(401) = error { handle(error) }
            else if case ClientError.http(410) = error, step != nil || choice != nil {
                self.error = String(localized: "This suggestion is no longer available. Your draft is still here.")
                if let board = try? await client.regentBoard(), current == generation { regentBoard = board }
            } else if case ClientError.http(409) = error {
                // Another run (for example a background Regent wake-up) is already in flight:
                // attach to it right away instead of stranding the user on a generic error.
                if var chat = selected, chat.id == id {
                    chat.isRunning = true
                    selected = chat
                    syncRunning(chat)
                }
                if foreground { observe(id, client: client, attaching: true) }
                self.error = String(localized: "A reply is already in progress. Showing live progress.")
            } else {
                self.error = String(localized: "Send could not be confirmed. Check the conversation before trying again.")
            }
            return false
        }
    }

    private func observe(_ id: String, client: any MobileClient, attaching: Bool = true) {
        guard !streaming, foreground else { return }
        streaming = true
        let previous = attaching && !liveParts.isEmpty ? activityBuffer : nil
        if previous == nil {
            liveParts = []
            liveCitationSources = []
        }
        self.attaching = attaching
        let current = generation
        streamTask = Task {
            let buffer = await previous?.fork() ?? LiveActivityAccumulator()
            guard generation == current, !Task.isCancelled else { return }
            activityBuffer = buffer
            let publisher = Task { @MainActor in
                while !Task.isCancelled {
                    do { try await Task.sleep(for: .milliseconds(50)) } catch { return }
                    guard generation == current, foreground else { return }
                    await publishActivity(from: buffer, chatID: id, generation: current)
                }
            }
            defer { publisher.cancel() }
            do {
                try await client.observe(id, activity: buffer) { [weak self] event in
                    if event.type == "RUN_ERROR" { await self?.receive(event, generation: current) }
                }
                publisher.cancel()
                guard generation == current, !Task.isCancelled else { return }
                await publishActivity(from: buffer, chatID: id, generation: current)
                let fetched = try await fetchChat(client, id: id, includeModels: false)
                guard generation == current, !Task.isCancelled, selected?.id == id else { return }
                if case .updated(let rawChat, let etag, _) = fetched {
                    let saved = applyFetchedChat(existing: selected, chat: rawChat, etag: etag)
                    selected = saved
                    handleSpeechTranscript(chatID: id, saved: saved, allowAutoplay: true)
                    transcriptVersion += 1
                    syncRunning(saved)
                }
                liveParts = []
                liveCitationSources = []
                activityBuffer = nil
            } catch {
                if !Task.isCancelled, generation == current {
                    await publishActivity(from: buffer, chatID: id, generation: current)
                    if generation == current { handle(error) }
                }
            }
            guard generation == current, !Task.isCancelled else { return }
            streaming = false
            self.attaching = false
        }
    }

    private func receive(_ event: StreamEvent, generation current: UUID) {
        guard generation == current, foreground else { return }
        if event.type == "RUN_ERROR" { error = event.message ?? String(localized: "Task failed.") }
    }

    private func publishActivity(from buffer: LiveActivityAccumulator, chatID: String, generation current: UUID) async {
        let seen = await buffer.received
        let parts = await buffer.drain()
        let sources = await buffer.citationSources()
        guard generation == current, foreground, !Task.isCancelled else { return }
        if let parts {
            liveParts = parts
            if canAutoplaySpeech(chatID) { speech.enqueueAutomatic(chatID: chatID, parts: parts) }
        }
        if liveCitationSources != sources { liveCitationSources = sources }
        // An empty drain can be a snapshot caught between its reset and its events; a quiet
        // tick after it means the run really has nothing to show yet.
        if seen, parts?.isEmpty != true { attaching = false }
    }

    /// Desktop counts each finished turn as unread until someone views the conversation.
    private func clearUnread(_ id: String, client: any MobileClient) async {
        guard chats.contains(where: { $0.id == id && ($0.unreadCount ?? 0) > 0 && !$0.isRegent }) else { return }
        guard (try? await client.markRead(id)) != nil else { return }
        chats = chats.map { item in
            guard item.id == id else { return item }
            var updated = item
            updated.unreadCount = 0
            return updated
        }
    }

    private func syncRunning(_ saved: Chat) {
        chats = chats.map { item in
            guard item.id == saved.id else { return item }
            var updated = item
            updated.isRunning = saved.isRunning
            return updated
        }
    }

    func watchApprovals(_ id: String) async {
        if id.hasPrefix("bench-") { return }
        guard !id.isEmpty else { return }
        checkingApprovals = !pendingApprovals.isEmpty
        let current = generation
        var previousRunning = false
        var previousPending = false
        while !Task.isCancelled, selected?.id == id, generation == current {
            if foreground && !approvalBusy, let client {
                do {
                    let pollEpoch = approvalEpoch
                    let state = try await client.approvals(id)
                    guard !Task.isCancelled, selected?.id == id, generation == current else { return }
                    if !approvalBusy && approvalEpoch == pollEpoch {
                        let serverIds = Set(state.pending.map(\.id))
                        decidedApprovalIds.formIntersection(serverIds)
                        let visiblePending = state.pending.filter { !decidedApprovalIds.contains($0.id) }
                        if visiblePending != pendingApprovals { approvalChoices = [:] }
                        pendingApprovals = visiblePending
                        checkingApprovals = false
                        if state.isRunning && !streaming {
                            // A turn this phone did not start (sent from the desktop, or a trigger): its prompt is already
                            // in the transcript, so load that before following the stream, as opening a running chat does.
                            if !previousRunning && !fetchedWithin(id, seconds: 3) {
                                let fetched = try await fetchChat(client, id: id, includeModels: false)
                                guard !Task.isCancelled, selected?.id == id, generation == current else { return }
                                if case .updated(let rawChat, let etag, _) = fetched, !streaming {
                                    let saved = applyFetchedChat(existing: selected, chat: rawChat, etag: etag)
                                    selected = saved
                                    handleSpeechTranscript(chatID: id, saved: saved, allowAutoplay: true)
                                    transcriptVersion += 1
                                    syncRunning(saved)
                                    liveParts = []
                                }
                            }
                            if !streaming { observe(id, client: client) }
                        }
                        if !state.isRunning && !streaming && (previousRunning || previousPending && visiblePending.isEmpty) && !fetchedWithin(id, seconds: 3) {
                            let fetched = try await fetchChat(client, id: id, includeModels: false)
                            guard !Task.isCancelled, selected?.id == id, generation == current else { return }
                            if !streaming {
                                if case .updated(let rawChat, let etag, _) = fetched {
                                    let saved = applyFetchedChat(existing: selected, chat: rawChat, etag: etag)
                                    selected = saved
                                    handleSpeechTranscript(chatID: id, saved: saved, allowAutoplay: true)
                                    transcriptVersion += 1
                                    syncRunning(saved)
                                }
                                liveParts = []
                            }
                        }
                        previousRunning = state.isRunning; previousPending = !visiblePending.isEmpty
                    }
                } catch {
                    guard !Task.isCancelled, generation == current, selected?.id == id else { return }
                    if case ClientError.http(let code) = error, [401, 403, 404].contains(code) {
                        pendingApprovals = []
                        checkingApprovals = false
                        if code != 404 { handle(error) }; return
                    }
                }
            }
            do { try await Task.sleep(for: .milliseconds(2500)) } catch { return }
        }
    }

    func chooseApproval(_ item: ApprovalRequest, action: ApprovalAction) async {
        guard let id = selected?.id, let client, !checkingApprovals, !approvalBusy, device?.permissions.approveTools == true,
              pendingApprovals.contains(item), item.actions.contains(action) else { return }
        approvalChoices[item.id] = action.id
        guard pendingApprovals.allSatisfy({ approvalChoices[$0.id] != nil }) else { return }
        let pending = pendingApprovals
        let current = generation
        approvalBusy = true
        approvalEpoch += 1
        defer { if current == generation { approvalBusy = false; approvalChoices = [:] } }
        do {
            try await client.decideApprovals(id, pending: pending, choices: approvalChoices)
            guard current == generation, selected?.id == id else { return }
            approvalEpoch += 1
            decidedApprovalIds.formUnion(pending.map(\.id))
            pendingApprovals = []
            if pending.allSatisfy({ $0.kind == "tool" }) {
                if var chat = selected, chat.id == id {
                    chat.isRunning = true
                    selected = chat
                    syncRunning(chat)
                }
                observe(id, client: client)
            }
        } catch {
            if current == generation {
                handle(error)
                self.error = String(localized: "Approval could not be confirmed. Check its status before trying again.")
            }
        }
    }

    func stop() async {
        guard !stopInFlight, device?.permissions.stop == true, let id = selected?.id, let client else { return }
        stopInFlight = true
        defer { stopInFlight = false }
        do { try await client.stop(id) }
        catch { handle(error) }
    }

    func setForeground(_ active: Bool) {
        foreground = active
        if !active {
            connectionUpgrade.cancel()
            speech.stopAll()
            cancelReconnect()
            streamTask?.cancel()
            streaming = false
            liveParts = []
            // iOS asks for location access over the app, which is not a reason to hang up on the agent.
            if !locationPrompt.active { disconnectNode() }
        } else {
            seedSpeechOnNextRefresh = true
            if isDemo {
                Task { [weak self] in
                    guard let self else { return }
                    await self.refresh(quiet: true)
                    if let chat = self.selected, chat.isRunning == true, let client = self.client {
                        self.observe(chat.id, client: client)
                    }
                }
                return
            }
            // Connections idle while the app was suspended may be dead without knowing it yet.
            client?.dropIdleConnections()
            if store.activeId != nil && canReconnect {
                scheduleReconnect()
            }
        }
    }

    func toggleNode(_ enabled: Bool) {
        guard !isDemo else { return }
        nodeEnabled = enabled
        if enabled && foreground { startNode() } else { disconnectNode() }
    }

    private func disconnectNode() {
        nodeTask?.cancel()
        nodeTask = nil
        socket?.cancel(with: .goingAway, reason: nil)
        socket = nil
        locationPrompt.dismiss()
        nodeStatus = nodeEnabled ? String(localized: "Offline") : String(localized: "Off")
    }

    /// Reconnects a Node that dropped; refreshes call this while the app is open.
    private func resumeNode() {
        if (nodeAutomatic || nodeEnabled) && socket == nil { startNode() }
    }

    private func startNode() {
        disconnectNode()
        guard !isDemo, let client = client as? SuzentClient, let desktopID = store.activeId, let connection, foreground else { return }
        let ws = client.nodeSocket()
        socket = ws
        nodeStatus = String(localized: "Connecting")
        ws.resume()
        nodeTask = Task {
            do {
                try await sendNode(NodeProtocol.connect(name: "Suzent iPhone", platform: "ios",
                                                        token: nodeAutomatic ? connection.hostToken : connection.nodeToken), to: ws)
                while !Task.isCancelled {
                    let message = try await ws.receive()
                    guard foreground || locationPrompt.active, socket === ws else { return }
                    let data: Data
                    switch message {
                    case .string(let text): data = Data(text.utf8)
                    case .data(let bytes): data = bytes
                    @unknown default: continue
                    }
                    guard let value = try JSONSerialization.jsonObject(with: data) as? [String: Any] else { continue }
                    switch value["type"] as? String {
                    case "pending": nodeStatus = String(localized: "Approve on desktop: \(value["pairing_code"] as? String ?? "")")
                    case "connected":
                        if let credential = value["device_token"] as? String, !credential.isEmpty, var saved = store.desktop(desktopID)?.connection {
                            saved.nodeToken = credential
                            try storeConnection(desktopID, saved)
                        }
                        nodeStatus = String(localized: "Online")
                    case "error":
                        throw ClientError.invalidResponse
                    default:
                        if let request = LocationRequest(value) {
                            // Heartbeats must still be answered while the user decides.
                            Task {
                                guard let reply = await locationPrompt.answer(request), socket === ws else { return }
                                try? await sendNode(reply, to: ws)
                            }
                        } else if let reply = NodeProtocol.reply(to: value, platform: "ios") { try await sendNode(reply, to: ws) }
                    }
                }
            } catch {
                if !Task.isCancelled, socket === ws {
                    nodeStatus = String(localized: "Disconnected — toggle to reconnect")
                    if nodeAutomatic { socket = nil }
                }
                ws.cancel(with: .goingAway, reason: nil)
            }
        }
    }

    private func sendNode(_ value: [String: Any], to ws: any MobileSocket) async throws {
        let data = try JSONSerialization.data(withJSONObject: value)
        try await ws.send(.string(String(decoding: data, as: UTF8.self)))
    }

    func forget() {
        if isDemo { exitDemo(); return }
        if let id = store.activeId { forgetDesktop(id) } else { clearSession() }
    }

    /// Removes only this phone's credential for the desktop; revoking it remotely happens on the desktop.
    func forgetDesktop(_ id: String, reconnectNext: Bool = true) {
        guard !isDemo, let desktop = store.desktop(id) else { return }
        chatCache.clearDesktop(id)
        revokeOnDesktop(desktop.connection)
        dropAlertSubscription(id)
        // A switch still checking this desktop would otherwise activate an id that is no longer saved.
        if checkingDesktopId == id { reconnectTask?.cancel() }
        let wasActive = store.activeId == id
        PhoneIdentityStore.setMemberIdentity(id, userKey: nil)
        PhoneIdentityStore.setDesktopKey(id, key: nil)
        identityRevision += 1
        var next = store
        next.remove(id)
        do { try CredentialStore.save(next) }
        catch { self.error = error.localizedDescription }
        store = next
        guard wasActive else { return }
        clearSession()
        if reconnectNext && canReconnect { Task { await connect(keepingError: true) } }
    }

    /// Best effort: otherwise the desktop keeps a grant no phone holds, and the next scan adds another.
    private func revokeOnDesktop(_ saved: Connection) {
        let direct = (try? Backend(saved.origin, allowHTTP: allowsHTTP)).flatMap {
            try? SuzentClient(backend: $0, token: saved.hostToken, deviceTrust: saved.tls)
        }
        let relayed = saved.relay.flatMap { try? SuzentClient(relay: $0, token: saved.hostToken) }
        Task {
            defer { direct?.close(); relayed?.close() }
            if let direct, (try? await direct.forgetPairing()) != nil { return }
            try? await relayed?.forgetPairing()
        }
    }

    func setAlerts(_ enabled: Bool) async {
        guard !isDemo, pushAlertsSupported, !alertsBusy, let id = store.activeId,
              let client = client as? SuzentClient else { return }
        alertsBusy = true
        alertsNotice = nil
        defer { alertsBusy = false }
        if enabled { await enableAlerts(id, client) } else { await disableAlerts(id, client) }
    }

    private func enableAlerts(_ id: String, _ client: SuzentClient) async {
        do {
            let granted = try await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])
            guard granted else {
                alertsNotice = String(localized: "Notifications are off for Suzent. Turn them on in iOS Settings → Notifications → Suzent.")
                return
            }
            let token = PushForwarder.hex(try await RemoteNotifications.shared.requestToken())
            let subscription = try await forwarder.register(environment: pushEnvironment,
                                                            app: Bundle.main.bundleIdentifier ?? "com.suzent.mobile",
                                                            pushToken: token)
            let record = PushSubscriptionRecord(subscriptionId: subscription.subscriptionId,
                                                phoneSecret: subscription.phoneSecret, pushToken: token,
                                                sendToken: subscription.sendToken)
            do {
                try PushStore.set(id, record)
                try await client.setPushSendToken(subscription.sendToken,
                                                  events: alertCategoriesSupported ? record.events : nil)
                guard store.desktop(id) != nil else { throw CancellationError() }
            } catch {
                try? PushStore.set(id, nil)
                try? await forwarder.delete(phoneSecret: subscription.phoneSecret)
                throw error
            }
            alertRecords[id] = record
        } catch is CancellationError {
        } catch {
            alertsNotice = String(localized: "Couldn't turn on alerts. Check your connection and try again.")
        }
    }

    private func disableAlerts(_ id: String, _ client: SuzentClient) async {
        let record = PushStore.load()[id]
        try? PushStore.set(id, nil)
        alertRecords[id] = nil
        try? await client.clearPushSendToken()
        if let record { try? await forwarder.delete(phoneSecret: record.phoneSecret) }
    }

    /// Repeats `PUT mobile/client/push` with the saved send token; a refused change keeps the old choice.
    func setAlertCategories(replies: Bool, inbox: Bool) async {
        guard !isDemo, alertCategoriesSupported, !alertsBusy, let id = store.activeId,
              let client = client as? SuzentClient, let previous = alertRecords[id],
              let sendToken = previous.sendToken else { return }
        alertsBusy = true
        alertsNotice = nil
        defer { alertsBusy = false }
        var chosen = previous
        chosen.replies = replies
        chosen.inbox = inbox
        alertRecords[id] = chosen
        do {
            try await client.setPushSendToken(sendToken, events: chosen.events)
            guard var current = PushStore.load()[id], current.subscriptionId == previous.subscriptionId else { return }
            current.replies = replies
            current.inbox = inbox
            try? PushStore.set(id, current)
            alertRecords[id] = current
        } catch {
            if alertRecords[id]?.subscriptionId == previous.subscriptionId { alertRecords[id] = previous }
            alertsNotice = String(localized: "Couldn't change alerts. Check your connection and try again.")
        }
    }

    /// Brings a desktop that gained categories, or missed a change, in line with the saved choice.
    /// Holds `alertsBusy` so a category change can't race it; a change already running sends the newest choice itself.
    private func resendAlertCategories(_ id: String, _ client: SuzentClient) {
        guard !isDemo, !alertsBusy, let record = alertRecords[id], let sendToken = record.sendToken else { return }
        alertsBusy = true
        Task {
            defer { alertsBusy = false }
            do { try await client.setPushSendToken(sendToken, events: record.events) }
            catch { Self.log.warning("Couldn't resend alert categories: \(String(describing: error), privacy: .public)") }
        }
    }

    /// Best effort: a forgotten desktop's grant is revoked, so only the forwarder subscription is left.
    private func dropAlertSubscription(_ id: String) {
        guard let record = PushStore.load()[id] else { return }
        try? PushStore.set(id, nil)
        alertRecords[id] = nil
        let forwarder = forwarder
        Task { try? await forwarder.delete(phoneSecret: record.phoneSecret) }
    }

    /// Keeps every saved subscription on the current device token; one the forwarder no longer has turns its switch off.
    private func refreshPushSubscriptions(_ deviceToken: Data) async {
        let token = PushForwarder.hex(deviceToken)
        for (id, record) in PushStore.load() {
            guard store.desktop(id) != nil else { dropAlertSubscription(id); continue }
            let changed = record.pushToken != token
            do {
                try await forwarder.update(phoneSecret: record.phoneSecret, pushToken: changed ? token : nil)
                guard changed, var current = PushStore.load()[id], current.subscriptionId == record.subscriptionId else { continue }
                current.pushToken = token
                try? PushStore.set(id, current)
                alertRecords[id] = current
            } catch PushForwarderError.gone {
                if PushStore.load()[id]?.subscriptionId == record.subscriptionId {
                    try? PushStore.set(id, nil)
                    alertRecords[id] = nil
                }
            } catch {}
        }
    }

    private func openAlert(_ subscriptionID: String) async {
        guard !isDemo, let id = PushStore.load().first(where: { $0.value.subscriptionId == subscriptionID })?.key,
              store.desktop(id) != nil, id != store.activeId else { return }
        await switchDesktop(id)
    }

    private var pushEnvironment: PushForwarder.Environment {
        #if DEBUG
        return .sandbox
        #else
        return .production
        #endif
    }

    private func resetSessionState() {
        connectionUpgrade.cancel()
        identityStatus = nil
        otherComputers = []
        identitySupported = false
        pqKeySupported = false
        pushAlertsSupported = false
        alertCategoriesSupported = false
        alertsNotice = nil
        retiredClients.forEach { $0.close() }
        retiredClients = []
        voice.stop()
        speech.reset(chatID: nil)
        voiceSupported = false
        voiceNewChatSupported = false
        scheduledTasks = []
        mailbox = .empty; mailboxLoading = false; mailboxChats = [:]; mailboxSupported = false; mailboxOffset = 0; mailboxCategory = "all"
        mailboxScope = .all; mailboxUnreadSupported = false; mailboxItemSupported = false; mailboxUnreadCount = 0; mailboxVisible = false; mailboxUndo = nil; mailboxPayloads = [:]
        mailboxBusy = false; mailboxError = nil; mailboxRevision = UUID(); mailboxMutation = UUID()
        projects = []; regentBoard = RegentBoard(); boardSupported = false; modelCatalog = nil; modelCatalogBusy = false; modelCatalogError = nil; selectedModel = nil; drafts = [:]; discardAttachments(); attachmentsSupported = false; overviewSupported = false; surfacesSupported = false; steerSupported = false; toolDetailSupported = false; artifactsSupported = false; artifactThumbsSupported = false; desktopFiles = []; desktopFilesETag = nil; desktopFilesLoaded = false; desktopFilesFailed = false; fileThumbnailCache.removeAllObjects(); videoCovers.removeAllObjects()
        discardQueues()
        pendingApprovals = []; approvalChoices = [:]; approvalBusy = false; decidedApprovalIds = []; approvalEpoch += 1
        generation = UUID()
        nodeAutomatic = false
        nodeEnabled = false
        disconnectNode()
        openingRequest?.cancel(); openingRequest = nil; openingChatID = nil
        olderMessagesTask?.cancel(); olderMessagesTask = nil; loadingOlderMessages = false
        prefetchTask?.cancel(); prefetchTask = nil
        clearSwitchCache()
        detailFetch?.task.cancel(); detailFetch = nil; detailFetchedAt = [:]
        transcriptVersion += 1
        streamTask?.cancel()
        streaming = false
        liveParts = []
        selected = nil
        chats = []
        chatPages = [:]; loadingPages = []; navigationRevision = UUID()
        device = nil
        draft = ""
    }

    private func clearSession() {
        pairingTask?.cancel()
        cancelReconnect()
        resetSessionState()
        client?.close()
        client = nil
        connected = false
        busy = false
        canReconnect = connection?.clientProtocol == 1
        pairingInvitation = nil
        awaitingDesktop = false
        invitationText = ""
        origin = connection?.origin ?? ""
    }
}

/// The last archive, which the inbox offers to undo.
struct MailboxUndo: Equatable {
    let latest: Int
    let unread: [Int]
    let token = UUID()
}
