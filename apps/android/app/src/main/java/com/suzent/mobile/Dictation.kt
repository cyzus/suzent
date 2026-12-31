package com.suzent.mobile

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Build
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.util.Base64
import android.webkit.WebView
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import org.json.JSONTokener
import java.util.Locale
import kotlin.coroutines.resume

@Composable
fun DictationButton(onInsert: (String) -> Unit) {
    var allowed by remember { mutableStateOf<Boolean?>(null) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed = it }
    IconButton(onClick = { permission.launch(Manifest.permission.RECORD_AUDIO) }) {
        Icon(painterResource(R.drawable.ic_dictate), stringResource(R.string.dictate))
    }
    if (allowed == null) return
    val close = { allowed = null }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { close() }
    val context = LocalContext.current
    val session = remember { Dictation() }
    if (allowed == true) {
        LaunchedEffect(session) { session.run(context) }
    }
    AlertDialog(
        onDismissRequest = close,
        title = { Text(stringResource(R.string.dictate)) },
        text = {
            Column {
                session.browser?.let { view ->
                    AndroidView(factory = { view }, modifier = Modifier.size(1.dp))
                }
                Text(stringResource(if (allowed == true) session.status else R.string.voice_permission))
                val scroll = rememberScrollState()
                Text(session.text, Modifier.heightIn(max = 240.dp).verticalScroll(scroll))
                LaunchedEffect(scroll.maxValue) { scroll.scrollTo(scroll.maxValue) }
            }
        },
        dismissButton = { TextButton(onClick = close) { Text(stringResource(R.string.dictate_cancel)) } },
        confirmButton = {
            if (session.listening) {
                TextButton(onClick = { session.stop.complete(Unit) }) { Text(stringResource(R.string.dictate_stop)) }
            } else if (session.done && session.text.isNotBlank()) {
                TextButton(onClick = { onInsert(session.text.trim()); close() }) { Text(stringResource(R.string.dictate_insert)) }
            }
        }
    )
}

private class Dictation {
    var browser by mutableStateOf<WebView?>(null)
    var text by mutableStateOf("")
    var status by mutableIntStateOf(R.string.dictate_start)
    var listening by mutableStateOf(false)
    var done by mutableStateOf(false)
    val stop = CompletableDeferred<Unit>()

    suspend fun run(context: Context) {
        try {
            val recognized = try {
                system(context)
            } catch (e: Exception) {
                currentCoroutineContext().ensureActive()
                false
            }
            if (!recognized && !stop.isCompleted && text.isBlank()) {
                listening = false
                offline(context)
            }
            status = if (text.isBlank()) R.string.dictate_empty else R.string.dictate_review
        } catch (e: Exception) {
            currentCoroutineContext().ensureActive()
            status = R.string.dictate_error
        } finally {
            listening = false
            done = true
        }
    }

    private suspend fun system(context: Context): Boolean {
        if (Build.VERSION.SDK_INT < 31 || !SpeechRecognizer.isOnDeviceRecognitionAvailable(context)) return false
        val recognizer = SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
        val result = CompletableDeferred<Boolean>()
        val ready = CompletableDeferred<Unit>()
        try {
            recognizer.setRecognitionListener(object : RecognitionListener {
                fun update(data: Bundle?) {
                    val value = data?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()
                    if (!value.isNullOrBlank() && !result.isCompleted) text = value
                }
                override fun onReadyForSpeech(params: Bundle?) { ready.complete(Unit) }
                override fun onResults(results: Bundle?) { update(results); result.complete(text.isNotBlank()) }
                override fun onPartialResults(partialResults: Bundle?) { update(partialResults) }
                override fun onError(error: Int) { result.complete(false) }
                override fun onBeginningOfSpeech() { ready.complete(Unit) }
                override fun onEndOfSpeech() { stop.complete(Unit) }
                override fun onRmsChanged(rmsdB: Float) {}
                override fun onBufferReceived(buffer: ByteArray?) {}
                override fun onEvent(eventType: Int, params: Bundle?) {}
            })
            recognizer.startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
            })
            withTimeout(8000) { while (!ready.isCompleted && !result.isCompleted) delay(50) }
            status = R.string.dictate_listen
            listening = true
            withTimeoutOrNull(180000) { while (!stop.isCompleted && !result.isCompleted) delay(50) }
            if (!result.isCompleted) {
                stop.complete(Unit)
                listening = false
                status = R.string.dictate_finish
                recognizer.stopListening()
            }
            return withTimeout(5000) { result.await() }
        } finally {
            result.cancel()
            recognizer.destroy()
        }
    }

    @SuppressLint("SetJavaScriptEnabled", "MissingPermission")
    private suspend fun offline(context: Context) {
        status = R.string.dictate_load
        val locale = Locale.getDefault()
        val lang = when (locale.language) {
            "zh" -> if (locale.script == "Hant" || locale.country in listOf("TW", "HK", "MO")) "zh-Hant" else "zh-Hans"
            "es", "it", "pt" -> locale.language
            else -> "en"
        }
        val view = WebView(context)
        browser = view
        try {
            view.settings.apply {
                allowFileAccess = false
                allowContentAccess = false
                blockNetworkLoads = true
                javaScriptEnabled = true
            }
            val engine = context.assets.open("TinyASR/engine.js").bufferedReader().use { it.readText() }
            view.eval("$engine\nstartMobile('$lang')")
            withTimeout(60000) {
                val model = if (lang.startsWith("zh")) "zh.tzf" else "en-es-it-pt.tzf"
                for (name in listOf("tinyasr.wasm", "silero_vad.onnx", model, "ready")) {
                    while (view.eval("state") == "loading") delay(25)
                    check(view.eval("state") == name)
                    if (name == "ready") break
                    context.assets.open("TinyASR/$name").use { input ->
                        // AssetInputStream reports the remaining uncompressed asset length.
                        view.eval("beginAsset(${input.available()})")
                        val buffer = ByteArray(256 * 1024)
                        while (true) {
                            val chunk = withContext(Dispatchers.IO) {
                                val count = input.read(buffer)
                                if (count <= 0) null else Base64.encodeToString(buffer, 0, count, Base64.NO_WRAP)
                            } ?: break
                            view.eval("writeAsset('$chunk')")
                        }
                        view.eval("finishAsset()")
                    }
                }
            }
            val mono = AudioFormat.CHANNEL_IN_MONO
            val format = AudioFormat.ENCODING_PCM_16BIT
            val min = AudioRecord.getMinBufferSize(16000, mono, format)
            check(min > 0)
            // A slow decode must not block microphone reads. The three-minute
            // recording limit bounds the queue to at most 5.76 MB of PCM.
            coroutineScope {
                val chunks = Channel<ByteArray>(Channel.UNLIMITED)
                launch(Dispatchers.IO) {
                    val recorder = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000, mono, format, maxOf(64000, min))
                    try {
                        recorder.startRecording()
                        check(recorder.recordingState == AudioRecord.RECORDSTATE_RECORDING)
                        withContext(Dispatchers.Main) {
                            status = R.string.dictate_local
                            listening = true
                        }
                        val pcm = ByteArray(3200)
                        var count = 0
                        while (isActive && !stop.isCompleted && count < 180 * 32000) {
                            val n = recorder.read(pcm, 0, pcm.size)
                            check(n > 0)
                            count += n
                            chunks.send(pcm.copyOf(n))
                        }
                    } finally {
                        recorder.release()
                        chunks.close()
                    }
                    withContext(Dispatchers.Main) {
                        listening = false
                        status = R.string.dictate_finish
                    }
                }
                for (pcm in chunks) {
                    ensureActive()
                    val audio = Base64.encodeToString(pcm, Base64.NO_WRAP)
                    text = view.eval("push('$audio')")
                }
            }
            text = view.eval("finish()")
        } finally {
            browser = null
            view.destroy()
        }
    }

    private suspend fun WebView.eval(script: String): String = withTimeout(15000) {
        val raw = suspendCancellableCoroutine<String> { c ->
            evaluateJavascript(script) { c.resume(it ?: "null") }
        }
        JSONTokener(raw).nextValue() as? String ?: error("TinyASR unavailable")
    }
}
