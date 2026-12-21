package com.suzent.mobile

import androidx.compose.foundation.LocalIndication
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.res.painterResource
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * The desktop's board marks, as small solid dots: yellow while a chat needs an answer or approval,
 * blue while it runs, and green once resolved.
 */
@Composable
internal fun ChatBoardMark(row: ChatBoardRow, modifier: Modifier = Modifier) {
    val shape = androidx.compose.foundation.shape.CircleShape
    val pulse = if (row.state == ChatBoardRow.State.RUNNING && !reduceMotion()) {
        val transition = rememberInfiniteTransition(label = "board-running")
        val value by transition.animateFloat(1f, .35f, infiniteRepeatable(tween(900), RepeatMode.Reverse), label = "board-pulse")
        value
    } else 1f
    val fill = when (row.state) {
        ChatBoardRow.State.WAITING -> suzentYellow()
        ChatBoardRow.State.RUNNING -> suzentLink
        ChatBoardRow.State.IDLE -> MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = .35f)
        ChatBoardRow.State.RESOLVED -> Color(PresentationTokens.green)
    }
    Box(modifier.size(8.dp).alpha(pulse).background(fill, shape))
}

/** A chat that only waits on a reply gets no mark: its section heading already says so. */
internal fun ChatBoardRow.showsMark(): Boolean = !(state == ChatBoardRow.State.WAITING && !blocksChat)

@Composable
private fun reduceMotion(): Boolean {
    val context = LocalView.current.context
    return remember(context) {
        android.provider.Settings.Global.getFloat(context.contentResolver, android.provider.Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f
    }
}

@Composable
private fun waitingLabel(row: ChatBoardRow): String? = when (row.waitingKind) {
    "question" -> stringResource(R.string.board_reason_question)
    "approval" -> stringResource(R.string.board_reason_approval)
    "task" -> stringResource(R.string.board_reason_task)
    "reply" -> stringResource(R.string.board_reason_reply)
    else -> null
}

/**
 * One chat on the home board: its mark and thread spine, title and age, why it waits or where it stands,
 * and its task progress. Swipe to resolve it, or to reopen a resolved one.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun ChatBoardRowView(
    row: ChatBoardRow,
    selected: Boolean,
    enabled: Boolean,
    canManage: Boolean,
    resolve: (Boolean) -> Unit,
    open: () -> Unit,
) {
    val view = LocalView.current
    val resolved = row.state == ChatBoardRow.State.RESOLVED
    // Desktop parity: a pending question or approval has to be answered in the chat first.
    val resolvable = !resolved && !row.blocksChat
    val waiting = row.state == ChatBoardRow.State.WAITING
    val label = waitingLabel(row)
    val reason = (if (waiting) row.waitingReason ?: row.summary ?: label else row.summary)
        ?.replace("**", "")?.replace("`", "")
    val total = row.openTasks + row.doneTasks
    val tasksLabel = if (total > 0) stringResource(R.string.board_tasks_progress, row.doneTasks, total) else null
    val stateText = when (row.state) {
        ChatBoardRow.State.WAITING -> label ?: stringResource(R.string.board_waiting)
        ChatBoardRow.State.RUNNING -> stringResource(R.string.board_running)
        ChatBoardRow.State.IDLE -> stringResource(R.string.board_idle)
        ChatBoardRow.State.RESOLVED -> stringResource(R.string.board_resolved)
    }
    val resolveLabel = stringResource(R.string.board_mark_resolved)
    val reopenLabel = stringResource(R.string.board_reopen)
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    var menuOpen by remember { mutableStateOf(false) }
    val selection = MaterialTheme.colorScheme.onSurface.copy(alpha = .07f)
    SuzentSwipeRow(enableLeading = enabled && canManage && resolved, enableTrailing = enabled && canManage && resolvable,
        leadingColor = MaterialTheme.colorScheme.onSurface.copy(alpha = .12f), trailingColor = Color(PresentationTokens.green),
        onLeading = { view.suzentHaptic(SuzentHaptic.Confirm); resolve(false) },
        onTrailing = { view.suzentHaptic(SuzentHaptic.Confirm); resolve(true) },
        leading = { Text(reopenLabel, color = MaterialTheme.colorScheme.onSurface, fontWeight = FontWeight.SemiBold, fontSize = 13.sp) },
        trailing = { Text(stringResource(R.string.board_resolve), color = Color.Black, fontWeight = FontWeight.SemiBold, fontSize = 13.sp) }) {
        Box(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background)
            .padding(horizontal = 8.dp, vertical = 2.dp)) {
            Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min)
                .background(if (selected) selection else Color.Transparent,
                    RoundedCornerShape(MobileRadius.control))
                .combinedClickable(
                    interactionSource = interaction,
                    indication = LocalIndication.current,
                    enabled = enabled,
                    role = Role.Button,
                    onClick = open,
                    onLongClick = { view.suzentHaptic(SuzentHaptic.LongPress); menuOpen = true },
                )
                .semantics {
                    stateDescription = stateText
                    if (enabled && canManage) customActions = listOfNotNull(
                        if (resolvable) CustomAccessibilityAction(resolveLabel) { resolve(true); true } else null,
                        if (resolved) CustomAccessibilityAction(reopenLabel) { resolve(false); true } else null,
                    )
                }
                .heightIn(min = 58.dp).padding(horizontal = 12.dp, vertical = 12.dp)) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(row.title, fontSize = 16.5.sp, lineHeight = 22.sp, fontWeight = FontWeight.Medium,
                            color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f))
                        if (row.showsMark()) ChatBoardMark(row, Modifier.padding(start = 8.dp))
                        row.lastActiveAt?.let {
                            Text(chatStamp(it), fontSize = 12.5.sp, fontWeight = FontWeight.Medium, maxLines = 1,
                                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(start = 8.dp))
                        }
                    }
                    reason?.let {
                        Text(it, fontSize = 14.5.sp, lineHeight = 20.sp, maxLines = if (waiting) 2 else 1, overflow = TextOverflow.Ellipsis,
                            color = if (waiting) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    // Icons instead of dot-joined words: the section heading and the mark already say why it waits.
                    if (tasksLabel != null || row.projectName != null) Row(Modifier.padding(top = 2.dp),
                        horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
                        val muted = MaterialTheme.colorScheme.onSurfaceVariant
                        if (tasksLabel != null) Row(Modifier.semantics(mergeDescendants = true) { contentDescription = tasksLabel },
                            horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.CenterVertically) {
                            TaskProgressRing(row.doneTasks, total, muted)
                            Text("${row.doneTasks}/$total", fontSize = 12.5.sp, fontWeight = FontWeight.Medium, color = muted,
                                modifier = Modifier.clearAndSetSemantics {})
                        }
                        row.projectName?.let {
                            Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.CenterVertically) {
                                Icon(painterResource(R.drawable.ic_chat_folder), null, Modifier.size(12.dp), tint = muted)
                                Text(it, fontSize = 12.5.sp, fontWeight = FontWeight.Medium, color = muted,
                                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                            }
                        }
                    }
                }
            }
            DropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }) {
                DropdownMenuItem(text = { Text(stringResource(R.string.board_open_chat)) }, onClick = { menuOpen = false; open() })
                if (canManage) {
                    if (resolved) {
                        DropdownMenuItem(text = { Text(reopenLabel) }, onClick = { menuOpen = false; resolve(false) })
                    } else {
                        DropdownMenuItem(text = { Text(resolveLabel) }, enabled = resolvable, onClick = { menuOpen = false; resolve(true) })
                    }
                }
            }
        }
    }
}

/**
 * A chat waiting on you, as a card at the top of the phone home: why it waits, a button that takes you to answer it,
 * and resolve where nothing in the chat blocks it, so the common next step is one tap from home.
 */
@Composable
internal fun ChatBoardWaitingCard(
    row: ChatBoardRow,
    selected: Boolean,
    enabled: Boolean,
    canManage: Boolean,
    resolve: () -> Unit,
    open: () -> Unit,
) {
    val view = LocalView.current
    val label = waitingLabel(row)
    val reason = (row.waitingReason ?: row.summary ?: label)?.replace("**", "")?.replace("`", "")
    val shape = RoundedCornerShape(MobileRadius.card)
    val controlShape = RoundedCornerShape(MobileRadius.control)
    val action = stringResource(when (row.waitingKind) {
        "question" -> R.string.board_action_answer
        "approval" -> R.string.board_action_review
        else -> R.string.board_action_reply
    })
    val stateText = label ?: stringResource(R.string.board_waiting)
    Column(Modifier.fillMaxWidth().padding(vertical = 4.dp)
        .clip(shape)
        .background(if (selected) MaterialTheme.colorScheme.onSurface.copy(alpha = .07f) else MaterialTheme.colorScheme.surface)
        .border(1.dp, suzentLine, shape)
        .clickable(enabled = enabled, role = Role.Button, onClick = open)
        .semantics { stateDescription = stateText }
        .padding(start = 14.dp, end = 14.dp, top = 12.dp, bottom = 12.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(row.title, fontSize = 16.sp, lineHeight = 22.sp, fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f))
            if (row.showsMark()) ChatBoardMark(row, Modifier.padding(start = 8.dp))
            row.lastActiveAt?.let {
                Text(chatStamp(it), fontSize = 12.5.sp, fontWeight = FontWeight.Medium, maxLines = 1,
                    color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(start = 8.dp))
            }
        }
        reason?.let {
            Text(it, fontSize = 14.sp, lineHeight = 20.sp, maxLines = 2, overflow = TextOverflow.Ellipsis,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = open, enabled = enabled, shape = controlShape,
                colors = ButtonDefaults.buttonColors(containerColor = suzentYellow(), contentColor = Color.Black),
                contentPadding = PaddingValues(horizontal = 16.dp), modifier = Modifier.heightIn(min = 40.dp)) {
                Text(action, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
            }
            // Desktop parity: a pending question or approval has to be answered in the chat first.
            if (canManage && !row.blocksChat) OutlinedButton(onClick = { view.suzentHaptic(SuzentHaptic.Confirm); resolve() },
                enabled = enabled, shape = controlShape, border = BorderStroke(1.dp, suzentLine),
                contentPadding = PaddingValues(horizontal = 16.dp), modifier = Modifier.heightIn(min = 40.dp)) {
                Text(stringResource(R.string.board_mark_resolved), fontSize = 14.sp, color = MaterialTheme.colorScheme.onSurface)
            }
        }
    }
}

/** A home row's left edge, where its leading column starts: the row's outer and inner padding. Headings line up with it. */
internal val ChatRowEdge = 8.dp + 12.dp

/** A quiet sentence-case heading for the home list, with an optional count after a dot. */
@Composable
internal fun ChatListHeading(label: String, count: Int? = null) {
    Text(if (count != null) "$label · $count" else label, fontWeight = FontWeight.SemiBold, fontSize = 13.sp,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.fillMaxWidth().padding(start = ChatRowEdge, top = 14.dp, bottom = 4.dp).semantics { heading() })
}

/** A small ring that fills as a chat's tasks are done. */
@Composable
private fun TaskProgressRing(done: Int, total: Int, color: Color) {
    androidx.compose.foundation.Canvas(Modifier.size(11.dp)) {
        val stroke = androidx.compose.ui.graphics.drawscope.Stroke(width = 2.dp.toPx(), cap = androidx.compose.ui.graphics.StrokeCap.Round)
        val inset = stroke.width / 2
        val arcSize = androidx.compose.ui.geometry.Size(size.width - stroke.width, size.height - stroke.width)
        val topLeft = androidx.compose.ui.geometry.Offset(inset, inset)
        drawArc(color.copy(alpha = .3f), 0f, 360f, false, topLeft, arcSize, style = stroke)
        if (total > 0 && done > 0) drawArc(color, -90f, 360f * done / total, false, topLeft, arcSize, style = stroke)
    }
}
