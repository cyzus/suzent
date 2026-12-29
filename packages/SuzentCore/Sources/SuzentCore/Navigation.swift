import Foundation

public struct ChatPageQuery: Hashable, Sendable {
    public var kind: String
    public var value: String
    public init(_ kind: String = "recent", value: String = "") { self.kind = kind; self.value = value }
}

public struct ChatPage: Decodable, Sendable {
    public var chats: [Chat]
    public var total: Int
    public var nextOffset: Int?
    public init(chats: [Chat], total: Int, nextOffset: Int?) {
        self.chats = chats; self.total = total; self.nextOffset = nextOffset
    }
    public func appending(_ page: ChatPage) -> ChatPage {
        let incoming = Set(page.chats.map(\.id))
        return ChatPage(chats: chats.filter { !incoming.contains($0.id) } + page.chats,
                        total: page.total, nextOffset: page.nextOffset)
    }
}

public struct NavigationMetadata: Decodable, Sendable {
    public let regent: Chat?
    public let projects: [Project]
    public init(regent: Chat?, projects: [Project]) { self.regent = regent; self.projects = projects }
}

public struct InitialNavigation: Sendable {
    public let metadata: NavigationMetadata
    public let recent: ChatPage
    public let pinned: ChatPage
    public var chats: [Chat] { (metadata.regent.map { [$0] } ?? []) + pinned.chats + recent.chats }
}

public func localChatPage(_ chats: [Chat], query: ChatPageQuery, offset: Int, limit: Int) -> ChatPage {
    let rows = chats.filter { chat in
        guard !chat.isRegent else { return false }
        if query.kind == "search" { return chat.title.localizedCaseInsensitiveContains(query.value) }
        guard !chat.isScheduled else { return false }
        if query.kind == "pinned" { return chat.pinned == true }
        if chat.pinned == true { return false }
        return query.kind != "project" || chat.projectId == query.value
    }
    let page = Array(rows.dropFirst(offset).prefix(limit))
    let next = offset + page.count
    let expanded = expandLocalPageTrees(page, from: chats, kind: query.kind)
    return ChatPage(chats: expanded, total: rows.count, nextOffset: next < rows.count ? next : nil)
}

private func expandLocalPageTrees(_ primary: [Chat], from allChats: [Chat], kind: String) -> [Chat] {
    guard !primary.isEmpty else { return primary }
    let pool = allChats.filter { chat in
        !chat.isRegent && (kind == "search" || !chat.isScheduled)
    }
    let byID = Dictionary(pool.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    let order = Dictionary(pool.enumerated().map { ($0.element.id, $0.offset) }, uniquingKeysWith: { first, _ in first })
    let scheduledIDs = scheduledChatIDs(pool)

    func parentID(of chat: Chat) -> String? {
        if chat.isSubagent {
            guard let pid = chat.parentChatId, pid != chat.id, byID[pid] != nil else { return nil }
            return pid
        }
        if chat.isFork {
            guard let pid = chat.forkedFromChatId, pid != chat.id,
                  let parent = byID[pid], !scheduledIDs.contains(pid),
                  chat.projectId == nil || parent.projectId == nil || chat.projectId == parent.projectId
            else { return nil }
            return pid
        }
        return nil
    }

    var included = Set(primary.map(\.id))
    // 1. Walk upward so children keep their parent chain.
    for chat in primary {
        var chain: [String] = []
        var curr = parentID(of: chat)
        var seen: Set<String> = [chat.id]
        while let pid = curr, seen.insert(pid).inserted, let parent = byID[pid] {
            chain.append(pid)
            if kind == "pinned" {
                if parent.pinned == true {
                    included.formUnion(chain)
                    break
                }
            } else {
                included.insert(pid)
            }
            curr = parentID(of: parent)
        }
    }

    // 2. Walk downward so parents include their descendants.
    if kind != "search" {
        var childrenByParent: [String: [String]] = [:]
        for chat in pool {
            if let pid = parentID(of: chat) {
                childrenByParent[pid, default: []].append(chat.id)
            }
        }
        var queue = Array(included)
        var head = 0
        while head < queue.count {
            let pid = queue[head]
            head += 1
            for cid in childrenByParent[pid] ?? [] where included.insert(cid).inserted {
                queue.append(cid)
            }
        }
    }

    guard included.count > primary.count else { return primary }
    return included.compactMap { byID[$0] }.sorted { order[$0.id, default: Int.max] < order[$1.id, default: Int.max] }
}

public extension MobileClient {
    func chatPage(_ query: ChatPageQuery, offset: Int = 0, limit: Int = 30) async throws -> ChatPage {
        localChatPage(try await chats(), query: query, offset: offset, limit: limit)
    }
    func navigationMetadata() async throws -> NavigationMetadata {
        let rows = try await chats()
        let projects = try await projects().map { project in
            let members = rows.filter { $0.projectId == project.id && !$0.isRegent }
            return Project(id: project.id, name: project.name,
                           chatCount: members.filter { !$0.isScheduled && $0.pinned != true }.count,
                           running: members.contains { $0.isRunning == true },
                           unread: members.contains { ($0.unreadCount ?? 0) > 0 })
        }
        return NavigationMetadata(regent: rows.first { $0.isRegent }, projects: projects)
    }
    func chatStatuses(_ ids: [String]) async throws -> [Chat] {
        let allowed = Set(ids)
        return try await chats().filter { allowed.contains($0.id) }
    }
    func initialNavigation() async throws -> InitialNavigation {
        async let metadata = navigationMetadata()
        async let recent = chatPage(ChatPageQuery(), offset: 0, limit: 30)
        async let pinned = chatPage(ChatPageQuery("pinned"), offset: 0, limit: 30)
        return try await InitialNavigation(metadata: metadata, recent: recent, pinned: pinned)
    }
}
