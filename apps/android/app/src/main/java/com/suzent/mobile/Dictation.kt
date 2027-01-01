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
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import android.content.pm.PackageManager
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChange
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import java.io.FileInputStream
import java.nio.ByteBuffer
import java.nio.channels.FileChannel
import java.util.Locale

internal fun appendDictation(draft: String, transcript: String): String {
    val text = transcript.trim()
    if (text.isEmpty()) return draft
    val space = draft.lastOrNull()?.isLetterOrDigit() == true && text.first().isLetterOrDigit() && text.first().code < 128
    return draft + (if (space) " " else "") + text
}

internal class HoldDictation {
    var current by mutableStateOf<Dictation?>(null)
        private set
    var armed by mutableStateOf(false)
        private set
    var notice by mutableIntStateOf(0)
    var missing by mutableStateOf<DictationPack?>(null)
    val active get() = current != null

    fun preview(draft: String) = appendDictation(draft, current?.text.orEmpty())

    fun begin() {
        if (active) return
        notice = 0
        current = Dictation()
    }

    fun slide(cancel: Boolean) { armed = active && cancel }

    fun release() {
        if (armed) cancel() else current?.let {
            it.stop.complete(Unit)
            it.finishing = true
            it.released.complete(Unit)
        }
    }

    fun cancel() {
        current?.stop?.complete(Unit)
        current = null
        armed = false
    }
}

@Composable
internal fun DictationHint(hold: HoldDictation) {
    val session = hold.current
    val message = when {
        hold.armed -> stringResource(R.string.dictate_cancel_release)
        session == null -> if (hold.notice != 0) stringResource(hold.notice) else return
        session.finishing -> stringResource(R.string.dictate_finish)
        else -> stringResource(session.status) + " · " + stringResource(R.string.dictate_slide)
    }
    Text(message, modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp),
        color = if (hold.armed) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
        style = MaterialTheme.typography.labelMedium)
}

@Composable
internal fun DictationButton(hold: HoldDictation, onInsert: (String) -> Unit) {
    val context = LocalContext.current
    val haptics = LocalHapticFeedback.current
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        hold.notice = if (it) R.string.dictate_again else R.string.voice_permission
    }
    val session = hold.current
    val insert by rememberUpdatedState(onInsert)
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { hold.cancel() }
    DisposableEffect(hold) { onDispose { hold.cancel() } }
    LaunchedEffect(hold.notice) {
        if (hold.notice != 0) {
            delay(4000)
            hold.notice = 0
        }
    }
    LaunchedEffect(session) {
        if (session == null) return@LaunchedEffect
        session.run(context, AppPreferences.recognition)
        session.released.await()
        if (session !== hold.current) return@LaunchedEffect
        hold.cancel()
        if (session.missing != null) hold.missing = session.missing
        else if (session.text.isNotBlank()) insert(session.text)
        else hold.notice = session.status
    }
    val keyboard = androidx.compose.ui.platform.LocalSoftwareKeyboardController.current
    fun start() {
        if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            permission.launch(Manifest.permission.RECORD_AUDIO)
            return
        }
        if (AppPreferences.haptics) haptics.performHapticFeedback(HapticFeedbackType.LongPress)
        keyboard?.hide()
        hold.begin()
    }
    val label = stringResource(R.string.dictate_hold)
    Box(Modifier.size(44.dp)
        .background(when {
            hold.armed -> MaterialTheme.colorScheme.errorContainer
            hold.active -> MaterialTheme.colorScheme.secondaryContainer
            else -> Color.Transparent
        }, CircleShape)
        .semantics {
            role = Role.Button
            onClick { if (hold.active) hold.release() else start(); true }
        }
        .pointerInput(hold) {
            val limit = 64.dp.toPx()
            awaitEachGesture {
                val down = awaitFirstDown()
                if (hold.active) return@awaitEachGesture
                down.consume()
                start()
                val started = hold.current ?: return@awaitEachGesture
                var dy = 0f
                try {
                    while (true) {
                        val change = awaitPointerEvent().changes.firstOrNull { it.id == down.id } ?: break
                        if (change.isConsumed || hold.current !== started) break
                        dy += change.positionChange().y
                        change.consume()
                        val cancel = dy <= -limit
                        if (cancel != hold.armed && AppPreferences.haptics) {
                            haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                        }
                        hold.slide(cancel)
                        if (!change.pressed) {
                            hold.release()
                            break
                        }
                    }
                } finally {
                    if (hold.current === started && !started.released.isCompleted) hold.cancel()
                }
            }
        }, contentAlignment = Alignment.Center) {
        Icon(painterResource(R.drawable.ic_dictate), label)
    }
    hold.missing?.let { pack ->
        AlertDialog(onDismissRequest = { hold.missing = null },
            title = { Text(stringResource(R.string.dictate_missing)) },
            text = { DictationPacks(pack) { hold.missing = null; hold.notice = R.string.dictate_again } },
            confirmButton = { TextButton(onClick = { hold.missing = null }) { Text(stringResource(R.string.dictate_cancel)) } })
    }
}

internal class Dictation {
    val stop = CompletableDeferred<Unit>()
    val released = CompletableDeferred<Unit>()
    var finishing by mutableStateOf(false)
    var level by mutableFloatStateOf(0f)
    var text by mutableStateOf("")
    var status by mutableIntStateOf(R.string.dictate_start)
    var missing: DictationPack? = null

    suspend fun run(context: Context, mode: RecognitionMode) {
        try {
            if (stop.isCompleted) return
            val recognized = try {
                mode != RecognitionMode.TINYASR && system(context)
            } catch (e: Exception) {
                currentCoroutineContext().ensureActive()
                false
            }
            if (!recognized && !stop.isCompleted && text.isBlank()) {
                if (mode == RecognitionMode.SYSTEM) {
                    status = R.string.dictate_system_error
                    return
                }
                offline(context)
                if (missing != null) return
            }
            status = if (text.isBlank()) R.string.dictate_empty else R.string.dictate_release
        } catch (e: Exception) {
            currentCoroutineContext().ensureActive()
            status = R.string.dictate_error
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
                override fun onRmsChanged(rmsdB: Float) {
                    level = ((rmsdB + 2f) / 12f).coerceIn(0f, 1f)
                }
                override fun onBufferReceived(buffer: ByteArray?) {}
                override fun onEvent(eventType: Int, params: Bundle?) {}
            })
            recognizer.startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
            })
            withTimeout(8000) { while (!stop.isCompleted && !ready.isCompleted && !result.isCompleted) delay(50) }
            status = R.string.dictate_listen
            withTimeoutOrNull(180000) { while (!stop.isCompleted && !result.isCompleted) delay(50) }
            if (!result.isCompleted) {
                stop.complete(Unit)
                status = R.string.dictate_finish
                recognizer.stopListening()
            }
            return withTimeout(5000) { result.await() }
        } finally {
            result.cancel()
            recognizer.destroy()
        }
    }

    private suspend fun offline(context: Context) {
        status = R.string.dictate_load
        val locale = Locale.getDefault()
        val lang = when (locale.language) {
            "zh" -> if (locale.script == "Hant" || locale.country in listOf("TW", "HK", "MO")) "zh-Hant" else "zh-Hans"
            "es", "it", "pt" -> locale.language
            else -> "en"
        }
        val pack = if (lang.startsWith("zh")) DictationPack.Chinese else DictationPack.Western
        val models = DictationModels(context)
        if (!models.installed(pack)) {
            missing = pack
            status = R.string.dictate_missing
            return
        }
        withContext(Dispatchers.Default) { record(models, pack, lang) }
    }

    @SuppressLint("MissingPermission")
    private suspend fun record(models: DictationModels, pack: DictationPack, lang: String) {
        val mono = AudioFormat.CHANNEL_IN_MONO
        val format = AudioFormat.ENCODING_PCM_16BIT
        val min = AudioRecord.getMinBufferSize(16000, mono, format)
        check(min > 0)
        // A slow decode must not block microphone reads. The three-minute
        // recording limit bounds the queue to at most 5.76 MB of PCM.
        coroutineScope {
            val chunks = Channel<ByteArray>(Channel.UNLIMITED)
            launch(Dispatchers.IO) {
                if (stop.isCompleted) {
                    chunks.close()
                    return@launch
                }
                val recorder = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000, mono, format, maxOf(64000, min))
                try {
                    recorder.startRecording()
                    check(recorder.recordingState == AudioRecord.RECORDSTATE_RECORDING)
                    withContext(Dispatchers.Main) {
                        status = R.string.dictate_local
                    }
                    val pcm = ByteArray(3200)
                    var count = 0
                    while (isActive && !stop.isCompleted && count < 180 * 32000) {
                        val n = recorder.read(pcm, 0, pcm.size)
                        check(n > 0)
                        val volume = pcmLevel(pcm, n).toFloat()
                        withContext(Dispatchers.Main) { level = volume }
                        count += n
                        chunks.send(pcm.copyOf(n))
                    }
                } finally {
                    recorder.release()
                    chunks.close()
                }
                withContext(Dispatchers.Main) {
                    status = R.string.dictate_finish
                }
            }
            // Start capturing while the decoder loads so the first syllables are queued.
            val handle = NativeDictation.create(models, pack, lang)
            try {
                for (pcm in chunks) {
                    ensureActive()
                    val preview = checkNotNull(NativeDictation.step(handle, pcm))
                    if (preview != text) withContext(Dispatchers.Main) { text = preview }
                }
                ensureActive()
                val finalText = checkNotNull(NativeDictation.step(handle, null))
                withContext(Dispatchers.Main) { text = finalText }
            } finally {
                NativeDictation.close(handle)
            }
        }
    }
}

private object NativeDictation {
    private val loaded = runCatching { System.loadLibrary("suzent_dictation") }.isSuccess

    private fun map(models: DictationModels, name: String): ByteBuffer =
        FileInputStream(models.file(name)).use {
            it.channel.map(FileChannel.MapMode.READ_ONLY, 0, it.channel.size())
        }

    fun create(models: DictationModels, pack: DictationPack, language: String): Long {
        check(loaded)
        return open(map(models, pack.file), map(models, "silero_vad.onnx"), language).also { check(it != 0L) }
    }

    private external fun open(model: ByteBuffer, vad: ByteBuffer, language: String): Long
    external fun step(handle: Long, pcm: ByteArray?): String?
    external fun close(handle: Long)
}
