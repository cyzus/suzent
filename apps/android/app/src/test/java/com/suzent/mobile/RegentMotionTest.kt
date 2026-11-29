package com.suzent.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

class RegentMotionTest {
    @Test fun activityRanksWorkingThenWaitingThenUnread() {
        assertEquals(RegentActivity.WORKING, RegentActivity.of(working = true, waiting = true, unread = true))
        assertEquals(RegentActivity.WAITING, RegentActivity.of(working = false, waiting = true, unread = true))
        assertEquals(RegentActivity.UNREAD, RegentActivity.of(working = false, waiting = false, unread = true))
        assertEquals(RegentActivity.IDLE, RegentActivity.of(working = false, waiting = false, unread = false))
    }

    @Test fun workingPlaysEveryActInTurnAndLoops() {
        assertEquals(listOf(RegentWorkAct.ROLL_CALL, RegentWorkAct.PATROL, RegentWorkAct.STAMP, RegentWorkAct.REVIEW, RegentWorkAct.ROLL_CALL),
            listOf(1.0, 9.0, 15.0, 20.0, 25.0).map { regentWorkAct(it).first })
    }

    @Test fun workingActsHandOverWithoutAJump() {
        val boundary = RegentWorkAct.ROLL_CALL.duration
        val before = regentHeadPose(RegentActivity.WORKING, boundary - .001)
        val after = regentHeadPose(RegentActivity.WORKING, boundary + .001)
        assertTrue(abs(before.rotation - after.rotation) < .1)
        assertTrue(abs(before.gazeX - after.gazeX) < .1)
    }

    @Test fun stateChangesBlendFromWhereTheHeadIs() {
        val engine = RegentEngine()
        var time = 0.0
        var last = engine.frame(RegentActivity.IDLE, time, reduced = false, hasBadge = false)
        repeat(120) { time += 1.0 / 60; last = engine.frame(RegentActivity.IDLE, time, reduced = false, hasBadge = false) }
        time += 1.0 / 60
        val switched = engine.frame(RegentActivity.WORKING, time, reduced = false, hasBadge = false)
        assertTrue(abs(switched.head.rotation - last.head.rotation) < .5)
        assertTrue(abs(switched.head.gazeX - last.head.gazeX) < .3)
    }

    @Test fun tossedCrownFliesAndLandsBackOnTheHead() {
        val engine = RegentEngine()
        var time = 0.0
        engine.frame(RegentActivity.IDLE, time, reduced = false, hasBadge = false)
        engine.toss()
        var highest = 0.0
        repeat(90) {
            time += 1.0 / 60
            highest = minOf(highest, engine.frame(RegentActivity.IDLE, time, reduced = false, hasBadge = false).crownY)
        }
        assertTrue(highest < -4)
        assertTrue(abs(engine.frame(RegentActivity.IDLE, time + 1.0 / 60, reduced = false, hasBadge = false).crownY) < .01)
    }

    @Test fun comingBackAfterAPauseStartsAtRest() {
        val engine = RegentEngine()
        engine.frame(RegentActivity.IDLE, 0.0, reduced = false, hasBadge = false)
        engine.toss()
        engine.frame(RegentActivity.IDLE, .05, reduced = false, hasBadge = false)
        val back = engine.frame(RegentActivity.IDLE, 30.0, reduced = false, hasBadge = false)
        assertEquals(0.0, back.crownY, 0.0)
        assertEquals(0.0, back.squash, 0.0)
    }

    @Test fun leaningTowardTheBadgeBumpsIt() {
        val engine = RegentEngine()
        var time = 0.0
        var shaken = 0.0
        repeat(60 * 6) {
            time += 1.0 / 60
            shaken = maxOf(shaken, abs(engine.frame(RegentActivity.UNREAD, time, reduced = false, hasBadge = true).badgeRotation))
        }
        assertTrue(shaken > 1)
    }

    @Test fun waitingGemPulsesToYellowLikeDesktop() {
        assertEquals(0.0, regentGemPulse(0.0), 1e-9)
        assertEquals(1.0, regentGemPulse(.8), 1e-9)
        assertEquals(0.0, regentGemPulse(1.6), 1e-9)
    }

    @Test fun reducedMotionHoldsStillButStillTintsTheGem() {
        val frame = RegentEngine().frame(RegentActivity.WAITING, 3.0, reduced = true, hasBadge = false)
        assertEquals(RegentHeadPose(), frame.head)
        assertEquals(0.0, frame.crownY, 0.0)
        assertEquals(1.0, frame.gemYellow, 0.0)
    }
}
