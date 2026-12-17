package com.suzent.mobile

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class MailboxTest {
    @Test fun serverCountIsAuthoritativeAndEventsAreNotUnreadNotifications() {
        val page = MailboxPage.parse(JSONObject(javaClass.getResource("/mailbox-fixture.json")!!.readText()))
        assertEquals(7, page.unread)
        assertTrue(page.hasMore)
        assertEquals(listOf(true, false, false), page.items.map { it.unread })
        assertNull(page.items[0].chatId)
        assertEquals("shared", page.items[1].chatId)
        assertEquals(listOf("schedule", "agent_inbox", "webhook"), page.items.map { it.sourceKind })
    }
    @Test fun rendersBackendPresentationAndGroupsOnlyByServerKey() {
        val fixtures = org.json.JSONArray(javaClass.getResource("/mailbox-thread-fixtures.json")!!.readText())
        for (index in 0 until fixtures.length()) {
            val fixture = fixtures.getJSONObject(index).getJSONObject("presentation")
            val result = MailboxPresentation.parse(fixture)
            assertEquals(fixture.getString("title"), result.title)
            assertEquals(fixture.getString("threadKey"), result.threadKey)
            assertEquals(fixture.opt("detail") as? String, result.detail)
        }
        val base = MailboxPage.parse(JSONObject(javaClass.getResource("/mailbox-fixture.json")!!.readText())).items.first()
        val presentation = MailboxPresentation("thread-a", "Subject", null, "any-webhook", null, "inbox")
        val first = base.copy(id = 1, presentation = presentation)
        val latest = base.copy(id = 6, readAt = "read", presentation = presentation)
        val other = base.copy(id = 2, presentation = presentation.copy(threadKey = "thread-b"))
        val legacy = base.copy(id = 3)
        val threads = mailboxThreads(listOf(first, latest, latest, other, legacy))
        assertEquals(3, threads.size)
        assertEquals(listOf(6, 1), threads.first().items.map { it.id })
        assertEquals(listOf(1), threads.first().unreadIds)
        assertEquals(2, mailboxThreads(listOf(legacy, legacy.copy(id = 4))).size)
    }
    @Test fun continuousInboxKeepsLoadedEventsAndDeduplicatesPageOverlap() = kotlinx.coroutines.runBlocking {
        val fixture = MailboxPage.parse(JSONObject(javaClass.getResource("/mailbox-fixture.json")!!.readText())).items.first()
        val calls = mutableListOf<Int>()
        val result = mailboxWindow(100) { offset ->
            calls.add(offset)
            when (offset) {
                0 -> MailboxPage(listOf(fixture.copy(id = 3), fixture.copy(id = 2)), 7, true)
                else -> MailboxPage(listOf(fixture.copy(id = 2), fixture.copy(id = 1)), 6, false)
            }
        }
        assertEquals(listOf(0, 50), calls)
        assertEquals(listOf(3, 2, 1), result.items.map { it.id })
        assertEquals(6, result.unread)
        assertFalse(result.hasMore)
    }

    private fun inboxItem(id: Int, status: String = "routed", read: Boolean = false, createdAt: String = "2026-12-11T09:00:00Z",
                          thread: String? = null, summary: String = "Title $id", card: MailboxCard? = null) =
        MailboxItem(id, "github", "push", summary, "{}", status, null, createdAt, if (read) createdAt else null,
            MailboxPresentation(thread, "Title $id", null, "GitHub", null, "inbox"), "webhook", card)

    @Test fun inboxScopesSeparateUnreadFromWhatNeedsTheUser() {
        val threads = mailboxThreads(listOf(inboxItem(1, "notified"), inboxItem(2, "notified", read = true),
            inboxItem(3, "error"), inboxItem(4, "unrouted"), inboxItem(5, "routed")))
        assertEquals(listOf(1), mailboxVisibleThreads(threads, MailboxScope.UNREAD, emptySet()).map { it.latest.id })
        assertEquals(listOf(4, 3, 1), mailboxVisibleThreads(threads, MailboxScope.NEEDS_YOU, emptySet()).map { it.latest.id })
        assertEquals(5, mailboxVisibleThreads(threads, MailboxScope.ALL, emptySet()).size)
    }

    @Test fun archivedThreadReturnsWhenANewerEventArrives() {
        val first = mailboxThreads(listOf(inboxItem(1, thread = "t")))
        assertTrue(mailboxVisibleThreads(first, MailboxScope.ALL, setOf(1)).isEmpty())
        val newer = mailboxThreads(listOf(inboxItem(2, thread = "t"), inboxItem(1, thread = "t")))
        assertEquals(listOf(2), mailboxVisibleThreads(newer, MailboxScope.ALL, setOf(1)).map { it.latest.id })
    }

    @Test fun inboxSectionsGroupByTheLatestEventsDay() {
        val zone = java.time.ZoneId.of("Asia/Shanghai")
        val now = java.time.ZonedDateTime.of(2026, 12, 11, 10, 0, 0, 0, zone)
        val threads = mailboxThreads(listOf(
            inboxItem(5, createdAt = "2026-12-11T10:00:30+08:00"),
            inboxItem(4, createdAt = "2026-12-11T00:10:00+08:00"),
            inboxItem(3, createdAt = "2026-12-10T23:59:00+08:00"),
            inboxItem(2, createdAt = "2026-12-01T08:00:00+08:00"),
            inboxItem(1, createdAt = "not a date")))
        val sections = mailboxSections(threads, now)
        assertEquals(listOf(MailboxDay.TODAY, MailboxDay.YESTERDAY, MailboxDay.EARLIER), sections.map { it.day })
        assertEquals(listOf(listOf(5, 4), listOf(3), listOf(2, 1)), sections.map { section -> section.threads.map { it.latest.id } })
    }

    @Test fun snippetPrefersTheCardBodyAsPlainText() {
        val card = MailboxCard(false, emptyList(), listOf(MailboxFact("repo", "suzent", true, false)), emptyList(), 0,
            "## Review\n- **Fix** the [docs](https://x.y) for `snake_case`", null)
        assertEquals("Review Fix the docs for snake_case", mailboxSnippet(inboxItem(1, card = card)))
        assertEquals("suzent", mailboxSnippet(inboxItem(2, card = card.copy(body = null))))
        assertNull(mailboxSnippet(inboxItem(3, summary = "Title 3")))
        assertEquals("Deploy ran", mailboxSnippet(inboxItem(4, summary = "Deploy ran")))
    }

    @Test fun mergeMailboxPageAppendsUnseenItemsAndParsesPayloadFlagsAndInlineChats() {
        val raw = JSONObject("""
            {
              "items": [
                {
                  "id": 10, "source": "github", "eventType": "push", "summary": "Big",
                  "payload": "preview", "hasPayload": true, "payloadTruncated": true,
                  "status": "notified", "chatId": "c1", "createdAt": "2026-12-11T09:00:00Z", "readAt": null
                }
              ],
              "unread": 2,
              "hasMore": true,
              "chats": [{"id": "c1", "title": "Alerts", "isRunning": false, "messages": []}]
            }
        """.trimIndent())
        val page1 = MailboxPage.parse(raw)
        assertEquals(1, page1.items.size)
        assertTrue(page1.items[0].hasRawPayload)
        assertTrue(page1.items[0].needsPayloadFetch)
        assertEquals(listOf("c1"), page1.chats?.map { it.id })

        val overlap = page1.items[0]
        val older = inboxItem(9, summary = "Older")
        val page2 = MailboxPage(listOf(overlap, older), unread = 1, hasMore = false, chats = listOf(Chat("c2", "Two", false, emptyList())))
        val merged = mergeMailboxPage(page1, page2)
        assertEquals(listOf(10, 9), merged.items.map { it.id })
        assertEquals(1, merged.unread)
        assertFalse(merged.hasMore)
        assertEquals(setOf("c1", "c2"), merged.chats?.map { it.id }?.toSet())
    }

    @Test fun mergeMailboxRefreshRetainsTailOnlyWhenOverlapping() {
        val existing = MailboxPage(listOf(inboxItem(100), inboxItem(99), inboxItem(50), inboxItem(1)), unread = 0, hasMore = false)

        val overlappingFresh = MailboxPage(listOf(inboxItem(105), inboxItem(100), inboxItem(99)), unread = 2, hasMore = true)
        val kept = mergeMailboxRefresh(existing, overlappingFresh)
        assertEquals(listOf(105, 100, 99, 50, 1), kept.items.map { it.id })
        assertEquals(2, kept.unread)
        assertFalse(kept.hasMore)

        val gappedFresh = MailboxPage(listOf(inboxItem(160), inboxItem(111)), unread = 5, hasMore = true)
        val reset = mergeMailboxRefresh(existing, gappedFresh)
        assertEquals(listOf(160, 111), reset.items.map { it.id })
        assertEquals(5, reset.unread)
        assertTrue(reset.hasMore)
    }
}
