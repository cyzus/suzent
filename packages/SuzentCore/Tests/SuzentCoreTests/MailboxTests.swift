import Foundation
import Testing
@testable import SuzentCore

@Test func mailboxUsesServerUnreadCountAndDistinguishesEventsFromNotifications() throws {
    let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
    let data = try Data(contentsOf: root.appendingPathComponent("mobile-contract/mailbox-fixture.json"))
    let page = try JSONDecoder().decode(MailboxPage.self, from: data)
    #expect(page.unread == 7)
    #expect(page.hasMore)
    #expect(page.items.map(\.unread) == [true, false, false])
    #expect(page.items[0].chatId == nil)
    #expect(page.items[1].chatId == "shared")
    #expect(page.items.map(\.sourceKind) == ["schedule", "agent_inbox", "webhook"])
}

@Test func legacyDesktopDoesNotAdvertiseMailbox() throws {
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    let data = Data(#"{"device":{"device_id":"phone","display_name":"Phone","platform":"ios","permissions":{"chat_ids":[],"all_chats":true,"create_chats":false,"send":false,"stop":false}},"client_protocol":1,"stream_protocols":[1]}"#.utf8)
    #expect(try decoder.decode(ClientSession.self, from: data).mailbox == nil)
}

@Test func mailboxUsesBackendThreadKeysAndPresentation() throws {
    struct Fixture: Decodable { let presentation: MailboxPresentation }
    let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
    let data = try Data(contentsOf: root.appendingPathComponent("mobile-contract/mailbox-thread-fixtures.json"))
    let fixtures = try JSONDecoder().decode([Fixture].self, from: data)
    #expect(!fixtures.isEmpty)
    let first = MailboxItem(id: 1, source: "any-webhook", eventType: "event", summary: "Old subject", payload: "{}", status: "notified", chatId: nil, createdAt: "2026-11-14T00:00:00Z", readAt: nil, presentation: fixtures[0].presentation)
    let latest = MailboxItem(id: 6, source: "any-webhook", eventType: "other", summary: "New subject", payload: "{}", status: "notified", chatId: nil, createdAt: "2026-11-14T00:00:00Z", readAt: "read", presentation: fixtures[0].presentation)
    let threads = mailboxThreads([first, latest, latest])
    #expect(threads.count == 1)
    #expect(threads[0].items.map(\.id) == [6, 1])
    #expect(threads[0].unreadIds == [1])
    #expect(first.display.title == fixtures[0].presentation.title)
    var legacy = first; legacy.presentation = nil
    var other = latest; other.presentation = nil
    #expect(mailboxThreads([legacy, other]).count == 2)
    #expect(legacy.display.title == "Old subject")
}

@Test func continuousMailboxDeduplicatesOverlappingPagesAndStopsAtEnd() async throws {
    let event: @Sendable (Int) -> MailboxItem = { id in
        MailboxItem(id: id, source: "github", eventType: "issues.opened", summary: "Title", payload: "{}", status: "notified", chatId: nil, createdAt: "2026-11-14T00:00:00Z", readAt: nil)
    }
    actor Calls {
        var offsets: [Int] = []
        func record(_ offset: Int) { offsets.append(offset) }
    }
    let calls = Calls()
    let result = try await mailboxWindow(lastOffset: 100) { offset in
        await calls.record(offset)
        return offset == 0 ? MailboxPage(items: [event(3), event(2)], unread: 7, hasMore: true)
            : MailboxPage(items: [event(2), event(1)], unread: 6, hasMore: false)
    }
    #expect(await calls.offsets == [0, 50])
    #expect(result.items.map(\.id) == [3, 2, 1])
    #expect(result.unread == 6)
    #expect(!result.hasMore)
}

private func inboxItem(_ id: Int, status: String = "routed", read: Bool = true, at createdAt: String = "2026-12-11T09:00:00Z",
                       thread: String? = nil, summary: String = "Title", card: MailboxCard? = nil) -> MailboxItem {
    MailboxItem(id: id, source: "src", eventType: "event", summary: summary, payload: "{}", status: status, chatId: nil,
                createdAt: createdAt, readAt: read ? createdAt : nil,
                presentation: MailboxPresentation(threadKey: thread, title: "Title", source: "src", context: nil, icon: "inbox", activity: nil, detail: nil),
                card: card)
}

@Test func inboxScopesSeparateUnreadFromWhatNeedsTheUser() {
    let threads = mailboxThreads([
        inboxItem(1, status: "notified", read: false),
        inboxItem(2, status: "notified"),
        inboxItem(3, status: "error"),
        inboxItem(4, status: "unrouted"),
        inboxItem(5),
    ])
    #expect(mailboxVisibleThreads(threads, scope: .all, archived: []).map(\.latest.id) == [5, 4, 3, 2, 1])
    #expect(mailboxVisibleThreads(threads, scope: .unread, archived: []).map(\.latest.id) == [1])
    #expect(mailboxVisibleThreads(threads, scope: .needsYou, archived: []).map(\.latest.id) == [4, 3, 1])
    #expect(mailboxVisibleThreads(threads, scope: .needsYou, archived: [3]).map(\.latest.id) == [4, 1])
}

@Test func archivedThreadReturnsWhenANewerEventArrives() {
    let old = mailboxThreads([inboxItem(1, thread: "t")])
    #expect(mailboxVisibleThreads(old, scope: .all, archived: [1]).isEmpty)
    let updated = mailboxThreads([inboxItem(1, thread: "t"), inboxItem(2, thread: "t")])
    #expect(mailboxVisibleThreads(updated, scope: .all, archived: [1]).map(\.latest.id) == [2])
}

@Test func inboxSectionsGroupByTheLatestEventsDay() throws {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = try #require(TimeZone(identifier: "UTC"))
    let now = try #require(mailboxDate("2026-12-11T12:00:00Z"))
    let threads = mailboxThreads([
        inboxItem(1, at: "2026-12-01T08:00:00Z"),
        inboxItem(2, at: "2026-12-10T23:59:00Z"),
        inboxItem(3, at: "2026-12-10T00:00:00.250Z"),
        inboxItem(4, at: "2026-12-11T00:00:00Z"),
        inboxItem(5, at: "2026-12-11T12:01:00Z"),
        inboxItem(6, at: "not a date"),
    ])
    let sections = mailboxSections(threads, now: now, calendar: calendar)
    #expect(sections.map(\.day) == [.today, .yesterday, .earlier])
    #expect(sections.map { $0.threads.map(\.latest.id) } == [[5, 4], [3, 2], [6, 1]])
    #expect(mailboxSections([], now: now, calendar: calendar).isEmpty)
}

@Test func snippetPrefersTheCardBodyAsPlainText() {
    let body = MailboxCard(github: false, badges: [], facts: [], commits: [], moreCommits: 0,
                           body: "## Summary\n\n- Fixes **the** [inbox](https://x.test) for `snake_case` names", link: nil)
    #expect(mailboxSnippet(inboxItem(1, card: body)) == "Summary Fixes the inbox for snake_case names")
    #expect(mailboxSnippet(inboxItem(2, summary: "Different summary")) == "Different summary")
    #expect(mailboxSnippet(inboxItem(3)) == nil)
    let facts = MailboxCard(github: false, badges: [], facts: [MailboxFact(label: "branch", value: "main", mono: true, raw: false)],
                            commits: [], moreCommits: 0, body: nil, link: nil)
    #expect(mailboxSnippet(inboxItem(4, card: facts)) == "main")
}

@Test func titleAndSnippetReadAsPlainTextWithoutRepeatingTheTitle() {
    let markdown = MailboxPresentation(threadKey: nil, title: "**Deploy** finished for `main`", source: "src", context: nil,
                                       icon: "inbox", activity: nil, detail: nil)
    let titled = MailboxItem(id: 1, source: "src", eventType: "event", summary: "Deploy finished for main at 10:02", payload: "{}",
                             status: "routed", chatId: nil, createdAt: "2026-12-11T09:00:00Z", readAt: nil,
                             presentation: markdown, card: nil)
    #expect(mailboxTitle(titled) == "Deploy finished for main")
    #expect(mailboxSnippet(titled) == nil)
    let restated = MailboxCard(github: false, badges: [], facts: [MailboxFact(label: "branch", value: "main", mono: true, raw: false)],
                               commits: [], moreCommits: 0, body: "Title, said again at length", link: nil)
    #expect(mailboxSnippet(inboxItem(2, card: restated)) == "main")
    #expect(mailboxSnippet(inboxItem(3, summary: "Tit")) == nil)
    #expect(mailboxSnippet(inboxItem(4, summary: "Deploy ran")) == "Deploy ran")
}

@MainActor @Test func demoInboxHasSampleThreadsAndKeepsReadState() async throws {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = try #require(TimeZone(identifier: "UTC"))
    let now = try #require(mailboxDate("2026-12-11T15:30:00Z"))
    let client = try DemoClient(language: "en", now: now, calendar: calendar)
    let session = try await client.clientSession()
    #expect(session.mailbox == 1 && session.supportsMailboxUnread)
    let page = try await client.mailboxPage(category: "all", offset: 0)
    let threads = mailboxThreads(page.items)
    #expect(threads.count >= 6)
    #expect(Set(mailboxSections(threads, now: now, calendar: calendar).map(\.day)) == [.today, .yesterday, .earlier])
    #expect(page.unread == 2)
    let unread = threads.flatMap(\.unreadIds)
    try await client.readMailbox(ids: [unread[0]], all: false)
    #expect(try await client.mailboxPage(category: "all", offset: 0).unread == 1)
    try await client.unreadMailbox(ids: [unread[0]])
    #expect(try await client.mailboxPage(category: "notifications", offset: 0).unread == 2)
    try await client.readMailbox(ids: nil, all: true)
    #expect(try await client.mailboxPage(category: "agent", offset: 0).unread == 0)
}

@MainActor @Test(arguments: [
    ("Asia/Shanghai", "2026-12-11T00:05:00+08:00"),
    ("America/Los_Angeles", "2026-12-11T00:00:30-08:00"),
    ("America/Los_Angeles", "2026-12-11T23:59:30-08:00"),
])
func demoInboxKeepsEveryDayAroundMidnight(zone: String, at stamp: String) async throws {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = try #require(TimeZone(identifier: zone))
    let now = try #require(mailboxDate(stamp))
    let client = try DemoClient(language: "en", now: now, calendar: calendar)
    let items = try await client.mailboxPage(category: "all", offset: 0).items
    let sections = mailboxSections(mailboxThreads(items), now: now, calendar: calendar)
    #expect(sections.map(\.day) == [.today, .yesterday, .earlier])
    #expect(items.allSatisfy { mailboxDate($0.createdAt).map { $0 <= now } == true })
}

@Test func mergeMailboxPageAppendsOnlyUnseenItemsAndPreservesInlineChats() {
    let first = MailboxItem(id: 10, source: "github", eventType: "push", summary: "A", payload: "short",
                            status: "notified", chatId: "c1", createdAt: "2026-12-11T09:00:00Z", readAt: nil,
                            hasPayload: true, payloadTruncated: true)
    let overlap = MailboxItem(id: 9, source: "github", eventType: "push", summary: "B", payload: "{}",
                              status: "routed", chatId: "c1", createdAt: "2026-12-11T08:00:00Z", readAt: nil)
    let older = MailboxItem(id: 8, source: "github", eventType: "push", summary: "C", payload: "ok",
                            status: "routed", chatId: "c2", createdAt: "2026-12-11T07:00:00Z", readAt: nil)
    let c1 = Chat(id: "c1", title: "One")
    let c2 = Chat(id: "c2", title: "Two")
    let p1 = MailboxPage(items: [first, overlap], unread: 3, hasMore: true, chats: [c1])
    let p2 = MailboxPage(items: [overlap, older], unread: 2, hasMore: false, chats: [c2])
    let merged = mergeMailboxPage(p1, appending: p2)
    #expect(merged.items.map(\.id) == [10, 9, 8])
    #expect(merged.unread == 2)
    #expect(!merged.hasMore)
    #expect(Set((merged.chats ?? []).map(\.id)) == ["c1", "c2"])
    #expect(first.hasRawPayload && first.needsPayloadFetch)
    #expect(!overlap.hasRawPayload && !overlap.needsPayloadFetch)
    #expect(first.withPayload("full").needsPayloadFetch == false)
    #expect(first.withReadAt("2026-12-11T10:00:00Z").unread == false)
}

@Test func sessionDecodesNewPerformanceCapabilitiesAndUnreadCount() throws {
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    let raw = #"{"device":{"device_id":"phone","display_name":"Phone","platform":"ios","permissions":{"chat_ids":[],"all_chats":true,"create_chats":false,"send":false,"stop":false}},"client_protocol":1,"stream_protocols":[1],"mailbox":1,"mailbox_unread":1,"mailbox_item":1,"mailbox_unread_count":4,"artifact_thumbs":1}"#
    let session = try decoder.decode(ClientSession.self, from: Data(raw.utf8))
    #expect(session.supportsMailboxItem)
    #expect(session.supportsArtifactThumbs)
    #expect(session.mailboxUnreadCount == 4)
}

@Test func mergeMailboxRefreshRetainsTailOnlyWhenOverlapping() {
    func item(_ id: Int) -> MailboxItem {
        MailboxItem(id: id, source: "github", eventType: "push", summary: "Item \(id)", payload: "{}",
                    status: "routed", chatId: nil, createdAt: "2026-12-11T09:00:00Z", readAt: nil)
    }
    let existing = MailboxPage(items: [item(100), item(99), item(50), item(1)], unread: 0, hasMore: false)

    // Overlapping refresh (5 new items arrived on top of existing window) retains cached tail cleanly.
    let overlappingFresh = MailboxPage(items: [item(105), item(100), item(99)], unread: 2, hasMore: true)
    let kept = mergeMailboxRefresh(existing, with: overlappingFresh)
    #expect(kept.items.map(\.id) == [105, 100, 99, 50, 1])
    #expect(kept.unread == 2)
    #expect(!kept.hasMore)

    // Non-overlapping refresh (gap of >1 page) resets to fresh page so intervening events stay reachable.
    let gappedFresh = MailboxPage(items: [item(160), item(111)], unread: 5, hasMore: true)
    let reset = mergeMailboxRefresh(existing, with: gappedFresh)
    #expect(reset.items.map(\.id) == [160, 111])
    #expect(reset.unread == 5)
    #expect(reset.hasMore)
}
