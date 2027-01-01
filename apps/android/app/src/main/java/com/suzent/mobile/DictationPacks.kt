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

    suspend fun download(pack: DictationPack) {
        root.mkdirs()
        try {
            for (name in listOf(pack.file, vad)) {
                if (cached(name)) continue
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
                            while (true) {
                                currentCoroutineContext().ensureActive()
                                val count = input.read(buffer)
                                if (count < 0) break
                                output.write(buffer, 0, count)
                            }
                        }
                    }
                    check(hash.digest().joinToString("") { "%02x".format(it) } == entry.getString("sha256"))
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
    var failed by remember { mutableStateOf(false) }
    var installed by remember { mutableStateOf(DictationPack.entries.filter(models::installed)) }
    Column(Modifier.padding(horizontal = if (requested == null) 16.dp else 0.dp)) {
        for (pack in requested?.let { listOf(it) } ?: DictationPack.entries) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(pack.label), Modifier.weight(1f))
                val cached = pack in installed
                if (busy == pack) {
                    CircularProgressIndicator(Modifier.size(24.dp))
                } else if (cached && start != null) {
                    TextButton(onClick = start) { Text(stringResource(R.string.dictate_restart)) }
                } else {
                    TextButton(enabled = busy == null, onClick = {
                        busy = pack
                        failed = false
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) {
                                    if (cached) models.remove(pack) else models.download(pack)
                                }
                                installed = DictationPack.entries.filter(models::installed)
                            } catch (error: Exception) {
                                currentCoroutineContext().ensureActive()
                                failed = true
                            } finally {
                                busy = null
                            }
                        }
                    }) { Text(stringResource(if (cached) R.string.dictate_delete else R.string.dictate_download)) }
                }
            }
        }
        Text(stringResource(R.string.dictate_vad), style = MaterialTheme.typography.bodySmall)
        if (failed) Text(stringResource(R.string.dictate_pack_error), color = MaterialTheme.colorScheme.error)
    }
}
