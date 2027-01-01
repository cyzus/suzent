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

    @Test fun partialRevisionsNeverChangeTheOriginalDraft() {
        val hold = HoldDictation()
        hold.begin()
        val session = requireNotNull(hold.current)
        session.text = "今"
        assertEquals("你好今", hold.preview("你好"))
        session.text = "今天"
        assertEquals("你好今天", hold.preview("你好"))
        hold.slide(true)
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
        hold.slide(true)
        hold.slide(false)
        hold.release()
        assertTrue(session.stop.isCompleted)
        assertTrue(session.released.isCompleted)
        session.text = "world!"
        assertEquals("Hello world!", hold.preview("Hello"))
        hold.cancel()
        assertEquals("Hello", hold.preview("Hello"))
        assertEquals("Hello ", appendDictation("Hello ", "   "))
    }
}
