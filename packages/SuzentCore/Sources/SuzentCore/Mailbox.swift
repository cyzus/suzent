import Foundation

public struct MailboxItem: Decodable, Identifiable, Sendable, Equatable {
    public let id: Int
    public let source: String
    public let eventType: String
    public let summary: String
    public let payload: String
    public let status: String
    public let chatId: String?
    public let createdAt: String
    public let readAt: String?
    public var presentation: MailboxPresentation? = nil
    public var sourceKind: String? = nil
    /// The desktop's readable card for the event, worked out by the server from the payload.
    public var card: MailboxCard? = nil
    public var unread: Bool { status == "notified" && readAt == nil }
}

public struct MailboxBadge: Decodable, Sendable, Equatable, Hashable {
    public let label: String
    public let tone: String
    public let mono: Bool
}

/// `raw` labels are the payload's own keys; the rest are known fields the app translates.
public struct MailboxFact: Decodable, Sendable, Equatable, Hashable {
    public let label: String
    public let value: String
    public let mono: Bool
    public let raw: Bool
}

public struct MailboxCommit: Decodable, Sendable, Equatable, Hashable {
    public let sha: String
    public let message: String
    public let author: String?
}

public struct MailboxCard: Decodable, Sendable, Equatable {
    public let github: Bool
    public let badges: [MailboxBadge]
    public let facts: [MailboxFact]
    public let commits: [MailboxCommit]
    public let moreCommits: Int
    public let body: String?
    public let link: String?
    public var isEmpty: Bool { badges.isEmpty && facts.isEmpty && commits.isEmpty && body == nil && link == nil }
}

public struct MailboxPage: Decodable, Sendable {
    public let items: [MailboxItem]
    public let unread: Int
    public let hasMore: Bool
    public static let empty = MailboxPage(items: [], unread: 0, hasMore: false)
}

public func mailboxWindow(lastOffset: Int, fetch: @Sendable (Int) async throws -> MailboxPage) async throws -> MailboxPage {
    var items: [MailboxItem] = []
    var seen: Set<Int> = []
    var page = MailboxPage.empty
    for offset in stride(from: 0, through: lastOffset, by: 50) {
        page = try await fetch(offset)
        items.append(contentsOf: page.items.filter { seen.insert($0.id).inserted })
        if !page.hasMore { break }
    }
    return MailboxPage(items: items, unread: page.unread, hasMore: page.hasMore)
}
