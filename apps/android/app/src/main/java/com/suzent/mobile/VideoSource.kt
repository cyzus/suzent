package com.suzent.mobile

import android.media.MediaDataSource
import android.media.MediaMetadataRetriever
import android.net.Uri
import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.BaseDataSource
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DataSpec
import java.io.File
import java.io.IOException
import java.io.InterruptedIOException
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit

/** A video this phone can show: its downloaded copy at [local] when there is one, otherwise parts read from the desktop. */
internal class VideoSource(private val local: File, private val coverFolder: File, private val fetch: suspend (offset: Long, length: Int) -> FilePart) {
    val downloaded: File? get() = local.takeIf { it.isFile }

    /** Gives up past 8 MB: a cover that needs more than that isn't worth the traffic. */
    suspend fun cover(): MediaCover? = coverSlots.withPermit {
        coverFolder.mkdirs()
        videoCover(coverFolder) { retriever -> openCover(retriever) }
    }

    private fun openCover(retriever: MediaMetadataRetriever) {
        val file = downloaded
        if (file != null) retriever.setDataSource(file.path)
        else retriever.setDataSource(RangeMediaDataSource(reader(block = 256 * 1024, budget = 8L shl 20)))
    }

    fun reader(block: Int = 512 * 1024, budget: Long = Long.MAX_VALUE) = RangeReader(block, budget) { offset, length ->
        // Decoders ask from a thread of their own and need the bytes before they can go on.
        try { runBlocking { fetch(offset, length) } }
        catch (_: InterruptedException) { throw InterruptedIOException() }
    }

    private companion object { val coverSlots = Semaphore(2) }
}

/** Reads a file on the desktop a block at a time, keeping the last few blocks. Fails past [budget] bytes. */
internal class RangeReader(private val block: Int, private val budget: Long = Long.MAX_VALUE,
    private val fetch: (offset: Long, length: Int) -> FilePart) {
    private val blocks = object : LinkedHashMap<Long, ByteArray>(8, .75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Long, ByteArray>?): Boolean = this.size > 8
    }
    private var fetched = 0L
    private var total = -1L

    /** The file's length, learned with its first block. */
    @get:Synchronized val size: Long get() {
        if (total < 0) load(0)
        return total
    }

    @Synchronized fun readAt(position: Long, buffer: ByteArray, offset: Int, length: Int): Int {
        if (position < 0 || position >= size) return -1
        if (length == 0) return 0
        val index = position / block
        val bytes = blocks[index] ?: load(index)
        val from = (position - index * block).toInt()
        val count = minOf(length, bytes.size - from)
        bytes.copyInto(buffer, offset, from, from + count)
        return count
    }

    private fun load(index: Long): ByteArray {
        val start = index * block
        if (fetched >= budget) throw IOException("Read past the budget")
        val part = fetch(start, block)
        fetched += part.bytes.size
        if (total >= 0 && part.total != total) throw IOException("The file changed")
        if (part.bytes.size.toLong() != minOf(block.toLong(), part.total - start)) throw IOException("Unexpected range length")
        total = part.total
        blocks[index] = part.bytes
        return part.bytes
    }
}

private class RangeMediaDataSource(private val reader: RangeReader) : MediaDataSource() {
    override fun readAt(position: Long, buffer: ByteArray, offset: Int, size: Int): Int = reader.readAt(position, buffer, offset, size)
    override fun getSize(): Long = reader.size
    override fun close() = Unit
}

/**
 * Feeds the player from a [RangeReader]. Bounded requests keep a long video from piling up in memory
 * when it comes through the relay, which has no way to slow the desktop down.
 */
@OptIn(UnstableApi::class)
internal class RangePlayerSource(private val reader: RangeReader) : BaseDataSource(true) {
    private var spec: DataSpec? = null
    private var position = 0L
    private var remaining = 0L

    override fun open(dataSpec: DataSpec): Long {
        transferInitializing(dataSpec)
        val size = reader.size
        if (dataSpec.position > size) throw androidx.media3.datasource.DataSourceException(
            androidx.media3.common.PlaybackException.ERROR_CODE_IO_READ_POSITION_OUT_OF_RANGE)
        position = dataSpec.position
        remaining = size - position
        if (dataSpec.length != C.LENGTH_UNSET.toLong()) remaining = minOf(remaining, dataSpec.length)
        spec = dataSpec
        transferStarted(dataSpec)
        return remaining
    }

    override fun read(buffer: ByteArray, offset: Int, length: Int): Int {
        if (length == 0) return 0
        if (remaining == 0L) return C.RESULT_END_OF_INPUT
        val count = reader.readAt(position, buffer, offset, minOf(length.toLong(), remaining).toInt())
        if (count < 0) return C.RESULT_END_OF_INPUT
        position += count
        remaining -= count
        bytesTransferred(count)
        return count
    }

    override fun getUri(): Uri? = spec?.uri

    override fun close() {
        if (spec != null) { spec = null; transferEnded() }
    }

    class Factory(private val reader: RangeReader) : DataSource.Factory {
        override fun createDataSource(): DataSource = RangePlayerSource(reader)
    }
}
