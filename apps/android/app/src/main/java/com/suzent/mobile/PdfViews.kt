package com.suzent.mobile

import android.graphics.Bitmap
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import androidx.compose.animation.core.AnimationState
import androidx.compose.animation.core.animate
import androidx.compose.animation.core.animateDecay
import androidx.compose.animation.core.exponentialDecay
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.util.VelocityTracker
import androidx.compose.ui.input.pointer.util.addPointerInputChange
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider
import androidx.core.graphics.createBitmap
import androidx.core.graphics.drawable.toDrawable
import androidx.core.view.WindowCompat
import java.io.File
import kotlin.math.roundToInt
import kotlin.math.sqrt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

internal fun isPdf(name: String): Boolean = name.endsWith(".pdf", ignoreCase = true)

/** An open PDF. The platform renderer allows one open page at a time, so every use takes the lock. */
internal class PdfDocument private constructor(private val renderer: PdfRenderer, val pages: List<IntSize>) {
    private val lock = Mutex()
    private var closed = false

    /** A page drawn [width] px wide, or null once the document is closed or when the page is damaged. */
    suspend fun render(index: Int, width: Int): Bitmap? = withContext(Dispatchers.IO) {
        lock.withLock {
            if (closed) return@withLock null
            runCatching {
                renderer.openPage(index).use { page ->
                    val size = pdfRenderSize(pages[index], width)
                    createBitmap(size.width, size.height).also { bitmap ->
                        // Pages without their own background are transparent; paper is white in dark mode too.
                        bitmap.eraseColor(android.graphics.Color.WHITE)
                        page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                    }
                }
            }.getOrNull()
        }
    }

    /** Waits off the main thread for a page being drawn: closing under it would crash the renderer. */
    fun close() {
        CoroutineScope(Dispatchers.IO).launch { lock.withLock { closed = true; renderer.close() } }
    }

    companion object {
        /** Null for a damaged or password-protected file. */
        fun open(file: File): PdfDocument? {
            val descriptor = runCatching { ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY) }.getOrNull() ?: return null
            val renderer = runCatching { PdfRenderer(descriptor) }.getOrElse { descriptor.close(); return null }
            return runCatching {
                check(renderer.pageCount > 0)
                PdfDocument(renderer, List(renderer.pageCount) { index ->
                    renderer.openPage(index).use { IntSize(it.width.coerceAtLeast(1), it.height.coerceAtLeast(1)) }
                })
            }.getOrElse { renderer.close(); null }
        }
    }
}

/** The bitmap size for a page [width] px wide, shrunk evenly when it would pass [MAX_PAGE_PIXELS]. */
internal fun pdfRenderSize(page: IntSize, width: Int): IntSize {
    val height = width.toFloat() * page.height / page.width
    val shrink = sqrt(MAX_PAGE_PIXELS / (width * height)).coerceAtMost(1f)
    return IntSize((width * shrink).roundToInt().coerceAtLeast(1), (height * shrink).roundToInt().coerceAtLeast(1))
}

private const val MAX_PAGE_PIXELS = 12_000_000f
private const val MAX_ZOOM = 5f
private const val DOUBLE_TAP_ZOOM = 2.5f

/**
 * Zoom over a scrolling list. The list keeps its own size and is scaled from its top-left corner by [scale];
 * [offset] picks the part on screen, and vertical movement past its edge scrolls the list underneath.
 */
internal class PdfZoom(private val scrollBy: (Float) -> Float) {
    var scale by mutableFloatStateOf(1f)
        private set
    var offset by mutableStateOf(Offset.Zero)
        private set
    var viewport = IntSize.Zero
        set(value) { field = value; offset = clamp(offset) }

    private fun clamp(value: Offset) = Offset(
        value.x.coerceIn(viewport.width * (1f - scale), 0f),
        value.y.coerceIn(viewport.height * (1f - scale), 0f))

    /** Scales around [focus], which stays under the fingers. */
    fun zoomTo(target: Float, focus: Offset) {
        val next = target.coerceIn(1f, MAX_ZOOM)
        val moved = focus - (focus - offset) * (next / scale)
        scale = next
        offset = clamp(moved)
    }

    fun pan(delta: Offset) {
        val wanted = offset + delta
        val held = clamp(wanted)
        offset = held
        val rest = wanted.y - held.y
        if (rest != 0f) scrollBy(-rest / scale)
    }

    /** The list's own y for a y on screen. */
    fun listY(screenY: Float): Float = (screenY - offset.y) / scale
}

/** A downloaded PDF full screen: scroll through its pages, pinch or double-tap to zoom. */
@Composable
internal fun PdfViewer(file: File, name: String, close: () -> Unit, openConversation: (() -> Unit)? = null) {
    Dialog(onDismissRequest = close, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        val view = LocalView.current
        val background = MaterialTheme.colorScheme.background
        val dark = isSystemInDarkTheme()
        SideEffect {
            (view.parent as? DialogWindowProvider)?.window?.let { window ->
                window.setBackgroundDrawable(background.toArgb().toDrawable())
                WindowCompat.getInsetsController(window, view).apply {
                    isAppearanceLightStatusBars = !dark
                    isAppearanceLightNavigationBars = !dark
                }
            }
        }
        var document by remember(file) { mutableStateOf<PdfDocument?>(null) }
        var failed by remember(file) { mutableStateOf(false) }
        LaunchedEffect(file) {
            var opened: PdfDocument? = null
            try {
                withContext(Dispatchers.IO) { opened = PdfDocument.open(file) }
                document = opened
                failed = opened == null
                awaitCancellation()
            } finally { opened?.close() }
        }
        val list = rememberLazyListState()
        val zoom = remember(file) { PdfZoom(list::dispatchRawDelta) }
        val current by remember(list, zoom) { derivedStateOf { currentPage(list, zoom) } }
        Column(Modifier.fillMaxSize().background(background).safeDrawingPadding()) {
            PdfToolbar(file, name, document?.let { "${current + 1} / ${it.pages.size}" }, close, openConversation)
            Box(Modifier.fillMaxWidth().height(1.dp).background(suzentHairline))
            Box(Modifier.fillMaxWidth().weight(1f), contentAlignment = Alignment.Center) {
                val ready = document
                when {
                    ready != null -> PdfPages(ready, list, zoom)
                    failed -> PdfUnavailable(file)
                    else -> CircularProgressIndicator(Modifier.size(28.dp), color = MaterialTheme.colorScheme.onSurface, strokeWidth = 2.dp)
                }
            }
        }
    }
}

/** The page across the middle of the screen. */
private fun currentPage(list: LazyListState, zoom: PdfZoom): Int {
    val middle = zoom.listY(zoom.viewport.height / 2f)
    val visible = list.layoutInfo.visibleItemsInfo
    return (visible.lastOrNull { it.offset <= middle } ?: visible.firstOrNull())?.index ?: 0
}

@Composable
private fun PdfToolbar(file: File, name: String, position: String?, close: () -> Unit, openConversation: (() -> Unit)?) {
    val context = LocalContext.current
    Row(Modifier.fillMaxWidth().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
        SuzentIconButton(close, stringResource(R.string.media_close)) {
            Icon(painterResource(R.drawable.ic_close), null, Modifier.size(20.dp))
        }
        Column(Modifier.weight(1f).padding(horizontal = 4.dp)) {
            Text(name, fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.SemiBold,
                maxLines = 1, overflow = TextOverflow.MiddleEllipsis)
            position?.let {
                Text(it, fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
            }
        }
        SuzentIconButton({ shareFile(context, file) }, stringResource(R.string.media_share, name)) {
            Icon(painterResource(R.drawable.ic_share), null, Modifier.size(20.dp))
        }
        openConversation?.let { open ->
            SuzentIconButton(open, stringResource(R.string.files_open_conversation)) {
                Icon(painterResource(R.drawable.ic_tool_chat_bubble_left_right), null, Modifier.size(20.dp))
            }
        }
    }
}

/** A PDF this viewer can't draw may still open in an app that asks for its password. */
@Composable
private fun PdfUnavailable(file: File) {
    val context = LocalContext.current
    var noViewer by remember(file) { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().padding(horizontal = 24.dp), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Text(stringResource(if (noViewer) R.string.files_no_viewer else R.string.pdf_unavailable), textAlign = TextAlign.Center,
            fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        SuzentAction(stringResource(R.string.media_open_elsewhere), { noViewer = !viewFile(context, file, "application/pdf") },
            leadingIcon = R.drawable.ic_open_external)
    }
}

@Composable
private fun PdfPages(document: PdfDocument, list: LazyListState, zoom: PdfZoom) {
    val scope = rememberCoroutineScope()
    var motion by remember(document) { mutableStateOf<Job?>(null) }
    // Pages are redrawn sharper only once the fingers lift, not on every step of a pinch.
    var settledScale by remember(document) { mutableFloatStateOf(1f) }
    BoxWithConstraints(Modifier.fillMaxSize().clipToBounds()
        .pointerInput(document) {
            awaitEachGesture {
                awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
                motion?.cancel()
                val velocity = VelocityTracker()
                var moving = false
                while (true) {
                    // Taken before the list sees it: one finger scrolls the list natively until the page is zoomed.
                    val event = awaitPointerEvent(PointerEventPass.Initial)
                    val pressed = event.changes.filter { it.pressed }
                    if (pressed.isEmpty()) break
                    if (pressed.size == 1 && zoom.scale == 1f) { velocity.resetTracking(); moving = false; continue }
                    val pan = event.calculatePan()
                    if (!moving && pressed.size == 1 &&
                        (pressed[0].position - pressed[0].previousPosition).getDistance() == 0f) continue
                    if (pressed.size > 1) {
                        velocity.resetTracking()
                        zoom.zoomTo(zoom.scale * event.calculateZoom(), event.calculateCentroid(useCurrent = false))
                    } else velocity.addPointerInputChange(pressed[0])
                    moving = true
                    zoom.pan(pan)
                    event.changes.forEach { it.consume() }
                }
                settledScale = zoom.scale
                if (moving && zoom.scale > 1f) {
                    val speed = velocity.calculateVelocity()
                    motion = scope.launch { fling(zoom, Offset(speed.x, speed.y)) }
                }
            }
        }
        .pointerInput(document) {
            detectTapGestures(onDoubleTap = { at ->
                val target = if (zoom.scale > 1f) 1f else DOUBLE_TAP_ZOOM
                motion = scope.launch {
                    animate(zoom.scale, target) { value, _ -> zoom.zoomTo(value, at) }
                    settledScale = zoom.scale
                }
            })
        }) {
        val width = constraints.maxWidth
        SideEffect { zoom.viewport = IntSize(width, constraints.maxHeight) }
        LazyColumn(state = list, contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp),
            modifier = Modifier.fillMaxSize().graphicsLayer {
                transformOrigin = TransformOrigin(0f, 0f)
                scaleX = zoom.scale; scaleY = zoom.scale
                translationX = zoom.offset.x; translationY = zoom.offset.y
            }) {
            items(document.pages.size) { index ->
                val onScreen by remember(index) { derivedStateOf { isOnScreen(list, zoom, index) } }
                PdfPage(document, index, if (onScreen) (width * settledScale).roundToInt() else width)
            }
        }
    }
}

/** Whether any of a page shows through the zoomed window; its neighbours in the list needn't be sharp. */
private fun isOnScreen(list: LazyListState, zoom: PdfZoom, index: Int): Boolean {
    val item = list.layoutInfo.visibleItemsInfo.firstOrNull { it.index == index } ?: return false
    return item.offset + item.size > zoom.listY(0f) && item.offset < zoom.listY(zoom.viewport.height.toFloat())
}

private suspend fun fling(zoom: PdfZoom, velocity: Offset) {
    val speed = velocity.getDistance()
    if (speed < 50f) return
    val direction = velocity / speed
    var travelled = 0f
    AnimationState(0f, speed).animateDecay(exponentialDecay()) {
        zoom.pan(direction * (value - travelled))
        travelled = value
    }
}

@Composable
private fun PdfPage(document: PdfDocument, index: Int, width: Int) {
    val size = document.pages[index]
    val label = stringResource(R.string.pdf_page, index + 1, document.pages.size)
    var bitmap by remember(document, index) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(document, index, width) { document.render(index, width)?.let { bitmap = it } }
    Box(Modifier.fillMaxWidth().aspectRatio(size.width.toFloat() / size.height).background(Color.White)
        .border(1.dp, suzentHairline).semantics { contentDescription = label }) {
        bitmap?.let { Image(it.asImageBitmap(), null, Modifier.fillMaxSize(), contentScale = ContentScale.FillBounds) }
    }
}
