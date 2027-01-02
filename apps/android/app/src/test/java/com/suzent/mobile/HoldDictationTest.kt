package com.suzent.mobile

import org.junit.Assert.*
import org.junit.Test

class HoldDictationTest {
    @Test fun selectsSupportedLocaleAndScriptVariants() {
        val supported = setOf("en", "fr", "zh-Hant", "sr_latn", "no-Bokmål", "uz-Cyrl")
        for ((tag, code) in mapOf("fr-CA" to "fr", "zh-TW" to "zh-Hant", "sr-Latn" to "sr_latn",
            "nb-NO" to "no-Bokmål", "uz-Cyrl" to "uz-Cyrl", "xx" to "en")) {
            assertEquals(code, preferredDictationCode(java.util.Locale.forLanguageTag(tag), supported))
        }
    }

    @Test fun editStaysSelectedThroughJitterAndFinalization() {
        val hold = HoldDictation()
        hold.begin(field = true)
        hold.slide(20f)
        assertEquals(DictationAction.SEND, hold.action)
        hold.slide(47f)
        hold.slide(40f)
        hold.release()
        hold.slide(0f)
        assertEquals(DictationAction.EDIT, hold.action)
        hold.cancel()
        hold.begin()
        assertEquals(DictationAction.SEND, hold.action)
    }

    @Test fun partialRevisionsNeverChangeTheOriginalDraft() {
        val hold = HoldDictation()
        hold.begin()
        val session = requireNotNull(hold.current)
        session.text = "今"
        assertEquals("你好今", hold.preview("你好"))
        session.text = "今天"
        assertEquals("你好今天", hold.preview("你好"))
        hold.slide(-52f)
        hold.release()
        assertFalse(hold.active)
        assertTrue(session.stop.isCompleted)
        assertFalse(session.released.isCompleted)
        assertEquals("你好", hold.preview("你好"))
    }

    @Test fun slidingBackAndReleasingWaitsForTheFinalTranscript() {
        val hold = HoldDictation()
        hold.begin()
        val session = requireNotNull(hold.current)
        session.text = "world"
        hold.slide(-52f)
        hold.slide(0f)
        hold.release()
        assertTrue(session.stop.isCompleted)
        assertEquals(DictationAction.SEND, hold.action)
        assertTrue(session.released.isCompleted)
        session.text = "world!"
        assertEquals("Hello world!", hold.preview("Hello"))
        hold.cancel()
        assertEquals("Hello", hold.preview("Hello"))
        assertEquals("Hello ", appendDictation("Hello ", "   "))
    }
}
