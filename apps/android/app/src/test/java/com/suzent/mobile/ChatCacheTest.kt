package com.suzent.mobile

import java.nio.file.Files
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ChatCacheTest {
    @Test fun memoryAndDiskCachePersistAndEvictCleanly() {
        val dir = Files.createTempDirectory("suzent-chat-cache").toFile()
        try {
            val cache = ChatCache(dir, maxMemoryEntries = 2, maxDiskFilesPerDesktop = 2)
            val raw1 = """{"id":"c1","title":"One","isRunning":false,"totalMessages":50,"messageOffset":40,"hasMoreMessages":true,"messages":[{"role":"user","content":"Hello"}]}"""
            val raw2 = """{"id":"c2","title":"Two","isRunning":false,"messages":[{"role":"user","content":"World"}]}"""
            val raw3 = """{"id":"c3","title":"Three","isRunning":false,"messages":[{"role":"user","content":"Third"}]}"""

            val chat1 = Chat.parse(JSONObject(raw1))
            assertEquals(50, chat1.totalMessages)
            assertEquals(40, chat1.messageOffset)
            assertTrue(chat1.hasOlderMessages)

            cache.putMemory("desk-a", "c1", chat1, """W/"abc123"""")
            cache.putDisk("desk-a", "c1", """W/"abc123"""", raw1)

            // Memory hit returns exact ETag and chat
            val memHit = cache.getMemory("desk-a", "c1")
            assertNotNull(memHit)
            assertEquals("""W/"abc123"""", memHit!!.etag)
            assertEquals("One", memHit.chat.title)

            // Cold cache instance reads from disk and rehydrates memory
            val cold = ChatCache(dir, maxMemoryEntries = 2, maxDiskFilesPerDesktop = 2)
            assertNull(cold.getMemory("desk-a", "c1"))
            val diskHit = cold.getDisk("desk-a", "c1")
            assertNotNull(diskHit)
            assertEquals("""W/"abc123"""", diskHit!!.etag)
            assertEquals(40, diskHit.chat.messageOffset)
            assertTrue(diskHit.chat.hasOlderMessages)
            assertNotNull(cold.getMemory("desk-a", "c1"))

            // LRU eviction in memory and disk pruning
            cold.putDisk("desk-a", "c2", null, raw2)
            Thread.sleep(15)
            cold.putDisk("desk-a", "c3", null, raw3)
            cold.putMemory("desk-a", "c2", Chat.parse(JSONObject(raw2)), null)
            cold.putMemory("desk-a", "c3", Chat.parse(JSONObject(raw3)), null)
            assertNull(cold.getMemory("desk-a", "c1"))

            // Clear desktop removes both memory and disk entries
            cold.clearDesktop("desk-a")
            assertNull(cold.getMemory("desk-a", "c2"))
            assertNull(cold.getDisk("desk-a", "c3"))
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test fun mergeChatWindowPreservesScrolledBackHistoryAndReplacesOnEdit() {
        val existing = Chat(
            id = "c1",
            title = "Chat",
            running = false,
            messages = (10 until 20).map { ChatMessage("user", "m$it") },
            model = "gpt-5",
            models = listOf("gpt-5", "claude"),
            totalMessages = 20,
            messageOffset = 10,
            hasMoreMessages = true,
        )
        // New turn arrives: tail window shifts to [12..22]
        val appended = Chat(
            id = "c1",
            title = "Chat",
            running = false,
            messages = (12 until 22).map { ChatMessage("user", "m$it") },
            model = "gpt-5",
            models = emptyList(),
            totalMessages = 22,
            messageOffset = 12,
            hasMoreMessages = true,
        )
        val stitched = mergeChatWindow(existing, appended)
        assertEquals(10, stitched.messageOffset)
        assertEquals(12, stitched.messages.size)
        assertEquals("m10", stitched.messages.first().content)
        assertEquals("m21", stitched.messages.last().content)
        assertEquals(listOf("gpt-5", "claude"), stitched.models)
        assertTrue(stitched.hasMoreMessages)

        // Edit/compaction shrinks totalMessages -> replace cleanly
        val shrunk = Chat(
            id = "c1",
            title = "Chat",
            running = false,
            messages = (0 until 4).map { ChatMessage("user", "new$it") },
            totalMessages = 4,
            messageOffset = 0,
            hasMoreMessages = false,
        )
        val replaced = mergeChatWindow(existing, shrunk)
        assertEquals(0, replaced.messageOffset)
        assertEquals(4, replaced.messages.size)
        assertFalse(replaced.hasMoreMessages)
    }

    @Test fun prependOlderMessagesCombinesWindowsWithoutDuplication() {
        val current = Chat(
            id = "c1",
            title = "Chat",
            running = false,
            messages = (20 until 30).map { ChatMessage("user", "m$it") },
            totalMessages = 30,
            messageOffset = 20,
            hasMoreMessages = true,
        )
        val older = Chat(
            id = "c1",
            title = "Chat",
            running = false,
            messages = (10 until 20).map { ChatMessage("user", "m$it") },
            totalMessages = 30,
            messageOffset = 10,
            hasMoreMessages = true,
        )
        val combined = prependOlderMessages(current, older)
        assertEquals(10, combined.messageOffset)
        assertEquals(20, combined.messages.size)
        assertEquals("m10", combined.messages.first().content)
        assertEquals("m29", combined.messages.last().content)
        assertTrue(combined.hasOlderMessages)
    }

    @Test fun presentMessagesRespectsIndexOffsetForActionsAndGrouping() {
        val window = listOf(
            ChatMessage("user", "Hello", timestamp = "2026-12-08T10:00:00Z"),
            ChatMessage("assistant", "", parts = listOf(MessagePart("tool", toolName = "read_file", toolCallId = "t1", output = "ok"))),
            ChatMessage("assistant", "Done", timestamp = "2026-12-08T10:00:05Z"),
        )
        val rows = presentMessages(window, indexOffset = 50)
        assertEquals(2, rows.size)
        assertEquals(50, rows[0].messageIndex)
        assertEquals(52, rows[1].messageIndex)
        assertEquals(51, rows[1].firstMessageIndex)
        assertEquals(5, rows[1].workedSeconds)
    }
}
