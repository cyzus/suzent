import Foundation

public let maxSidebarVisualDepth = 2

public enum SidebarTreeRelation: String, Equatable, Sendable {
    case root
    case fork
    case subagent
}

public enum SidebarTreeStatus: Int, Comparable, Equatable, Sendable {
    case running = 1
    case question = 2
    case approval = 3

    public var kind: String {
        switch self {
        case .running: "running"
        case .question: "question"
        case .approval: "approval"
        }
    }

    public static func < (lhs: SidebarTreeStatus, rhs: SidebarTreeStatus) -> Bool {
        lhs.rawValue < rhs.rawValue
    }
}

public func pickHigherSidebarStatus(_ a: SidebarTreeStatus?, _ b: SidebarTreeStatus?) -> SidebarTreeStatus? {
    guard let a else { return b }
    guard let b else { return a }
    return b > a ? b : a
}

public func sidebarBoardStatuses(_ board: [ChatBoardRow]) -> [String: SidebarTreeStatus] {
    var result: [String: SidebarTreeStatus] = [:]
    for row in board {
        let status: SidebarTreeStatus?
        switch row.state {
        case .waiting:
            switch row.waitingKind {
            case "approval": status = .approval
            case "question": status = .question
            default: status = nil
            }
        case .running:
            status = .running
        case .idle, .resolved:
            status = nil
        }
        if let merged = pickHigherSidebarStatus(result[row.chatId], status) {
            result[row.chatId] = merged
        }
    }
    return result
}

public func sidebarProjectStatus(
    projectID: String,
    projectName: String,
    projectRunning: Bool,
    loadedRows: [SidebarChatEntry],
    board: [ChatBoardRow]
) -> SidebarTreeStatus? {
    var highest: SidebarTreeStatus? = projectRunning ? .running : nil
    for row in loadedRows {
        highest = pickHigherSidebarStatus(highest, row.status)
    }
    for row in board {
        let matchesProject = row.projectId == projectID || (row.projectId == nil && row.projectName == projectName)
        guard matchesProject else { continue }
        let rowStatus: SidebarTreeStatus?
        switch row.state {
        case .waiting:
            switch row.waitingKind {
            case "approval": rowStatus = .approval
            case "question": rowStatus = .question
            default: rowStatus = nil
            }
        case .running:
            rowStatus = .running
        case .idle, .resolved:
            rowStatus = nil
        }
        highest = pickHigherSidebarStatus(highest, rowStatus)
    }
    return highest
}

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
    public let relation: SidebarTreeRelation
    public let parentId: String?
    public let parentTitle: String?
    public let hasForkDescendant: Bool
    public let isLastSibling: Bool
    public let ancestorHasNext: [Bool]
    public let status: SidebarTreeStatus?
    public var id: String { chat.id }
    public var visualDepth: Int { min(depth, maxSidebarVisualDepth) }
    public var clamped: Bool { depth > maxSidebarVisualDepth }
    public var hasChildren: Bool { childCount > 0 }

    public init(
        chat: Chat,
        depth: Int,
        childCount: Int,
        root: Chat,
        isExpanded: Bool = false,
        relation: SidebarTreeRelation = .root,
        parentId: String? = nil,
        parentTitle: String? = nil,
        hasForkDescendant: Bool = false,
        isLastSibling: Bool = true,
        ancestorHasNext: [Bool] = [],
        status: SidebarTreeStatus? = nil
    ) {
        self.chat = chat
        self.depth = depth
        self.childCount = childCount
        self.root = root
        self.isExpanded = isExpanded
        self.relation = relation
        self.parentId = parentId
        self.parentTitle = parentTitle
        self.hasForkDescendant = hasForkDescendant
        self.isLastSibling = isLastSibling
        self.ancestorHasNext = ancestorHasNext
        self.status = status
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

private struct SidebarParentLink {
    let parentId: String
    let relation: SidebarTreeRelation
}

private func resolveSidebarParents(_ chats: [Chat]) -> [String: SidebarParentLink] {
    let byID = Dictionary(chats.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    let order = Dictionary(chats.enumerated().map { ($0.element.id, $0.offset) }, uniquingKeysWith: { first, _ in first })
    let scheduledIDs = scheduledChatIDs(chats)
    var parents: [String: SidebarParentLink] = [:]
    for chat in chats {
        let candidate: (Chat, SidebarTreeRelation)?
        if chat.isSubagent {
            candidate = byID[chat.parentChatId ?? ""].map { ($0, .subagent) }
        } else if chat.isFork {
            if let parent = byID[chat.forkedFromChatId ?? ""],
               !scheduledIDs.contains(parent.id),
               chat.projectId == nil || parent.projectId == nil || chat.projectId == parent.projectId {
                candidate = (parent, .fork)
            } else {
                candidate = nil
            }
        } else {
            candidate = nil
        }
        if let (parent, relation) = candidate, parent.id != chat.id {
            parents[chat.id] = SidebarParentLink(parentId: parent.id, relation: relation)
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
            current = parents[id]?.parentId
        }
        done.formUnion(path)
    }
    return parents
}

public func sidebarAncestorIDs(for chatID: String, in chats: [Chat]) -> Set<String> {
    let parents = resolveSidebarParents(chats)
    var ancestors = Set<String>()
    var current: String? = chatID
    while let id = current, let parent = parents[id]?.parentId, ancestors.insert(parent).inserted {
        current = parent
    }
    return ancestors
}

/// Drops `hidden` chats and the sub-agents beneath them. A hidden chat's forks stay, as rows of their own.
private func sidebarChatsLeft(_ chats: [Chat], hiding hidden: Set<String>) -> [Chat] {
    guard !hidden.isEmpty else { return chats }
    let byID = Dictionary(chats.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    return chats.filter { chat in
        var current: Chat? = chat
        var seen = Set<String>()
        while let item = current, seen.insert(item.id).inserted {
            if hidden.contains(item.id) { return false }
            current = item.isSubagent ? byID[item.parentChatId ?? ""] : nil
        }
        return true
    }
}

/// `hidden` names chats another section already shows, so the same chat is never listed twice.
public func sidebarChats(
    _ allChats: [Chat],
    search: String,
    expanded: Set<String>,
    collapsed: Set<String> = [],
    boardStatuses: [String: SidebarTreeStatus] = [:],
    hiding hidden: Set<String> = []
) -> [SidebarChatEntry] {
    let chats = sidebarChatsLeft(allChats, hiding: hidden)
    // Every chat, so a fork of a hidden one can still name it.
    let byID = Dictionary(allChats.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    let order = Dictionary(chats.enumerated().map { ($0.element.id, $0.offset) }, uniquingKeysWith: { first, _ in first })
    let parents = resolveSidebarParents(chats)
    var childrenByParent: [String: [Chat]] = [:]
    for chat in chats {
        guard let parentID = parents[chat.id]?.parentId else { continue }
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

    var forkDescendantCache: [String: Bool] = [:]
    func hasForkDescendants(_ id: String) -> Bool {
        if let cached = forkDescendantCache[id] { return cached }
        let hasFork = (childrenByParent[id] ?? []).contains { child in
            parents[child.id]?.relation == .fork || hasForkDescendants(child.id)
        }
        forkDescendantCache[id] = hasFork
        return hasFork
    }
    for chat in chats { _ = hasForkDescendants(chat.id) }

    func ownStatus(_ chat: Chat) -> SidebarTreeStatus? {
        let boardStatus = boardStatuses[chat.id]
        let runningStatus: SidebarTreeStatus? = chat.isRunning == true ? .running : nil
        return pickHigherSidebarStatus(boardStatus, runningStatus)
    }

    var descendantStatusCache: [String: SidebarTreeStatus] = [:]
    var descendantStatusComputed = Set<String>()
    func descendantStatus(_ id: String) -> SidebarTreeStatus? {
        if descendantStatusComputed.contains(id) { return descendantStatusCache[id] }
        var highest: SidebarTreeStatus? = nil
        for child in childrenByParent[id] ?? [] {
            highest = pickHigherSidebarStatus(highest, ownStatus(child))
            highest = pickHigherSidebarStatus(highest, descendantStatus(child.id))
            if highest == .approval { break }
        }
        descendantStatusComputed.insert(id)
        if let highest { descendantStatusCache[id] = highest }
        return highest
    }
    for chat in chats { _ = descendantStatus(chat.id) }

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

    func nonEmpty(_ text: String?) -> String? {
        guard let text, !text.isEmpty else { return nil }
        return text
    }

    var result: [SidebarChatEntry] = []
    func walk(
        _ chat: Chat,
        depth: Int,
        root: Chat,
        relation: SidebarTreeRelation,
        parentID: String?,
        parentTitle: String?,
        isLastSibling: Bool,
        ancestorHasNext: [Bool]
    ) {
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
        let expandedFlag = isOpen && !(query.isEmpty ? kids : matchingKids).isEmpty
        let rolledUp = (!kids.isEmpty && !expandedFlag) ? descendantStatus(chat.id) : nil
        let effectiveStatus = pickHigherSidebarStatus(ownStatus(chat), rolledUp)
        let resolvedParentTitle: String?
        if depth > 0 {
            resolvedParentTitle = nonEmpty(parentTitle)
        } else if chat.isFork {
            resolvedParentTitle = nonEmpty(byID[chat.forkedFromChatId ?? ""]?.title) ?? nonEmpty(chat.forkedFromChatTitle)
        } else if chat.isSubagent {
            resolvedParentTitle = nonEmpty(byID[chat.parentChatId ?? ""]?.title)
        } else {
            resolvedParentTitle = nil
        }

        result.append(SidebarChatEntry(
            chat: chat,
            depth: depth,
            childCount: countDescendants(chat.id),
            root: root,
            isExpanded: expandedFlag,
            relation: relation,
            parentId: parentID,
            parentTitle: resolvedParentTitle,
            hasForkDescendant: hasForkDescendants(chat.id),
            isLastSibling: isLastSibling,
            ancestorHasNext: ancestorHasNext,
            status: effectiveStatus
        ))
        if isOpen {
            for (idx, child) in matchingKids.enumerated() {
                let childRelation = parents[child.id]?.relation ?? .subagent
                let childIsLast = idx == matchingKids.count - 1
                let nextAncestors = depth == 0 ? [] : ancestorHasNext + [!isLastSibling]
                walk(
                    child,
                    depth: depth + 1,
                    root: root,
                    relation: childRelation,
                    parentID: chat.id,
                    parentTitle: chat.title,
                    isLastSibling: childIsLast,
                    ancestorHasNext: nextAncestors
                )
            }
        }
    }

    for chat in chats.filter({ parents[$0.id] == nil }).sorted(by: { bestOrder($0.id) < bestOrder($1.id) }) {
        walk(
            chat,
            depth: 0,
            root: chat,
            relation: .root,
            parentID: nil,
            parentTitle: nil,
            isLastSibling: true,
            ancestorHasNext: []
        )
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
    collapsed: Set<String> = [],
    boardStatuses: [String: SidebarTreeStatus] = [:]
) -> [ScheduledSidebarGroup] {
    let ids = scheduledChatIDs(chats)
    let source = chats.filter { ids.contains($0.id) }
    let allRows = sidebarChats(source, search: "", expanded: expanded, collapsed: collapsed, boardStatuses: boardStatuses)
    let searched = sidebarChats(source, search: search, expanded: expanded, collapsed: collapsed, boardStatuses: boardStatuses)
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

/// One day's slice of the recent list: its root chats, each followed by its visible descendants.
public struct SidebarDayGroup: Sendable {
    /// Midnight of the day in the calendar's time zone, or nil when the root's time could not be read.
    public let day: Date?
    public let rows: [SidebarChatEntry]
}

/// The local calendar day an ISO time falls on, as that day's start, or nil when it cannot be read.
public func sidebarLocalDay(_ raw: String?, calendar: Calendar) -> Date? {
    guard let raw else { return nil }
    let parser = ISO8601DateFormatter()
    parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    guard let date = parser.date(from: raw) ?? ISO8601DateFormatter().date(from: raw) else { return nil }
    return calendar.startOfDay(for: date)
}

/// Splits newest-first rows into runs of the same local day, judged by each root chat's last update.
/// Descendants stay with their root, so a tree never breaks across headings.
public func sidebarDayGroups(_ rows: [SidebarChatEntry], calendar: Calendar) -> [SidebarDayGroup] {
    var groups: [SidebarDayGroup] = []
    var day: Date?
    var current: [SidebarChatEntry] = []
    for entry in rows {
        if entry.depth == 0 {
            let entryDay = sidebarLocalDay(entry.chat.updatedAt, calendar: calendar)
            // The list is ordered by activity, which can put a chat dated later below an older one; such a chat
            // stays in the group it sits in, so each day heads at most one group.
            let older = entryDay.map { candidate in day.map { candidate < $0 } ?? true } ?? false
            if current.isEmpty {
                day = entryDay
            } else if older {
                groups.append(SidebarDayGroup(day: day, rows: current))
                current = []
                day = entryDay
            }
        }
        current.append(entry)
    }
    if !current.isEmpty { groups.append(SidebarDayGroup(day: day, rows: current)) }
    return groups
}
