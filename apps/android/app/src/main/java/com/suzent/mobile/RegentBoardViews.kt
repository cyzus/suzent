package com.suzent.mobile

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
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
    val rows = model.board.filter { it.state != ChatBoardRow.State.IDLE }
    val projects = rows.mapNotNull { it.projectName?.takeIf(String::isNotBlank) }.distinct().sorted()
    val activeProject = project?.takeIf { it in projects }
    val shown = if (activeProject == null) rows else rows.filter { it.projectName == activeProject }
    val waiting = shown.withIndex().filter { it.value.state == ChatBoardRow.State.WAITING }
        .sortedWith(compareBy({ if (it.value.blocksChat) 0 else 1 }, { it.index })).map { it.value }
    val running = shown.filter { it.state == ChatBoardRow.State.RUNNING }
    val resolved = shown.filter { it.state == ChatBoardRow.State.RESOLVED }
    val row: @Composable (ChatBoardRow) -> Unit = { item ->
        ChatBoardRowView(item, selected = false, enabled = !model.busy, canManage = canManage,
            resolve = { model.resolveBoardChat(item.chatId, it) }) { open(item.chatId, item.title) }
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
            if (running.isNotEmpty()) {
                item(key = "running-heading") { ChatListHeading(stringResource(R.string.board_running), running.size) }
                items(running, key = { "running:${it.chatId}" }) { row(it) }
            }
            if (waiting.isEmpty() && running.isEmpty()) item(key = "empty") {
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
