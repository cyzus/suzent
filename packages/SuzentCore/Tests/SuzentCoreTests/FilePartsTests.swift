import Foundation
import Testing
@testable import SuzentCore

private actor Desktop {
    private(set) var asked: [Int] = []
    var total: Int
    let file: Data

    init(_ count: Int) {
        file = Data((0..<count).map { UInt8($0 % 251) })
        total = count
    }

    func grow() { total += 1 }

    func part(_ offset: Int, _ length: Int) -> FilePart {
        asked.append(offset)
        return FilePart(data: file.subdata(in: offset..<min(file.count, offset + length)), total: total)
    }
}

private func folder() throws -> URL {
    let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
    return folder
}

@Test func eachBlockIsFetchedOnceEvenAcrossViewings() async throws {
    let folder = try folder()
    defer { try? FileManager.default.removeItem(at: folder) }
    let local = folder.appendingPathComponent("video.mp4")
    let desktop = Desktop(1024 * 3 + 10)
    let fetch: FileParts.Fetch = { await desktop.part($0, $1) }
    let first = FileParts(local, block: 1024)
    #expect(try await first.size(fetch) == 1024 * 3 + 10)
    _ = try await first.bytes(0, fetch)
    #expect(await desktop.asked == [0])

    let second = FileParts(local, block: 1024)
    await second.readAhead(0, count: 2, fetch)
    var read = Data()
    for index in 0..<4 { read += try await second.bytes(index, fetch) }
    #expect(read == desktop.file)
    #expect(await desktop.asked.sorted() == [0, 1024, 2048, 3072])
    #expect(try FileManager.default.contentsOfDirectory(atPath: folder.path) == ["video.mp4"])
    #expect(try Data(contentsOf: local) == desktop.file)
}

@Test func aFileThatChangesIsRefused() async throws {
    let folder = try folder()
    defer { try? FileManager.default.removeItem(at: folder) }
    let desktop = Desktop(4096)
    let fetch: FileParts.Fetch = { await desktop.part($0, $1) }
    let parts = FileParts(folder.appendingPathComponent("video.mp4"), block: 1024)
    _ = try await parts.bytes(0, fetch)
    await desktop.grow()
    await #expect(throws: ClientError.self) { try await parts.bytes(1, fetch) }
}
