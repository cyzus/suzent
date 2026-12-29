import Foundation
import Testing
@testable import SuzentCore

@Test func regentBriefUsesLocalFiveAndFollowingReply() throws {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = try #require(TimeZone(secondsFromGMT: 8 * 3600))
    let now = try #require(ISO8601DateFormatter().date(from: "2026-12-29T02:00:00Z"))
    let messages = try JSONDecoder().decode([ChatMessage].self, from: Data("""
    [{"role":"user","content":"Hi"},{"role":"assistant","content":"Hello","timestamp":"2026-12-28T20:59:00Z"}]
    """.utf8))
    let chats = (1...7).map { ChatBoardRow(chatId: String($0), title: "Chat", state: .idle, lastActiveAt: "2026-12-29T00:00:00") }
    let done = try JSONDecoder().decode(ChatBoardRow.self, from: Data("""
    {"chatId":"done","title":"Done","state":"resolved","resolvedAt":"2026-12-28T10:00:00Z","openTasks":0,"doneTasks":1}
    """.utf8))
    let rows = chats + [done, ChatBoardRow(chatId: "wait", title: "Wait", state: .waiting)]
    let brief = try #require(RegentBrief(chats: rows, messages: messages, now: now, calendar: calendar))
    #expect(!brief.talkedToday)
    #expect(brief.items.first?.id == "done")
    #expect(brief.items.count == 5 && brief.more == 3 && brief.waiting == 1)
    let today = messages + [ChatMessage(role: "user", content: "Hi again")]
    #expect(RegentBrief(chats: rows, messages: today, now: now, calendar: calendar)?.talkedToday == true)
    #expect(RegentBrief(chats: [], messages: [], now: now, calendar: calendar) == nil)
}

@Test func regentBriefLimitsOldHistoryAndReadsActionsOnlyWhenAdvertised() throws {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = try #require(TimeZone(secondsFromGMT: 0))
    let messages = try JSONDecoder().decode([ChatMessage].self, from: Data("""
    [{"role":"user","content":"Hi","timestamp":"2026-12-01T05:00:00Z"}]
    """.utf8))
    let board = try JSONDecoder().decode(RegentBoard.self, from: Data("""
    {"stepActions":true,"chats":[
      {"chatId":"old","title":"Old","state":"idle","lastActiveAt":"2026-12-22T04:59:59Z","openTasks":0,"doneTasks":0},
      {"chatId":"new","title":"New","state":"idle","lastActiveAt":"2026-12-22T05:00:00.123456Z","openTasks":0,"doneTasks":0,"pr":{"number":42}}
    ]}
    """.utf8))
    let now = try #require(ISO8601DateFormatter().date(from: "2026-12-29T05:00:00Z"))
    let brief = try #require(RegentBrief(chats: board.chats, messages: messages, now: now, calendar: calendar))
    #expect(brief.items.map(\.id) == ["new"])
    #expect(brief.items.first?.pr?.number == 42)
    #expect(board.stepActions == true)
    #expect(try JSONDecoder().decode(RegentBoard.self, from: Data(#"{"chats":[]}"#.utf8)).stepActions == nil)
}

@Test func stepDraftMatchesRegentAndPreservesNotes() throws {
    let data = Data(#"[{"id":1,"title":"Review","projectName":"App","why":"Build done"},{"id":2,"title":"Check","why":"Ready"}]"#.utf8)
    let steps = try JSONDecoder().decode([RegentStep].self, from: data)
    #expect(steps[0].message == "Review\n\n> App: Build done")
    #expect(steps[1].message == "Check\n\n> Ready")
    #expect(steps[0].draft(after: "") == steps[0].message)
    let draft = steps[0].draft(after: "Keep this")
    #expect(draft == "Keep this\n\nReview\n\n> App: Build done")
    #expect(steps[0].draft(after: draft) == draft)
    #expect(steps[1].draft(after: draft).hasPrefix(draft))
}
