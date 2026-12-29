package com.suzent.mobile

import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test

class NavigationTest {
    @Test fun demoPagesSearchAndPinsIndependently() = runBlocking {
        val fixture = requireNotNull(javaClass.classLoader?.getResource("demo.json")).readText()
        val client = DemoClient(fixture, language = "en")
        repeat(35) { client.create("Page $it", "demo-home") }
        val initial = client.initialNavigation()
        assertEquals(30, initial.recent.chats.size)
        assertEquals(30, initial.recent.nextOffset)
        assertEquals(listOf("demo-welcome"), initial.pinned.chats.map { it.id })
        assertTrue(initial.metadata.regent?.isRegent == true)
        val second = client.chatPage(ChatPageQuery(), 30)
        assertNull(second.nextOffset)
        assertTrue(initial.recent.chats.map { it.id }.toSet().intersect(second.chats.map { it.id }.toSet()).isEmpty())
        assertEquals(listOf("demo-failure"), client.chatPage(ChatPageQuery("search", "digest")).chats.map { it.id })
        assertEquals(37, initial.metadata.projects.first { it.id == "demo-home" }.chatCount)
    }
    @Test fun appendedPagesDeduplicateUpdatedRows() {
        val first = ChatPage(listOf(Chat("a", "Old", false, emptyList()), Chat("b", "B", false, emptyList())), 3, 2)
        val next = ChatPage(listOf(Chat("a", "New", false, emptyList()), Chat("c", "C", false, emptyList())), 3, null)
        val merged = first.appending(next)
        assertEquals(3, merged.chats.map { it.id }.toSet().size)
        assertEquals("New", merged.chats.first { it.id == "a" }.title)
        assertNull(merged.nextOffset)
    }
    @Test fun localChatPagePreservesParentChildTreesAcrossBoundaries() {
        val chats = listOf(
            Chat("deep-sub", "Deep worker needle", false, emptyList(), projectId = "p1", platform = "subagent", parentChatId = "recent-fork"),
            Chat("recent-fork", "Recent fork", false, emptyList(), projectId = "p1", forkedFromId = "old-parent"),
            Chat("pinned-child", "Child of pinned", false, emptyList(), projectId = "p1", platform = "subagent", parentChatId = "pinned-parent"),
            Chat("filler-1", "Filler 1", false, emptyList(), projectId = "p1"),
            Chat("filler-2", "Filler 2", false, emptyList(), projectId = "p1"),
            Chat("old-parent", "Old parent", false, emptyList(), projectId = "p1"),
            Chat("pinned-parent", "Pinned parent", false, emptyList(), projectId = "p1", pinned = true),
        )
        val recent = localChatPage(chats, ChatPageQuery(), offset = 0, limit = 2)
        val recentIds = recent.chats.map { it.id }.toSet()
        assertTrue(setOf("old-parent", "recent-fork", "deep-sub").all { it in recentIds })
        assertEquals(2, recent.nextOffset)

        val pinned = localChatPage(chats, ChatPageQuery("pinned"), offset = 0, limit = 10)
        assertEquals(setOf("pinned-parent", "pinned-child"), pinned.chats.map { it.id }.toSet())

        val search = localChatPage(chats, ChatPageQuery("search", "needle"), offset = 0, limit = 10)
        assertEquals(setOf("deep-sub", "recent-fork", "old-parent"), search.chats.map { it.id }.toSet())
    }
}
