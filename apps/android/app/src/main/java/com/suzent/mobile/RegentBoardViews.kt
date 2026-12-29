package com.suzent.mobile

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * Regent's tasks on a page of their own, opened from its chat: the work it coordinates, as on desktop's Regent
 * sidebar, without the plain recent chats the home list also carries. Waiting comes first, questions and approvals
 * ahead; resolved chats fold away at the end.
 */
@Composable
fun RegentBoardPage(model: MobileModel, close: () -> Unit, open: (String, String) -> Unit) {
    BackHandler(onBack = close)
    val canManage = model.device?.permissions?.manageChats == true
    var project by rememberSaveable { mutableStateOf<String?>(null) }
    var resolvedOpen by rememberSaveable { mutableStateOf(false) }
    val rows = model.board.filter { it.state != ChatBoardRow.State.IDLE || it.todo?.kind == "review" }
    val projects = rows.mapNotNull { it.projectName?.takeIf(String::isNotBlank) }.distinct().sorted()
    val activeProject = project?.takeIf { it in projects }
    val shown = if (activeProject == null) rows else rows.filter { it.projectName == activeProject }
    val waiting = shown.withIndex().filter { it.value.state == ChatBoardRow.State.WAITING }
        .sortedWith(compareBy({ if (it.value.blocksChat) 0 else 1 }, { it.index })).map { it.value }
    val reviews = shown.filter { it.todo?.kind == "review" }
    val steps = model.nextSteps.filter { activeProject == null || it.projectName == activeProject }
    val running = shown.filter { it.state == ChatBoardRow.State.RUNNING }
    val resolved = shown.filter { it.state == ChatBoardRow.State.RESOLVED }
    val row: @Composable (ChatBoardRow) -> Unit = { item ->
        ChatBoardRowView(item, selected = false, enabled = !model.busy, canManage = canManage,
            resolve = { model.resolveBoardChat(item.chatId, it) }) { open(item.chatId, item.title) }
        item.todo?.let { todo ->
            RegentTodoCard(todo, !model.busy && model.device?.permissions?.send == true,
                Modifier.padding(horizontal = 12.dp).padding(bottom = 12.dp)) { option ->
                model.prepareReply(item, option)
                open(item.chatId, item.title)
            }
        }
    }
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).statusBarsPadding()) {
        Box(Modifier.fillMaxWidth().padding(horizontal = 4.dp).heightIn(min = 52.dp), contentAlignment = Alignment.Center) {
            SuzentIconButton(onClick = close, label = stringResource(R.string.back), modifier = Modifier.align(Alignment.CenterStart)) {
                Icon(painterResource(R.drawable.ic_chat_back), contentDescription = null, modifier = Modifier.size(24.dp))
            }
            Text(stringResource(R.string.regent_tasks), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onBackground)
        }
        HorizontalDivider(thickness = 1.dp, color = suzentHairline)
        LazyColumn(Modifier.weight(1f).fillMaxWidth(), contentPadding = PaddingValues(start = 8.dp, end = 8.dp, bottom = 24.dp)) {
            if (projects.size > 1) item(key = "projects") {
                Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp).padding(top = 12.dp),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    RegentFilterChip(stringResource(R.string.regent_filter_all), rows.size, activeProject == null) { project = null }
                    projects.forEach { name ->
                        RegentFilterChip(name, rows.count { it.projectName == name }, activeProject == name) {
                            project = if (activeProject == name) null else name
                        }
                    }
                }
            }
            if (waiting.isNotEmpty()) {
                item(key = "waiting-heading") { ChatListHeading(stringResource(R.string.board_waiting), waiting.size) }
                items(waiting, key = { "waiting:${it.chatId}" }) { row(it) }
            }
            if (reviews.isNotEmpty()) {
                item(key = "reviews-heading") { ChatListHeading(stringResource(R.string.regent_reviews), reviews.size) }
                items(reviews, key = { "review:${it.chatId}" }) { row(it) }
            }
            if (steps.isNotEmpty()) {
                item(key = "steps-heading") { ChatListHeading(stringResource(R.string.regent_next_steps), steps.size) }
                items(steps, key = { "step:${it.id}" }) { step ->
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        step.projectName?.let { Text(it, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                        Text(step.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                        Text(step.why, fontSize = 14.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
            if (running.isNotEmpty()) {
                item(key = "running-heading") { ChatListHeading(stringResource(R.string.board_running), running.size) }
                items(running, key = { "running:${it.chatId}" }) { row(it) }
            }
            if (waiting.isEmpty() && running.isEmpty() && reviews.isEmpty() && steps.isEmpty()) item(key = "empty") {
                SuzentEmptyState(stringResource(R.string.regent_queue_empty), R.drawable.ic_tool_clipboard_document_list,
                    Modifier.padding(top = 48.dp))
            }
            if (resolved.isNotEmpty()) {
                item(key = "resolved-heading") {
                    Row(Modifier.fillMaxWidth().heightIn(min = 44.dp).clickable(role = Role.Button) { resolvedOpen = !resolvedOpen }
                        .padding(start = ChatRowEdge), verticalAlignment = Alignment.CenterVertically) {
                        Text("${stringResource(R.string.board_resolved)} · ${resolved.size}", fontWeight = FontWeight.SemiBold,
                            fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        SuzentChevron(resolvedOpen, Modifier.padding(start = 6.dp), size = 12.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                if (resolvedOpen) items(resolved, key = { "resolved:${it.chatId}" }) { row(it) }
            }
        }
    }
}

@Composable
internal fun RegentTodoCard(todo: RegentTodo, canReply: Boolean, modifier: Modifier = Modifier, choose: (String) -> Unit) {
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(todo.title, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
        todo.outcome?.takeIf(String::isNotBlank)?.let {
            Text(it, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (canReply) todo.options.forEach { option ->
            var expanded by remember(todo.id, option) { mutableStateOf(false) }
            var truncated by remember(todo.id, option) { mutableStateOf(false) }
            val shape = RoundedCornerShape(10.dp)
            Row(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface, shape).border(1.dp, suzentHairline, shape),
                verticalAlignment = Alignment.CenterVertically) {
                Row(Modifier.weight(1f).heightIn(min = 48.dp).clickable(role = Role.Button,
                    onClickLabel = stringResource(R.string.regent_add_draft)) { choose(option) }.padding(12.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("↗", fontSize = 14.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(option, fontSize = 14.sp, maxLines = if (expanded) Int.MAX_VALUE else 2,
                        overflow = TextOverflow.Ellipsis, onTextLayout = { if (!expanded) truncated = it.hasVisualOverflow })
                }
                if (truncated) SuzentIconButton(onClick = { expanded = !expanded },
                    label = stringResource(if (expanded) R.string.board_show_less else R.string.mailbox_expand_body)) {
                    SuzentChevron(expanded, size = 12.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}
