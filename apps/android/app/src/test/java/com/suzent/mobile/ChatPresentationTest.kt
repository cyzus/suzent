package com.suzent.mobile

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ChatPresentationTest {
    @Test fun liveTurnHidesItsSavedDraft() {
        val draft = Chat.parse(JSONObject("""{"id":"c","messages":[
            {"role":"user","content":"why argon?"},
            {"role":"assistant","content":"","_streaming_draft":true,"_streaming_run_id":"r1","parts":[
                {"type":"reasoning","text":"Checking"},
                {"type":"tool","toolName":"grep","toolCallId":"t1","state":"running"},
                {"type":"citation-sources","citationSources":[{"id":"t1_src_1","type":"web","title":"A","url":"https://a.example"}]}]}]}""")).messages
        assertTrue(draft.last().streamingDraft)
        assertEquals(listOf("user"), presentMessages(draft, setOf("t1"), hideDrafts = true).map { it.role })
        assertEquals(listOf("user", "assistant"), presentMessages(draft).map { it.role })
    }

    @Test fun railSummaryMatchesDesktopCategoriesAndDeduplicatesFiles() {
        val parts = listOf(
            MessagePart("tool", toolName = "Read", args = """{"file_path":"./src/main.py"}"""),
            MessagePart("tool", toolName = "read_file", args = """{"path":"src/main.py"}"""),
            MessagePart("tool", toolName = "Edit", args = """{"path":"src/main.py"}"""),
            MessagePart("tool", toolName = "Bash"),
            MessagePart("tool", toolName = "mcp__server__web_search"),
            MessagePart("tool", toolName = "read_file", state = "running"),
            MessagePart("tool", toolName = "write_file", state = "error"))
        assertEquals(listOf("read" to 1, "changed" to 1, "commands" to 1, "searches" to 1, "running" to 1, "failed" to 1), activitySummary(parts, true))
        assertEquals("other" to 1, activitySummary(parts, false)[4])
        val named = listOf(
            MessagePart("tool", toolName = "webpage_fetch"), MessagePart("tool", toolName = "agent_dispatch", args = """{"agent_id":"new"}"""),
            MessagePart("tool", toolName = "agent_dispatch", args = """{"agent_id":"a1"}"""), MessagePart("tool", toolName = "update_task"),
            MessagePart("tool", toolName = "memory_update"), MessagePart("tool", toolName = "skill_execute"), MessagePart("tool", toolName = "speak"))
        assertEquals(listOf("web" to 1, "delegated" to 1, "agents" to 1, "tasks" to 1, "memory" to 1, "skills" to 1, "other" to 1), activitySummary(named, false))
        assertEquals(listOf("failed" to 1, "tools" to 2), activitySummary(listOf(MessagePart("tool", toolName = "speak"),
            MessagePart("tool", toolName = "render_ui"), MessagePart("tool", toolName = "speak", state = "error")), false))
        assertEquals("read_file", canonicalActivityTool("ReadFile"))
        assertEquals("read file: main.py", activityToolLabel(parts.first()))
        assertTrue(activityToolIsFilePath(parts.first()))
        val winEdit = MessagePart("tool", toolName = "edit_file", args = """{"file_path":"D:\\workspace\\suzent\\EnvironmentSummary.tsx"}""")
        assertEquals("edit file: EnvironmentSummary.tsx", activityToolLabel(winEdit))
        assertTrue(activityToolIsFilePath(winEdit))
        val shellCmd = MessagePart("tool", toolName = "run_command", args = """{"command":"npm test"}""")
        assertEquals("run command: npm test", activityToolLabel(shellCmd))
        assertFalse(activityToolIsFilePath(shellCmd))
        assertEquals("read file", activityToolLabel(MessagePart("tool", toolName = "Read", args = "{")))
        val reasoning = listOf(MessagePart("reasoning", text = "One"), MessagePart("text", text = " "), MessagePart("reasoning", text = "Two"))
        assertEquals(1, activityChunks(reasoning).size)
        assertEquals(1, activityStepCount(activityChunks(reasoning).first()))
    }

    @Test fun activityAndFinalAnswerShareOneMessageWithFinalMetadata() {
        val chat = Chat.parse(JSONObject("""{"id":"test","messages":[
            {"role":"user","content":"Question"},
            {"role":"assistant","parts":[{"type":"reasoning","text":"Thinking"}]},
            {"role":"assistant","parts":[{"type":"text","text":"Checking"},{"type":"tool","toolName":"read_file","toolCallId":"one","output":"ok"}]},
            {"role":"assistant","content":"Answer","model":"provider/model","timestamp":"2026-09-30T12:01:00Z"},
            {"role":"system_triggered","content":"Scheduled task"},
            {"role":"assistant","content":"Next answer"}
        ]}"""))
        val rows = presentMessages(chat.messages)
        assertEquals(listOf("user", "assistant", "assistant"), rows.map { it.role })
        assertEquals(listOf("Scheduled task"), rows[2].triggers.map { it.trigger.source })
        val answer = rows[1]
        assertEquals(listOf("reasoning", "text", "tool", "text"), answer.parts.map { it.type })
        assertEquals("Checking\n\nAnswer", answer.text)
        assertEquals(listOf(1, 1, 1, 1), activityChunks(answer.parts).map { it.size })
        assertEquals("provider/model", answer.model)
        assertEquals("2026-09-30T12:01:00Z", answer.timestamp)
        assertEquals(3, answer.messageIndex)
    }

    @Test fun messageFooterKeepsPerMessageMetadataAndOriginalIndex() {
        val chat = Chat.parse(JSONObject("""{"id":"test","messages":[
            {"role":"user","content":"Question","timestamp":"2026-09-30T12:00:00Z"},
            {"role":"assistant","content":"Answer","model":"provider/old-model","timestamp":"2026-09-30T12:01:00Z"}
        ]}"""))
        val rows = presentMessages(chat.messages)
        assertEquals("2026-09-30T12:00:00Z", rows[0].timestamp)
        assertEquals("provider/old-model", rows[1].model)
        assertEquals("2026-09-30T12:01:00Z", rows[1].timestamp)
        assertEquals(1, rows[1].messageIndex)
    }

    @Test fun nativePresentationContract() {
        val cases = JSONArray(requireNotNull(javaClass.classLoader?.getResourceAsStream("presentation-fixtures.json"))
            .bufferedReader().use { it.readText() })
        for (index in 0 until cases.length()) {
            val case = cases.getJSONObject(index)
            val chat = Chat.parse(JSONObject().put("id", "fixture").put("messages", case.getJSONArray("messages")))
            val rows = presentMessages(chat.messages)
            val texts = case.getJSONArray("texts")
            val activities = case.getJSONArray("activities")
            assertEquals(case.getString("name"), texts.length(), rows.size)
            rows.forEachIndexed { row, message ->
                assertEquals(case.getString("name"), texts.getString(row), message.text)
                assertEquals(case.getString("name"), activities.getInt(row), message.parts.count { it.type != "text" })
            }
        }
    }

    @Test fun sharedActivityReplayContract() {
        val cases = JSONArray(requireNotNull(javaClass.classLoader?.getResourceAsStream("activity-fixtures.json")).bufferedReader().use { it.readText() })
        for (index in 0 until cases.length()) {
            val fixture = cases.getJSONObject(index)
            val buffer = LiveActivityBuffer()
            val events = fixture.getJSONArray("events")
            for (i in 0 until events.length()) buffer.consume(events.getJSONObject(i))
            val parts = requireNotNull(buffer.drain())
            fun strings(key: String) = fixture.getJSONArray(key).let { a -> (0 until a.length()).map { a.getString(it) } }
            assertEquals(fixture.getString("name"), strings("types"), parts.map { it.type })
            assertEquals(strings("args"), parts.map { it.args })
            assertEquals(strings("outputs"), parts.map { it.output })
            assertEquals(strings("texts"), parts.map { it.text })
            assertEquals(strings("states"), parts.map { it.state })
            val chunks = fixture.getJSONArray("chunks")
            assertEquals((0 until chunks.length()).map { chunks.getInt(it) }, activityChunks(parts).map { it.size })
            assertEquals(null, buffer.drain())
        }
    }

    @Test fun batchesDeltasAndFlushesFinalChunk() {
        val buffer = LiveActivityBuffer()
        repeat(100) { buffer.consume(JSONObject().put("type", "TEXT_MESSAGE_CONTENT").put("delta", "a")) }
        assertEquals("a".repeat(100), buffer.drain()?.single()?.text)
        assertEquals(null, buffer.drain())
        buffer.consume(JSONObject().put("type", "TEXT_MESSAGE_CONTENT").put("delta", "尾"))
        assertEquals("a".repeat(100) + "尾", buffer.drain()?.single()?.text)
        buffer.consume(JSONObject().put("type", "STREAM_RESET"))
        assertEquals(emptyList<MessagePart>(), buffer.drain())
    }

    @Test fun splitsARegentHandOffIntoTheWordsAndRegentsNote() {
        val header = "[Agent message from Regent (focal-suzent)]\n"
        assertEquals(RegentRequest("Ship it", quoted = true, note = "Open a PR first"),
            parseRegentRequest(header + "[The user's own words to Regent]\nShip it\n\n[Regent's note]\nOpen a PR first"))
        assertEquals(RegentRequest("Ship it", quoted = true, note = null), parseRegentRequest(header + "[The user's own words to Regent]\nShip it"))
        assertEquals(RegentRequest("Check CI", quoted = false, note = null), parseRegentRequest(header + "Check CI"))
        assertEquals(null, parseRegentRequest("[Agent message from Helper (chat-1)] hi"))
        val row = presentMessages(listOf(ChatMessage("system_triggered", header + "[The user's own words to Regent]\nShip it\n\n[Regent's note]\nOpen a PR first"))).single()
        assertEquals(listOf("user", "Ship it", "Open a PR first"), listOf(row.role, row.text, row.regentNote))
        assertEquals(true, row.forwarded)
    }

    @Test fun hidesALiveTriggerTheTranscriptAlreadyStores() {
        val buffer = LiveActivityBuffer()
        fun incoming(content: String, persisted: Boolean) = buffer.consume(JSONObject().put("type", "CUSTOM").put("name", "incoming_message")
            .put("value", JSONObject().put("content", content).put("persisted", persisted)))
        incoming("[Agent message from Regent (focal-suzent)] Fix it", persisted = true)
        incoming("[Agent message from Regent (focal-suzent)] Also this", persisted = false)
        val parts = buffer.drain()!!
        assertEquals(listOf(true, false), parts.map { it.persisted })
        val stored = listOf(ChatMessage("user", "earlier"), ChatMessage("system_triggered", "[Agent message from Regent (focal-suzent)] Fix it"))
        assertEquals(listOf("[Agent message from Regent (focal-suzent)] Also this"), withoutStoredTriggers(parts, stored).map { it.text })
        assertEquals(parts, withoutStoredTriggers(parts, listOf(ChatMessage("user", "earlier"))))
        val earlierTurn = listOf(ChatMessage("system_triggered", "[Agent message from Regent (focal-suzent)] Fix it"), ChatMessage("assistant", "done"))
        assertEquals(parts, withoutStoredTriggers(parts, earlierTurn))
    }

    @Test fun rendersCitationMarkersAsLinksAndKeepsMetadata() {
        val source = CitationSource("t0_src_1", "webpage", "Example", "https://example.com/a", "A source")
        assertEquals("Fact [Example](<https://example.com/a>).", markdownWithCitationLinks("Fact [[cite:t0_src_1]].", listOf(source)))
        assertEquals("Fact [↗  example.com](<suzent-citation://sources/t0_src_1#badge-0>).", markdownWithCitationLinks("Fact [[cite:t0_src_1]].", listOf(source), badges = true))
        val repeated = markdownWithCitationLinks("[[cite:t0_src_1]] and \ue200cite\ue202t0_src_1\ue201", listOf(source), badges = true)
        org.junit.Assert.assertTrue(repeated.contains("#badge-0"))
        org.junit.Assert.assertTrue(repeated.contains("#badge-1"))
        assertEquals("Fact [Example](<https://example.com/a>).", markdownWithCitationLinks("Fact \ue200cite\ue202t0_src_1\ue201.", listOf(source)))
        val chat = Chat.parse(JSONObject("""{"id":"chat","messages":[{"role":"assistant","parts":[{"type":"text","text":"Fact"},{"type":"citation-sources","citationSources":[{"id":"t0_src_1","type":"webpage","title":"Example","url":"https://example.com/a","snippet":"A source"}]}]}]}"""))
        assertEquals(listOf(source), presentMessages(chat.messages).single().citationSources)
    }

    @Test fun resolvesCitationSourcesStoredInAnotherMessage() {
        val chat = Chat.parse(JSONObject("""{"id":"chat","messages":[{"role":"assistant","parts":[{"type":"text","text":"Weather \ue200cite\ue202t0_src_1\ue201"}]},{"role":"assistant","parts":[{"type":"citation-sources","citationSources":[{"id":"t0_src_1","type":"webpage","title":"Forecast","url":"https://example.com/weather"}]}]}]}"""))
        val row = presentMessages(chat.messages).single()

        assertEquals("Weather [Forecast](<https://example.com/weather>)", markdownWithCitationLinks(row.text, row.citationSources))
    }

    @Test fun attachmentPreviewsSurvivePresentationAndRejectInvalidIds() {
        val id = "a".repeat(32)
        val chat = Chat.parse(JSONObject("""{"id":"test","messages":[
            {"role":"user","files":[
                {"filename":"photo.png","mime_type":"image/png","media":{"id":"$id","kind":"image","name":"photo.png"}},
                {"filename":"bad.png","media":{"id":"../bad","kind":"image","name":"bad.png"}}
            ]}
        ]}"""))
        val files = presentMessages(chat.messages).single().files
        assertEquals(MediaItem(id, "image", "photo.png"), files[0].media)
        assertEquals(null, files[1].media)
    }

    @Test fun attachmentsAreParsedOntoUserRows() {
        val chat = Chat.parse(JSONObject("""{"id":"test","messages":[
            {"role":"user","content":"","files":[{"filename":"photo.jpg","mime_type":"image/jpeg","path":"/workspace/uploads/photo.jpg"}]}
        ]}"""))
        val row = presentMessages(chat.messages).single()
        assertEquals(listOf(FileAttachment("photo.jpg", "image/jpeg")), row.files)
        assertEquals("", row.text)
    }
    @Test fun backgroundActivityBatchesKeepEveryDeltaAndReset() {
        val buffer = LiveActivityBuffer()
        val executor = java.util.concurrent.Executors.newSingleThreadExecutor()
        try {
            val producer = executor.submit {
                repeat(2_000) {
                    buffer.consume(JSONObject().put("type", "TEXT_MESSAGE_CONTENT").put("delta", "块😀"))
                }
            }
            var latest = ""
            while (!producer.isDone) {
                buffer.drain()?.let { parts ->
                    val text = parts.firstOrNull()?.text.orEmpty()
                    org.junit.Assert.assertTrue(text.startsWith(latest))
                    latest = text
                }
                Thread.yield()
            }
            producer.get(5, java.util.concurrent.TimeUnit.SECONDS)
            buffer.drain()?.let { latest = it.firstOrNull()?.text.orEmpty() }
            assertEquals("块😀".repeat(2_000), latest)
            buffer.consume(JSONObject().put("type", "STREAM_RESET"))
            buffer.consume(JSONObject().put("type", "TEXT_MESSAGE_CONTENT").put("delta", "尾"))
            assertEquals("尾", buffer.drain()?.single()?.text)
        } finally { executor.shutdownNow() }
    }

    @Test fun liveActivityBufferHandlesRecoveryCitationsAndOutcomes() {
        val buffer = LiveActivityBuffer()
        buffer.consume(JSONObject("""{"type":"TOOL_CALL_START","toolCallId":"t1","toolCallName":"read_file"}"""))
        buffer.consume(JSONObject("""{"type":"TOOL_CALL_RESULT","toolCallId":"t1","content":"ok"}"""))
        buffer.consume(JSONObject("""{"type":"TEXT_MESSAGE_START","messageId":"m1"}"""))
        buffer.consume(JSONObject("""{"type":"TEXT_MESSAGE_CONTENT","messageId":"m1","delta":"broken half"}"""))
        buffer.consume(JSONObject("""{"type":"CUSTOM","name":"model_recovery","value":{"attempt":1,"maxAttempts":2,"reason":"timeout"}}"""))
        buffer.consume(JSONObject("""{"type":"TEXT_MESSAGE_START","messageId":"m2"}"""))
        buffer.consume(JSONObject("""{"type":"TEXT_MESSAGE_CONTENT","messageId":"m2","delta":"clean reply"}"""))
        buffer.consume(JSONObject("""{"type":"CUSTOM","name":"tool_call_outcome","value":{"toolCallId":"t1","outcome":"failed"}}"""))
        buffer.consume(JSONObject("""{"type":"CUSTOM","name":"citation_sources","value":{"sources":[{"id":"t0_src_1","type":"webpage","title":"Docs","url":"https://example.com"}]}}"""))
        val parts = requireNotNull(buffer.drain())
        assertEquals(listOf("clean reply"), parts.filter { it.type == "text" }.map { it.text })
        assertEquals("failed", parts.first { it.type == "tool" }.outcome)
        assertEquals(listOf("t0_src_1"), buffer.citationSources().map { it.id })
    }


    @Test fun listPreviewFlattensMarkdownToOneLine() {
        assertEquals("Book the hotel. See Belém", chatListPreview("## Your plan\n\n- Book the **hotel**\n- See [Belém](https://x.y)"))
        assertEquals("Done. Moved 14 receipts.", chatListPreview("**Done**\nMoved 14 receipts."))
        assertEquals("只有标题", chatListPreview("## 只有标题"))
        assertEquals("Two need you.", chatListPreview("| Project | Change |\n| --- | :---: |\n| Site | New |\n\nTwo need you."))
        assertEquals("Project, Change. Site, New", chatListPreview("| Project | Change |\n| --- | --- |\n| Site | New |"))
        assertEquals("已完成。移动了文件", chatListPreview("已完成\n移动了文件"))
        assertEquals("Run ls first", chatListPreview("Run `ls` first"))
        assertEquals(null, chatListPreview("  \n "))
    }

    @Test fun liveTurnCarriesOnThePausedReplyAboveIt() {
        fun rows(messages: String) = presentMessages(Chat.parse(JSONObject("""{"id":"test","messages":$messages}""")).messages)
        val paused = """{"role":"assistant","timestamp":"2026-12-23T02:00:00Z","parts":[{"type":"tool","toolName":"bash","toolCallId":"one","output":"ok"}]}"""
        val live = listOf(MessagePart("tool", toolName = "bash", toolCallId = "two", state = "running"))
        val saved = rows("""[{"role":"user","content":"Go on"},$paused]""")
        assertTrue(isWorkOnly(saved.last()))
        assertEquals("2026-12-23T02:00:00Z", continuedReply(saved, live)?.timestamp)
        assertNull(continuedReply(saved, emptyList()))
        // A new prompt, a trigger or a finished answer starts a turn of its own.
        assertNull(continuedReply(rows("""[$paused,{"role":"user","content":"Next"}]"""), live))
        assertNull(continuedReply(saved, listOf(MessagePart("incoming-message", text = "Hi")) + live))
        val answered = rows("""[{"role":"user","content":"Go on"},{"role":"assistant","content":"Done"}]""")
        assertFalse(isWorkOnly(answered.last()))
        assertNull(continuedReply(answered, live))
    }
}
