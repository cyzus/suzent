package com.suzent.mobile

import android.animation.ValueAnimator
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalAccessibilityManager
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

/** Server categories by source, reachable from the filter menu beside the primary scope. */
private enum class InboxSource(val category: String, val label: Int) {
    ALL("all", R.string.mailbox_all_sources),
    NOTIFICATIONS("notifications", R.string.mailbox_notifications),
    EXTERNAL("external", R.string.mailbox_external),
    AGENT("agent", R.string.mailbox_agent),
}

private val MailboxScope.label: Int get() = when (this) {
    MailboxScope.UNREAD -> R.string.mailbox_scope_unread
    MailboxScope.ALL -> R.string.mailbox_all
    MailboxScope.NEEDS_YOU -> R.string.mailbox_scope_needs_you
}

private val MailboxDay.label: Int get() = when (this) {
    MailboxDay.TODAY -> R.string.mailbox_today
    MailboxDay.YESTERDAY -> R.string.mailbox_yesterday
    MailboxDay.EARLIER -> R.string.mailbox_earlier
}

@Composable
fun MailboxView(model: MobileModel, openChat: (Chat) -> Unit) {
    var showTasks by rememberSaveable { mutableStateOf(false) }
    var openThread by rememberSaveable(model.device?.id) { mutableStateOf<String?>(null) }
    val reduceMotion = remember { !ValueAnimator.areAnimatorsEnabled() }
    LaunchedEffect(model.device?.id) { model.refreshMailbox().join() }
    BackHandler(enabled = openThread != null || showTasks) { if (openThread != null) openThread = null else showTasks = false }
    openThread?.let { key ->
        Box(Modifier.fillMaxSize().statusBarsPadding()) {
            MailboxThreadDetail(model, key, back = { openThread = null }, openChat = openChat)
        }
        return
    }
    Box(Modifier.fillMaxSize().statusBarsPadding().background(MaterialTheme.colorScheme.background)) {
        Column(Modifier.fillMaxSize()) {
            InboxHeader(model, showTasks, toggleTasks = { showTasks = !showTasks })
            if (showTasks) InboxTasks(model, openChat)
            else if (!model.mailboxSupported) SuzentEmptyState(stringResource(R.string.mailbox_unsupported), R.drawable.ic_inbox)
            else {
                InboxFilters(model)
                InboxList(model, open = { openThread = it })
            }
        }
        AnimatedVisibility(model.mailboxUndo != null && !showTasks, Modifier.align(Alignment.BottomCenter),
            enter = if (reduceMotion) fadeIn(tween(0)) else fadeIn(tween(160)) + slideInVertically(tween(200)) { it / 2 },
            exit = if (reduceMotion) fadeOut(tween(0)) else fadeOut(tween(120)) + slideOutVertically(tween(160)) { it / 2 }) {
            MailboxUndoToast { model.undoMailboxArchive() }
        }
    }
}

@Composable
private fun InboxHeader(model: MobileModel, showTasks: Boolean, toggleTasks: () -> Unit) {
    val ink = MaterialTheme.colorScheme.onSurface
    var menu by remember { mutableStateOf(false) }
    Box(Modifier.fillMaxWidth().heightIn(min = 60.dp)) {
        Column(Modifier.align(Alignment.Center).padding(horizontal = 96.dp, vertical = 10.dp),
            horizontalAlignment = Alignment.CenterHorizontally) {
            Text(stringResource(if (showTasks) R.string.tab_tasks else R.string.mailbox_title),
                fontSize = 18.sp, fontWeight = FontWeight.Bold, modifier = Modifier.semantics { heading() })
            ActiveDesktopLabel(model)
        }
        if (showTasks) SuzentIconButton(toggleTasks, stringResource(R.string.mailbox_title),
            Modifier.align(Alignment.CenterStart).padding(start = 6.dp)) {
            Icon(painterResource(R.drawable.ic_chat_back), null, tint = ink)
        } else {
            val interaction = remember { MutableInteractionSource() }
            val pressed by interaction.collectIsPressedAsState()
            Row(Modifier.align(Alignment.CenterStart).padding(start = 6.dp).heightIn(min = 44.dp)
                .background(if (pressed) ink.copy(alpha = .07f) else Color.Transparent)
                .clickable(interaction, null, role = Role.Button, onClick = toggleTasks).padding(horizontal = 10.dp),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                Icon(painterResource(R.drawable.ic_clock), null, Modifier.size(16.dp), tint = ink)
                Text(stringResource(R.string.tab_tasks), fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.SemiBold, color = ink)
            }
            if (model.mailboxSupported) Box(Modifier.align(Alignment.CenterEnd).padding(end = 6.dp)) {
                SuzentIconButton({ menu = true }, stringResource(R.string.mailbox_more)) {
                    Icon(painterResource(R.drawable.ic_more), null, Modifier.size(20.dp), tint = ink)
                }
                SuzentMenu(menu, { menu = false }) {
                    SuzentMenuItem(stringResource(R.string.mailbox_read_all), R.drawable.ic_mail_open,
                        enabled = model.mailbox.unread > 0 && !model.mailboxBusy) { menu = false; model.readMailbox() }
                    SuzentMenuItem(stringResource(R.string.refresh), R.drawable.ic_message_retry) { menu = false; model.refresh() }
                }
            }
        }
    }
    HorizontalDivider(color = suzentLine)
}

@Composable
private fun InboxFilters(model: MobileModel) {
    val source = InboxSource.entries.firstOrNull { it.category == model.mailboxCategory } ?: InboxSource.ALL
    var menu by remember { mutableStateOf(false) }
    val sourceLabel = stringResource(source.label)
    Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 8.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        SuzentSegmentedTabs(MailboxScope.entries, model.mailboxScope, { model.mailboxScope = it }, { stringResource(it.label) },
            Modifier.weight(1f))
        Box {
            SuzentIconButton({ menu = true }, stringResource(R.string.mailbox_filter_source),
                Modifier.semantics { stateDescription = sourceLabel }, enabled = !model.mailboxBusy) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(painterResource(R.drawable.ic_filter), null, Modifier.size(22.dp))
                    if (source != InboxSource.ALL) Box(Modifier.align(Alignment.TopEnd).offset(x = 4.dp, y = (-2).dp).size(8.dp)
                        .background(suzentYellow(), androidx.compose.foundation.shape.CircleShape)
                        .border(1.dp, MaterialTheme.colorScheme.outline, androidx.compose.foundation.shape.CircleShape))
                }
            }
            SuzentMenu(menu, { menu = false }) {
                InboxSource.entries.forEach { option ->
                    SuzentMenuItem(stringResource(option.label), sourceIcon(option), selected = option == source) {
                        menu = false
                        if (option != source) model.changeMailbox(option.category)
                    }
                }
            }
        }
    }
}

private fun sourceIcon(source: InboxSource): Int = when (source) {
    InboxSource.ALL -> R.drawable.ic_inbox
    InboxSource.NOTIFICATIONS -> R.drawable.ic_bell
    InboxSource.EXTERNAL -> R.drawable.ic_globe
    InboxSource.AGENT -> R.drawable.ic_tool_chat_bubble_left_right
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalFoundationApi::class)
@Composable
private fun ColumnScope.InboxList(model: MobileModel, open: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var refreshing by remember { mutableStateOf(false) }
    val threads = mailboxVisibleThreads(mailboxThreads(model.mailbox.items), model.mailboxScope, model.mailboxArchived)
    val sections = mailboxSections(threads)
    PullToRefreshBox(isRefreshing = refreshing, modifier = Modifier.weight(1f), onRefresh = {
        refreshing = true
        scope.launch { try { model.refresh().join() } finally { refreshing = false } }
    }) {
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 88.dp)) {
            model.mailboxError?.let { error -> item {
                Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
                    Text(error, color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
                    SuzentTextButton({ model.refreshMailbox() }) { Text(stringResource(R.string.refresh)) }
                }
            } }
            if (threads.isEmpty() && model.mailboxError == null) item {
                if (model.mailboxLoading) MailboxLoadingRows() else InboxEmpty(model)
            }
            sections.forEach { section ->
                stickyHeader(key = "day:${section.day}") {
                    Text(stringResource(section.day.label).uppercase(), Modifier.fillMaxWidth()
                        .background(MaterialTheme.colorScheme.background)
                        .padding(start = 20.dp, end = 20.dp, top = 14.dp, bottom = 6.dp).semantics { heading() },
                        fontSize = 11.sp, fontWeight = FontWeight.SemiBold, fontFamily = FontFamily.Monospace,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                items(section.threads, key = { it.key }) { thread ->
                    InboxRow(model, thread, open)
                    if (thread.key == threads.last().key) LaunchedEffect(thread.key, model.mailbox.hasMore) {
                        if (model.mailbox.hasMore) model.loadMoreMailbox()
                    }
                }
            }
            if (model.mailboxLoading && threads.isNotEmpty()) item {
                Box(Modifier.fillMaxWidth().padding(vertical = 16.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onSurface)
                }
            }
            if (model.device?.permissions?.allChats != true) item {
                Text(stringResource(R.string.mailbox_scoped), Modifier.fillMaxWidth().padding(horizontal = 32.dp, vertical = 16.dp),
                    fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
            }
        }
    }
}

@Composable
private fun InboxEmpty(model: MobileModel) {
    val (icon, message) = when (model.mailboxScope) {
        MailboxScope.UNREAD -> R.drawable.ic_message_check to R.string.mailbox_caught_up
        MailboxScope.NEEDS_YOU -> R.drawable.ic_message_check to R.string.mailbox_nothing_needs_you
        MailboxScope.ALL -> R.drawable.ic_inbox to R.string.mailbox_empty
    }
    Column(Modifier.fillMaxWidth().padding(top = 40.dp), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(4.dp)) {
        SuzentEmptyState(stringResource(message), icon)
        if (model.mailbox.hasMore) SuzentAction(stringResource(R.string.mailbox_load_older), { model.loadMoreMailbox() }, compact = true)
        else if (model.mailboxScope != MailboxScope.ALL)
            SuzentAction(stringResource(R.string.mailbox_show_all), { model.mailboxScope = MailboxScope.ALL }, compact = true, quiet = true)
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun InboxRow(model: MobileModel, thread: MailboxThread, open: (String) -> Unit) {
    val view = LocalView.current
    var menu by remember { mutableStateOf(false) }
    var menuAnchor by remember { mutableStateOf<Offset?>(null) }
    val unread = thread.isUnread
    val canToggleRead = unread || (model.mailboxUnreadSupported && thread.latest.status == "notified")
    val readLabel = stringResource(if (unread) R.string.mailbox_mark_read else R.string.mailbox_mark_unread)
    val archiveLabel = stringResource(R.string.mailbox_archive)
    val openLabel = stringResource(R.string.mailbox_open)
    fun toggleRead() = if (unread) model.readMailbox(thread.unreadIds) else model.unreadMailbox(listOf(thread.latest.id))
    val undoMillis = archiveUndoMillis()
    fun archive() = model.archiveMailbox(thread, undoMillis)
    val ink = MaterialTheme.colorScheme.background
    Box {
        SuzentSwipeRow(enableLeading = canToggleRead && !model.mailboxBusy, enableTrailing = true,
            leadingColor = Color(PresentationTokens.blue), trailingColor = MaterialTheme.colorScheme.onSurface,
            onLeading = { view.suzentHaptic(SuzentHaptic.Confirm); toggleRead() },
            onTrailing = { view.suzentHaptic(SuzentHaptic.Confirm); archive() },
            leading = { SwipeLabel(readLabel, if (unread) R.drawable.ic_mail_open else R.drawable.ic_mail, Color.White) },
            trailing = { SwipeLabel(archiveLabel, R.drawable.ic_archive, ink) }) {
            Box(Modifier.background(MaterialTheme.colorScheme.background)
                .recordPressInWindow { menuAnchor = it }
                .combinedClickable(onLongClickLabel = stringResource(R.string.mailbox_actions), onLongClick = {
                    view.suzentHaptic(SuzentHaptic.LongPress); menu = true
                }, onClick = { open(thread.key) })
                .semantics {
                    customActions = listOfNotNull(
                        CustomAccessibilityAction(readLabel) { toggleRead(); true }.takeIf { canToggleRead },
                        CustomAccessibilityAction(archiveLabel) { archive(); true },
                    )
                }) {
                MailboxThreadRow(thread, thread.latest.chatId?.let { model.mailboxChats[it] })
            }
        }
        SuzentMenu(menu, { menu = false }, menuAnchor) {
            SuzentMenuItem(openLabel, R.drawable.ic_open_external) { menu = false; open(thread.key) }
            if (canToggleRead) SuzentMenuItem(readLabel, if (unread) R.drawable.ic_mail_open else R.drawable.ic_mail,
                enabled = !model.mailboxBusy) { menu = false; toggleRead() }
            SuzentMenuItem(archiveLabel, R.drawable.ic_archive) { menu = false; archive() }
        }
    }
}

@Composable
private fun SwipeLabel(label: String, icon: Int, tint: Color) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Icon(painterResource(icon), null, Modifier.size(18.dp), tint = tint)
        Text(label, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = tint)
    }
}

/** Four seconds to undo; longer when an accessibility service asks for more time to act. */
@Composable
private fun archiveUndoMillis(): Long =
    LocalAccessibilityManager.current?.calculateRecommendedTimeoutMillis(4000L, containsIcons = false, containsText = true,
        containsControls = true) ?: 4000L

@Composable
private fun MailboxUndoToast(undo: () -> Unit) {
    val shape = RoundedCornerShape(PresentationTokens.radiusCard.dp)
    val dark = androidx.compose.foundation.isSystemInDarkTheme()
    val fill = if (dark) MaterialTheme.colorScheme.surface else MaterialTheme.colorScheme.onSurface
    val text = if (dark) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.background
    Row(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 12.dp, vertical = 12.dp)
        .background(fill, shape).border(1.dp, MaterialTheme.colorScheme.outline, shape).padding(start = 16.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Icon(painterResource(R.drawable.ic_archive), null, Modifier.size(18.dp), tint = text)
        Text(stringResource(R.string.mailbox_archived), Modifier.weight(1f).padding(start = 10.dp, top = 12.dp, bottom = 12.dp),
            fontSize = PresentationTokens.typeCaption.sp, color = text)
        TextButton(undo, Modifier.heightIn(min = PresentationTokens.controlHeight.dp), shape = androidx.compose.ui.graphics.RectangleShape) {
            Text(stringResource(R.string.mailbox_undo), fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.Bold,
                color = suzentYellow())
        }
    }
}

/** Placeholder rows in the shape of real ones while the first page loads. */
@Composable
private fun MailboxLoadingRows() {
    val block = MaterialTheme.colorScheme.onSurface.copy(alpha = .07f)
    val label = stringResource(R.string.mailbox_loading)
    Column(Modifier.fillMaxWidth().semantics(mergeDescendants = true) { stateDescription = label }) {
        repeat(5) { index ->
            Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 14.dp), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Box(Modifier.size(36.dp).background(block, RoundedCornerShape(PresentationTokens.radiusControl.dp)))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Box(Modifier.fillMaxWidth(.4f).height(10.dp).background(block))
                    Box(Modifier.fillMaxWidth(if (index % 2 == 0) .85f else .7f).height(14.dp).background(block))
                    Box(Modifier.fillMaxWidth(.95f).height(10.dp).background(block))
                }
            }
            HorizontalDivider(Modifier.padding(start = 68.dp, end = 20.dp), thickness = 1.dp, color = suzentRowDivider)
        }
    }
}
