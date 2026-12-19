package com.suzent.mobile

import kotlin.math.*

internal data class GreetingPoint(val x: Double, val y: Double)

internal data class GreetingMark(
    val points: List<GreetingPoint>,
    val color: Long,
    val alpha: Double = 1.0,
    val stroke: Boolean = false,
    val width: Double = 0.65,
    /** When set, the fill runs from [color] at the shape's top-left to this at its bottom-right. */
    val gradientTo: Long? = null,
    /** An open polyline; strokes only. */
    val open: Boolean = false,
)

/**
 * The empty-chat "greeting" cube, ported from the desktop's `GreetingCube` and
 * `greetingOrbitSim`. A floating shaded cube whose front face carries the Suzent eyes,
 * with three tumbling orbit rings that fade in while engaged, on a 160x160 canvas.
 *
 * The cube is a pure function of time; the rings keep [GreetingOrbitState], stepped per frame.
 */
internal object GreetingCubeScene {
    private const val CX = 80.0
    /** Desktop draws an 82px cube; this canvas draws it at 68 units, so desktop lengths scale by this. */
    private const val UNIT = 68.0 / 82.0
    private const val CUBE_HALF = 34.0
    private const val CUBE_CY = 66.0
    private const val SHADOW_CY = 120.0

    private const val EYE = 0xFFFFFFFFL
    private const val EDGE = 0xFFFFFFFFL

    fun frame(seconds: Double, engaged: Boolean, reduced: Boolean, inkColor: Long, dark: Boolean,
              orbits: GreetingOrbitState? = null): List<GreetingMark> {
        val t = if (reduced) 0.0 else max(0.0, seconds)
        val marks = mutableListOf<GreetingMark>()

        val float = if (reduced) 0.0 else easeInOut(0.5 - 0.5 * cos(2 * PI * t / 5.4))
        val lift = if (engaged) -6.0 else 0.0
        val cy = CUBE_CY + (2.0 - 7.0 * float + lift) * UNIT
        val half = CUBE_HALF * if (engaged) 1.08 else 1.0

        val (idleX, idleY, idleZ) = if (reduced) Triple(0.0, 0.0, 0.0) else idleTurn(t)
        // Desktop CSS rotateX(-22deg) rotateY(30deg) with y pointing down; here y points up, so X and Z flip sign.
        val rotX = Math.toRadians((if (engaged) 27.0 else 22.0) - idleX)
        val rotY = Math.toRadians(30.0 + idleY)
        val rotZ = Math.toRadians(-idleZ)

        addShadow(marks, t, reduced, inkColor, engaged)
        orbits?.let { addOrbits(marks, it, cy, inkColor, dark, front = false) }
        addCube(marks, rotX, rotY, rotZ, cy, half, dark, blink(t, reduced), gaze(t, reduced, engaged))
        orbits?.let { addOrbits(marks, it, cy, inkColor, dark, front = true) }
        return marks
    }

    private fun easeInOut(x: Double) = x * x * (3 - 2 * x)

    /** Desktop `suzentGreetingIdleTurn`: keyframes at 0, 32% and 66% of an 8s loop, in degrees. */
    private fun idleTurn(t: Double): Triple<Double, Double, Double> {
        val keys = listOf(0.0 to Triple(0.0, 0.0, -1.0), 0.32 to Triple(-4.0, 14.0, 1.0),
            0.66 to Triple(4.0, 6.0, 0.0), 1.0 to Triple(0.0, 0.0, -1.0))
        val p = (t / 8.0) % 1.0
        val i = keys.indexOfLast { it.first <= p }.coerceAtMost(keys.size - 2)
        val (p0, a) = keys[i]; val (p1, b) = keys[i + 1]
        val k = easeInOut((p - p0) / (p1 - p0))
        return Triple(a.first + (b.first - a.first) * k, a.second + (b.second - a.second) * k, a.third + (b.third - a.third) * k)
    }

    /** Desktop `suzentGreetingNaturalBlink`: two quick blinks per 6.4s, eyes squeezed to 8%. */
    private fun blink(t: Double, reduced: Boolean): Double {
        if (reduced) return 1.0
        val p = (t / 6.4) % 1.0
        for (centre in listOf(0.46, 0.94)) {
            val d = abs(p - centre)
            if (d < 0.02) return 1.0 - 0.92 * easeInOut(1.0 - d / 0.02)
        }
        return 1.0
    }

    /** Eye offset in logo units (the logo is 24 wide): the idle glance, or a look down while engaged. */
    private fun gaze(t: Double, reduced: Boolean, engaged: Boolean): Pair<Double, Double> {
        if (engaged) return 0.0 to 1.35
        if (reduced) return 0.0 to 0.0
        val keys = listOf(0.0 to (0.0 to 0.0), 0.30 to (0.0 to 0.0), 0.36 to (0.75 to -0.25), 0.58 to (0.75 to -0.25),
            0.64 to (-0.55 to 0.2), 0.86 to (-0.55 to 0.2), 1.0 to (0.0 to 0.0))
        val p = (t / 9.0) % 1.0
        val i = keys.indexOfLast { it.first <= p }.coerceAtMost(keys.size - 2)
        val (p0, a) = keys[i]; val (p1, b) = keys[i + 1]
        val k = easeInOut((p - p0) / (p1 - p0))
        return (a.first + (b.first - a.first) * k) to (a.second + (b.second - a.second) * k)
    }

    private fun rotate(x: Double, y: Double, z: Double, rx: Double, ry: Double, rz: Double): Triple<Double, Double, Double> {
        val cy = cos(ry); val sy = sin(ry)
        val x1 = x * cy + z * sy
        val z1 = -x * sy + z * cy
        val cx = cos(rx); val sx = sin(rx)
        val y2 = y * cx - z1 * sx
        val z2 = y * sx + z1 * cx
        val cz = cos(rz); val sz = sin(rz)
        return Triple(x1 * cz - y2 * sz, x1 * sz + y2 * cz, z2)
    }

    private fun project(x: Double, y: Double, cy: Double) = GreetingPoint(CX + x, cy - y)

    private fun roundRect(cx: Double, cy: Double, w: Double, h: Double, r: Double): List<Pair<Double, Double>> {
        val left = cx - w / 2; val top = cy - h / 2; val right = cx + w / 2; val bottom = cy + h / 2
        val rad = minOf(r, w / 2, h / 2)
        val pts = mutableListOf<Pair<Double, Double>>()
        fun corner(cx0: Double, cy0: Double, a0: Double, a1: Double) {
            for (i in 0 until 4) {
                val a = a0 + (a1 - a0) * i / 4
                pts += (cx0 + rad * cos(a)) to (cy0 + rad * sin(a))
            }
        }
        pts += left + rad to top
        pts += right - rad to top
        corner(right - rad, top + rad, -PI / 2, 0.0)
        pts += right to bottom - rad
        corner(right - rad, bottom - rad, 0.0, PI / 2)
        pts += left + rad to bottom
        corner(left + rad, bottom - rad, PI / 2, PI)
        pts += left to top + rad
        corner(left + rad, top + rad, PI, 3 * PI / 2)
        return pts
    }

    private fun ellipse(cx: Double, cy: Double, rx: Double, ry: Double, steps: Int = 24): List<GreetingPoint> =
        (0 until steps).map { i -> val a = 2 * PI * i / steps; GreetingPoint(cx + rx * cos(a), cy + ry * sin(a)) }

    private fun addCube(marks: MutableList<GreetingMark>, rotX: Double, rotY: Double, rotZ: Double, cy: Double, h: Double,
                        dark: Boolean, eyeScale: Double, gaze: Pair<Double, Double>) {
        val verts = listOf(
            Triple(-h, -h, -h), Triple(h, -h, -h), Triple(h, h, -h), Triple(-h, h, -h),
            Triple(-h, -h, h), Triple(h, -h, h), Triple(h, h, h), Triple(-h, h, h),
        ).map { (x, y, z) -> rotate(x, y, z, rotX, rotY, rotZ) }

        fun face(indices: List<Int>, from: Long, to: Long, nx: Double, ny: Double, nz: Double, edge: Double = 0.3) {
            val (_, _, zn) = rotate(nx, ny, nz, rotX, rotY, rotZ)
            if (zn <= 0) return
            val pts = indices.map { verts[it] }.map { project(it.first, it.second, cy) }
            marks += GreetingMark(pts, from, gradientTo = to)
            marks += GreetingMark(pts, EDGE, alpha = edge, stroke = true, width = 0.8)
        }
        // Desktop face shading: the front catches a soft highlight, the top is the lit face, the sides fall off downward.
        face(listOf(4, 5, 6, 7), 0xFF1A1A1AL, 0xFF000000L, 0.0, 0.0, 1.0)
        face(listOf(1, 0, 3, 2), 0xFF050505L, 0xFF050505L, 0.0, 0.0, -1.0)
        face(listOf(1, 5, 6, 2), if (dark) 0xFF1E1E1EL else 0xFF242424L, if (dark) 0xFF070707L else 0xFF090909L, 1.0, 0.0, 0.0)
        face(listOf(0, 4, 7, 3), if (dark) 0xFF1A1A1AL else 0xFF222222L, if (dark) 0xFF060606L else 0xFF070707L, -1.0, 0.0, 0.0)
        face(listOf(3, 2, 6, 7), if (dark) 0xFF383838L else 0xFF484848L, if (dark) 0xFF141414L else 0xFF1A1A1AL, 0.0, 1.0, 0.0,
            edge = if (dark) 0.4 else 0.44)
        face(listOf(0, 1, 5, 4), 0xFF030303L, 0xFF030303L, 0.0, -1.0, 0.0)

        // The logo's 24-unit face: eyes are 5x5 with 1.5 radius, at x 5 and 14, y 8.
        val logo = h / 12.0
        fun eye(left: Double) {
            val ex = (left + 2.5 - 12.0 + gaze.first) * logo
            val ey = (12.0 - 10.5 - gaze.second) * logo
            val pts = roundRect(ex, ey, 5 * logo, 5 * logo * eyeScale, 1.5 * logo)
            marks += GreetingMark(pts.map { (u, v) ->
                val (x, y, _) = rotate(u, v, h, rotX, rotY, rotZ)
                project(x, y, cy)
            }, EYE)
        }
        eye(5.0)
        eye(14.0)
    }

    private fun addOrbits(marks: MutableList<GreetingMark>, state: GreetingOrbitState, cy: Double, ink: Long, dark: Boolean, front: Boolean) {
        if (state.visible < 0.002) return
        val layerAlpha = state.visible * if (front) 0.88 else 0.48
        val casing = if (dark) 0xFF000000L else 0xFFFFFFFFL
        val casingAlpha = if (dark) 0.7 else 0.85
        fun screen(p: GreetingOrbitState.Point) = GreetingPoint(CX + p.x * state.scale * UNIT, cy + p.y * state.scale * UNIT)
        state.frame().forEach { ring ->
            val arcs = if (front) ring.front else ring.back
            arcs.forEach { arc ->
                val pts = arc.map(::screen)
                if (front) marks += GreetingMark(pts, casing, alpha = layerAlpha * casingAlpha * 0.9, stroke = true, width = 2.3 * UNIT, open = true)
                marks += GreetingMark(pts, ink, alpha = layerAlpha, stroke = true, width = 1.0 * UNIT, open = true)
            }
            ring.comet.forEachIndexed { j, segment ->
                if (segment.front != front) return@forEachIndexed
                val opacity = (1 - j.toDouble() / GreetingOrbitState.COMET_SEGMENTS).pow(1.6) * ring.cometGain * layerAlpha
                val width = 2.15 - (j.toDouble() / (GreetingOrbitState.COMET_SEGMENTS - 1)) * 1.15
                val pts = segment.points.map(::screen)
                if (front) marks += GreetingMark(pts, casing, alpha = opacity * (if (dark) 0.75 else 0.92), stroke = true,
                    width = (width + 1.3) * UNIT, open = true)
                marks += GreetingMark(pts, ink, alpha = opacity, stroke = true, width = width * UNIT, open = true)
            }
        }
    }

    private fun addShadow(marks: MutableList<GreetingMark>, t: Double, reduced: Boolean, color: Long, engaged: Boolean) {
        val wave = if (reduced) 0.0 else easeInOut(0.5 - 0.5 * cos(2 * PI * t / 5.4))
        val a = if (engaged) 0.08 else 0.14 - 0.06 * wave
        val rx = 31.0 * UNIT * (if (engaged) 52.0 / 62.0 else 1.0 - 0.22 * wave)
        marks += GreetingMark(ellipse(CX, SHADOW_CY, rx, 3.5), color, alpha = a * 0.6)
        marks += GreetingMark(ellipse(CX, SHADOW_CY, rx * 0.8, 2.8), color, alpha = a * 0.8)
    }
}

/**
 * Desktop `greetingOrbitSim`: three rings, each a real 3D circle tumbling about its own axis,
 * split by depth into the half behind the cube and the half in front. Engaging flicks every
 * rotation forward and it coasts back to cruise; nothing ever turns backward.
 */
internal class GreetingOrbitState {
    data class Point(val x: Double, val y: Double, val z: Double)
    data class Segment(val points: List<Point>, val front: Boolean)
    data class RingFrame(val back: List<List<Point>>, val front: List<List<Point>>, val comet: List<Segment>, val cometGain: Double)

    private class Ring(val radius: Double, val node: Double, val incline: Double, val axis: Triple<Double, Double, Double>,
                       val comet: Double, val spin: Double, val spinKick: Double)
    private class Spinner(var angle: Double, var speed: Double, var boost: Double = 0.0)

    var visible = 0.0; private set
    private var visibleVelocity = 0.0
    var scale = REST_SCALE; private set
    private var scaleVelocity = 0.0
    private var engaged = false
    private val comets = RINGS.mapIndexed { i, ring -> Spinner(i * 2.1, ring.comet) }
    private val spins = RINGS.map { Spinner(0.0, it.spin) }

    fun step(engaged: Boolean, dt: Double) {
        if (engaged && !this.engaged) RINGS.forEachIndexed { i, ring ->
            comets[i].boost += sign(ring.comet) * COMET_KICK
            spins[i].boost += sign(ring.spin) * ring.spinKick
        }
        this.engaged = engaged
        spring(visible, visibleVelocity, if (engaged) 1.0 else 0.0, 90.0, 19.0, dt).let { (v, vel) ->
            visible = v.coerceIn(0.0, 1.0); visibleVelocity = vel
        }
        spring(scale, scaleVelocity, if (engaged) 1.0 else REST_SCALE, 100.0, 20.0, dt).let { (v, vel) -> scale = v; scaleVelocity = vel }
        val boostFade = exp(-dt / BOOST_DECAY)
        val speedEase = 1 - exp(-dt / SPEED_LAG)
        RINGS.forEachIndexed { i, ring ->
            turn(comets[i], ring.comet, boostFade, speedEase, dt)
            turn(spins[i], ring.spin, boostFade, speedEase, dt)
        }
    }

    /** Reduced motion jumps straight to the settled pose. */
    fun settle(engaged: Boolean) {
        this.engaged = engaged
        visible = if (engaged) 1.0 else 0.0
        visibleVelocity = 0.0
        scale = 1.0
        scaleVelocity = 0.0
    }

    private fun turn(s: Spinner, cruise: Double, boostFade: Double, speedEase: Double, dt: Double) {
        s.boost *= boostFade
        s.speed += (cruise + s.boost - s.speed) * speedEase
        s.angle += s.speed * dt
    }

    private fun spring(value: Double, velocity: Double, target: Double, stiffness: Double, damping: Double, dt: Double): Pair<Double, Double> {
        val next = velocity + (-stiffness * (value - target) - damping * velocity) * dt
        return (value + next * dt) to next
    }

    private fun projector(ring: Ring, spinAngle: Double): (Double) -> Point {
        val node = Math.toRadians(ring.node); val incline = Math.toRadians(ring.incline)
        val cosN = cos(node); val sinN = sin(node); val cosI = cos(incline); val sinI = sin(incline)
        val length = sqrt(ring.axis.first.pow(2) + ring.axis.second.pow(2) + ring.axis.third.pow(2))
        val kx = ring.axis.first / length; val ky = ring.axis.second / length; val kz = ring.axis.third / length
        val cosS = cos(spinAngle); val sinS = sin(spinAngle)
        return { angle ->
            val lx = ring.radius * cos(angle)
            val ly = ring.radius * sin(angle) * cosI
            val vz = ring.radius * sin(angle) * sinI
            val vx = lx * cosN - ly * sinN
            val vy = lx * sinN + ly * cosN
            val dot = kx * vx + ky * vy + kz * vz
            val x = vx * cosS + (ky * vz - kz * vy) * sinS + kx * dot * (1 - cosS)
            val y = vy * cosS + (kz * vx - kx * vz) * sinS + ky * dot * (1 - cosS)
            val z = vz * cosS + (kx * vy - ky * vx) * sinS + kz * dot * (1 - cosS)
            val f = PERSPECTIVE / (PERSPECTIVE - z)
            Point(x * f, y * f, z)
        }
    }

    fun frame(): List<RingFrame> = RINGS.mapIndexed { i, ring ->
        val project = projector(ring, spins[i].angle)
        val back = mutableListOf<MutableList<Point>>()
        val front = mutableListOf<MutableList<Point>>()
        var previous = project(0.0)
        var current: MutableList<Point>? = null
        var currentFront: Boolean? = null
        fun extend(isFront: Boolean, from: Point, to: Point) {
            val arc = current
            if (arc == null || currentFront != isFront) {
                current = mutableListOf(from, to).also { (if (isFront) front else back) += it }
                currentFront = isFront
            } else arc += to
        }
        for (s in 1..RING_SAMPLES) {
            val point = project(s.toDouble() / RING_SAMPLES * 2 * PI)
            val prevFront = previous.z >= 0; val currFront = point.z >= 0
            if (prevFront != currFront) {
                // Split at the exact z = 0 crossing so the two halves meet without a gap.
                val k = previous.z / (previous.z - point.z)
                val cross = Point(previous.x + (point.x - previous.x) * k, previous.y + (point.y - previous.y) * k, 0.0)
                extend(prevFront, previous, cross)
                extend(currFront, cross, point)
            } else extend(currFront, previous, point)
            previous = point
        }
        // The tail stretches with speed, which reads as motion blur during the kick.
        val light = comets[i]
        val speed = abs(light.speed)
        val tail = min(2.6, 0.35 + 0.1 * speed)
        val comet = (0 until COMET_SEGMENTS).map { j ->
            val start = light.angle - tail * j / COMET_SEGMENTS
            val end = light.angle - tail * (j + 1) / COMET_SEGMENTS
            val mid = project((start + end) / 2)
            Segment(listOf(project(start), mid, project(end)), mid.z >= 0)
        }
        RingFrame(back, front, comet, min(1.0, 0.55 + 0.04 * speed))
    }

    companion object {
        const val COMET_SEGMENTS = 10
        const val REST_SCALE = 0.8
        private const val PERSPECTIVE = 410.0
        private const val RING_SAMPLES = 96
        private const val COMET_KICK = 17.0
        private const val BOOST_DECAY = 0.75
        private const val SPEED_LAG = 0.14
        private val RINGS = listOf(
            Ring(86.0, -12.0, 78.0, Triple(0.25, 1.0, 0.15), 0.9, 0.22, 3.4),
            Ring(78.0, 54.0, 101.0, Triple(1.0, -0.2, 0.35), 0.7, -0.17, 2.4),
            Ring(76.0, -58.0, 80.0, Triple(-0.45, 0.35, 1.0), 1.05, 0.26, 4.2),
        )
    }
}
