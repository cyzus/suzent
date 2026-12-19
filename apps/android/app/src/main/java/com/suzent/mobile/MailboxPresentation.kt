package com.suzent.mobile

import org.json.JSONObject

data class MailboxPresentation(val threadKey: String?, val title: String, val context: String?, val source: String,
                               val activity: String?, val icon: String, val detail: String? = null) {
    companion object {
        fun parse(value: JSONObject) = MailboxPresentation(value.opt("threadKey") as? String, value.getString("title"),
            value.opt("context") as? String, value.getString("source"), value.opt("activity") as? String,
            value.optString("icon", "inbox"), value.opt("detail") as? String)
    }
}

val MailboxItem.display: MailboxPresentation get() = presentation
    ?: MailboxPresentation(null, summary, null, source, null, "inbox")

data class MailboxThread(val key: String, val items: List<MailboxItem>) {
    val latest: MailboxItem get() = items.first()
    val unreadIds: List<Int> get() = items.filter { it.unread }.map { it.id }
}

fun mailboxThreads(items: List<MailboxItem>): List<MailboxThread> = items.distinctBy { it.id }.sortedByDescending { it.id }
    .groupBy { it.presentation?.threadKey?.takeIf(String::isNotBlank) ?: "item:${it.id}" }
    .map { (key, group) -> MailboxThread(key, group) }

/** The inbox's primary view of its threads: what is still unread, everything, or what waits on the user. */
enum class MailboxScope { UNREAD, ALL, NEEDS_YOU }

val MailboxThread.isUnread: Boolean get() = unreadIds.isNotEmpty()

/** An unread notification, a failed hand-off, or an event no rule picked up: each waits on the user. */
val MailboxThread.needsYou: Boolean get() = isUnread || latest.status == "error" || latest.status == "unrouted"

fun MailboxThread.matches(scope: MailboxScope): Boolean = when (scope) {
    MailboxScope.UNREAD -> isUnread
    MailboxScope.ALL -> true
    MailboxScope.NEEDS_YOU -> needsYou
}

enum class MailboxDay { TODAY, YESTERDAY, EARLIER }

data class MailboxSection(val day: MailboxDay, val threads: List<MailboxThread>)

/**
 * Threads in their existing order, grouped by the day of their latest event. A stamp a little ahead of the
 * phone's clock still counts as today, and one that cannot be read falls under earlier.
 */
fun mailboxSections(threads: List<MailboxThread>, now: java.time.ZonedDateTime = java.time.ZonedDateTime.now()): List<MailboxSection> {
    val today = now.toLocalDate().atStartOfDay(now.zone).toInstant()
    val yesterday = now.toLocalDate().minusDays(1).atStartOfDay(now.zone).toInstant()
    val buckets = threads.groupBy { thread ->
        val time = runCatching { java.time.OffsetDateTime.parse(thread.latest.createdAt).toInstant() }.getOrNull()
        when {
            time == null -> MailboxDay.EARLIER
            !time.isBefore(today) -> MailboxDay.TODAY
            !time.isBefore(yesterday) -> MailboxDay.YESTERDAY
            else -> MailboxDay.EARLIER
        }
    }
    return MailboxDay.entries.mapNotNull { day -> buckets[day]?.let { MailboxSection(day, it) } }
}

/** Threads to list for a scope, leaving out those archived on this phone at their current latest event. */
fun mailboxVisibleThreads(threads: List<MailboxThread>, scope: MailboxScope, archived: Set<Int>): List<MailboxThread> =
    threads.filter { it.matches(scope) && it.latest.id !in archived }

/** A short plain-text preview of what an event says, beyond its title. */
/** The title as plain words: agents often write it in markdown. */
fun mailboxTitle(item: MailboxItem): String = mailboxPlainText(item.display.title).ifEmpty { item.display.title }

fun mailboxSnippet(item: MailboxItem): String? {
    val title = mailboxTitle(item)
    // A body that only restates the title would print the same words twice.
    fun repeats(text: String) = text.startsWith(title.take(24)) || title.startsWith(text.take(24))
    item.card?.body?.let(::mailboxPlainText)?.takeIf { it.isNotEmpty() && !repeats(it) }?.let { return it }
    mailboxPlainText(item.summary).takeIf { it.isNotEmpty() && !repeats(it) }?.let { return it }
    return item.card?.facts?.take(3)?.map { it.value }?.filter { it.isNotEmpty() }?.takeIf { it.isNotEmpty() }?.joinToString(" · ")
}

/** Markdown reduced to its words on one line: no headings, quotes, list marks, emphasis or link targets. */
fun mailboxPlainText(markdown: String): String = markdown
    .replace(Regex("""!?\[([^\]]*)\]\([^)]*\)"""), "$1")
    .replace(Regex("""(?m)^\s{0,3}(#{1,6}|>|[-*+]|\d+[.)])\s+"""), "")
    .replace(Regex("""[*`~]{1,3}"""), "")
    .replace(Regex("""<[^>]+>"""), "")
    .split(Regex("""\s+""")).filter { it.isNotEmpty() }.joinToString(" ")
