package com.suzent.mobile

import android.os.SystemClock
import androidx.activity.compose.BackHandler
import androidx.compose.animation.animateColorAsState
import androidx.compose.foundation.Canvas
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
    val session = hold.current ?: return
    if (session.finishing) return
    BackHandler { hold.cancel() }
    val accent by animateColorAsState(if (hold.armed) Color(0xFFFF8078) else Color(0xFFFFDC62), label = "dictation")
    val background by animateColorAsState(if (hold.armed) Color(0xFF35191D) else Color(0xFF17181B), label = "backdrop")
    val listening = session.status == R.string.dictate_local || session.status == R.string.dictate_listen
    val status = if (listening) session.status else R.string.dictate_title
    BoxWithConstraints(Modifier.fillMaxSize().background(background)
        .pointerInput(Unit) {
            // The original pointer stays captured by the mic. Block new touches underneath.
            awaitPointerEventScope { while (true) awaitPointerEvent().changes.forEach { it.consume() } }
        }.safeDrawingPadding(), contentAlignment = Alignment.Center) {
        val compact = maxHeight < 440.dp
        val padding = if (compact) 12.dp else 28.dp
        Column(Modifier.widthIn(max = 680.dp).fillMaxSize().padding(horizontal = 28.dp, vertical = padding)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(painterResource(R.drawable.ic_dictate), null, Modifier.size(21.dp), tint = accent)
                Text(stringResource(status), Modifier.weight(1f).padding(horizontal = 10.dp), color = accent,
                    fontSize = 15.sp, fontWeight = FontWeight.Medium)
                DictationClock(session)
            }
            val scroll = rememberScrollState()
            LaunchedEffect(scroll.maxValue) { scroll.scrollTo(scroll.maxValue) }
            Box(Modifier.weight(1f).fillMaxWidth().padding(vertical = padding).verticalScroll(scroll)) {
                Text(session.text.ifBlank { stringResource(if (listening) R.string.dictate_placeholder else session.status) },
                    color = Color.White.copy(alpha = if (session.text.isBlank()) .45f else if (hold.armed) .62f else 1f),
                    fontSize = if (compact) 22.sp else 28.sp, lineHeight = if (compact) 31.sp else 41.sp,
                    fontWeight = FontWeight.Medium)
            }
            DictationMeter(session, accent, Modifier.fillMaxWidth().height(if (compact) 36.dp else 72.dp))
            Text(stringResource(when {
                hold.armed -> R.string.dictate_cancel_release
                else -> R.string.dictate_release
            }), Modifier.align(Alignment.CenterHorizontally).padding(top = padding),
                fontSize = 19.sp, fontWeight = FontWeight.SemiBold, color = if (hold.armed) accent else Color.White)
            Text(stringResource(if (hold.armed) R.string.dictate_back else R.string.dictate_slide),
                Modifier.align(Alignment.CenterHorizontally).padding(top = 6.dp), fontSize = 14.sp, color = Color.White.copy(alpha = .7f))
        }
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
        fontFamily = FontFamily.Monospace, fontSize = 15.sp, color = Color.White)
}

@Composable
private fun DictationMeter(session: Dictation, accent: Color, modifier: Modifier) {
    val levels = remember(session) { mutableStateListOf<Float>() }
    LaunchedEffect(session) {
        while (true) {
            if (levels.size == 43) levels.removeAt(0)
            levels.add(session.level)
            delay(70)
        }
    }
    Canvas(modifier) {
        val step = minOf(size.width / 43, 8.dp.toPx())
        repeat(43) { index ->
            val level = levels.getOrNull(index + levels.size - 43) ?: 0f
            val x = center.x + (index - 21) * step
            val h = maxOf(1.dp.toPx(), level * size.height * .44f)
            drawLine(accent.copy(alpha = .4f + level * .6f), Offset(x, center.y - h), Offset(x, center.y + h),
                strokeWidth = step * .52f, cap = StrokeCap.Round)
        }
    }
}
