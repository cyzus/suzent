package com.suzent.mobile

import android.animation.ValueAnimator
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.LinearOutSlowInEasing
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlin.math.sin

private val crownEasing = CubicBezierEasing(.22f, 1f, .36f, 1f)
private val glintEasing = CubicBezierEasing(0f, 0f, .58f, 1f)
private val headStops = floatArrayOf(0f, .26f, .58f, .8f, 1f)
private val crownStops = floatArrayOf(0f, .28f, .58f, .8f, 1f)
private const val CROWN_MS = 620f
private const val GLINT_DELAY_MS = 220f
private const val GLINT_MS = 650f

private fun keyframe(progress: Float, stops: FloatArray, values: FloatArray): Float {
    val next = (1 until stops.size).firstOrNull { progress <= stops[it] } ?: return values.last()
    val local = (progress - stops[next - 1]) / (stops[next] - stops[next - 1])
    return values[next - 1] + (values[next] - values[next - 1]) * crownEasing.transform(local)
}

/** Desktop's sidebar coronation (regentMark*Crown in styles.css), in this mark's 24×36 units. */
private data class CrownPose(val headY: Float = 0f, val headScaleX: Float = 1f, val headScaleY: Float = 1f,
                             val eyesY: Float = 0f, val eyesScaleY: Float = 1f, val crownAlpha: Float = 1f, val crownY: Float = 0f,
                             val crownScaleX: Float = 1f, val crownScaleY: Float = 1f, val crownRotation: Float = 0f, val glint: Float = 0f) {
    fun toward(target: CrownPose, amount: Float): CrownPose {
        fun mix(from: Float, to: Float) = from + (to - from) * amount
        return CrownPose(mix(headY, target.headY), mix(headScaleX, target.headScaleX), mix(headScaleY, target.headScaleY),
            mix(eyesY, target.eyesY), mix(eyesScaleY, target.eyesScaleY), mix(crownAlpha, target.crownAlpha), mix(crownY, target.crownY),
            mix(crownScaleX, target.crownScaleX), mix(crownScaleY, target.crownScaleY), mix(crownRotation, target.crownRotation), mix(glint, target.glint))
    }

    companion object {
        // This mark's circlet floats 1 unit higher above the head than desktop's, so it travels 1 unit further.
        val rest = CrownPose(headY = -1f, crownAlpha = 0f, crownY = -5f, crownScaleX = .72f, crownScaleY = .72f, crownRotation = -10f)

        fun at(elapsedMs: Float, eyes: Boolean): CrownPose {
            val p = (elapsedMs / CROWN_MS).coerceIn(0f, 1f)
            val g = ((elapsedMs - GLINT_DELAY_MS) / GLINT_MS).coerceIn(0f, 1f)
            return CrownPose(
                headY = keyframe(p, headStops, floatArrayOf(-1f, -2.4f, 1.4f, -.2f, .4f)),
                headScaleX = keyframe(p, headStops, floatArrayOf(1f, .95f, .89f, .85f, .86f)),
                headScaleY = keyframe(p, headStops, floatArrayOf(1f, 1.03f, .81f, .87f, .86f)),
                eyesY = if (eyes) keyframe(p, crownStops, floatArrayOf(0f, -2.2f, .6f, -.5f, 0f)) else 0f,
                eyesScaleY = if (eyes) keyframe(p, crownStops, floatArrayOf(1f, 1.08f, .22f, 1.04f, 1f)) else 1f,
                crownAlpha = keyframe(p, crownStops, floatArrayOf(0f, 1f, 1f, 1f, 1f)),
                crownY = keyframe(p, crownStops, floatArrayOf(-6f, 1.4f, 7.1f, 5f, 5.7f)),
                crownScaleX = keyframe(p, crownStops, floatArrayOf(.72f, .92f, .92f, .88f, .88f)),
                crownScaleY = keyframe(p, crownStops, floatArrayOf(.72f, .92f, .85f, .88f, .88f)),
                crownRotation = keyframe(p, crownStops, floatArrayOf(-12f, 5f, -1.5f, .6f, 0f)),
                glint = if (g < .45f) glintEasing.transform(g / .45f) else 1f - glintEasing.transform((g - .45f) / .55f))
        }
    }
}

/**
 * [coronation] null keeps the circlet on. Otherwise the mark rests as the plain Suzent head, like the
 * desktop sidebar row, and true plays desktop's hover coronation (a phone has no hover, so callers pass the press).
 */
@Composable
fun RegentMark(working: Boolean = false, waiting: Boolean = false, size: Dp = 32.dp, lastMessageAt: String? = null, coronation: Boolean? = null) {
    val reduced = !ValueAnimator.areAnimatorsEnabled()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    var seconds by remember { mutableDoubleStateOf(0.0) }
    val nod = remember { androidx.compose.animation.core.Animatable(0f) }
    val crownElapsed = remember { androidx.compose.animation.core.Animatable(0f) }
    val crownBlend = remember { androidx.compose.animation.core.Animatable(0f) }
    var previousMessage by remember { mutableStateOf(lastMessageAt) }
    LaunchedEffect(lastMessageAt, reduced) {
        val changed = previousMessage != null && lastMessageAt != null && previousMessage != lastMessageAt
        previousMessage = lastMessageAt
        if (changed && !reduced) {
            nod.animateTo(-7f, androidx.compose.animation.core.tween(180))
            nod.animateTo(0f, androidx.compose.animation.core.tween(240))
        }
    }
    LaunchedEffect(coronation, reduced) {
        val end = GLINT_DELAY_MS + GLINT_MS
        if (coronation == true) {
            crownBlend.snapTo(1f)
            if (reduced) crownElapsed.snapTo(end)
            else { crownElapsed.snapTo(0f); crownElapsed.animateTo(end, androidx.compose.animation.core.tween(end.toInt(), easing = LinearEasing)) }
        } else if (coronation == false) {
            if (reduced) crownBlend.snapTo(0f) else crownBlend.animateTo(0f, androidx.compose.animation.core.tween(260, easing = LinearOutSlowInEasing))
            crownElapsed.snapTo(0f)
        }
    }
    LaunchedEffect(working, waiting, reduced, lifecycle) {
        if (!reduced && (working || waiting)) lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            var previous = 0L
            while (true) withFrameNanos { now ->
                if (previous != 0L) seconds += ((now - previous) / 1_000_000_000.0).coerceAtMost(.05)
                previous = now
            }
        }
    }
    val ink = MaterialTheme.colorScheme.onSurface
    val eyes = MaterialTheme.colorScheme.background
    val glintColor = suzentYellow()
    Canvas(Modifier.size(size, size * 1.5f).graphicsLayer {
        rotationY = if (working && !reduced) (sin(seconds * 1.4) * 12).toFloat() else 0f
        rotationZ = nod.value
    }) {
        val t = if (reduced) 0.0 else seconds
        val pose = if (coronation == null) CrownPose()
            else CrownPose.rest.toward(CrownPose.at(crownElapsed.value, eyes = !working), crownBlend.value)
        val lift = if (working && !reduced) (1 + sin(t * 2)).toFloat() * pose.crownAlpha else 0f
        val scan = if (working && !reduced) (sin(t * 2) * 1.2).toFloat() else 0f
        scale(this.size.width / 24, this.size.height / 36, pivot = Offset.Zero) {
            withTransform({ translate(0f, pose.headY); scale(pose.headScaleX, pose.headScaleY, Offset(12f, 36f)) }) {
                drawRoundRect(ink, Offset(0f, 12f), Size(24f, 24f), CornerRadius(4f))
                withTransform({ translate(0f, pose.eyesY); scale(1f, pose.eyesScaleY, Offset(12f, 22.5f)) }) {
                    listOf(5f, 14f).forEach { x -> drawRoundRect(eyes, Offset(x + scan, 20f), Size(5f, 5f), CornerRadius(1.5f)) }
                }
            }
            if (pose.crownAlpha > 0f) withTransform({
                translate(0f, pose.crownY - lift)
                scale(pose.crownScaleX, pose.crownScaleY, Offset(12f, 9.8f))
                rotate(pose.crownRotation, Offset(12f, 9.8f))
            }) {
                drawPath(Path().apply {
                    moveTo(3f, 5f); quadraticTo(12f, 1.4f, 21f, 5f)
                    lineTo(21f, 8f); quadraticTo(12f, 11.6f, 3f, 8f); close()
                }, ink, alpha = pose.crownAlpha)
                val gem = Path().apply { moveTo(12f, 5f); lineTo(14.4f, 7.4f); lineTo(12f, 9.8f); lineTo(9.6f, 7.4f); close() }
                drawPath(gem, eyes, alpha = pose.crownAlpha)
                if (waiting && !working) drawPath(gem, glintColor,
                    alpha = (if (reduced) 1.0 else regentGemPulse(t)).toFloat() * pose.crownAlpha)
                if (!waiting && pose.glint > 0f) drawPath(gem, glintColor, alpha = pose.glint * pose.crownAlpha)
            }
        }
    }
}

/** The Regent chat's title: the live, crowned Regent from the home page beside its name and status. */
@Composable
fun RegentIdentity(working: Boolean = false, waiting: Int = 0, running: Int = 0, hasBlockingWait: Boolean = false) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        // The stage's top margin is room for a tossed crown; the bar has none to spare.
        Box(Modifier.height(40.dp).clipToBounds(), contentAlignment = Alignment.BottomCenter) {
            Box(Modifier.wrapContentHeight(Alignment.Bottom, unbounded = true)) {
                RegentStage(RegentActivity.of(working, waiting > 0, false), unread = 0, pressed = false, crowned = true, size = 30.dp)
            }
        }
        Column(Modifier.weight(1f, fill = false), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(stringResource(R.string.regent_name), fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.Bold)
            RegentStatusLine(working, waiting, running, hasBlockingWait)
        }
    }
}

/** Regent's unread count in the shared count style; [ring] separates it from the mark it is pinned to. */
@Composable
fun RegentUnreadBadge(count: Int, modifier: Modifier = Modifier, ring: Color? = null) {
    val label = stringResource(R.string.regent_unread, count)
    SuzentCountBadge(count, modifier.clearAndSetSemantics { contentDescription = label }, minSize = if (ring != null) 17.dp else 20.dp, ring = ring)
}

@Composable
fun RegentGreeting(onQuickPrompt: ((String) -> Unit)? = null) {
    val prompts = listOf(
        stringResource(R.string.regent_prompt_attention),
        stringResource(R.string.regent_prompt_projects),
        stringResource(R.string.regent_prompt_updates),
    )
    Column(Modifier.fillMaxWidth().padding(vertical = 28.dp), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        RegentMark(size = 56.dp)
        Text(stringResource(R.string.regent_name), fontSize = PresentationTokens.typeSection.sp, fontWeight = FontWeight.Bold)
        Text(stringResource(R.string.regent_greeting), fontSize = PresentationTokens.typeChat.sp,
            textAlign = TextAlign.Center, color = MaterialTheme.colorScheme.onSurfaceVariant)
        if (onQuickPrompt != null) {
            Column(Modifier.fillMaxWidth().padding(top = 4.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                prompts.forEach { prompt ->
                    Row(Modifier.fillMaxWidth().heightIn(min = 40.dp)
                        .background(MaterialTheme.colorScheme.surface, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control))
                        .border(1.dp, suzentLine, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control))
                        .clickable(role = Role.Button) { onQuickPrompt(prompt) }
                        .padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(prompt, fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.Medium,
                            color = MaterialTheme.colorScheme.onSurface, modifier = Modifier.weight(1f))
                        Icon(painterResource(R.drawable.ic_open_external), contentDescription = null,
                            modifier = Modifier.size(14.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
    }
}

/**
 * The home list's Regent entry: one quiet row with the live mark, its name and age, and either the unread message or
 * its status, so the chats below get the screen.
 */
@Composable
fun RegentHero(
    working: Boolean,
    waiting: Int,
    unread: Int,
    lastMessageAt: String?,
    coronation: Boolean,
    modifier: Modifier = Modifier,
    running: Int = 0,
    hasBlockingWait: Boolean = false,
    lastMessage: String? = null,
) {
    val preview = lastMessage?.let(::regentPreview)?.takeIf(String::isNotEmpty)
    val shape = androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.card)
    Row(modifier.border(1.dp, suzentLine, shape).padding(start = 8.dp, end = 12.dp, top = 6.dp, bottom = 6.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        // As in the chat title, the stage's top margin is room for a tossed crown the row has no height for.
        Box(Modifier.height(48.dp).clipToBounds(), contentAlignment = Alignment.BottomCenter) {
            Box(Modifier.wrapContentHeight(Alignment.Bottom, unbounded = true)) {
                RegentStage(RegentActivity.of(working, waiting > 0, unread > 0), unread, pressed = coronation, size = 30.dp)
            }
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(stringResource(R.string.regent_name), fontSize = 16.sp, fontWeight = FontWeight.Bold)
                lastMessageAt?.let {
                    Text(relativeStamp(it), fontSize = PresentationTokens.typeMeta.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
                }
            }
            if (unread > 0 && preview != null) {
                Text(preview, fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurface,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
            } else {
                RegentStatusLine(working, waiting, running, hasBlockingWait)
            }
        }
        Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null, modifier = Modifier.size(14.dp),
            tint = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** Regent's one-line status with exact counts, matching desktop's FocalAgentCard and RegentHeader. */
@Composable
fun RegentStatusLine(working: Boolean, waiting: Int, running: Int = 0, hasBlockingWait: Boolean = false) {
    val parts = buildList {
        if (working) add(stringResource(R.string.regent_working))
        if (waiting > 0) add(stringResource(R.string.regent_waiting_count, waiting))
        if (running > 0) add(stringResource(R.string.regent_running_count, running))
    }
    val summary = if (parts.isEmpty()) stringResource(R.string.regent_all_clear) else parts.joinToString(" · ")
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        when {
            working -> ChatStatusMark("running")
            waiting > 0 -> ChatStatusMark(if (hasBlockingWait) "approval" else "reply")
            running > 0 -> ChatStatusMark("running")
        }
        Text(summary, fontSize = PresentationTokens.typeLabel.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
            textAlign = TextAlign.Center, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

private const val REGENT_MARGIN = 6f

/**
 * The home Regent acting out its state: the shared [RegentEngine] aims the head and simulates the crown, which only
 * moves because the head does. It rests as the bare Suzent head and a press crowns it, like desktop's sidebar row on
 * hover; a quick tap still plays the whole coronation. The unread badge sits where the crown can bump it.
 */
@Composable
fun RegentStage(activity: RegentActivity, unread: Int, pressed: Boolean, crowned: Boolean = false, size: Dp = 40.dp) {
    val reduced = !ValueAnimator.areAnimatorsEnabled()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val engine = remember { RegentEngine() }
    val latestActivity by rememberUpdatedState(activity)
    val latestBadge by rememberUpdatedState(unread > 0)
    var frame by remember { mutableStateOf(RegentFrame()) }
    val crownElapsed = remember { androidx.compose.animation.core.Animatable(0f) }
    val crownBlend = remember { androidx.compose.animation.core.Animatable(0f) }
    LaunchedEffect(pressed, reduced) {
        val end = GLINT_DELAY_MS + GLINT_MS
        if (pressed) {
            crownBlend.snapTo(1f)
            if (reduced) crownElapsed.snapTo(end)
            else { crownElapsed.snapTo(0f); crownElapsed.animateTo(end, androidx.compose.animation.core.tween(end.toInt(), easing = LinearEasing)) }
        } else if (crownBlend.value > 0f) {
            // A quick tap still plays the whole coronation before the crown comes off.
            if (!reduced && crownElapsed.value < CROWN_MS) {
                crownElapsed.animateTo(CROWN_MS, androidx.compose.animation.core.tween((CROWN_MS - crownElapsed.value).toInt(), easing = LinearEasing))
            }
            if (reduced) crownBlend.snapTo(0f) else crownBlend.animateTo(0f, androidx.compose.animation.core.tween(260, easing = LinearOutSlowInEasing))
            crownElapsed.snapTo(0f)
        }
    }
    LaunchedEffect(reduced, lifecycle) {
        if (!reduced) lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            engine.rest()
            while (true) withFrameNanos { now -> frame = engine.frame(latestActivity, now / 1_000_000_000.0, false, latestBadge) }
        }
    }
    val shown = if (reduced) RegentFrame(gemYellow = if (activity == RegentActivity.WAITING) 1.0 else 0.0) else frame
    val ink = MaterialTheme.colorScheme.onSurface
    val face = MaterialTheme.colorScheme.background
    val yellow = suzentYellow()
    // Margins round the 24×36 mark leave room for nods, a sliding crown and the badge without clipping.
    val unit = size / 24
    Box(Modifier.size(unit * (24 + REGENT_MARGIN * 2), unit * 40)) {
        Canvas(Modifier.matchParentSize()) {
            val scaleBy = this.size.width / (24 + REGENT_MARGIN * 2)
            val pose = if (crowned) CrownPose.at(GLINT_DELAY_MS + GLINT_MS, eyes = false) else CrownPose.rest.toward(CrownPose.at(crownElapsed.value, eyes = activity != RegentActivity.WORKING), crownBlend.value)
            scale(scaleBy, scaleBy, pivot = Offset.Zero) { translate(REGENT_MARGIN, 0f) {
                val squash = shown.squash.toFloat()
                withTransform({
                    translate(12f, 36f)
                    rotate(shown.head.rotation.toFloat(), Offset.Zero)
                    translate(0f, shown.head.dy.toFloat() + pose.headY)
                    scale(pose.headScaleX * (1 + squash * .07f), pose.headScaleY * (1 - squash * .08f), Offset.Zero)
                    translate(-12f, -36f)
                }) {
                    drawRoundRect(ink, Offset(0f, 12f), Size(24f, 24f), CornerRadius(4f))
                    val eyeHeight = maxOf(.35, 5 * shown.blink).toFloat()
                    withTransform({ translate(0f, pose.eyesY); scale(1f, pose.eyesScaleY, Offset(12f, 22.5f)) }) {
                        listOf(5f, 14f).forEach { x ->
                            drawRoundRect(face, Offset(x + shown.head.gazeX.toFloat(), 20f + shown.head.gazeY.toFloat() + (5 - eyeHeight) / 2),
                                Size(5f, eyeHeight), CornerRadius(minOf(1.5f, eyeHeight / 2)))
                        }
                    }
                }
                // The coronation pose ends where the engine's crown rests (y 15.5, scale 0.88), so it hands over seamlessly.
                if (pose.crownAlpha > 0f) withTransform({
                    translate(12f, 36f)
                    rotate(shown.crownRotation.toFloat(), Offset.Zero)
                    translate(shown.crownSlide.toFloat(), (shown.head.dy + shown.crownY).toFloat() + 15.5f - 36f + pose.crownY - 5.7f)
                    scale(pose.crownScaleX * (1 + squash * .1f), pose.crownScaleY * (1 - squash * .22f), Offset.Zero)
                    rotate((shown.crownSlide * 1.6).toFloat() + pose.crownRotation, Offset.Zero)
                    translate(-12f, -9.8f)
                }) {
                    drawPath(Path().apply {
                        moveTo(3f, 5f); quadraticTo(12f, 1.4f, 21f, 5f)
                        lineTo(21f, 8f); quadraticTo(12f, 11.6f, 3f, 8f); close()
                    }, ink, alpha = pose.crownAlpha)
                    val gem = Path().apply { moveTo(12f, 5f); lineTo(14.4f, 7.4f); lineTo(12f, 9.8f); lineTo(9.6f, 7.4f); close() }
                    drawPath(gem, face, alpha = pose.crownAlpha)
                    val glint = maxOf(shown.gemYellow.toFloat(), if (activity == RegentActivity.WAITING) 0f else pose.glint)
                    if (glint > 0f) drawPath(gem, yellow, alpha = glint * pose.crownAlpha)
                }
            } }
        }
        if (unread > 0) {
            RegentUnreadBadge(unread, Modifier.offset(unit * (RegentGeometry.BADGE_X.toFloat() + REGENT_MARGIN) - 10.dp, unit * RegentGeometry.BADGE_Y.toFloat() - 10.dp)
                .graphicsLayer { rotationZ = shown.badgeRotation.toFloat() }, ring = face)
        }
    }
}

/** Three pulsing dots matching desktop's `.regent-typing` while Regent is thinking or streaming. */
@Composable
fun RegentTypingIndicator(modifier: Modifier = Modifier) {
    val reduced = !ValueAnimator.areAnimatorsEnabled()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    var seconds by remember { mutableDoubleStateOf(0.0) }
    LaunchedEffect(reduced, lifecycle) {
        if (!reduced) lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            var previous = 0L
            while (true) withFrameNanos { now ->
                if (previous != 0L) seconds += ((now - previous) / 1_000_000_000.0).coerceAtMost(.05)
                previous = now
            }
        }
    }
    val label = stringResource(R.string.regent_thinking)
    val dotColor = MaterialTheme.colorScheme.onSurfaceVariant
    Row(modifier.clearAndSetSemantics { contentDescription = label },
        horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
        for (index in 0 until 3) {
            val pulse = if (reduced) 0.65f else (0.3 + 0.7 * (0.5 + 0.5 * sin(seconds * 4.2 - index * 0.7))).toFloat()
            Box(Modifier.size(5.dp).graphicsLayer { alpha = pulse }
                .background(dotColor, androidx.compose.foundation.shape.CircleShape))
        }
    }
}
