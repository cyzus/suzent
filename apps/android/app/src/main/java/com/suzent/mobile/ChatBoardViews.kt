package com.suzent.mobile

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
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
 * The desktop's board marks: an outline square while a chat waits on a reply, a yellow one while it needs
 * an answer or approval, blue while it runs, and green once resolved.
 */
@Composable
internal fun ChatBoardMark(row: ChatBoardRow, modifier: Modifier = Modifier) {
    val shape = RoundedCornerShape(2.dp)
    val pulse = if (row.state == ChatBoardRow.State.RUNNING && !reduceMotion()) {
        val transition = rememberInfiniteTransition(label = "board-running")
        val value by transition.animateFloat(1f, .35f, infiniteRepeatable(tween(900), RepeatMode.Reverse), label = "board-pulse")
        value
    } else 1f
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val (fill, outline, width) = when (row.state) {
        ChatBoardRow.State.WAITING -> if (row.blocksChat) Triple(suzentYellow(), Color.Black.copy(alpha = .25f), 1.dp)
            else Triple(Color.Transparent, muted, 2.dp)
        ChatBoardRow.State.RUNNING -> Triple(suzentLink, Color.Transparent, 0.dp)
        ChatBoardRow.State.IDLE -> Triple(muted.copy(alpha = .35f), Color.Transparent, 0.dp)
        ChatBoardRow.State.RESOLVED -> Triple(Color(PresentationTokens.green), Color.Black.copy(alpha = .15f), 1.dp)
    }
    Box(modifier.size(12.dp).alpha(pulse).background(fill, shape).border(width, outline, shape))
}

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
    val meta = listOfNotNull(
        label.takeIf { waiting },
        if (total > 0) stringResource(R.string.board_tasks_progress, row.doneTasks, total) else null,
        row.projectName,
    ).joinToString(" · ").ifEmpty { null }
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
                .background(if (pressed) suzentYellow() else if (selected) selection else Color.Transparent,
                    RoundedCornerShape(PresentationTokens.radiusControl.dp))
                .combinedClickable(
                    interactionSource = interaction,
                    indication = null,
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
                .heightIn(min = 60.dp).padding(horizontal = 12.dp, vertical = 13.dp),
                horizontalArrangement = Arrangement.spacedBy(ChatRowLeadSpacing)) {
                Box(Modifier.width(ChatRowLeadWidth), contentAlignment = Alignment.TopCenter) {
                    ChatBoardMark(row, Modifier.padding(top = 5.dp))
                }
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(row.title, fontSize = 16.5.sp, lineHeight = 22.sp, fontWeight = FontWeight.Medium,
                            color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f))
                        row.lastActiveAt?.let {
                            Text(relativeStamp(it), fontSize = 12.5.sp, fontWeight = FontWeight.Medium, maxLines = 1,
                                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(start = 8.dp))
                        }
                    }
                    reason?.let {
                        Text(it, fontSize = 14.5.sp, lineHeight = 20.sp, maxLines = if (waiting) 2 else 1, overflow = TextOverflow.Ellipsis,
                            color = if (waiting) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    meta?.let {
                        Text(it, fontSize = 13.sp, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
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

/** Every chat row on the home list shares one leading column, so pins and board marks line up. */
internal val ChatRowLeadWidth = 12.dp
internal val ChatRowLeadSpacing = 10.dp

/** A home row's left edge, where its leading column starts: the row's outer and inner padding. Headings line up with it. */
internal val ChatRowEdge = 8.dp + 12.dp

/** A quiet sentence-case heading for the home list, with an optional count after a dot. */
@Composable
internal fun ChatListHeading(label: String, count: Int? = null) {
    Text(if (count != null) "$label · $count" else label, fontWeight = FontWeight.SemiBold, fontSize = 13.sp,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.fillMaxWidth().padding(start = ChatRowEdge, top = 14.dp, bottom = 4.dp).semantics { heading() })
}
