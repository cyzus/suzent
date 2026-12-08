import CryptoKit
import Foundation

/// One cached conversation window alongside the server ETag for conditional revalidation.
public struct CachedChat: Sendable {
    public let chat: Chat
    public let etag: String?
    public init(chat: Chat, etag: String?) {
        self.chat = chat
        self.etag = etag
    }
}

/// Two-tier conversation cache (in-memory LRU + persistent Caches JSON files) scoped per desktop.
public final class ChatCache: @unchecked Sendable {
    private let root: URL
    private let maxMemoryEntries: Int
    private let maxDiskFilesPerDesktop: Int
    private let lock = NSLock()
    private var memory: [String: CachedChat] = [:]
    private var order: [String] = []

    public static var `default`: ChatCache {
        let base = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return ChatCache(root: base)
    }

    public init(root: URL, maxMemoryEntries: Int = 24, maxDiskFilesPerDesktop: Int = 40) {
        self.root = root
        self.maxMemoryEntries = maxMemoryEntries
        self.maxDiskFilesPerDesktop = maxDiskFilesPerDesktop
    }

    private func memoryKey(desktopID: String, chatID: String) -> String { "\(desktopID)/\(chatID)" }

    private func desktopDir(_ desktopID: String) -> URL {
        root.appendingPathComponent("chat-cache/\(sha256Hex(desktopID).prefix(16))", isDirectory: true)
    }

    private func chatFile(desktopID: String, chatID: String) -> URL {
        desktopDir(desktopID).appendingPathComponent("\(sha256Hex(chatID).prefix(32)).cache")
    }

    public func getMemory(desktopID: String, chatID: String) -> CachedChat? {
        let key = memoryKey(desktopID: desktopID, chatID: chatID)
        return lock.withLock {
            guard let entry = memory[key] else { return nil }
            if let idx = order.firstIndex(of: key) {
                order.remove(at: idx)
                order.append(key)
            }
            return entry
        }
    }

    public func putMemory(desktopID: String, chatID: String, chat: Chat, etag: String?) {
        let key = memoryKey(desktopID: desktopID, chatID: chatID)
        lock.withLock {
            memory[key] = CachedChat(chat: chat, etag: etag)
            if let idx = order.firstIndex(of: key) { order.remove(at: idx) }
            order.append(key)
            while order.count > maxMemoryEntries {
                let evicted = order.removeFirst()
                memory.removeValue(forKey: evicted)
            }
        }
    }

    public func getDisk(desktopID: String, chatID: String) -> CachedChat? {
        let file = chatFile(desktopID: desktopID, chatID: chatID)
        guard let raw = try? Data(contentsOf: file),
              let newline = raw.firstIndex(of: UInt8(ascii: "\n")) else { return nil }
        let header = String(decoding: raw[..<newline], as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
        let payload = raw[raw.index(after: newline)...]
        guard let chat = try? JSONDecoder().decode(Chat.self, from: payload) else { return nil }
        try? FileManager.default.setAttributes([.modificationDate: Date()], ofItemAtPath: file.path)
        let entry = CachedChat(chat: chat, etag: header.isEmpty ? nil : header)
        putMemory(desktopID: desktopID, chatID: chatID, chat: chat, etag: entry.etag)
        return entry
    }

    public func putDisk(desktopID: String, chatID: String, etag: String?, rawData: Data) {
        let dir = desktopDir(desktopID)
        let file = chatFile(desktopID: desktopID, chatID: chatID)
        let header = (etag ?? "").replacingOccurrences(of: "\n", with: " ").replacingOccurrences(of: "\r", with: " ")
        var payload = Data((header + "\n").utf8)
        payload.append(rawData)
        do {
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            try payload.write(to: file, options: .atomic)
            pruneDesktopDir(dir)
        } catch {}
    }

    public func remove(desktopID: String, chatID: String) {
        let key = memoryKey(desktopID: desktopID, chatID: chatID)
        lock.withLock {
            memory.removeValue(forKey: key)
            order.removeAll { $0 == key }
        }
        try? FileManager.default.removeItem(at: chatFile(desktopID: desktopID, chatID: chatID))
    }

    public func clearDesktop(_ desktopID: String) {
        let prefix = "\(desktopID)/"
        lock.withLock {
            for key in memory.keys where key.hasPrefix(prefix) {
                memory.removeValue(forKey: key)
            }
            order.removeAll { $0.hasPrefix(prefix) }
        }
        try? FileManager.default.removeItem(at: desktopDir(desktopID))
    }

    private func pruneDesktopDir(_ dir: URL) {
        guard let urls = try? FileManager.default.contentsOfDirectory(
            at: dir, includingPropertiesForKeys: [.contentModificationDateKey], options: .skipsHiddenFiles
        ) else { return }
        let cacheFiles = urls.filter { $0.pathExtension == "cache" }
        guard cacheFiles.count > maxDiskFilesPerDesktop else { return }
        let sorted = cacheFiles.sorted { a, b in
            let da = (try? a.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
            let db = (try? b.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
            return da < db
        }
        for url in sorted.prefix(cacheFiles.count - maxDiskFilesPerDesktop) {
            try? FileManager.default.removeItem(at: url)
        }
    }

    private func sha256Hex(_ value: String) -> String {
        SHA256.hash(data: Data(value.utf8)).map { String(format: "%02x", $0) }.joined()
    }
}

/// Merges a freshly fetched tail window into an already-loaded conversation so scrolling back to
/// older pages is preserved when new turns arrive.
public func mergeChatWindow(existing: Chat?, incoming: Chat) -> Chat {
    var result = incoming
    guard let existing, existing.id == incoming.id else { return result }
    if result.models == nil && result.model != nil { result.models = existing.models }
    let existingMessages = existing.messages ?? []
    let incomingMessages = incoming.messages ?? []
    let existingOffset = existing.messageOffset ?? 0
    let incomingOffset = incoming.messageOffset ?? 0
    let existingEnd = existingOffset + existingMessages.count
    let canStitch = !existingMessages.isEmpty
        && incomingOffset > existingOffset
        && incomingOffset <= existingEnd
        && (incoming.totalMessages == nil || incoming.totalMessages! >= existingEnd)
    if canStitch {
        let prefixCount = incomingOffset - existingOffset
        result.messages = Array(existingMessages.prefix(prefixCount)) + incomingMessages
        result.messageOffset = existingOffset
        result.hasMoreMessages = existing.hasMoreMessages
    }
    return result
}

/// Prepends an older message page onto `current`, updating window offset and remaining flag.
public func prependOlderMessages(current: Chat, older: Chat) -> Chat {
    let currentOffset = current.messageOffset ?? 0
    let olderOffset = older.messageOffset ?? 0
    guard older.id == current.id, olderOffset < currentOffset else { return current }
    let needed = currentOffset - olderOffset
    let olderMessages = older.messages ?? []
    let prefix = olderMessages.count > needed ? Array(olderMessages.prefix(needed)) : olderMessages
    var updated = current
    updated.messages = prefix + (current.messages ?? [])
    updated.messageOffset = olderOffset
    updated.hasMoreMessages = older.hasMoreMessages
    if let a = current.totalMessages, let b = older.totalMessages {
        updated.totalMessages = max(a, b)
    } else {
        updated.totalMessages = current.totalMessages ?? older.totalMessages
    }
    return updated
}
