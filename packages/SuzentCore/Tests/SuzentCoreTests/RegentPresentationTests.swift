import Foundation
import Testing
@testable import SuzentCore

@Test func sharedRegentDeliveryContract() throws {
    struct Fixture: Decodable {
        let name: String
        let parts: [MessagePart]
        let texts: [String]
        let activities: Int
        let reaction: String?
        let live: Bool
    }
    let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
    let data = try Data(contentsOf: root.appendingPathComponent("mobile-contract/regent-fixtures.json"))
    for fixture in try JSONDecoder().decode([Fixture].self, from: data) {
        let parts = regentDisplayParts(fixture.parts, live: fixture.live)
        #expect(parts.filter { $0.type == "text" }.compactMap(\.text) == fixture.texts, "\(fixture.name)")
        #expect(parts.filter { $0.type != "text" }.count == fixture.activities, "\(fixture.name)")
        #expect(regentReaction(fixture.parts) == fixture.reaction, "\(fixture.name)")
    }
}

@Test func regentReactionsStayWithTheirUserTurn() throws {
    let reaction = MessagePart(type: "tool", toolName: "react_to_message", output: #"{"success":true,"metadata":{"regent_reaction":"✅"}}"#, toolCallId: "reaction", state: "completed")
    let user = DisplayMessage(role: "user", parts: [.init(type: "text", text: "HEARTBEAT_OK")], citationSources: [])
    let rows = regentMessages([user, DisplayMessage(role: "assistant", parts: [reaction], citationSources: [])])
    #expect(rows.count == 1)
    #expect(rows.first?.text == "HEARTBEAT_OK")
    #expect(rows.first?.reaction == "✅")
    let background = DisplayMessage(role: "system_triggered", parts: [.init(type: "text", text: "Check-in")], citationSources: [])
    #expect(regentMessages([user, background], liveParts: [reaction]).first?.reaction == nil)
    #expect(regentMessages([user], liveParts: [reaction]).first?.reaction == "✅")
    #expect(regentMessages([user], liveParts: []).first?.reaction == nil)
}

@Test func regentMetadataIsOptionalForOlderBackends() throws {
    let old = try JSONDecoder().decode(Chat.self, from: Data(#"{"id":"old","title":"Old"}"#.utf8))
    #expect(!old.isRegent && old.regent == nil)
    let regent = try JSONDecoder().decode(Chat.self, from: Data(#"{"id":"focal-suzent","title":"Regent","platform":"focal","regent":{"waiting":2,"unread":1}}"#.utf8))
    #expect(regent.isRegent && regent.regent?.waiting == 2)
}

@Test func regentStreamingArgsAndLinkedChats() {
    #expect(extractStreamingRegentMessages("{\"other\": 1, \"messages\": [\"A\\u2713\", \"B\\") == ["A✓", "B"])
    #expect(extractStreamingRegentMessages("{\"messages\": [\"A\\u27") == ["A"])
    #expect(extractStreamingRegentMessages(#"{"messages": [42]}"#) == [])
    #expect(regentDisplayParts([MessagePart(type: "text", text: "HTTP")], live: true, suppressQuietPrefix: false).map { $0.text ?? "" } == ["HTTP"])

    let dispatch1 = MessagePart(type: "tool", toolName: "agent_dispatch", output: #"{"success":true,"metadata":{"agent_id":"chat-1","agent_title":" Fix CI "}}"#, toolCallId: "d1", state: "completed")
    let dispatchDup = MessagePart(type: "tool", toolName: "agent_dispatch", output: #"{"success":true,"metadata":{"agent_id":"chat-1","agent_title":"Fix CI"}}"#, toolCallId: "d2", state: "completed")
    let remote = MessagePart(type: "tool", toolName: "agent_dispatch", output: #"{"success":true,"metadata":{"agent_id":"peer:mac"}}"#, toolCallId: "d3", state: "completed")
    let mailbox = MessagePart(type: "tool", toolName: "mailbox", output: #"{"success":true,"metadata":{"agent_id":"chat-2","agent_title":"Inbox review"}}"#, toolCallId: "d4", state: "completed")
    #expect(linkedChatsFromParts([dispatch1, dispatchDup, remote, mailbox]) == [
        LinkedChat(id: "chat-1", title: "Fix CI"),
        LinkedChat(id: "chat-2", title: "Inbox review"),
    ])
}
