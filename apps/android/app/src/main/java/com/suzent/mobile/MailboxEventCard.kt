package com.suzent.mobile

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * The one notification count style, shared with desktop: a small ink tile with a light numeral, inverted in dark mode.
 * [ring] cuts the tile out of whatever it overlaps, such as an icon or the Regent mark, in that surface's colour.
 */
@Composable
internal fun SuzentCountBadge(count: Int, modifier: Modifier = Modifier, minSize: Dp = 18.dp, ring: Color? = null) {
    val dark = isSystemInDarkTheme()
    val fill = Color(if (dark) PresentationTokens.count_badge_dark else PresentationTokens.count_badge_light)
    val ink = Color(if (dark) PresentationTokens.count_badge_ink_dark else PresentationTokens.count_badge_ink_light)
    val shape = RoundedCornerShape(4.dp)
    val cutout = if (ring != null) Modifier.background(ring, RoundedCornerShape(5.5.dp)).padding(1.5.dp) else Modifier
    Box(modifier.then(cutout).heightIn(min = minSize).widthIn(min = minSize).background(fill, shape)
        .padding(horizontal = 4.dp), contentAlignment = Alignment.Center) {
        Text(if (count > 99) "99+" else count.toString(), fontSize = 10.sp, lineHeight = 12.sp,
            fontWeight = FontWeight.ExtraBold, color = ink, maxLines = 1,
            style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"))
    }
}

/** What sent an inbox thread: a bare line icon for its kind, or the source's initials. */
@Composable
internal fun MailboxSourceMark(item: MailboxItem, size: Dp = 22.dp) {
    val muted = item.status == "unrouted"
    val tint = if (muted) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface.copy(alpha = .78f)
    val icon = when (item.sourceKind) {
        "schedule" -> R.drawable.ic_clock
        "agent_inbox" -> R.drawable.ic_tool_chat_bubble_left_right
        "peer" -> R.drawable.ic_desktop
        "email" -> R.drawable.ic_mail
        else -> if (item.source.equals("github", ignoreCase = true)) R.drawable.ic_github
            else if (item.display.icon == "code") R.drawable.ic_event_branch else null
    }
    Box(Modifier.size(size), contentAlignment = Alignment.Center) {
        if (icon != null) Icon(painterResource(icon), null, Modifier.size(size * .86f), tint = tint)
        else Text(item.source.filter { it.isLetterOrDigit() }.take(2).uppercase().ifEmpty { "?" }, fontSize = 12.sp,
            fontWeight = FontWeight.Bold, color = tint, maxLines = 1)
    }
}

/** Where an inbox event went: a small icon and word, coloured only when it needs attention. */
@Composable
internal fun MailboxStatusMark(status: String, target: Chat?) {
    val tint = when (status) {
        "error" -> MaterialTheme.colorScheme.error
        "queued", "unrouted" -> suzentWarning
        else -> MaterialTheme.colorScheme.onSurfaceVariant
    }
    val label = when (status) {
        "error" -> stringResource(R.string.mailbox_status_failed)
        "queued" -> stringResource(R.string.mailbox_status_queued)
        "notified" -> stringResource(R.string.mailbox_status_for_you)
        "unrouted" -> stringResource(R.string.mailbox_status_not_routed)
        else -> target?.title?.takeIf { it.isNotBlank() } ?: stringResource(R.string.mailbox_status_delivered)
    }
    val icon = when (status) {
        "error" -> R.drawable.ic_alert
        "queued" -> R.drawable.ic_inbox
        "notified" -> R.drawable.ic_bell
        "unrouted" -> R.drawable.ic_tool_question_mark_circle
        else -> R.drawable.ic_arrow_turn
    }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        Icon(painterResource(icon), null, Modifier.size(11.dp), tint = tint)
        Text(label, fontSize = 11.sp, fontWeight = FontWeight.Medium, color = tint, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** Who sent it and when, the title, a one-line preview, then where it went; unread threads carry a dot at the end. */
@Composable
internal fun MailboxThreadRow(thread: MailboxThread, target: Chat?) {
    val latest = thread.latest
    val unread = thread.isUnread
    val ink = MaterialTheme.colorScheme.onSurface
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val source = listOfNotNull(latest.display.source, latest.display.context).joinToString(" · ")
    val snippet = mailboxSnippet(latest)
    val unreadLabel = stringResource(R.string.mailbox_scope_unread)
    Column(Modifier.semantics(mergeDescendants = true) { if (unread) stateDescription = unreadLabel }) {
        Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 16.dp, top = 12.dp, bottom = 12.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Box(Modifier.padding(top = 1.dp)) { MailboxSourceMark(latest) }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(source, Modifier.weight(1f, fill = false), fontSize = 12.sp, fontWeight = FontWeight.SemiBold,
                            color = if (unread) ink else muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        if (thread.items.size > 1) Text(thread.items.size.toString(), fontSize = 12.sp, color = muted,
                            style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"))
                    }
                    Text(relativeStamp(latest.createdAt), fontSize = 12.sp, color = muted, maxLines = 1)
                }
                Text(mailboxTitle(latest), fontSize = 15.5.sp, lineHeight = 21.sp,
                    fontWeight = if (unread) FontWeight.SemiBold else FontWeight.Normal,
                    color = if (unread) ink else ink.copy(alpha = .78f), maxLines = 2, overflow = TextOverflow.Ellipsis)
                snippet?.let {
                    Text(it, fontSize = 13.5.sp, lineHeight = 19.sp, color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                Box(Modifier.padding(top = 2.dp)) { MailboxStatusMark(latest.status, target) }
            }
            Box(Modifier.padding(top = 5.dp).size(8.dp).then(if (unread) Modifier
                .background(suzentYellow(), androidx.compose.foundation.shape.CircleShape) else Modifier))
        }
        HorizontalDivider(Modifier.padding(start = 54.dp, end = 16.dp), thickness = 1.dp, color = suzentHairline)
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

/** One inbox thread on its own page: where it came from, what it says, and what to do next. */
@Composable
internal fun MailboxThreadDetail(model: MobileModel, key: String, back: () -> Unit, openChat: (Chat) -> Unit) {
    val thread = mailboxThreads(model.mailbox.items).firstOrNull { it.key == key }
    LaunchedEffect(key) { thread?.unreadIds?.takeIf { it.isNotEmpty() }?.let { model.readMailbox(it) } }
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val ink = MaterialTheme.colorScheme.onSurface
    var menu by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).padding(horizontal = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            SuzentIconButton(back, stringResource(R.string.mailbox_title)) { Icon(painterResource(R.drawable.ic_chat_back), null, tint = ink) }
            Spacer(Modifier.weight(1f))
            if (thread != null) Box {
                SuzentIconButton({ menu = true }, stringResource(R.string.mailbox_more)) {
                    Icon(painterResource(R.drawable.ic_more), null, Modifier.size(20.dp), tint = ink)
                }
                SuzentMenu(menu, { menu = false }) {
                    if (thread.isUnread) SuzentMenuItem(stringResource(R.string.mailbox_mark_read), R.drawable.ic_mail_open,
                        enabled = !model.mailboxBusy) { menu = false; model.readMailbox(thread.unreadIds) }
                    else if (model.mailboxUnreadSupported && thread.latest.status == "notified")
                        SuzentMenuItem(stringResource(R.string.mailbox_mark_unread), R.drawable.ic_mail, enabled = !model.mailboxBusy) {
                            menu = false; model.unreadMailbox(listOf(thread.latest.id)); back()
                        }
                    SuzentMenuItem(stringResource(R.string.mailbox_archive), R.drawable.ic_archive) {
                        menu = false; model.archiveMailbox(thread); back()
                    }
                }
            }
        }
        HorizontalDivider(color = suzentLine)
        if (thread == null) {
            SuzentEmptyState(stringResource(R.string.mailbox_event_unavailable), R.drawable.ic_inbox)
            return@Column
        }
        val latest = thread.latest
        val target = latest.chatId?.let { model.mailboxChats[it] }
        val card = latest.card?.takeUnless { it.isEmpty }
        val inChat = target?.title?.takeIf { it.isNotBlank() }?.let { stringResource(R.string.mailbox_in_context, it) }
        val context = listOfNotNull(latest.display.context, inChat).joinToString(" · ").ifEmpty { latest.eventType }
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp).padding(top = 16.dp, bottom = 24.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                MailboxSourceMark(latest, 26.dp)
                Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text(latest.display.source, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = ink)
                    if (context.isNotEmpty()) Text(context, fontSize = 12.sp, color = muted, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
            }
            SelectionContainer {
                Text(mailboxTitle(latest), Modifier.padding(top = 18.dp), fontSize = 22.sp, lineHeight = 29.sp,
                    fontWeight = FontWeight.Bold, color = ink)
            }
            Row(Modifier.padding(top = 10.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                MailboxStatusMark(latest.status, target)
                Text(formattedTimestamp(latest.createdAt), fontSize = 12.sp, fontFamily = FontFamily.Monospace, color = muted)
            }
            if (card?.body == null) mailboxSnippet(latest)?.let { snippet ->
                SelectionContainer {
                    Text(snippet, Modifier.padding(top = 20.dp), fontSize = 16.sp, lineHeight = 25.sp, color = ink)
                }
            }
            if (card != null) MailboxCardView(card, latest.eventType)
            if (thread.items.size > 1) {
                MailboxHeading(stringResource(R.string.mailbox_activity, thread.items.size))
                thread.items.forEachIndexed { index, item ->
                    Row(Modifier.fillMaxWidth().padding(vertical = 9.dp), verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Box(Modifier.size(6.dp).background(if (index == 0) ink else muted.copy(alpha = .5f)))
                        Text(mailboxActivityText(item), Modifier.weight(1f), fontSize = 14.sp, color = ink,
                            fontWeight = if (item.unread) FontWeight.SemiBold else FontWeight.Normal)
                        Text(formattedTimestamp(item.createdAt), fontSize = 11.sp, fontFamily = FontFamily.Monospace, color = muted)
                    }
                    HorizontalDivider(thickness = 1.dp, color = suzentLine)
                }
            }
            if (latest.hasRawPayload) MailboxRawPayload(latest, collapsed = true) { model.loadMailboxPayload(latest) }
        }
        MailboxDetailActions(latest, target, card?.link, card?.github == true, openChat)
    }
}

/** The next step: open or reply in the conversation, else open the source; nothing when neither exists. */
@Composable
private fun MailboxDetailActions(latest: MailboxItem, target: Chat?, link: String?, github: Boolean, openChat: (Chat) -> Unit) {
    if (target == null && link == null) return
    val uriHandler = androidx.compose.ui.platform.LocalUriHandler.current
    val reply = latest.sourceKind == "agent_inbox"
    HorizontalDivider(color = suzentLine)
    Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 8.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        if (target != null) SuzentAction(stringResource(if (reply) R.string.mailbox_reply_conversation else R.string.mailbox_open_conversation),
            { openChat(target) }, prominent = true, leadingIcon = if (reply) R.drawable.ic_redirect else R.drawable.ic_tool_chat_bubble_left_right)
        if (link != null) SuzentAction(stringResource(if (github) R.string.mailbox_open_github else R.string.mailbox_open_external),
            { runCatching { uriHandler.openUri(link) } }, prominent = target == null, quiet = target != null,
            leadingIcon = if (github) R.drawable.ic_github else R.drawable.ic_open_external)
    }
}

/** The desktop's summary of an event: the text, then status badges, labelled facts and commits. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MailboxCardView(card: MailboxCard, eventType: String) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Column(Modifier.padding(top = 20.dp).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        card.body?.let { body ->
            var expanded by remember(body) { mutableStateOf(false) }
            val long = body.length > 900 || body.lines().size > 14
            Column(Modifier.fillMaxWidth()) {
                SelectionContainer { MarkdownText(if (expanded || !long) body else body.take(900), textSize = 16f) }
                if (long) SuzentTextButton(onClick = { expanded = !expanded }, contentPadding = PaddingValues(vertical = 2.dp)) {
                    Text(stringResource(if (expanded) R.string.mailbox_collapse_body else R.string.mailbox_expand_body),
                        fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = suzentLink)
                }
            }
        }
        if (card.badges.isNotEmpty() || eventType.isNotBlank()) FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (eventType.isNotBlank()) Text(eventType, Modifier.border(1.dp, suzentLine, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.badge)).padding(horizontal = 6.dp, vertical = 2.dp),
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
    }
}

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
    Text(badge.label, Modifier.background(fill, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.badge)).padding(horizontal = 6.dp, vertical = 2.dp), fontSize = 11.sp,
        fontFamily = if (badge.mono) FontFamily.Monospace else FontFamily.Default, fontWeight = FontWeight.Medium, color = ink, maxLines = 1)
}

/** The payload as sent, behind a toggle when the summary above already reads it out; it can be copied. */
@Composable
private fun MailboxRawPayload(item: MailboxItem, collapsed: Boolean, loadFull: suspend () -> String?) {
    var open by remember(item.id) { mutableStateOf(!collapsed) }
    var fullPayload by remember(item.id) { mutableStateOf<String?>(null) }
    var loading by remember(item.id) { mutableStateOf(false) }
    val displayedPayload = fullPayload ?: item.payload
    LaunchedEffect(item.id, open) {
        if (open && item.needsPayloadFetch && fullPayload == null) {
            loading = true
            try {
                loadFull()?.let { fullPayload = it }
            } finally {
                loading = false
            }
        }
    }
    val clipboard = androidx.compose.ui.platform.LocalClipboardManager.current
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Row(Modifier.padding(top = 20.dp).fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        SuzentTextButton(onClick = { open = !open }, contentPadding = PaddingValues(vertical = 2.dp)) {
            Text(stringResource(if (open) R.string.mailbox_structured_view else R.string.mailbox_raw_payload), fontSize = 12.sp,
                fontFamily = FontFamily.Monospace, color = muted)
        }
        Spacer(Modifier.weight(1f))
        if (open && !loading) SuzentTextButton(onClick = { clipboard.setText(androidx.compose.ui.text.AnnotatedString(displayedPayload)) },
            contentPadding = PaddingValues(vertical = 2.dp)) {
            Text(stringResource(R.string.mailbox_copy), fontSize = 12.sp, fontFamily = FontFamily.Monospace, color = muted)
        }
    }
    if (open) {
        if (loading) {
            Box(Modifier.fillMaxWidth().height(56.dp).background(Color(PresentationTokens.background_dark)),
                contentAlignment = Alignment.Center) {
                CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = Color(PresentationTokens.text_dark))
            }
        } else SelectionContainer {
            Text(displayedPayload, Modifier.fillMaxWidth().heightIn(max = 320.dp).background(Color(PresentationTokens.background_dark))
                .verticalScroll(rememberScrollState()).padding(12.dp),
                fontSize = 12.sp, lineHeight = 18.sp, fontFamily = FontFamily.Monospace, color = Color(PresentationTokens.text_dark))
        }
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

@Composable
private fun MailboxHeading(title: String) {
    Text(title, Modifier.padding(top = 28.dp, bottom = 8.dp).semantics { heading() }, fontSize = 11.sp, fontFamily = FontFamily.Monospace,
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
