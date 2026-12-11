package com.suzent.mobile

import android.animation.ValueAnimator
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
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
import kotlin.math.cos
import kotlin.math.sin

internal enum class HomeTab(val label: Int) {
    CHATS(R.string.tab_chats),
    INBOX(R.string.mailbox_title),
    FILES(R.string.tab_files),
    SETTINGS(R.string.tab_me)
}

private val PillWidth = 64.dp
private val PillHeight = 44.dp

/** Icon-only bottom bar: a soft pill slides to the chosen tab and that tab's glyph plays once. */
@Composable
internal fun HomeTabBar(tab: HomeTab, select: (HomeTab) -> Unit, unread: Int) {
    val reduceMotion = remember { !ValueAnimator.areAnimatorsEnabled() }
    val position by animateFloatAsState(tab.ordinal.toFloat(),
        if (reduceMotion) tween(0) else spring(dampingRatio = 0.82f, stiffness = Spring.StiffnessMediumLow), label = "tabPill")
    val pill = MaterialTheme.colorScheme.onSurface.copy(alpha = 0.09f)
    Box(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background).navigationBarsPadding(),
        contentAlignment = Alignment.Center) {
        BoxWithConstraints(Modifier.widthIn(max = 440.dp).fillMaxWidth().padding(start = 24.dp, end = 24.dp, top = 6.dp, bottom = 2.dp)) {
            val itemWidth = maxWidth / HomeTab.entries.size
            Box(Modifier.offset(x = itemWidth * position + (itemWidth - PillWidth) / 2, y = 2.dp)
                .size(PillWidth, PillHeight).background(pill, RoundedCornerShape(50)))
            Row(Modifier.fillMaxWidth().selectableGroup()) {
                HomeTab.entries.forEach { item ->
                    val selected = item == tab
                    val label = stringResource(item.label)
                    Box(Modifier.weight(1f).height(48.dp)
                        .selectable(selected, role = Role.Tab, indication = null,
                            interactionSource = null) { select(item) }
                        .semantics { contentDescription = label },
                        contentAlignment = Alignment.Center) {
                        Box {
                            HomeTabIcon(item, selected, reduceMotion,
                                if (selected) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant)
                            if (item == HomeTab.INBOX && unread > 0)
                                SuzentCountBadge(unread, Modifier.align(Alignment.TopStart).offset(x = 14.dp, y = (-6).dp))
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun HomeTabIcon(tab: HomeTab, selected: Boolean, reduceMotion: Boolean, color: Color) {
    val play = remember { Animatable(1f) }
    LaunchedEffect(selected) {
        if (!selected || reduceMotion || play.isRunning) return@LaunchedEffect
        play.snapTo(0f)
        play.animateTo(1f, if (tab == HomeTab.SETTINGS) tween(800, easing = FastOutSlowInEasing)
            else spring(dampingRatio = 0.5f, stiffness = Spring.StiffnessMediumLow))
    }
    // Offscreen so the cut-outs where parts overlap clear only this glyph's strokes, not the bar behind it.
    Canvas(Modifier.size(24.dp).graphicsLayer(compositingStrategy = CompositingStrategy.Offscreen)) {
        val p = play.value
        scale(size.width / 24f, pivot = Offset.Zero) {
            val line = Stroke(width = if (selected) 2f else 1.7f, cap = StrokeCap.Round, join = StrokeJoin.Round)
            when (tab) {
                HomeTab.CHATS -> chats(p, color, line)
                HomeTab.INBOX -> inbox(p, color, line)
                HomeTab.FILES -> files(p, color, line)
                HomeTab.SETTINGS -> orbit(p, color, line)
            }
        }
    }
}

private fun DrawScope.knockout(path: Path) = drawPath(path, Color.Black, blendMode = BlendMode.Clear)

private fun DrawScope.chats(p: Float, color: Color, line: Stroke) {
    drawPath(bubble(Rect(2f, 3.5f, 16f, 14.5f), tailLeft = true), color, style = line)
    val pop = 0.2f + 0.8f * p
    withTransform({ scale(pop, pop, pivot = Offset(22f, 20f)) }) {
        val front = bubble(Rect(9f, 10f, 22f, 20f), tailLeft = false)
        knockout(front)
        drawPath(front, color, style = line)
        for (dx in listOf(-4f, 0f, 4f)) drawCircle(color, radius = 1f, center = Offset(15.5f + dx, 14f))
    }
}

private fun DrawScope.inbox(p: Float, color: Color, line: Stroke) {
    val drop = -8f * (1f - p)
    if (drop >= -6f) {
        val r = Rect(7f, 3.5f + drop, 17f, 10.5f + drop)
        knockout(Path().apply { addRect(r) })
        drawPath(Path().apply {
            addRect(r)
            moveTo(r.left, r.top); lineTo(r.center.x, r.center.y); lineTo(r.right, r.top)
        }, color, style = line)
    }
    drawPath(tray(Rect(3f, 11f, 21f, 21f)), color, style = line)
}

private fun DrawScope.files(p: Float, color: Color, line: Stroke) {
    rotate(-9f * p, pivot = Offset(9.5f, 18.5f)) {
        drawRoundRect(color, Offset(4.5f, 4.5f), Size(10f, 14f), CornerRadius(1.5f), style = line)
    }
    rotate(6f * p, pivot = Offset(14.5f, 19.5f)) {
        val card = Path().apply { addRoundRect(RoundRect(Rect(9.5f, 5.5f, 19.5f, 19.5f), CornerRadius(1.5f))) }
        knockout(card)
        drawPath(card, color, style = line)
        listOf(9.5f to 5f, 13.4f to 5f, 17.3f to 3f).forEach { (y, w) ->
            drawRoundRect(color, Offset(12f, y), Size(w, 1.4f), CornerRadius(0.7f))
        }
    }
}

private fun DrawScope.orbit(p: Float, color: Color, line: Stroke) {
    val center = Offset(12f, 12f)
    // The moon rests up and to the right of the planet so it never sits clipped at the ring's tip.
    val angle = Math.toRadians(-35.0 + 360.0 * p)
    rotate(-20f, pivot = center) {
        drawOval(color.copy(alpha = color.alpha * 0.55f), Offset(1.5f, 8f), Size(21f, 8f), style = Stroke(1.1f))
    }
    drawCircle(Color.Black, radius = 5f, center = center, blendMode = BlendMode.Clear)
    drawCircle(color, radius = 5f, center = center, style = line)
    rotate(-20f, pivot = center) {
        drawCircle(color, radius = 1.8f, center = Offset(12f + 10.5f * cos(angle).toFloat(), 12f + 4f * sin(angle).toFloat()))
    }
}

private fun bubble(r: Rect, tailLeft: Boolean): Path = Path().apply {
    val baseY = r.top + r.height * 0.8f
    addRoundRect(RoundRect(Rect(r.left, r.top, r.right, baseY), CornerRadius(2.5f)))
    val x = if (tailLeft) r.left + r.width * 0.25f else r.right - r.width * 0.25f
    moveTo(x - 2f, baseY)
    lineTo(if (tailLeft) x - 1.5f else x + 1.5f, r.bottom)
    lineTo(x + if (tailLeft) 2f else -2f, baseY)
}

private fun tray(r: Rect): Path = Path().apply {
    val lip = r.top + r.height * 0.4f
    val well = r.top + r.height * 0.65f
    moveTo(r.left + 2f, r.top); lineTo(r.left, lip); lineTo(r.left, r.bottom)
    lineTo(r.right, r.bottom); lineTo(r.right, lip); lineTo(r.right - 2f, r.top)
    moveTo(r.left, lip); lineTo(r.left + r.width * 0.3f, lip); lineTo(r.left + r.width * 0.38f, well)
    lineTo(r.right - r.width * 0.38f, well); lineTo(r.right - r.width * 0.3f, lip); lineTo(r.right, lip)
}

/** Everything the agent made or sent, across conversations. */
@Composable
internal fun FilesTabView() {
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        TabTitle(stringResource(R.string.tab_files), subtleDivider = true)
        Column(Modifier.fillMaxSize().padding(horizontal = 40.dp), horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(10.dp, Alignment.CenterVertically)) {
            Icon(painterResource(R.drawable.ic_tool_document_text), contentDescription = null, modifier = Modifier.size(36.dp),
                tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.75f))
            Text(stringResource(R.string.files_empty_title), fontSize = 18.sp, fontWeight = FontWeight.Bold)
            Text(stringResource(R.string.files_empty_body), color = MaterialTheme.colorScheme.onSurfaceVariant,
                fontSize = PresentationTokens.typeCaption.sp, textAlign = TextAlign.Center)
        }
    }
}
