package com.suzent.mobile

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.pow
import kotlin.math.sin

/** What the home Regent is acting out, most urgent first: working outranks waiting, which outranks unread. */
enum class RegentActivity {
    IDLE, WORKING, WAITING, UNREAD;

    companion object {
        fun of(working: Boolean, waiting: Boolean, unread: Boolean): RegentActivity =
            if (working) WORKING else if (waiting) WAITING else if (unread) UNREAD else IDLE
    }
}

/** The ways Regent looks busy while it coordinates, played in turn; each runs whole loops so it hands over calmly. */
enum class RegentWorkAct(val duration: Double) {
    /** Looks left, centre and right with a small nod at each, checking on every project. */
    ROLL_CALL(7.8),
    /** Turns the whole head slowly to one side, holds, then to the other. */
    PATROL(6.0),
    /** Dips quickly and steadily, like stamping approvals. */
    STAMP(5.0),
    /** Looks down at the list and reads a row left to right, nodding at its end. */
    REVIEW(5.2),
}

/**
 * Where the head is aiming, in the mark's 24×36 units. Rotation is degrees, clockwise, about the head's bottom
 * centre (12, 36); [dy] moves the head down; the gaze moves both eyes.
 */
data class RegentHeadPose(val rotation: Double = 0.0, val dy: Double = 0.0, val gazeX: Double = 0.0, val gazeY: Double = 0.0) {
    fun mixed(to: RegentHeadPose, amount: Double): RegentHeadPose {
        fun mix(a: Double, b: Double) = a + (b - a) * amount
        return RegentHeadPose(mix(rotation, to.rotation), mix(dy, to.dy), mix(gazeX, to.gazeX), mix(gazeY, to.gazeY))
    }
}

private fun clamped(value: Double) = value.coerceIn(0.0, 1.0)
private fun smooth(value: Double) = clamped(value).let { it * it * (3 - 2 * it) }
private fun easeInOut(value: Double): Double {
    val v = clamped(value)
    return if (v < .5) 4 * v * v * v else 1 - (-2 * v + 2).pow(3) / 2
}
private fun span(t: Double, from: Double, to: Double) = clamped((t - from) / (to - from))
private fun bump(t: Double, from: Double, to: Double) = if (t > from && t < to) sin(span(t, from, to) * PI) else 0.0
private fun wrap(t: Double, period: Double) = ((t % period) + period) % period

/** Two slow, unrelated sines: a drift that never visibly repeats, like the chat bot's idle sway at half the size. */
private fun drift(t: Double, scale: Double) = scale * (sin(.5 * t) + .4 * sin(.17 * t))

/** Seconds a change of state, or of working act, takes to blend. */
const val REGENT_BLEND_DURATION = 0.6

/** Which working act plays at [seconds], and how far into it. */
fun regentWorkAct(seconds: Double): Pair<RegentWorkAct, Double> {
    var local = wrap(seconds, RegentWorkAct.entries.sumOf { it.duration })
    for (act in RegentWorkAct.entries) {
        if (local < act.duration) return act to local
        local -= act.duration
    }
    return RegentWorkAct.ROLL_CALL to 0.0
}

private fun workPose(act: RegentWorkAct, t: Double): RegentHeadPose {
    val base = drift(t, .5)
    return when (act) {
        RegentWorkAct.ROLL_CALL -> {
            val spots = listOf(-1.5, 0.0, 1.5)
            val local = wrap(t, 3.9)
            val index = (local / 1.3).toInt() % 3
            val beat = local % 1.3
            val previous = spots[(index + 2) % 3]
            val gazeX = previous + (spots[index] - previous) * easeInOut(span(beat, 0.0, .25))
            val nod = bump(beat, .5, .85)
            RegentHeadPose(base + gazeX * 1.2 + nod * 1.2, nod * 1.4, gazeX, .3)
        }
        RegentWorkAct.PATROL -> {
            val local = wrap(t, 6.0)
            val side = easeInOut(span(local, .2, 1.1)) * (1 - easeInOut(span(local, 2.6, 3.5))) -
                easeInOut(span(local, 3.5, 4.4)) * (1 - easeInOut(span(local, 5.6, 6.0)))
            RegentHeadPose(base - 9 * side, 0.0, -1.7 * side, -.2)
        }
        RegentWorkAct.STAMP -> {
            val local = wrap(t, 1.25)
            val down = if (local < .12) smooth(local / .12) else if (local < .2) 1.0 else 1 - smooth(span(local, .2, .6))
            RegentHeadPose(base + down * 1.5, down * 2.4, 0.0, 1.1)
        }
        RegentWorkAct.REVIEW -> {
            val local = wrap(t, 2.6)
            val nod = bump(local, 1.95, 2.45)
            val gazeX = -1.3 + 2.6 * easeInOut(span(local, .1, 1.8))
            RegentHeadPose(base + gazeX * .5 + nod * 1.2, nod * 1.3, gazeX, 1.5)
        }
    }
}

/** Where the head aims for [activity] at [t] seconds. Working acts hand over to each other through a blend. */
fun regentHeadPose(activity: RegentActivity, t: Double): RegentHeadPose = when (activity) {
    RegentActivity.IDLE -> {
        val local = wrap(t, 12.0)
        val left = easeInOut(span(local, 2.0, 2.4)) * (1 - easeInOut(span(local, 4.2, 4.6)))
        val right = easeInOut(span(local, 6.5, 6.9)) * (1 - easeInOut(span(local, 7.8, 8.2)))
        // Tilting too far lets the crown slide; straightening up afterwards brings it back.
        val over = easeInOut(span(local, 9.4, 9.9)) * (1 - easeInOut(span(local, 10.6, 11.2)))
        RegentHeadPose(drift(t, .6) - 5 * left + 4 * right + 11 * over, 0.0, -1.5 * left + 1.4 * right + .9 * over, -.4 * over)
    }
    RegentActivity.WORKING -> {
        val (act, elapsed) = regentWorkAct(t)
        val pose = workPose(act, t)
        if (elapsed >= REGENT_BLEND_DURATION) pose
        else {
            val acts = RegentWorkAct.entries
            workPose(acts[(act.ordinal + acts.size - 1) % acts.size], t).mixed(pose, easeInOut(elapsed / REGENT_BLEND_DURATION))
        }
    }
    RegentActivity.WAITING -> {
        val local = wrap(t, 3.6)
        val nod = bump(local, 2.0, 2.35) + bump(local, 2.45, 2.8)
        RegentHeadPose(drift(t, .6) + nod * 2, nod * 2.2, 0.0, -.2)
    }
    RegentActivity.UNREAD -> {
        val local = wrap(t, 6.5)
        val look = easeInOut(span(local, 3.0, 3.4)) * (1 - easeInOut(span(local, 5.2, 5.7)))
        val tilt = easeInOut(span(local, 3.2, 3.7)) * (1 - easeInOut(span(local, 4.9, 5.5)))
        RegentHeadPose(drift(t, .6) + 12 * tilt, 0.0, 1.6 * look, -1.2 * look)
    }
}

/** Desktop's regentGemPulse: the gem eases from plain to brand yellow and back every 1.6s while something waits. */
fun regentGemPulse(seconds: Double): Double = .5 - .5 * kotlin.math.cos(wrap(seconds, 1.6) / 1.6 * 2 * PI)

/** Blinks at uneven gaps, closing, holding, then opening a touch past round before settling, with one double blink. */
fun regentBlink(seconds: Double): Double {
    val local = wrap(seconds, 14.5)
    for (start in listOf(.4, 3.9, 4.25, 8.6, 12.1)) {
        val elapsed = local - start
        if (elapsed >= 0 && elapsed < .07) return .05
        if (elapsed >= .07 && elapsed < .15) return .05 + 1.03 * smooth((elapsed - .07) / .08)
        if (elapsed >= .15 && elapsed < .3) return 1.08 - .08 * smooth((elapsed - .15) / .15)
    }
    return 1.0
}

/**
 * One drawn frame of the home Regent, in the mark's 24×36 units. [crownY] is the crown's drop relative to its seat
 * (negative is up, in the air); [squash] is 0 at rest and up to about 0.3 on a landing; [gemYellow] is how yellow
 * the gem is now, from plain (0) to the brand yellow (1) it pulses to while something waits on you.
 */
data class RegentFrame(
    val head: RegentHeadPose = RegentHeadPose(), val blink: Double = 1.0,
    val crownY: Double = 0.0, val crownRotation: Double = 0.0, val crownSlide: Double = 0.0,
    val squash: Double = 0.0, val gemYellow: Double = 0.0, val badgeRotation: Double = 0.0,
)

/** Geometry the engine collides against, shared with the views that draw it. */
object RegentGeometry {
    /** Unread badge centre and half size (the 20dp badge on the 40dp home mark); the crown stops against its left edge. */
    const val BADGE_X = 28.5
    const val BADGE_Y = 14.0
    const val BADGE_HALF = 6.0
    const val CROWN_RIGHT = 19.92
    const val SLIDE_LIMIT = 5.0
}

/**
 * The home Regent's motion: the head aims at its state's pose, blended over changes, and the crown is a body that
 * rests on the head under gravity, swings with its tilt, slides when it leans, and lands with a squash.
 * Call [frame] with a steadily increasing clock; it advances the physics since the previous call.
 */
class RegentEngine {
    private class Spring {
        var x = 0.0
        var v = 0.0
        fun step(target: Double, stiffness: Double, damping: Double, dt: Double) {
            v += (stiffness * (target - x) - damping * v) * dt
            x += v * dt
        }
    }

    private var activity = RegentActivity.IDLE
    private var blendFrom = RegentHeadPose()
    private var changedAt: Double? = null
    private var lastTime: Double? = null
    private var lastHead = RegentHeadPose()
    private var crownY = 0.0
    private var crownVelocity = 0.0
    private val tilt = Spring()
    private val slide = Spring()
    private val squash = Spring()
    private val badge = Spring()
    private var tint = 0.0
    private var pendingToss = false
    private var restPending = false

    /** Flick the crown up; it flies and lands on its own. */
    fun toss() { pendingToss = true }

    /** Start the next frame at rest, as when the stage comes back on screen. */
    fun rest() { restPending = true }

    fun frame(next: RegentActivity, seconds: Double, reduced: Boolean, hasBadge: Boolean): RegentFrame {
        if (next != activity) {
            blendFrom = lastHead
            changedAt = seconds
            activity = next
        }
        val tintTarget = if (activity == RegentActivity.WAITING) 1.0 else 0.0
        // Back from a pause (another screen, the background): start at rest rather than replay a stale toss.
        if (restPending || lastTime?.let { seconds - it > .5 } == true) settle(seconds)
        if (reduced) {
            lastTime = seconds
            tint = tintTarget
            return RegentFrame(gemYellow = tint)
        }
        val elapsed = (seconds - (lastTime ?: seconds)).coerceIn(0.0, .05)
        lastTime = seconds
        val steps = 4
        val dt = elapsed / steps
        var head = lastHead
        for (index in 1..steps) {
            head = pose(seconds - elapsed + dt * index)
            if (dt > 0) step(head, dt, hasBadge)
        }
        tint += (tintTarget - tint) * minOf(1.0, elapsed * 6)
        return RegentFrame(head, regentBlink(seconds), crownY - head.dy, tilt.x, slide.x,
            maxOf(0.0, -squash.x / 60), tint * regentGemPulse(seconds), badge.x * .6)
    }

    private fun settle(time: Double) {
        val head = regentHeadPose(activity, time)
        lastHead = head
        changedAt = null
        crownY = head.dy
        crownVelocity = 0.0
        tilt.x = head.rotation; tilt.v = 0.0
        listOf(slide, squash, badge).forEach { it.x = 0.0; it.v = 0.0 }
        pendingToss = false
        restPending = false
        lastTime = time
        tint = if (activity == RegentActivity.WAITING) 1.0 else 0.0
    }

    private fun pose(time: Double): RegentHeadPose {
        val target = regentHeadPose(activity, time)
        val start = changedAt ?: return target
        if (time - start >= REGENT_BLEND_DURATION) return target
        return blendFrom.mixed(target, easeInOut((time - start) / REGENT_BLEND_DURATION))
    }

    private fun step(head: RegentHeadPose, dt: Double, hasBadge: Boolean) {
        val headVelocity = (head.dy - lastHead.dy) / dt
        lastHead = head
        if (pendingToss) {
            pendingToss = false
            crownVelocity = -42.0
            squash.v += 40
        }
        crownVelocity += 140 * dt
        crownY += crownVelocity * dt
        if (crownY >= head.dy) {
            if (crownVelocity - headVelocity > 6) squash.v -= (crownVelocity - headVelocity) * 1.6
            crownY = head.dy
            crownVelocity = headVelocity + (headVelocity - crownVelocity) * .15
        }
        tilt.step(head.rotation, 140.0, 13.0, dt)
        val level = abs(head.rotation) < 4
        slide.v += (sin(tilt.x * PI / 180) * 60 - 6 * slide.v - (if (level) 45 * slide.x else 0.0)) * dt
        slide.x += slide.v * dt
        val badgeLeft = RegentGeometry.BADGE_X - RegentGeometry.BADGE_HALF - RegentGeometry.CROWN_RIGHT
        val right = if (hasBadge) minOf(RegentGeometry.SLIDE_LIMIT, badgeLeft) else RegentGeometry.SLIDE_LIMIT
        if (slide.x > right) {
            if (hasBadge && right < RegentGeometry.SLIDE_LIMIT && slide.v > 1) badge.v += slide.v * 40
            slide.x = right
            slide.v = -slide.v * .25
        }
        if (slide.x < -RegentGeometry.SLIDE_LIMIT) {
            slide.x = -RegentGeometry.SLIDE_LIMIT
            slide.v = -slide.v * .25
        }
        squash.step(0.0, 320.0, 16.0, dt)
        badge.step(0.0, 180.0, 6.0, dt)
    }
}
