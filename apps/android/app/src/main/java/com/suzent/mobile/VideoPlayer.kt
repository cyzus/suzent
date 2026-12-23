package com.suzent.mobile

import android.content.Context
import android.net.Uri
import android.view.TextureView
import android.view.accessibility.AccessibilityManager
import androidx.annotation.OptIn
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.setProgress
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.VideoSize
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.SeekParameters
import androidx.media3.exoplayer.source.ProgressiveMediaSource
import java.io.File
import java.util.Locale
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private const val SKIP_MS = 10_000
private const val CONTROLS_MS = 3_000L

/** Minutes and seconds, with hours only once there are any, like the desktop's player. */
internal fun formatPlaybackTime(ms: Long): String {
    val total = ms.coerceAtLeast(0) / 1000
    val (hours, minutes, seconds) = Triple(total / 3600, total % 3600 / 60, total % 60)
    return if (hours > 0) String.format(Locale.ROOT, "%d:%02d:%02d", hours, minutes, seconds)
    else String.format(Locale.ROOT, "%d:%02d", minutes, seconds)
}

/** One video's player and the state its controls draw. */
@OptIn(UnstableApi::class)
private class VideoPlayback(context: Context, source: VideoSource, autoplay: Boolean) : Player.Listener {
    enum class Failure { LOADING, DECODING }

    private val file = source.downloaded
    private val reader = if (file == null) source.playerReader() else null
    private val player = ExoPlayer.Builder(context)
        .setAudioAttributes(AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(), true)
        .setHandleAudioBecomingNoisy(true)
        // After running dry on a slow connection, one longer wait is better than several short ones.
        .setLoadControl(DefaultLoadControl.Builder().setBufferDurationsMs(DefaultLoadControl.DEFAULT_MIN_BUFFER_MS,
            DefaultLoadControl.DEFAULT_MAX_BUFFER_MS, DefaultLoadControl.DEFAULT_BUFFER_FOR_PLAYBACK_MS, 5_000).build())
        .build()

    var prepared by mutableStateOf(false)
        private set
    /** Whether playback is wanted, including while it waits for more of the video. */
    var playing by mutableStateOf(autoplay)
        private set
    var waiting by mutableStateOf(true)
        private set
    var failure by mutableStateOf<Failure?>(null)
        private set
    var muted by mutableStateOf(false)
        private set
    var position by mutableIntStateOf(0)
        private set
    var buffered by mutableIntStateOf(0)
        private set
    var duration by mutableIntStateOf(0)
        private set
    var aspect by mutableFloatStateOf(0f)
        private set
    /** Whether the surface holds a picture yet; until then the cover stands in for it. */
    var drawn by mutableStateOf(false)
        private set

    init {
        player.addListener(this)
        val data = reader?.let { RangePlayerSource.Factory(it) } ?: DefaultDataSource.Factory(context)
        val uri = if (file != null) Uri.fromFile(file) else Uri.parse("suzent://video")
        player.setMediaSource(ProgressiveMediaSource.Factory(data).createMediaSource(androidx.media3.common.MediaItem.fromUri(uri)))
        player.playWhenReady = autoplay
        player.prepare()
    }

    override fun onEvents(player: Player, events: Player.Events) {
        waiting = player.playbackState == Player.STATE_BUFFERING
        playing = player.playWhenReady && player.playbackState != Player.STATE_ENDED && player.playerError == null
        if (player.playbackState == Player.STATE_READY) prepared = true
        if (player.duration != C.TIME_UNSET) duration = player.duration.toInt()
        follow()
    }

    override fun onVideoSizeChanged(size: VideoSize) {
        if (size.width > 0 && size.height > 0) aspect = size.width * size.pixelWidthHeightRatio / size.height
    }

    override fun onRenderedFirstFrame() { drawn = true }

    override fun onPlayerError(error: PlaybackException) {
        failure = if (error.errorCode in 2000..2999) Failure.LOADING else Failure.DECODING
    }

    fun attach(view: TextureView) = player.setVideoTextureView(view)

    fun play() {
        if (player.playbackState == Player.STATE_ENDED) player.seekTo(0)
        player.play()
    }

    /** Also drops a pending autoplay, so a video still loading can't start once the app has left the screen. */
    fun pause() = player.pause()

    fun retry() {
        failure = null
        player.prepare()
    }

    fun toggleMute() {
        muted = !muted
        player.volume = if (muted) 0f else 1f
    }

    /** While [scrubbing], the nearest keyframe is shown, which keeps up with the finger. */
    fun seekTo(target: Int, scrubbing: Boolean = false) {
        if (!prepared || failure != null) return
        position = target.coerceIn(0, duration)
        player.setSeekParameters(if (scrubbing) SeekParameters.CLOSEST_SYNC else SeekParameters.EXACT)
        player.seekTo(position.toLong())
    }

    fun follow() {
        position = player.currentPosition.toInt().coerceIn(0, maxOf(duration, 0))
        buffered = player.bufferedPosition.toInt().coerceIn(0, maxOf(duration, 0))
    }

    fun release() {
        player.release()
        reader?.close()
    }
}

/**
 * A video with Suzent's own controls, played as it arrives from the desktop: tap to show or hide them, double-tap a side to skip ten seconds,
 * drag the bar to scrub. [cover] stands in until the first frame is drawn. [download] fetches the whole file for another app.
 */
@Composable
internal fun VideoPlayer(source: VideoSource, name: String, cover: MediaCover?, autoplay: Boolean, download: suspend () -> File?, modifier: Modifier) {
    val context = LocalContext.current
    val playback = remember(source) { VideoPlayback(context.applicationContext, source, autoplay) }
    var controls by remember(source) { mutableStateOf(!autoplay) }
    var scrubbing by remember(source) { mutableStateOf(false) }
    // Bumped by every touch on the controls, so they stay up while in use.
    var touched by remember(source) { mutableIntStateOf(0) }
    var skipped by remember(source) { mutableIntStateOf(0) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(playback, lifecycle) {
        val observer = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_PAUSE) playback.pause() }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer); playback.release() }
    }
    LaunchedEffect(playback.playing) {
        if (!playback.playing) return@LaunchedEffect
        while (true) { if (!scrubbing) playback.follow(); delay(100) }
    }
    LaunchedEffect(controls, playback.playing, scrubbing, touched) {
        val exploring = context.getSystemService(AccessibilityManager::class.java)?.isTouchExplorationEnabled == true
        if (controls && playback.playing && !scrubbing && !exploring) { delay(CONTROLS_MS); controls = false }
    }
    LaunchedEffect(skipped) { if (skipped != 0) { delay(600); skipped = 0 } }
    playback.failure?.let { failure ->
        Box(modifier, contentAlignment = Alignment.Center) {
            when (failure) {
                VideoPlayback.Failure.LOADING ->
                    VideoProblem(stringResource(R.string.media_stopped, name), stringResource(R.string.files_retry), null) { playback.retry() }
                VideoPlayback.Failure.DECODING ->
                    VideoProblem(stringResource(R.string.media_cannot_play, name), stringResource(R.string.media_open_elsewhere), R.drawable.ic_open_external) {
                        val file = download()
                        if (file == null || !viewFile(context, file, "application/octet-stream")) announceUnavailable(context, name)
                    }
            }
        }
        return
    }
    val skip = { by: Int -> skipped += by; playback.seekTo(playback.position + by) }
    val back = stringResource(R.string.media_skip_back)
    val forward = stringResource(R.string.media_skip_forward)
    Box(modifier.semantics {
        contentDescription = name
        customActions = listOf(CustomAccessibilityAction(back) { skip(-SKIP_MS); true },
            CustomAccessibilityAction(forward) { skip(SKIP_MS); true })
    }, contentAlignment = Alignment.Center) {
        val shape = if (playback.aspect > 0f) Modifier.aspectRatio(playback.aspect) else Modifier.fillMaxSize()
        AndroidView(modifier = shape, factory = { viewContext ->
            // A texture moves and shrinks with the drag that puts the viewer away; a SurfaceView would not.
            TextureView(viewContext).apply { isOpaque = false; playback.attach(this) }
        }, update = { it.keepScreenOn = playback.playing })
        if (!playback.drawn) cover?.let { Image(it.image.asImageBitmap(), null, Modifier.fillMaxSize(), contentScale = ContentScale.Fit) }
        Box(Modifier.fillMaxSize().pointerInput(playback) {
            detectTapGestures(
                onDoubleTap = { skip(if (it.x < size.width / 2) -SKIP_MS else SKIP_MS) },
                onTap = { controls = !controls })
        })
        if (skipped != 0) Text("${if (skipped < 0) "−" else "+"}${kotlin.math.abs(skipped) / 1000}s",
            Modifier.align(if (skipped < 0) Alignment.CenterStart else Alignment.CenterEnd).padding(horizontal = 32.dp)
                .background(Color.Black.copy(alpha = .65f), RoundedCornerShape(MobileRadius.control)).padding(horizontal = 12.dp, vertical = 8.dp),
            color = Color.White, fontSize = PresentationTokens.typeChat.sp)
        if (!playback.prepared || (playback.waiting && !scrubbing)) CircularProgressIndicator(color = Color.White, modifier = Modifier.size(32.dp))
        else AnimatedVisibility(controls || !playback.playing, enter = fadeIn(), exit = fadeOut()) {
            IconButton(onClick = {
                touched++
                if (playback.playing) playback.pause() else { playback.play(); controls = false }
            }, modifier = Modifier.size(64.dp).background(Color.Black.copy(alpha = .65f), CircleShape)) {
                Icon(painterResource(if (playback.playing) R.drawable.ic_media_pause else R.drawable.ic_media_play),
                    stringResource(if (playback.playing) R.string.media_pause else R.string.media_play, name), Modifier.size(32.dp), tint = Color.White)
            }
        }
        AnimatedVisibility(playback.prepared && (controls || !playback.playing), Modifier.align(Alignment.BottomCenter), enter = fadeIn(), exit = fadeOut()) {
            VideoControls(playback, onScrub = { scrubbing = it }, onTouch = { touched++ })
        }
    }
}

@Composable
private fun VideoControls(playback: VideoPlayback, onScrub: (Boolean) -> Unit, onTouch: () -> Unit) {
    val time = TextStyle(color = Color.White, fontSize = PresentationTokens.typeMeta.sp, fontFeatureSettings = "tnum")
    Row(Modifier.fillMaxWidth().background(Brush.verticalGradient(listOf(Color.Transparent, Color.Black.copy(alpha = .7f))))
        .padding(start = 16.dp, end = 4.dp, top = 24.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(formatPlaybackTime(playback.position.toLong()), style = time)
        Scrubber(playback, onScrub, Modifier.weight(1f))
        Text(formatPlaybackTime(playback.duration.toLong()), style = time)
        SuzentIconButton(onClick = { onTouch(); playback.toggleMute() },
            label = stringResource(if (playback.muted) R.string.media_unmute else R.string.media_mute)) {
            Icon(painterResource(if (playback.muted) R.drawable.ic_media_muted else R.drawable.ic_tool_speaker_wave), null,
                Modifier.size(20.dp), tint = Color.White)
        }
    }
}

@Composable
private fun Scrubber(playback: VideoPlayback, onScrub: (Boolean) -> Unit, modifier: Modifier) {
    val label = stringResource(R.string.media_seek)
    val loaded = if (playback.duration > 0) playback.buffered.toFloat() / playback.duration else 0f
    val fraction = if (playback.duration > 0) playback.position.toFloat() / playback.duration else 0f
    Canvas(modifier.height(44.dp).semantics {
        contentDescription = label
        stateDescription = "${formatPlaybackTime(playback.position.toLong())} / ${formatPlaybackTime(playback.duration.toLong())}"
        progressBarRangeInfo = ProgressBarRangeInfo(fraction, 0f..1f)
        setProgress { playback.seekTo((it * playback.duration).toInt()); true }
    }.pointerInput(playback) {
        awaitEachGesture {
            val seek = { x: Float -> playback.seekTo((x / size.width * playback.duration).toInt(), scrubbing = true) }
            // Consumed from the first touch, so neither the pager nor the drag that closes the viewer takes over.
            val down = awaitFirstDown().also { it.consume() }
            onScrub(true)
            seek(down.position.x)
            while (true) {
                val change = awaitPointerEvent().changes.firstOrNull { it.id == down.id } ?: break
                change.consume()
                if (!change.pressed) break
                seek(change.position.x)
            }
            playback.seekTo(playback.position)
            onScrub(false)
        }
    }) {
        val y = size.height / 2
        val stroke = 3.dp.toPx()
        drawLine(Color.White.copy(alpha = .3f), Offset(0f, y), Offset(size.width, y), stroke, StrokeCap.Round)
        drawLine(Color.White.copy(alpha = .4f), Offset(0f, y), Offset(size.width * loaded, y), stroke, StrokeCap.Round)
        drawLine(Color.White, Offset(0f, y), Offset(size.width * fraction, y), stroke, StrokeCap.Round)
        drawCircle(Color.White, 6.dp.toPx(), Offset(size.width * fraction, y))
    }
}

/** Why the video isn't playing, and the one thing to do about it. */
@Composable
private fun VideoProblem(message: String, action: String, icon: Int?, run: suspend () -> Unit) {
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    Column(Modifier.padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Text(message, color = Color.White, fontSize = PresentationTokens.typeCaption.sp, textAlign = TextAlign.Center)
        SuzentAction(action, { busy = true; scope.launch { try { run() } finally { busy = false } } }, enabled = !busy, compact = true, leadingIcon = icon)
    }
}
