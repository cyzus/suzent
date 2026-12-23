package com.suzent.mobile

import java.io.File
import java.io.IOException
import java.util.Collections
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.Buffer
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class VideoCoverTest {
    @get:Rule val folder = TemporaryFolder()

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

    @Test fun eachBlockIsFetchedOnceEvenAcrossViewings() {
        val file = ByteArray(BLOCK * 5 + 10) { (it % 251).toByte() }
        val asked = Collections.synchronizedList(mutableListOf<Long>())
        val local = File(folder.root, "video.mp4")
        val fetch: suspend (Long, Int) -> FilePart = { offset, length ->
            asked += offset
            FilePart(file.copyOfRange(offset.toInt(), minOf(file.size, offset.toInt() + length)), file.size.toLong())
        }
        fun RangeReader.all(until: Int) = ByteArray(until).also { read ->
            var at = 0
            while (at < until) at += readAt(at.toLong(), read, at, minOf(700, until - at))
        }
        RangeReader(FileParts(local, BLOCK), fetch = fetch).use { reader ->
            assertEquals(file.size.toLong(), reader.size)
            assertArrayEquals(file.copyOf(BLOCK * 2), reader.all(BLOCK * 2))
        }
        assertEquals(listOf(0L, BLOCK.toLong()), asked)
        assertFalse(local.exists())
        RangeReader(FileParts(local, BLOCK), ahead = 2, fetch = fetch).use { reader ->
            assertArrayEquals(file, reader.all(file.size))
            assertEquals(-1, reader.readAt(file.size.toLong(), ByteArray(1), 0, 1))
        }
        assertEquals(List(6) { it * BLOCK.toLong() }, asked.sorted())
        assertArrayEquals(file, local.readBytes())
        assertEquals(listOf("video.mp4"), folder.root.list()!!.toList())
    }

    @Test fun stopsAtItsBudgetAndWhenTheFileChanges() {
        val buffer = ByteArray(1)
        fun parts(name: String) = FileParts(File(folder.root, name), BLOCK)
        val capped = RangeReader(parts("capped"), budget = BLOCK.toLong()) { _, length -> FilePart(ByteArray(length), BLOCK * 4L) }
        assertEquals(1, capped.readAt(0, buffer, 0, 1))
        assertThrows(IOException::class.java) { capped.readAt(BLOCK.toLong(), buffer, 0, 1) }
        val short = RangeReader(parts("short")) { _, _ -> FilePart(ByteArray(3), 100) }
        assertThrows(IOException::class.java) { short.readAt(0, buffer, 0, 1) }
        var total = BLOCK * 4L
        val changed = RangeReader(parts("changed")) { _, length -> FilePart(ByteArray(length), total) }
        changed.readAt(0, buffer, 0, 1)
        total += 1
        assertThrows(IOException::class.java) { changed.readAt(BLOCK.toLong(), buffer, 0, 1) }
    }

    @Test fun rangesAskForPartAndRefuseTheWholeFile() = runBlocking {
        MockWebServer().use { server ->
            val part = { MockResponse().setResponseCode(206).setHeader("Content-Range", "bytes 10-12/500").setBody(Buffer().write(byteArrayOf(1, 2, 3))) }
            server.enqueue(part())
            server.enqueue(part())
            server.enqueue(MockResponse().setBody("everything"))
            val client = BackendClient(Backend.parse(server.url("/").toString(), true), "token")
            val id = "a".repeat(32)
            val listed = client.artifactRange(id, 10, 3)
            assertArrayEquals(byteArrayOf(1, 2, 3), listed.bytes)
            assertEquals(500L, listed.total)
            assertEquals("bytes=10-12", server.takeRequest().getHeader("Range"))
            assertEquals(500L, client.mediaRange("chat", id, 10, 3).total)
            assertTrue(server.takeRequest().path!!.contains("chat/media/$id"))
            assertThrows(BackendClient.HttpFailure::class.java) { runBlocking { client.artifactRange(id, 0, 3) } }
            Unit
        }
    }

    private companion object { const val BLOCK = 1024 }
}
