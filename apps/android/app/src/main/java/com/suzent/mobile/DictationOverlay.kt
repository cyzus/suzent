package com.suzent.mobile

import android.os.SystemClock
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.border
import androidx.compose.material3.MaterialTheme
import androidx.compose.animation.*
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.graphics.Path
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import java.util.Locale

@Composable
internal fun DictationOverlay(hold: HoldDictation) {
    val visible = hold.current?.finishing == false
    if (visible) BackHandler { hold.cancel() }
    AnimatedVisibility(visible, enter = fadeIn(tween(170)), exit = fadeOut(tween(130))) {
        // Keep the last session drawn while the microphone is already off.
        val previous = remember { hold.current }
        val session = hold.current ?: previous ?: return@AnimatedVisibility
        val dark = MaterialTheme.colorScheme.background.luminance() < .5f
        val paper = Color(if (dark) 0xFF18181B else 0xFFF6F6F7)
        val ink = Color(if (dark) 0xFFE4E4E7 else 0xFF303035)
        val muted = Color(if (dark) 0xFFB8B8BF else 0xFF68686F)
        val selected = Color(if (dark) 0xFF414148 else 0xFFDCDCE0)
        val action = hold.action
        val listening = session.status == R.string.dictate_local || session.status == R.string.dictate_listen
        BoxWithConstraints(Modifier.fillMaxSize().background(paper.copy(alpha = .98f))
            .pointerInput(Unit) {
                awaitPointerEventScope { while (true) awaitPointerEvent().changes.forEach { it.consume() } }
            }.windowInsetsPadding(WindowInsets.systemBars), contentAlignment = Alignment.BottomCenter) {
            val compact = maxHeight < 440.dp
            val base = if (compact) 74.dp else 116.dp
            val row = if (compact) 60.dp else 92.dp
            Column(Modifier.widthIn(max = 600.dp).fillMaxSize().padding(horizontal = 24.dp)
                .padding(bottom = base + row + 12.dp)
                .animateEnterExit(enter = slideInVertically(tween(190)) { it / 30 },
                    exit = slideOutVertically(tween(130)) { it / 40 }),
                horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(painterResource(R.drawable.greeting_cube), null, Modifier.size(32.dp),
                        tint = if (dark) ink else Color.Unspecified)
                    Spacer(Modifier.width(6.dp))
                    DictationClock(session)
                }
                Spacer(Modifier.height(if (compact) 4.dp else 18.dp))
                val scroll = rememberScrollState()
                LaunchedEffect(scroll.maxValue) { scroll.animateScrollTo(scroll.maxValue, tween(110)) }
                Box(Modifier.weight(1f, fill = false).fillMaxWidth()
                    .heightIn(min = if (compact) 48.dp else 140.dp).verticalScroll(scroll)) {
                    Text(session.text.ifBlank { stringResource(if (listening) R.string.dictate_placeholder else session.status) },
                        color = if (session.text.isBlank()) muted else ink,
                        fontSize = if (compact) 19.sp else 24.sp, lineHeight = if (compact) 26.sp else 36.sp,
                        fontWeight = FontWeight.Medium)
                }
            }
            Row(Modifier.widthIn(max = 480.dp).fillMaxWidth().padding(bottom = base)
                .height(row).padding(horizontal = maxWidth.coerceAtMost(480.dp) * .10f)
                .animateEnterExit(enter = scaleIn(tween(175), initialScale = .94f), exit = scaleOut(tween(125), targetScale = .96f)),
                verticalAlignment = Alignment.CenterVertically) {
                DictationTarget(false, action == DictationAction.CANCEL, compact, dark, ink, selected)
                DictationMeter(session, muted, Modifier.weight(1f).padding(horizontal = 12.dp).height(36.dp))
                DictationTarget(true, action == DictationAction.EDIT, compact, dark, ink, selected)
            }
            val fill by animateColorAsState(if (action == DictationAction.SEND) selected else
                Color(if (dark) 0xFF29292E else 0xFFFFFFFF), tween(130), label = "send surface")
            Box(Modifier.fillMaxWidth().height(base)
                .animateEnterExit(enter = slideInVertically(tween(190)) { it / 3 },
                    exit = slideOutVertically(tween(130)) { it / 3 }), contentAlignment = Alignment.TopCenter) {
                Canvas(Modifier.matchParentSize()) {
                    drawPath(Path().apply {
                        moveTo(0f, size.height * .26f)
                        quadraticTo(center.x, -size.height * .22f, size.width, size.height * .26f)
                        lineTo(size.width, size.height)
                        lineTo(0f, size.height)
                        close()
                    }, fill)
                }
                val label = when (action) {
                    DictationAction.SEND -> R.string.dictate_release
                    DictationAction.CANCEL -> R.string.dictate_cancel_release
                    DictationAction.EDIT -> R.string.dictate_edit_release
                }
                Crossfade(label, Modifier.padding(top = base * .22f), tween(110), label = "release action") {
                    Text(stringResource(it), color = ink, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
                }
            }
        }
    }
}

@Composable
private fun DictationTarget(edit: Boolean, active: Boolean, compact: Boolean, dark: Boolean, ink: Color, selected: Color) {
    val scale by animateFloatAsState(if (active) 1.1f else 1f, tween(135), label = "target scale")
    val fill by animateColorAsState(when {
        !active -> Color(if (dark) 0xFF29292E else 0xFFFFFFFF)
        edit -> selected
        else -> Color(if (dark) 0xFF592F34 else 0xFFF9E0DF)
    }, tween(120), label = "target fill")
    val color = if (active && !edit) Color(if (dark) 0xFFFFCECA else 0xFF992C2B) else ink
    Column(Modifier.size(if (compact) 52.dp else 72.dp).scale(scale).background(fill, CircleShape)
        .border(1.dp, suzentHairline, CircleShape), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center) {
        val label = stringResource(if (edit) R.string.dictate_edit else R.string.dictate_cancel)
        Icon(painterResource(if (edit) R.drawable.ic_tool_pencil_square else R.drawable.ic_close),
            if (compact) label else null, Modifier.size(21.dp), tint = color)
        if (!compact) Text(label, color = color, fontSize = 13.sp, maxLines = 1)
    }
}

@Composable
private fun DictationClock(session: Dictation) {
    var seconds by remember(session) { mutableIntStateOf(0) }
    LaunchedEffect(session) {
        val start = SystemClock.elapsedRealtime()
        while (true) {
            delay(1000)
            seconds = ((SystemClock.elapsedRealtime() - start) / 1000).toInt()
        }
    }
    Text(String.format(Locale.ROOT, "%02d:%02d", seconds / 60, seconds % 60),
        fontFamily = FontFamily.Monospace, fontSize = 15.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun DictationMeter(session: Dictation, accent: Color, modifier: Modifier) {
    val levels = remember(session) { mutableStateListOf<Float>() }
    val progress = remember(session) { androidx.compose.animation.core.Animatable(0f) }
    LaunchedEffect(session) {
        while (true) {
            if (levels.size == 20) levels.removeAt(0)
            levels.add(session.level)
            progress.snapTo(0f)
            progress.animateTo(1f, tween(70))
            delay(16)
        }
    }
    Canvas(modifier) {
        val step = minOf(size.width / 19, 8.dp.toPx())
        repeat(19) { index ->
            val sample = index + levels.size - 19
            val before = levels.getOrNull(sample - 1) ?: 0f
            val after = levels.getOrNull(sample) ?: 0f
            val level = before + (after - before) * progress.value
            val x = center.x + (index - 9) * step
            val h = maxOf(1.dp.toPx(), level * size.height * .44f)
            drawLine(accent.copy(alpha = .4f + level * .6f), Offset(x, center.y - h), Offset(x, center.y + h),
                strokeWidth = step * .52f, cap = StrokeCap.Round)
        }
    }
}
