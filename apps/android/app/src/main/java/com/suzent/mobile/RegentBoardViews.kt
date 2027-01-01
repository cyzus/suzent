package com.suzent.mobile

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.combinedClickable
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.customActions
import androidx.compose.foundation.border
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.CircularProgressIndicator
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
import androidx.compose.ui.platform.LocalConfiguration
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle

/**
 * Regent's tasks on a page of their own, opened from its chat: the work it coordinates, as on desktop's Regent
 * sidebar, without the plain recent chats the home list also carries. Waiting comes first, questions and approvals
 * ahead; resolved chats fold away at the end.
 */
@Composable
fun RegentBoardPage(model: MobileModel, close: () -> Unit, open: (String, String) -> Unit) {
    BackHandler(onBack = close)
    val canManage = model.device?.permissions?.manageChats == true
    var edit by remember { mutableStateOf<RegentEdit?>(null) }
    edit?.let { RegentEditSheet(model, it) { edit = null } }
    var completedStep by remember { mutableStateOf<Pair<Int, Int>?>(null) }
    LaunchedEffect(completedStep) {
        if (completedStep != null) {
            kotlinx.coroutines.delay(3500L)
            completedStep = null
        }
    }
    var project by rememberSaveable { mutableStateOf<String?>(null) }
    var resolvedOpen by rememberSaveable { mutableStateOf(false) }
    val rows = model.board.filter { it.state != ChatBoardRow.State.IDLE || it.todo?.kind == "review" }
    val projects = regentProjectCounts(rows, model.nextSteps)
    val activeProject = project?.takeIf { it in projects }
    val shown = if (activeProject == null) rows else rows.filter { it.projectName == activeProject }
    val brief = rememberRegentBrief(model.selected?.messages.orEmpty(),
        model.board.filter { activeProject == null || it.projectName == activeProject })?.takeIf { it.talkedToday }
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
            RegentTodoCard(model, item, Modifier.padding(horizontal = 12.dp).padding(bottom = 12.dp),
                edit = { edit = it }, sent = { completedStep = todo.id to R.string.regent_reply_sent })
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
                    RegentFilterChip(stringResource(R.string.regent_filter_all), rows.size + model.nextSteps.size, activeProject == null) { project = null }
                    projects.forEach { (name, count) ->
                        RegentFilterChip(name, count, activeProject == name) {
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
                item(key = "steps-heading") {
                    Row(Modifier.padding(start = ChatRowEdge, top = 14.dp, bottom = 4.dp).semantics(mergeDescendants = true) { heading() },
                        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        RegentMark(size = 20.dp)
                        Text("${stringResource(R.string.regent_next_steps)} · ${steps.size}", fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                items(steps, key = { "step:${it.id}" }) { step ->
                    RegentStepCard(model, step, showProject = activeProject == null, close = close, edit = { edit = it }) {
                        completedStep = step.id to R.string.regent_step_dismissed
                    }
                }
            }
            if (running.isNotEmpty()) {
                item(key = "running-heading") { ChatListHeading(stringResource(R.string.board_running), running.size) }
                items(running, key = { "running:${it.chatId}" }) { row(it) }
            }
            if (waiting.isEmpty() && running.isEmpty() && reviews.isEmpty() && steps.isEmpty() && brief == null) item(key = "empty") {
                SuzentEmptyState(stringResource(R.string.regent_queue_empty), R.drawable.ic_tool_clipboard_document_list,
                    Modifier.padding(top = 48.dp))
            }
            if (brief != null) item(key = "brief") {
                RegentDailyBrief(brief, folded = true, enabled = !model.busy, open = open)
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
        Box(Modifier.navigationBarsPadding()) {
            if (model.error == null) completedStep?.let { (_, message) ->
                SuzentToast(stringResource(message), R.drawable.ic_message_check)
            }
            SuzentErrorHost(model)
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun RegentStepCard(model: MobileModel, step: RegentStep, showProject: Boolean, close: () -> Unit,
                           edit: (RegentEdit) -> Unit, dismissed: () -> Unit) {
    var menu by remember { mutableStateOf(false) }
    var revealed by remember { mutableStateOf(false) }
    val enabled = !model.busy && model.pendingStep == null
    val canDismiss = enabled && model.canDismissStep
    val canStart = enabled && model.canStartStep && !model.regentRunning && validSuggestionText(step.message)
    val dismissLabel = stringResource(R.string.regent_step_dismiss)
    val shape = RoundedCornerShape(MobileRadius.control)
    val dismiss = {
        menu = false
        revealed = false
        model.dismissStep(step, dismissed)
    }
    val actionColor = MaterialTheme.colorScheme.surfaceVariant
    SuzentSwipeRow(enableLeading = revealed, enableTrailing = canDismiss && !revealed,
        leadingColor = Color.Transparent, trailingColor = actionColor, onLeading = { revealed = false },
        onTrailing = { revealed = true }, modifier = Modifier.padding(horizontal = 8.dp, vertical = 6.dp).clip(shape),
        leading = {}, trailing = { Text(dismissLabel, color = MaterialTheme.colorScheme.onSurfaceVariant) }) {
        Row(Modifier.fillMaxWidth().background(actionColor), verticalAlignment = Alignment.CenterVertically) {
            val clickable = if (canStart || canDismiss) Modifier.combinedClickable(
                role = Role.Button,
                onClickLabel = if (canStart && !revealed) stringResource(R.string.regent_step_start) else null,
                onClick = {
                    if (revealed) revealed = false
                    else if (!canStart) menu = true
                    else model.startStep(step, step.message, close)
                },
                onLongClick = { menu = true },
            ) else Modifier
            Column(Modifier.weight(1f).clip(shape).background(MaterialTheme.colorScheme.surface)
                .border(1.dp, suzentHairline, shape).then(clickable).semantics(mergeDescendants = true) {
                    if (canDismiss) customActions = listOf(CustomAccessibilityAction(dismissLabel) { dismiss(); true })
                }.padding(14.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                Text(step.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                Text(step.why, fontSize = 14.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = if (canStart) 2 else Int.MAX_VALUE, overflow = TextOverflow.Ellipsis)
                if (showProject && !step.projectName.isNullOrBlank()) {
                    Text(step.projectName, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                if (model.pendingStep == step.id) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                DropdownMenu(expanded = menu && (canStart || canDismiss), onDismissRequest = { menu = false }) {
                    if (canStart) DropdownMenuItem(text = { Text(stringResource(R.string.regent_edit_send)) },
                        onClick = {
                            menu = false
                            edit(RegentEdit(step.message) { message, done ->
                                model.startStep(step, message) { done(); close() }
                            })
                        })
                    if (canDismiss) DropdownMenuItem(text = { Text(dismissLabel) }, onClick = dismiss)
                }
            }
            if (revealed && canDismiss) SuzentTextButton(onClick = dismiss) { Text(dismissLabel) }
        }
    }
}

internal class RegentEdit(val text: String, val send: (String, () -> Unit) -> Unit)

@Composable
internal fun RegentEditSheet(model: MobileModel, edit: RegentEdit, close: () -> Unit) {
    var text by remember(edit) { mutableStateOf(edit.text) }
    val invalid = text.trimStart().startsWith("/")
    SuzentInputSheet(title = stringResource(R.string.regent_edit_send), value = text,
        onValueChange = { if (!model.busy) text = it }, placeholder = stringResource(R.string.message),
        saveLabel = stringResource(R.string.send), saveEnabled = !model.busy && validSuggestionText(text),
        dismiss = { if (!model.busy) close() }, save = { edit.send(text, close) }, multiline = true,
        errorMessage = if (invalid) stringResource(R.string.regent_no_command) else model.error)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun RegentTodoCard(model: MobileModel, row: ChatBoardRow, modifier: Modifier = Modifier,
                            edit: (RegentEdit) -> Unit, sent: () -> Unit = {}) {
    val todo = row.todo ?: return
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(todo.title, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
        todo.outcome?.takeIf(String::isNotBlank)?.let {
            Text(it, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (model.canReplyTo(row)) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            todo.options.forEachIndexed { index, option ->
                RegentReplyOption(option, enabled = !model.busy && validSuggestionText(option),
                    choose = { model.answerTodo(row, index, null, sent) },
                    edit = {
                        edit(RegentEdit(option) { message, done ->
                            model.answerTodo(row, index, message) { done(); sent() }
                        })
                    })
            }
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun RegentReplyOption(option: String, enabled: Boolean, choose: () -> Unit, edit: () -> Unit) {
    var expanded by remember(option) { mutableStateOf(false) }
    var truncated by remember(option) { mutableStateOf(false) }
    val shape = RoundedCornerShape(10.dp)
    Row(Modifier.background(MaterialTheme.colorScheme.surface, shape).border(1.dp, suzentHairline, shape),
        verticalAlignment = Alignment.CenterVertically) {
        Row(Modifier.weight(1f, fill = false).heightIn(min = 48.dp).combinedClickable(role = Role.Button, enabled = enabled,
            onClickLabel = stringResource(R.string.send), onClick = choose,
            onLongClickLabel = stringResource(R.string.regent_edit_send), onLongClick = edit).padding(12.dp),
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

@Composable
internal fun rememberRegentBrief(turns: List<ChatMessage>, rows: List<ChatBoardRow>): RegentBrief? {
    val now by produceState(ZonedDateTime.now()) {
        while (true) {
            val next = if (value.hour < 5) value else value.plusDays(1)
            val boundary = next.withHour(5).withMinute(0).withSecond(0).withNano(0)
            kotlinx.coroutines.delay(java.time.Duration.between(value, boundary).toMillis() + 1)
            value = ZonedDateTime.now()
        }
    }
    return remember(turns, rows, now) { regentBrief(turns, rows, now) }
}

@Composable
internal fun RegentDailyBrief(brief: RegentBrief, folded: Boolean, enabled: Boolean, open: (String, String) -> Unit) {
    var expanded by rememberSaveable(brief.since, folded) { mutableStateOf(!folded) }
    val locale = LocalConfiguration.current.locales[0]
    val date = brief.since.format(DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM).withLocale(locale))
    Column(Modifier.fillMaxWidth().border(1.dp, suzentHairline, RoundedCornerShape(MobileRadius.control)).padding(12.dp)) {
        Row(Modifier.fillMaxWidth().clickable(role = Role.Button) { expanded = !expanded }.heightIn(min = 44.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(R.string.regent_brief), fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
            Text(stringResource(R.string.regent_brief_since, date), Modifier.weight(1f), fontSize = 12.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            SuzentChevron(expanded)
        }
        if (expanded) {
            brief.items.forEach { row ->
                Row(Modifier.fillMaxWidth().clickable(enabled = enabled, role = Role.Button) { open(row.chatId, row.title) }
                    .heightIn(min = 48.dp).padding(vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Box(Modifier.padding(top = 3.dp).size(14.dp), contentAlignment = Alignment.Center) {
                        ChatStatusMark(if (row.finished) "resolved" else "idle")
                    }
                    Column(Modifier.weight(1f)) {
                        Text(row.title, maxLines = 1, overflow = TextOverflow.Ellipsis, fontSize = 14.sp)
                        (row.todo?.outcome?.takeIf(String::isNotBlank) ?: row.summary)?.let {
                            Text(it.replace("**", "").replace("`", ""), maxLines = 2, overflow = TextOverflow.Ellipsis,
                                fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                    row.prNumber?.let { Text("#$it", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                }
            }
            val counts = listOfNotNull(
                if (brief.more > 0) stringResource(R.string.board_more, brief.more) else null,
                if (brief.running > 0) stringResource(R.string.regent_queue_running, brief.running) else null,
                if (brief.waiting > 0) stringResource(R.string.regent_queue_waiting, brief.waiting) else null,
            )
            if (counts.isNotEmpty()) Text(counts.joinToString(" · "), fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
