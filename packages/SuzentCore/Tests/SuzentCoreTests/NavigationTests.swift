import Foundation
import Testing
@testable import SuzentCore

@Test @MainActor func demoNavigationPagesSearchAndPinsIndependently() async throws {
    let client = try DemoClient(language: "en")
    for index in 0..<35 { _ = try await client.createChat(title: "Page \(index)", projectID: "demo-home") }
    let initial = try await client.initialNavigation()
    #expect(initial.recent.chats.count == 30)
    #expect(initial.recent.nextOffset == 30)
    #expect(initial.pinned.chats.map(\.id) == ["demo-welcome"])
    #expect(initial.metadata.regent?.isRegent == true)
    let second = try await client.chatPage(ChatPageQuery(), offset: 30, limit: 30)
    #expect(second.nextOffset == nil)
    #expect(Set(initial.recent.chats.map(\.id)).isDisjoint(with: second.chats.map(\.id)))
    let search = try await client.chatPage(ChatPageQuery("search", value: "digest"), offset: 0, limit: 30)
    #expect(search.chats.map(\.id) == ["demo-failure"])
    #expect(initial.metadata.projects.first { $0.id == "demo-home" }?.chatCount == 37)
}

@Test func appendedPagesDeduplicateUpdatedRows() {
    let first = ChatPage(chats: [Chat(id: "a", title: "Old"), Chat(id: "b", title: "B")], total: 3, nextOffset: 2)
    let next = ChatPage(chats: [Chat(id: "a", title: "New"), Chat(id: "c", title: "C")], total: 3, nextOffset: nil)
    let merged = first.appending(next)
    #expect(Set(merged.chats.map(\.id)).count == 3)
    #expect(merged.chats.first { $0.id == "a" }?.title == "New")
    #expect(merged.nextOffset == nil)
}

@Test func paginationCapabilityAndWireMetadataDecode() throws {
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    let session = try decoder.decode(ClientSession.self, from: Data(#"""
    {"client_protocol":1,"stream_protocols":[1],"chat_pagination":1,"device":{"device_id":"phone","display_name":"Phone","platform":"ios","permissions":{"chat_ids":[],"all_chats":true,"create_chats":true,"send":true,"stop":true}}}
    """#.utf8))
    #expect(session.chatPagination == 1)
    let metadata = try JSONDecoder().decode(NavigationMetadata.self, from: Data(#"{"regent":null,"projects":[{"id":"p","name":"Project","chatCount":1005}]}"#.utf8))
    #expect(metadata.projects.first?.chatCount == 1005)
    let page = try JSONDecoder().decode(ChatPage.self, from: Data(#"{"chats":[],"total":1005,"nextOffset":30}"#.utf8))
    #expect(page.nextOffset == 30)
}

@Test func localChatPagePreservesParentChildTreesAcrossBoundaries() throws {
    let json = #"""
    [
      {"id":"deep-sub","title":"Deep worker needle","platform":"subagent","parentChatId":"recent-fork","projectId":"p1"},
      {"id":"recent-fork","title":"Recent fork","forkedFromChatId":"old-parent","projectId":"p1"},
      {"id":"pinned-child","title":"Child of pinned","platform":"subagent","parentChatId":"pinned-parent","projectId":"p1"},
      {"id":"filler-1","title":"Filler 1","projectId":"p1"},
      {"id":"filler-2","title":"Filler 2","projectId":"p1"},
      {"id":"old-parent","title":"Old parent","projectId":"p1"},
      {"id":"pinned-parent","title":"Pinned parent","pinned":true,"projectId":"p1"}
    ]
    """#
    let chats = try JSONDecoder().decode([Chat].self, from: Data(json.utf8))
    let recent = localChatPage(chats, query: ChatPageQuery(), offset: 0, limit: 2)
    let recentIDs = Set(recent.chats.map(\.id))
    #expect(recentIDs.contains("old-parent"))
    #expect(recentIDs.contains("recent-fork"))
    #expect(recentIDs.contains("deep-sub"))
    #expect(recent.nextOffset == 2)

    let pinned = localChatPage(chats, query: ChatPageQuery("pinned"), offset: 0, limit: 10)
    #expect(Set(pinned.chats.map(\.id)) == ["pinned-parent", "pinned-child"])

    let search = localChatPage(chats, query: ChatPageQuery("search", value: "needle"), offset: 0, limit: 10)
    #expect(Set(search.chats.map(\.id)) == ["deep-sub", "recent-fork", "old-parent"])
}
