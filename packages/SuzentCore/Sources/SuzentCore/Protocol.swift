import Foundation

public struct Backend: Sendable, Equatable {
    public let url: URL

    public init(_ raw: String, allowHTTP: Bool = false) throws {
        guard let parts = URLComponents(string: raw.trimmingCharacters(in: .whitespacesAndNewlines)),
              let scheme = parts.scheme?.lowercased(),
              scheme == "https" || (allowHTTP && scheme == "http"),
              let host = parts.host, !host.isEmpty,
              parts.user == nil, parts.password == nil,
              parts.query == nil, parts.fragment == nil,
              parts.path.isEmpty || parts.path == "/",
              parts.port == nil || (1...65535).contains(parts.port!),
              let url = parts.url else { throw ClientError.invalidAddress }
        self.url = url
    }

    public func endpoint(_ path: String) -> URL {
        path.split(separator: "/").reduce(url) { $0.appendingPathComponent(String($1)) }
    }

    public var webSocketURL: URL {
        var parts = URLComponents(url: endpoint("ws/node"), resolvingAgainstBaseURL: false)!
        parts.scheme = url.scheme == "https" ? "wss" : "ws"
        return parts.url!
    }
}

public enum ClientError: Error, LocalizedError, Sendable {
    case invalidAddress, http(Int), invalidResponse, interrupted, saveFailed

    public var errorDescription: String? {
        switch self {
        case .saveFailed: String(localized: "The response could not be saved. Keep this view open and retry refreshing history.")
        case .invalidAddress: String(localized: "Enter an HTTPS origin without a path. HTTP is available in debug builds.")
        case .http(let code): String(localized: "Backend request failed (HTTP \(code)).")
        case .invalidResponse: String(localized: "The backend returned an invalid response.")
        case .interrupted: String(localized: "Live connection ended. Refresh history before sending again.")
        }
    }
}

public struct RegentStatus: Decodable, Sendable {
    public let waiting: Int
    public let unread: Int
    public let lastMessageAt: String?
    public let running: Int?
    public let lastMessage: String?
    public let hasBlockingWait: Bool?
}

public struct Chat: Decodable, Identifiable, Sendable {
    public let id: String
    public var title: String
    public var messages: [ChatMessage]?
    public var isRunning: Bool?
    public var pinned: Bool?
    public var projectId: String?
    public var projectName: String?
    public var model: String?
    public var models: [String]?
    public var platform: String?
    public var parentChatId: String?
    public var regent: RegentStatus?
    /// Finished turns nobody has viewed yet; older desktops omit it.
    public var unreadCount: Int?
    /// When the chat last changed; older desktops omit it.
    public var updatedAt: String?
    /// The desktop's plain-text summary of the latest message, for the list.
    public var lastMessage: String?
    public var runtime: String?
    public var acpAgentName: String?
    /// The conversation this one was branched from, when this phone may open it.
    public var forkedFromChatId: String?
    public var forkedFromChatTitle: String?
    /// Message window metadata when the desktop supports paginated transcripts.
    public var totalMessages: Int?
    public var messageOffset: Int?
    public var hasMoreMessages: Bool?
    public var isRegent: Bool { platform == "focal" }
    public var hasOlderMessages: Bool { hasMoreMessages == true && (messageOffset ?? 0) > 0 }
    /// The external agent an ACP chat runs on; nil for Suzent's own runtime.
    public var acpAgent: String? { runtime == "acp" ? acpAgentName.flatMap { $0.isEmpty ? nil : $0 } : nil }

    public init(id: String, title: String) {
        self.id = id
        self.title = title
    }
}

public struct ScheduledTask: Decodable, Identifiable, Sendable {
    public let id: String
    public let name: String
    public let chatId: String?
    public let active: Bool
    public let isRunning: Bool
    public let nextRunAt: String?
    public let lastRunAt: String?
    public let hasError: Bool
    public let chatUpdatedAt: String?
    public let lastRunFinishedAt: String?
}

public struct RegentTodo: Decodable, Sendable, Equatable {
    public let id: Int
    public let kind: String
    public let title: String
    public let outcome: String?
    public let options: [String]

    public func draft(_ option: String, after text: String) -> String {
        let quote = "> \(title)\n\n"
        for previous in options {
            let reply = quote + previous
            if text == reply || text.hasSuffix("\n\n" + reply) {
                return String(text.dropLast(reply.count)) + quote + option
            }
        }
        return (text.isEmpty ? "" : text + "\n\n") + quote + option
    }
}

public struct RegentStep: Decodable, Sendable, Identifiable, Equatable {
    public let id: Int
    public let title: String
    public let why: String
    public let projectName: String?

    /// Keep the editable draft in sync with the message Regent starts on the computer.
    public var message: String {
        let reason = projectName.flatMap { $0.isEmpty ? nil : "\($0): \(why)" } ?? why
        return "\(title)\n\n> \(reason)"
    }

    public func draft(after text: String) -> String {
        if text.isEmpty || text == message { return message }
        if text.hasSuffix("\n\n" + message) { return text }
        return text + "\n\n" + message
    }
}

public struct RegentBoard: Decodable, Sendable {
    public var chats: [ChatBoardRow]
    public var nextSteps: [RegentStep]?
    public let stepActions: Bool?

    public init(chats: [ChatBoardRow] = []) {
        self.chats = chats
        nextSteps = nil
        stepActions = nil
    }
}

/// One chat on Regent's board: where it stands for the user, as the desktop's left board shows it.
public struct ChatBoardRow: Decodable, Identifiable, Sendable, Equatable {
    public private(set) var todo: RegentTodo?
    public private(set) var resolvedAt: String?
    public struct PullRequest: Decodable, Sendable, Equatable {
        public let number: Int?
    }
    public private(set) var pr: PullRequest?
    public enum State: String, Decodable, Sendable { case waiting, running, idle, resolved }
    public let chatId: String
    public let title: String
    public let projectId: String?
    public let projectName: String?
    public let state: State
    /// question, approval, task (blocked) or reply.
    public let waitingKind: String?
    public let waitingReason: String?
    public let summary: String?
    public let lastActiveAt: String?
    public let openTasks: Int
    public let doneTasks: Int
    public var id: String { chatId }

    public init(chatId: String, title: String, projectId: String? = nil, projectName: String? = nil, state: State, waitingKind: String? = nil,
                waitingReason: String? = nil, summary: String? = nil, lastActiveAt: String? = nil, openTasks: Int = 0, doneTasks: Int = 0) {
        self.chatId = chatId; self.title = title; self.projectId = projectId; self.projectName = projectName; self.state = state
        self.waitingKind = waitingKind; self.waitingReason = waitingReason; self.summary = summary
        self.lastActiveAt = lastActiveAt; self.openTasks = openTasks; self.doneTasks = doneTasks
    }

    /// A question or an approval stops the chat outright, so it sorts ahead of other waits.
    public var blocksChat: Bool { waitingKind == "question" || waitingKind == "approval" }
}

/// A conversation's plan and context headline, as the desktop sidebar overview shows them.
public struct ChatOverview: Decodable, Sendable, Equatable {
    public struct WorkChat: Decodable, Identifiable, Sendable, Equatable {
        public let chatId: String
        public let title: String
        public let projectId: String?
        public let projectName: String?
        public let state: String
        public let waitingKind: String?
        public let waitingReason: String?
        public let summary: String?
        public let lastActiveAt: String?
        public let openTasks: Int?
        public let doneTasks: Int?
        public var id: String { chatId }
        public var blocksChat: Bool { waitingKind == "question" || waitingKind == "approval" }
    }
    public struct RegentPanel: Decodable, Sendable, Equatable {
        public struct Heartbeat: Decodable, Sendable, Equatable {
            public let enabled: Bool
            public let intervalMinutes: Int?
            public let running: Bool
        }
        public struct Wakeup: Decodable, Identifiable, Sendable, Equatable {
            public let id: Int
            public let name: String
            public let kind: String
            public let schedule: String
            public let nextRunAt: String?
            public let lastError: String?
        }
        public struct MailboxItem: Decodable, Identifiable, Sendable, Equatable {
            public let id: Int
            public let title: String
            public let summary: String?
            public let createdAt: String?
        }
        public let heartbeat: Heartbeat?
        public let wakeups: [Wakeup]
        public let mailboxUnread: Int
        public let mailboxPreview: [MailboxItem]
    }
    public let workQueue: [WorkChat]?
    public let regentPanel: RegentPanel?

    public struct Goal: Decodable, Sendable, Equatable {
        public let objective: String
        public let status: String
        public let turnsElapsed: Int?
        public let maxTurns: Int?
    }

    public struct PlanTask: Decodable, Identifiable, Sendable, Equatable {
        public let id: String
        public let title: String
        public let activeForm: String?
        public let status: String

        public var isDone: Bool { status == "completed" || status == "cancelled" }
    }

    public struct Context: Decodable, Sendable, Equatable {
        public struct Category: Decodable, Identifiable, Sendable, Equatable {
            public let id: String
            public let tokens: Int
        }

        public let usedTokens: Int?
        public let limit: Int?
        public let percent: Double?
        public let reserveTokens: Int?
        public let categories: [Category]
    }

    public let goal: Goal?
    public let tasks: [PlanTask]
    public let context: Context

    public var completedCount: Int { tasks.filter { $0.status == "completed" }.count }
    /// The step the agent is on now, which the plan summary names.
    public var currentTask: PlanTask? { tasks.first { $0.status == "in_progress" } }
}

public struct Project: Decodable, Identifiable, Sendable {
    public let id: String
    public let name: String
    public let chatCount: Int?
    /// Cover the whole project, so a collapsed one still shows activity; older desktops omit them.
    public let running: Bool?
    public let unread: Bool?
    public init(id: String, name: String, chatCount: Int? = nil, running: Bool? = nil, unread: Bool? = nil) {
        self.id = id; self.name = name; self.chatCount = chatCount; self.running = running; self.unread = unread
    }
}

public struct FileAttachment: Decodable, Sendable, Equatable {
    public let filename: String
    public let mimeType: String

    public let media: MediaItem?

    public init(filename: String, mimeType: String, media: MediaItem? = nil) {
        self.filename = filename; self.mimeType = mimeType; self.media = media
    }

    enum CodingKeys: String, CodingKey { case filename, media; case mimeType = "mime_type" }
    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        filename = (try? values.decode(String.self, forKey: .filename)) ?? ""
        mimeType = (try? values.decode(String.self, forKey: .mimeType)) ?? ""
        let item = try? values.decode(MediaItem.self, forKey: .media)
        media = item?.isValid == true && item?.kind == "image" ? item : nil
    }
}

public struct ChatMessage: Decodable, Sendable, Equatable {
    public let role: String
    public let content: String

    public let parts: [MessagePart]
    public let name: String?
    public let toolCallId: String?
    public let model: String?
    public let timestamp: String?
    public let files: [FileAttachment]
    public var runTimings: [RunTiming] = []
    public var runID: String?
    public var runStartedAt: String?
    public var runFinishedAt: String?
    public var runActiveSeconds: Double?
    public var lastActivityAt: String?
    /// Who a prompt came from when someone other than the person typed it here (an ACP client, a chat app).
    public var sender: String?
    public var channel: String?
    /// The background that client gave the agent with the prompt.
    public var context: String?
    /// The reply still streaming, as the desktop last saved it; the live stream shows the same turn.
    public var streamingDraft = false

    private struct Origin: Decodable { let sender: String?; let channel: String?; let context: String? }

    public init(role: String, content: String, files: [FileAttachment] = [], parts: [MessagePart] = [], model: String? = nil) {
        self.role = role
        self.content = content
        self.parts = parts
        self.name = nil
        self.toolCallId = nil
        self.model = model
        self.timestamp = nil
        self.files = files
    }

    enum CodingKeys: String, CodingKey { case role, content, parts, name, model, timestamp, files, metadata; case toolCallId = "tool_call_id"
        case runTimings = "run_timings", runID = "_streaming_run_id", streamingDraft = "_streaming_draft", runStartedAt = "run_started_at"
        case runFinishedAt = "run_finished_at", runActiveSeconds = "run_active_seconds", lastActivityAt = "turn_last_activity_at"
    }
    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        role = try values.decodeIfPresent(String.self, forKey: .role) ?? "assistant"
        content = (try? values.decode(String.self, forKey: .content)) ?? ""
        parts = try values.decodeIfPresent([MessagePart].self, forKey: .parts) ?? []
        name = try values.decodeIfPresent(String.self, forKey: .name)
        toolCallId = try values.decodeIfPresent(String.self, forKey: .toolCallId)
        model = try values.decodeIfPresent(String.self, forKey: .model)
        timestamp = try values.decodeIfPresent(String.self, forKey: .timestamp)
        files = (try? values.decodeIfPresent([FileAttachment].self, forKey: .files)) ?? []
        runTimings = (try? values.decodeIfPresent([RunTiming].self, forKey: .runTimings)) ?? []
        runID = try values.decodeIfPresent(String.self, forKey: .runID)
        runStartedAt = try values.decodeIfPresent(String.self, forKey: .runStartedAt)
        runFinishedAt = try values.decodeIfPresent(String.self, forKey: .runFinishedAt)
        runActiveSeconds = try values.decodeIfPresent(Double.self, forKey: .runActiveSeconds)
        lastActivityAt = try values.decodeIfPresent(String.self, forKey: .lastActivityAt)
        streamingDraft = (try? values.decodeIfPresent(Bool.self, forKey: .streamingDraft)) ?? false
        let origin = try? values.decodeIfPresent(Origin.self, forKey: .metadata)
        sender = origin?.sender.flatMap { $0.isEmpty ? nil : $0 }
        channel = origin?.channel.flatMap { $0.isEmpty ? nil : $0 }
        context = origin?.context.flatMap { $0.isEmpty ? nil : $0 }
    }
}

public enum JSONValue: Codable, Sendable {
    case string(String), number(Double), bool(Bool), object([String: JSONValue]), array([JSONValue]), null
    public init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let v = try? c.decode(String.self) { self = .string(v) }
        else if let v = try? c.decode(Bool.self) { self = .bool(v) }
        else if let v = try? c.decode(Double.self) { self = .number(v) }
        else if let v = try? c.decode([String: JSONValue].self) { self = .object(v) }
        else { self = .array(try c.decode([JSONValue].self)) }
    }
    public func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .string(let v): try c.encode(v)
        case .number(let v): try c.encode(v)
        case .bool(let v): try c.encode(v)
        case .object(let v): try c.encode(v)
        case .array(let v): try c.encode(v)
        case .null: try c.encodeNil()
        }
    }
    public var text: String {
        switch self {
        case .string(let value): return value
        case .number(let value) where value.isFinite && value.rounded() == value && value >= Double(Int.min) && value <= Double(Int.max):
            return String(Int(value))
        default:
            return (try? String(data: JSONEncoder().encode(self), encoding: .utf8)) ?? ""
        }
    }
    public subscript(_ key: String) -> JSONValue? { if case .object(let value) = self { return value[key] }; return nil }
}

public struct StreamEvent: Decodable, Sendable {
    public let fields: [String: JSONValue]
    public var type: String { fields["type"]?.text ?? "" }
    public var delta: String? { fields["delta"]?.text }
    public var message: String? { fields["message"]?.text }
    public init(type: String, delta: String?, message: String?) {
        var fields: [String: JSONValue] = ["type": .string(type)]
        if let delta { fields["delta"] = .string(delta) }
        if let message { fields["message"] = .string(message) }
        self.fields = fields
    }
    public init(from decoder: Decoder) throws { fields = try [String: JSONValue](from: decoder) }
}

public struct SSEDecoder: Sendable {
    private var lines: [String] = []
    public init() {}

    public mutating func consume(_ line: String) -> String? {
        let line = line.hasSuffix("\r") ? String(line.dropLast()) : line
        if line.isEmpty {
            defer { lines.removeAll(keepingCapacity: true) }
            return lines.isEmpty ? nil : lines.joined(separator: "\n")
        }
        if line.hasPrefix("data:") {
            var value = String(line.dropFirst(5))
            if value.hasPrefix(" ") { value.removeFirst() }
            lines.append(value)
        }
        return nil
    }
}

public struct SSEByteDecoder: Sendable {
    private var line: [UInt8] = []
    private var previousWasCR = false
    private var decoder = SSEDecoder()
    public init() {}

    public mutating func consume(_ byte: UInt8) -> String? {
        if previousWasCR && byte == 10 { previousWasCR = false; return nil }
        previousWasCR = byte == 13
        if byte == 10 || byte == 13 {
            defer { line.removeAll(keepingCapacity: true) }
            return decoder.consume(String(decoding: line, as: UTF8.self))
        }
        line.append(byte)
        return nil
    }
}

public enum NodeProtocol {
    public static func connect(name: String, platform: String, token: String) -> [String: Any] {
        ["type": "connect", "display_name": name, "platform": platform,
         "device_token": token, "capabilities": [
            ["name": "device.status", "description": "Foreground device availability", "params_schema": [:]],
            ["name": "location.get",
             "description": "Ask the user to share where this phone is, once. They see the reason and may decline.",
             "params_schema": ["reason": "str, required: why, in the user's language",
                               "precise": "bool: exact position; otherwise about 1 km"],
             "timeout": LocationRequest.timeout],
         ]]
    }

    public static func reply(to message: [String: Any], platform: String) -> [String: Any]? {
        switch message["type"] as? String {
        case "ping": return ["type": "pong"]
        case "invoke":
            guard let id = message["request_id"] as? String else { return nil }
            if message["command"] as? String == "device.status" {
                return ["type": "result", "request_id": id, "success": true,
                        "result": ["platform": platform, "foreground": true]]
            }
            return ["type": "result", "request_id": id, "success": false,
                    "error": "Unsupported capability"]
        default: return nil
        }
    }
}

public struct ModelCatalog: Decodable, Sendable {
    public let models: [String]
    public let starredModels: [String]
    public let canManage: Bool
}

/// One of the user's other computers, as the computer this phone paired with lists it.
public struct OtherComputer: Codable, Sendable, Equatable, Identifiable {
    public let id: String
    public let name: String
    public let deviceKey: String?
    public let online: Bool

    public init(id: String, name: String, deviceKey: String?, online: Bool) {
        self.id = id
        self.name = name
        self.deviceKey = deviceKey
        self.online = online
    }
}

struct OtherComputerList: Decodable {
    let computers: [OtherComputer]
}

struct ComputerInvitation: Decodable {
    let payload: String
}
