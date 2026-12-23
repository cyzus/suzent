import Foundation
import Testing
@testable import SuzentCore

@Test func groupsSurvivePinProjectAndTaskPartitioning() throws {
    struct Fixture: Decodable { let chats: [Chat]; let tasks: [ScheduledTask] }
    let url = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("mobile-contract/sidebar-group-fixtures.json")
    let fixture = try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: url))
    let rows = sidebarChats(fixture.chats, search: "", expanded: ["parent", "child", "other"])
    #expect(rows.filter { $0.root.pinned == true }.map(\.id) == ["parent", "child", "grandchild"])
    #expect(rows.filter { $0.root.projectId == "p1" }.map(\.id) == ["parent", "child", "grandchild"])
    #expect(rows.first { $0.id == "other-child" }?.root.pinned == false)
    let groups = scheduledSidebarGroups(fixture.chats, tasks: fixture.tasks, search: "", expanded: ["cron-1", "cron-2"])
    #expect(groups[0].children.map(\.id) == ["cron-child-1"])
    #expect(groups[1].children.map(\.id) == ["cron-child-2"])
    let found = scheduledSidebarGroups(fixture.chats, tasks: fixture.tasks, search: "sources", expanded: [])
    #expect(found.count == 1)
    #expect(found.first?.task?.id == "1")
    #expect(found.first?.root?.id == "cron-1")
    #expect(found.first?.children.map(\.id) == ["cron-child-1"])
    #expect(found.first?.children.first?.depth == 1)
}

@Test func sharedSidebarHierarchyFixtures() throws {
    struct Fixture: Decodable {
        struct Case: Decodable { let search: String; let expanded: [String]; let ids: [String]; let depths: [Int] }
        let chats: [Chat]
        let cases: [Case]
    }
    let url = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("mobile-contract/sidebar-fixtures.json")
    let fixture = try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: url))
    for item in fixture.cases {
        let rows = sidebarChats(fixture.chats, search: item.search, expanded: Set(item.expanded))
        #expect(rows.map(\.id) == item.ids)
        #expect(rows.map(\.depth) == item.depths)
    }
    #expect(fixture.chats.first?.isSubagent == true)
    #expect(fixture.chats.last?.isScheduled == true)
    #expect(sidebarChats(fixture.chats, search: "", expanded: []).first?.childCount == 2)
}

@Test func sidebarCyclesRemainVisibleAndFinite() throws {
    let chats = try JSONDecoder().decode([Chat].self, from: Data(#"[{"id":"a","title":"A","platform":"subagent","parentChatId":"b"},{"id":"b","title":"B","platform":"subagent","parentChatId":"a"}]"#.utf8))
    #expect(sidebarChats(chats, search: "", expanded: ["a", "b"]).map(\.id) == ["a", "b"])
}

@Test func taskWithoutConversationIsNotOpenable() throws {
    let task = try JSONDecoder().decode(ScheduledTask.self, from: Data(#"{"id":"7","name":"Report","active":true,"chatId":null,"nextRunAt":null,"lastRunAt":null,"isRunning":false,"hasError":false}"#.utf8))
    #expect(task.chatId == nil)
    #expect(task.nextRunAt == nil)
    #expect(!task.hasError)
}

@Test func scheduledDescendantsStayInTheTaskSection() throws {
    let chats = try JSONDecoder().decode([Chat].self, from: Data(#"[{"id":"cron-1","title":"Report","platform":"cron"},{"id":"child","title":"Check sources","platform":"subagent","parentChatId":"cron-1"},{"id":"regular","title":"Regular"}]"#.utf8))
    #expect(scheduledChatIDs(chats) == ["cron-1", "child"])
}

@Test func forksAndSubagentsNestWithThreeLevelVisualCap() throws {
    let json = #"""
    [
      {"id":"root","title":"Root","projectId":"p1"},
      {"id":"fork1","title":"Fork 1","projectId":"p1","forkedFromChatId":"root"},
      {"id":"fork2","title":"Fork 2","projectId":"p1","forkedFromChatId":"fork1"},
      {"id":"sub","title":"Deep sub","platform":"subagent","parentChatId":"fork2","projectId":"p1"},
      {"id":"moved","title":"Moved fork","projectId":"p2","forkedFromChatId":"root"}
    ]
    """#
    let chats = try JSONDecoder().decode([Chat].self, from: Data(json.utf8))
    let defaults = sidebarChats(chats, search: "", expanded: [])
    #expect(defaults.map(\.id) == ["root", "fork1", "fork2", "moved"])
    #expect(defaults.map(\.depth) == [0, 1, 2, 0])
    #expect(defaults.first?.childCount == 3)

    let expandedDeep = sidebarChats(chats, search: "", expanded: ["fork2"])
    let deep = try #require(expandedDeep.first { $0.id == "sub" })
    #expect(deep.depth == 3)
    #expect(deep.visualDepth == maxSidebarVisualDepth)
    #expect(deep.clamped == true)

    let collapsedRoot = sidebarChats(chats, search: "", expanded: [], collapsed: ["root"])
    #expect(collapsedRoot.map(\.id) == ["root", "moved"])
    #expect(sidebarAncestorIDs(for: "sub", in: chats) == ["fork2", "fork1", "root"])
}

@Test func hiddenChatsLeaveTheListButTheirForksStay() throws {
    let json = #"""
    [
      {"id":"board","title":"On the board"},
      {"id":"fork","title":"Fork","forkedFromChatId":"board"},
      {"id":"fork-sub","title":"Fork's agent","platform":"subagent","parentChatId":"fork"},
      {"id":"sub","title":"Agent","platform":"subagent","parentChatId":"board"},
      {"id":"sub-sub","title":"Deeper agent","platform":"subagent","parentChatId":"sub"},
      {"id":"other","title":"Other"},
      {"id":"other-fork","title":"Running fork","forkedFromChatId":"other"}
    ]
    """#
    let chats = try JSONDecoder().decode([Chat].self, from: Data(json.utf8))
    let rows = sidebarChats(chats, search: "", expanded: ["fork"], hiding: ["board", "other-fork"])
    #expect(rows.map(\.id) == ["fork", "fork-sub", "other"])
    #expect(rows.map(\.depth) == [0, 1, 0])
    #expect(rows.first?.parentTitle == "On the board")
    #expect(rows.last?.childCount == 0)
}

@Test func activeForkBubblesRootAndForkOfScheduledSubagentStaysRoot() throws {
    let orderedJSON = #"""
    [
      {"id":"newest-fork","title":"Newest fork","forkedFromChatId":"old-root"},
      {"id":"middle","title":"Middle chat"},
      {"id":"old-root","title":"Old root"}
    ]
    """#
    let ordered = try JSONDecoder().decode([Chat].self, from: Data(orderedJSON.utf8))
    #expect(sidebarChats(ordered, search: "", expanded: []).map(\.id) == ["old-root", "newest-fork", "middle"])

    let scheduledJSON = #"""
    [
      {"id":"cron-1","title":"Daily","platform":"cron"},
      {"id":"cron-sub","title":"Worker","platform":"subagent","parentChatId":"cron-1"},
      {"id":"fork-of-sub","title":"Branch","forkedFromChatId":"cron-sub"}
    ]
    """#
    let scheduled = try JSONDecoder().decode([Chat].self, from: Data(scheduledJSON.utf8))
    let rows = sidebarChats(scheduled, search: "", expanded: [])
    #expect(rows.first { $0.id == "fork-of-sub" }?.depth == 0)
}

@Test func sharedSidebarTreeFixtures() throws {
    struct ExpectedRow: Decodable {
        let id: String
        let depth: Int
        let visualDepth: Int
        let clamped: Bool
        let relation: String
        let parentId: String?
        let parentTitle: String?
        let childCount: Int
        let hasForkDescendant: Bool
        let isExpanded: Bool
        let isLastSibling: Bool
        let ancestorHasNext: [Bool]
        let status: String?
    }
    struct Case: Decodable {
        let name: String
        let search: String
        let expanded: [String]
        let collapsed: [String]
        let rows: [ExpectedRow]
    }
    struct Fixture: Decodable {
        let chats: [Chat]
        let board: [ChatBoardRow]
        let cases: [Case]
    }
    let url = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("mobile-contract/sidebar-tree-fixtures.json")
    let fixture = try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: url))
    let boardStatuses = sidebarBoardStatuses(fixture.board)

    for item in fixture.cases {
        let actual = sidebarChats(
            fixture.chats,
            search: item.search,
            expanded: Set(item.expanded),
            collapsed: Set(item.collapsed),
            boardStatuses: boardStatuses
        )
        #expect(actual.count == item.rows.count, "Case \(item.name): row count mismatch")
        for (row, expected) in zip(actual, item.rows) {
            #expect(row.id == expected.id, "Case \(item.name): id")
            #expect(row.depth == expected.depth, "Case \(item.name): depth for \(expected.id)")
            #expect(row.visualDepth == expected.visualDepth, "Case \(item.name): visualDepth for \(expected.id)")
            #expect(row.clamped == expected.clamped, "Case \(item.name): clamped for \(expected.id)")
            #expect(row.relation.rawValue == expected.relation, "Case \(item.name): relation for \(expected.id)")
            #expect(row.parentId == expected.parentId, "Case \(item.name): parentId for \(expected.id)")
            #expect(row.parentTitle == expected.parentTitle, "Case \(item.name): parentTitle for \(expected.id)")
            #expect(row.childCount == expected.childCount, "Case \(item.name): childCount for \(expected.id)")
            #expect(row.hasForkDescendant == expected.hasForkDescendant, "Case \(item.name): hasForkDescendant for \(expected.id)")
            #expect(row.isExpanded == expected.isExpanded, "Case \(item.name): isExpanded for \(expected.id)")
            #expect(row.isLastSibling == expected.isLastSibling, "Case \(item.name): isLastSibling for \(expected.id)")
            #expect(row.ancestorHasNext == expected.ancestorHasNext, "Case \(item.name): ancestorHasNext for \(expected.id)")
            #expect(row.status?.kind == expected.status, "Case \(item.name): status for \(expected.id)")
        }
    }

    // Collapsed project status rolls up approval > question > running from board & project flag.
    let projectStatus = sidebarProjectStatus(
        projectID: "p1",
        projectName: "Alpha",
        projectRunning: false,
        loadedRows: [],
        board: fixture.board
    )
    #expect(projectStatus == .approval)
    let fallbackProjectStatus = sidebarProjectStatus(
        projectID: "p2",
        projectName: "Beta",
        projectRunning: true,
        loadedRows: [],
        board: fixture.board
    )
    #expect(fallbackProjectStatus == .running)
}

@Test func listPreviewFlattensMarkdownToOneLine() {
    #expect(chatListPreview("## Your plan\n\n- Book the **hotel**\n- See [Belém](https://x.y)") == "Book the hotel. See Belém")
    #expect(chatListPreview("**Done**\nMoved 14 receipts.") == "Done. Moved 14 receipts.")
    #expect(chatListPreview("## 只有标题") == "只有标题")
    #expect(chatListPreview("| Project | Change |\n| --- | :---: |\n| Site | New |\n\nTwo need you.") == "Two need you.")
    #expect(chatListPreview("| Project | Change |\n| --- | --- |\n| Site | New |") == "Project, Change. Site, New")
    #expect(chatListPreview("已完成\n移动了文件") == "已完成。移动了文件")
    #expect(chatListPreview("Run `ls` first") == "Run ls first")
    #expect(chatListPreview("  \n ") == nil)
    #expect(chatListPreview(nil) == nil)
}
