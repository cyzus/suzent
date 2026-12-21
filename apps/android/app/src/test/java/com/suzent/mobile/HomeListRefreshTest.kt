package com.suzent.mobile

import java.time.LocalDate
import java.time.ZoneId
import java.util.Locale
import org.junit.Assert.assertEquals
import org.junit.Test

class HomeListRefreshTest {
    private val zone = ZoneId.of("Asia/Shanghai")

    private fun entry(id: String, updatedAt: String?, depth: Int = 0) =
        SidebarChatEntry(Chat(id, id, false, emptyList(), updatedAt = updatedAt), depth, 0)

    @Test fun dayGroupsKeepDescendantsWithTheirRoot() {
        val rows = listOf(
            entry("a", "2026-12-18T12:09:00+00:00"),
            entry("b", "2026-12-18T02:00:00+00:00"),
            entry("b-child", "2026-12-16T01:00:00+00:00", depth = 1),
            entry("c", "2026-12-17T03:00:00+00:00"),
        )
        val groups = sidebarDayGroups(rows, zone)
        assertEquals(listOf(LocalDate.of(2026, 12, 18), LocalDate.of(2026, 12, 17)), groups.map { it.day })
        assertEquals(listOf("a", "b", "b-child"), groups[0].rows.map { it.chat.id })
    }

    @Test fun aChatDatedOutOfOrderStaysInItsGroupSoNoDayRepeats() {
        val rows = listOf(
            entry("a", "2026-12-18T12:00:00+00:00"),
            entry("b", "2026-12-17T03:00:00+00:00"),
            entry("c", "2026-12-18T14:00:00+00:00"),
            entry("d", "2026-12-16T03:00:00+00:00"),
        )
        val groups = sidebarDayGroups(rows, zone)
        assertEquals(listOf(LocalDate.of(2026, 12, 18), LocalDate.of(2026, 12, 17), LocalDate.of(2026, 12, 16)), groups.map { it.day })
        assertEquals(listOf("b", "c"), groups[1].rows.map { it.chat.id })
    }

    @Test fun dayHeadingsNameTodayAndYesterdayThenDateAndWeekday() {
        val today = LocalDate.of(2026, 12, 18)
        fun heading(day: LocalDate) = dayHeading(day, today, Locale.US, "Today", "Yesterday") { if (it == "yMMMd") "MMM d, y" else "MMM d" }
        assertEquals("Today", heading(today))
        assertEquals("Yesterday", heading(today.minusDays(1)))
        assertEquals("Dec 2 · Wed", heading(LocalDate.of(2026, 12, 2)))
        assertEquals("Dec 2, 2025 · Tue", heading(LocalDate.of(2025, 12, 2)))
    }

    @Test fun regentPreviewDropsTheRelayHeader() {
        val raw = "[Agent message from 内容补充与完善 (c3475d8e-c167-4d23-9a96-b9a93bab56a3)]\n<!-- suzent-agent-inbox:1 -->\n**已完成**三项口径统一"
        assertEquals("内容补充与完善 · 已完成三项口径统一", regentPreview(raw))
        assertEquals("All clear", regentPreview("**All clear**"))
    }

    @Test fun regentPreviewHidesTheQuietToken() {
        assertEquals("", regentPreview("HEARTBEAT_OK"))
        assertEquals("", regentPreview("Nothing new. HEARTBEAT_OK"))
        assertEquals("Deploy failed on main", regentPreview("Deploy failed on main"))
    }

    @Test fun chatStampsReadLikeAMessagingApp() {
        val now = java.time.ZonedDateTime.of(2026, 10, 29, 15, 0, 0, 0, java.time.ZoneOffset.UTC)
        fun stamp(raw: String) = chatListStamp(raw, now, Locale.US, true, "Yesterday") { if (it == "Hm") "HH:mm" else "MMM d" }
        assertEquals("09:30", stamp("2026-10-29T09:30:00Z"))
        assertEquals("Yesterday", stamp("2026-10-28T23:00:00Z"))
        assertEquals("Mon", stamp("2026-10-26T12:00:00Z"))
        assertEquals("Oct 1", stamp("2026-10-01T12:00:00Z"))
    }
}
