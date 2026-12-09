package com.suzent.mobile

import java.io.File
import java.security.MessageDigest
import org.json.JSONObject

/** One cached conversation window alongside the server ETag for conditional revalidation. */
data class CachedChat(val chat: Chat, val etag: String?)

/**
 * Two-tier conversation cache (in-memory LRU + persistent cache-dir JSON files) scoped per desktop.
 *
 * Opening a recently viewed conversation renders straight from RAM in zero round-trips, cold starts
 * render from disk in milliseconds, and background revalidation uses `If-None-Match` so unchanged
 * conversations cost a 0-byte 304.
 */
class ChatCache(
    private val cacheRoot: File,
    private val maxMemoryEntries: Int = 24,
    private val maxDiskFilesPerDesktop: Int = 40,
) {
    private val memory = object : LinkedHashMap<String, CachedChat>(32, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, CachedChat>?): Boolean =
            size > maxMemoryEntries
    }

    private fun memoryKey(desktopId: String, chatId: String): String = "$desktopId/$chatId"

    private fun desktopDir(desktopId: String): File =
        File(cacheRoot, "chat-cache/${sha256Hex(desktopId).take(16)}")

    private fun chatFile(desktopId: String, chatId: String): File =
        File(desktopDir(desktopId), "${sha256Hex(chatId).take(32)}.cache")

    fun getMemory(desktopId: String, chatId: String): CachedChat? = synchronized(memory) {
        memory[memoryKey(desktopId, chatId)]
    }

    fun putMemory(desktopId: String, chatId: String, chat: Chat, etag: String?) {
        synchronized(memory) {
            memory[memoryKey(desktopId, chatId)] = CachedChat(chat, etag)
        }
    }

    fun getDisk(desktopId: String, chatId: String): CachedChat? {
        val file = chatFile(desktopId, chatId)
        if (!file.isFile) return null
        return runCatching {
            val raw = file.readText(Charsets.UTF_8)
            val newline = raw.indexOf('\n')
            if (newline < 0) return null
            val etag = raw.substring(0, newline).ifBlank { null }
            val json = raw.substring(newline + 1)
            val chat = Chat.parse(JSONObject(json))
            file.setLastModified(System.currentTimeMillis())
            CachedChat(chat, etag).also { putMemory(desktopId, chatId, it.chat, it.etag) }
        }.getOrNull()
    }

    fun putDisk(desktopId: String, chatId: String, etag: String?, rawJson: String) {
        runCatching {
            val dir = desktopDir(desktopId)
            dir.mkdirs()
            val target = chatFile(desktopId, chatId)
            val partial = File(dir, "${target.name}.tmp")
            val header = (etag ?: "").replace('\n', ' ').replace('\r', ' ')
            partial.writeText("$header\n$rawJson", Charsets.UTF_8)
            if (!partial.renameTo(target)) {
                target.writeText("$header\n$rawJson", Charsets.UTF_8)
                partial.delete()
            }
            pruneDesktopDir(dir)
        }
    }

    fun remove(desktopId: String, chatId: String) {
        synchronized(memory) { memory.remove(memoryKey(desktopId, chatId)) }
        runCatching { chatFile(desktopId, chatId).delete() }
    }

    fun clearDesktop(desktopId: String) {
        val prefix = "$desktopId/"
        synchronized(memory) {
            memory.keys.removeAll { it.startsWith(prefix) }
        }
        runCatching { desktopDir(desktopId).deleteRecursively() }
    }

    private fun pruneDesktopDir(dir: File) {
        val files = dir.listFiles { file -> file.isFile && file.name.endsWith(".cache") } ?: return
        if (files.size <= maxDiskFilesPerDesktop) return
        files.sortedBy { it.lastModified() }
            .take(files.size - maxDiskFilesPerDesktop)
            .forEach { it.delete() }
    }

    private fun sha256Hex(value: String): String =
        MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
}

/**
 * Merges a freshly fetched tail window into an already-loaded conversation so scrolling back to
 * older pages is preserved when new turns arrive. Falls back to [incoming] when history shrank or
 * does not overlap (e.g. after edit, retry, or compaction).
 */
fun mergeChatWindow(existing: Chat?, incoming: Chat): Chat {
    if (existing == null || existing.id != incoming.id) return incoming
    val preservedModels = if (incoming.models.isEmpty() && incoming.model != null) existing.models else incoming.models
    val existingEnd = existing.messageOffset + existing.messages.size
    val canStitch = existing.messages.isNotEmpty() &&
        incoming.messageOffset > existing.messageOffset &&
        incoming.messageOffset <= existingEnd &&
        (incoming.totalMessages == null || incoming.totalMessages >= existingEnd)
    return if (canStitch) {
        val prefixCount = incoming.messageOffset - existing.messageOffset
        incoming.copy(
            messages = existing.messages.take(prefixCount) + incoming.messages,
            models = preservedModels,
            messageOffset = existing.messageOffset,
            hasMoreMessages = existing.hasMoreMessages,
        )
    } else {
        incoming.copy(models = preservedModels)
    }
}

/** Prepends an older message page onto [current], updating window offset and remaining flag. */
fun prependOlderMessages(current: Chat, older: Chat): Chat {
    if (older.id != current.id || older.messageOffset >= current.messageOffset) return current
    val needed = current.messageOffset - older.messageOffset
    val prefix = if (older.messages.size > needed) older.messages.take(needed) else older.messages
    val total = listOfNotNull(current.totalMessages, older.totalMessages).maxOrNull()
    return current.copy(
        messages = prefix + current.messages,
        messageOffset = older.messageOffset,
        hasMoreMessages = older.hasMoreMessages,
        totalMessages = total,
    )
}
