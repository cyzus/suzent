package com.suzent.mobile

import android.graphics.PixelFormat
import android.graphics.drawable.ColorDrawable
import androidx.compose.animation.core.VectorConverter
import androidx.compose.animation.core.animate
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.util.VelocityTracker
import androidx.compose.ui.input.pointer.util.addPointerInputChange
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

/**
 * A full-screen media viewer on black. The [toolbar] stays put while the [content] pages or zooms, and
 * dragging the content up or down puts it away, uncovering the screen behind.
 * [canDrag] is asked as each touch lands, so a zoomed image keeps its own panning.
 */
@Composable
internal fun ImmersiveViewer(close: () -> Unit, canDrag: () -> Boolean, toolbar: @Composable () -> Unit,
    content: @Composable () -> Unit) {
    val scope = rememberCoroutineScope()
    val drag = remember { DismissDrag(scope) }
    val currentClose by rememberUpdatedState(close)
    val currentCanDrag by rememberUpdatedState(canDrag)
    Dialog(onDismissRequest = close, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        val window = (LocalView.current.parent as? DialogWindowProvider)?.window
        val scrim = remember { ColorDrawable(android.graphics.Color.BLACK) }
        SideEffect {
            // An opaque background would otherwise make the window opaque, hiding the screen behind it for good.
            window?.setFormat(PixelFormat.TRANSLUCENT)
            window?.setDimAmount(0f)
            window?.setBackgroundDrawable(scrim)
        }
        LaunchedEffect(scrim) { snapshotFlow { drag.progress }.collect { scrim.alpha = ((1f - it) * 255).roundToInt() } }
        Box(Modifier.fillMaxSize().safeDrawingPadding()) {
            Box(Modifier.fillMaxSize()
                .onSizeChanged { drag.height = it.height }
                .dragToDismiss(drag, { currentCanDrag() }) { currentClose() }
                .graphicsLayer {
                    translationX = drag.offset.x
                    translationY = drag.offset.y
                    scaleX = 1f - .2f * drag.progress
                    scaleY = scaleX
                }) { content() }
            Box(Modifier.graphicsLayer { alpha = (1f - 4f * drag.progress).coerceAtLeast(0f) }) { toolbar() }
        }
    }
}

private class DismissDrag(private val scope: CoroutineScope) {
    var offset by mutableStateOf(Offset.Zero)
        private set
    var height by mutableIntStateOf(0)
    var closing = false
        private set
    private var settling: Job? = null

    /** 0 at rest, 1 once the content is half a screen away. */
    val progress: Float get() = if (height == 0) 0f else (abs(offset.y) / (height / 2f)).coerceAtMost(1f)

    fun moveTo(target: Offset) {
        settling?.cancel()
        offset = target
    }

    fun springBack() {
        settling = scope.launch {
            animate(Offset.VectorConverter, offset, Offset.Zero, animationSpec = spring()) { value, _ -> offset = value }
        }
    }

    fun dismiss(close: () -> Unit) {
        closing = true
        val target = Offset(offset.x, if (offset.y < 0) -height.toFloat() else height.toFloat())
        settling = scope.launch {
            animate(Offset.VectorConverter, offset, target, animationSpec = tween(180)) { value, _ -> offset = value }
            close()
        }
    }
}

/** Reads touches ahead of the content, so once a drag locks vertical the pager and the image no longer see it. */
private fun Modifier.dragToDismiss(drag: DismissDrag, canDrag: () -> Boolean, close: () -> Unit): Modifier =
    pointerInput(drag) {
        awaitEachGesture {
            val down = awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
            if (drag.closing || !canDrag()) return@awaitEachGesture
            val lock = SwipeAxisLock()
            val tracker = VelocityTracker().apply { addPointerInputChange(down) }
            var grabbed = down.position
            while (lock.axis != SwipeAxisLock.Axis.VERTICAL) {
                val event = awaitPointerEvent(PointerEventPass.Initial)
                val change = event.changes.singleOrNull() ?: return@awaitEachGesture
                if (!change.pressed) return@awaitEachGesture
                tracker.addPointerInputChange(change)
                val travel = change.position - down.position
                when (lock.update(travel.x.toDp().value.toDouble(), travel.y.toDp().value.toDouble())) {
                    SwipeAxisLock.Axis.HORIZONTAL -> return@awaitEachGesture
                    SwipeAxisLock.Axis.VERTICAL -> { grabbed = change.position; change.consume() }
                    // The pager, a long press or a video control may claim the touch first.
                    SwipeAxisLock.Axis.UNDECIDED ->
                        if (awaitPointerEvent(PointerEventPass.Final).changes.any { it.isConsumed }) return@awaitEachGesture
                }
            }
            val start = drag.offset
            var cancelled = false
            while (true) {
                val event = awaitPointerEvent(PointerEventPass.Initial)
                val change = event.changes.firstOrNull { it.id == down.id }
                if (change == null || !change.pressed) {
                    cancelled = change == null || change.isConsumed
                    event.changes.forEach { it.consume() }
                    break
                }
                tracker.addPointerInputChange(change)
                drag.moveTo(start + change.position - grabbed)
                event.changes.forEach { it.consume() }
            }
            val travel = drag.offset.y.toDp().value.toDouble()
            val velocity = tracker.calculateVelocity().y.toDp().value.toDouble()
            if (!cancelled && SwipeAxisLock.commits(travel, velocity)) drag.dismiss(close) else drag.springBack()
        }
    }
