package com.suzent.mobile

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class RegentPresentationTest {
    @Test fun sharedRegentDeliveryContract() {
        val fixtures = JSONArray(javaClass.getResource("/regent-fixtures.json")!!.readText())
        for (i in 0 until fixtures.length()) {
            val fixture = fixtures.getJSONObject(i)
            val chat = Chat.parse(JSONObject().put("id", "focal-suzent").put("messages", JSONArray().put(JSONObject()
                .put("role", "assistant").put("parts", fixture.getJSONArray("parts")))))
            val parts = regentDisplayParts(chat.messages.single().parts, fixture.getBoolean("live"))
            val texts = fixture.getJSONArray("texts")
            assertEquals(fixture.getString("name"), (0 until texts.length()).map { texts.getString(it) }, parts.filter { it.type == "text" }.map { it.text })
            assertEquals(fixture.getString("name"), fixture.getInt("activities"), parts.count { it.type != "text" })
            assertEquals(fixture.opt("reaction") as? String, regentReaction(chat.messages.single().parts))
        }
    }

    @Test fun reactionsStayWithTheirUserTurnAndResetWithLiveParts() {
        val reaction = MessagePart("tool", toolName = "react_to_message", output = """{"success":true,"metadata":{"regent_reaction":"✅"}}""", toolCallId = "reaction", state = "completed")
        val user = DisplayMessage("user", listOf(MessagePart("text", text = "HEARTBEAT_OK")))
        val rows = regentMessages(listOf(user, DisplayMessage("assistant", listOf(reaction))))
        assertEquals(1, rows.size)
        assertEquals("HEARTBEAT_OK", rows.single().text)
        assertEquals("✅", rows.single().reaction)
        val background = DisplayMessage("system_triggered", listOf(MessagePart("text", text = "Check-in")))
        assertNull(regentMessages(listOf(user, background), listOf(reaction)).first().reaction)
        assertEquals("✅", regentMessages(listOf(user), listOf(reaction)).first().reaction)
        assertNull(regentMessages(listOf(user)).first().reaction)
    }

    @Test fun consecutiveRemindersStackIntoOneRow() {
        fun reminder(text: String, at: String) = DisplayMessage("system_triggered", listOf(MessagePart("text", text = text)), timestamp = at)
        val user = DisplayMessage("user", listOf(MessagePart("text", text = "Hi")))
        val rows = regentMessages(listOf(
            reminder("[Agent message from A (a)]\none", "t1"),
            reminder("**Scheduled Task: B**\n\ntwo", "t2"),
            reminder("[Agent message from C (c)]\nthree", "t3"),
            user,
            reminder("[Agent message from A (a)]\nfour", "t4"),
        ))
        assertEquals(listOf("system_triggered", "user", "system_triggered"), rows.map { it.role })
        assertEquals(listOf("A", "B", "C"), rows.first().triggers.map { it.trigger.source })
        assertEquals("t3", rows.first().timestamp)
        assertEquals("t4", rows.last().timestamp)
    }

    @Test fun remindersCitingDifferentSourcesStayApart() {
        val cited = DisplayMessage("system_triggered", listOf(MessagePart("text", text = "[Agent message from B (b)]\ntwo")),
            citationSources = listOf(CitationSource("1", "web", "Doc")))
        val plain = DisplayMessage("system_triggered", listOf(MessagePart("text", text = "[Agent message from A (a)]\none")))
        assertEquals(2, regentMessages(listOf(plain, cited)).size)
    }

    @Test fun metadataIsOptionalForOlderBackends() {
        val old = Chat.parse(JSONObject("""{"id":"old","title":"Old"}"""))
        assertFalse(old.isRegent)
        assertNull(old.regent)
        val regent = Chat.parse(JSONObject("""{"id":"focal-suzent","platform":"focal","regent":{"waiting":2,"unread":1}}"""))
        assertTrue(regent.isRegent)
        assertEquals(2, regent.regent?.waiting)
    }

    @Test fun streamingArgsAndLinkedChats() {
        assertEquals(listOf("A✓", "B"), extractStreamingRegentMessages("{\"other\": 1, \"messages\": [\"A\\u2713\", \"B\\"))
        assertEquals(listOf("A"), extractStreamingRegentMessages("{\"messages\": [\"A\\u27"))
        assertEquals(emptyList<String>(), extractStreamingRegentMessages("""{"messages": [42]}"""))
        assertEquals(listOf("HTTP"), regentDisplayParts(listOf(MessagePart("text", text = "HTTP")), live = true, suppressQuietPrefix = false).map { it.text })

        val dispatch1 = MessagePart("tool", toolName = "agent_dispatch", output = """{"success":true,"metadata":{"agent_id":"chat-1","agent_title":" Fix CI "}}""", toolCallId = "d1", state = "completed")
        val dispatchDup = MessagePart("tool", toolName = "agent_dispatch", output = """{"success":true,"metadata":{"agent_id":"chat-1","agent_title":"Fix CI"}}""", toolCallId = "d2", state = "completed")
        val remote = MessagePart("tool", toolName = "agent_dispatch", output = """{"success":true,"metadata":{"agent_id":"peer:mac"}}""", toolCallId = "d3", state = "completed")
        val mailbox = MessagePart("tool", toolName = "mailbox", output = """{"success":true,"metadata":{"agent_id":"chat-2","agent_title":"Inbox review"}}""", toolCallId = "d4", state = "completed")
        assertEquals(listOf(LinkedChat("chat-1", "Fix CI"), LinkedChat("chat-2", "Inbox review")), linkedChatsFromParts(listOf(dispatch1, dispatchDup, remote, mailbox)))
    }

    @Test fun regentOverviewAndEnrichedStatusDecodeCleanly() {
        val regent = Chat.parse(JSONObject("""{"id":"focal-suzent","title":"Regent","platform":"focal","regent":{"waiting":2,"running":1,"unread":3,"lastMessage":"CI passed","hasBlockingWait":true}}"""))
        assertEquals(1, regent.regent?.running)
        assertEquals("CI passed", regent.regent?.lastMessage)
        assertEquals(true, regent.regent?.hasBlockingWait)

        val overview = ChatOverview.parse(JSONObject("""{"goal":null,"tasks":[],"context":{"categories":[]},"workQueue":[{"chatId":"c1","title":"Build","projectId":"p1","projectName":"Suzent","state":"waiting","waitingKind":"approval","openTasks":1,"doneTasks":2}],"regentPanel":{"heartbeat":{"enabled":true,"intervalMinutes":30,"running":false},"wakeups":[{"id":5,"name":"Check CI","kind":"check","schedule":"every 30m"}],"mailboxUnread":2,"mailboxPreview":[{"id":9,"title":"PR merged","summary":"All green"}]}}"""))
        assertEquals(true, overview.workQueue?.first()?.blocksChat)
        assertEquals(2, overview.workQueue?.first()?.doneTasks)
        assertEquals(true, overview.regentPanel?.heartbeat?.enabled)
        assertEquals(5, overview.regentPanel?.wakeups?.first()?.id)
        assertEquals(2, overview.regentPanel?.mailboxUnread)
        assertEquals("PR merged", overview.regentPanel?.mailboxPreview?.first()?.title)
    }
}
