package com.suzent.mobile

import android.animation.ValueAnimator
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.EnterTransition
import androidx.compose.animation.ExitTransition
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.LinearOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.VisibilityThreshold
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlin.math.max
import kotlin.math.sin

val LocalRailChoices = staticCompositionLocalOf<RailChoices?> { null }
/** Opens a rail's steps in a bottom sheet; without one, the rail expands in place. */
val LocalRailSheet = staticCompositionLocalOf<RailSheetState?> { null }
/** Fetches the whole call behind a shortened history entry. */
val LocalToolDetails = staticCompositionLocalOf<(suspend (String) -> ToolDetail?)?> { null }

data class RailSheetTarget(val key: String, val parts: List<MessagePart>, val live: Boolean, val current: Boolean)

/** The open sheet follows its rail's parts while that rail is composed, so a live turn keeps streaming into it. */
@Stable
class RailSheetState {
    var target by mutableStateOf<RailSheetTarget?>(null)
        private set

    fun open(target: RailSheetTarget) { this.target = target }
    fun close() { target = null }
    fun refresh(key: String, parts: List<MessagePart>, live: Boolean, current: Boolean) {
        val shown = target ?: return
        if (shown.key == key && (shown.parts != parts || shown.live != live || shown.current != current))
            target = shown.copy(parts = parts, live = live, current = current)
    }
}
val LocalRailScope = staticCompositionLocalOf { "" }


@Composable
fun ActivityTurn(parts: List<MessagePart>, live: Boolean = false, regent: Boolean = false, compact: Boolean = false,
                 workedSeconds: Int? = null, citationSources: List<CitationSource> = emptyList(), onBubbleLongPress: ((Offset) -> Unit)? = null,
                 foldOnAppear: Boolean = false, timestamp: String? = null) {
    // A reply that just finished streaming arrives open, as the live turn looked, and then folds its work away.
    var expanded by remember { mutableStateOf(foldOnAppear && ValueAnimator.areAnimatorsEnabled()) }
    var wasLive by remember { mutableStateOf(live) }
    LaunchedEffect(live) { if (wasLive && !live) expanded = false; wasLive = live }
    LaunchedEffect(Unit) { if (expanded && !live) { withFrameNanos { }; withFrameNanos { }; expanded = false } }
    val start = activityFinalStart(parts)
    // Regent's bubbles and surfaces stay visible when the work above them folds away.
    val work = parts.take(start).filterNot { it.regentBubble || it.type == "a2ui" || it.type == "incoming-message" }
    val persistent = parts.take(start).filter { it.regentBubble || it.type == "a2ui" || it.type == "incoming-message" }
    val pending = work.any { it.state == "approval-requested" && it.output.isEmpty() }
    val placement = botPlacement(parts, live, !compact, regent)
    val showDisclosure = !live && work.isNotEmpty()
    // Work that is one run of steps with no words between them opens straight into its steps.
    val sheet = LocalRailSheet.current
    val scope = LocalRailScope.current
    val singleRail = remember(work) { activityChunks(work).singleOrNull()?.takeIf { it.first().type !in setOf("text", "a2ui", "incoming-message") } }
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        BotStatusReveal(placement == BotPlacement.Assembly) { AssemblyBadge(thinking = true) }
        if (live) {
            ActivityContent(parts, true, citationSources, regent, showBot = placement == BotPlacement.Rail)
            val liveMedia = remember(parts) { parts.filter { it.toolName != "send_file" }.flatMap { it.media } }
            if (liveMedia.isNotEmpty()) MediaGallery(liveMedia)
        }
        // Each gap lives inside what it leads to: as separate children the spacing stayed after the disclosed work
        // shrank to zero and vanished in one frame, and work with no reply below it kept an empty line.
        else Column {
            if (showDisclosure) Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                val visible = expanded || pending
                val label = stringResource(if (visible) R.string.reminder_expanded else R.string.reminder_collapsed)
                SuzentTextButton(onClick = {
                    if (sheet != null && singleRail != null && !pending) {
                        val chunkKey = railChunkKey(singleRail, 0)
                        sheet.open(RailSheetTarget(if (scope.isNotEmpty()) "$scope:$chunkKey" else chunkKey, singleRail, false, true))
                    } else expanded = !expanded
                }, modifier = Modifier.semantics { stateDescription = label }, contentPadding = PaddingValues(0.dp)) {
                    Text(if (workedSeconds != null) stringResource(R.string.activity_worked_for, activityDuration(workedSeconds)) else stringResource(R.string.activity_label),
                        fontSize = PresentationTokens.typeMeta.sp, fontFamily = FontFamily.Monospace, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    ActivityChevron(visible)
                }
                timestamp?.let { Text(formattedTimestamp(it), fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1) }
            }
            ActivityDisclosure(expanded || pending) {
                Box(Modifier.padding(top = 10.dp)) { ActivityContent(work, false, citationSources, regent, showBot = placement == BotPlacement.Rail) }
            }
            // What send_file handed over is the turn's deliverable: it goes under the reply, not here.
            val media = remember(parts) { parts.filter { it.toolName != "send_file" }.flatMap { it.media } }
            if (media.isNotEmpty()) Box(Modifier.padding(top = if (showDisclosure) 10.dp else 0.dp)) { MediaGallery(media) }
            val reply = persistent + parts.drop(start)
            if (reply.isNotEmpty()) Box(Modifier.padding(top = if (showDisclosure || media.isNotEmpty()) 10.dp else 0.dp)) {
                ActivityContent(reply, false, citationSources, regent, onBubbleLongPress)
            }
        }
        BotStatusReveal(live && placement == BotPlacement.Footer) {
            Box(Modifier.fillMaxWidth().heightIn(min = 40.dp), contentAlignment = Alignment.CenterStart) {
                RobotBadge(parts, streaming = true, toolOverride = "write_file", size = 40.dp)
            }
        }
        val sent = remember(parts) { parts.filter { it.toolName == "send_file" }.flatMap { it.media } }
        if (sent.isNotEmpty()) SentFilesSection(sent)
    }
}

@Composable
private fun BotStatusReveal(visible: Boolean, content: @Composable () -> Unit) {
    val motion = ValueAnimator.areAnimatorsEnabled()
    AnimatedVisibility(visible,
        enter = if (motion) expandVertically(tween(300), expandFrom = Alignment.Top) + fadeIn(tween(240, delayMillis = 60)) + scaleIn(tween(300), initialScale = .94f) else EnterTransition.None,
        exit = if (motion) shrinkVertically(tween(300), shrinkTowards = Alignment.Top) + fadeOut(tween(180)) + scaleOut(tween(240), targetScale = .96f) else ExitTransition.None) {
        content()
    }
}

@Composable
private fun ActivityDisclosure(visible: Boolean, content: @Composable () -> Unit) {
    val animate = ValueAnimator.areAnimatorsEnabled()
    // Height follows a critically damped spring. Content fades in once there is room, and on collapse stays
    // visible while it is clipped away: fading it first left an empty block shrinking for the rest of the spring.
    val size = spring<IntSize>(stiffness = Spring.StiffnessMediumLow, visibilityThreshold = IntSize.VisibilityThreshold)
    AnimatedVisibility(visible, enter = if (animate) expandVertically(size, expandFrom = Alignment.Top) + fadeIn(tween(160, delayMillis = 60)) else EnterTransition.None,
        exit = if (animate) shrinkVertically(size, shrinkTowards = Alignment.Top) + fadeOut(tween(220, easing = LinearOutSlowInEasing)) else ExitTransition.None) { content() }
}

@Composable
private fun activityToneColor(tone: ActivityTone): Color = when (tone) {
    ActivityTone.Idle -> MaterialTheme.colorScheme.onSurfaceVariant
    ActivityTone.Streaming -> MaterialTheme.colorScheme.onSurface
    ActivityTone.Waiting -> Color(0xFFF59E0B)
    ActivityTone.Failed -> MaterialTheme.colorScheme.error
}

@Composable
private fun ActivityChevron(expanded: Boolean) {
    val rotation by animateFloatAsState(if (expanded) 90f else 0f,
        if (ValueAnimator.areAnimatorsEnabled()) spring(stiffness = Spring.StiffnessMediumLow) else snap(), label = "activity disclosure")
    Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(start = 6.dp).size(14.dp).graphicsLayer { rotationZ = rotation })
}

@Composable
fun ActivityRail(parts: List<MessagePart>, live: Boolean, current: Boolean, expansionKey: String = "", showBot: Boolean = false) {
    val store = LocalRailChoices.current
    val scope = LocalRailScope.current
    val storedKey = if (store != null && scope.isNotEmpty()) "$scope:$expansionKey" else ""
    // Local state repaints the row immediately. The conversation store is what survives the row leaving the list.
    // Read the local choice even when the store already has one: skipping it lets Compose stop
    // watching the state the tap writes, so the next tap does not repaint.
    var localChoice by remember(storedKey) { mutableStateOf<Boolean?>(null) }
    val local = localChoice
    val stored = if (storedKey.isNotEmpty()) store?.choice(storedKey) else null
    val choice = stored ?: local
    val waiting = parts.any { it.state == "approval-requested" && it.output.isEmpty() }
    // With a sheet the rail stays one line showing the latest step; approvals have their own cards.
    val sheet = LocalRailSheet.current
    val sheetKey = storedKey.ifEmpty { expansionKey }
    if (sheet != null) SideEffect { sheet.refresh(sheetKey, parts, live, current) }
    val expanded = sheet == null && railExpanded(choice, live, current, waiting)
    val running = live && current && parts.any { it.state == "running" || it.type == "reasoning" }
    val ink = MaterialTheme.colorScheme.onSurface
    val accent = activityToneColor(activityHeaderTone(parts, live, current))
    val totals = railTotals(parts, live)
    val latest = parts.lastOrNull()
    val status = when {
        waiting -> stringResource(R.string.approval_required)
        !running || expanded -> totals.ifEmpty { stringResource(R.string.reasoning) }
        latest?.type == "reasoning" -> stringResource(R.string.activity_thinking)
        latest != null -> activityToolLabel(latest)
        else -> stringResource(R.string.activity_label)
    }
    val expandedLabel = stringResource(if (expanded) R.string.reminder_expanded else R.string.reminder_collapsed)
    Column(Modifier.fillMaxWidth()) {
        // Desktop's collapsed current header: a running tool's surface, or the soft sweep before any tool.
        val runningTool = parts.lastOrNull { it.type == "tool" && it.state == "running" && it.output.isEmpty() }
        val headerSurface = when {
            !live || !current || expanded || waiting || parts.lastOrNull()?.type == "reasoning" -> null
            runningTool != null -> activityRunningSurface(runningTool.toolName)
            parts.none { it.type == "tool" } -> "generic"
            else -> null
        }
        val headerOverlaySurface = headerSurface?.takeIf(::runningSurfaceIsRowOverlay)
        val headerSlotSurface = headerSurface?.takeUnless(::runningSurfaceIsRowOverlay)
        val isFileStatus = running && !expanded && !waiting && latest != null && latest.type == "tool" && activityToolIsFilePath(latest)
        SuzentTextButton(onClick = {
            if (sheet != null) { sheet.open(RailSheetTarget(sheetKey, parts, live, current)); return@SuzentTextButton }
            val next = !expanded
            if (storedKey.isNotEmpty()) store?.set(storedKey, next)
            localChoice = next
        }, modifier = Modifier.fillMaxWidth().runningSurface(headerOverlaySurface, ink).semantics { stateDescription = expandedLabel }, contentPadding = PaddingValues(horizontal = 2.dp)) {
            ActivityHeaderLayout(
                modifier = Modifier.fillMaxWidth(),
                leading = {
                    if (showBot && current && (!expanded || waiting)) {
                        RobotBadge(parts, streaming = live)
                    } else if (!expanded && latest?.type != "reasoning") {
                        parts.lastOrNull { it.type == "tool" }?.let { tool -> ActivityToolIcon(tool, tool.state == "running" && running, accent) }
                    }
                },
                label = {
                    // Desktop's collapsed header carries a streaming thought on the word itself.
                    if (running && !expanded && !waiting && latest?.type == "reasoning") {
                        ThinkingLabel(status, accent, PresentationTokens.typeLabel.sp, FontWeight.Medium)
                    } else {
                        Text(
                            status,
                            maxLines = 1,
                            overflow = if (isFileStatus) TextOverflow.MiddleEllipsis else TextOverflow.Ellipsis,
                            fontSize = PresentationTokens.typeLabel.sp,
                            fontWeight = FontWeight.Medium,
                            color = accent,
                        )
                    }
                },
                slot = { RunningSurfaceSlot(headerSlotSurface, ink) },
                trailing = {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(stringResource(R.string.activity_steps, activityStepCount(parts)), fontSize = 10.sp, fontFamily = FontFamily.Monospace, color = accent)
                        ActivityChevron(expanded)
                    }
                },
            )
        }
        Box(Modifier.fillMaxWidth().height(1.dp).background(ink.copy(alpha = .1f)))
        ActivityDisclosure(expanded) {
            Column(Modifier.padding(vertical = 4.dp)) {
                val rows = activityRows(parts)
                rows.forEachIndexed { index, part ->
                    key(part.toolCallId.ifEmpty { "reason-$index" }) { ToolActivityBlock(part, live, index == rows.lastIndex, current, first = index == 0) }
                }
            }
        }
    }
}

@Composable
fun ToolActivityBlock(part: MessagePart, live: Boolean, last: Boolean = true, current: Boolean = true, first: Boolean = true) {
    var expanded by remember { mutableStateOf(false) }
    val loadDetail = LocalToolDetails.current
    var detail by remember(part.toolCallId) { mutableStateOf<ToolDetail?>(null) }
    var loadingDetail by remember(part.toolCallId) { mutableStateOf(false) }
    LaunchedEffect(expanded, part.truncated, part.toolCallId) {
        if (!expanded || !part.truncated || detail != null || loadDetail == null || part.toolCallId.isEmpty()) return@LaunchedEffect
        loadingDetail = true
        try { detail = loadDetail(part.toolCallId) } finally { loadingDetail = false }
    }
    val args = detail?.args ?: part.args
    val output = detail?.output ?: part.output
    val failed = activityFailed(part)
    val pending = part.state == "approval-requested" && part.output.isEmpty()
    val active = !failed && !pending && live && current && (part.state == "running" || last && part.type == "reasoning")
    val color = activityToneColor(activityItemTone(failed, pending, active))
    val ink = MaterialTheme.colorScheme.onSurface
    val status = stringResource(if (failed) R.string.activity_failed else if (pending) R.string.approval_required else if (active) R.string.activity_running else R.string.activity_completed)
    val dot = color.copy(alpha = if (active || pending || failed) 1f else .35f)
    val pulse = if (active) rememberInfiniteTransition(label = "rail dot").animateFloat(1f, 0f,
        infiniteRepeatable(tween(600, easing = CubicBezierEasing(.42f, 0f, .58f, 1f)), RepeatMode.Reverse), label = "rail dot pulse").value else 1f
    // Drawn over the row's real (animating) height so neighbouring rows join into one rail without intrinsic measurement.
    Row(Modifier.fillMaxWidth().drawBehind {
        val x = 5.dp.toPx()
        val center = 23.dp.toPx()
        val stroke = 1.dp.toPx()
        val line = ink.copy(alpha = .13f)
        if (!first) drawLine(line, Offset(x, 0f), Offset(x, center), stroke)
        if (!last) drawLine(line, Offset(x, center), Offset(x, size.height), stroke)
        // Desktop's activity-rail-dot-pulse: fades to .45 and shrinks to .88 and back.
        drawCircle(dot.copy(alpha = dot.alpha * (.45f + .55f * pulse)), 3.dp.toPx() * (.88f + .12f * pulse), Offset(x, center))
    }, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            val expandedLabel = stringResource(if (expanded) R.string.reminder_expanded else R.string.reminder_collapsed)
            val surface = if (part.type == "tool" && active && part.output.isEmpty()) activityRunningSurface(part.toolName) else null
            val overlaySurface = surface?.takeIf(::runningSurfaceIsRowOverlay)
            val slotSurface = surface?.takeUnless(::runningSurfaceIsRowOverlay)
            SuzentTextButton(onClick = { expanded = !expanded }, modifier = Modifier.fillMaxWidth().heightIn(min = 46.dp)
                .then(if (surface != null) Modifier.border(1.dp, suzentLine, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control)) else Modifier).runningSurface(overlaySurface, ink)
                .semantics { stateDescription = "$status, $expandedLabel" }, contentPadding = PaddingValues(horizontal = 8.dp)) {
                ActivityHeaderLayout(
                    modifier = Modifier.fillMaxWidth(),
                    leading = { ActivityToolIcon(part, active, color) },
                    label = {
                        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            // Desktop names a thought "Thinking" while it streams and "Thought" once it lands.
                            if (part.type == "reasoning" && active) ThinkingLabel(stringResource(R.string.activity_thinking), ink, PresentationTokens.typeLabel.sp, FontWeight.Normal)
                            else Text(if (part.type == "reasoning") stringResource(R.string.activity_thought) else canonicalActivityTool(part.toolName).replace('_', ' '), fontSize = PresentationTokens.typeLabel.sp, fontWeight = FontWeight.Normal, maxLines = 1, overflow = TextOverflow.Ellipsis, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            if (part.type == "tool") Text(
                                activityToolLabel(part),
                                fontSize = 10.sp,
                                fontFamily = FontFamily.Monospace,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1,
                                overflow = if (activityToolIsFilePath(part)) TextOverflow.MiddleEllipsis else TextOverflow.Ellipsis,
                            )
                        }
                    },
                    slot = { RunningSurfaceSlot(slotSurface, ink) },
                    trailing = {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            if (active || pending || failed) Text(status, fontSize = 9.sp, color = color, maxLines = 1)
                            ActivityChevron(expanded)
                        }
                    },
                )
            }
            if (!expanded && failed) Text(activityDetail(part.output, true).take(180), fontSize = PresentationTokens.typeMeta.sp, fontFamily = FontFamily.Monospace, color = MaterialTheme.colorScheme.error, maxLines = 2, modifier = Modifier.padding(horizontal = 8.dp).padding(bottom = 8.dp))
            ActivityDisclosure(expanded) {
                Column(Modifier.fillMaxWidth().padding(start = 8.dp, top = 8.dp, bottom = 8.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (loadingDetail) Text(stringResource(R.string.activity_loading_full), fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    else if (part.truncated && detail?.truncated != false) Text(stringResource(R.string.activity_partial), fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    if (part.type == "tool") ToolPreviewView(remember(part.toolName, args, output) { toolPreview(part.toolName, args, output) }, args, output)
                    ActivityDetailView(R.string.reasoning, part.text, false)
                }
            }
        }
    }
}

@Composable
private fun ActivityDetailView(label: Int, value: String, code: Boolean) {
    if (value.isEmpty()) return
    var showAll by remember { mutableStateOf(false) }
    val clipboard = LocalClipboardManager.current
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(label).uppercase(), fontSize = 10.sp, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
            SuzentTextButton(onClick = { clipboard.setText(AnnotatedString(value)) }, contentPadding = PaddingValues(0.dp)) { Text(stringResource(R.string.activity_copy_details), fontSize = 10.sp) }
        }
        val visible = if (showAll) value else value.take(12000)
        Box(Modifier.fillMaxWidth().heightIn(max = 220.dp).verticalScroll(rememberScrollState())) {
            if (code) SelectionContainer { Text(visible, fontSize = PresentationTokens.typeMeta.sp, lineHeight = 17.sp, fontFamily = FontFamily.Monospace, modifier = Modifier.horizontalScroll(rememberScrollState())) }
            else MarkdownText(visible, textSize = PresentationTokens.typeLabel.toFloat())
        }
        if (value.length > 12000 && !showAll) SuzentTextButton(onClick = { showAll = true }) { Text(stringResource(R.string.activity_full_details), fontSize = PresentationTokens.typeLabel.sp) }
    }
}

@Composable
private fun ToolSectionLabel(label: Int, copy: String) {
    val clipboard = LocalClipboardManager.current
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(stringResource(label).uppercase(), fontSize = 10.sp, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
        if (copy.isNotEmpty()) SuzentTextButton(onClick = { clipboard.setText(AnnotatedString(copy)) }, contentPadding = PaddingValues(0.dp)) { Text(stringResource(R.string.activity_copy_details), fontSize = 10.sp) }
    }
}

@Composable
private fun toolStatusText(status: ToolStatus): String = when (status) {
    is ToolStatus.Exit -> stringResource(R.string.tool_status_exit, status.code)
    is ToolStatus.Lines -> stringResource(R.string.tool_status_lines, status.start, status.end, status.total)
    is ToolStatus.Matches -> if (status.files != null) stringResource(R.string.tool_status_matches_files, status.count, status.files) else stringResource(R.string.tool_status_matches, status.count)
    is ToolStatus.Results -> stringResource(R.string.tool_status_results, status.count)
    is ToolStatus.FileChange -> if (status.created) stringResource(R.string.tool_status_created, status.added) else stringResource(R.string.tool_status_changed, status.added, status.removed)
    is ToolStatus.Agent -> status.status.replace('_', ' ')
    is ToolStatus.Error -> status.code.replace('_', ' ').lowercase()
}

/** A tool's input and result in the shape the call has: a command, a diff, a list of matches or links, or plain text. */
@Composable
private fun ToolPreviewView(preview: ToolPreview, rawArgs: String, rawOutput: String) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val danger = MaterialTheme.colorScheme.error
    val mono = Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.onSurface.copy(alpha = .05f)).padding(8.dp)
    preview.input?.let { input ->
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            ToolSectionLabel(R.string.activity_input, rawArgs)
            if (input.main.isNotEmpty()) {
                if (input.code) Box(mono.heightIn(max = 160.dp).verticalScroll(rememberScrollState())) {
                    SelectionContainer { Text(input.main, fontSize = PresentationTokens.typeMeta.sp, lineHeight = 17.sp, fontFamily = FontFamily.Monospace) }
                } else SelectionContainer { Text(input.main, fontSize = PresentationTokens.typeLabel.sp, fontWeight = FontWeight.Medium, maxLines = 4, overflow = TextOverflow.Ellipsis) }
            }
            input.fields.forEach { (label, value) ->
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(label, fontSize = PresentationTokens.typeMeta.sp, color = muted, modifier = Modifier.width(84.dp), maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(value, fontSize = PresentationTokens.typeMeta.sp, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                }
            }
        }
    }
    if (preview.status == null && preview.body == null) return
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        ToolSectionLabel(R.string.activity_output, rawOutput)
        preview.status?.let { Text(toolStatusText(it), fontSize = PresentationTokens.typeMeta.sp, fontFamily = FontFamily.Monospace, color = if (preview.failed) danger else muted) }
        when (val body = preview.body) {
            is ToolBody.Code -> Box(mono.heightIn(max = 220.dp).verticalScroll(rememberScrollState())) {
                SelectionContainer { Text(body.text.take(12000), fontSize = PresentationTokens.typeMeta.sp, lineHeight = 17.sp, fontFamily = FontFamily.Monospace,
                    color = if (preview.failed) danger else Color.Unspecified, modifier = Modifier.horizontalScroll(rememberScrollState())) }
            }
            is ToolBody.Prose -> Box(Modifier.fillMaxWidth().heightIn(max = 220.dp).verticalScroll(rememberScrollState())) {
                MarkdownText(body.text.take(12000), textSize = PresentationTokens.typeLabel.toFloat())
            }
            is ToolBody.Diff -> Column(Modifier.fillMaxWidth().heightIn(max = 260.dp).verticalScroll(rememberScrollState()).horizontalScroll(rememberScrollState())) {
                body.lines.forEach { line ->
                    val tint = when (line.kind) { '+' -> Color(0xFF2E7D32); '-' -> danger; else -> Color.Transparent }
                    Text("${line.kind} ${line.text}", fontSize = PresentationTokens.typeMeta.sp, lineHeight = 17.sp, fontFamily = FontFamily.Monospace,
                        color = if (line.kind == ' ') muted else MaterialTheme.colorScheme.onSurface,
                        modifier = Modifier.background(tint.copy(alpha = if (line.kind == ' ') 0f else .14f)).padding(horizontal = 4.dp))
                }
                if (body.more > 0) Text(stringResource(R.string.tool_more, body.more), fontSize = PresentationTokens.typeMeta.sp, color = muted)
            }
            is ToolBody.Items -> {
                val uriHandler = androidx.compose.ui.platform.LocalUriHandler.current
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    body.items.forEach { item ->
                        Column(Modifier.fillMaxWidth().then(if (item.url.startsWith("http")) Modifier.clickable { runCatching { uriHandler.openUri(item.url) } } else Modifier)) {
                            Text(item.title, fontSize = PresentationTokens.typeMeta.sp, fontFamily = if (item.url.isEmpty()) FontFamily.Monospace else FontFamily.Default,
                                color = if (item.url.isNotEmpty()) suzentLink else MaterialTheme.colorScheme.onSurface, maxLines = 2, overflow = TextOverflow.Ellipsis)
                            if (item.detail.isNotEmpty()) Text(item.detail, fontSize = PresentationTokens.typeMeta.sp, color = muted, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        }
                    }
                    if (body.more > 0) Text(stringResource(R.string.tool_more, body.more), fontSize = PresentationTokens.typeMeta.sp, color = muted)
                }
            }
            null -> {}
        }
    }
}

private val toolIconDrawables = mapOf(
    "arrow-down-on-square" to R.drawable.ic_tool_arrow_down_on_square, "bolt" to R.drawable.ic_tool_bolt, "calendar-days" to R.drawable.ic_tool_calendar_days,
    "chat-bubble-left-right" to R.drawable.ic_tool_chat_bubble_left_right, "circle-stack" to R.drawable.ic_tool_circle_stack, "clipboard-document-check" to R.drawable.ic_tool_clipboard_document_check,
    "clipboard-document-list" to R.drawable.ic_tool_clipboard_document_list, "clock" to R.drawable.ic_tool_clock, "command-line" to R.drawable.ic_tool_command_line,
    "cpu-chip" to R.drawable.ic_tool_cpu_chip, "cursor-arrow-rays" to R.drawable.ic_tool_cursor_arrow_rays, "document-plus" to R.drawable.ic_tool_document_plus,
    "document-text" to R.drawable.ic_tool_document_text, "eye" to R.drawable.ic_tool_eye, "film" to R.drawable.ic_tool_film,
    "flag" to R.drawable.ic_tool_flag, "folder" to R.drawable.ic_tool_folder, "folder-open" to R.drawable.ic_tool_folder_open,
    "globe-alt" to R.drawable.ic_tool_globe_alt, "magnifying-glass" to R.drawable.ic_tool_magnifying_glass, "no-symbol" to R.drawable.ic_tool_no_symbol,
    "paint-brush" to R.drawable.ic_tool_paint_brush, "paper-airplane" to R.drawable.ic_tool_paper_airplane, "pencil-square" to R.drawable.ic_tool_pencil_square,
    "photo" to R.drawable.ic_tool_photo, "play" to R.drawable.ic_tool_play, "question-mark-circle" to R.drawable.ic_tool_question_mark_circle,
    "signal" to R.drawable.ic_tool_signal, "speaker-wave" to R.drawable.ic_tool_speaker_wave, "squares-2x2" to R.drawable.ic_tool_squares_2x2,
    "stop" to R.drawable.ic_tool_stop, "user-group" to R.drawable.ic_tool_user_group, "wrench-screwdriver" to R.drawable.ic_tool_wrench_screwdriver,
)

/** The tool's own Heroicon, still. */
@Composable
internal fun ToolIconImage(tool: String, color: Color, size: Dp = 18.dp) {
    Icon(painterResource(toolIconDrawables[activityToolIcon(tool)] ?: R.drawable.ic_tool_wrench_screwdriver),
        contentDescription = null, tint = color, modifier = Modifier.size(size))
}

/** Desktop's ToolGroupIcon: the tool's Heroicon, moving while it runs; reasoning keeps the spark. */
@Composable
private fun ActivityToolIcon(part: MessagePart, running: Boolean, color: Color) {
    val reduced = !ValueAnimator.areAnimatorsEnabled()
    val approval = when {
        part.state == "approval-requested" && part.output.isEmpty() -> "pending"
        part.state in listOf("denied", "rejected") -> "denied"
        else -> null
    }
    val animation = if (part.type == "tool") activityToolAnimation(part.toolName, approval, running, part.output.isNotEmpty()) else "none"
    if (part.type != "tool") {
        Canvas(Modifier.size(18.dp)) {
            scale(size.width / 24, size.height / 24, pivot = Offset.Zero) {
                drawPath(Path().apply { moveTo(12f,2f); lineTo(15f,9f); lineTo(22f,12f); lineTo(15f,15f); lineTo(12f,22f); lineTo(9f,15f); lineTo(2f,12f); lineTo(9f,9f); close() }, color, style = Stroke(1.5f))
            }
        }
    } else if (animation != "none") {
        ToolGlyph(part.toolName, animation, color, reduced)
    } else {
        Icon(painterResource(toolIconDrawables[activityToolIcon(part.toolName, approval)] ?: R.drawable.ic_tool_wrench_screwdriver),
            contentDescription = null, tint = color, modifier = Modifier.size(18.dp))
    }
}

@Composable
private fun ToolGlyph(tool: String, animation: String, color: Color, reduced: Boolean) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val frame = remember { mutableStateOf<SuzentBotFrame?>(null) }
    LaunchedEffect(tool, animation, reduced, lifecycle) {
        kotlinx.coroutines.withContext(botDispatcher) {
            val host = SharedBotEngine.host(context)
            val glyph = SharedBotEngine.newGlyph()
            try {
                var seconds = 0.0
                lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
                    var previous = System.nanoTime()
                    while (true) {
                        val now = System.nanoTime()
                        seconds += ((now - previous) / 1_000_000_000.0).coerceAtMost(.05)
                        previous = now
                        frame.value = host.toolFrame(tool, animation, seconds, reduced, glyph)
                        if (reduced) break
                        kotlinx.coroutines.delay(((33_333_334L - (System.nanoTime() - now)) / 1_000_000).coerceAtLeast(1))
                    }
                }
            } finally {
                host.destroyGlyph(glyph)
            }
        }
    }
    Canvas(Modifier.size(18.dp)) { frame.value?.let { drawSuzentBot(it, color) } }
}

/**
 * Single-pass header row layout: measures fixed leading/trailing chrome first, gives [label]
 * priority up to all remaining width (never squashing it), and hands leftover space to [slot]
 * (which draws only when >= 64.dp, capped at 180.dp).
 */
@Composable
private fun ActivityHeaderLayout(
    modifier: Modifier = Modifier,
    gap: Dp = 8.dp,
    leading: @Composable () -> Unit,
    label: @Composable () -> Unit,
    slot: @Composable () -> Unit,
    trailing: @Composable () -> Unit,
) {
    Layout(
        content = {
            Box { leading() }
            Box { label() }
            Box { slot() }
            Box { trailing() }
        },
        modifier = modifier,
    ) { measurables, constraints ->
        val gapPx = gap.roundToPx()
        val loose = constraints.copy(minWidth = 0, minHeight = 0)
        val leadingPlaceable = measurables[0].measure(loose)
        val trailingPlaceable = measurables[3].measure(loose)
        val hasLeading = leadingPlaceable.width > 0
        val hasTrailing = trailingPlaceable.width > 0
        val leadingSpace = if (hasLeading) leadingPlaceable.width + gapPx else 0
        val trailingSpace = if (hasTrailing) trailingPlaceable.width + gapPx else 0
        val labelMax = if (constraints.hasBoundedWidth) {
            (constraints.maxWidth - leadingSpace - trailingSpace).coerceAtLeast(0)
        } else {
            Constraints.Infinity
        }
        val labelPlaceable = measurables[1].measure(loose.copy(maxWidth = labelMax))
        val leftover = if (constraints.hasBoundedWidth) {
            (labelMax - labelPlaceable.width - gapPx).coerceAtLeast(0)
        } else {
            0
        }
        val slotPlaceable = measurables[2].measure(
            Constraints(minWidth = leftover, maxWidth = leftover, minHeight = 0, maxHeight = loose.maxHeight)
        )
        val width = if (constraints.hasBoundedWidth) {
            constraints.maxWidth
        } else {
            leadingSpace + labelPlaceable.width + (if (hasTrailing) trailingSpace else 0)
        }
        val height = max(
            constraints.minHeight,
            max(max(leadingPlaceable.height, labelPlaceable.height), max(slotPlaceable.height, trailingPlaceable.height)),
        )
        layout(width, height) {
            var x = 0
            if (hasLeading) {
                leadingPlaceable.placeRelative(x, (height - leadingPlaceable.height) / 2)
                x += leadingPlaceable.width + gapPx
            }
            labelPlaceable.placeRelative(x, (height - labelPlaceable.height) / 2)
            if (leftover > 0 && slotPlaceable.width > 0) {
                val slotX = (width - trailingSpace - slotPlaceable.width).coerceAtLeast(x + labelPlaceable.width + gapPx)
                slotPlaceable.placeRelative(slotX, (height - slotPlaceable.height) / 2)
            }
            if (hasTrailing) {
                trailingPlaceable.placeRelative(width - trailingPlaceable.width, (height - trailingPlaceable.height) / 2)
            }
        }
    }
}

private fun DrawScope.drawRunningMarks(marks: List<RunningMark>, ink: Color) {
    val px = 1.dp.toPx()
    for (mark in marks) when (mark) {
        is RunningMark.Rect -> drawRoundRect(ink.copy(alpha = mark.alpha.toFloat()), Offset(mark.x.toFloat() * px, mark.y.toFloat() * px),
            Size(mark.width.toFloat() * px, mark.height.toFloat() * px), CornerRadius(mark.radius.toFloat() * px))
        is RunningMark.Frame -> {
            val inset = mark.lineWidth.toFloat() * px / 2
            drawRoundRect(ink.copy(alpha = mark.alpha.toFloat()), Offset(mark.x.toFloat() * px + inset, mark.y.toFloat() * px + inset),
                Size((mark.width - mark.lineWidth).toFloat() * px, (mark.height - mark.lineWidth).toFloat() * px), CornerRadius(mark.radius.toFloat() * px),
                style = Stroke(mark.lineWidth.toFloat() * px))
        }
        is RunningMark.Dot -> drawCircle(ink.copy(alpha = mark.alpha.toFloat()), mark.radius.toFloat() * px, Offset(mark.x.toFloat() * px, mark.y.toFloat() * px))
        is RunningMark.Ring -> drawCircle(ink.copy(alpha = mark.alpha.toFloat()), mark.radius.toFloat() * px, Offset(mark.x.toFloat() * px, mark.y.toFloat() * px),
            style = Stroke(mark.lineWidth.toFloat() * px))
        is RunningMark.Line -> drawLine(ink.copy(alpha = mark.alpha.toFloat()), Offset(mark.x1.toFloat() * px, mark.y1.toFloat() * px),
            Offset(mark.x2.toFloat() * px, mark.y2.toFloat() * px), mark.width.toFloat() * px, StrokeCap.Round,
            if (mark.dashed) PathEffect.dashPathEffect(floatArrayOf(2 * px, 3 * px)) else null)
        is RunningMark.Band -> {
            val start = mark.x.toFloat() * px
            val stops = mark.stops.zip(mark.alphas).map { (stop, alpha) -> stop.toFloat() to ink.copy(alpha = alpha.toFloat()) }.toTypedArray()
            drawRect(Brush.horizontalGradient(*stops, startX = start, endX = start + mark.width.toFloat() * px),
                Offset(start, mark.y.toFloat() * px), Size(mark.width.toFloat() * px, mark.height.toFloat() * px))
        }
    }
}

/** Desktop's row-wide running surface (`generic` sweep / `browser` top bar), timed from when it started. */
@Composable
private fun Modifier.runningSurface(kind: String?, ink: Color): Modifier {
    if (kind == null) return this
    val reduced = !ValueAnimator.areAnimatorsEnabled()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    var seconds by remember(kind) { mutableDoubleStateOf(if (reduced) 1.2 else 0.0) }
    LaunchedEffect(kind, reduced, lifecycle) {
        if (!reduced) lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            // Redraw at 30fps like iOS: a 120Hz panel would otherwise repaint four times as often.
            var previous = 0L
            var pending = 0.0
            while (true) withFrameNanos { now ->
                if (previous != 0L) pending += ((now - previous) / 1_000_000_000.0).coerceAtMost(.05)
                previous = now
                if (pending >= 1.0 / 30) {
                    seconds += pending
                    pending = 0.0
                }
            }
        }
    }
    return clipToBounds().drawBehind {
        val px = 1.dp.toPx()
        drawRunningMarks(runningScene(kind, seconds, size.width / px.toDouble(), size.height / px.toDouble()), ink)
    }
}

/** In-flow running tool sketch slot: claims remaining row width (up to 180.dp) and hides below 64.dp so text never overlaps. */
@Composable
private fun RunningSurfaceSlot(kind: String?, ink: Color) {
    if (kind == null) return
    val reduced = !ValueAnimator.areAnimatorsEnabled()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    var seconds by remember(kind) { mutableDoubleStateOf(if (reduced) 1.2 else 0.0) }
    LaunchedEffect(kind, reduced, lifecycle) {
        if (!reduced) lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            var previous = 0L
            var pending = 0.0
            while (true) withFrameNanos { now ->
                if (previous != 0L) pending += ((now - previous) / 1_000_000_000.0).coerceAtMost(.05)
                previous = now
                if (pending >= 1.0 / 30) {
                    seconds += pending
                    pending = 0.0
                }
            }
        }
    }
    Canvas(Modifier.fillMaxWidth().height(24.dp).clipToBounds()) {
        val px = 1.dp.toPx()
        val availDp = size.width / px.toDouble()
        val slotDp = minOf(availDp, RunningSurfaceLayout.MAX_SLOT_WIDTH)
        if (slotDp < RunningSurfaceLayout.MIN_SLOT_WIDTH) return@Canvas
        val offsetPx = ((availDp - slotDp) * px).toFloat()
        translate(left = offsetPx) {
            drawRunningMarks(runningScene(kind, seconds, slotDp, size.height / px.toDouble(), inSlot = true), ink)
        }
    }
}

/** Desktop's reasoning-thinking-label: a pale notch sweeping across the word while an ink bar wipes over it. */
@Composable
private fun ThinkingLabel(text: String, color: Color, fontSize: TextUnit, fontWeight: FontWeight, modifier: Modifier = Modifier) {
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
    if (reduced) { Text(text, modifier, color = color, fontSize = fontSize, fontWeight = fontWeight, maxLines = 1, overflow = TextOverflow.Ellipsis); return }
    var width by remember { mutableFloatStateOf(0f) }
    val frame = thinkingLabelFrame(seconds)
    // The sweep image is four words wide; background-position p puts its left edge at -3p of the word.
    val start = (-3 * frame.sweep).toFloat() * width
    val faint = color.copy(alpha = color.alpha * .15f)
    val brush = if (width <= 0f) SolidColor(color) else Brush.horizontalGradient(
        0f to color, .4f to color, .47f to faint, .53f to faint, .6f to color, 1f to color, startX = start, endX = start + 4 * width)
    Text(text, modifier.onSizeChanged { width = it.width.toFloat() }.drawWithContent {
        drawContent()
        if (frame.barEnd > frame.barStart) {
            val bleed = fontSize.toPx() * .15f
            drawRect(color, Offset(size.width * frame.barStart.toFloat(), -bleed), Size(size.width * (frame.barEnd - frame.barStart).toFloat(), size.height + 2 * bleed))
        }
    }, style = TextStyle(brush = brush, fontSize = fontSize, fontWeight = fontWeight), maxLines = 1, overflow = TextOverflow.Ellipsis)
}

@Composable
private fun railTotals(parts: List<MessagePart>, live: Boolean): String =
    activitySummary(parts, live).map { (kind, count) ->
        stringResource(when (kind) {
            "running" -> R.string.rail_summary_running
            "commands" -> R.string.rail_summary_commands
            "read" -> R.string.rail_summary_read
            "changed" -> R.string.rail_summary_changed
            "searches" -> R.string.rail_summary_searches
            "web" -> R.string.rail_summary_web
            "delegated" -> R.string.rail_summary_delegated
            "agents" -> R.string.rail_summary_agents
            "tasks" -> R.string.rail_summary_tasks
            "memory" -> R.string.rail_summary_memory
            "skills" -> R.string.rail_summary_skills
            "tools" -> R.string.rail_summary_tools
            "failed" -> R.string.rail_summary_failed
            else -> R.string.rail_summary_other
        }, count)
    }.joinToString(" · ")

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RailSheet(state: RailSheetState) {
    val target = state.target ?: return
    ModalBottomSheet(onDismissRequest = state::close, shape = suzentSheetShape(), dragHandle = { SuzentSheetHandle() }, containerColor = MaterialTheme.colorScheme.surface,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        val rows = remember(target.parts) { activityRows(target.parts) }
        // Opens on the latest step, and keeps following new steps while the turn runs.
        val list = rememberLazyListState(initialFirstVisibleItemIndex = rows.lastIndex.coerceAtLeast(0))
        LaunchedEffect(rows.size) { if (target.live && rows.isNotEmpty()) list.animateScrollToItem(rows.lastIndex) }
        val accent = activityToneColor(activityHeaderTone(target.parts, target.live, target.current))
        Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp).padding(bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(railTotals(target.parts, target.live).ifEmpty { stringResource(R.string.activity_label) }, modifier = Modifier.weight(1f),
                fontSize = PresentationTokens.typeLabel.sp, fontWeight = FontWeight.Medium, color = accent, maxLines = 2, overflow = TextOverflow.Ellipsis)
            Text(stringResource(R.string.activity_steps, activityStepCount(target.parts)), fontSize = 10.sp, fontFamily = FontFamily.Monospace, color = accent)
        }
        Box(Modifier.fillMaxWidth().height(1.dp).background(MaterialTheme.colorScheme.onSurface.copy(alpha = .1f)))
        // A fixed share of the screen, so the list scrolls inside it and the latest step sits at the bottom edge.
        val height = (LocalConfiguration.current.screenHeightDp * .6f).dp
        LazyColumn(state = list, modifier = Modifier.fillMaxWidth().heightIn(max = height), contentPadding = PaddingValues(start = 12.dp, end = 12.dp, top = 4.dp, bottom = 24.dp)) {
            itemsIndexed(rows, key = { index, part -> "$index:${part.toolCallId}" }) { index, part ->
                ToolActivityBlock(part, target.live, index == rows.lastIndex, target.current, first = index == 0)
            }
        }
    }
}
