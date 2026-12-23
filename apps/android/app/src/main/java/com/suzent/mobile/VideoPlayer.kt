package com.suzent.mobile

import android.content.Context
import android.graphics.SurfaceTexture
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.view.Surface
import android.view.TextureView
import android.view.accessibility.AccessibilityManager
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
import java.io.File
import java.util.Locale
import kotlinx.coroutines.delay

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
private class VideoPlayback(context: Context, file: File, private var autoplay: Boolean) {
    private val audio = context.getSystemService(AudioManager::class.java)
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
        .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
            .setContentType(AudioAttributes.CONTENT_TYPE_MOVIE).build())
        .setOnAudioFocusChangeListener { change -> if (change < 0) pause() }.build()
    private val player = MediaPlayer()
    private var surface: Surface? = null
    private var seeking = false
    private var queuedSeek: Int? = null

    var prepared by mutableStateOf(false)
        private set
    var playing by mutableStateOf(false)
        private set
    var failed by mutableStateOf(false)
        private set
    var muted by mutableStateOf(false)
        private set
    var position by mutableIntStateOf(0)
        private set
    var duration by mutableIntStateOf(0)
        private set
    var aspect by mutableFloatStateOf(0f)
        private set
    /** Whether the surface holds a picture yet; until then the cover stands in for it. */
    var drawn by mutableStateOf(false)
        private set

    init {
        player.setAudioAttributes(focus.audioAttributes)
        player.setOnVideoSizeChangedListener { _, width, height -> if (width > 0 && height > 0) aspect = width.toFloat() / height }
        player.setOnPreparedListener {
            duration = it.duration.coerceAtLeast(0)
            prepared = true
            if (autoplay) play()
        }
        player.setOnInfoListener { _, what, _ ->
            if (what == MediaPlayer.MEDIA_INFO_VIDEO_RENDERING_START) drawn = true
            false
        }
        player.setOnSeekCompleteListener {
            seeking = false
            drawn = true
            queuedSeek?.let { target -> queuedSeek = null; seekTo(target) }
        }
        player.setOnCompletionListener { stopped(); position = duration }
        player.setOnErrorListener { _, _, _ -> failed = true; stopped(); true }
        runCatching { player.setDataSource(file.path); player.prepareAsync() }.onFailure { failed = true }
    }

    fun attach(texture: SurfaceTexture) {
        surface = Surface(texture).also(player::setSurface)
    }

    fun detach() {
        runCatching { player.setSurface(null) }
        surface?.release()
        surface = null
    }

    fun play() {
        if (!prepared || failed || playing) return
        // Refused while a call holds the audio.
        if (audio.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) return
        if (position >= duration) seekTo(0)
        player.start()
        playing = true
    }

    fun pause() {
        // A video still being prepared must not start once the app has left the screen.
        autoplay = false
        if (!playing) return
        player.pause()
        stopped()
    }

    private fun stopped() {
        playing = false
        audio.abandonAudioFocusRequest(focus)
    }

    fun toggleMute() {
        muted = !muted
        val volume = if (muted) 0f else 1f
        player.setVolume(volume, volume)
    }

    /** Seeks one at a time, so dragging shows frames along the way instead of piling up requests. */
    fun seekTo(target: Int) {
        if (!prepared || failed) return
        position = target.coerceIn(0, duration)
        if (seeking) { queuedSeek = position; return }
        seeking = true
        player.seekTo(position.toLong(), MediaPlayer.SEEK_CLOSEST)
    }

    fun followPlayback() {
        if (playing && !seeking) position = player.currentPosition.coerceIn(0, duration)
    }

    fun release() {
        stopped()
        detach()
        player.release()
    }
}

/**
 * A downloaded video with Suzent's own controls: tap to show or hide them, double-tap a side to skip ten seconds,
 * drag the bar to scrub. [cover] stands in until the first frame is drawn.
 */
@Composable
internal fun VideoPlayer(file: File, name: String, cover: MediaCover?, autoplay: Boolean, modifier: Modifier) {
    val context = LocalContext.current
    val playback = remember(file) { VideoPlayback(context.applicationContext, file, autoplay) }
    var controls by remember(file) { mutableStateOf(!autoplay) }
    var scrubbing by remember(file) { mutableStateOf(false) }
    // Bumped by every touch on the controls, so they stay up while in use.
    var touched by remember(file) { mutableIntStateOf(0) }
    var skipped by remember(file) { mutableIntStateOf(0) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(playback, lifecycle) {
        val observer = LifecycleEventObserver { _, event -> if (event == Lifecycle.Event.ON_PAUSE) playback.pause() }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer); playback.release() }
    }
    LaunchedEffect(playback.playing) {
        if (!playback.playing) return@LaunchedEffect
        while (true) { playback.followPlayback(); delay(100) }
    }
    LaunchedEffect(controls, playback.playing, scrubbing, touched) {
        val exploring = context.getSystemService(AccessibilityManager::class.java)?.isTouchExplorationEnabled == true
        if (controls && playback.playing && !scrubbing && !exploring) { delay(CONTROLS_MS); controls = false }
    }
    LaunchedEffect(skipped) { if (skipped != 0) { delay(600); skipped = 0 } }
    val skip = { by: Int -> skipped += by; playback.seekTo(playback.position + by) }
    val back = stringResource(R.string.media_skip_back)
    val forward = stringResource(R.string.media_skip_forward)
    Box(modifier.semantics {
        contentDescription = name
        customActions = listOf(CustomAccessibilityAction(back) { skip(-SKIP_MS); true },
            CustomAccessibilityAction(forward) { skip(SKIP_MS); true })
    }, contentAlignment = Alignment.Center) {
        if (playback.failed) {
            VideoUnplayable(file, name)
            return@Box
        }
        val shape = if (playback.aspect > 0f) Modifier.aspectRatio(playback.aspect) else Modifier.fillMaxSize()
        AndroidView(modifier = shape, factory = { viewContext ->
            // A texture moves and shrinks with the drag that puts the viewer away; a SurfaceView would not.
            TextureView(viewContext).apply {
                isOpaque = false
                surfaceTextureListener = object : TextureView.SurfaceTextureListener {
                    override fun onSurfaceTextureAvailable(texture: SurfaceTexture, width: Int, height: Int) = playback.attach(texture)
                    override fun onSurfaceTextureSizeChanged(texture: SurfaceTexture, width: Int, height: Int) = Unit
                    override fun onSurfaceTextureDestroyed(texture: SurfaceTexture): Boolean { playback.detach(); return true }
                    override fun onSurfaceTextureUpdated(texture: SurfaceTexture) = Unit
                }
            }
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
        if (!playback.prepared) CircularProgressIndicator(color = Color.White, modifier = Modifier.size(32.dp))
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
    val fraction = if (playback.duration > 0) playback.position.toFloat() / playback.duration else 0f
    Canvas(modifier.height(44.dp).semantics {
        contentDescription = label
        stateDescription = "${formatPlaybackTime(playback.position.toLong())} / ${formatPlaybackTime(playback.duration.toLong())}"
        progressBarRangeInfo = ProgressBarRangeInfo(fraction, 0f..1f)
        setProgress { playback.seekTo((it * playback.duration).toInt()); true }
    }.pointerInput(playback) {
        awaitEachGesture {
            val seek = { x: Float -> playback.seekTo((x / size.width * playback.duration).toInt()) }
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
            onScrub(false)
        }
    }) {
        val y = size.height / 2
        val stroke = 3.dp.toPx()
        drawLine(Color.White.copy(alpha = .35f), Offset(0f, y), Offset(size.width, y), stroke, StrokeCap.Round)
        drawLine(Color.White, Offset(0f, y), Offset(size.width * fraction, y), stroke, StrokeCap.Round)
        drawCircle(Color.White, 6.dp.toPx(), Offset(size.width * fraction, y))
    }
}

/** The file arrived but this phone has no decoder for it, so another app gets a chance. */
@Composable
private fun VideoUnplayable(file: File, name: String) {
    val context = LocalContext.current
    Column(Modifier.padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Text(stringResource(R.string.media_cannot_play, name), color = Color.White,
            fontSize = PresentationTokens.typeCaption.sp, textAlign = TextAlign.Center)
        SuzentAction(stringResource(R.string.media_open_elsewhere), { viewFile(context, file, "application/octet-stream") },
            compact = true, leadingIcon = R.drawable.ic_open_external)
    }
}
