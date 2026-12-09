import Foundation
import Testing
import zlib
@testable import SuzentCore

private func gzipCompress(_ input: Data) -> Data {
    var stream = z_stream()
    let initStatus = deflateInit2_(
        &stream,
        Z_DEFAULT_COMPRESSION,
        Z_DEFLATED,
        MAX_WBITS + 16,
        8,
        Z_DEFAULT_STRATEGY,
        ZLIB_VERSION,
        Int32(MemoryLayout<z_stream>.size)
    )
    precondition(initStatus == Z_OK)
    defer { deflateEnd(&stream) }

    var output = Data()
    let chunkSize = 16 * 1024
    var buffer = [UInt8](repeating: 0, count: chunkSize)
    input.withUnsafeBytes { rawIn in
        stream.next_in = UnsafeMutablePointer(mutating: rawIn.bindMemory(to: Bytef.self).baseAddress)
        stream.avail_in = uInt(input.count)
        while true {
            let status: Int32 = buffer.withUnsafeMutableBytes { rawOut in
                stream.next_out = rawOut.bindMemory(to: Bytef.self).baseAddress
                stream.avail_out = uInt(chunkSize)
                return deflate(&stream, Z_FINISH)
            }
            let produced = chunkSize - Int(stream.avail_out)
            if produced > 0 { output.append(buffer, count: produced) }
            if status == Z_STREAM_END { break }
            precondition(status == Z_OK)
        }
    }
    return output
}

@Test func chatCachePersistsToDiskAndEvictsLRU() throws {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent("suzent-cache-\(UUID().uuidString)", isDirectory: true)
    defer { try? FileManager.default.removeItem(at: dir) }

    let cache = ChatCache(root: dir, maxMemoryEntries: 2, maxDiskFilesPerDesktop: 2)
    let raw1 = Data(#"{"id":"c1","title":"One","isRunning":false,"totalMessages":50,"messageOffset":40,"hasMoreMessages":true,"messages":[{"role":"user","content":"Hello"}]}"#.utf8)
    let raw2 = Data(#"{"id":"c2","title":"Two","isRunning":false,"messages":[{"role":"user","content":"World"}]}"#.utf8)
    let raw3 = Data(#"{"id":"c3","title":"Three","isRunning":false,"messages":[{"role":"user","content":"Third"}]}"#.utf8)

    let chat1 = try JSONDecoder().decode(Chat.self, from: raw1)
    #expect(chat1.totalMessages == 50)
    #expect(chat1.messageOffset == 40)
    #expect(chat1.hasOlderMessages)

    cache.putMemory(desktopID: "desk-a", chatID: "c1", chat: chat1, etag: #"W/"abc123""#)
    cache.putDisk(desktopID: "desk-a", chatID: "c1", etag: #"W/"abc123""#, rawData: raw1)

    let memHit = cache.getMemory(desktopID: "desk-a", chatID: "c1")
    #expect(memHit?.etag == #"W/"abc123""#)
    #expect(memHit?.chat.title == "One")

    let cold = ChatCache(root: dir, maxMemoryEntries: 2, maxDiskFilesPerDesktop: 2)
    #expect(cold.getMemory(desktopID: "desk-a", chatID: "c1") == nil)
    let diskHit = cold.getDisk(desktopID: "desk-a", chatID: "c1")
    #expect(diskHit?.etag == #"W/"abc123""#)
    #expect(diskHit?.chat.messageOffset == 40)
    #expect(diskHit?.chat.hasOlderMessages == true)
    #expect(cold.getMemory(desktopID: "desk-a", chatID: "c1") != nil)

    cold.putDisk(desktopID: "desk-a", chatID: "c2", etag: nil, rawData: raw2)
    cold.putDisk(desktopID: "desk-a", chatID: "c3", etag: nil, rawData: raw3)
    cold.putMemory(desktopID: "desk-a", chatID: "c2", chat: try JSONDecoder().decode(Chat.self, from: raw2), etag: nil)
    cold.putMemory(desktopID: "desk-a", chatID: "c3", chat: try JSONDecoder().decode(Chat.self, from: raw3), etag: nil)
    #expect(cold.getMemory(desktopID: "desk-a", chatID: "c1") == nil)

    cold.clearDesktop("desk-a")
    #expect(cold.getMemory(desktopID: "desk-a", chatID: "c2") == nil)
    #expect(cold.getDisk(desktopID: "desk-a", chatID: "c3") == nil)
}

@Test func mergeChatWindowAndPrependOlderMessagesWorkCleanly() {
    var existing = Chat(id: "c1", title: "Chat")
    existing.messages = (10..<20).map { ChatMessage(role: "user", content: "m\($0)") }
    existing.model = "gpt-5"
    existing.models = ["gpt-5", "claude"]
    existing.totalMessages = 20
    existing.messageOffset = 10
    existing.hasMoreMessages = true

    var appended = Chat(id: "c1", title: "Chat")
    appended.messages = (12..<22).map { ChatMessage(role: "user", content: "m\($0)") }
    appended.model = "gpt-5"
    appended.totalMessages = 22
    appended.messageOffset = 12
    appended.hasMoreMessages = true

    let stitched = mergeChatWindow(existing: existing, incoming: appended)
    #expect(stitched.messageOffset == 10)
    #expect(stitched.messages?.count == 12)
    #expect(stitched.messages?.first?.content == "m10")
    #expect(stitched.messages?.last?.content == "m21")
    #expect(stitched.models == ["gpt-5", "claude"])

    var older = Chat(id: "c1", title: "Chat")
    older.messages = (0..<10).map { ChatMessage(role: "user", content: "m\($0)") }
    older.totalMessages = 22
    older.messageOffset = 0
    older.hasMoreMessages = false

    let combined = prependOlderMessages(current: stitched, older: older)
    #expect(combined.messageOffset == 0)
    #expect(combined.messages?.count == 22)
    #expect(combined.hasMoreMessages == false)
    #expect(combined.hasOlderMessages == false)
}

@Test func presentMessagesRespectsIndexOffset() throws {
    let raw = Data(#"{"id":"c1","title":"Chat","messages":[{"role":"user","content":"Hello","timestamp":"2026-12-08T10:00:00Z"},{"role":"assistant","parts":[{"type":"tool","toolName":"read_file","toolCallId":"t1","output":"ok"}]},{"role":"assistant","content":"Done","timestamp":"2026-12-08T10:00:05Z"}]}"#.utf8)
    let chat = try JSONDecoder().decode(Chat.self, from: raw)
    let rows = presentMessages(chat.messages ?? [], indexOffset: 50)
    #expect(rows.count == 2)
    #expect(rows[0].messageIndex == 50)
    #expect(rows[1].messageIndex == 52)
    #expect(rows[1].firstMessageIndex == 51)
    #expect(rows[1].workedSeconds == 5)
}

@Test func relayGzipDecompressesValidPayloadAndRejectsCorruptInput() throws {
    let original = Data(String(repeating: "hello suzent relay gzip ", count: 500).utf8)
    let compressed = gzipCompress(original)
    #expect(compressed.count < original.count / 5)
    let decoded = try RelayGzip.decompress(compressed)
    #expect(decoded == original)

    #expect(throws: Error.self) {
        _ = try RelayGzip.decompress(Data([0x1f, 0x8b, 0x00, 0x01, 0x02]))
    }
}

@Test func jsonValueFormatsIntegerNumbersCleanlyForQueryParams() {
    #expect(JSONValue.number(40).text == "40")
    #expect(JSONValue.number(0).text == "0")
}
