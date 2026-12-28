package com.suzent.mobile

import kotlin.math.PI
import kotlin.math.floor
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin

/** One mark of a running tool's sketch, in the row's dp. Alphas multiply the ink colour. */
internal sealed interface RunningMark {
    data class Rect(val x: Double, val y: Double, val width: Double, val height: Double, val alpha: Double, val radius: Double = 1.0) : RunningMark
    data class Frame(val x: Double, val y: Double, val width: Double, val height: Double, val alpha: Double, val lineWidth: Double, val radius: Double = 1.0) : RunningMark
    data class Dot(val x: Double, val y: Double, val radius: Double, val alpha: Double) : RunningMark
    data class Ring(val x: Double, val y: Double, val radius: Double, val alpha: Double, val lineWidth: Double) : RunningMark
    data class Line(val x1: Double, val y1: Double, val x2: Double, val y2: Double, val alpha: Double, val width: Double, val dashed: Boolean = false) : RunningMark
    /** A horizontal gradient band: [stops] are positions across [x, x + width] and [alphas] their ink alpha. */
    data class Band(val x: Double, val y: Double, val width: Double, val height: Double, val stops: List<Double>, val alphas: List<Double>) : RunningMark
}

private val outputLines = listOf(listOf(30.0, 22.0), listOf(18.0, 34.0, 12.0), listOf(40.0), listOf(12.0, 26.0), listOf(24.0, 18.0, 20.0), listOf(36.0, 14.0), listOf(16.0), listOf(28.0, 30.0))
private val codeLines = listOf(listOf(22.0, 14.0, 26.0), listOf(30.0, 18.0), listOf(14.0, 12.0, 30.0), listOf(34.0, 20.0), listOf(18.0, 16.0, 22.0), listOf(26.0, 24.0), listOf(20.0, 12.0, 28.0), listOf(32.0, 18.0))
private val codeMatches = listOf(-1, 1, -1, -1, 1, -1, -1, 1)
private val chatBubbles = listOf(true to 42.0, false to 30.0, true to 55.0, true to 34.0, false to 46.0, true to 28.0)
private val recallLines = listOf(listOf(18.0, 26.0, 12.0), listOf(30.0, 16.0), listOf(14.0, 22.0, 20.0))
private data class CrawlNode(val x: Double, val y: Double, val r: Double, val from: Double, val to: Double)
private data class CrawlLink(val x1: Double, val y1: Double, val x2: Double, val y2: Double, val from: Double, val to: Double)
private val crawlNodes = listOf(
    CrawlNode(14.0, 15.0, 4.0, .02, .10), CrawlNode(48.0, 6.0, 3.0, .16, .24), CrawlNode(84.0, 23.0, 3.0, .28, .36),
    CrawlNode(60.0, 27.0, 2.5, .40, .48), CrawlNode(118.0, 8.0, 3.0, .52, .60), CrawlNode(150.0, 20.0, 2.5, .62, .70),
)
private val crawlLinks = listOf(
    CrawlLink(14.0, 15.0, 48.0, 6.0, .08, .18), CrawlLink(48.0, 6.0, 84.0, 23.0, .20, .30), CrawlLink(14.0, 15.0, 60.0, 27.0, .32, .42),
    CrawlLink(84.0, 23.0, 118.0, 8.0, .44, .54), CrawlLink(118.0, 8.0, 150.0, 20.0, .54, .64),
)

private val sceneryRidge = listOf(4.0 to 22.0, 40.0 to 22.0, 62.0 to 12.0, 76.0 to 17.0, 98.0 to 6.0, 124.0 to 20.0, 140.0 to 15.0, 156.0 to 22.0, 216.0 to 22.0)
private val sceneryParts = listOf(listOf(88.0 to 11.0, 98.0 to 6.0, 108.0 to 11.0), emptyList(), listOf(52.0 to 16.0, 62.0 to 12.0, 72.0 to 15.0))
private val sceneryTargets = listOf(listOf(90.0, 2.0, 16.0, 12.0), listOf(173.0, 2.0, 14.0, 14.0), listOf(54.0, 8.0, 16.0, 12.0))
private val sceneryFocus = listOf(
    listOf(0.0 to .6, .04 to .6, .10 to 1.0, .20 to 1.0, .30 to 0.0, .92 to 0.0, 1.0 to .6),
    listOf(0.0 to 0.0, .33 to 0.0, .40 to 1.0, .53 to 1.0, .62 to 0.0, 1.0 to 0.0),
    listOf(0.0 to 0.0, .66 to 0.0, .73 to 1.0, .86 to 1.0, .95 to 0.0, 1.0 to 0.0),
)

/** Linear keyframes: [frames] are (progress, value) pairs in order, starting at 0 and ending at 1. */
private fun keyframes(u: Double, frames: List<Pair<Double, Double>>): Double {
    for ((a, b) in frames.zipWithNext()) if (u <= b.first) return if (b.first == a.first) b.second else a.second + (b.second - a.second) * (u - a.first) / (b.first - a.first)
    return frames.last().second
}

private fun clamp01(v: Double) = v.coerceIn(0.0, 1.0)
private fun ramp(u: Double, a: Double, b: Double) = clamp01((u - a) / (b - a))
private fun smooth(t: Double) = t * t * (3 - 2 * t)
private fun easeOutBack(t: Double): Double { val c = 1.70158; val p = t - 1; return 1 + (c + 1) * p * p * p + c * p * p }

/** Layout bounds shared across desktop, iOS and Android for in-flow running tool sketches. */
internal object RunningSurfaceLayout {
    const val MIN_SLOT_WIDTH = 64.0
    const val MAX_SLOT_WIDTH = 180.0
}

/**
 * Row-wide ambient surfaces (`generic` sweep, `browser` bottom bar) stay on the row background;
 * all other tool sketches live in an in-flow trailing slot so they never collide with text.
 */
internal fun runningSurfaceIsRowOverlay(kind: String): Boolean = kind == "generic" || kind == "browser"

/**
 * Desktop's running-surface effects (RunningEffect.tsx + `.rs-*` CSS), drawn as marks for a [width]×[height] row or slot.
 * [elapsed] is seconds since the tool started running, so a command's Enter flash and first output land on time.
 * Mirrors SuzentCore's runningScene.
 */
internal fun runningScene(kind: String, elapsed: Double, width: Double, height: Double, inSlot: Boolean = false): List<RunningMark> {
    if (inSlot && !runningSurfaceIsRowOverlay(kind) && width < RunningSurfaceLayout.MIN_SLOT_WIDTH) return emptyList()
    val marks = mutableListOf<RunningMark>()
    val aw = if (inSlot) width else min(width * .42, 220.0)
    val ax = if (inSlot) 0.0 else width - 8 - aw
    val ay = 2.0
    val ah = max(0.0, height - 4)
    fun fadeL(x: Double) = if (aw > 0) clamp01((x - ax) / (aw * .22)) else 0.0
    fun fadeV(y: Double) = if (ah > 0) min(clamp01((y - ay) / (ah * .3)), clamp01((ay + ah - y) / (ah * .25))) else 0.0
    fun segments(widths: List<Double>, y: Double, alpha: Double, match: Int = -1, vertical: Boolean = false) {
        var x = ax
        widths.forEachIndexed { i, w ->
            val wpx = w / 100 * aw
            val a = (if (i == match) .95 else alpha) * fadeL(x + wpx / 2) * (if (vertical) fadeV(y) else 1.0)
            if (y >= ay && y <= ay + ah - 3 && a > .01) marks += RunningMark.Rect(x, y, wpx, 3.0, a)
            x += wpx + 5
        }
    }
    fun centredRows(count: Int, pitch: Double): List<Double> {
        val top = ay + (ah - (count * pitch - (pitch - 7))) / 2
        return (0 until count).map { top + it * pitch }
    }
    // The landscape is drawn in a 220×28 box, scaled to fit the effect area and centred in it.
    val sceneryScale = min(aw / 220, ah / 28)
    fun sceneryPoint(x: Double, y: Double) = (ax + (aw - 220 * sceneryScale) / 2 + x * sceneryScale) to (ay + (ah - 28 * sceneryScale) / 2 + y * sceneryScale)
    fun scenery(points: List<Pair<Double, Double>>, alpha: Double, upTo: Double = Double.POSITIVE_INFINITY) {
        var left = upTo
        for ((a, b) in points.zipWithNext()) {
            if (left <= 0) break
            val span = hypot(b.first - a.first, b.second - a.second)
            val part = min(1.0, left / span)
            left -= span
            val (x1, y1) = sceneryPoint(a.first, a.second)
            val (x2, y2) = sceneryPoint(a.first + (b.first - a.first) * part, a.second + (b.second - a.second) * part)
            marks += RunningMark.Line(x1, y1, x2, y2, alpha * fadeL((x1 + x2) / 2), 1.5)
        }
    }

    when (kind) {
        "command", "commandWatch", "grep" -> {
            val enter = if (kind == "command") .25 else 0.0
            if (kind == "command" && elapsed >= enter && elapsed < enter + .26) {
                val u = (elapsed - enter) / .26
                marks += RunningMark.Rect(if (inSlot) ax else 0.0, 0.0, if (inSlot) aw else width, height, .14 * (if (u < .25) u / .25 else 1 - (u - .25) / .75), 0.0)
            }
            if (kind != "command" || elapsed >= enter) {
                val slide = if (kind == "command") (1 - smooth(ramp(elapsed - enter, 0.0, .22))) * ah else 0.0
                val duration = when (kind) { "grep" -> 6.0; "commandWatch" -> 4.8; else -> 2.4 }
                val step = floor(cycle(max(0.0, elapsed - enter - (if (kind == "command") .22 else 0.0)), duration) * 8)
                val lines = if (kind == "grep") codeLines else outputLines
                for (i in 0 until 16) {
                    val y = ay + slide + i * 7 - step * 7 + 2
                    segments(lines[i % 8], y, .26, if (kind == "grep") codeMatches[i % 8] else -1, vertical = true)
                }
            }
        }
        "delegate" -> {
            val u = cycle(elapsed, 1.6)
            val mid = ay + ah / 2
            marks += RunningMark.Rect(ax, mid - 6, 12.0, 12.0, .85, 3.0)
            marks += RunningMark.Frame(ax + aw - 12, mid - 6, 12.0, 12.0, .8, 1.5, 3.0)
            val received = when {
                u >= .78 && u < .92 -> 1.0
                u >= .70 && u < .78 -> ramp(u, .70, .78)
                u >= .92 -> 1 - ramp(u, .92, 1.0)
                else -> 0.0
            }
            if (received > 0) marks += RunningMark.Rect(ax + aw - 10, mid - 4, 8.0, 8.0, .9 * received)
            val wireInset = min(18.0, aw * .24)
            val packetW = min(20.0, max(8.0, aw * .24))
            val start = ax + wireInset
            val wireEnd = max(start, ax + aw - wireInset)
            val span = max(0.0, wireEnd - start - packetW)
            marks += RunningMark.Line(start, mid, wireEnd, mid, .3, 1.0, dashed = true)
            val travel = smooth(ramp(u, 0.0, .7))
            val alpha = if (u < .1) u / .1 else if (u < .7) 1.0 else 0.0
            if (alpha > 0 && wireEnd > start) {
                marks += RunningMark.Rect(start + span * travel, mid - 3, min(packetW, wireEnd - start), 6.0, .85 * alpha, 3.0)
            }
        }
        "skill" -> {
            val current = (cycle(elapsed, 2.4) * 3).toInt()
            centredRows(3, 9.0).forEachIndexed { i, y ->
                marks += if (i == current) RunningMark.Rect(ax, y - .5, 8.0, 8.0, .9) else RunningMark.Frame(ax, y - .5, 8.0, 8.0, .5, 1.0)
                marks += RunningMark.Rect(ax + 13, y + 2, (aw - 13) * listOf(.6, .75, .5)[i], 3.0, if (i == current) .75 else .26)
            }
        }
        "schedule" -> {
            val u = cycle(elapsed, 2.4)
            val base = ay + ah - 4
            marks += RunningMark.Line(ax, base, ax + aw, base, .6, 1.5)
            var tick = ax
            while (tick < ax + aw) { marks += RunningMark.Rect(tick, base - 5, 1.0, 5.0, .5, 0.0); tick += 12 }
            val x = ax + aw * (.05 + .53 * smooth(ramp(u, 0.0, .45)))
            val bounce = when {
                u < .45 -> 0.0
                u < .52 -> -4 * ramp(u, .45, .52)
                u < .60 -> -4 * (1 - ramp(u, .52, .60))
                else -> 0.0
            }
            marks += RunningMark.Rect(x + 2.5, base - 11, 2.0, 11.0, .9, 0.0)
            marks += RunningMark.Dot(x + 3.5, base - 13 + bounce, 3.5, .9)
        }
        "read" -> {
            val u = cycle(elapsed, 2.4)
            centredRows(3, 9.0).forEachIndexed { i, y ->
                segments(outputLines[i], y + 2, .26)
                val grow = clamp01((u - i * .25) / .25)
                val fade = if (u > .85) 1 - ramp(u, .85, 1.0) else 1.0
                if (grow > 0) marks += RunningMark.Rect(ax, y, aw * grow, 7.0, .16 * fade * fadeL(ax + aw * grow / 2), 0.0)
            }
        }
        "edit" -> {
            val u = cycle(elapsed, 2.4)
            val rows = centredRows(3, 9.0)
            segments(listOf(48.0), rows[0] + 2, .26)
            val old = if (u < .15) 1.0 else if (u < .35) 1 - .88 * ramp(u, .15, .35) else .12
            segments(listOf(70.0), rows[1] + 2, .3 * old)
            val typed = floor(ramp(u, .35, .80) * 10) / 10
            val lineMax = max(0.0, aw - 4) * .78
            if (typed > 0) marks += RunningMark.Rect(ax, rows[2] + 2, lineMax * typed, 3.0, .7 * fadeL(ax + lineMax * .5))
            marks += RunningMark.Rect(ax + lineMax * typed + 2, rows[2] - 2, 2.0, 11.0, .95, 0.0)
        }
        "browser" -> {
            val u = cycle(elapsed, 1.8)
            val grow = if (u < .7) .85 * (1 - (1 - u / .7).pow(2)) else if (u < .9) .85 + .15 * ramp(u, .7, .9) else 1.0
            marks += RunningMark.Rect(0.0, height - 3, width * grow, 3.0, .85 * (if (u > .9) 1 - ramp(u, .9, 1.0) else 1.0), 0.0)
        }
        "image" -> {
            // A line-drawn landscape paints itself: the ridge draws left to right, then the sun pops in.
            val u = cycle(elapsed, 2.4)
            val fade = if (u > .88) 1 - ramp(u, .88, 1.0) else 1.0
            scenery(sceneryRidge, .95 * fade, 260 * smooth(ramp(u, 0.0, .62)))
            if (u >= .58) {
                val grow = ramp(u, .58, .70)
                val scale = if (u < .70) 1.25 * grow else 1.25 - .25 * ramp(u, .70, .76)
                val (x, y) = sceneryPoint(180.0, 9.0)
                marks += RunningMark.Ring(x, y, 4 * sceneryScale * scale, .95 * grow * fade * fadeL(x), 1.5)
            }
        }
        "speech" -> {
            for ((amplitude, period, duration, alpha) in listOf(listOf(6.5, aw / 4, 1.2, .9), listOf(4.0, aw / 2, 1.9, .4))) {
                val shift = cycle(elapsed, duration) * aw
                val mid = ay + ah / 2
                var previous: Pair<Double, Double>? = null
                var x = ax
                while (x <= ax + aw) {
                    val y = mid + amplitude * sin((x - ax + shift) / period * 2 * PI)
                    previous?.let { (px, py) ->
                        val edge = min(clamp01((x - ax) / (aw * .25)), clamp01((ax + aw - x) / (aw * .15)))
                        marks += RunningMark.Line(px, py, x, y, alpha * edge, 1.6)
                    }
                    previous = x to y
                    x += 4
                }
            }
        }
        "message" -> {
            val step = floor(cycle(elapsed, 3.0) * 6)
            for (i in 0 until 12) {
                val (mine, bubble) = chatBubbles[i % 6]
                val y = ay + i * 7 - step * 7 + 3
                val w = bubble / 100 * aw
                val x = if (mine) ax + aw - w else ax
                val a = (if (mine) .6 else .26) * fadeV(y) * fadeL(x + w / 2)
                if (y >= ay && y <= ay + ah - 4 && a > .01) marks += RunningMark.Rect(x, y, w, 4.0, a, 2.0)
            }
        }
        "tasks" -> {
            val u = cycle(elapsed, 2.4)
            centredRows(3, 9.0).forEachIndexed { i, y ->
                marks += RunningMark.Frame(ax, y, 7.0, 7.0, .6, 1.5)
                val on = ramp(u, .10 + i * .18, .18 + i * .18) * (if (u > .88) 1 - ramp(u, .88, 1.0) else 1.0)
                if (on > 0) marks += RunningMark.Rect(ax + 3.5 - 2.5 * on, y + 3.5 - 2.5 * on, 5 * on, 5 * on, .95, 0.0)
                marks += RunningMark.Rect(ax + 13, y + 2, (aw - 13) * listOf(.62, .48, .7)[i], 3.0, .26)
            }
        }
        "web" -> {
            val u = cycle(elapsed, 3.6)
            val group = if (u < .06) u / .06 else if (u < .86) 1.0 else 1 - ramp(u, .86, 1.0)
            val drift = if (u < .86) 4 * (1 - smooth(ramp(u, 0.0, .86))) else -6 * smooth(ramp(u, .86, 1.0))
            val sx = aw / 160
            val sy = ah / 30
            for (link in crawlLinks) {
                val drawn = smooth(ramp(u, link.from, link.to))
                if (drawn <= 0) continue
                val part = min(1.0, 60 * drawn / hypot(link.x2 - link.x1, link.y2 - link.y1))
                marks += RunningMark.Line(
                    ax + drift + link.x1 * sx, ay + link.y1 * sy,
                    ax + drift + (link.x1 + (link.x2 - link.x1) * part) * sx, ay + (link.y1 + (link.y2 - link.y1) * part) * sy,
                    .55 * group, 1.2,
                )
            }
            crawlNodes.forEachIndexed { i, node ->
                val pop = ramp(u, node.from, node.to)
                if (pop > 0) marks += RunningMark.Dot(ax + drift + node.x * sx, ay + node.y * sy, node.r * easeOutBack(pop), (if (i == 0) .95 else .8) * group)
            }
        }
        "recall" -> {
            centredRows(3, 9.0).forEachIndexed { row, y ->
                var x = ax
                recallLines[row].forEachIndexed { index, w ->
                    val t = cycle(elapsed + (row * 3 + index) * .37, 2.2)
                    val glow = if (t < .45) smooth(t / .45) else if (t < .55) 1.0 else 1 - smooth(ramp(t, .55, 1.0))
                    val wpx = w / 100 * aw
                    marks += RunningMark.Rect(x, y + 2, wpx, 3.0, .85 * (.26 + .74 * glow) * fadeL(x + wpx / 2))
                    x += wpx + 5
                }
            }
        }
        "vision" -> {
            // Corner brackets close in on one part of the landscape after another; the part being looked at brightens.
            val u = cycle(elapsed, 2.4)
            val (sunX, sunY) = sceneryPoint(180.0, 9.0)
            scenery(sceneryRidge, .5)
            marks += RunningMark.Ring(sunX, sunY, 4 * sceneryScale, .5 * fadeL(sunX), 1.5)
            sceneryParts.forEachIndexed { index, part ->
                val focus = keyframes(u, sceneryFocus[index])
                if (focus > .01) {
                    if (part.isEmpty()) {
                        marks += RunningMark.Ring(sunX, sunY, 4 * sceneryScale, .95 * focus * fadeL(sunX), 1.5)
                    } else {
                        scenery(part, .95 * focus)
                    }
                }
            }
            var box = sceneryTargets[0]
            listOf(.20 to .33, .53 to .66, .86 to 1.0).forEachIndexed { i, (from, to) ->
                if (u >= from) {
                    val t = smooth(ramp(u, from, to))
                    box = sceneryTargets[i].zip(sceneryTargets[(i + 1) % 3]) { a, b -> a + (b - a) * t }
                }
            }
            val (bx, by, bw, bh) = box
            for ((cx, cy, dx, dy) in listOf(listOf(bx, by, 1.0, 1.0), listOf(bx + bw, by, -1.0, 1.0), listOf(bx + bw, by + bh, -1.0, -1.0), listOf(bx, by + bh, 1.0, -1.0))) {
                val (x, y) = sceneryPoint(cx, cy)
                marks += RunningMark.Line(x, y, sceneryPoint(cx + 5 * dx, cy).first, y, .95, 1.5)
                marks += RunningMark.Line(x, y, x, sceneryPoint(cx, cy + 4 * dy).second, .95, 1.5)
            }
        }
        "list" -> {
            val current = (cycle(elapsed, 1.8) * 3).toInt()
            val rows = centredRows(3, 9.0)
            rows.forEachIndexed { i, y -> segments(outputLines[i + 2], y + 2, .26) }
            marks += RunningMark.Rect(ax, rows[current], aw, 7.0, .16, 2.0)
            marks += RunningMark.Rect(ax, rows[current], 3.0, 7.0, .85, 0.0)
        }
        else -> {
            // Generic: desktop's soft sweep, two widths wide and tiled.
            val u = cycle(elapsed, 1.4)
            val span = width * 2
            for (center in listOf(u * span, u * span - span)) {
                marks += RunningMark.Band(center - width, 0.0, span, height, listOf(0.0, .35, .5, .65, 1.0), listOf(0.0, .06, .15, .06, 0.0))
            }
        }
    }
    return marks
}
