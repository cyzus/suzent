package com.suzent.mobile

import java.security.MessageDigest
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.pow
import kotlin.math.sin
import org.json.JSONObject

/** What a phone shows of the user's identity, read from the signed roster it keeps. */
data class IdentityRoster(val userKey: String, val name: String, val version: Long, val devices: List<Device>) {
    enum class Preset { FULL, CHAT, READ }

    sealed interface Origin {
        data object First : Origin
        data object RecoveryPhrase : Origin
        data class AddedBy(val name: String) : Origin
        data object AddedByRemoved : Origin
    }

    /** [platform] is "ios" or "android" for phones and null for computers. */
    data class Device(val key: String, val name: String, val preset: Preset, val platform: String?, val addedAt: Double, val origin: Origin) {
        val isPhone get() = platform != null
    }

    fun device(key: String): Device? = canonical(key).let { wanted -> devices.firstOrNull { canonical(it.key) == wanted } }

    companion object {
        /** Keys compare by their last 32 bytes, whatever prefix and case they were written with. */
        fun canonical(key: String) = key.lowercase().takeLast(64)

        /** Null when the roster is not one this app can read. */
        fun parse(roster: JSONObject?): IdentityRoster? {
            val body = roster?.optJSONObject("body") ?: return null
            val userKey = body.optString("user_key").ifEmpty { return null }
            val name = body.optJSONObject("profile")?.optString("name")?.ifEmpty { null } ?: return null
            val version = body.optLong("version").takeIf { it > 0 } ?: return null
            val list = body.optJSONArray("devices") ?: return null
            data class Raw(val key: String, val name: String, val preset: Preset, val platform: String?, val addedAt: Double, val signer: String?)
            val raws = (0 until list.length()).mapNotNull { index ->
                val device = list.optJSONObject(index) ?: return@mapNotNull null
                val key = device.optString("device_key").ifEmpty { return@mapNotNull null }
                val chain = device.optJSONArray("chain")
                val signer = chain?.optJSONObject(chain.length() - 1)?.optString("signer_pubkey_hex")?.let(::canonical)
                Raw(key, device.optString("name").ifEmpty { key.takeLast(8) },
                    runCatching { Preset.valueOf(device.optString("preset", "full").uppercase()) }.getOrDefault(Preset.FULL),
                    device.optString("platform").takeUnless { device.isNull("platform") || it.isEmpty() }, device.optDouble("added_at", 0.0),
                    signer.takeIf { it != canonical(userKey) })
            }
            // As the computers word it: the earliest device the recovery phrase vouched for is the first one.
            val first = raws.filter { it.signer == null }.minByOrNull { it.addedAt }?.key
            val devices = raws.map { raw ->
                val origin = when {
                    raw.key == first -> Origin.First
                    raw.signer == null -> Origin.RecoveryPhrase
                    else -> raws.firstOrNull { canonical(it.key) == raw.signer }?.let { Origin.AddedBy(it.name) } ?: Origin.AddedByRemoved
                }
                Device(raw.key, raw.name, raw.preset, raw.platform, raw.addedAt, origin)
            }.sortedBy { it.addedAt }
            return IdentityRoster(userKey, name, version, devices)
        }
    }
}

/** Whether one of the user's devices can be reached right now. */
enum class DevicePresence { ONLINE, OFFLINE }

/** The offline demo's stand-in identity: [desktopKey] is the computer the demo plays the part of. */
data class DemoIdentity(val roster: IdentityRoster, val phoneKey: String?, val desktopKey: String?, val status: Map<String, DevicePresence>)

/** What the star chart reports when the user taps it: a device's key, or null when the selection is cleared. */
data class StarChartSelection(val deviceKey: String?) {
    companion object {
        /** Null for a message that is not a selection. */
        fun parse(message: String): StarChartSelection? {
            val json = runCatching { JSONObject(message) }.getOrNull() ?: return null
            if (json.optString("type") != "select") return null
            return StarChartSelection(json.optString("device_key").takeUnless { json.isNull("device_key") || it.isEmpty() })
        }
    }
}

/**
 * The default identity avatar drawn from a user key: a small engraved star chart, as the desktop draws it
 * (`frontend/src/components/identity/celestialAvatar.ts`, "celestial" style version 1). The drawing is a list of
 * shapes in a 128-point square so the app renders it with its own canvas.
 */
object CelestialAvatar {
    const val INK = 0xFF111111
    const val CARD = 0xFFFFFDF8
    private val ACCENTS = longArrayOf(0xFFFFE666, 0xFF0066FF, 0xFFA8E6A3, 0xFFFF6B6B, 0xFFC9B8FF)

    data class Point(val x: Double, val y: Double)

    sealed interface Shape {
        data class Circle(val cx: Double, val cy: Double, val r: Double) : Shape
        data class Ellipse(val cx: Double, val cy: Double, val rx: Double, val ry: Double) : Shape
        /** Half of an ellipse between its left and right ends, the upper half when [upper]. */
        data class HalfEllipse(val cx: Double, val cy: Double, val rx: Double, val ry: Double, val upper: Boolean) : Shape
        data class Line(val from: Point, val to: Point) : Shape
        data class Polyline(val points: List<Point>) : Shape
        data class Polygon(val points: List<Point>) : Shape
        data class RoundedRect(val x: Double, val y: Double, val width: Double, val height: Double, val radius: Double) : Shape
    }

    data class Style(val fill: Long? = null, val stroke: Long? = null, val width: Double = 0.0,
                     val dash: List<Double> = emptyList(), val roundCap: Boolean = false)

    sealed interface Op {
        data class Draw(val shape: Shape, val style: Style) : Op
        /** Parallel lines [gap] apart at [angle] degrees, filling a circle, as an SVG hatch pattern draws them. */
        data class Hatch(val cx: Double, val cy: Double, val r: Double, val angle: Double, val gap: Double, val width: Double) : Op
        data class Clip(val cx: Double, val cy: Double, val r: Double, val ops: List<Op>) : Op
        data class Rotate(val degrees: Double, val cx: Double, val cy: Double, val ops: List<Op>) : Op
    }

    /** sha256("sky" + key bytes): the digest the drawing reads from. */
    fun digest(userKeyHex: String): IntArray {
        val key = userKeyHex.chunked(2).mapNotNull { it.toIntOrNull(16)?.toByte() }.toByteArray()
        return MessageDigest.getInstance("SHA-256").digest("sky".toByteArray() + key).map { it.toInt() and 0xff }.toIntArray()
    }

    fun ops(userKeyHex: String): List<Op> = ops(digest(userKeyHex))

    fun ops(d: IntArray, kind: Int? = null): List<Op> {
        val accent = ACCENTS[d[0] % ACCENTS.size]
        val body = when (kind ?: (d[31] % 8)) {
            0 -> planet(d, accent)
            1 -> moon(d, accent)
            2 -> sun(d, accent)
            3 -> galaxy(d, accent)
            4 -> comet(d, accent)
            5 -> constellation(d, accent)
            6 -> eclipse(d, accent)
            else -> binary(d, accent)
        }
        return listOf(Op.Draw(Shape.Circle(64.0, 64.0, 61.0), Style(fill = CARD, stroke = INK, width = 2.5)), Op.Clip(64.0, 64.0, 60.0, body))
    }

    private fun dot(x: Double, y: Double, r: Double, style: Style) = Op.Draw(Shape.Circle(x, y, r), style)
    private fun filled(color: Long) = Style(fill = color)
    private fun stroked(width: Double, dash: List<Double> = emptyList(), round: Boolean = false) =
        Style(stroke = INK, width = width, dash = dash, roundCap = round)

    private fun spark(x: Double, y: Double, s: Double = 6.0): Op {
        val a = s * 0.22
        return Op.Draw(Shape.Polygon(listOf(Point(x, y - s), Point(x + a, y - a), Point(x + s, y), Point(x + a, y + a),
            Point(x, y + s), Point(x - a, y + a), Point(x - s, y), Point(x - a, y - a))), filled(INK))
    }

    private fun stars(d: IntArray, avoid: List<Triple<Double, Double, Double>>, n: Int = 6, off: Int = 7): List<Op> =
        (0 until n).mapNotNull { i ->
            val sx = (12 + (d[off + i] * 7) % 104).toDouble()
            val sy = (12 + (d[off + n + i] * 11) % 104).toDouble()
            if (avoid.any { (ax, ay, ar) -> (sx - ax).pow(2) + (sy - ay).pow(2) < ar.pow(2) }) null
            else dot(sx, sy, 0.9 + (d[off + i] % 3) * 0.45, filled(INK))
        }

    private fun shaded(cx: Double, cy: Double, r: Double, accent: Long, angle: Double): List<Op> = listOf(
        dot(cx, cy, r, filled(accent)),
        Op.Clip(cx, cy, r, listOf(Op.Hatch(cx + r * 0.6, cy + r * 0.5, r * 1.05, angle, 3.2, 1.2))),
        dot(cx, cy, r, stroked(2.2)),
    )

    private fun planet(d: IntArray, accent: Long): List<Op> {
        val (px, py) = 64.0 to 64.0
        val pr = (17 + d[1] % 6).toDouble()
        val tilt = (-35 + d[2] % 70).toDouble()
        val rx = pr + 20
        val ry = rx * 0.3
        val ops = stars(d, listOf(Triple(px, py, rx + 4))).toMutableList()
        ops += Op.Rotate(tilt, px, py, listOf(Op.Draw(Shape.HalfEllipse(px, py, rx, ry, upper = true), stroked(3.0))))
        ops += shaded(px, py, pr, accent, listOf(0.0, 45.0, 90.0, 135.0)[d[3] % 4])
        ops += Op.Rotate(tilt, px, py, listOf(Op.Draw(Shape.HalfEllipse(px, py, rx, ry, upper = false), stroked(3.0))))
        if (d[4] % 2 == 1) ops += dot((98 - d[5] % 10).toDouble(), (30 + d[6] % 10).toDouble(), 4.0, Style(fill = CARD, stroke = INK, width = 1.6))
        ops += spark((26 + d[7] % 10).toDouble(), (30 + d[8] % 8).toDouble())
        return ops
    }

    private fun moon(d: IntArray, accent: Long): List<Op> {
        val (cx, cy, r) = Triple(64.0, 64.0, 30.0)
        val phase = (10 + d[1] % 26).toDouble()
        val side = if (d[2] % 2 == 1) 1.0 else -1.0
        val craters = (0 until 3).map { i ->
            dot(cx + (d[3 + i] % 30 - 15), cy + (d[6 + i] % 30 - 15), (2 + d[9 + i] % 4).toDouble(), stroked(1.3))
        }
        val sx = (if (side < 0) 100 - d[20] % 14 else 28 + d[20] % 14).toDouble()
        return stars(d, listOf(Triple(cx, cy, r + 8)), 6, 12) + listOf(
            dot(cx, cy, r, filled(accent)),
            Op.Clip(cx, cy, r, craters + listOf(dot(cx + side * phase, cy, r, filled(CARD)), Op.Hatch(cx + side * phase, cy, r, 45.0, 3.0, 1.1))),
            dot(cx, cy, r, stroked(2.2)),
            spark(sx, (28 + d[21] % 12).toDouble(), 7.0),
        )
    }

    private fun sun(d: IntArray, accent: Long): List<Op> {
        val (cx, cy, r) = Triple(64.0, 64.0, 17.0)
        val n = 8 + 2 * (d[1] % 5)
        val length = (13 + d[2] % 6).toDouble()
        val ops = mutableListOf<Op>(dot(cx, cy, r + length + 12, stroked(1.0, listOf(1.5, 3.0))))
        for (i in 0 until n) {
            val a = 2 * PI * i / n + (d[3] % 10) / 10.0
            val l = if (i % 2 == 0) length else length * 0.6
            ops += Op.Draw(Shape.Line(Point(cx + (r + 5) * cos(a), cy + (r + 5) * sin(a)), Point(cx + (r + 5 + l) * cos(a), cy + (r + 5 + l) * sin(a))),
                stroked(if (i % 2 == 0) 2.6 else 1.6, round = true))
        }
        ops += shaded(cx, cy, r, accent, listOf(0.0, 90.0)[d[5] % 2])
        // Now and then the sun wears the Suzent logo's eyes.
        if (d[4] % 3 == 0) {
            ops += Op.Draw(Shape.RoundedRect(cx - 8, cy - 5, 5.0, 5.0, 1.5), filled(INK))
            ops += Op.Draw(Shape.RoundedRect(cx + 3, cy - 5, 5.0, 5.0, 1.5), filled(INK))
        }
        return ops
    }

    private fun galaxy(d: IntArray, accent: Long): List<Op> {
        val (cx, cy) = 64.0 to 64.0
        val arms = 2 + d[1] % 2
        val twist = 2.2 + (d[2] % 10) / 10.0
        val rot = d[3] * PI / 180
        val ops = mutableListOf<Op>()
        for (a in 0 until arms) {
            val base = rot + a * 2 * PI / arms
            val points = (0 until 40).map { i ->
                val t = i / 39.0
                val angle = base + t * twist * PI
                val rr = 6 + t * 42
                Point(cx + rr * cos(angle), cy + rr * sin(angle) * 0.62)
            }
            ops += Op.Draw(Shape.Polyline(points), stroked(3.2 - a * 0.3, round = true))
            for (i in 0 until 5) {
                val t = (d[5 + i + a * 5] % 90 + 5) / 100.0
                val angle = base + t * twist * PI + 0.25
                val rr = 6 + t * 42
                ops += dot(cx + rr * cos(angle), cy + rr * sin(angle) * 0.62, 1.3, filled(INK))
            }
        }
        ops += Op.Draw(Shape.Ellipse(cx, cy, 11.0, 8.0), Style(fill = accent, stroke = INK, width = 2.0))
        ops += spark(cx, cy, 5.0)
        return listOf(Op.Rotate((-20 + d[4] % 40).toDouble(), 64.0, 64.0, ops))
    }

    private fun comet(d: IntArray, accent: Long): List<Op> {
        val a = (200 + d[1] % 50) * PI / 180
        val hx = 64 + 16 * cos(a + PI)
        val hy = 64 + 16 * sin(a + PI)
        val strands = listOf(4.5 to 0.0, 2.4 to -9.0, 2.4 to 9.0, 1.4 to -17.0, 1.4 to 17.0)
        val tail = strands.mapIndexed { i, (width, off) ->
            val length = 58 - i * 6.0
            val ox = -sin(a) * off
            val oy = cos(a) * off
            Op.Draw(Shape.Line(Point(hx + ox * 0.25, hy + oy * 0.25), Point(hx + length * cos(a) + ox, hy + length * sin(a) + oy)),
                stroked(width, if (i < 3) emptyList() else listOf(2.0, 3.0), round = true))
        }
        return stars(d, listOf(Triple(64.0, 64.0, 40.0)), 7) + tail + shaded(hx, hy, 17.0, accent, 45.0) + spark(hx - 26 * cos(a), hy - 26 * sin(a), 6.0)
    }

    private fun constellation(d: IntArray, accent: Long): List<Op> {
        val n = 5 + d[1] % 3
        val points = (0 until n).map { i -> Point((30 + (d[2 + i] * 5) % 68).toDouble(), (30 + (d[10 + i] * 7) % 68).toDouble()) }
            .sortedBy { it.x + it.y * 0.3 }
        val bright = d[20] % n
        val ops = stars(d, points.map { Triple(it.x, it.y, 9.0) }, 5, 14).toMutableList()
        ops += Op.Draw(Shape.Polyline(points), stroked(2.2, listOf(4.0, 3.0), round = true))
        points.forEachIndexed { i, p ->
            when {
                i == bright -> { ops += dot(p.x, p.y, 11.0, Style(fill = accent, stroke = INK, width = 2.2)); ops += spark(p.x, p.y, 6.0) }
                i % 2 == 1 -> ops += spark(p.x, p.y, (7 + d[25 + i] % 3).toDouble())
                else -> ops += dot(p.x, p.y, 3.8 + d[25 + i] % 2, filled(INK))
            }
        }
        return ops
    }

    private fun eclipse(d: IntArray, accent: Long): List<Op> {
        val (cx, cy, r) = Triple(64.0, 64.0, 24.0)
        val offset = (7 + d[1] % 6).toDouble()
        val a = d[2] * 1.4 * PI / 180
        val corona = (0 until 3).map { i -> dot(cx, cy, r + 4 + i * 5, stroked(1.4 - i * 0.3, listOf(1.0 + i, 3.0 + i))) }
        return corona + listOf(
            dot(cx, cy, r, Style(fill = accent, stroke = INK, width = 2.0)),
            dot(cx + offset * cos(a), cy + offset * sin(a), r - 1, filled(INK)),
            spark((28 + d[3] % 12).toDouble(), (30 + d[4] % 10).toDouble(), 6.0),
        )
    }

    private fun binary(d: IntArray, accent: Long): List<Op> {
        val tilt = d[1] * 1.4
        val t = tilt * PI / 180
        val second = ACCENTS[(ACCENTS.indexOf(accent) + 1 + d[2] % 3) % ACCENTS.size]
        return stars(d, listOf(Triple(64.0, 64.0, 44.0)), 6) + Op.Rotate(tilt, 64.0, 64.0, listOf(
            Op.Draw(Shape.Ellipse(64.0, 64.0, 42.0, 16.0), stroked(1.4, listOf(3.0, 3.0))),
            Op.Draw(Shape.Ellipse(64.0, 64.0, 22.0, 8.0), stroked(1.0)),
        )) + shaded(64 - 18 * cos(t), 64 - 18 * sin(t), 14.0, accent, 45.0) + shaded(64 + 24 * cos(t), 64 + 24 * sin(t), 9.0, second, 135.0)
    }
}
