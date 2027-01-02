import Foundation
import Testing
@testable import SuzentCore

@Test func switchedChatResumesOnlyUnseenEventsAndReplacesAnExpiredRun() async throws {
    let old = LiveActivityAccumulator()
    var first = StreamRecovery()
    func snapshot(_ id: String) throws -> StreamFrame {
        try JSONDecoder().decode(StreamFrame.self, from: Data("""
        {"type":"STREAM_SNAPSHOT","run_id":"\(id)","seq":1,"events":[{"type":"TEXT_MESSAGE_CONTENT","delta":"\(id)"}]}
        """.utf8))
    }
    let initial = try first.consume(snapshot("saved"))
    await old.applyFrame(initial, recovery: first)
    let displayed = await old.drain()
    #expect(displayed?.first?.text == "saved")
    let resumed = await old.fork()
    var cursor = await resumed.recovery()
    #expect(cursor.runID == "saved")
    #expect(cursor.sequence == 1)
    let late = try first.consume(snapshot("late"))
    await old.applyFrame(late, recovery: first)
    let next = try JSONDecoder().decode(StreamFrame.self, from: Data("""
    {"type":"STREAM_EVENT","run_id":"saved","seq":2,"event":{"type":"TEXT_MESSAGE_CONTENT","delta":" step"}}
    """.utf8))
    for _ in 0..<2 {
        let events = try cursor.consume(next)
        await resumed.applyFrame(events, recovery: cursor)
    }
    let updated = await resumed.drain()
    #expect(updated?.first?.text == "saved step")
    let replacement = try cursor.consume(snapshot("new"))
    await resumed.applyFrame(replacement, recovery: cursor)
    let replaced = await resumed.drain()
    #expect(replaced?.first?.text == "new")
}

@Test func sharedRecoveryContract() throws {
    struct Fixture: Decodable {
        let frame: StreamFrame
        let text: String
        let error: Bool
        let ended: Bool
        let persisted: Bool
    }
    let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
    let fixtures = try JSONDecoder().decode([Fixture].self, from: Data(contentsOf:
        root.appendingPathComponent("mobile-contract/recovery-fixtures.json")))
    var recovery = StreamRecovery()
    var text = ""
    for fixture in fixtures {
        var failed = false
        do {
            for event in try recovery.consume(fixture.frame) {
                if event.type == "STREAM_RESET" { text = "" }
                if event.type == "TEXT_MESSAGE_CONTENT" { text += event.delta ?? "" }
            }
        } catch { failed = true }
        #expect(failed == fixture.error)
        #expect(text == fixture.text)
        #expect(recovery.ended == fixture.ended)
        #expect(recovery.persisted == fixture.persisted)
    }
    let request = try #require(JSONSerialization.jsonObject(with: recovery.request(chatID: "chat")) as? [String: Any])
    #expect(request["protocol"] as? Int == 1)
    #expect(request["run_id"] as? String == "two")
    #expect(request["after_seq"] as? Int == 1)
}
