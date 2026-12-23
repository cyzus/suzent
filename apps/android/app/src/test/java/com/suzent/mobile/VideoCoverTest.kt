package com.suzent.mobile

import java.io.IOException
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.Buffer
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class VideoCoverTest {
    @Test fun playbackTimeShowsHoursOnlyWhenNeeded() {
        assertEquals("0:00", formatPlaybackTime(-5))
        assertEquals("0:09", formatPlaybackTime(9_999))
        assertEquals("12:05", formatPlaybackTime(725_000))
        assertEquals("1:02:03", formatPlaybackTime(3_723_000))
    }

    @Test fun coverIsSoughtNearTheStartFirst() {
        assertEquals(listOf(0L), coverTimes(0))
        assertEquals(listOf(500L, 1250L, 2500L), coverTimes(5_000))
        assertEquals(listOf(1000L, 15_000L, 30_000L), coverTimes(60_000))
    }

    @Test fun nearlyBlackIgnoresAFewBrightPixels() {
        val black = IntArray(256) { 0xFF000000.toInt() }
        assertTrue(isNearlyBlack(black))
        assertTrue(isNearlyBlack(black.copyOf().also { it[0] = 0xFFFFFFFF.toInt() }))
        assertFalse(isNearlyBlack(IntArray(256) { 0xFF404040.toInt() }))
    }

    @Test fun readsAcrossBlocksAndFetchesEachOnce() {
        val file = ByteArray(RangeReader.BLOCK * 2 + 10) { (it % 251).toByte() }
        val asked = mutableListOf<Long>()
        val reader = RangeReader(file.size.toLong()) { offset, length ->
            asked += offset
            file.copyOfRange(offset.toInt(), offset.toInt() + length)
        }
        val read = ByteArray(file.size)
        var at = 0
        while (at < file.size) at += reader.readAt(at.toLong(), read, at, minOf(100_000, file.size - at))
        assertArrayEquals(file, read)
        assertEquals(listOf(0L, RangeReader.BLOCK.toLong(), RangeReader.BLOCK * 2L), asked)
        assertEquals(-1, reader.readAt(file.size.toLong(), read, 0, 1))
    }

    @Test fun stopsAtItsBudgetAndOnShortRanges() {
        val capped = RangeReader(RangeReader.BLOCK * 4L, budget = RangeReader.BLOCK.toLong()) { _, length -> ByteArray(length) }
        val buffer = ByteArray(1)
        assertEquals(1, capped.readAt(0, buffer, 0, 1))
        assertThrows(IOException::class.java) { capped.readAt(RangeReader.BLOCK.toLong(), buffer, 0, 1) }
        val changed = RangeReader(100) { _, _ -> ByteArray(3) }
        assertThrows(IOException::class.java) { changed.readAt(0, buffer, 0, 1) }
    }

    @Test fun artifactRangeAsksForPartAndRefusesTheWholeFile() = runBlocking {
        MockWebServer().use { server ->
            server.enqueue(MockResponse().setResponseCode(206).setBody(Buffer().write(byteArrayOf(1, 2, 3))))
            server.enqueue(MockResponse().setBody("everything"))
            val client = BackendClient(Backend.parse(server.url("/").toString(), true), "token")
            val id = "a".repeat(32)
            assertArrayEquals(byteArrayOf(1, 2, 3), client.artifactRange(id, 10, 3))
            assertEquals("bytes=10-12", server.takeRequest().getHeader("Range"))
            assertThrows(BackendClient.HttpFailure::class.java) { runBlocking { client.artifactRange(id, 0, 3) } }
            Unit
        }
    }
}
