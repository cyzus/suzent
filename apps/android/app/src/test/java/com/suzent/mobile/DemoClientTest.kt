package com.suzent.mobile

import java.io.File
import java.nio.file.Files
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.launch
import kotlinx.coroutines.delay
import org.junit.Assert.*
import org.junit.Test

class DemoClientTest {
    @Test fun regentBoardKeepsOriginalReplyTextAndIndexes() {
        val board = RegentBoard.parse(org.json.JSONObject("""{"chats":[{"chatId":"c","title":"Work","state":"idle","openTasks":0,"doneTasks":1,"todo":{"kind":"review","id":2,"title":"Which?","options":["Plan A","Plan B"]}}],"nextSteps":[{"id":3,"title":"Ship","why":"Done"}]}"""))
        val todo = requireNotNull(board.chats.single().todo)
        assertFalse(board.todoActions)
        assertEquals(RegentAnswer(2, 1, "Plan B", true), todo.answer(1))
        assertEquals(RegentAnswer(2, 0, "Plan A", true), todo.answer(0, "Plan A"))
        assertEquals(RegentAnswer(2, 0, "New reply", false), todo.answer(0, "New reply"))
        assertNull(todo.answer(2))
        assertNull(todo.answer(1, "   /command"))
        assertNull(todo.answer(1, ""))
        assertNull(todo.copy(options = listOf(" /command")).answer(0))
        assertTrue(RegentBoard.parse(org.json.JSONObject().put("todoActions", true)).todoActions)
        val call = ResourceRequests.answerRegentTodo(WireRegentTodoRequest(todo.id, 1))
        assertEquals("POST", call.method)
        assertEquals(2, call.body?.getInt("todo_id"))
        assertEquals(1, call.body?.getInt("option"))
        assertEquals("Ship", board.nextSteps.single().title)
        assertTrue(RegentBoard.parse(org.json.JSONObject()).nextSteps.isEmpty())
    }

    private fun client(storage: File? = null, language: String = "en", duration: Long = 10) = DemoClient(
        requireNotNull(javaClass.classLoader?.getResource("demo.json")).readText(), storage, language, duration)

    @Test fun examplesIncludeSuccessfulAndFailedActivities() = runBlocking {
        for (language in listOf("en", "zh")) {
            val demo = client(language = language)
            assertEquals(2, demo.chat("demo-ui").messages.last().parts.count { it.type == "tool" })
            assertTrue(demo.chat("demo-failure").messages.last().parts.any(::activityFailed))
            assertTrue(demo.chat("demo-note").messages.last().content.isNotEmpty())
        }
    }

    @Test fun boardShowsWaitsAndMovesResolvedChats() = runBlocking {
        val demo = client()
        assertTrue(demo.supportsChatStates)
        val board = demo.chatBoard()
        assertEquals(listOf("demo-trip", "demo-failure"), board.filter { it.state == ChatBoardRow.State.WAITING }.map { it.chatId })
        assertTrue(board.all { it.lastActiveAt != null && java.time.Instant.parse(it.lastActiveAt) != null })
        demo.manageChat("demo-trip", "resolve")
        val resolved = demo.chatBoard().first { it.chatId == "demo-trip" }
        assertEquals(ChatBoardRow.State.RESOLVED, resolved.state)
        assertNull(resolved.waitingReason)
        demo.manageChat("demo-tools", "reopen")
        assertEquals(ChatBoardRow.State.IDLE, demo.chatBoard().first { it.chatId == "demo-tools" }.state)
        assertEquals("里斯本周末", client(language = "zh").chatBoard().first().title)
    }

    @Test fun boardRowsSkipUnknownStates() {
        val json = org.json.JSONObject("""{"chats": [{"chatId": "a", "title": "A", "state": "waiting", "waitingKind": "approval", "openTasks": 1},
            {"chatId": "b", "state": "archived"}, {"state": "idle"}], "counts": {}}""")
        val rows = ChatBoardRow.parseList(json)
        assertEquals(listOf("a"), rows.map { it.chatId })
        assertTrue(rows.single().blocksChat)
        assertNull(rows.single().projectName)
    }

    @Test fun overviewHasSamplePlanOnlyForTrip() = runBlocking {
        for (language in listOf("en", "zh")) {
            val demo = client(language = language)
            assertTrue(demo.supportsChatOverview)
            val trip = demo.overview("demo-trip")
            assertNotNull(trip.goal)
            assertEquals(2, trip.completedCount)
            assertEquals("in_progress", trip.tasks[2].status)
            assertEquals(4, trip.context.categories.size)
            val other = demo.overview("demo-note")
            assertNull(other.goal)
            assertTrue(other.tasks.isEmpty())
            assertNull(other.context.usedTokens)
        }
    }

    @Test fun regentQueueDistinguishesMissingFromEmptyAndPreservesReasons() {
        assertNull(ChatOverview.parse(org.json.JSONObject("{}")).workQueue)
        assertEquals(emptyList<ChatOverview.WorkChat>(), ChatOverview.parse(org.json.JSONObject("""{"workQueue":[]}""")).workQueue)
        val overview = ChatOverview.parse(org.json.JSONObject("""{"workQueue":[{"chatId":"shared","title":"Ship","state":"waiting","projectName":"Project","waitingKind":"task","waitingReason":"Need access","summary":"Blocked"}]}"""))
        assertEquals("Need access", overview.workQueue!!.single().waitingReason)
        assertEquals("shared", overview.workQueue.single().chatId)
    }

    @Test fun overviewParsesMissingUsageAndCancelledTasks() {
        val overview = ChatOverview.parse(org.json.JSONObject("""{"goal":null,"tasks":[{"id":"1","title":"A","activeForm":null,"status":"cancelled"}],
            "context":{"usedTokens":null,"limit":100000,"percent":null,"reserveTokens":null,"categories":[]}}"""))
        assertTrue(overview.tasks.single().isDone)
        assertNull(overview.tasks.single().activeForm)
        assertEquals(0, overview.completedCount)
        assertEquals(100_000, overview.context.limit)
        assertNull(overview.context.percent)
        assertEquals("18.4k", compactTokens(18_400))
        assertEquals("200k", compactTokens(200_000))
        assertEquals("<1%", percentText(0.4))
    }

    @Test fun streamsAndPersistsWithoutAConnection() = runBlocking {
        val directory = Files.createTempDirectory("suzent-demo").toFile()
        try {
            val storage = File(directory, "workspace.json")
            val demo = client(storage)
            val chat = demo.create("Test", "demo-travel")
            val buffer = LiveActivityBuffer()
            demo.send(chat.id, "Plan a trip")
            demo.observe(chat.id) { buffer.consume(it) }
            val saved = demo.chat(chat.id)
            assertFalse(saved.running)
            assertEquals(2, saved.messages.size)
            assertTrue(saved.messages.last().content.contains("Lisbon"))
            assertTrue(requireNotNull(buffer.drain()).any { it.type == "text" })
            assertEquals(saved.messages.last().content, client(storage).chat(chat.id).messages.last().content)
        } finally { directory.deleteRecursively() }
    }

    @Test fun approvalCanBeAllowedRejectedAndStopped() = runBlocking {
        val demo = client()
        val chat = demo.create("Tools")
        for (allowed in listOf(true, false)) {
            demo.send(chat.id, "tool approval")
            val state = demo.approvals(chat.id)
            val request = state.pending.single()
            assertEquals("allow", request.actions.first().behavior)
            demo.decideApprovals(chat.id, state.pending, mapOf(request.id to if (allowed) "allow" else "reject"))
            demo.observe(chat.id) {}
            assertTrue(demo.chat(chat.id).messages.last().content.contains(if (allowed) "Done" else "Nothing moved"))
            assertTrue(demo.approvals(chat.id).pending.isEmpty())
        }
        demo.send(chat.id, "tool")
        demo.stop(chat.id)
        assertTrue(demo.chat(chat.id).messages.last().content.contains("stopped"))
        assertTrue(demo.approvals(chat.id).pending.isEmpty())
    }

    @Test fun retryAfterApprovalRequestsAFreshDecision() = runBlocking {
        val demo = client()
        val chat = demo.create("Approval retry")
        demo.send(chat.id, "tool")
        var previous = ""
        for ((index, decision) in listOf("allow", "reject", "allow").withIndex()) {
            val state = demo.approvals(chat.id)
            val request = state.pending.single()
            assertNotEquals(previous, request.id)
            previous = request.id
            demo.decideApprovals(chat.id, state.pending, mapOf(request.id to decision))
            kotlinx.coroutines.withTimeout(5000) { demo.observe(chat.id) {} }
            assertFalse(demo.chat(chat.id).running)
            assertTrue(demo.approvals(chat.id).pending.isEmpty())
            if (index < 2) {
                demo.messageAction(chat.id, 1, "retry")
            }
        }
    }

    @Test fun managementReplayAndResetStayLocal() = runBlocking {
        val demo = client()
        val chat = demo.create("Original")
        demo.manageChat(chat.id, "pin")
        demo.manageChat(chat.id, "rename", "Renamed")
        demo.manageChat(chat.id, "move", "demo-travel")
        val managed = demo.chat(chat.id)
        assertTrue(managed.pinned)
        assertEquals("Renamed", managed.title)
        assertEquals("demo-travel", managed.projectId)
        demo.send(chat.id, "hello")
        demo.observe(chat.id) {}
        val fork = demo.messageAction(chat.id, 1, "fork")
        assertEquals(2, demo.chat(fork).messages.size)
        demo.messageAction(chat.id, 0, "edit", "trip")
        demo.observe(chat.id) {}
        assertEquals("trip", demo.chat(chat.id).messages.first().content)
        demo.messageAction(chat.id, 1, "retry")
        demo.observe(chat.id) {}
        assertEquals(2, demo.chat(chat.id).messages.size)
        demo.manageChat(chat.id, "delete")
        assertFalse(demo.chats().any { it.id == chat.id })
        demo.reset()
        assertEquals(7, demo.chats().size)
    }

    @Test fun attachmentsUseOnlyMetadataAndAreScoped() = runBlocking {
        val demo = client()
        val chat = demo.create("Attachments")
        // A missing file proves that the demo does not open or upload attachment bytes.
        val ids = demo.upload(chat.id, listOf(PendingAttachment(File("/nonexistent/demo-photo.png"), "photo.png", "image/png")))
        try {
            demo.send("demo-welcome", "", attachments = ids)
            fail("Cross-chat attachment accepted")
        } catch (_: IllegalArgumentException) {}
        demo.send(chat.id, "", attachments = ids)
        demo.observe(chat.id) {}
        val saved = demo.chat(chat.id)
        assertEquals("photo.png", saved.messages.first().files.single().filename)
        assertTrue(saved.messages.last().content.contains("not analysed"))
    }

    @Test fun observerDetachRecoversWithoutResending() = runBlocking {
        val demo = client(duration = 80)
        val chat = demo.create("Background")
        demo.send(chat.id, "hello")
        val observer = launch { demo.observe(chat.id) {} }
        delay(10)
        observer.cancel(); observer.join()
        assertTrue(demo.composer().id.isEmpty())
        val independent = demo.create("Independent")
        demo.send(independent.id, "New work")
        demo.observe(independent.id) {}
        assertEquals("New work", demo.chat(independent.id).messages.first().content)
        delay(100)
        val saved = demo.chat(chat.id)
        assertFalse(saved.running)
        assertEquals(2, saved.messages.size)
        assertTrue(demo.approvals(chat.id).pending.isEmpty())
    }

    @Test fun reopeningMarksUnfinishedTurnsAndLoadsChineseSamples() = runBlocking {
        val directory = Files.createTempDirectory("suzent-demo").toFile()
        try {
            val storage = File(directory, "workspace.json")
            val demo = client(storage, "zh-Hans")
            assertTrue(demo.prompts.first().contains("里斯本"))
            val chat = demo.create("测试")
            demo.send(chat.id, "工具审批")
            val reopened = client(storage, "zh-Hans")
            assertFalse(reopened.chat(chat.id).running)
            assertTrue(reopened.chat(chat.id).messages.last().content.contains("中断"))
            reopened.reset()
            assertEquals(7, reopened.chats().size)
        } finally { directory.deleteRecursively() }
    }

    @Test fun demoInboxHasSampleThreadsAndKeepsReadState() = runBlocking {
        for (language in listOf("en", "zh")) {
            val demo = client(language = language)
            assertTrue(demo.supportsMailbox)
            assertTrue(demo.supportsMailboxUnread)
            val page = demo.mailboxPage("all", 0)
            val threads = mailboxThreads(page.items)
            assertTrue(threads.size >= 5)
            assertTrue(threads.any { it.items.size > 1 })
            assertEquals(page.items.count { it.unread }, page.unread)
            assertTrue(page.unread > 0)
            val unread = page.items.first { it.unread }.id
            demo.readMailbox(listOf(unread), false)
            assertFalse(demo.mailboxPage("all", 0).items.first { it.id == unread }.unread)
            demo.unreadMailbox(listOf(unread))
            assertTrue(demo.mailboxPage("all", 0).items.first { it.id == unread }.unread)
        }
    }

    @Test fun listsChatsNewestFirst() = runBlocking {
        val demo = client()
        val older = demo.chats().last { it.updatedAt != null }
        demo.send(older.id, "Hello again", null, emptyList())
        val listed = demo.chats()
        assertEquals(older.id, listed.first().id)
        val times = listed.mapNotNull { it.updatedAt }.map { java.time.OffsetDateTime.parse(it).toInstant() }
        assertEquals(times.sortedDescending(), times)
    }
}
