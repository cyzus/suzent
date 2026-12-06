import CryptoKit
import Foundation

/// The default identity avatar drawn from a user key: a small engraved star chart, as the desktop
/// draws it (`frontend/src/components/identity/celestialAvatar.ts`, "celestial" style version 1).
/// The drawing is a list of shapes in a 128-point square so each app renders it with its own canvas.
public enum CelestialAvatar {
    public static let ink: UInt32 = 0x111111
    public static let card: UInt32 = 0xFFFDF8
    static let accents: [UInt32] = [0xFFE666, 0x0066FF, 0xA8E6A3, 0xFF6B6B, 0xC9B8FF]

    public struct Point: Equatable, Sendable {
        public let x: Double
        public let y: Double
    }

    public enum Shape: Equatable, Sendable {
        case circle(cx: Double, cy: Double, r: Double)
        case ellipse(cx: Double, cy: Double, rx: Double, ry: Double)
        /// Half of an ellipse between its left and right ends, the upper half when `upper`.
        case halfEllipse(cx: Double, cy: Double, rx: Double, ry: Double, upper: Bool)
        case line(Point, Point)
        case polyline([Point])
        case polygon([Point])
        case roundedRect(x: Double, y: Double, width: Double, height: Double, radius: Double)
    }

    public struct Style: Equatable, Sendable {
        public var fill: UInt32?
        public var stroke: UInt32?
        public var width: Double = 0
        public var dash: [Double] = []
        public var roundCap = false
    }

    public indirect enum Op: Equatable, Sendable {
        case draw(Shape, Style)
        /// Parallel lines `gap` apart at `angle` degrees, filling `circle`, as an SVG hatch pattern draws them.
        case hatch(cx: Double, cy: Double, r: Double, angle: Double, gap: Double, width: Double)
        case clip(cx: Double, cy: Double, r: Double, [Op])
        case rotate(degrees: Double, cx: Double, cy: Double, [Op])
    }

    /// sha256("sky" + key bytes): the digest the drawing reads from.
    public static func digest(userKeyHex: String) -> [UInt8] {
        var data = Data("sky".utf8)
        var index = userKeyHex.startIndex
        while let next = userKeyHex.index(index, offsetBy: 2, limitedBy: userKeyHex.endIndex), index < next {
            if let byte = UInt8(userKeyHex[index..<next], radix: 16) { data.append(byte) }
            index = next
        }
        return Array(SHA256.hash(data: data))
    }

    public static func ops(userKeyHex: String) -> [Op] { ops(digest: digest(userKeyHex: userKeyHex)) }

    public static func ops(digest d: [UInt8], kind: Int? = nil) -> [Op] {
        let b = d.map(Int.init)
        let accent = accents[b[0] % accents.count]
        let kinds: [([Int], UInt32) -> [Op]] = [planet, moon, sun, galaxy, comet, constellation, eclipse, binary]
        let draw = kinds[kind ?? b[31] % kinds.count]
        return [
            .draw(.circle(cx: 64, cy: 64, r: 61), Style(fill: card, stroke: ink, width: 2.5)),
            .clip(cx: 64, cy: 64, r: 60, draw(b, accent)),
        ]
    }

    private static func dot(_ x: Double, _ y: Double, _ r: Double, _ style: Style) -> Op { .draw(.circle(cx: x, cy: y, r: r), style) }
    private static func filled(_ color: UInt32) -> Style { Style(fill: color) }
    private static func stroked(_ width: Double, dash: [Double] = [], round: Bool = false) -> Style {
        Style(stroke: ink, width: width, dash: dash, roundCap: round)
    }

    private static func spark(_ x: Double, _ y: Double, _ s: Double = 6) -> Op {
        let a = s * 0.22
        let points = [(x, y - s), (x + a, y - a), (x + s, y), (x + a, y + a), (x, y + s), (x - a, y + a), (x - s, y), (x - a, y - a)]
        return .draw(.polygon(points.map { Point(x: $0.0, y: $0.1) }), filled(ink))
    }

    private static func stars(_ d: [Int], avoid: [(Double, Double, Double)], count n: Int = 6, offset off: Int = 7) -> [Op] {
        (0..<n).compactMap { i in
            let sx = Double(12 + (d[off + i] * 7) % 104)
            let sy = Double(12 + (d[off + n + i] * 11) % 104)
            if avoid.contains(where: { pow(sx - $0.0, 2) + pow(sy - $0.1, 2) < pow($0.2, 2) }) { return nil }
            return dot(sx, sy, 0.9 + Double(d[off + i] % 3) * 0.45, filled(ink))
        }
    }

    private static func shaded(_ cx: Double, _ cy: Double, _ r: Double, _ accent: UInt32, _ angle: Double) -> [Op] {
        [
            dot(cx, cy, r, filled(accent)),
            .clip(cx: cx, cy: cy, r: r, [.hatch(cx: cx + r * 0.6, cy: cy + r * 0.5, r: r * 1.05, angle: angle, gap: 3.2, width: 1.2)]),
            dot(cx, cy, r, stroked(2.2)),
        ]
    }

    private static func planet(_ d: [Int], _ accent: UInt32) -> [Op] {
        let (px, py) = (64.0, 64.0)
        let pr = Double(17 + d[1] % 6)
        let tilt = Double(-35 + d[2] % 70)
        let rx = pr + 20
        let ry = rx * 0.3
        var ops = stars(d, avoid: [(px, py, rx + 4)])
        ops.append(.rotate(degrees: tilt, cx: px, cy: py, [.draw(.halfEllipse(cx: px, cy: py, rx: rx, ry: ry, upper: true), stroked(3))]))
        ops += shaded(px, py, pr, accent, [0, 45, 90, 135][d[3] % 4])
        ops.append(.rotate(degrees: tilt, cx: px, cy: py, [.draw(.halfEllipse(cx: px, cy: py, rx: rx, ry: ry, upper: false), stroked(3))]))
        if d[4] % 2 == 1 {
            ops.append(dot(Double(98 - d[5] % 10), Double(30 + d[6] % 10), 4, Style(fill: card, stroke: ink, width: 1.6)))
        }
        return ops + [spark(Double(26 + d[7] % 10), Double(30 + d[8] % 8))]
    }

    private static func moon(_ d: [Int], _ accent: UInt32) -> [Op] {
        let (cx, cy, r) = (64.0, 64.0, 30.0)
        let phase = Double(10 + d[1] % 26)
        let side: Double = d[2] % 2 == 1 ? 1 : -1
        let craters = (0..<3).map { i in
            dot(cx + Double(d[3 + i] % 30 - 15), cy + Double(d[6 + i] % 30 - 15), Double(2 + d[9 + i] % 4), stroked(1.3))
        }
        let sx = Double(side < 0 ? 100 - d[20] % 14 : 28 + d[20] % 14)
        return stars(d, avoid: [(cx, cy, r + 8)], count: 6, offset: 12) + [
            dot(cx, cy, r, filled(accent)),
            .clip(cx: cx, cy: cy, r: r, craters + [
                dot(cx + side * phase, cy, r, filled(card)),
                .hatch(cx: cx + side * phase, cy: cy, r: r, angle: 45, gap: 3.0, width: 1.1),
            ]),
            dot(cx, cy, r, stroked(2.2)),
            spark(sx, Double(28 + d[21] % 12), 7),
        ]
    }

    private static func sun(_ d: [Int], _ accent: UInt32) -> [Op] {
        let (cx, cy, r) = (64.0, 64.0, 17.0)
        let n = 8 + 2 * (d[1] % 5)
        let length = Double(13 + d[2] % 6)
        var ops: [Op] = [dot(cx, cy, r + length + 12, stroked(1, dash: [1.5, 3]))]
        for i in 0..<n {
            let a = 2 * Double.pi * Double(i) / Double(n) + Double(d[3] % 10) / 10
            let l = i % 2 == 0 ? length : length * 0.6
            ops.append(.draw(.line(Point(x: cx + (r + 5) * cos(a), y: cy + (r + 5) * sin(a)),
                                   Point(x: cx + (r + 5 + l) * cos(a), y: cy + (r + 5 + l) * sin(a))),
                             stroked(i % 2 == 0 ? 2.6 : 1.6, round: true)))
        }
        ops += shaded(cx, cy, r, accent, [0, 90][d[5] % 2])
        // Now and then the sun wears the Suzent logo's eyes.
        if d[4] % 3 == 0 {
            ops.append(.draw(.roundedRect(x: cx - 8, y: cy - 5, width: 5, height: 5, radius: 1.5), filled(ink)))
            ops.append(.draw(.roundedRect(x: cx + 3, y: cy - 5, width: 5, height: 5, radius: 1.5), filled(ink)))
        }
        return ops
    }

    private static func galaxy(_ d: [Int], _ accent: UInt32) -> [Op] {
        let (cx, cy) = (64.0, 64.0)
        let arms = 2 + d[1] % 2
        let twist = 2.2 + Double(d[2] % 10) / 10
        let rot = Double(d[3]) * .pi / 180
        var ops: [Op] = []
        for a in 0..<arms {
            let base = rot + Double(a) * 2 * .pi / Double(arms)
            let points = (0..<40).map { i -> Point in
                let t = Double(i) / 39
                let angle = base + t * twist * .pi
                let rr = 6 + t * 42
                return Point(x: cx + rr * cos(angle), y: cy + rr * sin(angle) * 0.62)
            }
            ops.append(.draw(.polyline(points), stroked(3.2 - Double(a) * 0.3, round: true)))
            for i in 0..<5 {
                let t = Double(d[5 + i + a * 5] % 90 + 5) / 100
                let angle = base + t * twist * .pi + 0.25
                let rr = 6 + t * 42
                ops.append(dot(cx + rr * cos(angle), cy + rr * sin(angle) * 0.62, 1.3, filled(ink)))
            }
        }
        ops.append(.draw(.ellipse(cx: cx, cy: cy, rx: 11, ry: 8), Style(fill: accent, stroke: ink, width: 2)))
        ops.append(spark(cx, cy, 5))
        return [.rotate(degrees: Double(-20 + d[4] % 40), cx: 64, cy: 64, ops)]
    }

    private static func comet(_ d: [Int], _ accent: UInt32) -> [Op] {
        let a = Double(200 + d[1] % 50) * .pi / 180
        let hx = 64 + 16 * cos(a + .pi)
        let hy = 64 + 16 * sin(a + .pi)
        let strands: [(Double, Double)] = [(4.5, 0), (2.4, -9), (2.4, 9), (1.4, -17), (1.4, 17)]
        let tail = strands.enumerated().map { i, strand -> Op in
            let (width, off) = strand
            let length = 58 - Double(i) * 6
            let ox = -sin(a) * off
            let oy = cos(a) * off
            return .draw(.line(Point(x: hx + ox * 0.25, y: hy + oy * 0.25),
                               Point(x: hx + length * cos(a) + ox, y: hy + length * sin(a) + oy)),
                         stroked(width, dash: i < 3 ? [] : [2, 3], round: true))
        }
        var ops = stars(d, avoid: [(64, 64, 40)], count: 7)
        ops += tail
        ops += shaded(hx, hy, 17, accent, 45)
        ops.append(spark(hx - 26 * cos(a), hy - 26 * sin(a), 6))
        return ops
    }

    private static func constellation(_ d: [Int], _ accent: UInt32) -> [Op] {
        let n = 5 + d[1] % 3
        let order: (Point) -> Double = { $0.x + $0.y * 0.3 }
        let points = (0..<n).map { i -> Point in
            let x = 30 + (d[2 + i] * 5) % 68
            let y = 30 + (d[10 + i] * 7) % 68
            return Point(x: Double(x), y: Double(y))
        }.sorted { order($0) < order($1) }
        let bright = d[20] % n
        var ops = stars(d, avoid: points.map { ($0.x, $0.y, 9) }, count: 5, offset: 14)
        ops.append(.draw(.polyline(points), stroked(2.2, dash: [4, 3], round: true)))
        for (i, p) in points.enumerated() {
            if i == bright {
                ops.append(dot(p.x, p.y, 11, Style(fill: accent, stroke: ink, width: 2.2)))
                ops.append(spark(p.x, p.y, 6))
            } else if i % 2 == 1 {
                ops.append(spark(p.x, p.y, Double(7 + d[25 + i] % 3)))
            } else {
                ops.append(dot(p.x, p.y, 3.8 + Double(d[25 + i] % 2), filled(ink)))
            }
        }
        return ops
    }

    private static func eclipse(_ d: [Int], _ accent: UInt32) -> [Op] {
        let (cx, cy, r) = (64.0, 64.0, 24.0)
        let offset = Double(7 + d[1] % 6)
        let a = Double(d[2]) * 1.4 * .pi / 180
        let corona = (0..<3).map { i -> Op in
            let step = Double(i)
            let style = stroked(1.4 - step * 0.3, dash: [1 + step, 3 + step])
            return dot(cx, cy, r + 4 + step * 5, style)
        }
        let moonX: Double = cx + offset * cos(a)
        let moonY: Double = cy + offset * sin(a)
        return corona + [
            dot(cx, cy, r, Style(fill: accent, stroke: ink, width: 2)),
            dot(moonX, moonY, r - 1, filled(ink)),
            spark(Double(28 + d[3] % 12), Double(30 + d[4] % 10), 6),
        ]
    }

    private static func binary(_ d: [Int], _ accent: UInt32) -> [Op] {
        let tilt = Double(d[1]) * 1.4
        let t = tilt * .pi / 180
        let index = accents.firstIndex(of: accent) ?? 0
        let second = accents[(index + 1 + d[2] % 3) % accents.count]
        let orbits: [Op] = [
            .draw(.ellipse(cx: 64, cy: 64, rx: 42, ry: 16), stroked(1.4, dash: [3, 3])),
            .draw(.ellipse(cx: 64, cy: 64, rx: 22, ry: 8), stroked(1)),
        ]
        var ops = stars(d, avoid: [(64, 64, 44)], count: 6)
        ops.append(.rotate(degrees: tilt, cx: 64, cy: 64, orbits))
        ops += shaded(64 - 18 * cos(t), 64 - 18 * sin(t), 14, accent, 45)
        ops += shaded(64 + 24 * cos(t), 64 + 24 * sin(t), 9, second, 135)
        return ops
    }
}
