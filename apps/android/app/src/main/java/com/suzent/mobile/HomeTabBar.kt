package com.suzent.mobile

import android.animation.ValueAnimator
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.AnimationSpec
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.animation.core.snap
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.IntOffset
import kotlin.math.roundToInt
import kotlinx.coroutines.launch
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.runtime.withFrameNanos
import androidx.compose.runtime.setValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.foundation.background
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt

internal enum class HomeTab(val label: Int) {
    CHATS(R.string.tab_chats),
    INBOX(R.string.mailbox_title),
    FILES(R.string.tab_files),
    SETTINGS(R.string.tab_me)
}

private val PillWidth = 64.dp
private val PillHeight = 44.dp

/**
 * Icon-only bottom bar: a soft pill slides to the chosen tab and that tab's glyph plays once. Dragging along
 * the bar carries the pill under the finger, switching pages as it crosses each tab, and letting go settles it
 * on the nearest tab.
 */
@Composable
internal fun HomeTabBar(tab: HomeTab, select: (HomeTab) -> Unit, unread: Int) {
    val reduceMotion = remember { !ValueAnimator.areAnimatorsEnabled() }
    val settle: AnimationSpec<Float> = if (reduceMotion) snap() else spring(dampingRatio = 0.82f, stiffness = Spring.StiffnessMediumLow)
    val follow: AnimationSpec<Float> = if (reduceMotion) snap() else spring(dampingRatio = 0.86f, stiffness = Spring.StiffnessHigh)
    val current by rememberUpdatedState(tab)
    val choose by rememberUpdatedState(select)
    val position = remember { Animatable(tab.ordinal.toFloat()) }
    var dragging by remember { mutableStateOf(false) }
    val lift by animateFloatAsState(if (dragging && !reduceMotion) 1.08f else 1f,
        spring(dampingRatio = 0.7f, stiffness = Spring.StiffnessMedium), label = "tabLift")
    LaunchedEffect(tab) { if (!dragging) position.animateTo(tab.ordinal.toFloat(), settle) }
    val last = HomeTab.entries.lastIndex
    val hovered = if (dragging) HomeTab.entries[position.targetValue.roundToInt().coerceIn(0, last)] else tab
    val view = LocalView.current
    LaunchedEffect(hovered) { if (dragging) view.suzentHaptic(SuzentHaptic.Tick) }
    val scope = rememberCoroutineScope()
    val pill = MaterialTheme.colorScheme.onSurface.copy(alpha = 0.09f)
    Box(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background).navigationBarsPadding(),
        contentAlignment = Alignment.Center) {
        BoxWithConstraints(Modifier.widthIn(max = 440.dp).fillMaxWidth().padding(start = 24.dp, end = 24.dp, top = 6.dp, bottom = 2.dp)) {
            val itemWidth = maxWidth / HomeTab.entries.size
            val slot = with(LocalDensity.current) { itemWidth.toPx() }
            fun under(x: Float) = (x / slot - 0.5f).coerceIn(0f, last.toFloat())
            Box(Modifier.offset { IntOffset((slot * position.value + (slot - PillWidth.toPx()) / 2).roundToInt(), 2.dp.roundToPx()) }
                .size(PillWidth, PillHeight).graphicsLayer { scaleX = lift; scaleY = lift }
                .background(pill, RoundedCornerShape(50)))
            Row(Modifier.fillMaxWidth().selectableGroup().pointerInput(slot) {
                detectHorizontalDragGestures(
                    onDragStart = { start ->
                        dragging = true
                        scope.launch { position.animateTo(under(start.x), follow) }
                    },
                    onHorizontalDrag = { change, _ ->
                        change.consume()
                        val x = under(change.position.x)
                        scope.launch { position.animateTo(x, follow) }
                        // The page follows the pill, so what is under the finger is already showing when it lets go.
                        val crossed = HomeTab.entries[x.roundToInt()]
                        if (crossed != current) choose(crossed)
                    },
                    onDragEnd = {
                        val landing = HomeTab.entries[position.targetValue.roundToInt().coerceIn(0, last)]
                        dragging = false
                        scope.launch { position.animateTo(landing.ordinal.toFloat(), settle) }
                        if (landing != current) choose(landing)
                    },
                    onDragCancel = {
                        dragging = false
                        scope.launch { position.animateTo(current.ordinal.toFloat(), settle) }
                    })
            }) {
                HomeTab.entries.forEach { item ->
                    val selected = item == tab
                    val label = stringResource(item.label)
                    val press = remember { MutableInteractionSource() }
                    val pressed by press.collectIsPressedAsState()
                    // Presses the icon in slightly, so a tap registers before the tab's own motion plays.
                    val pressScale by animateFloatAsState(if (pressed && !reduceMotion) 0.9f else 1f,
                        spring(dampingRatio = 0.7f, stiffness = Spring.StiffnessMedium), label = "tabPress")
                    Box(Modifier.weight(1f).height(48.dp)
                        .selectable(selected, role = Role.Tab, indication = null,
                            interactionSource = press) { select(item) }
                        .semantics { contentDescription = label },
                        contentAlignment = Alignment.Center) {
                        Box(Modifier.graphicsLayer { scaleX = pressScale; scaleY = pressScale }) {
                            HomeTabIcon(item, selected, reduceMotion,
                                if (item == hovered) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant)
                            if (item == HomeTab.INBOX && unread > 0)
                                SuzentCountBadge(unread, Modifier.align(Alignment.TopStart).offset(x = 12.5.dp, y = (-7.5).dp),
                                    ring = MaterialTheme.colorScheme.background)
                        }
                    }
                }
            }
        }
    }
}

private const val IconMargin = 6f
private const val MotionLength = 1.6f

@Composable
private fun HomeTabIcon(tab: HomeTab, selected: Boolean, reduceMotion: Boolean, color: Color) {
    var t by remember { mutableFloatStateOf(Float.POSITIVE_INFINITY) }
    var shown by remember { mutableStateOf(false) }
    LaunchedEffect(selected) {
        // The tab that is already selected when the bar first appears rests instead of playing.
        val first = !shown
        shown = true
        if (!selected || first || reduceMotion) return@LaunchedEffect
        val begin = withFrameNanos { it }
        do {
            val now = withFrameNanos { it }
            t = (now - begin) / 1_000_000_000f
        } while (t < MotionLength)
        t = Float.POSITIVE_INFINITY
    }
    Box(Modifier.size(24.dp), contentAlignment = Alignment.Center) {
        // The canvas leaves a margin around the 24dp icon so parts can swing past its edge mid-motion, and draws
        // offscreen so the cut-outs where parts overlap clear only this glyph's strokes, not the bar behind it.
        Canvas(Modifier.requiredSize((24f + 2 * IconMargin).dp).graphicsLayer(compositingStrategy = CompositingStrategy.Offscreen)) {
            scale(size.width / (24f + 2 * IconMargin), pivot = Offset.Zero) {
                translate(IconMargin, IconMargin) {
                    val now = t
                    when (tab) {
                        HomeTab.CHATS -> chats(now, color)
                        HomeTab.INBOX -> inbox(now, color)
                        HomeTab.FILES -> files(now, color)
                        HomeTab.SETTINGS -> planet(now, color)
                    }
                }
            }
        }
    }
}

private fun DrawScope.line(path: Path, color: Color, width: Float = 1.8f) =
    drawPath(path, color, style = Stroke(width = width, cap = StrokeCap.Round, join = StrokeJoin.Round))

/** Clears what is already drawn under [path], so an overlapping part cuts out the strokes beneath it. */
private fun DrawScope.knockout(path: Path) = drawPath(path, Color.Black, blendMode = BlendMode.Clear)

private fun DrawScope.chats(t: Float, color: Color) {
    withTransform({ scale(gather(t, 0.78f, 0.09f, 20f, 0.4f), pivot = Offset(4.4f, 15.5f)) }) {
        line(bubble(2f, 3f, 13f, 9.5f, tailRight = false), color)
        val typed = inOut((t - 0.05f) / 0.25f)
        if (typed > 0f) line(Path().apply {
            moveTo(5.5f, 6.7f); lineTo(5.5f + 6f * typed, 6.7f)
            moveTo(5.5f, 9.3f); lineTo(5.5f + 3f * typed, 9.3f)
        }, color, 1.6f)
    }
    // The reply answers a beat after the first bubble, then its dots appear one by one.
    withTransform({ scale(gather(t - 0.13f, 0.68f, 0.09f, 20f, 0.4f), pivot = Offset(19.6f, 21.5f)) }) {
        val reply = bubble(9f, 10f, 13f, 8.5f, tailRight = true)
        knockout(reply)
        line(reply, color)
        listOf(12.3f, 15.5f, 18.7f).forEachIndexed { i, x ->
            val r = 1.1f * clamp(settle(t - 0.3f - i * 0.07f, 0f, 1f, 26f, 0.4f))
            if (r > 0f) drawCircle(color, radius = r, center = Offset(x, 14.25f))
        }
    }
}

private fun DrawScope.inbox(t: Float, color: Color) {
    line(Path().apply { moveTo(3f, 13.5f); lineTo(5.2f, 9.5f); lineTo(18.8f, 9.5f); lineTo(21f, 13.5f) }, color)
    // The letter tips in from above and settles into the tray, behind its front wall.
    withTransform({
        translate(0f, settle(t, -9f, 0f, 15f, 0.55f))
        rotate(settle(t, -28f, 0f, 13f, 0.42f), pivot = Offset(12f, 14.5f))
    }) {
        val envelope = Path().apply { addRect(Rect(7f, 6f, 17f, 14.5f)) }
        knockout(envelope)
        line(envelope, color)
        line(Path().apply { moveTo(7f, 6f); lineTo(12f, 9.6f); lineTo(17f, 6f) }, color)
    }
    val wall = Path().apply {
        moveTo(3f, 13.5f); lineTo(8.2f, 13.5f); lineTo(9.6f, 16.2f); lineTo(14.4f, 16.2f); lineTo(15.8f, 13.5f)
        lineTo(21f, 13.5f); lineTo(21f, 19f); quadraticTo(21f, 21f, 19f, 21f)
        lineTo(5f, 21f); quadraticTo(3f, 21f, 3f, 19f); close()
    }
    knockout(wall)
    line(wall, color)
}

private fun DrawScope.files(t: Float, color: Color) {
    val fan = gather(t, 0.3f, 0.1f, 20f, 0.4f)
    rotate(-9f * fan, pivot = Offset(9.5f, 18.5f)) {
        line(Path().apply { addRoundRect(RoundRect(Rect(4.5f, 4.5f, 14.5f, 18.5f), CornerRadius(1.8f))) }, color)
    }
    withTransform({
        translate(0f, kick(t, -3f, 15f, 0.35f))
        rotate(6f * fan, pivot = Offset(14.5f, 19.5f))
    }) {
        val card = Path().apply { addRoundRect(RoundRect(Rect(9.5f, 5.5f, 19.5f, 19.5f), CornerRadius(1.8f))) }
        knockout(card)
        line(card, color)
        line(Path().apply {
            listOf(10.2f to 4.4f, 13.1f to 4.4f, 16f to 2.4f).forEach { (y, w) -> moveTo(12.3f, y); lineTo(12.3f + w, y) }
        }, color, 1.5f)
    }
}

private fun DrawScope.planet(t: Float, color: Color) {
    val center = Offset(12f, 12f)
    // The moon rests up and to the right; the planet hides it while it passes behind.
    val angle = Math.toRadians(-22.0 + 360.0 * inOut(t / 0.8f))
    val moon = Offset(12f + 10.5f * cos(angle).toFloat(), 12f + 3f * sin(angle).toFloat())
    val behind = sin(angle) < 0
    fun DrawScope.drawMoon() {
        drawCircle(Color.Black, radius = 2.7f, center = moon, blendMode = BlendMode.Clear)
        drawCircle(color, radius = 2f, center = moon)
    }
    rotate(-20f, pivot = center) {
        drawOval(color, Offset(1.5f, 9f), Size(21f, 6f), style = Stroke(1.5f))
        if (behind) drawMoon()
    }
    withTransform({ scale(gather(t, 0.86f, 0.08f, 20f, 0.4f), pivot = center) }) {
        drawCircle(Color.Black, radius = 5.8f, center = center, blendMode = BlendMode.Clear)
        drawCircle(color, radius = 5.8f, center = center, style = Stroke(1.8f))
    }
    // The near half of the ring crosses in front of the planet, with a gap cut either side of it.
    rotate(-20f, pivot = center) {
        val near = Path().apply {
            for (step in 0..24) {
                val a = Math.PI * (1 - step / 24.0)
                val x = 12f + 10.5f * cos(a).toFloat()
                val y = 12f + 3f * sin(a).toFloat()
                if (step == 0) moveTo(x, y) else lineTo(x, y)
            }
        }
        drawPath(near, Color.Black, style = Stroke(3.2f, cap = StrokeCap.Butt), blendMode = BlendMode.Clear)
        line(near, color, 1.5f)
        if (!behind) drawMoon()
    }
}

private fun bubble(x: Float, y: Float, w: Float, h: Float, tailRight: Boolean): Path = Path().apply {
    val r = 3f
    moveTo(x + r, y); lineTo(x + w - r, y); quadraticTo(x + w, y, x + w, y + r)
    lineTo(x + w, y + h - r); quadraticTo(x + w, y + h, x + w - r, y + h)
    if (tailRight) {
        lineTo(x + w - r + 0.6f, y + h + 3f); lineTo(x + w - r - 3.4f, y + h)
    } else {
        lineTo(x + r + 3.4f, y + h); lineTo(x + r - 0.6f, y + h + 3f)
    }
    lineTo(x + r, y + h); quadraticTo(x, y + h, x, y + h - r)
    lineTo(x, y + r); quadraticTo(x, y, x + r, y); close()
}

/** A damped spring from [from] to [to], [t] seconds after release. */
private fun settle(t: Float, from: Float, to: Float, w: Float, z: Float): Float = when {
    t < 0f -> from
    t.isInfinite() -> to
    else -> to + (from - to) * exp(-z * w * t) * cos(w * sqrt(1 - z * z) * t)
}

/** Eases from rest to [pulled] over [d] seconds, then springs back to 1 past rest. */
private fun gather(t: Float, pulled: Float, d: Float, w: Float, z: Float): Float = when {
    t < 0f -> 1f
    t < d -> 1f + (pulled - 1f) * sin(t / d * PI.toFloat() / 2)
    else -> settle(t - d, pulled, 1f, w, z)
}

/** A push that swings out to about [a] and dies back to zero. */
private fun kick(t: Float, a: Float, w: Float, z: Float): Float =
    if (t < 0f || t.isInfinite()) 0f else a * exp(-z * w * t) * sin(w * sqrt(1 - z * z) * t)

private fun inOut(x: Float): Float {
    val c = clamp(x)
    return if (c < 0.5f) 2 * c * c else 1 - (-2 * c + 2).pow(2) / 2
}

private fun clamp(x: Float): Float = x.coerceIn(0f, 1f)
