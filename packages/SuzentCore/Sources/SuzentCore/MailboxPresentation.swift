import Foundation

public struct MailboxPresentation: Decodable, Sendable, Equatable {
    public let threadKey: String?
    public let title: String
    public let source: String
    public let context: String?
    public let icon: String
    public let activity: String?
    public let detail: String?
}

public extension MailboxItem {
    var display: MailboxPresentation {
        presentation ?? MailboxPresentation(threadKey: nil, title: summary, source: source, context: nil, icon: "inbox", activity: nil, detail: nil)
    }
}

public struct MailboxThread: Identifiable, Sendable {
    public let id: String
    public let items: [MailboxItem]
    public var latest: MailboxItem { items[0] }
    public var unreadIds: [Int] { items.filter(\.unread).map(\.id) }
}

public func mailboxThreads(_ items: [MailboxItem]) -> [MailboxThread] {
    var groups: [String: [MailboxItem]] = [:]
    var order: [String] = []
    var seen: Set<Int> = []
    for item in items.sorted(by: { $0.id > $1.id }) where seen.insert(item.id).inserted {
        let key = item.presentation?.threadKey.flatMap { $0.isEmpty ? nil : $0 } ?? "item:\(item.id)"
        if groups[key] == nil { order.append(key) }
        groups[key, default: []].append(item)
    }
    return order.map { MailboxThread(id: $0, items: groups[$0]!) }
}

/// The inbox's primary view of its threads: what is still unread, everything, or what waits on the user.
public enum MailboxScope: String, CaseIterable, Sendable {
    case unread, all, needsYou
}

public extension MailboxThread {
    var isUnread: Bool { !unreadIds.isEmpty }
    /// An unread notification, a failed hand-off, or an event no rule picked up: each waits on the user.
    var needsYou: Bool { isUnread || latest.status == "error" || latest.status == "unrouted" }

    func matches(_ scope: MailboxScope) -> Bool {
        switch scope {
        case .unread: isUnread
        case .all: true
        case .needsYou: needsYou
        }
    }
}

public enum MailboxDay: Sendable, Equatable { case today, yesterday, earlier }

public struct MailboxSection: Identifiable, Sendable {
    public let day: MailboxDay
    public let threads: [MailboxThread]
    public var id: MailboxDay { day }
}

/// Parses the desktop's ISO 8601 stamps, with or without fractional seconds.
public func mailboxDate(_ raw: String) -> Date? {
    let fractional = ISO8601DateFormatter()
    fractional.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    return fractional.date(from: raw) ?? ISO8601DateFormatter().date(from: raw)
}

/// Threads in their existing order, grouped by the day of their latest event. A stamp a little ahead of the
/// phone's clock still counts as today, and one that cannot be read falls under earlier.
public func mailboxSections(_ threads: [MailboxThread], now: Date = Date(), calendar: Calendar = .current) -> [MailboxSection] {
    let today = calendar.startOfDay(for: now)
    let yesterday = calendar.date(byAdding: .day, value: -1, to: today) ?? today
    var buckets: [MailboxDay: [MailboxThread]] = [:]
    for thread in threads {
        let day: MailboxDay = switch mailboxDate(thread.latest.createdAt) {
        case let date? where date >= today: .today
        case let date? where date >= yesterday: .yesterday
        default: .earlier
        }
        buckets[day, default: []].append(thread)
    }
    return [MailboxDay.today, .yesterday, .earlier].compactMap { day in
        buckets[day].map { MailboxSection(day: day, threads: $0) }
    }
}

/// Threads to list for a scope, leaving out those archived on this phone at their current latest event.
public func mailboxVisibleThreads(_ threads: [MailboxThread], scope: MailboxScope, archived: Set<Int>) -> [MailboxThread] {
    threads.filter { $0.matches(scope) && !archived.contains($0.latest.id) }
}

/// The title as plain words: agents often write it in markdown.
public func mailboxTitle(_ item: MailboxItem) -> String {
    let plain = mailboxPlainText(item.display.title)
    return plain.isEmpty ? item.display.title : plain
}

/// A short plain-text preview of what an event says, beyond its title.
public func mailboxSnippet(_ item: MailboxItem) -> String? {
    let title = mailboxTitle(item)
    // A body that only restates the title would print the same words twice.
    func repeats(_ text: String) -> Bool {
        !title.isEmpty && (text.hasPrefix(String(title.prefix(24))) || title.hasPrefix(String(text.prefix(24))))
    }
    if let body = item.card?.body.map(mailboxPlainText), !body.isEmpty, !repeats(body) { return body }
    let summary = mailboxPlainText(item.summary)
    if !summary.isEmpty, !repeats(summary) { return summary }
    let facts = item.card?.facts.prefix(3).map(\.value).filter { !$0.isEmpty } ?? []
    return facts.isEmpty ? nil : facts.joined(separator: " · ")
}

/// Markdown reduced to its words on one line: no headings, quotes, list marks, emphasis or link targets.
public func mailboxPlainText(_ markdown: String) -> String {
    var text = markdown.replacingOccurrences(of: #"!?\[([^\]]*)\]\([^)]*\)"#, with: "$1", options: .regularExpression)
    text = text.replacingOccurrences(of: #"(?m)^\s{0,3}(#{1,6}|>|[-*+]|\d+[.)])\s+"#, with: "", options: .regularExpression)
    text = text.replacingOccurrences(of: #"[*`~]{1,3}"#, with: "", options: .regularExpression)
    text = text.replacingOccurrences(of: #"<[^>]+>"#, with: "", options: .regularExpression)
    return text.split(whereSeparator: \.isWhitespace).joined(separator: " ")
}
