package com.suzent.mobile

import java.io.File
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RailSheetTest {
    private val first = listOf(MessagePart("tool", toolName = "read_file", toolCallId = "t1", state = "running"))
    private val more = first + MessagePart("tool", toolName = "run_command", toolCallId = "t2", state = "running")

    @Test fun anOpenSheetFollowsItsRailOnly() {
        val sheet = RailSheetState()
        sheet.refresh("a", more, live = true, current = true)
        assertNull(sheet.target)
        sheet.open(RailSheetTarget("a", first, live = true, current = true))
        sheet.refresh("b", more, live = true, current = true)
        assertEquals(first, sheet.target?.parts)
        sheet.refresh("a", more, live = false, current = true)
        assertEquals(more, sheet.target?.parts)
        assertFalse(sheet.target!!.live)
        sheet.close()
        assertNull(sheet.target)
    }

    @Test fun shortenedHistoryEntriesAreMarked() {
        val chat = Chat.parse(org.json.JSONObject("""{"id":"c","title":"t","messages":[{"role":"assistant","parts":[
            {"type":"tool","toolName":"run_command","toolCallId":"a","output":"x","truncated":true},
            {"type":"tool","toolName":"run_command","toolCallId":"b","output":"y"}]}]}"""))
        assertEquals(listOf(true, false), chat.messages.single().parts.map { it.truncated })
    }

    @Test fun theDemoServesTheWholeListingBehindItsShortenedStep() = runBlocking {
        for (language in listOf("en", "zh")) {
            val demo = DemoClient(requireNotNull(javaClass.classLoader?.getResource("demo.json")).readText(), null as File?, language, 10)
            val parts = demo.chat("demo-tools").messages.last().parts
            assertTrue(parts.count { it.type == "tool" } >= 7)
            val shortened = parts.single { it.truncated }
            val detail = demo.toolDetail("demo-tools", shortened.toolCallId)
            assertEquals(61, org.json.JSONObject(detail.output).getJSONArray("files").length())
        }
    }

    @Test fun approvalChoicesKeepTheAgentsWording() {
        val request = ApprovalRequest.parse(org.json.JSONObject("""{"id":"r","kind":"acp","tool_name":"Plan","args":"{}",
            "actions":[{"id":"default","behavior":"allow","label":"Yes, ask me each edit"},{"id":"__suzent_cancel__","behavior":"deny"}]}"""))
        assertEquals(listOf("Yes, ask me each edit", ""), request.actions.map { it.label })
    }
}
