package com.suzent.mobile

import androidx.compose.ui.draw.clip
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaPlayer
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.widget.Toast
import android.webkit.MimeTypeMap
import androidx.compose.foundation.Image
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.semantics.heading
import androidx.compose.foundation.clickable
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.FileProvider
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Fetches a tool's media for the conversation on screen; absent where nothing can be fetched. */
val LocalMediaLoader = staticCompositionLocalOf<(suspend (MediaItem) -> File?)?> { null }

/** Where a tool's video plays from for the conversation on screen. */
internal val LocalVideoSources = staticCompositionLocalOf<(MediaItem) -> VideoSource?> { { null } }

private sealed interface MediaState {
    data object Loading : MediaState
    data object Failed : MediaState
    data class Ready(val file: File, val image: Bitmap? = null) : MediaState
}

/** The images, videos, audio and files a turn's tools made or sent, shown inline like the desktop's result gallery. */
@Composable
fun MediaGallery(items: List<MediaItem>) {
    val loader = LocalMediaLoader.current ?: return
    if (items.isEmpty()) return
    val unique = items.distinctBy { it.id }
    val visual = unique.filter { it.kind == "image" || it.kind == "video" }
    var viewing by remember { mutableStateOf<Int?>(null) }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        visual.forEachIndexed { index, item ->
            key(item.id) {
                VisualMediaCard(item, loader) { viewing = index }
            }
        }
        unique.filter { it.kind != "image" && it.kind != "video" }.forEach { item ->
            key(item.id) { if (item.kind == "file") FileRow(item, loader) else AudioTile(item, loader) }
        }
    }
    viewing?.let { index -> MediaGalleryViewer(visual, index, loader) { viewing = null } }
}

/** An image or video in the conversation. The frame's size never depends on the picture, so nothing jumps when it arrives. */
@Composable
private fun VisualMediaCard(item: MediaItem, loader: suspend (MediaItem) -> File?, open: () -> Unit) {
    val videos = LocalVideoSources.current
    var settled by remember(item.id) { mutableStateOf(false) }
    val cover by produceState<MediaCover?>(null, item.id) {
        value = if (item.kind == "video") videos(item)?.cover()
            else loader(item)?.let { file -> withContext(Dispatchers.IO) { decodeImage(file, 480) } }?.let { MediaCover(it) }
        settled = true
    }
    val shape = androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.media)
    val video = item.kind == "video"
    Box((if (video) Modifier.widthIn(max = 480.dp).fillMaxWidth().aspectRatio(16f / 9f) else Modifier.fillMaxWidth().height(200.dp))
        .clip(shape).background(if (video && cover != null) Color.Black else MaterialTheme.colorScheme.surface)
        .border(1.dp, suzentLine, shape).clickable(onClickLabel = stringResource(R.string.media_open, item.name), onClick = open)
        .semantics { contentDescription = item.name }, contentAlignment = Alignment.Center) {
        MediaCoverImage(cover, video, loading = !settled)
    }
}

/** A cover filling its frame. A video keeps its whole picture unless it nearly fits, and says how long it runs. */
@Composable
internal fun BoxScope.MediaCoverImage(cover: MediaCover?, video: Boolean, loading: Boolean) {
    if (cover != null) {
        val aspect = cover.image.width.toFloat() / cover.image.height
        Image(cover.image.asImageBitmap(), null, Modifier.fillMaxSize(),
            contentScale = if (video && aspect !in 1.2f..2.4f) ContentScale.Fit else ContentScale.Crop)
    } else if (loading) SuzentShimmer(Modifier.fillMaxSize(), androidx.compose.ui.graphics.RectangleShape)
    if (video) {
        Box(Modifier.size(40.dp).background(Color.Black.copy(alpha = .65f), androidx.compose.foundation.shape.CircleShape),
            contentAlignment = Alignment.Center) {
            Icon(painterResource(R.drawable.ic_media_play), null, Modifier.size(20.dp), tint = Color.White)
        }
        cover?.durationMs?.let { duration ->
            Text(formatPlaybackTime(duration), Modifier.align(Alignment.BottomEnd).padding(8.dp)
                .background(Color.Black.copy(alpha = .65f), androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.badge))
                .padding(horizontal = 6.dp, vertical = 2.dp), color = Color.White, fontSize = PresentationTokens.typeMeta.sp)
        }
    } else if (cover == null && !loading) Icon(painterResource(R.drawable.ic_tool_photo), null, Modifier.size(28.dp),
        tint = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun MediaGalleryViewer(items: List<MediaItem>, initial: Int, loader: suspend (MediaItem) -> File?, close: () -> Unit) {
    if (items.isEmpty()) return
    val pager = rememberPagerState(initialPage = initial.coerceIn(items.indices), pageCount = { items.size })
    val zooms = remember { mutableMapOf<String, ImageZoom>() }
    // Opening a video plays it; one reached by swiping waits to be asked.
    var autoplay by remember { mutableStateOf(true) }
    LaunchedEffect(pager.settledPage) { if (pager.settledPage != initial) autoplay = false }
    val current = items[pager.currentPage.coerceIn(items.indices)]
    ImmersiveViewer(close,
        canDrag = { !pager.isScrollInProgress && (zooms[items[pager.currentPage].id]?.scale ?: 1f) <= 1f },
        toolbar = {
            ViewerToolbar("${pager.currentPage + 1} / ${items.size}", current.name, close, { loader(current) })
        }) {
        HorizontalPager(pager, Modifier.fillMaxSize(), beyondViewportPageCount = 1, overscrollEffect = null) { page ->
            val item = items[page]
            key(item.id) {
                if (item.kind == "video") VideoPage(item, active = page == pager.settledPage, autoplay && page == initial, loader)
                else ImagePage(item, zooms.getOrPut(item.id) { ImageZoom() }, loader)
            }
        }
    }
}

@Composable
private fun VideoPage(item: MediaItem, active: Boolean, autoplay: Boolean, loader: suspend (MediaItem) -> File?) {
    val videos = LocalVideoSources.current
    val source = remember { videos(item) }
    val cover by produceState<MediaCover?>(null) { value = source?.cover() }
    Box(Modifier.fillMaxSize().padding(top = ViewerToolbarHeight), contentAlignment = Alignment.Center) {
        if (source == null) MediaNote(stringResource(R.string.media_unavailable, item.name), Modifier)
        else if (active) VideoPlayer(source, item.name, cover, autoplay, { loader(item) }, Modifier.fillMaxSize())
        else cover?.let { Image(it.image.asImageBitmap(), item.name, Modifier.fillMaxSize(), contentScale = ContentScale.Fit) }
    }
}

@Composable
private fun ImagePage(item: MediaItem, zoom: ImageZoom, loader: suspend (MediaItem) -> File?) {
    val state by produceState<MediaState>(MediaState.Loading, item.id) {
        value = loader(item)?.let { MediaState.Ready(it) } ?: MediaState.Failed
    }
    val ready = (state as? MediaState.Ready)?.file
    if (ready != null) ZoomableImage(ready, item.name, zoom)
    else Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        MediaNote(stringResource(if (state == MediaState.Failed) R.string.media_unavailable else R.string.media_loading, item.name), Modifier)
    }
}

/** What the agent handed over with send_file, gathered under the reply as the turn's deliverable. */
@Composable
fun SentFilesSection(items: List<MediaItem>) {
    if (LocalMediaLoader.current == null) return
    val count = items.distinctBy { it.id }.size
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Icon(painterResource(R.drawable.ic_tool_arrow_down_on_square), null, Modifier.size(14.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(stringResource(R.string.sent_files_heading, count), Modifier.semantics { heading() },
                fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        MediaGallery(items)
    }
}

/** A sent document or archive: fetched only when the user asks for it. A PDF opens here; anything else is shared. */
@Composable
private fun FileRow(item: MediaItem, loader: suspend (MediaItem) -> File?) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var busy by remember(item.id) { mutableStateOf(false) }
    var failed by remember(item.id) { mutableStateOf(false) }
    val extension = item.extension.take(4)
    val pdf = isPdf(item.name)
    var viewing by remember(item.id) { mutableStateOf<File?>(null) }
    fun fetch(use: (File) -> Unit) {
        busy = true
        failed = false
        scope.launch {
            val file = loader(item)
            busy = false
            if (file == null) failed = true else use(file)
        }
    }
    val share = { fetch { shareFile(context, it) } }
    val open = if (pdf) ({ fetch { viewing = it } }) else share
    val shape = androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control)
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface, shape)
        .border(1.dp, suzentLine, shape)) {
        Row(Modifier.clickable(enabled = !busy, onClickLabel = stringResource(if (pdf) R.string.media_open else R.string.media_share, item.name), onClick = open)
            .padding(start = 10.dp, top = 10.dp, bottom = 10.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(40.dp).background(fileCover(extension), androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.media)),
                contentAlignment = Alignment.Center) {
                Icon(painterResource(documentIcon(item)), null, Modifier.size(20.dp), tint = fileTypeTint(extension))
            }
            Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
                Text(item.name, fontSize = PresentationTokens.typeChat.sp, fontWeight = FontWeight.Medium, color = MaterialTheme.colorScheme.onSurface,
                    maxLines = 1, overflow = TextOverflow.MiddleEllipsis)
                val hint = stringResource(when {
                    busy -> R.string.media_loading_short
                    pdf -> R.string.sent_file_tap_to_open
                    else -> R.string.sent_file_tap_to_share
                })
                Text(listOf(extension.uppercase(), hint).filter { it.isNotEmpty() }.joinToString(" · "),
                    fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
            }
            SuzentIconButton(onClick = share, label = stringResource(R.string.media_share, item.name), enabled = !busy) {
                Icon(painterResource(R.drawable.ic_share), contentDescription = null, modifier = Modifier.size(18.dp),
                    tint = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        if (failed) MediaNote(stringResource(R.string.media_unavailable, item.name), Modifier)
    }
    viewing?.let { file -> PdfViewer(file, item.name, close = { viewing = null }) }
}

/** The desktop artifact covers' colours, from the shared presentation tokens. */
@Composable
internal fun fileCover(extension: String): Color {
    val (light, dark) = PresentationTokens.fileCovers[extension] ?: PresentationTokens.fileCovers.getValue("default")
    return Color(if (isSystemInDarkTheme()) dark else light)
}

internal fun shareFile(context: Context, file: File) {
    val uri = FileProvider.getUriForFile(context, "${context.packageName}.attachments", file)
    val type = MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase()) ?: "application/octet-stream"
    val send = Intent(Intent.ACTION_SEND).setType(type).putExtra(Intent.EXTRA_STREAM, uri)
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    try { context.startActivity(Intent.createChooser(send, file.name)) } catch (_: android.content.ActivityNotFoundException) {}
}

@Composable
private fun AudioTile(item: MediaItem, loader: suspend (MediaItem) -> File?) {
    var viewing by remember(item.id) { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().clip(androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.media)).background(MaterialTheme.colorScheme.surface)
        .border(1.dp, suzentLine, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.media)).clickable(onClickLabel = stringResource(R.string.media_open, item.name)) { viewing = true }
        .padding(10.dp), verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(Modifier.width(96.dp).height(72.dp).background(MaterialTheme.colorScheme.background),
            contentAlignment = Alignment.Center) {
            Box(Modifier.size(32.dp).background(Color.Black.copy(alpha = .65f), androidx.compose.foundation.shape.CircleShape),
                contentAlignment = Alignment.Center) {
                Icon(painterResource(R.drawable.ic_media_play), null, Modifier.size(16.dp), tint = Color.White)
            }
        }
        Text(item.name, Modifier.weight(1f), fontWeight = FontWeight.Medium, maxLines = 2, overflow = TextOverflow.Ellipsis)
        Icon(painterResource(R.drawable.ic_chevron_right), null, Modifier.size(16.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    if (viewing) Dialog(onDismissRequest = { viewing = false }, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        val state by produceState<MediaState>(MediaState.Loading, item.id) {
            value = loader(item)?.let { MediaState.Ready(it) } ?: MediaState.Failed
        }
        Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).safeDrawingPadding()) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(item.name, Modifier.weight(1f).padding(start = 12.dp), color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
                SuzentIconButton(onClick = { viewing = false }, label = stringResource(R.string.media_close)) {
                    Icon(painterResource(R.drawable.ic_close), null, Modifier.size(20.dp), tint = MaterialTheme.colorScheme.onSurface)
                }
            }
            Box(Modifier.fillMaxWidth().weight(1f), contentAlignment = Alignment.Center) {
                when (val current = state) {
                    is MediaState.Ready -> AudioPlayer(current.file, item.name, Modifier.fillMaxWidth().padding(20.dp))
                    MediaState.Loading -> MediaNote(stringResource(R.string.media_loading, item.name), Modifier)
                    MediaState.Failed -> MediaNote(stringResource(R.string.media_unavailable, item.name), Modifier)
                }
            }
        }
    }
}

@Composable
private fun ImageActions(file: File, expanded: Boolean, anchorInWindow: Offset?, dismiss: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    SuzentMenu(expanded = expanded, onDismissRequest = dismiss, anchorInWindow = anchorInWindow) {
        if (canSaveToPhotos()) SuzentMenuItem(stringResource(R.string.media_save), R.drawable.ic_tool_arrow_down_on_square) {
            dismiss()
            scope.launch { announceSave(context, saveToPhotos(context, file)) }
        }
        SuzentMenuItem(stringResource(R.string.media_share, file.name), R.drawable.ic_share) {
            dismiss()
            shareFile(context, file)
        }
    }
}

private class ImageZoom {
    var scale by mutableFloatStateOf(1f)
    var offset by mutableStateOf(Offset.Zero)
}

@Composable
private fun ZoomableImage(file: File, name: String, zoom: ImageZoom) {
    val image by produceState<Bitmap?>(null, file) { value = withContext(Dispatchers.IO) { decodeImage(file, 2560) } }
    var actions by remember(file) { mutableStateOf(false) }
    var menuAnchor by remember(file) { mutableStateOf<Offset?>(null) }
    Box(Modifier.fillMaxSize()) {
        image?.let { bitmap ->
            Image(bitmap.asImageBitmap(), contentDescription = name, contentScale = ContentScale.Fit,
                modifier = Modifier.fillMaxSize()
                    .recordPressInWindow { menuAnchor = it }
                    .pointerInput(file) {
                        // A one-finger drag only pans once the image is zoomed. Until then it is left
                        // unconsumed, so the pager can turn the page and a vertical drag can put the image away.
                        awaitEachGesture {
                            val down = awaitFirstDown(requireUnconsumed = false)
                            val lock = SwipeAxisLock()
                            // A drag that starts zoomed pans both ways. The axis lock only applies at 1x.
                            var pinching = zoom.scale > 1f
                            do {
                                val event = awaitPointerEvent()
                                val pressed = event.changes.filter { it.pressed }
                                if (pressed.isEmpty()) break
                                val zoomChange = event.calculateZoom()
                                val panChange = event.calculatePan()
                                if (pressed.size > 1 || zoomChange != 1f) pinching = true
                                val total = pressed.first().position - down.position
                                val axis = if (pinching) SwipeAxisLock.Axis.HORIZONTAL
                                else lock.update(total.x.toDp().value.toDouble(), total.y.toDp().value.toDouble())
                                if (SwipeAxisLock.imageDragYieldsToScroll(zoom.scale, pinching, axis)) break
                                if (pinching || zoom.scale > 1f) {
                                    zoom.scale = (zoom.scale * zoomChange).coerceIn(1f, 6f)
                                    zoom.offset = if (zoom.scale == 1f) Offset.Zero else zoom.offset + panChange
                                    event.changes.forEach { if (it.pressed) it.consume() }
                                }
                            } while (true)
                        }
                    }
                    .pointerInput(file) {
                        detectTapGestures(
                            onDoubleTap = {
                                if (zoom.scale > 1f) { zoom.scale = 1f; zoom.offset = Offset.Zero } else zoom.scale = 2.5f
                            },
                            onLongPress = { actions = true })
                    }
                    .graphicsLayer {
                        scaleX = zoom.scale; scaleY = zoom.scale
                        translationX = zoom.offset.x; translationY = zoom.offset.y
                    })
        }
        ImageActions(file, actions, menuAnchor) { actions = false }
    }
}

internal val ViewerToolbarHeight = (PresentationTokens.controlHeight + 8).dp

/** The viewer's fixed controls. [file] fetches the media on screen if saving or sharing it is the first to need it whole. */
@Composable
internal fun ViewerToolbar(title: String, name: String, close: () -> Unit, file: suspend () -> File?,
    openConversation: (() -> Unit)? = null) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var fetching by remember(name) { mutableStateOf<Int?>(null) }
    val withFile = { action: Int, run: suspend (File) -> Unit ->
        fetching = action
        scope.launch {
            try { file()?.let { run(it) } ?: announceUnavailable(context, name) } finally { fetching = null }
        }
        Unit
    }
    @Composable fun Action(icon: Int, label: String, onClick: () -> Unit) =
        SuzentIconButton(onClick, label, enabled = fetching == null) {
            if (fetching == icon) CircularProgressIndicator(Modifier.size(18.dp), color = Color.White, strokeWidth = 2.dp)
            else Icon(painterResource(icon), contentDescription = null, tint = Color.White, modifier = Modifier.size(20.dp))
        }
    Row(Modifier.fillMaxWidth().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
        SuzentIconButton(onClick = close, label = stringResource(R.string.media_close)) {
            Icon(painterResource(R.drawable.ic_close), contentDescription = null, tint = Color.White,
                modifier = Modifier.size(20.dp))
        }
        Text(title, Modifier.weight(1f).padding(horizontal = 8.dp), color = Color.White,
            fontSize = PresentationTokens.typeMeta.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        val save = R.drawable.ic_tool_arrow_down_on_square
        if (canSaveToPhotos()) Action(save, stringResource(R.string.media_save)) { withFile(save) { announceSave(context, saveToPhotos(context, it)) } }
        Action(R.drawable.ic_share, stringResource(R.string.media_share, name)) { withFile(R.drawable.ic_share) { shareFile(context, it) } }
        openConversation?.let { open ->
            SuzentIconButton(onClick = open, label = stringResource(R.string.files_open_conversation)) {
                Icon(painterResource(R.drawable.ic_tool_chat_bubble_left_right), contentDescription = null,
                    tint = Color.White, modifier = Modifier.size(20.dp))
            }
        }
    }
}

internal fun announceUnavailable(context: Context, name: String) {
    Toast.makeText(context, context.getString(R.string.media_unavailable, name), Toast.LENGTH_LONG).show()
}

/** One downloaded image full screen, with the same zoom, save and share as a conversation's gallery. */
@Composable
internal fun FileImageViewer(file: File, name: String, close: () -> Unit, openConversation: (() -> Unit)? = null) {
    val zoom = remember(file) { ImageZoom() }
    ImmersiveViewer(close, canDrag = { zoom.scale <= 1f },
        toolbar = { ViewerToolbar(name, name, close, { file }, openConversation) }) {
        ZoomableImage(file, name, zoom)
    }
}

/** Android 10 and later can add to the gallery without a storage permission; older versions keep Share. */
private fun canSaveToPhotos(): Boolean = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q

private suspend fun saveToPhotos(context: Context, file: File): Boolean = withContext(Dispatchers.IO) {
    if (!canSaveToPhotos()) return@withContext false
    val resolver = context.contentResolver
    val type = MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase()) ?: "image/png"
    val video = type.startsWith("video/")
    val values = ContentValues().apply {
        put(MediaStore.MediaColumns.DISPLAY_NAME, file.name)
        put(MediaStore.MediaColumns.MIME_TYPE, type)
        put(MediaStore.MediaColumns.RELATIVE_PATH, "${if (video) Environment.DIRECTORY_MOVIES else Environment.DIRECTORY_PICTURES}/Suzent")
        put(MediaStore.MediaColumns.IS_PENDING, 1)
    }
    val uri = runCatching { resolver.insert(
        if (video) MediaStore.Video.Media.EXTERNAL_CONTENT_URI else MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values) }.getOrNull()
        ?: return@withContext false
    runCatching {
        val out = resolver.openOutputStream(uri) ?: error("no output stream")
        out.use { stream -> file.inputStream().use { it.copyTo(stream) } }
        resolver.update(uri, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null)
    }.onFailure { resolver.delete(uri, null, null) }.isSuccess
}

private fun announceSave(context: Context, saved: Boolean) {
    Toast.makeText(context, if (saved) R.string.media_saved else R.string.media_save_failed, Toast.LENGTH_SHORT).show()
}

@Composable
private fun MediaNote(text: String, modifier: Modifier) {
    Text(text, modifier.padding(12.dp), fontSize = PresentationTokens.typeMeta.sp,
        color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
}

@Composable
private fun AudioPlayer(file: File, name: String, modifier: Modifier) {
    var playing by remember(file) { mutableStateOf(false) }
    var prepared by remember(file) { mutableStateOf(false) }
    var failed by remember(file) { mutableStateOf(false) }
    val player = remember(file) { MediaPlayer() }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(player, lifecycle) {
        player.setOnPreparedListener { prepared = true }
        player.setOnCompletionListener { playing = false }
        player.setOnErrorListener { _, _, _ -> failed = true; playing = false; true }
        runCatching { player.setDataSource(file.path); player.prepareAsync() }.onFailure { failed = true }
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_PAUSE && playing) { player.pause(); playing = false }
        }
        lifecycle.addObserver(observer)
        onDispose { lifecycle.removeObserver(observer); player.release() }
    }
    if (failed) {
        MediaNote(stringResource(R.string.media_unavailable, name), modifier)
        return
    }
    Row(modifier.padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        SuzentIconButton(onClick = {
            runCatching {
                if (playing) player.pause() else player.start()
                playing = !playing
            }.onFailure { failed = true }
        }, enabled = prepared, label = stringResource(if (playing) R.string.media_pause else R.string.media_play, name)) {
            Icon(painterResource(if (playing) R.drawable.ic_media_pause else R.drawable.ic_media_play), contentDescription = null,
                modifier = Modifier.size(20.dp))
        }
        Text(if (prepared) name else stringResource(R.string.media_loading, name), Modifier.weight(1f),
            fontSize = PresentationTokens.typeMeta.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** Decodes at most about [maxSide] px on the long side, so a large render can't exhaust memory. */
internal fun decodeImage(file: File, maxSide: Int = 1600): Bitmap? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(file.path, bounds)
    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
    var sample = 1
    while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= maxSide) sample *= 2
    return BitmapFactory.decodeFile(file.path, BitmapFactory.Options().apply { inSampleSize = sample })
}
