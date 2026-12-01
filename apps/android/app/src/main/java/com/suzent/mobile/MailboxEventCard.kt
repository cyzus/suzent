package com.suzent.mobile

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** Compact unread count shared by navigation and inbox filters. */
@Composable
internal fun SuzentCountBadge(count: Int, modifier: Modifier = Modifier) {
    Box(modifier.heightIn(min = 18.dp).widthIn(min = 18.dp)
        .background(suzentYellow(), androidx.compose.foundation.shape.CircleShape)
        .padding(horizontal = 5.dp), contentAlignment = Alignment.Center) {
        Text(if (count > 99) "99+" else count.toString(), fontSize = 10.sp, lineHeight = 12.sp,
            fontWeight = FontWeight.Bold, color = Color.Black, maxLines = 1)
    }
}

/** What sent an inbox thread: a kind icon, or the source's initials. */
@Composable
internal fun MailboxSourceMark(item: MailboxItem, size: Dp = 32.dp) {
    val muted = item.status == "unrouted"
    val tint = if (muted) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface
    val icon = when (item.sourceKind) {
        "schedule" -> R.drawable.ic_clock
        "agent_inbox" -> R.drawable.ic_tool_chat_bubble_left_right
        "peer" -> R.drawable.ic_desktop
        "email" -> R.drawable.ic_mail
        else -> if (item.source.equals("github", ignoreCase = true)) R.drawable.ic_github
            else if (item.display.icon == "code") R.drawable.ic_event_branch else null
    }
    val shape = androidx.compose.foundation.shape.RoundedCornerShape(PresentationTokens.radiusControl.dp)
    Box(Modifier.size(size).background(MaterialTheme.colorScheme.surface, shape)
        .border(1.dp, suzentLine, shape), contentAlignment = Alignment.Center) {
        if (icon != null) Icon(painterResource(icon), null, Modifier.size(size * .5f), tint = tint)
        else Text(item.source.filter { it.isLetterOrDigit() }.take(2).uppercase().ifEmpty { "?" }, fontSize = 11.sp,
            fontWeight = FontWeight.SemiBold, fontFamily = FontFamily.Monospace, color = tint)
    }
}

/** Where an inbox event went, styled by what happened to it. */
@Composable
internal fun MailboxStatusPill(status: String, target: Chat?) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val tint = when (status) {
        "error" -> MaterialTheme.colorScheme.error
        "queued" -> suzentWarning
        "notified" -> suzentInfo
        "routed" -> MaterialTheme.colorScheme.onSurface
        else -> muted
    }
    val label = when (status) {
        "error" -> stringResource(R.string.mailbox_status_error)
        "queued" -> stringResource(R.string.mailbox_status_queued)
        "notified" -> stringResource(R.string.mailbox_status_notified)
        "unrouted" -> stringResource(R.string.mailbox_status_unrouted)
        else -> target?.title?.takeIf { it.isNotBlank() } ?: stringResource(R.string.mailbox_status_delivered)
    }
    val icon = when (status) {
        "error" -> R.drawable.ic_alert
        "queued" -> R.drawable.ic_inbox
        "notified" -> R.drawable.ic_bell
        "routed" -> R.drawable.ic_arrow_turn
        else -> null
    }
    val divider = suzentRowDivider
    val plain = status == "routed" || status == "unrouted"
    Row(Modifier.heightIn(min = 20.dp).background(if (plain) Color.Transparent else tint.copy(alpha = .08f))
        .drawBehind {
            val stroke = Stroke(1.dp.toPx(), pathEffect = if (status == "unrouted") PathEffect.dashPathEffect(floatArrayOf(3.dp.toPx(), 2.dp.toPx())) else null)
            val inset = .5.dp.toPx()
            drawRect(if (status == "routed") divider else tint.copy(alpha = .6f), Offset(inset, inset),
                size.copy(size.width - 2 * inset, size.height - 2 * inset), style = stroke)
        }
        .padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        if (icon != null) Icon(painterResource(icon), null, Modifier.size(10.dp), tint = tint)
        Text(label, fontSize = 10.sp, fontFamily = FontFamily.Monospace, color = tint, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
internal fun MailboxThreadRow(thread: MailboxThread, target: Chat?, open: () -> Unit) {
    val latest = thread.latest
    val unread = thread.unreadIds.isNotEmpty()
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val source = latest.display.context ?: latest.display.source
    // Like the desktop row: the title first, then where it came from, how many and how long ago.
    Column {
        Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = open).padding(horizontal = 20.dp, vertical = 14.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            MailboxSourceMark(latest, 36.dp)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (unread) Box(Modifier.padding(top = 6.dp).size(9.dp).background(suzentYellow())
                        .border(1.dp, MaterialTheme.colorScheme.outline))
                    Text(latest.display.title, Modifier.weight(1f), fontSize = 15.sp, lineHeight = 21.sp,
                        fontWeight = if (unread) FontWeight.SemiBold else FontWeight.Medium,
                        color = MaterialTheme.colorScheme.onSurface, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
                Text(listOfNotNull(source, "×${thread.items.size}".takeIf { thread.items.size > 1 }, relativeStamp(latest.createdAt))
                    .joinToString(" · "), fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = muted,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                Box(Modifier.padding(top = 2.dp)) { MailboxStatusPill(latest.status, target) }
            }
        }
        HorizontalDivider(Modifier.padding(start = 68.dp, end = 20.dp), thickness = 1.dp, color = suzentRowDivider)
    }
}

/** How long ago, in the phone's language ("5分钟前", "5 min. ago"); a date once it is older than a week. */
@Composable
internal fun relativeStamp(iso: String): String {
    val time = runCatching { java.time.OffsetDateTime.parse(iso).toInstant().toEpochMilli() }.getOrNull() ?: return iso
    val now = System.currentTimeMillis()
    if (now - time > 7 * android.text.format.DateUtils.DAY_IN_MILLIS) return formattedTimestamp(iso)
    // A desktop clock a little ahead of the phone's still reads as just now, never as "in 6 hours".
    return android.text.format.DateUtils.getRelativeTimeSpanString(minOf(time, now), now, android.text.format.DateUtils.MINUTE_IN_MILLIS,
        android.text.format.DateUtils.FORMAT_ABBREV_RELATIVE).toString()
}

/** One inbox thread on its own page: what it is, where it went, its history and the latest raw event. */
@Composable
internal fun MailboxThreadDetail(model: MobileModel, key: String, back: () -> Unit, openChat: (Chat) -> Unit) {
    val thread = mailboxThreads(model.mailbox.items).firstOrNull { it.key == key }
    LaunchedEffect(key) { thread?.unreadIds?.takeIf { it.isNotEmpty() }?.let { model.readMailbox(it) } }
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val ink = MaterialTheme.colorScheme.onSurface
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(back) { Icon(painterResource(R.drawable.ic_chat_back), stringResource(R.string.mailbox_title), tint = ink) }
            Text(thread?.latest?.display?.source.orEmpty(), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, maxLines = 1)
        }
        HorizontalDivider(thickness = PresentationTokens.borderWidth.dp, color = MaterialTheme.colorScheme.outline)
        if (thread == null) {
            Text(stringResource(R.string.mailbox_event_unavailable), Modifier.padding(32.dp), color = muted, fontSize = 14.sp)
            return@Column
        }
        val latest = thread.latest
        val target = latest.chatId?.let { model.mailboxChats[it] }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp).padding(bottom = 24.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                MailboxSourceMark(latest, 36.dp)
                Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text(latest.display.source, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = ink)
                    latest.display.context?.let { Text(it, fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = muted, maxLines = 1) }
                }
            }
            SelectionContainer {
                Text(latest.display.title, Modifier.padding(top = 16.dp), fontSize = 18.sp, lineHeight = 25.sp, fontWeight = FontWeight.SemiBold, color = ink)
            }
            Row(Modifier.padding(top = 10.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                MailboxStatusPill(latest.status, target)
                Text(formattedTimestamp(latest.createdAt), fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = muted)
            }
            if (latest.chatId != null) {
                MailboxSection(stringResource(R.string.mailbox_destination))
                MailboxConversationRow(target, openChat)
            }
            if (thread.items.size > 1) {
                MailboxSection(stringResource(R.string.mailbox_activity, thread.items.size))
                thread.items.forEachIndexed { index, item ->
                    Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Box(Modifier.size(6.dp).background(if (index == 0) ink else muted.copy(alpha = .5f)))
                        Text(mailboxActivityText(item), Modifier.weight(1f), fontSize = 13.sp, color = ink,
                            fontWeight = if (item.unread) FontWeight.SemiBold else FontWeight.Normal)
                        Text(formattedTimestamp(item.createdAt), fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = muted)
                    }
                    HorizontalDivider(thickness = 1.dp, color = suzentRowDivider.copy(alpha = .6f))
                }
            }
            val card = latest.card?.takeUnless { it.isEmpty }
            if (card != null) MailboxCardView(card, latest.eventType)
            if (latest.payload.isNotBlank()) MailboxRawPayload(latest.payload, latest.eventType, collapsed = card != null)
        }
    }
}

/** The desktop's summary of an event: status badges, labelled facts, commits, the text and a link out. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MailboxCardView(card: MailboxCard, eventType: String) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val uriHandler = androidx.compose.ui.platform.LocalUriHandler.current
    Column(Modifier.padding(top = 20.dp).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (card.badges.isNotEmpty() || eventType.isNotBlank()) FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (eventType.isNotBlank()) Text(eventType, Modifier.border(1.dp, suzentLine).padding(horizontal = 6.dp, vertical = 2.dp),
                fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = muted)
            card.badges.forEach { MailboxBadgeChip(it) }
        }
        if (card.facts.isNotEmpty()) Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            card.facts.forEach { fact ->
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(if (fact.raw) fact.label else mailboxFieldLabel(fact.label), Modifier.width(72.dp), fontSize = 12.sp,
                        color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    SelectionContainer(Modifier.weight(1f)) {
                        Text(fact.value, fontSize = 12.sp, lineHeight = 17.sp, fontFamily = if (fact.mono) FontFamily.Monospace else FontFamily.Default,
                            color = MaterialTheme.colorScheme.onSurface)
                    }
                }
            }
        }
        if (card.commits.isNotEmpty()) Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            card.commits.forEach { commit ->
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(commit.sha, fontSize = 12.sp, fontFamily = FontFamily.Monospace, color = suzentLink)
                    Text(commit.message, Modifier.weight(1f), fontSize = 12.sp, lineHeight = 17.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    commit.author?.let { Text("@$it", fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = muted, maxLines = 1) }
                }
            }
            if (card.moreCommits > 0) Text(stringResource(R.string.mailbox_more_commits, card.moreCommits), fontSize = 12.sp, color = muted)
        }
        card.body?.let { body ->
            var expanded by remember(body) { mutableStateOf(false) }
            val long = body.length > 560 || body.lines().size > 8
            Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.onSurface.copy(alpha = .04f))
                .drawBehind { drawRect(suzentYellowColor, size = size.copy(width = 3.dp.toPx())) }.padding(start = 14.dp, end = 12.dp, top = 10.dp, bottom = 10.dp)) {
                Box(if (expanded || !long) Modifier else Modifier.heightIn(max = 180.dp)) {
                    MarkdownText(if (expanded || !long) body else body.take(560), textSize = 13f)
                }
                if (long) SuzentTextButton(onClick = { expanded = !expanded }, contentPadding = PaddingValues(vertical = 2.dp)) {
                    Text(stringResource(if (expanded) R.string.mailbox_collapse_body else R.string.mailbox_expand_body),
                        fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = suzentLink)
                }
            }
        }
        card.link?.let { link ->
            SuzentTextButton(onClick = { runCatching { uriHandler.openUri(link) } }, contentPadding = PaddingValues(vertical = 2.dp)) {
                Icon(painterResource(if (card.github) R.drawable.ic_github else R.drawable.ic_open_external), null, Modifier.size(14.dp), tint = suzentLink)
                Spacer(Modifier.width(6.dp))
                Text(stringResource(if (card.github) R.string.mailbox_open_github else R.string.mailbox_open_external),
                    fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = suzentLink)
            }
        }
    }
}

private val suzentYellowColor = Color(PresentationTokens.yellow)

/** A status word coloured by what it means: red for failures, green for success, amber while waiting. */
@Composable
private fun MailboxBadgeChip(badge: MailboxBadge) {
    val (fill, ink) = when (badge.tone) {
        "success" -> Color(PresentationTokens.green).copy(alpha = .22f) to MaterialTheme.colorScheme.onSurface
        "danger" -> MaterialTheme.colorScheme.error.copy(alpha = .14f) to MaterialTheme.colorScheme.error
        "warning" -> suzentWarning.copy(alpha = .16f) to MaterialTheme.colorScheme.onSurface
        "info" -> suzentInfo.copy(alpha = .14f) to suzentInfo
        else -> MaterialTheme.colorScheme.onSurface.copy(alpha = .06f) to MaterialTheme.colorScheme.onSurface
    }
    Text(badge.label, Modifier.background(fill).padding(horizontal = 6.dp, vertical = 2.dp), fontSize = 11.sp,
        fontFamily = if (badge.mono) FontFamily.Monospace else FontFamily.Default, fontWeight = FontWeight.Medium, color = ink, maxLines = 1)
}

/** The payload as sent, behind a toggle when the summary above already reads it out; it can be copied. */
@Composable
private fun MailboxRawPayload(payload: String, eventType: String, collapsed: Boolean) {
    var open by remember(payload) { mutableStateOf(!collapsed) }
    val clipboard = androidx.compose.ui.platform.LocalClipboardManager.current
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Row(Modifier.padding(top = 20.dp).fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        SuzentTextButton(onClick = { open = !open }, contentPadding = PaddingValues(vertical = 2.dp)) {
            Text(stringResource(if (open) R.string.mailbox_structured_view else R.string.mailbox_raw_payload), fontSize = 12.sp,
                fontFamily = FontFamily.Monospace, color = muted)
        }
        Spacer(Modifier.weight(1f))
        if (open) SuzentTextButton(onClick = { clipboard.setText(androidx.compose.ui.text.AnnotatedString(payload)) },
            contentPadding = PaddingValues(vertical = 2.dp)) {
            Text(stringResource(R.string.mailbox_copy), fontSize = 12.sp, fontFamily = FontFamily.Monospace, color = muted)
        }
    }
    if (open) SelectionContainer {
        Text(payload, Modifier.fillMaxWidth().heightIn(max = 320.dp).background(Color(PresentationTokens.background_dark))
            .verticalScroll(rememberScrollState()).padding(12.dp),
            fontSize = 12.sp, lineHeight = 18.sp, fontFamily = FontFamily.Monospace, color = Color(PresentationTokens.text_dark))
    }
}

@Composable
private fun mailboxFieldLabel(key: String): String = when (key) {
    "actor" -> stringResource(R.string.mailbox_field_actor)
    "branch" -> stringResource(R.string.mailbox_field_branch)
    "commit" -> stringResource(R.string.mailbox_field_commit)
    "workflow" -> stringResource(R.string.mailbox_field_workflow)
    "repo" -> stringResource(R.string.mailbox_field_repo)
    "assignees" -> stringResource(R.string.mailbox_field_assignees)
    "events" -> stringResource(R.string.mailbox_field_events)
    "from" -> stringResource(R.string.mailbox_field_from)
    "account" -> stringResource(R.string.mailbox_field_account)
    "date" -> stringResource(R.string.mailbox_field_date)
    else -> key
}

/** The related conversation, drawn like a row in the conversation list. */
@Composable
private fun MailboxConversationRow(target: Chat?, open: (Chat) -> Unit) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val muted = if (pressed) Color.Black else MaterialTheme.colorScheme.onSurfaceVariant
    Row(Modifier.fillMaxWidth().background(if (pressed) suzentYellow() else Color.Transparent)
        .clickable(interaction, null, enabled = target != null, role = Role.Button) { target?.let(open) }
        .heightIn(min = 44.dp).padding(vertical = PresentationTokens.spaceRow.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(target?.title?.takeIf { it.isNotBlank() } ?: stringResource(R.string.mailbox_destination_unavailable),
                color = if (target == null) muted else if (pressed) Color.Black else MaterialTheme.colorScheme.onSurface,
                fontSize = PresentationTokens.typeCaption.sp, lineHeight = 18.sp, fontWeight = FontWeight.Medium,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
            target?.projectName?.takeIf { it.isNotBlank() }?.let {
                Text(it, fontSize = PresentationTokens.typeSidebarSection.sp, lineHeight = 14.sp, fontWeight = FontWeight.Medium,
                    color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        if (target?.running == true) Box(Modifier.padding(start = 8.dp)) { RunningMark() }
    }
    HorizontalDivider(thickness = 1.dp, color = suzentRowDivider.copy(alpha = .6f))
}

@Composable
private fun MailboxSection(title: String) {
    Text(title, Modifier.padding(top = 24.dp, bottom = 8.dp), fontSize = 11.sp, fontFamily = FontFamily.Monospace,
        color = MaterialTheme.colorScheme.onSurfaceVariant)
}

/** A thread step: its activity, and the label or detail it touched; plain events fall back to their title. */
@Composable
internal fun mailboxActivityText(item: MailboxItem): String {
    val presentation = item.display
    val action = presentation.activity?.let { mailboxActionLabel(it) } ?: return presentation.title
    return listOfNotNull(stringResource(action), presentation.detail).joinToString(" · ")
}

private fun mailboxActionLabel(action: String): Int? = when (action) {
    "created" -> R.string.mailbox_action_opened
    "closed" -> R.string.mailbox_action_closed
    "reopened" -> R.string.mailbox_action_reopened
    "updated" -> R.string.mailbox_action_updated
    "edited" -> R.string.mailbox_action_edited
    "label_added" -> R.string.mailbox_action_labeled
    "label_removed" -> R.string.mailbox_action_unlabeled
    "assigned" -> R.string.mailbox_action_assigned
    "unassigned" -> R.string.mailbox_action_unassigned
    "review_ready" -> R.string.mailbox_action_ready_for_review
    "draft" -> R.string.mailbox_action_converted_to_draft
    else -> null
}
