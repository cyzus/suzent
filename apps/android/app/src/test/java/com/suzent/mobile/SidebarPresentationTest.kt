package com.suzent.mobile

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class SidebarPresentationTest {
    @Test fun groupsSurvivePinProjectAndTaskPartitioning() {
        val fixture = JSONObject(requireNotNull(javaClass.classLoader?.getResourceAsStream("sidebar-group-fixtures.json"))
            .bufferedReader().use { it.readText() })
        val source = fixture.getJSONArray("chats")
        val chats = (0 until source.length()).map { Chat.parse(source.getJSONObject(it)) }
        val jobs = fixture.getJSONArray("tasks")
        val tasks = (0 until jobs.length()).map { ScheduledTask.parse(jobs.getJSONObject(it)) }
        val rows = sidebarChats(chats, "", setOf("parent", "child", "other"))
        assertEquals(listOf("parent", "child", "grandchild"), rows.filter { it.root.pinned }.map { it.chat.id })
        assertEquals(listOf("parent", "child", "grandchild"), rows.filter { it.root.projectId == "p1" }.map { it.chat.id })
        assertFalse(rows.first { it.chat.id == "other-child" }.root.pinned)
        val groups = scheduledSidebarGroups(chats, tasks, "", setOf("cron-1", "cron-2"))
        assertEquals(listOf("cron-child-1"), groups[0].children.map { it.chat.id })
        assertEquals(listOf("cron-child-2"), groups[1].children.map { it.chat.id })
        val found = scheduledSidebarGroups(chats, tasks, "sources", emptySet())
        assertEquals("1", found.single().task?.id)
        assertEquals("cron-1", found.single().root?.chat?.id)
        assertEquals(listOf("cron-child-1"), found.single().children.map { it.chat.id })
        assertEquals(1, found.single().children.single().depth)
    }

    @Test fun sharedHierarchyFixtures() {
        val fixture = JSONObject(requireNotNull(javaClass.classLoader?.getResourceAsStream("sidebar-fixtures.json"))
            .bufferedReader().use { it.readText() })
        val source = fixture.getJSONArray("chats")
        val chats = (0 until source.length()).map { Chat.parse(source.getJSONObject(it)) }
        val cases = fixture.getJSONArray("cases")
        for (index in 0 until cases.length()) {
            val case = cases.getJSONObject(index)
            val expanded = case.getJSONArray("expanded")
            val rows = sidebarChats(chats, case.getString("search"), (0 until expanded.length()).map { expanded.getString(it) }.toSet())
            val ids = case.getJSONArray("ids")
            val depths = case.getJSONArray("depths")
            assertEquals((0 until ids.length()).map { ids.getString(it) }, rows.map { it.chat.id })
            assertEquals((0 until depths.length()).map { depths.getInt(it) }, rows.map { it.depth })
        }
        assertTrue(chats.first().isSubagent)
        assertTrue(chats.last().isScheduled)
        assertEquals(2, sidebarChats(chats, "", emptySet()).first().childCount)
    }

    @Test fun cyclesRemainVisibleAndFinite() {
        val chats = listOf(Chat("a", "A", false, emptyList(), platform = "subagent", parentChatId = "b"),
            Chat("b", "B", false, emptyList(), platform = "subagent", parentChatId = "a"))
        assertEquals(listOf("a", "b"), sidebarChats(chats, "", setOf("a", "b")).map { it.chat.id })
    }

    @Test fun hiddenChatsLeaveTheListButTheirForksStay() {
        fun chat(id: String, json: String) = Chat.parse(JSONObject(json).put("id", id))
        val chats = listOf(
            chat("board", """{"title":"On the board"}"""),
            chat("fork", """{"title":"Fork","forkedFromChatId":"board"}"""),
            chat("fork-sub", """{"title":"Fork's agent","platform":"subagent","parentChatId":"fork"}"""),
            chat("sub", """{"title":"Agent","platform":"subagent","parentChatId":"board"}"""),
            chat("sub-sub", """{"title":"Deeper agent","platform":"subagent","parentChatId":"sub"}"""),
            chat("other", """{"title":"Other"}"""),
            chat("other-fork", """{"title":"Running fork","forkedFromChatId":"other"}"""),
        )
        val rows = sidebarChats(chats, "", setOf("fork"), hidden = setOf("board", "other-fork"))
        assertEquals(listOf("fork", "fork-sub", "other"), rows.map { it.chat.id })
        assertEquals(listOf(0, 1, 0), rows.map { it.depth })
        assertEquals("On the board", rows.first().parentTitle)
        assertEquals(0, rows.last().childCount)
    }

    @Test fun taskWithoutConversationIsNotOpenable() {
        val task = ScheduledTask.parse(JSONObject("""{"id":"7","name":"Report","active":true,"chatId":null,"nextRunAt":null,"isRunning":false,"hasError":false}"""))
        assertNull(task.chatId)
        assertNull(task.nextRunAt)
        assertFalse(task.hasError)
    }

    @Test fun scheduledDescendantsStayInTheTaskSection() {
        val chats = listOf(Chat("cron-1", "Report", false, emptyList(), platform = "cron"),
            Chat("child", "Check sources", false, emptyList(), platform = "subagent", parentChatId = "cron-1"),
            Chat("regular", "Regular", false, emptyList()))
        assertEquals(setOf("cron-1", "child"), scheduledChatIds(chats))
    }

    @Test fun forksAndSubagentsNestWithThreeLevelVisualCap() {
        val chats = listOf(
            Chat("root", "Root", false, emptyList(), projectId = "p1"),
            Chat("fork1", "Fork 1", false, emptyList(), projectId = "p1", forkedFromId = "root"),
            Chat("fork2", "Fork 2", false, emptyList(), projectId = "p1", forkedFromId = "fork1"),
            Chat("sub", "Deep sub", false, emptyList(), platform = "subagent", parentChatId = "fork2", projectId = "p1"),
            Chat("moved", "Moved fork", false, emptyList(), projectId = "p2", forkedFromId = "root"),
        )
        val defaults = sidebarChats(chats, "", emptySet())
        assertEquals(listOf("root", "fork1", "fork2", "moved"), defaults.map { it.chat.id })
        assertEquals(listOf(0, 1, 2, 0), defaults.map { it.depth })
        assertEquals(3, defaults.first().childCount)

        val expandedDeep = sidebarChats(chats, "", setOf("fork2"))
        val deep = expandedDeep.first { it.chat.id == "sub" }
        assertEquals(3, deep.depth)
        assertEquals(MAX_SIDEBAR_VISUAL_DEPTH, deep.visualDepth)
        assertTrue(deep.clamped)

        val collapsedRoot = sidebarChats(chats, "", emptySet(), collapsed = setOf("root"))
        assertEquals(listOf("root", "moved"), collapsedRoot.map { it.chat.id })
        assertEquals(setOf("fork2", "fork1", "root"), sidebarAncestorIds("sub", chats))
    }

    @Test fun activeForkBubblesRootAndForkOfScheduledSubagentStaysRoot() {
        val ordered = listOf(
            Chat("newest-fork", "Newest fork", false, emptyList(), forkedFromId = "old-root"),
            Chat("middle", "Middle chat", false, emptyList()),
            Chat("old-root", "Old root", false, emptyList()),
        )
        assertEquals(listOf("old-root", "newest-fork", "middle"), sidebarChats(ordered, "", emptySet()).map { it.chat.id })

        val scheduledChain = listOf(
            Chat("cron-1", "Daily", false, emptyList(), platform = "cron"),
            Chat("cron-sub", "Worker", false, emptyList(), platform = "subagent", parentChatId = "cron-1"),
            Chat("fork-of-sub", "Branch", false, emptyList(), forkedFromId = "cron-sub"),
        )
        val rows = sidebarChats(scheduledChain, "", emptySet())
        val forkRow = rows.first { it.chat.id == "fork-of-sub" }
        assertEquals(0, forkRow.depth)
    }

    @Test fun sharedSidebarTreeFixtures() {
        val fixture = JSONObject(requireNotNull(javaClass.classLoader?.getResourceAsStream("sidebar-tree-fixtures.json"))
            .bufferedReader().use { it.readText() })
        val source = fixture.getJSONArray("chats")
        val chats = (0 until source.length()).map { Chat.parse(source.getJSONObject(it)) }
        val boardArray = fixture.getJSONArray("board")
        val board = (0 until boardArray.length()).mapNotNull { ChatBoardRow.parse(boardArray.getJSONObject(it)) }
        val boardStatuses = sidebarBoardStatuses(board)
        val cases = fixture.getJSONArray("cases")
        for (index in 0 until cases.length()) {
            val case = cases.getJSONObject(index)
            val name = case.getString("name")
            val expandedArr = case.getJSONArray("expanded")
            val collapsedArr = case.getJSONArray("collapsed")
            val expanded = (0 until expandedArr.length()).map { expandedArr.getString(it) }.toSet()
            val collapsed = (0 until collapsedArr.length()).map { collapsedArr.getString(it) }.toSet()
            val actual = sidebarChats(chats, case.getString("search"), expanded, collapsed, boardStatuses)
            val expectedRows = case.getJSONArray("rows")
            assertEquals("Case $name: row count", expectedRows.length(), actual.size)
            for (rowIdx in 0 until expectedRows.length()) {
                val expected = expectedRows.getJSONObject(rowIdx)
                val row = actual[rowIdx]
                val id = expected.getString("id")
                assertEquals("Case $name: id", id, row.chat.id)
                assertEquals("Case $name: depth ($id)", expected.getInt("depth"), row.depth)
                assertEquals("Case $name: visualDepth ($id)", expected.getInt("visualDepth"), row.visualDepth)
                assertEquals("Case $name: clamped ($id)", expected.getBoolean("clamped"), row.clamped)
                assertEquals("Case $name: relation ($id)", expected.getString("relation"), row.relation.wireName)
                val expectedParentId = if (expected.isNull("parentId")) null else expected.getString("parentId")
                assertEquals("Case $name: parentId ($id)", expectedParentId, row.parentId)
                val expectedParentTitle = if (expected.isNull("parentTitle")) null else expected.getString("parentTitle")
                assertEquals("Case $name: parentTitle ($id)", expectedParentTitle, row.parentTitle)
                assertEquals("Case $name: childCount ($id)", expected.getInt("childCount"), row.childCount)
                assertEquals("Case $name: hasForkDescendant ($id)", expected.getBoolean("hasForkDescendant"), row.hasForkDescendant)
                assertEquals("Case $name: isExpanded ($id)", expected.getBoolean("isExpanded"), row.isExpanded)
                assertEquals("Case $name: isLastSibling ($id)", expected.getBoolean("isLastSibling"), row.isLastSibling)
                val maskArr = expected.getJSONArray("ancestorHasNext")
                val expectedMask = (0 until maskArr.length()).map { maskArr.getBoolean(it) }
                assertEquals("Case $name: ancestorHasNext ($id)", expectedMask, row.ancestorHasNext)
                val expectedStatus = if (expected.isNull("status")) null else expected.getString("status")
                assertEquals("Case $name: status ($id)", expectedStatus, row.status?.kind)
            }
        }

        assertEquals(
            SidebarTreeStatus.APPROVAL,
            sidebarProjectStatus("p1", "Alpha", projectRunning = false, loadedRows = emptyList(), board = board),
        )
        assertEquals(
            SidebarTreeStatus.RUNNING,
            sidebarProjectStatus("p2", "Beta", projectRunning = true, loadedRows = emptyList(), board = board),
        )
    }
}
