package com.suzent.mobile

import androidx.compose.ui.draw.clip
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.text.NumberFormat
import java.util.Locale

/** The desktop sidebar's plan and context sections, sized for a phone bottom sheet or a tablet side column. */
@Composable
fun ChatInfoPanel(
    model: MobileModel,
    chatId: String,
    modifier: Modifier = Modifier,
    openChat: (String, String) -> Unit = { _, _ -> },
) {
    var overview by remember(chatId) { mutableStateOf<ChatOverview?>(null) }
    var loaded by remember(chatId) { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val running = model.streaming || model.selected?.running == true
    val canManage = model.device?.permissions?.manageChats == true
    val reloadNow: suspend () -> Unit = {
        model.overview(chatId)?.let { overview = it }
        loaded = true
    }
    LaunchedEffect(chatId, running) {
        while (true) {
            model.overview(chatId)?.let { overview = it }
            loaded = true
            // Other conversations can move while Regent itself is idle.
            delay(if (running || model.selected?.isRegent == true) 4_000 else 15_000)
        }
    }
    Column(modifier.background(MaterialTheme.colorScheme.surface)) {
        // Closing is the sheet's drag or the header toggle, so the title stands alone.
        Text(stringResource(if (model.selected?.isRegent == true) R.string.regent_name else R.string.chat_info),
            Modifier.fillMaxWidth()
            .padding(horizontal = PresentationTokens.spacePage.dp).padding(top = 2.dp, bottom = 4.dp).semantics { heading() },
            style = MaterialTheme.typography.titleMedium)
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState())
            .padding(horizontal = PresentationTokens.spacePage.dp).padding(top = 8.dp, bottom = PresentationTokens.spacePage.dp),
            verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceLarge.dp)) {
            val current = overview
            when {
                current != null -> {
                    if (model.selected?.isRegent == true) {
                        RegentWorkQueue(
                            rows = current.workQueue,
                            canManage = canManage,
                            openChat = openChat,
                            onResolve = { targetId ->
                                scope.launch {
                                    if (model.resolveQueuedChat(targetId)) reloadNow()
                                }
                            },
                        )
                        val wakeups = current.regentPanel?.wakeups.orEmpty()
                        if (wakeups.isNotEmpty()) {
                            RegentWakeupsSection(
                                wakeups = wakeups,
                                canManage = canManage,
                                onCancelWakeup = { jobId ->
                                    if (model.cancelRegentWakeup(jobId)) reloadNow()
                                },
                            )
                        }
                    }
                    else PlanSection(current)
                    ContextSection(current.context)
                }
                loaded -> Text(stringResource(R.string.chat_info_unavailable), color = MaterialTheme.colorScheme.onSurfaceVariant)
                else -> Box(Modifier.fillMaxWidth().padding(top = PresentationTokens.spaceLarge.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
                }
            }
        }
    }
}

private const val WAITING_PREVIEW = 4
private const val RUNNING_PREVIEW = 3

/**
 * Mobile-first Regent work queue: project filter, waiting chats (blocking first), expandable running chats,
 * task progress, relative timestamps, and swipe-to-resolve matching the home board.
 */
@Composable
private fun RegentWorkQueue(
    rows: List<ChatOverview.WorkChat>?,
    canManage: Boolean,
    openChat: (String, String) -> Unit,
    onResolve: (String) -> Unit,
) {
    var selectedProject by remember { mutableStateOf<String?>(null) }
    var showAllWaiting by remember { mutableStateOf(false) }
    var showAllRunning by remember { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceSmall.dp)) {
        InfoSectionHeader(stringResource(R.string.regent_work_queue), rows?.takeIf { it.isNotEmpty() }?.size?.toString())
        when {
            rows == null -> Text(stringResource(R.string.regent_queue_unavailable), color = MaterialTheme.colorScheme.onSurfaceVariant)
            else -> {
                val projectNames = rows.mapNotNull { it.projectName?.takeIf(String::isNotBlank) }.distinct().sorted()
                val activeProject = selectedProject?.takeIf { it in projectNames }
                if (projectNames.size > 1) {
                    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        RegentFilterChip(stringResource(R.string.regent_filter_all), rows.size, activeProject == null) {
                            selectedProject = null
                        }
                        projectNames.forEach { name ->
                            val count = rows.count { it.projectName == name }
                            RegentFilterChip(name, count, activeProject == name) {
                                selectedProject = if (activeProject == name) null else name
                            }
                        }
                    }
                }
                val filtered = if (activeProject == null) rows else rows.filter { it.projectName == activeProject }
                if (filtered.isEmpty()) {
                    Text(stringResource(R.string.regent_queue_empty), color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                val waiting = filtered.filter { it.state == "waiting" }
                    .sortedBy { if (it.blocksChat) 0 else 1 }
                val running = filtered.filter { it.state == "running" }
                if (waiting.isNotEmpty()) {
                    Text(stringResource(R.string.regent_queue_waiting, waiting.size), fontWeight = FontWeight.SemiBold,
                        fontSize = PresentationTokens.typeCaption.sp)
                    (if (showAllWaiting || activeProject != null) waiting else waiting.take(WAITING_PREVIEW)).forEach {
                        RegentQueueRow(it, canManage, openChat, onResolve)
                    }
                    if (activeProject == null && waiting.size > WAITING_PREVIEW) Text(
                        if (showAllWaiting) stringResource(R.string.approval_show_less)
                        else stringResource(R.string.regent_queue_more, waiting.size - WAITING_PREVIEW),
                        Modifier.clickable(role = Role.Button) { showAllWaiting = !showAllWaiting }.padding(vertical = 6.dp),
                        fontSize = PresentationTokens.typeMeta.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                if (running.isNotEmpty()) {
                    Text(stringResource(R.string.regent_queue_running, running.size), Modifier.padding(top = 4.dp),
                        fontWeight = FontWeight.SemiBold, fontSize = PresentationTokens.typeCaption.sp)
                    (if (showAllRunning || activeProject != null) running else running.take(RUNNING_PREVIEW)).forEach {
                        RegentQueueRow(it, canManage, openChat, onResolve)
                    }
                    if (activeProject == null && running.size > RUNNING_PREVIEW) Text(
                        if (showAllRunning) stringResource(R.string.approval_show_less)
                        else stringResource(R.string.regent_queue_more, running.size - RUNNING_PREVIEW),
                        Modifier.clickable(role = Role.Button) { showAllRunning = !showAllRunning }.padding(vertical = 6.dp),
                        fontSize = PresentationTokens.typeMeta.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}

@Composable
internal fun RegentFilterChip(label: String, count: Int, active: Boolean, onClick: () -> Unit) {
    val dark = isSystemInDarkTheme()
    val blockBg = if (dark) suzentYellow() else Color(PresentationTokens.black)
    val blockFg = if (dark) Color.Black else Color.White
    Box(Modifier
        .background(if (active) blockBg else MaterialTheme.colorScheme.surface, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control))
        .border(1.dp, if (active) blockBg else suzentLine, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control))
        .clickable(role = Role.Button, onClick = onClick)
        .padding(horizontal = 10.dp, vertical = 6.dp)) {
        Text("$label · $count", fontSize = PresentationTokens.typeMeta.sp,
            fontWeight = if (active) FontWeight.Bold else FontWeight.Medium,
            color = if (active) blockFg else MaterialTheme.colorScheme.onSurface)
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun RegentQueueRow(
    chat: ChatOverview.WorkChat,
    canManage: Boolean,
    openChat: (String, String) -> Unit,
    onResolve: (String) -> Unit,
) {
    val view = LocalView.current
    var menuOpen by remember { mutableStateOf(false) }
    val kindReason = @Composable { kind: String? -> when (kind) {
        "question" -> stringResource(R.string.regent_queue_question)
        "approval" -> stringResource(R.string.regent_queue_approval)
        null -> null
        else -> stringResource(R.string.regent_queue_input)
    } }
    val reason = if (chat.state == "waiting") {
        chat.waitingReason?.takeIf { it.isNotBlank() }
            ?: kindReason(chat.waitingKind?.takeIf { it != "reply" })
            ?: chat.summary?.takeIf { it.isNotBlank() }
            ?: kindReason(chat.waitingKind)
    } else chat.summary?.takeIf { it.isNotBlank() }
    val totalTasks = chat.openTasks + chat.doneTasks
    val meta = listOfNotNull(
        chat.projectName?.takeIf { it.isNotBlank() },
        if (totalTasks > 0) stringResource(R.string.board_tasks_progress, chat.doneTasks, totalTasks) else null,
    ).joinToString(" · ")
    val resolvable = canManage && !chat.blocksChat
    val resolveLabel = stringResource(R.string.board_mark_resolved)
    SuzentSwipeRow(
        enableLeading = false,
        enableTrailing = resolvable,
        leadingColor = Color.Transparent,
        trailingColor = Color(PresentationTokens.green),
        onLeading = {},
        onTrailing = {
            view.suzentHaptic(SuzentHaptic.Confirm)
            onResolve(chat.chatId)
        },
        leading = {},
        trailing = {
            Text(stringResource(R.string.board_resolve), color = Color.Black, fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
        },
    ) {
        Box(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface)) {
            Row(Modifier.fillMaxWidth().heightIn(min = 48.dp)
                .combinedClickable(
                    role = Role.Button,
                    onClickLabel = chat.title,
                    onClick = { openChat(chat.chatId, chat.title) },
                    onLongClick = { view.suzentHaptic(SuzentHaptic.LongPress); menuOpen = true },
                )
                .semantics {
                    if (resolvable) customActions = listOf(CustomAccessibilityAction(resolveLabel) { onResolve(chat.chatId); true })
                }
                .padding(vertical = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = Alignment.Top) {
                Box(Modifier.padding(top = 5.dp)) {
                    ChatStatusMark(if (chat.state == "running") "running" else chat.waitingKind ?: "reply")
                }
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(chat.title, fontSize = PresentationTokens.typeLabel.sp, fontWeight = FontWeight.Medium, maxLines = 1,
                            overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                        chat.lastActiveAt?.let {
                            Text(relativeStamp(it), fontSize = PresentationTokens.typeMeta.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
                        }
                    }
                    if (reason != null) Text(reason, fontSize = PresentationTokens.typeMeta.sp, maxLines = 2,
                        overflow = TextOverflow.Ellipsis, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    if (meta.isNotEmpty()) Text(meta, fontSize = PresentationTokens.typeMeta.sp, maxLines = 1,
                        overflow = TextOverflow.Ellipsis, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            DropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }) {
                DropdownMenuItem(
                    text = { Text(stringResource(R.string.board_open_chat)) },
                    onClick = { menuOpen = false; openChat(chat.chatId, chat.title) },
                )
                if (canManage) {
                    DropdownMenuItem(
                        text = { Text(resolveLabel) },
                        enabled = resolvable,
                        onClick = { menuOpen = false; onResolve(chat.chatId) },
                    )
                }
            }
        }
    }
}

/** Scheduled wake-ups shown only when pending, with trailing swipe-to-cancel. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun RegentWakeupsSection(
    wakeups: List<ChatOverview.RegentPanel.Wakeup>,
    canManage: Boolean,
    onCancelWakeup: suspend (Int) -> Unit,
) {
    val scope = rememberCoroutineScope()
    val view = LocalView.current
    var cancellingId by remember { mutableStateOf<Int?>(null) }
    Column(verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceSmall.dp)) {
        InfoSectionHeader(stringResource(R.string.regent_wakeups_title), wakeups.size.toString())
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            wakeups.forEach { wakeup ->
                val busy = cancellingId == wakeup.id
                val cancellable = canManage && !busy
                val cancelLabel = stringResource(R.string.regent_cancel_wakeup)
                var menuOpen by remember { mutableStateOf(false) }
                val triggerCancel = {
                    cancellingId = wakeup.id
                    scope.launch { try { onCancelWakeup(wakeup.id) } finally { cancellingId = null } }
                }
                SuzentSwipeRow(
                    enableLeading = false,
                    enableTrailing = cancellable,
                    leadingColor = Color.Transparent,
                    trailingColor = MaterialTheme.colorScheme.error,
                    onLeading = {},
                    onTrailing = {
                        view.suzentHaptic(SuzentHaptic.Reject)
                        triggerCancel()
                    },
                    leading = {},
                    trailing = {
                        Text(stringResource(R.string.regent_cancel), color = MaterialTheme.colorScheme.onError,
                            fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                    },
                ) {
                    Box(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface)
                        .alpha(if (busy) PresentationTokens.disabledAlpha.toFloat() else 1f)) {
                        Column(Modifier.fillMaxWidth().heightIn(min = 44.dp)
                            .combinedClickable(
                                enabled = cancellable,
                                onClick = {},
                                onLongClick = { view.suzentHaptic(SuzentHaptic.LongPress); menuOpen = true },
                            )
                            .semantics {
                                if (cancellable) customActions = listOf(CustomAccessibilityAction(cancelLabel) { triggerCancel(); true })
                            }
                            .padding(vertical = 6.dp),
                            verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Text(wakeup.nextRunAt?.let { relativeStamp(it) } ?: wakeup.schedule,
                                fontSize = PresentationTokens.typeMeta.sp, fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace)
                            Text(wakeup.name, fontSize = PresentationTokens.typeLabel.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                            wakeup.lastError?.takeIf(String::isNotBlank)?.let { err ->
                                Text(err, fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.error,
                                    maxLines = 2, overflow = TextOverflow.Ellipsis)
                            }
                        }
                        DropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }) {
                            DropdownMenuItem(
                                text = { Text(cancelLabel) },
                                onClick = { menuOpen = false; triggerCancel() },
                            )
                        }
                    }
                }
            }
        }
    }
}

/**
 * Desktop's ChatStatusMark: a blocking question or approval is a yellow dot, an ordinary wait a grey outline,
 * running a pulsing blue dot, idle a quiet grey dot and resolved a muted borderless checkmark.
 */
@Composable
fun ChatStatusMark(kind: String) {
    if (kind == "resolved") {
        Icon(
            painterResource(R.drawable.ic_message_check),
            contentDescription = null,
            modifier = Modifier.size(14.dp),
            tint = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        return
    }
    val shape = androidx.compose.foundation.shape.CircleShape
    val dark = androidx.compose.foundation.isSystemInDarkTheme()
    val base = Modifier.size(8.dp)
    when (kind) {
        "approval", "question" -> Box(base.background(suzentYellow(), shape))
        "running" -> {
            val alpha = if (android.animation.ValueAnimator.areAnimatorsEnabled()) {
                val pulse by rememberInfiniteTransition(label = "status mark")
                    .animateFloat(1f, .5f, infiniteRepeatable(tween(1000), RepeatMode.Reverse), label = "pulse")
                pulse
            } else 1f
            Box(base.graphicsLayer { this.alpha = alpha }.background(suzentLink, shape))
        }
        "idle" -> Box(base.background(MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = .35f), shape))
        else -> Box(base.border(2.dp, Color(if (dark) 0xFFA3A3A3 else 0xFF737373), shape))
    }
}

@Composable
private fun InfoSectionHeader(title: String, trailing: String? = null) {
    Column {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(title.uppercase(Locale.getDefault()), Modifier.weight(1f), fontWeight = FontWeight.ExtraBold,
                fontSize = PresentationTokens.typeSidebarSection.sp, letterSpacing = 1.6.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (trailing != null) Text(trailing, fontFamily = FontFamily.Monospace, fontSize = PresentationTokens.typeMeta.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        HorizontalDivider(Modifier.padding(top = 6.dp), color = suzentRowDivider)
    }
}

@Composable
private fun planColor(status: String): Color = when (status) {
    "completed" -> Color(PresentationTokens.green)
    "in_progress" -> suzentYellow()
    "blocked" -> MaterialTheme.colorScheme.error
    else -> suzentSelection
}

@Composable
private fun PlanSection(overview: ChatOverview) {
    Column(verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
        InfoSectionHeader(stringResource(R.string.plan), if (overview.tasks.isEmpty()) null else "${overview.completedCount}/${overview.tasks.size}")
        overview.goal?.let { goal ->
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(goal.objective, style = MaterialTheme.typography.titleMedium)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    val active = goal.status == "active"
                    Text(stringResource(when (goal.status) {
                        "active" -> R.string.plan_in_progress
                        "paused" -> R.string.plan_paused
                        "completed" -> R.string.plan_completed
                        else -> R.string.plan_not_started
                    }), Modifier.background(if (active) suzentYellow() else suzentSelection).padding(horizontal = 6.dp, vertical = 2.dp),
                        fontSize = PresentationTokens.typeLabel.sp, fontWeight = FontWeight.SemiBold,
                        color = if (active) Color.Black else MaterialTheme.colorScheme.onSurface)
                    val turns = goal.turnsElapsed
                    val max = goal.maxTurns
                    if (turns != null && max != null && max > 0) Text(stringResource(R.string.plan_turns, turns, max),
                        fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        if (overview.tasks.isEmpty()) {
            if (overview.goal == null) Text(stringResource(R.string.plan_empty), style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        } else {
            Row(Modifier.fillMaxWidth().clearAndSetSemantics {}, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                overview.tasks.forEach { Box(Modifier.weight(1f).height(6.dp).background(planColor(it.status), androidx.compose.foundation.shape.CircleShape)) }
            }
            Column(verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceRow.dp)) {
                overview.tasks.forEach { PlanTaskRow(it) }
            }
        }
    }
}

@Composable
private fun PlanTaskRow(task: ChatOverview.PlanTask) {
    val status = stringResource(when (task.status) {
        "completed" -> R.string.plan_done
        "in_progress" -> R.string.plan_in_progress
        "blocked" -> R.string.plan_blocked
        "cancelled" -> R.string.plan_cancelled
        else -> R.string.plan_not_started
    })
    Row(Modifier.semantics(mergeDescendants = true) { contentDescription = "${task.title}, $status" }) {
        Box(Modifier.padding(top = 6.dp).size(8.dp).background(planColor(task.status), CircleShape)
            .border(1.dp, MaterialTheme.colorScheme.outline.copy(alpha = if (task.status == "pending") 0.4f else 0f), CircleShape))
        Column(Modifier.padding(start = 10.dp)) {
            Text(task.title, fontSize = PresentationTokens.typeChat.sp,
                textDecoration = if (task.status == "cancelled") TextDecoration.LineThrough else null,
                color = if (task.isDone) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface)
            val detail = when {
                task.status == "in_progress" -> task.activeForm?.takeIf { it.isNotBlank() }
                task.status == "blocked" -> stringResource(R.string.plan_waiting_on_earlier)
                else -> null
            }
            if (detail != null) Text(detail, fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun ContextSection(context: ChatOverview.Context) {
    val dark = isSystemInDarkTheme()
    val palette = listOf(PresentationTokens.blue, PresentationTokens.green, if (dark) PresentationTokens.yellow_dark else PresentationTokens.yellow,
        if (dark) PresentationTokens.muted_dark else PresentationTokens.muted_light, PresentationTokens.gray)
    val swatch = { index: Int -> Color(palette[index % palette.size]) }
    Column(verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
        InfoSectionHeader(stringResource(R.string.context), context.percent?.let(::percentText))
        val used = context.usedTokens
        if (used == null) {
            Text(stringResource(R.string.context_empty), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            return@Column
        }
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            context.percent?.let { Text(percentText(it), fontSize = PresentationTokens.typeTitle.sp, fontWeight = FontWeight.Bold) }
            val limit = context.limit
            Text(if (limit != null) stringResource(R.string.context_used_of, compactTokens(used), compactTokens(limit))
                else stringResource(R.string.context_used, compactTokens(used)),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        context.limit?.takeIf { it > 0 }?.let { limit ->
            val filled = (used.toFloat() / limit).coerceIn(0f, 1f)
            val total = context.categories.sumOf { it.tokens }
            Row(Modifier.fillMaxWidth().height(10.dp).clip(androidx.compose.foundation.shape.CircleShape).background(suzentSelection).clearAndSetSemantics {}) {
                if (total > 0) context.categories.forEachIndexed { index, category ->
                    val share = filled * category.tokens / total
                    if (share > 0f) Box(Modifier.weight(share).fillMaxHeight().background(swatch(index)))
                } else if (filled > 0f) Box(Modifier.weight(filled).fillMaxHeight().background(MaterialTheme.colorScheme.onSurface))
                if (filled < 1f) Box(Modifier.weight(1f - filled).fillMaxHeight())
            }
        }
        if (context.categories.isNotEmpty()) Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            context.categories.forEachIndexed { index, category ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(10.dp).background(swatch(index), androidx.compose.foundation.shape.CircleShape))
                    Text(stringResource(categoryLabel(category.id)), Modifier.weight(1f).padding(start = 10.dp), style = MaterialTheme.typography.bodyMedium)
                    Text(compactTokens(category.tokens), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        context.reserveTokens?.takeIf { it > 0 }?.let {
            Text(stringResource(R.string.context_reserve, compactTokens(it)), fontSize = PresentationTokens.typeLabel.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

private fun categoryLabel(id: String): Int = when (id) {
    "messages" -> R.string.context_messages
    "tool_results" -> R.string.context_tool_results
    "system_tools" -> R.string.context_system_tools
    "mcp_tools" -> R.string.context_mcp_tools
    "system_prompt" -> R.string.context_system_prompt
    "skills" -> R.string.context_skills
    "memory" -> R.string.context_memory
    "repository" -> R.string.context_repository
    else -> R.string.context_other
}

internal fun percentText(percent: Double): String =
    if (percent >= 1 || percent == 0.0) "${Math.round(percent)}%" else "<1%"

internal fun compactTokens(tokens: Int): String = when {
    tokens >= 1_000_000 -> trimmed(tokens / 1_000_000.0) + "M"
    tokens >= 1_000 -> trimmed(tokens / 1_000.0) + "k"
    else -> tokens.toString()
}

private fun trimmed(value: Double): String = NumberFormat.getNumberInstance(Locale.ROOT).apply {
    maximumFractionDigits = if (value < 100) 1 else 0
}.format(value)

/** Tablets keep the panel beside the conversation, like the desktop's right sidebar. */
@Composable
fun ChatInfoColumn(model: MobileModel, chatId: String, openChat: (String, String) -> Unit) {
    Row(Modifier.fillMaxHeight()) {
        androidx.compose.material3.VerticalDivider(thickness = PresentationTokens.borderWidthHeavy.dp, color = MaterialTheme.colorScheme.outline)
        ChatInfoPanel(model, chatId, Modifier.width(PresentationTokens.sidebarWidth.dp).fillMaxSize(), openChat)
    }
}

/** The desktop's sidebar glyph, turned to the edge the panel opens from: a frame whose panel fills in while it is open. */
@Composable
fun PanelToggleIcon(open: Boolean, bottom: Boolean, modifier: Modifier = Modifier) {
    val tint = androidx.compose.material3.LocalContentColor.current
    val divider by androidx.compose.animation.core.animateFloatAsState(if (open) 15f else 16.5f, label = "divider")
    val fill by androidx.compose.animation.core.animateFloatAsState(if (open) 0.22f else 0f, label = "fill")
    androidx.compose.foundation.Canvas(modifier.size(24.dp)) {
        val unit = size.width / 24
        val stroke = 2 * unit
        val start = if (bottom) Offset(4 * unit, divider * unit) else Offset(divider * unit, 4 * unit)
        val end = if (bottom) Offset(20 * unit, divider * unit) else Offset(divider * unit, 20 * unit)
        if (fill > 0f) drawRect(tint.copy(alpha = fill), topLeft = start,
            size = if (bottom) Size(16 * unit, (20 - divider) * unit) else Size((20 - divider) * unit, 16 * unit))
        drawRoundRect(tint, topLeft = Offset(4 * unit, 4 * unit), size = Size(16 * unit, 16 * unit),
            cornerRadius = CornerRadius(2 * unit), style = Stroke(stroke))
        drawLine(tint, start, end, stroke)
    }
}
