package com.suzent.mobile

import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt

internal data class AssemblyPoint(val x: Double, val y: Double)
internal data class AssemblyMark(
    val points: List<AssemblyPoint>,
    val color: Long,
    val alpha: Double = 1.0,
    val stroke: Boolean = false,
    val width: Double = 0.75,
)

private data class AssemblyPalette(
    val top: Long,
    val right: Long,
    val front: Long,
    val edge: Long,
    val eyes: Long,
    val shadowAlpha: Double,
)

internal object AssemblyScene {
    const val duration = 1.55
    private const val reducedDuration = 2.6
    private const val half = 14.65
    private const val slabHalfY = half / 3.0
    private const val slotStep = 76.0

    private val cosY = cos(-0.48)
    private val sinY = sin(-0.48)
    private val cosX = cos(0.32)
    private val sinX = sin(0.32)

    private val lightPalette = AssemblyPalette(
        top = 0xFF3B3D40L,
        right = 0xFF1D1E20L,
        front = 0xFF090A0BL,
        edge = 0xFF46494CL,
        eyes = 0xFFF5F6F5L,
        shadowAlpha = 0.11,
    )

    private val darkPalette = AssemblyPalette(
        top = 0xFFF4F4F5L,
        right = 0xFFA8A8B0L,
        front = 0xFFD4D4D8L,
        edge = 0xFF18181BL,
        eyes = 0xFF09090BL,
        shadowAlpha = 0.34,
    )

    private val cubeVertices = listOf(
        Triple(-1.0, -1.0, -1.0),
        Triple(1.0, -1.0, -1.0),
        Triple(1.0, 1.0, -1.0),
        Triple(-1.0, 1.0, -1.0),
        Triple(-1.0, -1.0, 1.0),
        Triple(1.0, -1.0, 1.0),
        Triple(1.0, 1.0, 1.0),
        Triple(-1.0, 1.0, 1.0),
    )

    private fun clamp(value: Double): Double = value.coerceIn(0.0, 1.0)
    private fun lerp(a: Double, b: Double, t: Double): Double = a + (b - a) * t
    private fun smoothstep(value: Double): Double = clamp(value).let { it * it * (3.0 - 2.0 * it) }
    private fun easeOutCubic(value: Double): Double = 1.0 - (1.0 - clamp(value)).pow(3.0)
    private fun easeInQuart(value: Double): Double = clamp(value).let { it * it * it * it }
    private fun easeOutBack(value: Double, s: Double = 2.4): Double {
        val p = clamp(value)
        return 1.0 + (s + 1.0) * (p - 1.0).pow(3.0) + s * (p - 1.0).pow(2.0)
    }

    private fun springWave(t: Double, freq: Double, damp: Double): Double =
        if (t <= 0.0) 0.0 else exp(-damp * t) * sin(freq * t)

    private fun stepAdvance(value: Double): Double {
        val p = clamp(value)
        if (p < 0.15) return -0.052 * sin((p / 0.15) * PI)
        val k = (p - 0.15) / 0.85
        if (k < 0.68) return lerp(-0.015, 1.042, easeOutCubic(k / 0.68))
        val u = (k - 0.68) / 0.32
        return 1.0 + 0.042 * cos(u * PI * 1.5) * (1.0 - u)
    }

    private fun stepLean(value: Double): Double {
        val p = clamp(value)
        if (p <= 0.0 || p >= 1.0) return 0.0
        if (p < 0.15) return 0.055 * sin((p / 0.15) * PI)
        if (p < 0.72) return -0.072 * sin(((p - 0.15) / 0.57) * PI)
        return 0.025 * springWave((p - 0.72) * 3.8, 19.0, 6.0)
    }

    private fun rotateIso(x: Double, y: Double, z: Double): Triple<Double, Double, Double> {
        val a = x * cosY + z * sinY
        val b = -x * sinY + z * cosY
        return Triple(a, y * cosX - b * sinX, y * sinX + b * cosX)
    }

    private fun rotateZ(x: Double, y: Double, z: Double, rz: Double): Triple<Double, Double, Double> {
        if (rz == 0.0) return Triple(x, y, z)
        val c = cos(rz)
        val s = sin(rz)
        return Triple(x * c - y * s, x * s + y * c, z)
    }

    fun frame(seconds: Double, reduced: Boolean = false, dark: Boolean = false): List<AssemblyMark> {
        val safeSeconds = seconds.coerceAtLeast(0.0)
        val palette = if (dark) darkPalette else lightPalette
        val marks = mutableListOf<AssemblyMark>()

        fun project(x: Double, y: Double, z: Double, center: Double): AssemblyPoint {
            val q = rotateIso(x, y, z)
            return AssemblyPoint(center + q.first, 56.0 - q.second)
        }

        fun shadow(center: Double, rx: Double, alpha: Double) {
            val clampedAlpha = clamp(alpha)
            if (clampedAlpha <= 0.0) return
            val pts = (0..23).map { i ->
                val angle = i * PI / 12.0
                AssemblyPoint(center + rx * cos(angle), 81.0 + 2.1 * sin(angle))
            }
            marks += AssemblyMark(pts, 0xFF000000L, clampedAlpha)
        }

        fun box(
            center: Double,
            hx: Double,
            hy: Double,
            hz: Double,
            ox: Double = 0.0,
            oy: Double = 0.0,
            oz: Double = 0.0,
            sx: Double = 1.0,
            sy: Double = 1.0,
            sz: Double = 1.0,
            rz: Double = 0.0,
            alpha: Double = 1.0,
            eyes: Double = 0.0,
        ) {
            val clampedAlpha = clamp(alpha)
            if (clampedAlpha <= 0.0) return
            val vertices = cubeVertices.map { (vx, vy, vz) ->
                val r = rotateZ(vx * hx * sx, vy * hy * sy, vz * hz * sz, rz)
                project(r.first + ox, r.second + oy, r.third + oz, center)
            }
            val faces = listOf(
                listOf(3, 2, 6, 7) to palette.top,
                listOf(1, 5, 6, 2) to palette.right,
                listOf(4, 7, 6, 5) to palette.front,
            )
            faces.forEach { (indices, color) ->
                val points = indices.map { vertices[it] }
                marks += AssemblyMark(points, color, clampedAlpha)
                marks += AssemblyMark(points, palette.edge, clampedAlpha, stroke = true, width = 0.75)
            }
            if (eyes > 0.005) {
                for (ex in listOf(-0.42, 0.42)) {
                    val positions = listOf(
                        ex - 0.16 to 0.22 - eyes / 2.0,
                        ex + 0.16 to 0.22 - eyes / 2.0,
                        ex + 0.16 to 0.22 + eyes / 2.0,
                        ex - 0.16 to 0.22 + eyes / 2.0,
                    )
                    marks += AssemblyMark(
                        positions.map { (px, py) ->
                            val r = rotateZ(px * hx * sx, py * hy * sy, 1.015 * hz * sz, rz)
                            project(r.first + ox, r.second + oy, r.third + oz, center)
                        },
                        palette.eyes,
                        clampedAlpha,
                    )
                }
            }
        }

        if (reduced) {
            val advance = smoothstep(((safeSeconds % reducedDuration) - 1.8) / 0.8) * slotStep
            for (slot in -3..2) {
                val center = 160.0 + slot * slotStep + advance
                if (center < -35.0 || center > 355.0) continue
                shadow(center, 17.0, palette.shadowAlpha)
                box(center, half, half, half, eyes = 0.22)
            }
            return marks
        }

        val p = (safeSeconds % duration) / duration
        val advP = if (p > 0.58) (p - 0.58) / 0.42 else 0.0
        val advance = stepAdvance(advP) * slotStep
        val lean = stepLean(advP)

        for (slot in -3..2) {
            val center = 160.0 + slot * slotStep + advance
            if (center < -35.0 || center > 355.0) continue

            if (slot < 0) {
                shadow(center, 16.0, palette.shadowAlpha * 0.85)
                box(center, half, slabHalfY, half, oy = -half + slabHalfY, rz = lean)
                continue
            }

            if (slot > 0) {
                shadow(center, 17.0, palette.shadowAlpha)
                box(center, half, half, half, rz = lean, eyes = 0.22)
                continue
            }

            if (p < 0.34) {
                val s1 = clamp(p / 0.19)
                val s2 = clamp((p - 0.16) / 0.18)
                val hit1 = if (p > 0.19) springWave((p - 0.19) * 5.0, 22.0, 9.0) else 0.0
                shadow(center, lerp(16.0, 17.5, p / 0.34), palette.shadowAlpha)

                val bSy = 1.0 - max(0.0, hit1) * 0.14
                val bSx = 1.0 / sqrt(bSy)
                box(center, half, slabHalfY, half, oy = -half + slabHalfY * bSy, sx = bSx, sy = bSy, sz = bSx)

                if (p > 0.01) {
                    val drop1 = (1.0 - s1.pow(2.6)) * 26.0
                    val mSy = if (p > 0.19) 1.0 - max(0.0, hit1) * 0.16 else 1.0
                    val mSx = 1.0 / sqrt(mSy)
                    box(
                        center,
                        half,
                        slabHalfY,
                        half,
                        oy = drop1 - (1.0 - mSy) * 2.0,
                        sx = mSx,
                        sy = mSy,
                        sz = mSx,
                        alpha = clamp(s1 / 0.22),
                    )
                }

                if (p > 0.16) {
                    val drop2 = (1.0 - easeInQuart(s2)) * 28.0
                    box(
                        center,
                        half,
                        slabHalfY,
                        half,
                        oy = half - slabHalfY + drop2,
                        alpha = clamp(s2 / 0.2),
                    )
                }
            } else {
                val ip = clamp((p - 0.34) / 0.24)
                val sq = exp(-6.5 * ip) * cos(ip * PI * 2.5)
                val sy = 1.0 - 0.2 * sq
                val sx = 1.0 + 0.105 * sq
                val oy = -(1.0 - sy) * half

                var eyes = 0.22 * easeOutBack(clamp((p - 0.355) / 0.075), 2.4)
                if (p > 0.48 && p < 0.545) {
                    eyes *= 1.0 - 0.88 * sin(((p - 0.48) / 0.065) * PI)
                }

                shadow(center, 17.5 * sx, palette.shadowAlpha * 1.15)
                box(center, half, half, half, oy = oy, sx = sx, sy = sy, sz = sx, rz = lean, eyes = eyes)
            }
        }

        return marks
    }
}
