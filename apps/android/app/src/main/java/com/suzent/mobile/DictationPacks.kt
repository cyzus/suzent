package com.suzent.mobile

import android.content.Context
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.ui.platform.LocalConfiguration
import java.util.Locale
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

internal data class DictationPack(val code: String, val file: String, val mib: Int) {
    fun label(context: Context, locale: Locale): String {
        val special = when (code) {
            "ar-Levantine" -> R.string.dictate_levant
            "ar-Gulf" -> R.string.dictate_gulf
            "uz-Latin-Russian" -> R.string.dictate_uz_mixed
            "zh-Hans" -> R.string.dictate_simplified
            "zh-Hant" -> R.string.dictate_traditional
            else -> null
        }
        return special?.let(context::getString) ?: languageLocale().getDisplayName(locale)
    }

    fun languageLocale(): Locale = Locale.forLanguageTag(when (code) {
        "sr_latn" -> "sr-Latn"
        "no-Bokmål" -> "nb"
        "no-Nynorsk" -> "nn"
        "ku-Kurmanji" -> "kmr"
        "ku-Sorani" -> "ckb"
        else -> code
    })
}

internal fun preferredDictationCode(locale: Locale, supported: Set<String>): String {
    val code = when (locale.language) {
        "zh" -> if (locale.script == "Hant" || locale.country in listOf("TW", "HK", "MO")) "zh-Hant" else "zh-Hans"
        "nb", "no" -> "no-Bokmål"
        "nn" -> "no-Nynorsk"
        "uz" -> if (locale.script == "Cyrl") "uz-Cyrl" else "uz-Latn"
        "ku", "kmr" -> "ku-Kurmanji"
        "ckb" -> "ku-Sorani"
        "sr" -> if (locale.script == "Latn") "sr_latn" else "sr"
        "iw" -> "he"
        "in" -> "id"
        else -> locale.language
    }
    return if (code in supported) code else "en"
}

internal data class PackProgress(val received: Long, val total: Long, val stage: Int = R.string.dictate_downloading)

internal class DictationModels(context: Context) {
    private val root = File(context.noBackupFilesDir, "TinyASR")
    private val catalog = context.assets.open("TinyASR/models.json").bufferedReader().use { JSONObject(it.readText()) }
    private val modelFiles = catalog.getJSONObject("files")
    private val vad = "silero_vad.onnx"
    val packs = buildMap<String, DictationPack> {
        for (file in modelFiles.keys()) {
            val entry = modelFiles.getJSONObject(file)
            val languages = entry.optJSONArray("languages") ?: continue
            val size = ((entry.getLong("archiveSize") + 524288) / 1048576).toInt()
            for (i in 0 until languages.length()) {
                val code = languages.getString(i)
                put(code, DictationPack(code, file, size))
            }
        }
    }
    fun selected() = packs[AppPreferences.dictationLanguage]
        ?: packs.getValue(preferredDictationCode(Locale.getDefault(), packs.keys))
    fun installedFiles() = packs.values.distinctBy { it.file }.filter(::installed).map { it.file }.toSet()
    fun file(name: String) = File(root, name)
    private fun cached(name: String) = file(name).length() == modelFiles.getJSONObject(name).getLong("size")
    fun installed(pack: DictationPack) = cached(pack.file) && cached(vad)

    fun remove(pack: DictationPack) {
        Files.deleteIfExists(file(pack.file).toPath())
        if (packs.values.distinctBy { it.file }.none { cached(it.file) }) Files.deleteIfExists(file(vad).toPath())
    }

    suspend fun download(pack: DictationPack, report: suspend (PackProgress) -> Unit) {
        root.mkdirs()
        try {
            val pending = listOf(pack.file, vad).filterNot(::cached)
            val total = pending.sumOf { modelFiles.getJSONObject(it).getLong("archiveSize") }
            var received = 0L
            var reported = 0L
            for (name in pending) {
                report(PackProgress(received, total))
                val entry = modelFiles.getJSONObject(name)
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
internal fun DictationPacks(requested: DictationPack? = null, done: (() -> Unit)? = null) {
    val context = LocalContext.current
    val models = remember(context) { DictationModels(context) }
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf<DictationPack?>(null) }
    var progress by remember { mutableStateOf<PackProgress?>(null) }
    var failed by remember { mutableStateOf(false) }
    var installed by remember { mutableStateOf(models.installedFiles()) }
    var query by remember { mutableStateOf("") }
    var deleting by remember { mutableStateOf<DictationPack?>(null) }
    val locale = LocalConfiguration.current.locales[0]
    val selected = models.selected()
    val labels = remember(models, locale) { models.packs.values.associateWith { it.label(context, locale) } }
    val list = rememberLazyListState()
    val matches = remember(query, selected, installed, labels) {
        labels.keys.filter { pack ->
            val language = pack.languageLocale()
            listOf(pack.code, labels.getValue(pack), language.getDisplayName(Locale.ENGLISH),
                language.getDisplayName(language)).any { it.contains(query.trim(), ignoreCase = true) }
        }.sortedWith(compareBy<DictationPack> {
            when {
                it == selected -> 0
                it.file in installed -> 1
                it.code in listOf("zh-Hans", "zh-Hant", "yue") && locale.language == "zh" -> 2
                it.code == "en" -> 3
                else -> 4
            }
        }.thenBy { labels[it] })
    }
    fun update(pack: DictationPack, remove: Boolean) {
        busy = pack
        failed = false
        scope.launch {
            try {
                installed = withContext(Dispatchers.IO) {
                    if (remove) models.remove(pack) else models.download(pack) { update ->
                        withContext(Dispatchers.Main) { progress = update }
                    }
                    models.installedFiles()
                }
                if (!remove) AppPreferences.dictationLanguage = pack.code
            } catch (error: Exception) {
                currentCoroutineContext().ensureActive()
                failed = true
            } finally {
                progress = null
                busy = null
            }
        }
    }
    @Composable fun languageRow(pack: DictationPack) {
        val cached = pack.file in installed
        Row(Modifier.fillMaxWidth().heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(labels.getValue(pack), Modifier.weight(1f))
            when {
                busy == pack -> Text(stringResource(progress?.stage ?: R.string.dictate_downloading))
                cached && done != null -> TextButton(onClick = done) { Text(stringResource(R.string.dictate_ready)) }
                cached -> {
                    TextButton(enabled = busy == null, onClick = { deleting = pack }) {
                        Text(stringResource(R.string.dictate_delete), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    TextButton(enabled = busy == null && pack != selected, onClick = {
                        AppPreferences.dictationLanguage = pack.code
                        failed = false
                    }) { Text(stringResource(if (pack == selected) R.string.dictate_active else R.string.dictate_use)) }
                }
                else -> {
                    Text(stringResource(R.string.dictate_size, pack.mib), style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    TextButton(enabled = busy == null, onClick = { update(pack, false) }) {
                        Text(stringResource(R.string.dictate_download))
                    }
                }
            }
        }
    }
    Column(Modifier.padding(horizontal = if (requested == null) 16.dp else 0.dp)) {
        if (requested != null) languageRow(requested) else {
            OutlinedTextField(value = query, onValueChange = { query = it }, singleLine = true,
                enabled = busy == null, modifier = Modifier.fillMaxWidth(),
                label = { Text(stringResource(R.string.dictate_search)) })
            LaunchedEffect(query, selected) { list.scrollToItem(0) }
            if (matches.isEmpty()) Text(stringResource(R.string.dictate_no_matches), Modifier.padding(vertical = 12.dp))
            LazyColumn(Modifier.fillMaxWidth().heightIn(max = 340.dp), state = list) {
                items(matches, key = { it.code }) { pack ->
                    languageRow(pack)
                    HorizontalDivider(color = suzentHairline)
                }
            }
        }
        progress?.let { current ->
            LinearProgressIndicator(progress = { current.received.toFloat() / current.total }, modifier = Modifier.fillMaxWidth())
            Text(stringResource(R.string.dictate_progress, (100 * current.received / current.total).toInt(),
                current.received / 1048576.0, current.total / 1048576.0), style = MaterialTheme.typography.labelSmall)
        }
        if (installed.isEmpty()) Text(stringResource(R.string.dictate_vad), style = MaterialTheme.typography.bodySmall)
        if (failed) Text(stringResource(R.string.dictate_pack_error), color = MaterialTheme.colorScheme.error)
    }
    deleting?.let { pack ->
        val names = labels.filterKeys { it.file == pack.file }.values.joinToString(", ")
        AlertDialog(onDismissRequest = { deleting = null },
            text = { Text(stringResource(R.string.dictate_remove_pack, names)) },
            confirmButton = { TextButton(onClick = { deleting = null; update(pack, true) }) { Text(stringResource(R.string.dictate_delete)) } },
            dismissButton = { TextButton(onClick = { deleting = null }) { Text(stringResource(R.string.dictate_cancel)) } })
    }
}
