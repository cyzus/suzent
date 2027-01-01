package com.suzent.mobile

import android.content.Context
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.*
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.DigestInputStream
import java.security.MessageDigest
import java.util.zip.GZIPInputStream

internal enum class DictationPack(val file: String, val label: Int) {
    Chinese("zh.tzf", R.string.dictate_chinese),
    Western("en-es-it-pt.tzf", R.string.dictate_western)
}

internal data class PackProgress(val received: Long, val total: Long, val stage: Int = R.string.dictate_downloading)

internal class DictationModels(context: Context) {
    private val root = File(context.noBackupFilesDir, "TinyASR")
    private val catalog = context.assets.open("TinyASR/models.json").bufferedReader().use { JSONObject(it.readText()) }
    private val entries = catalog.getJSONObject("files")
    private val vad = "silero_vad.onnx"
    fun file(name: String) = File(root, name)
    private fun cached(name: String) = file(name).length() == entries.getJSONObject(name).getLong("size")
    fun installed(pack: DictationPack) = cached(pack.file) && cached(vad)

    fun remove(pack: DictationPack) {
        Files.deleteIfExists(file(pack.file).toPath())
        if (DictationPack.entries.none { cached(it.file) }) Files.deleteIfExists(file(vad).toPath())
    }

    suspend fun download(pack: DictationPack, report: suspend (PackProgress) -> Unit) {
        root.mkdirs()
        try {
            val pending = listOf(pack.file, vad).filterNot(::cached)
            val total = pending.sumOf { entries.getJSONObject(it).getLong("archiveSize") }
            var received = 0L
            var reported = 0L
            for (name in pending) {
                report(PackProgress(received, total))
                val entry = entries.getJSONObject(name)
                val archive = File.createTempFile("download", ".gz", root)
                val target = File.createTempFile("model", ".part", root)
                val connection = URL(catalog.getString("base") + name + ".gz").openConnection() as HttpURLConnection
                try {
                    connection.connectTimeout = 15000
                    connection.readTimeout = 60000
                    check(connection.responseCode == 200)
                    val hash = MessageDigest.getInstance("SHA-256")
                    DigestInputStream(connection.inputStream, hash).use { input ->
                        archive.outputStream().use { output ->
                            val buffer = ByteArray(65536)
                            val end = received + entry.getLong("archiveSize")
                            while (true) {
                                currentCoroutineContext().ensureActive()
                                val count = input.read(buffer)
                                if (count < 0) break
                                received += count
                                check(received <= end)
                                output.write(buffer, 0, count)
                                if (received - reported >= 65536) {
                                    report(PackProgress(received, total))
                                    reported = received
                                }
                            }
                            check(received == end)
                        }
                    }
                    report(PackProgress(received, total, R.string.dictate_verifying))
                    check(hash.digest().joinToString("") { "%02x".format(it) } == entry.getString("sha256"))
                    report(PackProgress(received, total, R.string.dictate_unpacking))
                    GZIPInputStream(archive.inputStream().buffered()).use { input ->
                        target.outputStream().use { input.copyTo(it, 65536) }
                    }
                    check(target.length() == entry.getLong("size"))
                    currentCoroutineContext().ensureActive()
                    Files.move(target.toPath(), file(name).toPath(), StandardCopyOption.ATOMIC_MOVE)
                } finally {
                    connection.disconnect()
                    archive.delete()
                    target.delete()
                }
            }
        } catch (error: Exception) {
            remove(pack)
            throw error
        }
    }
}

@Composable
internal fun DictationPacks(requested: DictationPack? = null, start: (() -> Unit)? = null) {
    val context = LocalContext.current
    val models = remember(context) { DictationModels(context) }
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf<DictationPack?>(null) }
    var progress by remember { mutableStateOf<PackProgress?>(null) }
    var failed by remember { mutableStateOf(false) }
    var installed by remember { mutableStateOf(DictationPack.entries.filter(models::installed)) }
    Column(Modifier.padding(horizontal = if (requested == null) 16.dp else 0.dp)) {
        for (pack in requested?.let { listOf(it) } ?: DictationPack.entries) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(pack.label), Modifier.weight(1f))
                val cached = pack in installed
                if (busy == pack) {
                    val current = progress
                    if (current == null) CircularProgressIndicator(Modifier.size(24.dp))
                    else Text(stringResource(current.stage), style = MaterialTheme.typography.labelMedium)
                } else if (cached && start != null) {
                    TextButton(onClick = start) { Text(stringResource(R.string.dictate_restart)) }
                } else {
                    TextButton(enabled = busy == null, onClick = {
                        busy = pack
                        failed = false
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) {
                                    if (cached) models.remove(pack) else models.download(pack) { update ->
                                        withContext(Dispatchers.Main) { progress = update }
                                    }
                                }
                                installed = DictationPack.entries.filter(models::installed)
                            } catch (error: Exception) {
                                currentCoroutineContext().ensureActive()
                                failed = true
                            } finally {
                                progress = null
                                busy = null
                            }
                        }
                    }) { Text(stringResource(if (cached) R.string.dictate_delete else R.string.dictate_download)) }
                }
            }
            if (busy == pack) progress?.let { current ->
                val fraction = current.received.toFloat() / current.total
                LinearProgressIndicator(progress = { fraction }, modifier = Modifier.fillMaxWidth())
                Text(
                    stringResource(R.string.dictate_progress, (100 * current.received / current.total).toInt(),
                        current.received / 1048576.0, current.total / 1048576.0),
                    style = MaterialTheme.typography.labelSmall
                )
            }
        }
        Text(stringResource(R.string.dictate_vad), style = MaterialTheme.typography.bodySmall)
        if (failed) Text(stringResource(R.string.dictate_pack_error), color = MaterialTheme.colorScheme.error)
    }
}
