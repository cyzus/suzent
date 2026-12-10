import Foundation

public let maxSidebarVisualDepth = 2

public extension Chat {
    var isSubagent: Bool { platform?.lowercased() == "subagent" }
    var isScheduled: Bool { platform?.lowercased() == "cron" }
    var isFork: Bool { !isSubagent && !(forkedFromChatId ?? "").isEmpty }
}

public struct SidebarChatEntry: Identifiable, Sendable {
    public let chat: Chat
    public let depth: Int
    public let childCount: Int
    public let root: Chat
    public let isExpanded: Bool
    public var id: String { chat.id }
    public var visualDepth: Int { min(depth, maxSidebarVisualDepth) }
    public var clamped: Bool { depth > maxSidebarVisualDepth }

    public init(chat: Chat, depth: Int, childCount: Int, root: Chat, isExpanded: Bool = false) {
        self.chat = chat
        self.depth = depth
        self.childCount = childCount
        self.root = root
        self.isExpanded = isExpanded
    }
}

public func scheduledChatIDs(_ chats: [Chat]) -> Set<String> {
    let byID = Dictionary(chats.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    return Set(chats.filter { chat in
        var current: Chat? = chat
        var seen = Set<String>()
        while let item = current, seen.insert(item.id).inserted {
            if item.isScheduled { return true }
            current = item.isSubagent ? byID[item.parentChatId ?? ""] : nil
        }
        return false
    }.map(\.id))
}

private func resolveSidebarParents(_ chats: [Chat]) -> [String: String] {
    let byID = Dictionary(chats.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    let order = Dictionary(chats.enumerated().map { ($0.element.id, $0.offset) }, uniquingKeysWith: { first, _ in first })
    let scheduledIDs = scheduledChatIDs(chats)
    var parents: [String: String] = [:]
    for chat in chats {
        let candidate: Chat?
        if chat.isSubagent {
            candidate = byID[chat.parentChatId ?? ""]
        } else if chat.isFork {
            if let parent = byID[chat.forkedFromChatId ?? ""],
               !scheduledIDs.contains(parent.id),
               chat.projectId == nil || parent.projectId == nil || chat.projectId == parent.projectId {
                candidate = parent
            } else {
                candidate = nil
            }
        } else {
            candidate = nil
        }
        if let candidate, candidate.id != chat.id {
            parents[chat.id] = candidate.id
        }
    }
    var done = Set<String>()
    for startID in Array(parents.keys) where !done.contains(startID) {
        var path: [String] = []
        var current: String? = startID
        while let id = current, parents[id] != nil, !done.contains(id) {
            if let cycleAt = path.firstIndex(of: id) {
                if let winner = path[cycleAt...].min(by: { order[$0, default: 0] < order[$1, default: 0] }) {
                    parents.removeValue(forKey: winner)
                }
                break
            }
            path.append(id)
            current = parents[id]
        }
        done.formUnion(path)
    }
    return parents
}

public func sidebarAncestorIDs(for chatID: String, in chats: [Chat]) -> Set<String> {
    let parents = resolveSidebarParents(chats)
    var ancestors = Set<String>()
    var current: String? = chatID
    while let id = current, let parent = parents[id], ancestors.insert(parent).inserted {
        current = parent
    }
    return ancestors
}

public func sidebarChats(
    _ chats: [Chat],
    search: String,
    expanded: Set<String>,
    collapsed: Set<String> = []
) -> [SidebarChatEntry] {
    let order = Dictionary(chats.enumerated().map { ($0.element.id, $0.offset) }, uniquingKeysWith: { first, _ in first })
    let parents = resolveSidebarParents(chats)
    var childrenByParent: [String: [Chat]] = [:]
    for chat in chats {
        guard let parentID = parents[chat.id] else { continue }
        childrenByParent[parentID, default: []].append(chat)
    }

    var bestOrders: [String: Int] = [:]
    func bestOrder(_ id: String) -> Int {
        if let cached = bestOrders[id] { return cached }
        let own = order[id, default: Int.max]
        let childMin = (childrenByParent[id] ?? []).map { bestOrder($0.id) }.min() ?? Int.max
        let best = min(own, childMin)
        bestOrders[id] = best
        return best
    }
    for chat in chats { _ = bestOrder(chat.id) }
    for key in Array(childrenByParent.keys) {
        childrenByParent[key]?.sort { bestOrder($0.id) < bestOrder($1.id) }
    }

    var descendantCounts: [String: Int] = [:]
    func countDescendants(_ id: String) -> Int {
        if let cached = descendantCounts[id] { return cached }
        let total = (childrenByParent[id] ?? []).reduce(0) { $0 + 1 + countDescendants($1.id) }
        descendantCounts[id] = total
        return total
    }
    for chat in chats { _ = countDescendants(chat.id) }

    let query = search.trimmingCharacters(in: .whitespacesAndNewlines)
    var subtreeMatches: [String: Bool] = [:]
    func hasMatch(_ chat: Chat) -> Bool {
        if let cached = subtreeMatches[chat.id] { return cached }
        let matched = query.isEmpty
            || chat.title.localizedCaseInsensitiveContains(query)
            || (childrenByParent[chat.id] ?? []).contains { hasMatch($0) }
        subtreeMatches[chat.id] = matched
        return matched
    }
    if !query.isEmpty {
        for chat in chats { _ = hasMatch(chat) }
    }

    var result: [SidebarChatEntry] = []
    func walk(_ chat: Chat, depth: Int, root: Chat) {
        guard query.isEmpty || hasMatch(chat) else { return }
        let kids = childrenByParent[chat.id] ?? []
        let matchingKids = query.isEmpty ? kids : kids.filter { hasMatch($0) }
        let defaultExpanded = kids.contains { $0.isFork }
        let isOpen: Bool
        if !query.isEmpty {
            isOpen = !matchingKids.isEmpty
        } else if expanded.contains(chat.id) {
            isOpen = true
        } else if collapsed.contains(chat.id) {
            isOpen = false
        } else {
            isOpen = defaultExpanded
        }
        result.append(SidebarChatEntry(
            chat: chat,
            depth: depth,
            childCount: countDescendants(chat.id),
            root: root,
            isExpanded: isOpen && !kids.isEmpty
        ))
        if isOpen {
            for child in matchingKids {
                walk(child, depth: depth + 1, root: root)
            }
        }
    }

    for chat in chats.filter({ parents[$0.id] == nil }).sorted(by: { bestOrder($0.id) < bestOrder($1.id) }) {
        walk(chat, depth: 0, root: chat)
    }
    return result
}

/// Desktop parity: a failure is resolved once the chat was updated after the run finished.
public extension ScheduledTask {
    var failureHandled: Bool {
        guard hasError, let finished = lastRunFinishedAt, let updated = chatUpdatedAt else { return false }
        guard let finish = SidebarPresentationDate.parse(finished),
              let chat = SidebarPresentationDate.parse(updated) else { return false }
        return chat > finish
    }

    /// True while a failure still needs attention; a handled one stops ranking and reading as failed.
    var unresolvedError: Bool { hasError && !failureHandled }
}

enum SidebarPresentationDate {
    static func parse(_ raw: String) -> Date? {
        let parser = ISO8601DateFormatter()
        parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return parser.date(from: raw) ?? ISO8601DateFormatter().date(from: raw)
    }
}

/// Desktop automation order: unresolved failures first, then active tasks, then paused
/// ones, each group by next run (tasks without a next run last).
private func scheduledTaskRank(_ task: ScheduledTask) -> Int {
    task.unresolvedError ? 0 : (task.active ? 1 : 2)
}

private func scheduledTaskNextRun(_ task: ScheduledTask) -> TimeInterval {
    guard let raw = task.nextRunAt else { return .greatestFiniteMagnitude }
    let parser = ISO8601DateFormatter()
    parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    let date = parser.date(from: raw) ?? ISO8601DateFormatter().date(from: raw)
    return date?.timeIntervalSince1970 ?? .greatestFiniteMagnitude
}

public func orderedScheduledTasks(_ tasks: [ScheduledTask]) -> [ScheduledTask] {
    tasks.enumerated()
        .sorted { left, right in
            let leftRank = scheduledTaskRank(left.element)
            let rightRank = scheduledTaskRank(right.element)
            if leftRank != rightRank { return leftRank < rightRank }
            let leftNext = scheduledTaskNextRun(left.element)
            let rightNext = scheduledTaskNextRun(right.element)
            if leftNext != rightNext { return leftNext < rightNext }
            return left.offset < right.offset
        }
        .map(\.element)
}

public struct ScheduledSidebarGroup: Identifiable, Sendable {
    public let task: ScheduledTask?
    public let root: SidebarChatEntry?
    public let children: [SidebarChatEntry]
    public var id: String { task.map { "task:\($0.id)" } ?? "chat:\(root?.id ?? "")" }
}

public func scheduledSidebarGroups(
    _ chats: [Chat],
    tasks: [ScheduledTask],
    search: String,
    expanded: Set<String>,
    collapsed: Set<String> = []
) -> [ScheduledSidebarGroup] {
    let ids = scheduledChatIDs(chats)
    let source = chats.filter { ids.contains($0.id) }
    let allRows = sidebarChats(source, search: "", expanded: expanded, collapsed: collapsed)
    let searched = sidebarChats(source, search: search, expanded: expanded, collapsed: collapsed)
    let query = search.trimmingCharacters(in: .whitespacesAndNewlines)
    var result: [ScheduledSidebarGroup] = []
    let ordered = orderedScheduledTasks(tasks)
    let taskChatIDs = Set(ordered.compactMap(\.chatId))
    for task in ordered {
        let matches = query.isEmpty || task.name.localizedCaseInsensitiveContains(query)
        let rows = (matches ? allRows : searched).filter { $0.root.id == task.chatId }
        guard matches || !rows.isEmpty else { continue }
        result.append(ScheduledSidebarGroup(task: task, root: rows.first { $0.depth == 0 }, children: rows.filter { $0.depth > 0 }))
    }
    for root in searched where root.depth == 0 && !taskChatIDs.contains(root.id) {
        result.append(ScheduledSidebarGroup(task: nil, root: root, children: searched.filter { $0.root.id == root.id && $0.depth > 0 }))
    }
    return result
}
