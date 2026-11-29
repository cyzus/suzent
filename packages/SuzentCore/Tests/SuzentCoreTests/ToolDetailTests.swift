import Foundation
import Testing
@testable import SuzentCore

@Test func shortenedHistoryEntriesAreMarked() throws {
    let json = #"{"id":"c","title":"t","messages":[{"role":"assistant","content":"","parts":[{"type":"tool","toolCallId":"a","output":"x","truncated":true},{"type":"tool","toolCallId":"b","output":"y"}]}]}"#
    let chat = try JSONDecoder().decode(Chat.self, from: Data(json.utf8))
    #expect(chat.messages?.first?.parts.map { $0.truncated == true } == [true, false])
}

@Test func sessionAdvertisesToolDetail() throws {
    let json = #"{"device":{"device_id":"d","display_name":"n","platform":"ios","permissions":{"chat_ids":[],"all_chats":true,"create_chats":true,"send":true,"stop":true,"approve_tools":true}},"client_protocol":1,"stream_protocols":[1],"tool_detail":1}"#
    let decoder = JSONDecoder(); decoder.keyDecodingStrategy = .convertFromSnakeCase
    #expect(try decoder.decode(ClientSession.self, from: Data(json.utf8)).supportsToolDetail)
}

@Test @MainActor func demoServesTheWholeListingBehindItsShortenedStep() async throws {
    for language in ["en", "zh"] {
        let demo = try DemoClient(language: language, streamDuration: 0.01)
        let parts = try await demo.chat("demo-tools").messages?.last?.parts ?? []
        #expect(parts.filter { $0.type == "tool" }.count >= 7)
        let shortened = try #require(parts.first { $0.truncated == true })
        let detail = try await demo.toolDetail("demo-tools", toolCallID: try #require(shortened.toolCallId))
        let files = try JSONSerialization.jsonObject(with: Data(detail.output.utf8)) as? [String: Any]
        #expect((files?["files"] as? [Any])?.count == 61)
    }
}

@Test func approvalChoicesKeepTheAgentsWording() throws {
    let json = #"{"pending":[{"id":"r","kind":"acp","tool_name":"Plan","args":"{}","reason":"","actions":[{"id":"default","behavior":"allow","label":"Yes, ask me each edit"},{"id":"__suzent_cancel__","behavior":"deny"}]}],"is_running":true}"#
    let decoder = JSONDecoder(); decoder.keyDecodingStrategy = .convertFromSnakeCase
    let state = try decoder.decode(ApprovalState.self, from: Data(json.utf8))
    #expect(state.pending.first?.actions.map(\.label) == ["Yes, ask me each edit", nil])
}
