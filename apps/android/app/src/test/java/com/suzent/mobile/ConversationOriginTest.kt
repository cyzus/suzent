package com.suzent.mobile

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ConversationOriginTest {
    private fun chat(json: String) = Chat.parse(JSONObject(json))

    @Test fun aRelayedPromptNamesItsSenderAndKeepsItsContext() {
        val parsed = chat("""{"id":"c","title":"t","messages":[{"role":"user","content":"Fix it",
            "metadata":{"source":"acp","sender":"Zed","channel":"ACP","context":"Open file: a.kt"}}]}""")
        val shown = presentMessages(parsed.messages).single()
        assertEquals("Zed", shown.sentBy)
        assertEquals("ACP", shown.sentVia)
        assertEquals("Open file: a.kt", shown.context)
    }

    @Test fun regentsRelayReadsAsThePersonsRequest() {
        val parsed = chat("""{"id":"c","title":"t","messages":[{"role":"system_triggered",
            "content":"[Agent message from Regent (focal-suzent)]\n<!-- suzent-agent-inbox:1 -->\nShip the release"}]}""")
        val shown = presentMessages(parsed.messages).single()
        assertEquals("user", shown.role)
        assertEquals("Ship the release", shown.text)
        assertEquals(REGENT_NAME, shown.sentBy)
    }

    @Test fun otherAgentsStayTriggers() {
        assertNull(regentRequestText("[Agent message from Builder (chat-2)]\nDone"))
    }

    @Test fun anAcpChatNamesItsAgentAndBranchSource() {
        val parsed = chat("""{"id":"c","title":"t","runtime":"acp","acpAgentName":"Codex","forkedFromChatId":"src","forkedFromChatTitle":"Plan","messages":[]}""")
        assertEquals("Codex", parsed.acpAgent)
        assertEquals("src", parsed.forkedFromId)
        assertEquals("Plan", parsed.forkedFromTitle)
        assertNull(chat("""{"id":"c","title":"t","runtime":"native","acpAgentName":"Codex","messages":[]}""").acpAgent)
    }
}
