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
    /// Whether this event carries a non-empty raw payload that can be inspected in detail.
    public var hasPayload: Bool? = nil
    /// True when the list response shortened `payload` and the full body loads on demand.
    public var payloadTruncated: Bool? = nil
    public var unread: Bool { status == "notified" && readAt == nil }

    public var hasRawPayload: Bool {
        if let hasPayload { return hasPayload }
        let trimmed = payload.trimmingCharacters(in: .whitespacesAndNewlines)
        return !trimmed.isEmpty && trimmed != "{}"
    }

    public var needsPayloadFetch: Bool { payloadTruncated == true }

    public func withReadAt(_ value: String?) -> MailboxItem {
        MailboxItem(id: id, source: source, eventType: eventType, summary: summary, payload: payload,
                    status: status, chatId: chatId, createdAt: createdAt, readAt: value,
                    presentation: presentation, sourceKind: sourceKind, card: card,
                    hasPayload: hasPayload, payloadTruncated: payloadTruncated)
    }

    public func withPayload(_ fullPayload: String) -> MailboxItem {
        MailboxItem(id: id, source: source, eventType: eventType, summary: summary, payload: fullPayload,
                    status: status, chatId: chatId, createdAt: createdAt, readAt: readAt,
                    presentation: presentation, sourceKind: sourceKind, card: card,
                    hasPayload: !fullPayload.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                    payloadTruncated: false)
    }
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
    /// Conversations referenced by this page, inlined by newer desktops to avoid a second roundtrip.
    public var chats: [Chat]? = nil
    public static let empty = MailboxPage(items: [], unread: 0, hasMore: false)

    public init(items: [MailboxItem], unread: Int, hasMore: Bool, chats: [Chat]? = nil) {
        self.items = items
        self.unread = unread
        self.hasMore = hasMore
        self.chats = chats
    }
}

public func mergeMailboxPage(_ existing: MailboxPage, appending next: MailboxPage) -> MailboxPage {
    var seen = Set(existing.items.map(\.id))
    let combined = existing.items + next.items.filter { seen.insert($0.id).inserted }
    let chats: [Chat]? = switch (existing.chats, next.chats) {
    case (let lhs?, let rhs?):
        Array(Dictionary((lhs + rhs).map { ($0.id, $0) }, uniquingKeysWith: { _, latest in latest }).values)
    case (let lhs?, nil): lhs
    case (nil, let rhs?): rhs
    case (nil, nil): nil
    }
    return MailboxPage(items: combined, unread: next.unread, hasMore: next.hasMore, chats: chats)
}

/// Retains older cached items after refreshing page 0 only when the fresh page overlaps the cached
/// window; if more than one page of new events arrived, resets to the fresh page so nothing is skipped.
public func mergeMailboxRefresh(_ existing: MailboxPage, with fresh: MailboxPage) -> MailboxPage {
    guard !existing.items.isEmpty,
          let oldestFresh = fresh.items.map(\.id).min(),
          let newestExisting = existing.items.map(\.id).max(),
          oldestFresh <= newestExisting else {
        return fresh
    }
    let tail = existing.items.filter { $0.id < oldestFresh }
    let hasMore = tail.isEmpty ? fresh.hasMore : existing.hasMore
    return MailboxPage(items: fresh.items + tail, unread: fresh.unread, hasMore: hasMore, chats: fresh.chats)
}

public func mailboxWindow(lastOffset: Int, fetch: @Sendable (Int) async throws -> MailboxPage) async throws -> MailboxPage {
    var items: [MailboxItem] = []
    var seen: Set<Int> = []
    var chats: [String: Chat]? = nil
    var page = MailboxPage.empty
    for offset in stride(from: 0, through: lastOffset, by: 50) {
        page = try await fetch(offset)
        items.append(contentsOf: page.items.filter { seen.insert($0.id).inserted })
        if let pageChats = page.chats {
            var map = chats ?? [:]
            for chat in pageChats { map[chat.id] = chat }
            chats = map
        }
        if !page.hasMore { break }
    }
    return MailboxPage(items: items, unread: page.unread, hasMore: page.hasMore, chats: chats.map { Array($0.values) })
}
