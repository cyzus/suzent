import Foundation

public struct AssemblyPoint: Sendable {
    public let x: Double
    public let y: Double
}

public struct AssemblyMark: Sendable {
    public let points: [AssemblyPoint]
    public let color: UInt32
    public var alpha: Double = 1
    public var stroke: Bool = false
    public var width: Double = 0.75
}

private struct AssemblyPalette {
    let top: UInt32
    let right: UInt32
    let front: UInt32
    let edge: UInt32
    let eyes: UInt32
    let shadowAlpha: Double
}

public enum AssemblyScene {
    public static let duration = 1.55
    private static let reducedDuration = 2.6
    private static let half = 14.65
    private static let slabHalfY = half / 3.0
    private static let slotStep = 76.0

    private static let cosY = cos(-0.48)
    private static let sinY = sin(-0.48)
    private static let cosX = cos(0.32)
    private static let sinX = sin(0.32)

    private static let lightPalette = AssemblyPalette(
        top: 0x3B3D40,
        right: 0x1D1E20,
        front: 0x090A0B,
        edge: 0x46494C,
        eyes: 0xF5F6F5,
        shadowAlpha: 0.11
    )

    private static let darkPalette = AssemblyPalette(
        top: 0xF4F4F5,
        right: 0xA8A8B0,
        front: 0xD4D4D8,
        edge: 0x18181B,
        eyes: 0x09090B,
        shadowAlpha: 0.34
    )

    private static let cubeVertices: [(Double, Double, Double)] = [
        (-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
        (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1),
    ]

    private static func clamp(_ value: Double) -> Double {
        min(1, max(0, value))
    }

    private static func lerp(_ a: Double, _ b: Double, _ t: Double) -> Double {
        a + (b - a) * t
    }

    private static func smoothstep(_ value: Double) -> Double {
        let p = clamp(value)
        return p * p * (3 - 2 * p)
    }

    private static func easeOutCubic(_ value: Double) -> Double {
        1 - pow(1 - clamp(value), 3)
    }

    private static func easeInQuart(_ value: Double) -> Double {
        let p = clamp(value)
        return p * p * p * p
    }

    private static func easeOutBack(_ value: Double, s: Double = 2.4) -> Double {
        let p = clamp(value)
        return 1 + (s + 1) * pow(p - 1, 3) + s * pow(p - 1, 2)
    }

    private static func springWave(_ t: Double, _ freq: Double, _ damp: Double) -> Double {
        t <= 0 ? 0 : exp(-damp * t) * sin(freq * t)
    }

    private static func stepAdvance(_ value: Double) -> Double {
        let p = clamp(value)
        if p < 0.15 { return -0.052 * sin((p / 0.15) * .pi) }
        let k = (p - 0.15) / 0.85
        if k < 0.68 { return lerp(-0.015, 1.042, easeOutCubic(k / 0.68)) }
        let u = (k - 0.68) / 0.32
        return 1 + 0.042 * cos(u * .pi * 1.5) * (1 - u)
    }

    private static func stepLean(_ value: Double) -> Double {
        let p = clamp(value)
        if p <= 0 || p >= 1 { return 0 }
        if p < 0.15 { return 0.055 * sin((p / 0.15) * .pi) }
        if p < 0.72 { return -0.072 * sin(((p - 0.15) / 0.57) * .pi) }
        return 0.025 * springWave((p - 0.72) * 3.8, 19, 6)
    }

    private static func rotateIso(_ x: Double, _ y: Double, _ z: Double) -> (Double, Double, Double) {
        let a = x * cosY + z * sinY
        let b = -x * sinY + z * cosY
        return (a, y * cosX - b * sinX, y * sinX + b * cosX)
    }

    private static func rotateZ(_ x: Double, _ y: Double, _ z: Double, _ rz: Double) -> (Double, Double, Double) {
        guard rz != 0 else { return (x, y, z) }
        let c = cos(rz)
        let s = sin(rz)
        return (x * c - y * s, x * s + y * c, z)
    }

    public static func frame(seconds: Double, reduced: Bool = false, dark: Bool = false) -> [AssemblyMark] {
        let safeSeconds = max(0, seconds)
        let palette = dark ? darkPalette : lightPalette
        var marks: [AssemblyMark] = []

        func project(_ x: Double, _ y: Double, _ z: Double, _ center: Double) -> AssemblyPoint {
            let q = rotateIso(x, y, z)
            return AssemblyPoint(x: center + q.0, y: 56 - q.1)
        }

        func shadow(_ center: Double, _ rx: Double, _ alpha: Double) {
            let clampedAlpha = clamp(alpha)
            guard clampedAlpha > 0 else { return }
            let pts = (0..<24).map { i in
                let angle = Double(i) * .pi / 12
                return AssemblyPoint(x: center + rx * cos(angle), y: 81 + 2.1 * sin(angle))
            }
            marks.append(AssemblyMark(points: pts, color: 0, alpha: clampedAlpha))
        }

        func box(
            _ center: Double,
            _ hx: Double,
            _ hy: Double,
            _ hz: Double,
            ox: Double = 0,
            oy: Double = 0,
            oz: Double = 0,
            sx: Double = 1,
            sy: Double = 1,
            sz: Double = 1,
            rz: Double = 0,
            alpha: Double = 1,
            eyes: Double = 0
        ) {
            let clampedAlpha = clamp(alpha)
            guard clampedAlpha > 0 else { return }
            let vertices = cubeVertices.map { v in
                let r = rotateZ(v.0 * hx * sx, v.1 * hy * sy, v.2 * hz * sz, rz)
                return project(r.0 + ox, r.1 + oy, r.2 + oz, center)
            }
            let faces: [([Int], UInt32)] = [
                ([3, 2, 6, 7], palette.top),
                ([1, 5, 6, 2], palette.right),
                ([4, 7, 6, 5], palette.front),
            ]
            for (indices, color) in faces {
                let points = indices.map { vertices[$0] }
                marks.append(AssemblyMark(points: points, color: color, alpha: clampedAlpha))
                marks.append(AssemblyMark(points: points, color: palette.edge, alpha: clampedAlpha, stroke: true, width: 0.75))
            }
            if eyes > 0.005 {
                for ex in [-0.42, 0.42] {
                    let positions = [
                        (ex - 0.16, 0.22 - eyes / 2),
                        (ex + 0.16, 0.22 - eyes / 2),
                        (ex + 0.16, 0.22 + eyes / 2),
                        (ex - 0.16, 0.22 + eyes / 2),
                    ]
                    marks.append(AssemblyMark(
                        points: positions.map { p in
                            let r = rotateZ(p.0 * hx * sx, p.1 * hy * sy, 1.015 * hz * sz, rz)
                            return project(r.0 + ox, r.1 + oy, r.2 + oz, center)
                        },
                        color: palette.eyes,
                        alpha: clampedAlpha
                    ))
                }
            }
        }

        if reduced {
            let advance = smoothstep((safeSeconds.truncatingRemainder(dividingBy: reducedDuration) - 1.8) / 0.8) * slotStep
            for slot in -3...2 {
                let center = 160 + Double(slot) * slotStep + advance
                if center < -35 || center > 355 { continue }
                shadow(center, 17, palette.shadowAlpha)
                box(center, half, half, half, eyes: 0.22)
            }
            return marks
        }

        let p = safeSeconds.truncatingRemainder(dividingBy: duration) / duration
        let advP = p > 0.58 ? (p - 0.58) / 0.42 : 0
        let advance = stepAdvance(advP) * slotStep
        let lean = stepLean(advP)

        for slot in -3...2 {
            let center = 160 + Double(slot) * slotStep + advance
            if center < -35 || center > 355 { continue }

            if slot < 0 {
                shadow(center, 16, palette.shadowAlpha * 0.85)
                box(center, half, slabHalfY, half, oy: -half + slabHalfY, rz: lean)
                continue
            }

            if slot > 0 {
                shadow(center, 17, palette.shadowAlpha)
                box(center, half, half, half, rz: lean, eyes: 0.22)
                continue
            }

            if p < 0.34 {
                let s1 = clamp(p / 0.19)
                let s2 = clamp((p - 0.16) / 0.18)
                let hit1 = p > 0.19 ? springWave((p - 0.19) * 5, 22, 9) : 0
                shadow(center, lerp(16, 17.5, p / 0.34), palette.shadowAlpha)

                let bSy = 1 - max(0, hit1) * 0.14
                let bSx = 1 / sqrt(bSy)
                box(center, half, slabHalfY, half, oy: -half + slabHalfY * bSy, sx: bSx, sy: bSy, sz: bSx)

                if p > 0.01 {
                    let drop1 = (1 - pow(s1, 2.6)) * 26
                    let mSy = p > 0.19 ? 1 - max(0, hit1) * 0.16 : 1
                    let mSx = 1 / sqrt(mSy)
                    box(
                        center,
                        half,
                        slabHalfY,
                        half,
                        oy: drop1 - (1 - mSy) * 2,
                        sx: mSx,
                        sy: mSy,
                        sz: mSx,
                        alpha: clamp(s1 / 0.22)
                    )
                }

                if p > 0.16 {
                    let drop2 = (1 - easeInQuart(s2)) * 28
                    box(
                        center,
                        half,
                        slabHalfY,
                        half,
                        oy: half - slabHalfY + drop2,
                        alpha: clamp(s2 / 0.2)
                    )
                }
            } else {
                let ip = clamp((p - 0.34) / 0.24)
                let sq = exp(-6.5 * ip) * cos(ip * .pi * 2.5)
                let sy = 1 - 0.2 * sq
                let sx = 1 + 0.105 * sq
                let oy = -(1 - sy) * half

                var eyes = 0.22 * easeOutBack(clamp((p - 0.355) / 0.075), s: 2.4)
                if p > 0.48 && p < 0.545 {
                    eyes *= 1 - 0.88 * sin(((p - 0.48) / 0.065) * .pi)
                }

                shadow(center, 17.5 * sx, palette.shadowAlpha * 1.15)
                box(center, half, half, half, oy: oy, sx: sx, sy: sy, sz: sx, rz: lean, eyes: eyes)
            }
        }

        return marks
    }
}
