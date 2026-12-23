import Foundation
import Testing
@testable import SuzentCore

@Test func nativePresentationContract() throws {
    struct Fixture: Decodable {
        let name: String
        let messages: [ChatMessage]
        let texts: [String]
        let activities: [Int]
    }
    let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
    let data = try Data(contentsOf: root.appendingPathComponent("mobile-contract/presentation-fixtures.json"))
    for fixture in try JSONDecoder().decode([Fixture].self, from: data) {
        let rows = presentMessages(fixture.messages)
        #expect(rows.map(\.text) == fixture.texts, "\(fixture.name)")
        #expect(rows.map { $0.parts.filter { $0.type != "text" }.count } == fixture.activities, "\(fixture.name)")
    }
}

@Test func sharedActivityReplayContract() throws {
    struct Fixture: Decodable {
        let name: String
        let events: [StreamEvent]
        let types: [String]
        let chunks: [Int]
        let args: [String]
        let outputs: [String]
        let texts: [String]
        let states: [String]
    }
    let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
    let data = try Data(contentsOf: root.appendingPathComponent("mobile-contract/activity-fixtures.json"))
    for fixture in try JSONDecoder().decode([Fixture].self, from: data) {
        var buffer = LiveActivityBuffer()
        for event in fixture.events { buffer.consume(event) }
        let snapshot = buffer.drain()
        let parts = try #require(snapshot)
        #expect(parts.map(\.type) == fixture.types, "\(fixture.name)")
        #expect(parts.map { $0.args ?? "" } == fixture.args)
        #expect(parts.map { $0.output ?? "" } == fixture.outputs)
        #expect(parts.map { $0.text ?? "" } == fixture.texts)
        #expect(parts.map { $0.state ?? "" } == fixture.states)
        #expect(activityChunks(parts).map(\.count) == fixture.chunks)
        let next = buffer.drain()
        #expect(next == nil)
    }
}

@Test func batchesDeltasAndFlushesFinalChunk() {
    var buffer = LiveActivityBuffer()
    for _ in 0..<100 { buffer.consume(StreamEvent(type: "TEXT_MESSAGE_CONTENT", delta: "a", message: nil)) }
    let batch = buffer.drain()
    #expect(batch?.first?.text == String(repeating: "a", count: 100))
    let idle = buffer.drain()
    #expect(idle == nil)
    buffer.consume(StreamEvent(type: "TEXT_MESSAGE_CONTENT", delta: "尾", message: nil))
    let final = buffer.drain()
    #expect(final?.first?.text == String(repeating: "a", count: 100) + "尾")
    buffer.consume(StreamEvent(type: "STREAM_RESET", delta: nil, message: nil))
    let reset = buffer.drain()
    #expect(reset == [])
}

@Test func splitsARegentHandOffIntoTheWordsAndRegentsNote() throws {
    let header = "[Agent message from Regent (focal-suzent)]\n"
    #expect(parseRegentRequest(header + "[The user's own words to Regent]\nShip it\n\n[Regent's note]\nOpen a PR first")
            == RegentRequest(text: "Ship it", quoted: true, note: "Open a PR first"))
    #expect(parseRegentRequest(header + "[The user's own words to Regent]\nShip it") == RegentRequest(text: "Ship it", quoted: true, note: nil))
    #expect(parseRegentRequest(header + "Check CI") == RegentRequest(text: "Check CI", quoted: false, note: nil))
    #expect(parseRegentRequest("[Agent message from Helper (chat-1)] hi") == nil)
    let messages = try JSONDecoder().decode([ChatMessage].self, from: Data(#"[{"role":"system_triggered","content":"[Agent message from Regent (focal-suzent)]\n[The user's own words to Regent]\nShip it\n\n[Regent's note]\nOpen a PR first"}]"#.utf8))
    let row = try #require(presentMessages(messages).first)
    #expect(row.role == "user" && row.text == "Ship it" && row.regentNote == "Open a PR first" && row.forwarded)
}

@Test func hidesALiveTriggerTheTranscriptAlreadyStores() throws {
    var buffer = LiveActivityBuffer()
    for (content, persisted) in [("Fix it", true), ("Also this", false)] {
        let json = #"{"type":"CUSTOM","name":"incoming_message","value":{"content":"[Agent message from Regent (focal-suzent)] "#
            + content + #"","persisted":"# + String(persisted) + "}}"
        buffer.consume(try JSONDecoder().decode(StreamEvent.self, from: Data(json.utf8)))
    }
    let snapshot = buffer.drain()
    let parts = try #require(snapshot)
    #expect(parts.map { $0.persisted ?? false } == [true, false])
    let stored = try JSONDecoder().decode([ChatMessage].self, from: Data(#"[{"role":"user","content":"earlier"},{"role":"system_triggered","content":"[Agent message from Regent (focal-suzent)] Fix it"}]"#.utf8))
    #expect(withoutStoredTriggers(parts, messages: stored).map(\.text) == ["[Agent message from Regent (focal-suzent)] Also this"])
    let earlierTurn = try JSONDecoder().decode([ChatMessage].self, from: Data(#"[{"role":"system_triggered","content":"[Agent message from Regent (focal-suzent)] Fix it"},{"role":"assistant","content":"done"}]"#.utf8))
    #expect(withoutStoredTriggers(parts, messages: earlierTurn) == parts)
}

@Test func resolvesCitationSourcesStoredInAnotherMessage() throws {
    let data = Data(#"[{"role":"assistant","parts":[{"type":"text","text":"Weather \uE200cite\uE202t0_src_1\uE201"}]},{"role":"assistant","parts":[{"type":"citation-sources","citationSources":[{"id":"t0_src_1","type":"webpage","title":"Forecast","url":"https://example.com/weather"}]}]}]"#.utf8)
    let messages = try JSONDecoder().decode([ChatMessage].self, from: data)
    let row = try #require(presentMessages(messages).first)

    #expect(markdownWithCitationLinks(row.text, sources: row.citationSources) == "Weather [Forecast](<https://example.com/weather>)")
}

@Test func footerKeepsPerMessageMetadataAndOriginalIndex() throws {
    let data = Data(#"{"id":"test","title":"Test","messages":[{"role":"user","content":"Question","timestamp":"2026-09-30T12:00:00Z"},{"role":"assistant","content":"Answer","model":"provider/old-model","timestamp":"2026-09-30T12:01:00Z"}]}"#.utf8)
    let chat = try JSONDecoder().decode(Chat.self, from: data)
    let rows = presentMessages(chat.messages ?? [])
    #expect(rows[0].timestamp == "2026-09-30T12:00:00Z")
    #expect(rows[1].model == "provider/old-model")
    #expect(rows[1].timestamp == "2026-09-30T12:01:00Z")
    #expect(rows[1].messageIndex == 1)
}

@Test func activityAndFinalAnswerShareOneMessageWithFinalMetadata() throws {
    let data = Data(#"[{"role":"user","content":"Question"},{"role":"assistant","parts":[{"type":"reasoning","text":"Thinking"}]},{"role":"assistant","parts":[{"type":"text","text":"Checking"},{"type":"tool","toolName":"read_file","toolCallId":"one","output":"ok"}]},{"role":"assistant","content":"Answer","model":"provider/model","timestamp":"2026-09-30T12:01:00Z"},{"role":"system_triggered","content":"Scheduled task"},{"role":"assistant","content":"Next answer"}]"#.utf8)
    let messages = try JSONDecoder().decode([ChatMessage].self, from: data)
    let rows = presentMessages(messages)
    #expect(rows.map(\.role) == ["user", "assistant", "assistant"])
    #expect(rows[2].triggers.map(\.trigger.source) == ["Scheduled task"])
    let answer = rows[1]
    #expect(answer.parts.map(\.type) == ["reasoning", "text", "tool", "text"])
    #expect(answer.text == "Checking\n\nAnswer")
    #expect(activityChunks(answer.parts).map(\.count) == [1, 1, 1, 1])
    #expect(answer.model == "provider/model")
    #expect(answer.timestamp == "2026-09-30T12:01:00Z")
    #expect(answer.messageIndex == 3)
}

@Test func systemRemindersFollowDesktopPresentation() throws {
    struct Fixture: Decodable {
        let name: String
        let content: String
        let title: String?
        let body: String?
        let collapsed: Bool?
    }
    let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
    let data = try Data(contentsOf: root.appendingPathComponent("mobile-contract/system-reminder-fixtures.json"))
    for fixture in try JSONDecoder().decode([Fixture].self, from: data) {
        let reminder = SystemReminder(fixture.content)
        #expect(reminder?.title == fixture.title, "\(fixture.name)")
        #expect(reminder?.body == fixture.body, "\(fixture.name)")
        #expect(reminder?.initiallyCollapsed == fixture.collapsed, "\(fixture.name)")
    }
}

@Test func hiddenReminderPreservesTurnBoundary() throws {
    let data = Data(#"[{"role":"assistant","parts":[{"type":"reasoning","text":"Thinking"}]},{"role":"system_triggered","content":"<!-- suzent-agent-inbox:hidden -->"},{"role":"assistant","content":"New turn"}]"#.utf8)
    let rows = presentMessages(try JSONDecoder().decode([ChatMessage].self, from: data))
    #expect(rows.count == 2)
    #expect(rows.map(\.messageIndex) == [0, 2])
    #expect(rows[1].text == "New turn")
}

@Test func reminderMetadataIsRemovedWithoutChangingUserMessages() throws {
    let data = Data(#"[{"role":"user","content":"<!-- suzent-agent-inbox:literal -->"},{"role":"system_triggered","parts":[{"type":"text","text":"<!-- suzent-agent-inbox:private -->\n**Agent done**\nResult"}]}]"#.utf8)
    let rows = presentMessages(try JSONDecoder().decode([ChatMessage].self, from: data))
    #expect(rows.map(\.role) == ["user", "system_triggered"])
    #expect(rows[0].text == "<!-- suzent-agent-inbox:literal -->")
    #expect(rows[1].text == "**Agent done**\nResult")
}

@Test func backgroundActivityBatchesKeepEveryDeltaAndReset() async {
    let accumulator = LiveActivityAccumulator()
    let producer = Task {
        for _ in 0..<2_000 {
            await accumulator.consume(StreamEvent(type: "TEXT_MESSAGE_CONTENT", delta: "块😀", message: nil))
        }
    }
    var latest = ""
    for _ in 0..<500 {
        if let parts = await accumulator.drain() {
            let text = parts.first?.text ?? ""
            #expect(text.hasPrefix(latest))
            latest = text
        }
        await Task.yield()
    }
    await producer.value
    if let parts = await accumulator.drain() { latest = parts.first?.text ?? "" }
    #expect(latest == String(repeating: "块😀", count: 2_000))
    await accumulator.consume(StreamEvent(type: "STREAM_RESET", delta: nil, message: nil))
    await accumulator.consume(StreamEvent(type: "TEXT_MESSAGE_CONTENT", delta: "尾", message: nil))
    let reset = await accumulator.drain()
    #expect(reset?.first?.text == "尾")
}

@Test @MainActor func savedPresentationCacheInvalidatesForMessagesAndLiveTools() throws {
    let cache = ChatPresentationCache()
    let source = """
    [{"role":"user","content":"Question"},
     {"role":"tool","name":"read_file","tool_call_id":"one","content":"Result"},
     {"role":"assistant","content":"Answer","model":"model-a","timestamp":"2026-01-01T00:00:00Z"}]
    """
    let messages = try JSONDecoder().decode([ChatMessage].self, from: Data(source.utf8))
    let initial = cache.content(messages)
    #expect(initial.flatMap(\.parts).contains { $0.type == "tool" })
    #expect(cache.content(messages).map(\.text) == initial.map(\.text))
    #expect(!cache.content(messages, liveToolIDs: ["one"]).flatMap(\.parts).contains { $0.type == "tool" })
    #expect(cache.content(messages).flatMap(\.parts).contains { $0.type == "tool" })
    let changed = try JSONDecoder().decode([ChatMessage].self, from: Data(source.replacingOccurrences(of: "model-a", with: "model-b").utf8))
    #expect(cache.content(changed).last?.model == "model-b")
    #expect(cache.content([]).isEmpty)
}

@Test func railSummaryMatchesDesktopCategoriesAndDeduplicatesFiles() {
    let parts = [
        MessagePart(type: "tool", toolName: "Read", args: #"{"file_path":"./src/main.py"}"#),
        MessagePart(type: "tool", toolName: "read_file", args: #"{"path":"src/main.py"}"#),
        MessagePart(type: "tool", toolName: "Edit", args: #"{"path":"src/main.py"}"#),
        MessagePart(type: "tool", toolName: "Bash"),
        MessagePart(type: "tool", toolName: "mcp__server__web_search"),
        MessagePart(type: "tool", toolName: "read_file", state: "running"),
        MessagePart(type: "tool", toolName: "write_file", state: "error")]
    let summary = activitySummary(parts, live: true)
    #expect(summary.map(\.kind) == ["read", "changed", "commands", "searches", "running", "failed"])
    #expect(summary.map(\.count) == [1, 1, 1, 1, 1, 1])
    #expect(activitySummary(parts, live: false)[4].kind == "other")
    let named = [
        MessagePart(type: "tool", toolName: "webpage_fetch"), MessagePart(type: "tool", toolName: "agent_dispatch", args: #"{"agent_id":"new"}"#),
        MessagePart(type: "tool", toolName: "agent_dispatch", args: #"{"agent_id":"a1"}"#), MessagePart(type: "tool", toolName: "update_task"),
        MessagePart(type: "tool", toolName: "memory_update"), MessagePart(type: "tool", toolName: "skill_execute"), MessagePart(type: "tool", toolName: "speak")]
    #expect(activitySummary(named, live: false).map(\.kind) == ["web", "delegated", "agents", "tasks", "memory", "skills", "other"])
    let alone = activitySummary([MessagePart(type: "tool", toolName: "speak"), MessagePart(type: "tool", toolName: "render_ui"),
                                 MessagePart(type: "tool", toolName: "speak", state: "error")], live: false)
    #expect(alone.map(\.kind) == ["failed", "tools"])
    #expect(alone.map(\.count) == [1, 2])
    #expect(canonicalActivityTool("ReadFile") == "read_file")
    #expect(activityToolLabel(parts[0]) == "read file: main.py")
    #expect(activityToolIsFilePath(parts[0]))
    let winEdit = MessagePart(type: "tool", toolName: "edit_file", args: #"{"file_path":"D:\\workspace\\suzent\\EnvironmentSummary.tsx"}"#)
    #expect(activityToolLabel(winEdit) == "edit file: EnvironmentSummary.tsx")
    #expect(activityToolIsFilePath(winEdit))
    let shellCmd = MessagePart(type: "tool", toolName: "run_command", args: #"{"command":"npm test"}"#)
    #expect(activityToolLabel(shellCmd) == "run command: npm test")
    #expect(!activityToolIsFilePath(shellCmd))
    #expect(activityToolLabel(MessagePart(type: "tool", toolName: "Read", args: "{")) == "read file")
    let reasoning = [MessagePart(type: "reasoning", text: "One"), MessagePart(type: "text", text: " "), MessagePart(type: "reasoning", text: "Two")]
    #expect(activityChunks(reasoning).count == 1)
    #expect(activityStepCount(activityChunks(reasoning)[0]) == 1)
}

@Test func liveActivityBufferHandlesRecoveryCitationsAndOutcomes() throws {
    var buffer = LiveActivityBuffer()
    func decode(_ json: String) throws -> StreamEvent {
        try JSONDecoder().decode(StreamEvent.self, from: Data(json.utf8))
    }
    buffer.consume(try decode(#"{"type":"TOOL_CALL_START","toolCallId":"t1","toolCallName":"read_file"}"#))
    buffer.consume(try decode(#"{"type":"TOOL_CALL_RESULT","toolCallId":"t1","content":"ok"}"#))
    buffer.consume(try decode(#"{"type":"TEXT_MESSAGE_START","messageId":"m1"}"#))
    buffer.consume(try decode(#"{"type":"TEXT_MESSAGE_CONTENT","messageId":"m1","delta":"broken half"}"#))
    buffer.consume(try decode(#"{"type":"CUSTOM","name":"model_recovery","value":{"attempt":1,"maxAttempts":2,"reason":"timeout"}}"#))
    buffer.consume(try decode(#"{"type":"TEXT_MESSAGE_START","messageId":"m2"}"#))
    buffer.consume(try decode(#"{"type":"TEXT_MESSAGE_CONTENT","messageId":"m2","delta":"clean reply"}"#))
    buffer.consume(try decode(#"{"type":"CUSTOM","name":"tool_call_outcome","value":{"toolCallId":"t1","outcome":"failed"}}"#))
    buffer.consume(try decode(#"{"type":"CUSTOM","name":"citation_sources","value":{"sources":[{"id":"t0_src_1","type":"webpage","title":"Docs","url":"https://example.com"}]}}"#))
    let snapshot = buffer.drain()
    let parts = try #require(snapshot)
    #expect(parts.filter { $0.type == "text" }.compactMap(\.text) == ["clean reply"])
    #expect(parts.first { $0.type == "tool" }?.outcome == "failed")
    #expect(buffer.citationSources().map(\.id) == ["t0_src_1"])
}

@Test func liveTurnHidesItsSavedDraft() throws {
    let json = """
    [{"role":"user","content":"why argon?"},
     {"role":"assistant","content":"","_streaming_draft":true,"_streaming_run_id":"r1","parts":[
       {"type":"reasoning","text":"Checking"},
       {"type":"tool","toolName":"grep","toolCallId":"t1","state":"running"},
       {"type":"citation-sources","citationSources":[{"id":"t1_src_1","type":"web","title":"A","url":"https://a.example"}]}]}]
    """
    let messages = try JSONDecoder().decode([ChatMessage].self, from: Data(json.utf8))
    #expect(messages.last?.streamingDraft == true)
    #expect(presentMessages(messages, liveToolIds: ["t1"], hideDrafts: true).map(\.role) == ["user"])
    #expect(presentMessages(messages).map(\.role) == ["user", "assistant"])
}

@Test func liveTurnCarriesOnThePausedReplyAboveIt() throws {
    func rows(_ messages: String) throws -> [DisplayMessage] {
        presentMessages(try JSONDecoder().decode([ChatMessage].self, from: Data(messages.utf8)))
    }
    let paused = #"{"role":"assistant","content":"","timestamp":"2026-12-23T02:00:00Z","parts":[{"type":"tool","toolName":"bash","toolCallId":"one","output":"ok"}]}"#
    let live = try JSONDecoder().decode([MessagePart].self, from: Data(#"[{"type":"tool","toolName":"bash","toolCallId":"two","state":"running"}]"#.utf8))
    let incoming = try JSONDecoder().decode([MessagePart].self, from: Data(#"[{"type":"incoming-message","text":"Hi"}]"#.utf8))
    let saved = try rows(#"[{"role":"user","content":"Go on"},"# + paused + "]")
    #expect(isWorkOnly(try #require(saved.last)))
    #expect(continuedReply(saved, live: live)?.timestamp == "2026-12-23T02:00:00Z")
    #expect(continuedReply(saved, live: []) == nil)
    // A new prompt, a trigger or a finished answer starts a turn of its own.
    #expect(continuedReply(try rows("[" + paused + #",{"role":"user","content":"Next"}]"#), live: live) == nil)
    #expect(continuedReply(saved, live: incoming + live) == nil)
    let answered = try rows(#"[{"role":"user","content":"Go on"},{"role":"assistant","content":"Done"}]"#)
    #expect(!isWorkOnly(try #require(answered.last)))
    #expect(continuedReply(answered, live: live) == nil)
}
