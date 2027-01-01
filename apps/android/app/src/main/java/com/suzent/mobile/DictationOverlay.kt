package com.suzent.mobile

import android.os.SystemClock
import androidx.activity.compose.BackHandler
import androidx.compose.animation.animateColorAsState
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.border
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.draw.shadow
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
    val colors = MaterialTheme.colorScheme
    val accent by animateColorAsState(if (hold.armed) colors.error else colors.onSurface, label = "dictation")
    val listening = session.status == R.string.dictate_local || session.status == R.string.dictate_listen
    val status = if (listening) session.status else R.string.dictate_title
    BoxWithConstraints(Modifier.fillMaxSize().background(Color.Black.copy(alpha = .38f))
        .pointerInput(Unit) {
            // The original pointer stays captured by the mic. Block new touches underneath.
            awaitPointerEventScope { while (true) awaitPointerEvent().changes.forEach { it.consume() } }
        }.safeDrawingPadding(), contentAlignment = Alignment.BottomCenter) {
        val transcriptLimit = maxHeight * .55f
        val compact = maxHeight < 440.dp
        val gap = if (compact) 8.dp else 20.dp
        val shape = RoundedCornerShape(MobileRadius.card)
        Column(Modifier.widthIn(max = 600.dp).fillMaxWidth().padding(horizontal = 12.dp, vertical = 10.dp)
            .shadow(6.dp, shape).background(colors.surface, shape)
            .border(1.dp, if (hold.armed) accent else suzentHairline, shape)
            .padding(horizontal = 20.dp, vertical = gap), verticalArrangement = Arrangement.spacedBy(gap)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(painterResource(R.drawable.ic_dictate), null, Modifier.size(18.dp), tint = accent)
                Text(stringResource(status), Modifier.weight(1f).padding(horizontal = 8.dp), color = colors.onSurfaceVariant,
                    fontSize = 14.sp, fontWeight = FontWeight.Medium)
                DictationClock(session)
            }
            val scroll = rememberScrollState()
            LaunchedEffect(scroll.maxValue) { scroll.scrollTo(scroll.maxValue) }
            Box(Modifier.weight(1f, fill = false).fillMaxWidth()
                .heightIn(min = if (compact) 32.dp else 94.dp, max = transcriptLimit).verticalScroll(scroll)) {
                Text(session.text.ifBlank { stringResource(if (listening) R.string.dictate_placeholder else session.status) },
                    color = if (session.text.isBlank() || hold.armed) colors.onSurfaceVariant else colors.onSurface,
                    fontSize = if (compact) 20.sp else 24.sp, lineHeight = if (compact) 28.sp else 34.sp,
                    fontWeight = FontWeight.Medium)
            }
            Column(Modifier.fillMaxWidth().background(accent.copy(alpha = if (hold.armed) .1f else .05f),
                RoundedCornerShape(MobileRadius.control)).padding(vertical = if (compact) 6.dp else 14.dp),
                horizontalAlignment = Alignment.CenterHorizontally) {
                Text(stringResource(if (hold.armed) R.string.dictate_cancel_release else R.string.dictate_release),
                    fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = accent)
                Row(Modifier.padding(top = 3.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(painterResource(R.drawable.ic_chevron_down), null,
                        Modifier.size(16.dp).rotate(if (hold.armed) 0f else 180f), tint = colors.onSurfaceVariant)
                    Spacer(Modifier.width(4.dp))
                    Text(stringResource(if (hold.armed) R.string.dictate_back else R.string.dictate_slide),
                        fontSize = 14.sp, color = colors.onSurfaceVariant)
                }
                DictationMeter(session, accent, Modifier.fillMaxWidth().padding(top = gap).height(if (compact) 22.dp else 42.dp))
            }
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
        fontFamily = FontFamily.Monospace, fontSize = 15.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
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
