package com.suzent.mobile

import android.content.Context
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import java.io.File
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/** ExoPlayer-backed queue that drives inline audio and automatic TTS playback on Android. */
class SpeechPlaybackController(
    private val context: Context,
    private val scope: CoroutineScope,
    private val loadFile: suspend (String, MediaItem) -> File?,
) {
    var states by mutableStateOf<Map<String, SpeechClipState>>(emptyMap())
        private set

    private var player: ExoPlayer? = null
    private var loadJob: Job? = null
    private var activeId: String? = null
    private var activeToken: Long = 0L

    private val queue = SpeechPlaybackQueue(
        onStart = { clip -> startClip(clip) },
        onCancel = { cancelActive() },
        onChange = { next -> states = next },
    )

    fun state(mediaId: String): SpeechClipState = states[mediaId] ?: SpeechClipState.IDLE

    fun setAutoplay(enabled: Boolean) = queue.setAutoplay(enabled)

    fun seed(ids: Collection<String>) = queue.seed(ids)

    fun seedMessages(messages: List<ChatMessage>) = queue.seed(speechMediaIds(messages))

    fun enqueueAutomatic(chatId: String, parts: List<MessagePart>) {
        for ((clip, allowAutoplay) in speechClipsFromParts(chatId, parts)) {
            if (allowAutoplay) queue.enqueue(clip, automatic = true)
            else queue.seed(listOf(clip.item.id))
        }
    }

    fun enqueueAutomaticMessages(chatId: String, messages: List<ChatMessage>) {
        for ((clip, allowAutoplay) in speechClipsFromMessages(chatId, messages)) {
            if (allowAutoplay) queue.enqueue(clip, automatic = true)
            else queue.seed(listOf(clip.item.id))
        }
    }

    fun toggle(chatId: String, item: MediaItem) {
        queue.toggle(SpeechClip(chatId, item, item.volume?.coerceIn(0f, 1f) ?: 1f))
    }

    fun stop(mediaId: String) = queue.stop(mediaId)

    fun stopAll() = queue.stopAll()

    fun reset(chatId: String? = null) = queue.reset(chatId)

    fun release() {
        queue.reset(null)
        releasePlayer()
    }

    private fun startClip(clip: SpeechClip) {
        val token = ++activeToken
        activeId = clip.item.id
        loadJob?.cancel()
        loadJob = scope.launch {
            val file = try {
                loadFile(clip.chatId, clip.item)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                null
            }
            if (token != activeToken) return@launch
            if (file == null || !file.isFile) {
                queue.complete(clip.item.id, failed = true)
                return@launch
            }
            playFile(token, clip, file)
        }
    }

    private fun playFile(token: Long, clip: SpeechClip, file: File) {
        releasePlayer()
        val exo = ExoPlayer.Builder(context.applicationContext)
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(C.USAGE_MEDIA)
                    .setContentType(C.AUDIO_CONTENT_TYPE_SPEECH)
                    .build(),
                true,
            )
            .setHandleAudioBecomingNoisy(true)
            .build()
        player = exo
        exo.addListener(object : Player.Listener {
            override fun onPlaybackStateChanged(playbackState: Int) {
                if (token != activeToken) return
                when (playbackState) {
                    Player.STATE_READY -> queue.markPlaying(clip.item.id)
                    Player.STATE_ENDED -> {
                        releasePlayer()
                        queue.complete(clip.item.id, failed = false)
                    }
                }
            }

            override fun onPlayWhenReadyChanged(playWhenReady: Boolean, reason: Int) {
                if (token != activeToken || playWhenReady) return
                if (reason == Player.PLAY_WHEN_READY_CHANGE_REASON_AUDIO_BECOMING_NOISY ||
                    reason == Player.PLAY_WHEN_READY_CHANGE_REASON_AUDIO_FOCUS_LOSS
                ) {
                    releasePlayer()
                    queue.stopAll()
                }
            }

            override fun onPlayerError(error: PlaybackException) {
                if (token != activeToken) return
                releasePlayer()
                queue.complete(clip.item.id, failed = true)
            }
        })
        exo.volume = clip.volume.coerceIn(0f, 1f)
        exo.setMediaItem(androidx.media3.common.MediaItem.fromUri(Uri.fromFile(file)))
        exo.playWhenReady = true
        exo.prepare()
    }

    private fun cancelActive() {
        activeToken++
        activeId = null
        loadJob?.cancel()
        loadJob = null
        releasePlayer()
    }

    private fun releasePlayer() {
        player?.release()
        player = null
    }
}
