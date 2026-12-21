import Foundation
import Testing
@testable import SuzentCore

private func entry(_ id: String, _ updatedAt: String?, depth: Int = 0) throws -> SidebarChatEntry {
    var fields: [String: Any] = ["id": id, "title": id]
    if let updatedAt { fields["updatedAt"] = updatedAt }
    let chat = try JSONDecoder().decode(Chat.self, from: JSONSerialization.data(withJSONObject: fields))
    return SidebarChatEntry(chat: chat, depth: depth, childCount: 0, root: chat)
}

private var shanghai: Calendar {
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = TimeZone(identifier: "Asia/Shanghai")!
    return calendar
}

private func day(_ year: Int, _ month: Int, _ day: Int) -> Date {
    shanghai.date(from: DateComponents(year: year, month: month, day: day))!
}

@Test func dayGroupsKeepDescendantsWithTheirRoot() throws {
    let rows = [
        try entry("a", "2026-12-18T12:09:00+00:00"),
        try entry("b", "2026-12-18T02:00:00+00:00"),
        try entry("b-child", "2026-12-16T01:00:00+00:00", depth: 1),
        try entry("c", "2026-12-17T03:00:00+00:00"),
    ]
    let groups = sidebarDayGroups(rows, calendar: shanghai)
    #expect(groups.map(\.day) == [day(2026, 12, 18), day(2026, 12, 17)])
    #expect(groups[0].rows.map(\.id) == ["a", "b", "b-child"])
}

@Test func aChatDatedOutOfOrderStaysInItsGroupSoNoDayRepeats() throws {
    let rows = [
        try entry("a", "2026-12-18T12:00:00+00:00"),
        try entry("b", "2026-12-17T03:00:00+00:00"),
        try entry("c", "2026-12-18T14:00:00+00:00"),
        try entry("d", "2026-12-16T03:00:00+00:00"),
    ]
    let groups = sidebarDayGroups(rows, calendar: shanghai)
    #expect(groups.map(\.day) == [day(2026, 12, 18), day(2026, 12, 17), day(2026, 12, 16)])
    #expect(groups[1].rows.map(\.id) == ["b", "c"])
}

@Test func regentPreviewDropsTheRelayHeader() {
    let raw = "[Agent message from 内容补充与完善 (c3475d8e-c167-4d23-9a96-b9a93bab56a3)]\n<!-- suzent-agent-inbox:1 -->\n**已完成**三项口径统一"
    #expect(regentPreview(raw) == "内容补充与完善 · 已完成三项口径统一")
    #expect(regentPreview("**All clear**") == "All clear")
}

@Test func regentPreviewHidesTheQuietToken() {
    #expect(regentPreview("HEARTBEAT_OK") == "")
    #expect(regentPreview("Nothing new. HEARTBEAT_OK") == "")
    #expect(regentPreview("Deploy failed on main") == "Deploy failed on main")
}
