package com.suzent.mobile

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class ActivityPresentationTest {
    @Test fun sharedTimingContract() {
        val fixtures = JSONArray(javaClass.getResource("/activity-timing-fixtures.json")!!.readText())
        for (i in 0 until fixtures.length()) {
            val fixture = fixtures.getJSONObject(i)
            val chat = Chat.parse(JSONObject().put("id", "test").put("messages", fixture.getJSONArray("messages")))
            assertEquals(fixture.getString("name"), fixture.opt("seconds") as? Int, presentMessages(chat.messages).last().workedSeconds)
        }
    }
    @Test fun toolIconsAndMotionFollowDesktop() {
        assertEquals("document-text", activityToolIcon("Read"))
        assertEquals("cpu-chip", activityToolIcon("mcp__server__memory_search"))
        assertEquals("circle-stack", activityToolIcon("query_database"))
        assertEquals("wrench-screwdriver", activityToolIcon("mystery"))
        assertEquals("clock", activityToolIcon("run_command", "pending"))
        assertEquals("no-symbol", activityToolIcon("run_command", "denied"))
        assertEquals("terminal", activityToolAnimation("Bash", running = true))
        assertEquals("radar", activityToolAnimation("grep_search", running = true))
        assertEquals("cursor", activityToolAnimation("browser_action", running = true))
        assertEquals("none", activityToolAnimation("grep_search", running = true, hasOutput = true))
        assertEquals("pending", activityToolAnimation("grep_search", "pending"))
        assertEquals(.5, Curve.linear.at(.5), 1e-6)
        assertEquals("grep", activityRunningSurface("grep_search"))
        assertEquals("read", activityRunningSurface("Read"))
        assertEquals("command", activityRunningSurface("Bash"))
        assertEquals("commandWatch", activityRunningSurface("check_command"))
        assertEquals("vision", activityRunningSurface("vision_describe"))
        assertEquals("web", activityRunningSurface("web_search"))
        assertEquals("generic", activityRunningSurface("mystery"))
        // A command prints nothing until its Enter flash, then output scrolls in on the right.
        assertTrue(runningScene("command", .1, 300.0, 46.0).isEmpty())
        assertTrue(runningScene("command", 1.0, 300.0, 46.0).isNotEmpty())
        for (kind in listOf("commandWatch", "delegate", "skill", "schedule", "generic", "read", "edit", "browser", "image", "speech", "message", "tasks", "grep", "web", "recall", "vision", "list")) {
            assertTrue(kind, runningScene(kind, 1.3, 300.0, 46.0).isNotEmpty())
        }
        assertTrue(runningSurfaceIsRowOverlay("generic"))
        assertTrue(runningSurfaceIsRowOverlay("browser"))
        assertFalse(runningSurfaceIsRowOverlay("edit"))
        // The web page loading bar runs along the bottom edge of the row.
        val bar = runningScene("browser", 1.0, 300.0, 46.0).single() as RunningMark.Rect
        assertEquals(46.0, bar.y + bar.height, 1e-9)
        assertTrue(runningScene("edit", 1.8, RunningSurfaceLayout.MIN_SLOT_WIDTH - 1, 24.0, inSlot = true).isEmpty())
        val narrowEdit = runningScene("edit", 1.8, RunningSurfaceLayout.MIN_SLOT_WIDTH, 24.0, inSlot = true)
        assertTrue(narrowEdit.isNotEmpty())
        for (mark in narrowEdit) {
            if (mark is RunningMark.Rect) {
                assertTrue(mark.x >= 0.0 && mark.x + mark.width <= RunningSurfaceLayout.MIN_SLOT_WIDTH + 0.01)
            }
        }
        assertTrue(runningScene("delegate", 0.6, RunningSurfaceLayout.MIN_SLOT_WIDTH, 24.0, inSlot = true).isNotEmpty())
        assertEquals(ConveyorFrame(0.0, listOf(-10.0, 8.0, 26.0)), conveyorFrame(0.0))
        assertEquals(listOf(-1.0, 17.0, 35.0), conveyorFrame(Conveyor.PERIOD / 2).cubes.map { Math.round(it * 1e6) / 1e6 })
        assertTrue(conveyorFrame(Conveyor.PERIOD * .999).cubes.max() > Conveyor.WIDTH - 1)
        assertEquals(ThinkingLabelFrame(.2, 0.0, .5), thinkingLabelFrame(1.8 * .13))
        assertEquals(ThinkingLabelFrame(.2, 0.0, 1.0), thinkingLabelFrame(1.8 * .3))
        assertEquals(1.0, thinkingLabelFrame(1.8 * .9).barStart, 1e-9)
        assertEquals(.35, thinkingLabelFrame(1.8 * .9).sweep, 1e-9)
        assertEquals(.5, Curve.easeInOut.at(.5), 1e-3)
        assertEquals(12.0, toolIconPose("pending", 1.4 * .3).rotation, 1e-6)
        assertEquals(-7.0, toolIconPose("scan", 0.0).sweepY, 1e-9)
        assertEquals(.35, toolIconPose("terminal", .5).alpha, 1e-6)
        assertEquals(.25, cycle(2.25, 1.0), 1e-9)
        assertEquals(.75, cycle(1.25, 1.0, alternate = true), 1e-9)
    }
    @Test fun disclosurePreservesAnswerAndFailedOutput() {
        val parts = listOf(MessagePart("text", text = "Checking"), MessagePart("tool", toolName = "read_file", output = """{"success":false,"error":"File missing"}""", state = "completed"), MessagePart("text", text = "Final answer"))
        assertEquals(2, activityFinalStart(parts))
        assertTrue(activityFailed(parts[1]))
        assertEquals("File missing", activityDetail(parts[1].output, true))
        assertEquals("1m 5s", activityDuration(65))
        assertEquals("0s", activityDuration(0))
        assertEquals("Saved", activityDetail("""{"message":"Saved","success":true}""", true))
        assertEquals(0, activityFinalStart(listOf(MessagePart("text", text = "Answer"))))
    }
}
