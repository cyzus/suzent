import Foundation

/// The conversation surface is shared by network and fully local demonstration clients.
public protocol MobileClient: Sendable {
    var resourceAPI: ResourceClient { get }
    func close()
    /// Drops connections nothing is using, so the next request dials afresh.
    func dropIdleConnections()
    func clientSession() async throws -> ClientSession
    func chats() async throws -> [Chat]
    func chatPage(_ query: ChatPageQuery, offset: Int, limit: Int) async throws -> ChatPage
    func navigationMetadata() async throws -> NavigationMetadata
    func chatStatuses(_ ids: [String]) async throws -> [Chat]
    func projects() async throws -> [Project]
    func mailboxPage(category: String, offset: Int) async throws -> MailboxPage
    func mailboxItemPayload(_ id: Int) async throws -> String
    @discardableResult func readMailbox(ids: [Int]?, all: Bool) async throws -> Int?
    @discardableResult func unreadMailbox(ids: [Int]) async throws -> Int?
    func scheduledTasks() async throws -> [ScheduledTask]
    func modelCatalog(refresh: Bool) async throws -> ModelCatalog
    func starModel(_ model: String, starred: Bool) async throws -> ModelCatalog
    func composer() async throws -> Chat
    func createChat(title: String, projectID: String?) async throws -> Chat
    func chat(_ id: String) async throws -> Chat
    func chat(_ id: String, includeModels: Bool) async throws -> Chat
    func fetchChat(_ id: String, includeModels: Bool, limit: Int?, before: Int?, ifNoneMatch: String?) async throws -> ChatFetch
    func markRead(_ id: String) async throws
    func overview(_ id: String) async throws -> ChatOverview
    /// Regent's board: the shared chats that are waiting, running or recently active, newest first.
    func chatBoard() async throws -> [ChatBoardRow]
    func regentBoard() async throws -> RegentBoard
    func answerRegentTodo(_ id: Int, option: Int) async throws
    func startRegentStep(_ id: Int) async throws
    func dismissRegentStep(_ id: Int) async throws
    func setRegentHeartbeat(_ enabled: Bool) async throws
    func cancelRegentWakeup(_ jobID: Int) async throws
    func manageChat(_ id: String, action: String, value: String?) async throws
    func messageAction(_ id: String, index: Int, action: String, text: String?, model: String?) async throws -> String
    func upload(_ attachments: [PendingAttachment], chatID: String) async throws -> [String]
    func send(_ text: String, chatID: String, model: String?, attachments: [String]) async throws
    func stop(_ chatID: String) async throws
    /// Interrupts the running turn and continues it with `text`; a turn that already ended simply gets `text` next.
    func steer(_ text: String, chatID: String, model: String?) async throws
    func approvals(_ id: String) async throws -> ApprovalState
    func answerSurface(_ chatID: String, surfaceID: String, answer: [String: JSONValue]) async throws
    func decideApprovals(_ id: String, pending: [ApprovalRequest], choices: [String: String]) async throws
    func observe(_ chatID: String, onEvent: @Sendable (StreamEvent) async -> Void) async throws
    func observe(_ chatID: String, activity: LiveActivityAccumulator?, onEvent: @Sendable (StreamEvent) async -> Void) async throws
    /// Downloads a tool's image, video or audio to `destination`.
    func media(_ chatID: String, mediaID: String, to destination: URL) async throws
    /// The whole input and output of a tool call the history shortened.
    func toolDetail(_ chatID: String, toolCallID: String) async throws -> ToolDetail
    /// The files the agent made that this phone may see, newest first.
    func desktopFiles() async throws -> [DesktopFile]
    /// Conditional fetch for desktop files using ETag / If-None-Match.
    func fetchDesktopFiles(ifNoneMatch: String?) async throws -> ArtifactsFetch
    /// Downloads one listed file (or resized image thumbnail when `maxWidth` is set) to `destination`.
    func desktopFile(_ id: String, to destination: URL, maxWidth: Int?, progress: @escaping @Sendable (Double) -> Void) async throws
    /// Part of one listed file, so a video plays without the whole download.
    func desktopFileRange(_ id: String, offset: Int, length: Int) async throws -> FilePart
    /// Part of a tool's video, as `desktopFileRange` reads a listed file.
    func mediaRange(_ chatID: String, mediaID: String, offset: Int, length: Int) async throws -> FilePart
}

/// Some bytes of a file on the desktop, and how long the whole file is.
public struct FilePart: Sendable, Equatable {
    public let data: Data
    public let total: Int
    public init(data: Data, total: Int) { self.data = data; self.total = total }
}

public enum ArtifactsFetch: Sendable {
    case updated([DesktopFile], etag: String?)
    case notModified
}

public struct ToolDetail: Sendable, Equatable {
    public let args: String
    public let output: String
    /// The desktop capped even the whole call, so what arrived is still partial.
    public let truncated: Bool
    public init(args: String, output: String, truncated: Bool = false) { self.args = args; self.output = output; self.truncated = truncated }
}

public enum ChatFetch: Sendable {
    case updated(Chat, etag: String?, rawData: Data? = nil)
    case notModified
}

public extension MobileClient {
    func dropIdleConnections() {}
    func chat(_ id: String, includeModels: Bool) async throws -> Chat { try await chat(id) }
    func fetchChat(_ id: String, includeModels: Bool = true, limit: Int? = nil, before: Int? = nil, ifNoneMatch: String? = nil) async throws -> ChatFetch {
        .updated(try await chat(id, includeModels: includeModels), etag: nil, rawData: nil)
    }
    var resourceAPI: ResourceClient { ResourceClient { _ in throw ClientError.invalidResponse } }
    func modelCatalog(refresh: Bool) async throws -> ModelCatalog { throw ClientError.invalidResponse }
    func starModel(_ model: String, starred: Bool) async throws -> ModelCatalog { throw ClientError.invalidResponse }
    func mailboxPage(category: String, offset: Int) async throws -> MailboxPage { .empty }
    func mailboxItemPayload(_ id: Int) async throws -> String { throw ClientError.invalidResponse }
    @discardableResult func readMailbox(ids: [Int]?, all: Bool) async throws -> Int? { throw ClientError.invalidResponse }
    @discardableResult func unreadMailbox(ids: [Int]) async throws -> Int? { throw ClientError.invalidResponse }
    func answerRegentTodo(_ id: Int, option: Int) async throws { throw ClientError.invalidResponse }
    func startRegentStep(_ id: Int) async throws { throw ClientError.invalidResponse }
    func dismissRegentStep(_ id: Int) async throws { throw ClientError.invalidResponse }
    func setRegentHeartbeat(_ enabled: Bool) async throws { throw ClientError.invalidResponse }
    func cancelRegentWakeup(_ jobID: Int) async throws { throw ClientError.invalidResponse }

    func media(_ chatID: String, mediaID: String, to destination: URL) async throws { throw ClientError.invalidResponse }
    func toolDetail(_ chatID: String, toolCallID: String) async throws -> ToolDetail { throw ClientError.invalidResponse }
    func desktopFiles() async throws -> [DesktopFile] { throw ClientError.invalidResponse }
    func fetchDesktopFiles(ifNoneMatch: String?) async throws -> ArtifactsFetch {
        .updated(try await desktopFiles(), etag: nil)
    }
    func regentBoard() async throws -> RegentBoard { RegentBoard(chats: try await chatBoard()) }
    func chatBoard() async throws -> [ChatBoardRow] { throw ClientError.invalidResponse }
    func desktopFile(_ id: String, to destination: URL, maxWidth: Int?, progress: @escaping @Sendable (Double) -> Void) async throws { throw ClientError.invalidResponse }
    func desktopFileRange(_ id: String, offset: Int, length: Int) async throws -> FilePart { throw ClientError.invalidResponse }
    func mediaRange(_ chatID: String, mediaID: String, offset: Int, length: Int) async throws -> FilePart { throw ClientError.invalidResponse }
    func desktopFile(_ id: String, to destination: URL, progress: @escaping @Sendable (Double) -> Void) async throws {
        try await desktopFile(id, to: destination, maxWidth: nil, progress: progress)
    }
}

extension SuzentClient: MobileClient {}
