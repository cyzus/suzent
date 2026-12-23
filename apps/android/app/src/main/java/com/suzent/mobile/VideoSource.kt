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
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit

/** A video this phone can show: its downloaded copy at [local] when there is one, otherwise parts read from the desktop. */
internal class VideoSource(private val local: File, private val coverFolder: File, private val fetch: suspend (offset: Long, length: Int) -> FilePart) {
    val downloaded: File? get() = local.takeIf { it.isFile }

    /** Gives up past 8 MB: a cover that needs more than that isn't worth the traffic. */
    suspend fun cover(): MediaCover? = coverSlots.withPermit {
        coverFolder.mkdirs()
        val file = downloaded
        if (file != null) videoCover(coverFolder) { it.setDataSource(file.path) }
        else reader(ahead = 0, budget = 8L shl 20).use { reader -> videoCover(coverFolder) { it.setDataSource(RangeMediaDataSource(reader)) } }
    }

    private fun reader(ahead: Int, budget: Long = Long.MAX_VALUE) = RangeReader(FileParts.of(local), ahead, budget, fetch)

    /** Two blocks ahead hide a slow round trip; more would take bandwidth from the block the player is waiting for. */
    fun playerReader() = reader(ahead = 2)

    private companion object { val coverSlots = Semaphore(2) }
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
