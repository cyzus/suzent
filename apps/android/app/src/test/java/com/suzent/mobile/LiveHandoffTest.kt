package com.suzent.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LiveHandoffTest {
    private val reply = listOf(MessagePart("text", text = "Done."))
    private val before = listOf(ChatMessage("user", "Hi"))
    private val after = before + ChatMessage("assistant", "Done.")

    @Test fun aFinishedTurnStaysUntilItsTranscriptIsLaidOut() {
        val handoff = LiveHandoff()
        assertEquals(reply, handoff.parts(reply, before, before, 0))
        // The stream cleared and the new transcript arrived, but its rows are still being prepared.
        assertEquals(reply, handoff.parts(emptyList(), after, before, 0))
        assertTrue(handoff.holding)
        // Prepared: the saved reply takes over and folds its work.
        assertEquals(emptyList<MessagePart>(), handoff.parts(emptyList(), after, after, 0))
        assertFalse(handoff.holding)
        assertEquals(0, handoff.foldIndex)
    }

    @Test fun anUnchangedTranscriptHandsOverAtOnceWithoutFolding() {
        val handoff = LiveHandoff()
        handoff.parts(reply, before, before, 0)
        assertEquals(emptyList<MessagePart>(), handoff.parts(emptyList(), before, before, 0))
        assertFalse(handoff.holding)
        assertEquals(-1, handoff.foldIndex)
    }

    @Test fun givingUpDropsTheHeldTurn() {
        val handoff = LiveHandoff()
        handoff.parts(reply, before, before, 0)
        handoff.parts(emptyList(), after, before, 0)
        handoff.giveUp()
        assertEquals(emptyList<MessagePart>(), handoff.parts(emptyList(), after, before, 1))
        assertFalse(handoff.holding)
    }
}
