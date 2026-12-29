package com.suzent.mobile

import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import org.json.JSONObject

data class ChatPageQuery(val kind: String = "recent", val value: String = "")
data class ChatPage(val chats: List<Chat>, val total: Int, val nextOffset: Int?) {
    fun appending(page: ChatPage): ChatPage {
        val incoming = page.chats.map { it.id }.toSet()
        return ChatPage(chats.filterNot { it.id in incoming } + page.chats, page.total, page.nextOffset)
    }
    companion object {
        fun parse(value: JSONObject): ChatPage {
            val array = value.getJSONArray("chats")
            return ChatPage((0 until array.length()).map { Chat.parse(array.getJSONObject(it)) },
                value.getInt("total"), if (value.isNull("nextOffset")) null else value.getInt("nextOffset"))
        }
    }
}
data class NavigationMetadata(val regent: Chat?, val projects: List<Project>)
data class InitialNavigation(val metadata: NavigationMetadata, val recent: ChatPage, val pinned: ChatPage) {
    val chats get() = listOfNotNull(metadata.regent) + pinned.chats + recent.chats
}
fun localChatPage(chats: List<Chat>, query: ChatPageQuery, offset: Int, limit: Int): ChatPage {
    val rows = chats.filter { chat ->
        !chat.isRegent && when (query.kind) {
            "search" -> chat.title.contains(query.value, ignoreCase = true)
            "pinned" -> !chat.isScheduled && chat.pinned
            "project" -> !chat.isScheduled && !chat.pinned && chat.projectId == query.value
            else -> !chat.isScheduled && !chat.pinned
        }
    }
    val page = rows.drop(offset).take(limit)
    val next = offset + page.size
    val expanded = expandLocalPageTrees(page, chats, query.kind)
    return ChatPage(expanded, rows.size, next.takeIf { it < rows.size })
}

private fun expandLocalPageTrees(primary: List<Chat>, allChats: List<Chat>, kind: String): List<Chat> {
    if (primary.isEmpty()) return primary
    val pool = allChats.filter { !it.isRegent && (kind == "search" || !it.isScheduled) }
    val byId = pool.associateBy { it.id }
    val order = pool.mapIndexed { index, chat -> chat.id to index }.toMap()
    val scheduledIds = scheduledChatIds(pool)

    fun parentIdOf(chat: Chat): String? = when {
        chat.isSubagent -> chat.parentChatId?.takeIf { it != chat.id && it in byId }
        chat.isFork -> chat.forkedFromId?.takeIf { pid ->
            val parent = byId[pid] ?: return@takeIf false
            pid != chat.id && pid !in scheduledIds &&
                (chat.projectId == null || parent.projectId == null || chat.projectId == parent.projectId)
        }
        else -> null
    }

    val included = primary.map { it.id }.toMutableSet()
    for (chat in primary) {
        val chain = mutableListOf<String>()
        var curr = parentIdOf(chat)
        val seen = mutableSetOf(chat.id)
        while (curr != null && seen.add(curr)) {
            val parent = byId[curr] ?: break
            chain.add(curr)
            if (kind == "pinned") {
                if (parent.pinned) {
                    included.addAll(chain)
                    break
                }
            } else {
                included.add(curr)
            }
            curr = parentIdOf(parent)
        }
    }

    if (kind != "search") {
        val childrenByParent = mutableMapOf<String, MutableList<String>>()
        for (chat in pool) {
            val pid = parentIdOf(chat) ?: continue
            childrenByParent.getOrPut(pid) { mutableListOf() }.add(chat.id)
        }
        val queue = ArrayDeque(included)
        while (queue.isNotEmpty()) {
            val pid = queue.removeFirst()
            for (cid in childrenByParent[pid].orEmpty()) {
                if (included.add(cid)) queue.addLast(cid)
            }
        }
    }

    if (included.size == primary.size) return primary
    return included.mapNotNull { byId[it] }.sortedBy { order[it.id] ?: Int.MAX_VALUE }
}
suspend fun MobileClient.initialNavigation(): InitialNavigation = coroutineScope {
    val metadata = async { navigationMetadata() }
    val recent = async { chatPage(ChatPageQuery()) }
    val pinned = async { chatPage(ChatPageQuery("pinned")) }
    InitialNavigation(metadata.await(), recent.await(), pinned.await())
}
