import Foundation

/// An isolated, persistent sample workspace. This client has no network transport or credentials.
@MainActor public final class DemoClient: MobileClient {
    private struct Run {
        let id = UUID().uuidString
        var text: String
        var started = Date()
        var pending: Bool
        var decision: Bool?
        var visible = 0
        let tool: Bool
    }

    private let strings: [String: Any]
    private let storageURL: URL?
    private let streamDuration: TimeInterval
    private var records: [[String: Any]]
    private var runs: [String: Run] = [:]
    private var uploads: [String: (chat: String, file: [String: String])] = [:]
    private var mailboxRead: [Int: Bool] = [:]
    private var boardResolved: [String: Bool] = [:]
    private let opened: Date
    private let calendar: Calendar

    public var prompts: [String] { [label("prompt"), label("tool_prompt")] }

    /// A sample identity for the demo's identity page: several devices, some online, one of them
    /// this phone and one the desktop the demo stands in for.
    public var identity: DemoIdentity? {
        guard let sample = strings["identity"] as? [String: Any],
              let rosterObject = sample["roster"],
              let data = try? JSONSerialization.data(withJSONObject: rosterObject),
              let roster = IdentityRoster(json: data) else { return nil }
        let status = (sample["status"] as? [String: String] ?? [:]).compactMapValues(DevicePresence.init(rawValue:))
        return DemoIdentity(roster: roster, phoneKey: (sample["phones"] as? [String: String])?["ios"],
                            desktopKey: sample["desktop"] as? String, status: status)
    }

    public init(storageURL: URL? = nil, language: String = Locale.preferredLanguages.first ?? "en",
                streamDuration: TimeInterval = 4, now: Date = Date(), calendar: Calendar = .current) throws {
        opened = now
        self.calendar = calendar
        let data = try Data(contentsOf: Bundle.module.url(forResource: "demo", withExtension: "json")!)
        let fixture = try JSONSerialization.jsonObject(with: data) as! [String: [String: Any]]
        strings = fixture[language.lowercased().hasPrefix("zh") ? "zh" : "en"]!
        self.storageURL = storageURL
        self.streamDuration = max(0.001, streamDuration)
        records = strings["chats"] as! [[String: Any]]
        if let storageURL, FileManager.default.fileExists(atPath: storageURL.path) {
            let saved = try JSONSerialization.jsonObject(with: Data(contentsOf: storageURL)) as? [String: Any]
            guard saved?["version"] as? Int == 1, let chats = saved?["chats"] as? [[String: Any]] else {
                throw ClientError.invalidResponse
            }
            // Validate persisted data before exposing it to the regular conversation UI.
            _ = try decode([Chat].self, chats)
            records = chats
            for index in records.indices where records[index]["isRunning"] as? Bool == true {
                var messages = records[index]["messages"] as? [[String: Any]] ?? []
                messages.append(message("assistant", label("interrupted"), model: records[index]["model"] as? String))
                records[index]["messages"] = messages
                records[index]["isRunning"] = false
            }
        }
    }

    public nonisolated func close() {}

    public func reset() throws {
        runs = [:]; uploads = [:]; mailboxRead = [:]; boardResolved = [:]
        records = strings["chats"] as! [[String: Any]]
        try save()
    }

    public func clientSession() async throws -> ClientSession {
        let permissions = ClientPermissions(chatIds: [], allChats: true, createChats: true, manageChats: true,
                                            send: true, stop: true, approveTools: true)
        return ClientSession(device: ClientDevice(deviceId: "offline-demo", displayName: "Suzent Demo", platform: "demo", permissions: permissions),
                             clientProtocol: 1, streamProtocols: [1], pairingRepair: nil, attachments: 1, scheduledTasks: 1, mailbox: 1, mailboxUnread: 1, chatOverview: 1, chatStates: 1, surfaces: 1, steer: 1, toolDetail: 1, artifacts: 1)
    }

    public func projects() async throws -> [Project] { try decode([Project].self, strings["projects"]!) }
    public func scheduledTasks() async throws -> [ScheduledTask] { try decode([ScheduledTask].self, strings["tasks"]!) }

    /// Sample inbox events stamped relative to when the demo opened, so they fall under today, yesterday and earlier.
    public func mailboxPage(category: String, offset: Int) async throws -> MailboxPage {
        let stamp = ISO8601DateFormatter()
        let all = try (strings["mailbox"] as? [[String: Any]] ?? []).map { fixture -> MailboxItem in
            var item = fixture
            let id = item["id"] as! Int
            let created = sampleStamp(minutesAgo: item["minutesAgo"] as? Int ?? 0)
            item["createdAt"] = stamp.string(from: created)
            item["readAt"] = mailboxRead[id] ?? (item["read"] as? Bool ?? false) ? stamp.string(from: created) : nil
            item["minutesAgo"] = nil; item["read"] = nil
            return try decode(MailboxItem.self, item)
        }
        let items = all.filter { item in
            switch category {
            case "notifications": item.status == "notified"
            case "agent": item.sourceKind == "agent_inbox"
            case "external": item.sourceKind != "agent_inbox"
            default: true
            }
        }
        return MailboxPage(items: Array(items.dropFirst(offset).prefix(50)), unread: all.count { $0.unread }, hasMore: items.count > offset + 50)
    }

    /// A sample's stamp `minutesAgo` before the demo opened, kept on the calendar day those minutes name
    /// (under a day is today, under two is yesterday), so just after midnight the inbox still has a today.
    private func sampleStamp(minutesAgo: Int) -> Date {
        let today = calendar.startOfDay(for: opened)
        let day = calendar.date(byAdding: .day, value: -(minutesAgo / 1440), to: today) ?? today
        let nextDay = calendar.date(byAdding: .day, value: 1, to: day) ?? opened
        let latest = min(opened, nextDay.addingTimeInterval(-1))
        return min(max(opened.addingTimeInterval(-60 * Double(minutesAgo)), day), latest)
    }

    /// Sample board rows stamped relative to when the demo opened; resolving one moves it to Resolved.
    public func chatBoard() async throws -> [ChatBoardRow] {
        let stamp = ISO8601DateFormatter()
        let present = Set(records.compactMap { $0["id"] as? String })
        return try (strings["board"] as? [[String: Any]] ?? []).compactMap { fixture -> ChatBoardRow? in
            var row = fixture
            let id = row["chatId"] as! String
            guard present.contains(id) else { return nil }
            if let title = records.first(where: { $0["id"] as? String == id })?["title"] { row["title"] = title }
            row["lastActiveAt"] = stamp.string(from: opened.addingTimeInterval(-60 * Double(row["minutesAgo"] as? Int ?? 0)))
            row["minutesAgo"] = nil
            if runs[id] != nil { row["state"] = "running" }
            switch boardResolved[id] {
            case true?: row["state"] = "resolved"; row["waitingKind"] = nil; row["waitingReason"] = nil
            case false?: if row["state"] as? String == "resolved" { row["state"] = "idle" }
            case nil: break
            }
            return try decode(ChatBoardRow.self, row)
        }
    }

    @discardableResult
    public func readMailbox(ids: [Int]?, all: Bool) async throws -> Int? {
        let every = (strings["mailbox"] as? [[String: Any]] ?? []).compactMap { $0["id"] as? Int }
        for id in all ? every : ids ?? [] { mailboxRead[id] = true }
        return try await mailboxPage(category: "all", offset: 0).unread
    }

    @discardableResult
    public func unreadMailbox(ids: [Int]) async throws -> Int? {
        for id in ids { mailboxRead[id] = false }
        return try await mailboxPage(category: "all", offset: 0).unread
    }

    public func mailboxItemPayload(_ id: Int) async throws -> String {
        guard let item = (strings["mailbox"] as? [[String: Any]] ?? []).first(where: { ($0["id"] as? Int) == id }) else {
            throw ClientError.http(404)
        }
        return item["payload"] as? String ?? ""
    }

    public func chats() async throws -> [Chat] {
        for id in Array(runs.keys) { try advance(id) }
        let stamp = ISO8601DateFormatter()
        // Sample chats carry an age relative to when the demo opened; chats used since carry their own time.
        // Ages come from the fixture by id, so a demo saved before they existed still shows them.
        let ages = Dictionary((strings["chats"] as? [[String: Any]] ?? []).compactMap { fixture in
            (fixture["id"] as? String).flatMap { id in (fixture["minutesAgo"] as? Int).map { (id, $0) } }
        }, uniquingKeysWith: { first, _ in first })
        // Newest first, as the desktop lists them, so the times read in order.
        let summaries: [[String: Any]] = records.map { item in
            var summary = item; summary["messages"] = []
            // The desktop sends a summary of the latest message; the demo makes its own from the sample thread.
            summary["lastMessage"] = (item["messages"] as? [[String: Any]])?.reversed()
                .first { ["user", "assistant"].contains($0["role"] as? String) && !(($0["content"] as? String) ?? "").isEmpty }?["content"]
            if summary["updatedAt"] == nil, let minutes = (item["id"] as? String).flatMap({ ages[$0] }) {
                summary["updatedAt"] = stamp.string(from: opened.addingTimeInterval(-60 * Double(minutes)))
            }
            summary["minutesAgo"] = nil
            return summary
        }
        let time = { (item: [String: Any]) in (item["updatedAt"] as? String).flatMap(suzentParseDemoDate) ?? .distantPast }
        return try decode([Chat].self, summaries.enumerated().sorted { lhs, rhs in
            let (left, right) = (time(lhs.element), time(rhs.element))
            return left != right ? left > right : lhs.offset < rhs.offset
        }.map(\.element))
    }

    public func composer() async throws -> Chat {
        try decode(Chat.self, ["id": "", "title": "", "messages": [], "projectId": "demo-home",
                              "projectName": label("home"), "model": label("model"),
                              "models": [label("model"), label("alternate_model")]])
    }

    public func createChat(title: String, projectID: String? = nil) async throws -> Chat {
        let project = (try await projects()).first { $0.id == (projectID ?? "demo-home") }
        guard let project else { throw ClientError.http(400) }
        let item: [String: Any] = ["id": UUID().uuidString, "title": title, "messages": [], "isRunning": false,
                                  "updatedAt": ISO8601DateFormatter().string(from: .now),
                                  "projectId": project.id, "projectName": project.name, "model": label("model"),
                                  "models": [label("model"), label("alternate_model")]]
        records.insert(item, at: 0); try save()
        return try decode(Chat.self, item)
    }

    /// The demo never asks a blocking question, so there is nothing to answer.
    public func answerSurface(_ chatID: String, surfaceID: String, answer: [String: JSONValue]) async throws {}

    /// Only the trip conversation carries a sample plan; the rest show an empty one.
    public func overview(_ id: String) async throws -> ChatOverview {
        let sample = strings["overview"] as! [String: Any]
        guard id == "demo-trip" else {
            return try decode(ChatOverview.self, ["tasks": [], "context": ["categories": []]])
        }
        return try decode(ChatOverview.self, sample)
    }

    public func markRead(_ id: String) async throws {
        let i = try index(id)
        records[i]["unreadCount"] = 0
        if var status = records[i]["regent"] as? [String: Any] { status["unread"] = 0; records[i]["regent"] = status; try save() }
    }

    public func toolDetail(_ chatID: String, toolCallID: String) async throws -> ToolDetail {
        try await Task.sleep(for: .milliseconds(400))
        guard let details = strings["toolDetails"] as? [String: [String: String]], let detail = details[toolCallID],
              let args = detail["args"], let output = detail["output"] else { throw ClientError.invalidResponse }
        return ToolDetail(args: args, output: output)
    }

    /// Sample deliverables bundled with the app, each linked to the demo conversation that made it.
    private static let sampleFiles: [(resource: String, chat: String, daysAgo: Double)] = [
        ("demo-file-tram-28-route.png", "demo-trip", 0.1),
        ("demo-file-lisbon-itinerary.pdf", "demo-trip", 0.2),
        ("demo-file-weekend-budget.csv", "demo-trip", 0.3),
        ("demo-file-azulejo-palette.png", "demo-trip", 1.2),
        ("demo-file-tomorrow-priorities.md", "demo-note", 2.5),
    ]

    private func sampleURL(_ resource: String) -> URL? {
        let name = resource as NSString
        return Bundle.module.url(forResource: name.deletingPathExtension, withExtension: name.pathExtension)
    }

    /// A stable 32-hex id, the shape the desktop issues.
    private static func sampleID(_ resource: String) -> String {
        func fnv(_ bytes: some Sequence<UInt8>) -> UInt64 {
            bytes.reduce(UInt64(14_695_981_039_346_656_037)) { ($0 ^ UInt64($1)) &* 1_099_511_628_211 }
        }
        return String(format: "%016llx%016llx", fnv(resource.utf8), fnv(resource.utf8.reversed()))
    }

    private static let sampleTypes = ["png": "image/png", "pdf": "application/pdf", "csv": "text/csv", "md": "text/markdown"]

    public func desktopFiles() async throws -> [DesktopFile] {
        let projects = try await self.projects()
        let now = Date()
        return Self.sampleFiles.compactMap { sample in
            guard let url = sampleURL(sample.resource),
                  let size = try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize,
                  let chat = records.first(where: { $0["id"] as? String == sample.chat }) else { return nil }
            let name = String(sample.resource.dropFirst("demo-file-".count))
            let kind = name.hasSuffix(".png") ? "image" : "file"
            return DesktopFile(id: Self.sampleID(sample.resource), name: name, kind: kind,
                               contentType: Self.sampleTypes[(name as NSString).pathExtension] ?? "application/octet-stream", size: size,
                               modified: now.addingTimeInterval(-sample.daysAgo * 86_400),
                               projectName: projects.first { $0.id == chat["projectId"] as? String }?.name,
                               chatId: sample.chat, chatTitle: chat["title"] as? String)
        }
    }

    public func desktopFile(_ id: String, to destination: URL, maxWidth: Int? = nil, progress: @escaping @Sendable (Double) -> Void) async throws {
        guard let sample = Self.sampleFiles.first(where: { Self.sampleID($0.resource) == id }),
              let source = sampleURL(sample.resource) else { throw ClientError.http(404) }
        // A short, visible download, so the preview's progress can be seen offline.
        for step in 1...5 {
            try await Task.sleep(for: .milliseconds(120))
            progress(Double(step) / 5)
        }
        try? FileManager.default.removeItem(at: destination)
        try FileManager.default.copyItem(at: source, to: destination)
    }

    public func chat(_ id: String) async throws -> Chat {
        try advance(id)
        return try decode(Chat.self, records[try index(id)])
    }

    public func manageChat(_ id: String, action: String, value: String? = nil) async throws {
        try advance(id)
        let i = try index(id)
        guard runs[id] == nil else { throw ClientError.http(409) }
        switch action {
        case "pin", "unpin": records[i]["pinned"] = action == "pin"
        case "resolve", "reopen": boardResolved[id] = action == "resolve"
        case "rename":
            guard let value, !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { throw ClientError.http(400) }
            records[i]["title"] = value
        case "move":
            guard let project = (try await projects()).first(where: { $0.id == value }) else { throw ClientError.http(400) }
            records[i]["projectId"] = project.id; records[i]["projectName"] = project.name
        case "delete": records.remove(at: i)
        default: throw ClientError.http(400)
        }
        try save()
    }

    public func upload(_ attachments: [PendingAttachment], chatID: String) async throws -> [String] {
        _ = try index(chatID)
        guard attachments.count <= 10 else { throw ClientError.http(400) }
        return attachments.map { item in
            let id = UUID().uuidString
            uploads[id] = (chatID, ["filename": item.name, "mime_type": item.mimeType])
            return id
        }
    }

    public func send(_ text: String, chatID: String, model: String? = nil, attachments: [String] = []) async throws {
        try advance(chatID)
        let i = try index(chatID)
        guard runs[chatID] == nil else { throw ClientError.http(409) }
        guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !attachments.isEmpty else { throw ClientError.http(400) }
        guard attachments.allSatisfy({ uploads[$0]?.chat == chatID }) else { throw ClientError.http(400) }
        if let model {
            guard (records[i]["models"] as? [String] ?? []).contains(model) else { throw ClientError.http(400) }
            records[i]["model"] = model
        }
        var messages = records[i]["messages"] as? [[String: Any]] ?? []
        var user = message("user", text)
        user["files"] = attachments.compactMap { uploads[$0]?.file }
        messages.append(user)
        records[i]["messages"] = messages
        records[i]["updatedAt"] = ISO8601DateFormatter().string(from: .now)
        if messages.count == 1, !text.isEmpty { records[i]["title"] = String(text.prefix(60)) }
        let tool = records[i]["platform"] as? String != "focal" && matches(text, key: "keywords_tool")
        let reply = records[i]["platform"] as? String == "focal" ? label("regent_reply") : !attachments.isEmpty ? label("attachment") : matches(text, key: "keywords_trip") ? label("plan") : label("generic")
        runs[chatID] = Run(text: reply, pending: tool, tool: tool)
        records[i]["isRunning"] = true
        for id in attachments { uploads.removeValue(forKey: id) }
        let record = records.remove(at: i); records.insert(record, at: 0)
        try save()
    }

    public func approvals(_ id: String) async throws -> ApprovalState {
        _ = try index(id); try advance(id)
        let run = runs[id]
        let pending = run?.pending == true ? [approval(run!)] : []
        return ApprovalState(pending: pending, isRunning: run != nil)
    }

    public func decideApprovals(_ id: String, pending: [ApprovalRequest], choices: [String: String]) async throws {
        guard var run = runs[id], run.pending,
              pending.map(\.id) == [run.id], let action = choices[run.id], ["allow", "reject"].contains(action) else {
            throw ClientError.http(409)
        }
        run.pending = false; run.decision = action == "allow"
        run.text = label(action == "allow" ? "allowed" : "denied"); run.started = Date()
        runs[id] = run
    }

    public func stop(_ chatID: String) async throws {
        _ = try index(chatID)
        guard var run = runs[chatID] else { return }
        run.text = String(run.text.prefix(run.visible)) + label("stopped")
        runs[chatID] = run
        try finish(chatID)
    }

    public func steer(_ text: String, chatID: String, model: String? = nil) async throws {
        try await stop(chatID)
        try await send(text, chatID: chatID, model: model, attachments: [])
    }

    public func messageAction(_ id: String, index messageIndex: Int, action: String, text: String? = nil, model: String? = nil) async throws -> String {
        try advance(id)
        let i = try index(id)
        guard runs[id] == nil else { throw ClientError.http(409) }
        var messages = records[i]["messages"] as? [[String: Any]] ?? []
        guard messages.indices.contains(messageIndex) else { throw ClientError.http(400) }
        if action == "fork" {
            let target = try await createChat(title: "\(records[i]["title"] as? String ?? "") · \(label("branch"))", projectID: records[i]["projectId"] as? String)
            records[try index(target.id)]["messages"] = Array(messages.prefix(messageIndex + 1))
            try save(); return target.id
        }
        guard ["edit", "retry"].contains(action), let user = messages.lastIndex(where: { $0["role"] as? String == "user" }) else { throw ClientError.http(400) }
        let original = messages[user]
        let outgoing = action == "edit" ? (text ?? "") : original["content"] as? String ?? ""
        var issued: [String] = []
        for file in original["files"] as? [[String: String]] ?? [] {
            let token = UUID().uuidString; uploads[token] = (id, file); issued.append(token)
        }
        messages = Array(messages.prefix(user))
        records[i]["messages"] = messages
        try await send(outgoing, chatID: id, model: model, attachments: issued)
        return id
    }

    public func observe(_ chatID: String, activity: LiveActivityAccumulator?, onEvent: @Sendable (StreamEvent) async -> Void) async throws {
        try await observe(chatID) { event in
            await activity?.consume(event)
            await onEvent(event)
        }
    }

    public func observe(_ chatID: String, onEvent: @Sendable (StreamEvent) async -> Void) async throws {
        var emitted = 0
        var decision: Bool?
        guard let initial = runs[chatID] else { return }
        try await emit(["type": "STREAM_RESET"], to: onEvent)
        try await emit(["type": "THINKING_TEXT_MESSAGE_CONTENT", "delta": label("reasoning")], to: onEvent)
        try await emit(["type": "THINKING_END"], to: onEvent)
        if initial.tool {
            try await emit(["type": "CUSTOM", "name": "tool_approval_request", "value": ["toolCallId": initial.id,
                "toolName": label("approval_tool"), "args": label("approval_args")]], to: onEvent)
        }
        while let run = runs[chatID], run.id == initial.id {
            try Task.checkCancellation()
            if run.pending { try await Task.sleep(for: .milliseconds(80)); continue }
            if run.tool, run.decision != decision {
                decision = run.decision
                try await emit(["type": "CUSTOM", "name": "tool_approval_result", "value": ["toolCallId": run.id,
                    "status": run.decision == true ? "executed" : "rejected", "output": label(run.decision == true ? "allowed" : "denied")]], to: onEvent)
            }
            let count = min(run.text.count, Int(Date().timeIntervalSince(run.started) / streamDuration * Double(run.text.count)))
            if count > emitted {
                try await emit(["type": "TEXT_MESSAGE_CONTENT", "messageId": run.id,
                                "delta": String(run.text.dropFirst(emitted).prefix(count - emitted))], to: onEvent)
                emitted = count
                runs[chatID]?.visible = count
            }
            if count >= run.text.count { try finish(chatID); break }
            try await Task.sleep(for: .milliseconds(60))
        }
    }

    private func advance(_ id: String) throws {
        if let run = runs[id], !run.pending, Date().timeIntervalSince(run.started) >= streamDuration { try finish(id) }
    }

    private func finish(_ id: String) throws {
        guard let run = runs.removeValue(forKey: id) else { return }
        let i = try index(id)
        var parts: [[String: Any]] = [["type": "reasoning", "text": label("reasoning"), "state": "completed"]]
        if run.tool {
            parts.append(["type": "tool", "toolCallId": run.id, "toolName": label("approval_tool"),
                          "args": label("approval_args"), "output": run.decision == nil ? label("stopped") : label(run.decision == true ? "allowed" : "denied"),
                          "state": run.decision == true ? "completed" : "error"])
        }
        parts.append(["type": "text", "text": run.text, "citationSources": [["id": "demo-source", "type": "web",
                     "title": label("source_title"), "url": label("source_url"), "snippet": label("source_snippet")]]])
        var result = message("assistant", run.text, model: records[i]["model"] as? String)
        result["parts"] = parts
        result["_streaming_run_id"] = run.id
        result["run_started_at"] = ISO8601DateFormatter().string(from: run.started)
        result["run_finished_at"] = ISO8601DateFormatter().string(from: Date())
        result["run_active_seconds"] = max(0, Date().timeIntervalSince(run.started))
        var messages = records[i]["messages"] as? [[String: Any]] ?? []
        messages.append(result); records[i]["messages"] = messages; records[i]["isRunning"] = false
        try save()
    }

    private func approval(_ run: Run) -> ApprovalRequest {
        ApprovalRequest(id: run.id, kind: "tool", toolName: label("approval_tool"), args: label("approval_args"),
                        reason: label("approval_reason"), actions: [ApprovalAction(id: "allow", behavior: "allow"), ApprovalAction(id: "reject", behavior: "deny")])
    }
    private func label(_ key: String) -> String { strings[key] as? String ?? key }
    private func matches(_ text: String, key: String) -> Bool {
        (strings[key] as? [String] ?? []).contains { text.lowercased().contains($0) }
    }
    private func index(_ id: String) throws -> Int {
        guard let i = records.firstIndex(where: { $0["id"] as? String == id }) else { throw ClientError.http(404) }
        return i
    }
    private func message(_ role: String, _ text: String, model: String? = nil) -> [String: Any] {
        var result: [String: Any] = ["role": role, "content": text, "timestamp": ISO8601DateFormatter().string(from: Date())]
        if let model { result["model"] = model }
        return result
    }
    private func decode<T: Decodable>(_ type: T.Type, _ value: Any) throws -> T {
        try JSONDecoder().decode(type, from: JSONSerialization.data(withJSONObject: value))
    }
    private func save() throws {
        guard let storageURL else { return }
        try FileManager.default.createDirectory(at: storageURL.deletingLastPathComponent(), withIntermediateDirectories: true)
        try JSONSerialization.data(withJSONObject: ["version": 1, "chats": records]).write(to: storageURL, options: .atomic)
    }
    private func emit(_ value: [String: Any], to callback: @Sendable (StreamEvent) async -> Void) async throws {
        await callback(try decode(StreamEvent.self, value))
    }
}

private func suzentParseDemoDate(_ raw: String) -> Date? {
    let fractional = ISO8601DateFormatter()
    fractional.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    return fractional.date(from: raw) ?? ISO8601DateFormatter().date(from: raw)
}
