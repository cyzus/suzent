package com.suzent.mobile

import org.json.JSONObject

data class MailboxBadge(val label: String, val tone: String, val mono: Boolean)
/** [raw] labels are the payload's own keys; the rest are known fields the app translates. */
data class MailboxFact(val label: String, val value: String, val mono: Boolean, val raw: Boolean)
data class MailboxCommit(val sha: String, val message: String, val author: String?)

/** The desktop's readable card for an event, worked out by the server from the payload. */
data class MailboxCard(val github: Boolean, val badges: List<MailboxBadge>, val facts: List<MailboxFact>,
    val commits: List<MailboxCommit>, val moreCommits: Int, val body: String?, val link: String?) {
    val isEmpty: Boolean get() = badges.isEmpty() && facts.isEmpty() && commits.isEmpty() && body == null && link == null
    companion object {
        fun parse(value: JSONObject): MailboxCard {
            fun objects(key: String) = value.optJSONArray(key)?.let { list -> (0 until list.length()).mapNotNull { list.optJSONObject(it) } }.orEmpty()
            return MailboxCard(value.optBoolean("github"),
                objects("badges").map { MailboxBadge(it.optString("label"), it.optString("tone", "neutral"), it.optBoolean("mono")) },
                objects("facts").map { MailboxFact(it.optString("label"), it.optString("value"), it.optBoolean("mono"), it.optBoolean("raw")) },
                objects("commits").map { MailboxCommit(it.optString("sha"), it.optString("message"), (it.opt("author") as? String)?.takeIf(String::isNotBlank)) },
                value.optInt("moreCommits"), (value.opt("body") as? String)?.takeIf(String::isNotBlank),
                (value.opt("link") as? String)?.takeIf(String::isNotBlank))
        }
    }
}

data class MailboxItem(val id: Int, val source: String, val eventType: String, val summary: String,
    val payload: String, val status: String, val chatId: String?, val createdAt: String, val readAt: String?, val presentation: MailboxPresentation? = null, val sourceKind: String? = null,
    val card: MailboxCard? = null, val hasPayload: Boolean? = null, val payloadTruncated: Boolean? = null) {
    val unread: Boolean get() = status == "notified" && readAt == null
    val hasRawPayload: Boolean get() = hasPayload ?: (payload.isNotBlank() && payload.trim() != "{}")
    val needsPayloadFetch: Boolean get() = payloadTruncated == true
    companion object {
        fun parse(value: JSONObject) = MailboxItem(value.getInt("id"), value.getString("source"),
            value.getString("eventType"), value.getString("summary"), value.getString("payload"),
            value.getString("status"), value.opt("chatId") as? String, value.getString("createdAt"), value.opt("readAt") as? String, value.optJSONObject("presentation")?.let(MailboxPresentation::parse),
            value.opt("sourceKind") as? String, value.optJSONObject("card")?.let(MailboxCard::parse),
            if (value.has("hasPayload") && !value.isNull("hasPayload")) value.optBoolean("hasPayload") else null,
            if (value.has("payloadTruncated") && !value.isNull("payloadTruncated")) value.optBoolean("payloadTruncated") else null)
    }
}

data class MailboxPage(val items: List<MailboxItem> = emptyList(), val unread: Int = 0, val hasMore: Boolean = false, val chats: List<Chat>? = null) {
    companion object {
        fun parse(value: JSONObject): MailboxPage {
            val items = value.getJSONArray("items")
            val chatsArray = value.optJSONArray("chats")
            val chats = chatsArray?.let { arr -> (0 until arr.length()).map { Chat.parse(arr.getJSONObject(it)) } }
            return MailboxPage((0 until items.length()).map { MailboxItem.parse(items.getJSONObject(it)) },
                value.getInt("unread"), value.getBoolean("hasMore"), chats)
        }
    }
}

internal fun mergeMailboxPage(existing: MailboxPage, next: MailboxPage): MailboxPage {
    val seen = existing.items.mapTo(HashSet()) { it.id }
    val combined = existing.items + next.items.filter { seen.add(it.id) }
    val chats = when {
        existing.chats != null && next.chats != null -> (existing.chats + next.chats).associateBy { it.id }.values.toList()
        existing.chats != null -> existing.chats
        else -> next.chats
    }
    return MailboxPage(combined, next.unread, next.hasMore, chats)
}

/**
 * Retains older cached items after refreshing page 0 only when the fresh page overlaps the cached
 * window; if more than one page of new events arrived, resets to the fresh page so nothing is skipped.
 */
internal fun mergeMailboxRefresh(existing: MailboxPage, fresh: MailboxPage): MailboxPage {
    val oldestFresh = fresh.items.minOfOrNull { it.id } ?: return fresh
    val newestExisting = existing.items.maxOfOrNull { it.id } ?: return fresh
    if (oldestFresh > newestExisting) return fresh
    val tail = existing.items.filter { it.id < oldestFresh }
    val hasMore = if (tail.isEmpty()) fresh.hasMore else existing.hasMore
    return MailboxPage(fresh.items + tail, fresh.unread, hasMore, fresh.chats)
}

internal suspend fun mailboxWindow(lastOffset: Int, fetch: suspend (Int) -> MailboxPage): MailboxPage {
    val items = linkedMapOf<Int, MailboxItem>()
    var chats: MutableMap<String, Chat>? = null
    var page = MailboxPage()
    for (offset in 0..lastOffset step 50) {
        page = fetch(offset)
        page.items.forEach { items.putIfAbsent(it.id, it) }
        page.chats?.let { list ->
            val map = chats ?: linkedMapOf<String, Chat>().also { chats = it }
            list.forEach { map[it.id] = it }
        }
        if (!page.hasMore) break
    }
    return MailboxPage(items.values.toList(), page.unread, page.hasMore, chats?.values?.toList())
}
