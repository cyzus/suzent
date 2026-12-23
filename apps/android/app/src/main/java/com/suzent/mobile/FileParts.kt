package com.suzent.mobile

import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.io.IOException
import java.io.InterruptedIOException
import java.io.RandomAccessFile
import java.util.BitSet
import java.util.concurrent.ConcurrentHashMap
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.cancel
import kotlinx.coroutines.runBlocking

/**
 * The blocks of a desktop file this phone has read so far, kept beside [local] so they are read only once.
 * With the last block in place they become [local] itself.
 */
internal class FileParts(private val local: File, val block: Int = BLOCK) {
    private val data = File(local.path + ".parts")
    private val map = File(local.path + ".parts-map")
    private var total = -1L
    private var held = BitSet()

    init {
        runCatching {
            if (data.isFile && map.isFile) DataInputStream(map.inputStream().buffered()).use { saved ->
                if (saved.readInt() == block) { total = saved.readLong(); held = BitSet.valueOf(saved.readBytes()) }
            }
        }
    }

    /** The file's length, or -1 before any of it has been read. */
    val size: Long @Synchronized get() = if (local.isFile) local.length() else total

    @Synchronized fun has(index: Long): Boolean = local.isFile || held.get(index.toInt())

    @Synchronized fun read(index: Long): ByteArray? {
        if (!has(index)) return null
        return try {
            RandomAccessFile(if (local.isFile) local else data, "r").use { file ->
                val start = index * block
                ByteArray(minOf(block.toLong(), size - start).toInt()).also { file.seek(start); file.readFully(it) }
            }
        } catch (_: IOException) {
            // The system may clear the cache at any time.
            forget()
            null
        }
    }

    @Synchronized fun store(index: Long, part: FilePart) {
        if (local.isFile) return
        if (total >= 0 && part.total != total) { forget(); throw IOException("The file changed") }
        if (part.bytes.size.toLong() != minOf(block.toLong(), part.total - index * block)) throw IOException("Unexpected range length")
        data.parentFile?.mkdirs()
        if (!data.isFile) held.clear()
        total = part.total
        RandomAccessFile(data, "rw").use { it.seek(index * block); it.write(part.bytes) }
        held.set(index.toInt())
        if (held.cardinality() * block.toLong() >= total) {
            if (data.renameTo(local)) { map.delete(); return }
        }
        DataOutputStream(map.outputStream().buffered()).use { it.writeInt(block); it.writeLong(total); it.write(held.toByteArray()) }
    }

    private fun forget() {
        total = -1
        held.clear()
        data.delete()
        map.delete()
    }

    companion object {
        /** The relay carries at most this much in one message. */
        const val BLOCK = 256 * 1024
        private val open = ConcurrentHashMap<String, FileParts>()

        /** One instance for each file, so a cover and a player reading the same video share its blocks. */
        fun of(local: File): FileParts = open.getOrPut(local.path) { FileParts(local) }
    }
}

/**
 * Reads a file on the desktop through [parts], fetching what isn't there yet and up to [ahead] blocks past it.
 * Fails past [budget] fetched bytes.
 */
internal class RangeReader(private val parts: FileParts, private val ahead: Int = 0, private val budget: Long = Long.MAX_VALUE,
    private val fetch: suspend (offset: Long, length: Int) -> FilePart) : AutoCloseable {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val fetching = HashMap<Long, Deferred<ByteArray>>()
    private val recent = object : LinkedHashMap<Long, ByteArray>(8, .75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Long, ByteArray>?): Boolean = this.size > 4
    }
    private var fetched = 0L

    /** The file's length, learned with its first block. */
    val size: Long get() {
        if (parts.size < 0) load(0)
        return parts.size
    }

    @Synchronized fun readAt(position: Long, buffer: ByteArray, offset: Int, length: Int): Int {
        val total = size
        if (position < 0 || position >= total) return -1
        if (length == 0) return 0
        val index = position / parts.block
        val bytes = recent[index] ?: load(index).also { recent[index] = it }
        val from = (position - index * parts.block).toInt()
        val count = minOf(length, bytes.size - from)
        bytes.copyInto(buffer, offset, from, from + count)
        return count
    }

    /** Decoders ask from a thread of their own and need the bytes before they can go on. */
    private fun load(index: Long): ByteArray {
        val bytes = parts.read(index) ?: request(index).let { wanted ->
            // Asked for before the wait, so a slow round trip is shared by several blocks.
            readAhead(index)
            try { runBlocking { wanted.await() } } catch (_: InterruptedException) { throw InterruptedIOException() }
            catch (_: CancellationException) { throw InterruptedIOException() }
        }
        readAhead(index)
        return bytes
    }

    private fun readAhead(index: Long) {
        val total = parts.size
        if (total < 0) return
        for (next in index + 1..minOf(index + ahead, (total - 1) / parts.block)) if (!parts.has(next)) request(next)
    }

    private fun request(index: Long): Deferred<ByteArray> = synchronized(fetching) {
        fetching.getOrPut(index) {
            scope.async {
                try {
                    synchronized(fetching) {
                        if (fetched >= budget) throw IOException("Read past the budget")
                        fetched += parts.block
                    }
                    fetch(index * parts.block, parts.block).also { parts.store(index, it) }.bytes
                } finally {
                    synchronized(fetching) { fetching.remove(index) }
                }
            }
        }
    }

    override fun close() = scope.cancel()
}
