import Foundation
import os

/// The blocks of a desktop file this phone has read so far, kept beside `local` so they are read only once.
/// With the last block in place they become `local` itself.
public actor FileParts {
    public typealias Fetch = @Sendable (_ offset: Int, _ length: Int) async throws -> FilePart

    private struct Saved: Codable {
        var block: Int
        var total: Int
        var held: Set<Int>
    }

    /// The relay carries at most this much in one message.
    public static let blockSize = 256 * 1024
    private static let open = OSAllocatedUnfairLock(initialState: [String: FileParts]())

    /// One instance for each file, so a cover and a player reading the same video share its blocks.
    public static func of(_ local: URL) -> FileParts {
        open.withLock { files in
            if let parts = files[local.path] { return parts }
            let parts = FileParts(local)
            files[local.path] = parts
            return parts
        }
    }

    public nonisolated let block: Int
    private let local: URL
    private let data: URL
    private let map: URL
    private var saved: Saved?
    private var fetching: [Int: Task<Data, Error>] = [:]

    public init(_ local: URL, block: Int = FileParts.blockSize) {
        self.local = local
        self.block = block
        data = URL(fileURLWithPath: local.path + ".parts")
        map = URL(fileURLWithPath: local.path + ".parts-map")
        if FileManager.default.fileExists(atPath: data.path), let stored = try? Data(contentsOf: map),
           let known = try? JSONDecoder().decode(Saved.self, from: stored), known.block == block {
            saved = known
        }
    }

    private var complete: Bool { FileManager.default.fileExists(atPath: local.path) }

    /// The file's length, learned with its first block.
    public func size(_ fetch: @escaping Fetch) async throws -> Int {
        if let known { return known }
        _ = try await bytes(0, fetch)
        guard let known else { throw ClientError.invalidResponse }
        return known
    }

    private var known: Int? {
        complete ? (try? FileManager.default.attributesOfItem(atPath: local.path)[.size] as? Int) ?? nil : saved?.total
    }

    /// One block, from this phone when it has been read before.
    public func bytes(_ index: Int, _ fetch: @escaping Fetch) async throws -> Data {
        if let held = read(index) { return held }
        // Someone else's request may stop at a limit of its own, so its failure isn't this one's.
        if let running = fetching[index], let shared = try? await running.value { return shared }
        return try await request(index, fetch).value
    }

    /// Asks for the blocks after `index` that aren't here yet, without waiting for them.
    public func readAhead(_ index: Int, count: Int, _ fetch: @escaping Fetch) {
        guard !complete, let saved else { return }
        for next in (index + 1)..<(index + 1 + count) where next * block < saved.total && !saved.held.contains(next) {
            _ = request(next, fetch)
        }
    }

    private func request(_ index: Int, _ fetch: @escaping Fetch) -> Task<Data, Error> {
        if let running = fetching[index] { return running }
        let task = Task {
            defer { fetching[index] = nil }
            let part = try await fetch(index * block, block)
            try store(index, part)
            return part.data
        }
        fetching[index] = task
        return task
    }

    private func read(_ index: Int) -> Data? {
        guard let total = known, complete || saved?.held.contains(index) == true else { return nil }
        let start = index * block
        let length = min(block, total - start)
        guard length > 0 else { return nil }
        if let file = try? FileHandle(forReadingFrom: complete ? local : data) {
            defer { try? file.close() }
            if (try? file.seek(toOffset: UInt64(start))) != nil, let bytes = try? file.read(upToCount: length), bytes.count == length { return bytes }
        }
        // The system may clear the cache at any time.
        forget()
        return nil
    }

    private func store(_ index: Int, _ part: FilePart) throws {
        guard !complete else { return }
        if let saved, saved.total != part.total { forget(); throw ClientError.invalidResponse }
        guard part.data.count == min(block, part.total - index * block) else { throw ClientError.invalidResponse }
        let files = FileManager.default
        var next = saved ?? Saved(block: block, total: part.total, held: [])
        if !files.fileExists(atPath: data.path) {
            next.held = []
            try files.createDirectory(at: data.deletingLastPathComponent(), withIntermediateDirectories: true)
            guard files.createFile(atPath: data.path, contents: nil) else { throw CocoaError(.fileWriteUnknown) }
        }
        let file = try FileHandle(forWritingTo: data)
        defer { try? file.close() }
        try file.seek(toOffset: UInt64(index * block))
        try file.write(contentsOf: part.data)
        next.held.insert(index)
        saved = next
        if next.held.count * block >= next.total, (try? files.moveItem(at: data, to: local)) != nil {
            try? files.removeItem(at: map)
        } else {
            try JSONEncoder().encode(next).write(to: map, options: .atomic)
        }
    }

    private func forget() {
        saved = nil
        try? FileManager.default.removeItem(at: data)
        try? FileManager.default.removeItem(at: map)
    }
}
