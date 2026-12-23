package com.suzent.mobile

import android.graphics.Bitmap
import android.media.MediaDataSource
import android.media.MediaMetadataRetriever
import android.os.Build
import java.io.File
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** The picture that stands for an image or video, and how long the video runs. */
internal data class MediaCover(val image: Bitmap, val durationMs: Long? = null)

private const val COVER_SIDE = 720
private const val COVER_PREFIX = ".video-cover-"

/** A video's cover, kept in [folder] after the first read. [open] points the retriever at the video. */
internal suspend fun videoCover(folder: File, open: (MediaMetadataRetriever) -> Unit): MediaCover? = withContext(Dispatchers.IO) {
    cachedVideoCover(folder)?.let { return@withContext it }
    val retriever = MediaMetadataRetriever()
    try {
        open(retriever)
        val duration = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L
        val frame = representativeFrame(coverTimes(duration)) { time, exact -> retriever.frame(time, exact) } ?: return@withContext null
        runCatching {
            // Renamed into place, so a cover cut short is never read back.
            val partial = File(folder, "$COVER_PREFIX$duration.part")
            partial.outputStream().use { frame.compress(Bitmap.CompressFormat.JPEG, 82, it) }
            partial.renameTo(File(folder, "$COVER_PREFIX$duration.jpg"))
        }
        MediaCover(frame, duration.takeIf { it > 0 })
    } catch (_: Exception) { null }
    finally { runCatching { retriever.release() } }
}

private fun cachedVideoCover(folder: File): MediaCover? {
    val file = folder.listFiles { _, name -> name.startsWith(COVER_PREFIX) && name.endsWith(".jpg") }?.firstOrNull() ?: return null
    val image = decodeImage(file, COVER_SIDE) ?: return null
    return MediaCover(image, file.name.removePrefix(COVER_PREFIX).removeSuffix(".jpg").toLongOrNull()?.takeIf { it > 0 })
}

/** Where to look for a cover, in order: near the start, then further in for a video that opens on black. */
internal fun coverTimes(durationMs: Long): List<Long> =
    if (durationMs <= 0) listOf(0L) else listOf(minOf(1000L, durationMs / 10), durationMs / 4, durationMs / 2)

/** The first frame that isn't nearly black, or the first one at all when every one is. */
private fun representativeFrame(times: List<Long>, read: (Long, Boolean) -> Bitmap?): Bitmap? {
    var fallback: Bitmap? = null
    times.forEachIndexed { index, time ->
        // The nearest keyframe is quickest, but a short video may have only its first.
        val frame = read(time, index > 0) ?: return@forEachIndexed
        val sample = Bitmap.createScaledBitmap(frame, 16, 16, true)
        val pixels = IntArray(256)
        sample.getPixels(pixels, 0, 16, 0, 0, 16, 16)
        if (!isNearlyBlack(pixels)) return frame
        if (fallback == null) fallback = frame
    }
    return fallback
}

internal fun isNearlyBlack(pixels: IntArray): Boolean =
    pixels.sumOf { ((it shr 16 and 255) * 299L + (it shr 8 and 255) * 587L + (it and 255) * 114L) / 1000 } < pixels.size * 18L

private fun MediaMetadataRetriever.frame(timeMs: Long, exact: Boolean): Bitmap? {
    val option = if (exact) MediaMetadataRetriever.OPTION_CLOSEST else MediaMetadataRetriever.OPTION_CLOSEST_SYNC
    if (Build.VERSION.SDK_INT >= 27) return getScaledFrameAtTime(timeMs * 1000, option, COVER_SIDE, COVER_SIDE)
    val full = getFrameAtTime(timeMs * 1000, option) ?: return null
    val factor = COVER_SIDE.toFloat() / maxOf(full.width, full.height)
    return if (factor >= 1f) full
    else Bitmap.createScaledBitmap(full, (full.width * factor).toInt().coerceAtLeast(1), (full.height * factor).toInt().coerceAtLeast(1), true)
}

/**
 * Reads a file on the desktop a block at a time, so a cover costs the start of a video rather than all of it.
 * Gives up past [budget] bytes: a file that needs more is better downloaded when it is opened.
 */
internal class RangeReader(val size: Long, private val budget: Long = 8L shl 20, private val fetch: (offset: Long, length: Int) -> ByteArray) {
    private val blocks = object : LinkedHashMap<Long, ByteArray>(8, .75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Long, ByteArray>?): Boolean = this.size > 8
    }
    private var fetched = 0L

    @Synchronized fun readAt(position: Long, buffer: ByteArray, offset: Int, length: Int): Int {
        if (position < 0 || position >= size) return -1
        if (length == 0) return 0
        val index = position / BLOCK
        val block = blocks[index] ?: load(index)
        val from = (position - index * BLOCK).toInt()
        val count = minOf(length, block.size - from)
        block.copyInto(buffer, offset, from, from + count)
        return count
    }

    private fun load(index: Long): ByteArray {
        val start = index * BLOCK
        val length = minOf(BLOCK.toLong(), size - start).toInt()
        fetched += length
        if (fetched > budget) throw IOException("Cover needs too much of the file")
        val block = fetch(start, length)
        if (block.size != length) throw IOException("Unexpected range length")
        blocks[index] = block
        return block
    }

    companion object { const val BLOCK = 256 * 1024 }
}

internal class RangeDataSource(private val reader: RangeReader) : MediaDataSource() {
    override fun readAt(position: Long, buffer: ByteArray, offset: Int, size: Int): Int = reader.readAt(position, buffer, offset, size)
    override fun getSize(): Long = reader.size
    override fun close() = Unit
}
