package com.suzent.mobile

const val MAX_SIDEBAR_VISUAL_DEPTH = 2

enum class SidebarTreeRelation(val wireName: String) {
    ROOT("root"),
    FORK("fork"),
    SUBAGENT("subagent"),
}

enum class SidebarTreeStatus(val priority: Int, val kind: String) {
    RUNNING(1, "running"),
    QUESTION(2, "question"),
    APPROVAL(3, "approval"),
}

fun pickHigherSidebarStatus(a: SidebarTreeStatus?, b: SidebarTreeStatus?): SidebarTreeStatus? = when {
    a == null -> b
    b == null -> a
    b.priority > a.priority -> b
    else -> a
}

fun sidebarBoardStatuses(board: List<ChatBoardRow>): Map<String, SidebarTreeStatus> {
    val result = mutableMapOf<String, SidebarTreeStatus>()
    for (row in board) {
        val status = when (row.state) {
            ChatBoardRow.State.WAITING -> when (row.waitingKind) {
                "approval" -> SidebarTreeStatus.APPROVAL
                "question" -> SidebarTreeStatus.QUESTION
                else -> null
            }
            ChatBoardRow.State.RUNNING -> SidebarTreeStatus.RUNNING
            ChatBoardRow.State.IDLE, ChatBoardRow.State.RESOLVED -> null
        }
        val merged = pickHigherSidebarStatus(result[row.chatId], status)
        if (merged != null) result[row.chatId] = merged
    }
    return result
}

fun sidebarProjectStatus(
    projectId: String,
    projectName: String,
    projectRunning: Boolean,
    loadedRows: List<SidebarChatEntry>,
    board: List<ChatBoardRow>,
): SidebarTreeStatus? {
    var highest: SidebarTreeStatus? = if (projectRunning) SidebarTreeStatus.RUNNING else null
    for (row in loadedRows) {
        highest = pickHigherSidebarStatus(highest, row.status)
    }
    for (row in board) {
        val matches = row.projectId == projectId || (row.projectId == null && row.projectName == projectName)
        if (!matches) continue
        val rowStatus = when (row.state) {
            ChatBoardRow.State.WAITING -> when (row.waitingKind) {
                "approval" -> SidebarTreeStatus.APPROVAL
                "question" -> SidebarTreeStatus.QUESTION
                else -> null
            }
            ChatBoardRow.State.RUNNING -> SidebarTreeStatus.RUNNING
            ChatBoardRow.State.IDLE, ChatBoardRow.State.RESOLVED -> null
        }
        highest = pickHigherSidebarStatus(highest, rowStatus)
    }
    return highest
}

val Chat.isSubagent: Boolean get() = platform.equals("subagent", ignoreCase = true)
val Chat.isScheduled: Boolean get() = platform.equals("cron", ignoreCase = true)
val Chat.isFork: Boolean get() = !isSubagent && !forkedFromId.isNullOrBlank()

data class SidebarChatEntry(
    val chat: Chat,
    val depth: Int,
    val childCount: Int,
    val root: Chat = chat,
    val isExpanded: Boolean = false,
    val relation: SidebarTreeRelation = SidebarTreeRelation.ROOT,
    val parentId: String? = null,
    val parentTitle: String? = null,
    val hasForkDescendant: Boolean = false,
    val isLastSibling: Boolean = true,
    val ancestorHasNext: List<Boolean> = emptyList(),
    val status: SidebarTreeStatus? = null,
) {
    val visualDepth: Int get() = minOf(depth, MAX_SIDEBAR_VISUAL_DEPTH)
    val clamped: Boolean get() = depth > MAX_SIDEBAR_VISUAL_DEPTH
    val hasChildren: Boolean get() = childCount > 0
}

fun scheduledChatIds(chats: List<Chat>): Set<String> {
    val byId = chats.associateBy { it.id }
    return chats.filter { chat ->
        var current: Chat? = chat
        val seen = mutableSetOf<String>()
        var scheduled = false
        while (current != null && seen.add(current.id)) {
            if (current.isScheduled) { scheduled = true; break }
            current = if (current.isSubagent) byId[current.parentChatId] else null
        }
        scheduled
    }.map { it.id }.toSet()
}

private data class SidebarParentLink(val parentId: String, val relation: SidebarTreeRelation)

private fun resolveSidebarParents(chats: List<Chat>): Map<String, SidebarParentLink> {
    val byId = chats.associateBy { it.id }
    val order = chats.mapIndexed { index, chat -> chat.id to index }.toMap()
    val scheduledIds = scheduledChatIds(chats)
    val parents = mutableMapOf<String, SidebarParentLink>()
    for (chat in chats) {
        val candidate = when {
            chat.isSubagent -> byId[chat.parentChatId]?.let { it to SidebarTreeRelation.SUBAGENT }
            chat.isFork -> byId[chat.forkedFromId]?.takeIf { parent ->
                parent.id !in scheduledIds &&
                    (chat.projectId == null || parent.projectId == null || chat.projectId == parent.projectId)
            }?.let { it to SidebarTreeRelation.FORK }
            else -> null
        }
        if (candidate != null && candidate.first.id != chat.id) {
            parents[chat.id] = SidebarParentLink(candidate.first.id, candidate.second)
        }
    }
    // Break any cycles deterministically by promoting the earliest chat in the cycle.
    val done = mutableSetOf<String>()
    for (startId in parents.keys.toList()) {
        if (startId in done) continue
        val path = mutableListOf<String>()
        var current: String? = startId
        while (current != null && current in parents && current !in done) {
            val cycleAt = path.indexOf(current)
            if (cycleAt >= 0) {
                val winner = path.drop(cycleAt).minBy { order.getValue(it) }
                parents.remove(winner)
                break
            }
            path.add(current)
            current = parents[current]?.parentId
        }
        done.addAll(path)
    }
    return parents
}

fun sidebarAncestorIds(chatId: String, chats: List<Chat>): Set<String> {
    val parents = resolveSidebarParents(chats)
    val result = mutableSetOf<String>()
    var current: String? = chatId
    while (current != null) {
        val parent = parents[current]?.parentId ?: break
        if (!result.add(parent)) break
        current = parent
    }
    return result
}

/** Drops [hidden] chats and the sub-agents beneath them. A hidden chat's forks stay, as rows of their own. */
private fun sidebarChatsLeft(chats: List<Chat>, hidden: Set<String>): List<Chat> {
    if (hidden.isEmpty()) return chats
    val byId = chats.associateBy { it.id }
    return chats.filter { chat ->
        var current: Chat? = chat
        val seen = mutableSetOf<String>()
        while (current != null && seen.add(current.id)) {
            if (current.id in hidden) return@filter false
            current = if (current.isSubagent) byId[current.parentChatId] else null
        }
        true
    }
}

/** [hidden] names chats another section already shows, so the same chat is never listed twice. */
fun sidebarChats(
    allChats: List<Chat>,
    search: String,
    expanded: Set<String>,
    collapsed: Set<String> = emptySet(),
    boardStatuses: Map<String, SidebarTreeStatus> = emptyMap(),
    hidden: Set<String> = emptySet(),
): List<SidebarChatEntry> {
    val chats = sidebarChatsLeft(allChats, hidden)
    // Every chat, so a fork of a hidden one can still name it.
    val byId = allChats.associateBy { it.id }
    val order = chats.mapIndexed { index, chat -> chat.id to index }.toMap()
    val parents = resolveSidebarParents(chats)
    val childrenByParent = mutableMapOf<String, MutableList<Chat>>()
    for (chat in chats) {
        val parentId = parents[chat.id]?.parentId ?: continue
        childrenByParent.getOrPut(parentId) { mutableListOf() }.add(chat)
    }

    val bestOrders = mutableMapOf<String, Int>()
    fun bestOrder(id: String): Int = bestOrders.getOrPut(id) {
        val own = order[id] ?: Int.MAX_VALUE
        val childMin = childrenByParent[id].orEmpty().minOfOrNull { bestOrder(it.id) } ?: Int.MAX_VALUE
        minOf(own, childMin)
    }
    chats.forEach { bestOrder(it.id) }
    childrenByParent.values.forEach { kids -> kids.sortBy { bestOrder(it.id) } }

    val descendantCounts = mutableMapOf<String, Int>()
    fun countDescendants(id: String): Int = descendantCounts.getOrPut(id) {
        childrenByParent[id].orEmpty().sumOf { 1 + countDescendants(it.id) }
    }
    chats.forEach { countDescendants(it.id) }

    val forkDescendantCache = mutableMapOf<String, Boolean>()
    fun hasForkDescendants(id: String): Boolean = forkDescendantCache.getOrPut(id) {
        childrenByParent[id].orEmpty().any { child ->
            parents[child.id]?.relation == SidebarTreeRelation.FORK || hasForkDescendants(child.id)
        }
    }
    chats.forEach { hasForkDescendants(it.id) }

    fun ownStatus(chat: Chat): SidebarTreeStatus? = pickHigherSidebarStatus(
        boardStatuses[chat.id],
        if (chat.running) SidebarTreeStatus.RUNNING else null,
    )

    val descendantStatusCache = mutableMapOf<String, SidebarTreeStatus?>()
    fun descendantStatus(id: String): SidebarTreeStatus? {
        if (id in descendantStatusCache) return descendantStatusCache[id]
        var highest: SidebarTreeStatus? = null
        for (child in childrenByParent[id].orEmpty()) {
            highest = pickHigherSidebarStatus(highest, ownStatus(child))
            highest = pickHigherSidebarStatus(highest, descendantStatus(child.id))
            if (highest == SidebarTreeStatus.APPROVAL) break
        }
        descendantStatusCache[id] = highest
        return highest
    }
    chats.forEach { descendantStatus(it.id) }

    val query = search.trim()
    val subtreeMatches = mutableMapOf<String, Boolean>()
    fun hasMatch(chat: Chat): Boolean = subtreeMatches.getOrPut(chat.id) {
        query.isEmpty() ||
            chat.title.contains(query, ignoreCase = true) ||
            childrenByParent[chat.id].orEmpty().any { hasMatch(it) }
    }
    if (query.isNotEmpty()) chats.forEach { hasMatch(it) }

    fun nonEmpty(text: String?): String? = text?.takeIf { it.isNotEmpty() }

    val result = mutableListOf<SidebarChatEntry>()
    fun walk(
        chat: Chat,
        depth: Int,
        root: Chat,
        relation: SidebarTreeRelation,
        parentId: String?,
        parentTitle: String?,
        isLastSibling: Boolean,
        ancestorHasNext: List<Boolean>,
    ) {
        if (query.isNotEmpty() && !hasMatch(chat)) return
        val kids = childrenByParent[chat.id].orEmpty()
        val matchingKids = if (query.isEmpty()) kids else kids.filter { hasMatch(it) }
        val defaultExpanded = kids.any { it.isFork }
        val isOpen = when {
            query.isNotEmpty() -> matchingKids.isNotEmpty()
            chat.id in expanded -> true
            chat.id in collapsed -> false
            else -> defaultExpanded
        }
        val expandedFlag = isOpen && (if (query.isEmpty()) kids else matchingKids).isNotEmpty()
        val rolledUp = if (kids.isNotEmpty() && !expandedFlag) descendantStatus(chat.id) else null
        val effectiveStatus = pickHigherSidebarStatus(ownStatus(chat), rolledUp)
        val resolvedParentTitle = when {
            depth > 0 -> nonEmpty(parentTitle)
            chat.isFork -> nonEmpty(byId[chat.forkedFromId]?.title) ?: nonEmpty(chat.forkedFromTitle)
            chat.isSubagent -> nonEmpty(byId[chat.parentChatId]?.title)
            else -> null
        }

        result.add(
            SidebarChatEntry(
                chat = chat,
                depth = depth,
                childCount = countDescendants(chat.id),
                root = root,
                isExpanded = expandedFlag,
                relation = relation,
                parentId = parentId,
                parentTitle = resolvedParentTitle,
                hasForkDescendant = hasForkDescendants(chat.id),
                isLastSibling = isLastSibling,
                ancestorHasNext = ancestorHasNext,
                status = effectiveStatus,
            )
        )
        if (isOpen) {
            matchingKids.forEachIndexed { idx, child ->
                val childRelation = parents[child.id]?.relation ?: SidebarTreeRelation.SUBAGENT
                val childIsLast = idx == matchingKids.lastIndex
                val nextAncestors = if (depth == 0) emptyList() else ancestorHasNext + !isLastSibling
                walk(
                    chat = child,
                    depth = depth + 1,
                    root = root,
                    relation = childRelation,
                    parentId = chat.id,
                    parentTitle = chat.title,
                    isLastSibling = childIsLast,
                    ancestorHasNext = nextAncestors,
                )
            }
        }
    }

    for (chat in chats.filter { it.id !in parents }.sortedBy { bestOrder(it.id) }) {
        walk(
            chat = chat,
            depth = 0,
            root = chat,
            relation = SidebarTreeRelation.ROOT,
            parentId = null,
            parentTitle = null,
            isLastSibling = true,
            ancestorHasNext = emptyList(),
        )
    }
    return result
}

data class ScheduledSidebarGroup(val task: ScheduledTask?, val root: SidebarChatEntry?, val children: List<SidebarChatEntry>) {
    val id: String get() = task?.let { "task:${it.id}" } ?: "chat:${root!!.chat.id}"
}

/** Desktop parity: a failure is resolved once the chat was updated after the run finished. */
internal fun ScheduledTask.failureHandled(): Boolean {
    if (!hasError) return false
    val finished = lastRunFinishedAt ?: return false
    val updated = chatUpdatedAt ?: return false
    fun parse(raw: String) =
        runCatching { java.time.OffsetDateTime.parse(raw).toInstant() }.getOrNull()
    val finish = parse(finished) ?: return false
    val chat = parse(updated) ?: return false
    return chat.isAfter(finish)
}

/** True while a failure still needs attention; a handled one stops ranking and reading as failed. */
val ScheduledTask.unresolvedError: Boolean get() = hasError && !failureHandled()

/**
 * Desktop automation order: unresolved failures first, then active tasks, then paused
 * ones, each group by next run (tasks without a next run last).
 */
private fun ScheduledTask.failureRank(): Int = when {
    unresolvedError -> 0
    active -> 1
    else -> 2
}

private fun ScheduledTask.nextRunOrder(): Long = nextRunAt?.let { raw ->
    runCatching { java.time.OffsetDateTime.parse(raw).toInstant().toEpochMilli() }.getOrNull()
} ?: Long.MAX_VALUE

fun orderedScheduledTasks(tasks: List<ScheduledTask>): List<ScheduledTask> =
    tasks.sortedWith(compareBy({ it.failureRank() }, { it.nextRunOrder() }))

fun scheduledSidebarGroups(
    chats: List<Chat>,
    tasks: List<ScheduledTask>,
    search: String,
    expanded: Set<String>,
    collapsed: Set<String> = emptySet(),
    boardStatuses: Map<String, SidebarTreeStatus> = emptyMap(),
): List<ScheduledSidebarGroup> {
    val ordered = orderedScheduledTasks(tasks)
    val ids = scheduledChatIds(chats)
    val source = chats.filter { it.id in ids }
    val allRows = sidebarChats(source, "", expanded, collapsed, boardStatuses)
    val searched = sidebarChats(source, search, expanded, collapsed, boardStatuses)
    val result = mutableListOf<ScheduledSidebarGroup>()
    val taskChatIds = ordered.mapNotNull { it.chatId }.toSet()
    for (task in ordered) {
        val matches = task.name.contains(search.trim(), ignoreCase = true)
        val rows = (if (matches) allRows else searched).filter { it.root.id == task.chatId }
        if (!matches && rows.isEmpty()) continue
        result.add(ScheduledSidebarGroup(task, rows.firstOrNull { it.depth == 0 }, rows.filter { it.depth > 0 }))
    }
    for (root in searched.filter { it.depth == 0 && it.chat.id !in taskChatIds }) {
        result.add(ScheduledSidebarGroup(null, root, searched.filter { it.root.id == root.chat.id && it.depth > 0 }))
    }
    return result
}

/** One day's slice of the recent list: its root chats, each followed by its visible descendants. */
data class SidebarDayGroup(val day: java.time.LocalDate?, val rows: List<SidebarChatEntry>)

/**
 * Splits newest-first rows into runs of the same local day, judged by each root chat's last update.
 * Descendants stay with their root, so a tree never breaks across headings.
 */
fun sidebarDayGroups(rows: List<SidebarChatEntry>, zone: java.time.ZoneId): List<SidebarDayGroup> {
    val groups = mutableListOf<SidebarDayGroup>()
    var day: java.time.LocalDate? = null
    var current = mutableListOf<SidebarChatEntry>()
    for (entry in rows) {
        if (entry.depth == 0) {
            val entryDay = localDay(entry.chat.updatedAt, zone)
            // The list is ordered by activity, which can put a chat dated later below an older one; such a chat
            // stays in the group it sits in, so each day heads at most one group.
            val older = entryDay != null && (day == null || entryDay.isBefore(day))
            if (current.isEmpty()) day = entryDay
            else if (older) {
                groups += SidebarDayGroup(day, current)
                current = mutableListOf()
                day = entryDay
            }
        }
        current += entry
    }
    if (current.isNotEmpty()) groups += SidebarDayGroup(day, current)
    return groups
}
