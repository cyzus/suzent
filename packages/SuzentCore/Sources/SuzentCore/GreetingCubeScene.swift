import Foundation

public struct GreetingPoint: Sendable {
    public let x: Double
    public let y: Double
}

public struct GreetingMark: Sendable {
    public let points: [GreetingPoint]
    public let color: UInt32
    public var alpha: Double = 1
    public var stroke: Bool = false
    public var width: Double = 0.65
    /// When set, the fill runs from `color` at the shape's top-left to this at its bottom-right.
    public var gradientTo: UInt32? = nil
    /// An open polyline; strokes only.
    public var open: Bool = false
}

/// The empty-chat "greeting" cube, ported from the desktop's `GreetingCube` and
/// `greetingOrbitSim`. A floating shaded cube whose front face carries the Suzent eyes,
/// with three tumbling orbit rings that fade in while engaged, on a 160x160 canvas.
///
/// The cube is a pure function of time; the rings keep `GreetingOrbitState`, stepped per frame.
public enum GreetingCubeScene {
    private static let cx = 80.0
    /// Desktop draws an 82px cube; this canvas draws it at 68 units, so desktop lengths scale by this.
    static let unit = 68.0 / 82.0
    private static let cubeHalf = 34.0
    private static let cubeCy = 66.0
    private static let shadowCy = 120.0

    private static let eye: UInt32 = 0xFFFFFF
    private static let edge: UInt32 = 0xFFFFFF

    public static func frame(seconds: Double, engaged: Bool, reduced: Bool, inkColor: UInt32, dark: Bool = false,
                             orbits: GreetingOrbitState? = nil) -> [GreetingMark] {
        let t = reduced ? 0 : max(0, seconds)
        var marks: [GreetingMark] = []

        let float = reduced ? 0 : easeInOut(0.5 - 0.5 * cos(2 * Double.pi * t / 5.4))
        let lift = engaged ? -6.0 : 0
        let cy = cubeCy + (2 - 7 * float + lift) * unit
        let half = cubeHalf * (engaged ? 1.08 : 1)

        let idle = reduced ? (0.0, 0.0, 0.0) : idleTurn(t)
        // Desktop CSS rotateX(-22deg) rotateY(30deg) with y pointing down; here y points up, so X and Z flip sign.
        let rotX = ((engaged ? 27.0 : 22.0) - idle.0) * Double.pi / 180
        let rotY = (30.0 + idle.1) * Double.pi / 180
        let rotZ = -idle.2 * Double.pi / 180

        addShadow(&marks, t: t, reduced: reduced, color: inkColor, engaged: engaged)
        if let orbits { addOrbits(&marks, orbits, cy: cy, ink: inkColor, dark: dark, front: false) }
        addCube(&marks, rotX: rotX, rotY: rotY, rotZ: rotZ, cy: cy, h: half, dark: dark,
                eyeScale: blink(t, reduced: reduced), gaze: gaze(t, reduced: reduced, engaged: engaged))
        if let orbits { addOrbits(&marks, orbits, cy: cy, ink: inkColor, dark: dark, front: true) }
        return marks
    }

    private static func easeInOut(_ x: Double) -> Double { x * x * (3 - 2 * x) }

    private static func keyframe<Value>(_ keys: [(Double, Value)], at p: Double, mix: (Value, Value, Double) -> Value) -> Value {
        let i = min(keys.lastIndex { $0.0 <= p } ?? 0, keys.count - 2)
        let (p0, a) = keys[i]
        let (p1, b) = keys[i + 1]
        return mix(a, b, easeInOut((p - p0) / (p1 - p0)))
    }

    /// Desktop `suzentGreetingIdleTurn`: keyframes at 0, 32% and 66% of an 8s loop, in degrees.
    private static func idleTurn(_ t: Double) -> (Double, Double, Double) {
        let keys: [(Double, (Double, Double, Double))] = [(0, (0, 0, -1)), (0.32, (-4, 14, 1)), (0.66, (4, 6, 0)), (1, (0, 0, -1))]
        return keyframe(keys, at: (t / 8).truncatingRemainder(dividingBy: 1)) { a, b, k in
            (a.0 + (b.0 - a.0) * k, a.1 + (b.1 - a.1) * k, a.2 + (b.2 - a.2) * k)
        }
    }

    /// Desktop `suzentGreetingNaturalBlink`: two quick blinks per 6.4s, eyes squeezed to 8%.
    static func blink(_ t: Double, reduced: Bool) -> Double {
        if reduced { return 1 }
        let p = (t / 6.4).truncatingRemainder(dividingBy: 1)
        for centre in [0.46, 0.94] {
            let d = abs(p - centre)
            if d < 0.02 { return 1 - 0.92 * easeInOut(1 - d / 0.02) }
        }
        return 1
    }

    /// Eye offset in logo units (the logo is 24 wide): the idle glance, or a look down while engaged.
    private static func gaze(_ t: Double, reduced: Bool, engaged: Bool) -> (Double, Double) {
        if engaged { return (0, 1.35) }
        if reduced { return (0, 0) }
        let keys: [(Double, (Double, Double))] = [(0, (0, 0)), (0.30, (0, 0)), (0.36, (0.75, -0.25)), (0.58, (0.75, -0.25)),
                                                  (0.64, (-0.55, 0.2)), (0.86, (-0.55, 0.2)), (1, (0, 0))]
        return keyframe(keys, at: (t / 9).truncatingRemainder(dividingBy: 1)) { a, b, k in
            (a.0 + (b.0 - a.0) * k, a.1 + (b.1 - a.1) * k)
        }
    }

    private static func rotate(_ x: Double, _ y: Double, _ z: Double, _ rx: Double, _ ry: Double, _ rz: Double) -> (Double, Double, Double) {
        let cy = cos(ry); let sy = sin(ry)
        let x1 = x * cy + z * sy
        let z1 = -x * sy + z * cy
        let cx = cos(rx); let sx = sin(rx)
        let y2 = y * cx - z1 * sx
        let z2 = y * sx + z1 * cx
        let cz = cos(rz); let sz = sin(rz)
        return (x1 * cz - y2 * sz, x1 * sz + y2 * cz, z2)
    }

    private static func project(_ x: Double, _ y: Double, _ cy: Double) -> GreetingPoint {
        GreetingPoint(x: cx + x, y: cy - y)
    }

    private static func roundRect(_ cx: Double, _ cy: Double, _ w: Double, _ h: Double, _ r: Double) -> [(Double, Double)] {
        let left = cx - w / 2; let top = cy - h / 2; let right = cx + w / 2; let bottom = cy + h / 2
        let rad = min(r, min(w / 2, h / 2))
        var pts: [(Double, Double)] = []
        func corner(_ cx0: Double, _ cy0: Double, _ a0: Double, _ a1: Double) {
            for i in 0..<4 {
                let a = a0 + (a1 - a0) * Double(i) / 4
                pts.append((cx0 + rad * cos(a), cy0 + rad * sin(a)))
            }
        }
        pts.append((left + rad, top))
        pts.append((right - rad, top))
        corner(right - rad, top + rad, -Double.pi / 2, 0)
        pts.append((right, bottom - rad))
        corner(right - rad, bottom - rad, 0, Double.pi / 2)
        pts.append((left + rad, bottom))
        corner(left + rad, bottom - rad, Double.pi / 2, Double.pi)
        pts.append((left, top + rad))
        corner(left + rad, top + rad, Double.pi, 3 * Double.pi / 2)
        return pts
    }

    private static func ellipse(_ cx: Double, _ cy: Double, _ rx: Double, _ ry: Double, steps: Int = 24) -> [GreetingPoint] {
        (0..<steps).map { i in
            let a = 2 * Double.pi * Double(i) / Double(steps)
            return GreetingPoint(x: cx + rx * cos(a), y: cy + ry * sin(a))
        }
    }

    private static func addCube(_ marks: inout [GreetingMark], rotX: Double, rotY: Double, rotZ: Double, cy: Double, h: Double,
                                dark: Bool, eyeScale: Double, gaze: (Double, Double)) {
        let verts: [(Double, Double, Double)] = [
            (-h, -h, -h), (h, -h, -h), (h, h, -h), (-h, h, -h),
            (-h, -h, h), (h, -h, h), (h, h, h), (-h, h, h),
        ].map { rotate($0.0, $0.1, $0.2, rotX, rotY, rotZ) }

        func face(_ indices: [Int], _ from: UInt32, _ to: UInt32, _ nx: Double, _ ny: Double, _ nz: Double, edgeAlpha: Double = 0.3) {
            if rotate(nx, ny, nz, rotX, rotY, rotZ).2 <= 0 { return }
            let pts = indices.map { project(verts[$0].0, verts[$0].1, cy) }
            marks.append(GreetingMark(points: pts, color: from, gradientTo: to))
            marks.append(GreetingMark(points: pts, color: edge, alpha: edgeAlpha, stroke: true, width: 0.8))
        }
        // Desktop face shading: the front catches a soft highlight, the top is the lit face, the sides fall off downward.
        face([4, 5, 6, 7], 0x1A1A1A, 0x000000, 0, 0, 1)
        face([1, 0, 3, 2], 0x050505, 0x050505, 0, 0, -1)
        face([1, 5, 6, 2], dark ? 0x1E1E1E : 0x242424, dark ? 0x070707 : 0x090909, 1, 0, 0)
        face([0, 4, 7, 3], dark ? 0x1A1A1A : 0x222222, dark ? 0x060606 : 0x070707, -1, 0, 0)
        face([3, 2, 6, 7], dark ? 0x383838 : 0x484848, dark ? 0x141414 : 0x1A1A1A, 0, 1, 0, edgeAlpha: dark ? 0.4 : 0.44)
        face([0, 1, 5, 4], 0x030303, 0x030303, 0, -1, 0)

        // The logo's 24-unit face: eyes are 5x5 with 1.5 radius, at x 5 and 14, y 8.
        let logo = h / 12
        func drawEye(_ left: Double) {
            let ex = (left + 2.5 - 12 + gaze.0) * logo
            let ey = (12 - 10.5 - gaze.1) * logo
            let pts = roundRect(ex, ey, 5 * logo, 5 * logo * eyeScale, 1.5 * logo)
            marks.append(GreetingMark(points: pts.map { u, v in
                let q = rotate(u, v, h, rotX, rotY, rotZ)
                return project(q.0, q.1, cy)
            }, color: eye))
        }
        drawEye(5)
        drawEye(14)
    }

    private static func addOrbits(_ marks: inout [GreetingMark], _ state: GreetingOrbitState, cy: Double, ink: UInt32, dark: Bool, front: Bool) {
        if state.visible < 0.002 { return }
        let layerAlpha = state.visible * (front ? 0.88 : 0.48)
        let casing: UInt32 = dark ? 0x000000 : 0xFFFFFF
        let casingAlpha = dark ? 0.7 : 0.85
        func screen(_ p: GreetingOrbitState.Point) -> GreetingPoint {
            GreetingPoint(x: cx + p.x * state.scale * unit, y: cy + p.y * state.scale * unit)
        }
        for ring in state.frame() {
            for arc in front ? ring.front : ring.back {
                let pts = arc.map(screen)
                if front {
                    marks.append(GreetingMark(points: pts, color: casing, alpha: layerAlpha * casingAlpha * 0.9, stroke: true,
                                              width: 2.3 * unit, open: true))
                }
                marks.append(GreetingMark(points: pts, color: ink, alpha: layerAlpha, stroke: true, width: unit, open: true))
            }
            let segments = Double(GreetingOrbitState.cometSegments)
            for (j, segment) in ring.comet.enumerated() where segment.front == front {
                let opacity = pow(1 - Double(j) / segments, 1.6) * ring.cometGain * layerAlpha
                let width = 2.15 - Double(j) / (segments - 1) * 1.15
                let pts = segment.points.map(screen)
                if front {
                    marks.append(GreetingMark(points: pts, color: casing, alpha: opacity * (dark ? 0.75 : 0.92), stroke: true,
                                              width: (width + 1.3) * unit, open: true))
                }
                marks.append(GreetingMark(points: pts, color: ink, alpha: opacity, stroke: true, width: width * unit, open: true))
            }
        }
    }

    private static func addShadow(_ marks: inout [GreetingMark], t: Double, reduced: Bool, color: UInt32, engaged: Bool) {
        let wave = reduced ? 0 : easeInOut(0.5 - 0.5 * cos(2 * Double.pi * t / 5.4))
        let a = engaged ? 0.08 : 0.14 - 0.06 * wave
        let rx = 31 * unit * (engaged ? 52.0 / 62.0 : 1 - 0.22 * wave)
        marks.append(GreetingMark(points: ellipse(cx, shadowCy, rx, 3.5), color: color, alpha: a * 0.6))
        marks.append(GreetingMark(points: ellipse(cx, shadowCy, rx * 0.8, 2.8), color: color, alpha: a * 0.8))
    }
}

/// Desktop `greetingOrbitSim`: three rings, each a real 3D circle tumbling about its own axis,
/// split by depth into the half behind the cube and the half in front. Engaging flicks every
/// rotation forward and it coasts back to cruise; nothing ever turns backward.
public final class GreetingOrbitState {
    public struct Point: Sendable {
        public let x: Double
        public let y: Double
        public let z: Double
    }
    public struct Segment: Sendable {
        public let points: [Point]
        public let front: Bool
    }
    public struct RingFrame: Sendable {
        public let back: [[Point]]
        public let front: [[Point]]
        public let comet: [Segment]
        public let cometGain: Double
    }

    private struct Ring {
        let radius: Double
        let node: Double
        let incline: Double
        let axis: (Double, Double, Double)
        let comet: Double
        let spin: Double
        let spinKick: Double
    }
    private struct Spinner {
        var angle: Double
        var speed: Double
        var boost = 0.0
    }

    public static let cometSegments = 10
    public static let restScale = 0.8
    private static let perspective = 410.0
    private static let ringSamples = 96
    private static let cometKick = 17.0
    private static let boostDecay = 0.75
    private static let speedLag = 0.14
    private static let rings: [Ring] = [
        Ring(radius: 86, node: -12, incline: 78, axis: (0.25, 1, 0.15), comet: 0.9, spin: 0.22, spinKick: 3.4),
        Ring(radius: 78, node: 54, incline: 101, axis: (1, -0.2, 0.35), comet: 0.7, spin: -0.17, spinKick: 2.4),
        Ring(radius: 76, node: -58, incline: 80, axis: (-0.45, 0.35, 1), comet: 1.05, spin: 0.26, spinKick: 4.2),
    ]

    public private(set) var visible = 0.0
    private var visibleVelocity = 0.0
    public private(set) var scale = GreetingOrbitState.restScale
    private var scaleVelocity = 0.0
    private var engaged = false
    private var comets = GreetingOrbitState.rings.enumerated().map { Spinner(angle: Double($0.offset) * 2.1, speed: $0.element.comet) }
    private var spins = GreetingOrbitState.rings.map { Spinner(angle: 0, speed: $0.spin) }

    public init() {}

    public func step(engaged: Bool, dt: Double) {
        if engaged && !self.engaged {
            for (i, ring) in Self.rings.enumerated() {
                comets[i].boost += (ring.comet < 0 ? -1 : 1) * Self.cometKick
                spins[i].boost += (ring.spin < 0 ? -1 : 1) * ring.spinKick
            }
        }
        self.engaged = engaged
        let shown = Self.spring(visible, visibleVelocity, target: engaged ? 1 : 0, stiffness: 90, damping: 19, dt: dt)
        visible = min(max(shown.value, 0), 1)
        visibleVelocity = shown.velocity
        let sized = Self.spring(scale, scaleVelocity, target: engaged ? 1 : Self.restScale, stiffness: 100, damping: 20, dt: dt)
        scale = sized.value
        scaleVelocity = sized.velocity
        let boostFade = exp(-dt / Self.boostDecay)
        let speedEase = 1 - exp(-dt / Self.speedLag)
        for (i, ring) in Self.rings.enumerated() {
            Self.turn(&comets[i], cruise: ring.comet, boostFade: boostFade, speedEase: speedEase, dt: dt)
            Self.turn(&spins[i], cruise: ring.spin, boostFade: boostFade, speedEase: speedEase, dt: dt)
        }
    }

    /// Reduced motion jumps straight to the settled pose.
    public func settle(engaged: Bool) {
        self.engaged = engaged
        visible = engaged ? 1 : 0
        visibleVelocity = 0
        scale = 1
        scaleVelocity = 0
    }

    private static func turn(_ s: inout Spinner, cruise: Double, boostFade: Double, speedEase: Double, dt: Double) {
        s.boost *= boostFade
        s.speed += (cruise + s.boost - s.speed) * speedEase
        s.angle += s.speed * dt
    }

    private static func spring(_ value: Double, _ velocity: Double, target: Double, stiffness: Double, damping: Double,
                               dt: Double) -> (value: Double, velocity: Double) {
        let next = velocity + (-stiffness * (value - target) - damping * velocity) * dt
        return (value + next * dt, next)
    }

    private static func projector(_ ring: Ring, spinAngle: Double) -> (Double) -> Point {
        let node = ring.node * Double.pi / 180
        let incline = ring.incline * Double.pi / 180
        let cosN = cos(node), sinN = sin(node), cosI = cos(incline), sinI = sin(incline)
        let length = (ring.axis.0 * ring.axis.0 + ring.axis.1 * ring.axis.1 + ring.axis.2 * ring.axis.2).squareRoot()
        let kx = ring.axis.0 / length, ky = ring.axis.1 / length, kz = ring.axis.2 / length
        let cosS = cos(spinAngle), sinS = sin(spinAngle)
        return { angle in
            let lx = ring.radius * cos(angle)
            let ly = ring.radius * sin(angle) * cosI
            let vz = ring.radius * sin(angle) * sinI
            let vx = lx * cosN - ly * sinN
            let vy = lx * sinN + ly * cosN
            let dot = kx * vx + ky * vy + kz * vz
            let x = vx * cosS + (ky * vz - kz * vy) * sinS + kx * dot * (1 - cosS)
            let y = vy * cosS + (kz * vx - kx * vz) * sinS + ky * dot * (1 - cosS)
            let z = vz * cosS + (kx * vy - ky * vx) * sinS + kz * dot * (1 - cosS)
            let f = perspective / (perspective - z)
            return Point(x: x * f, y: y * f, z: z)
        }
    }

    public func frame() -> [RingFrame] {
        Self.rings.enumerated().map { i, ring in
            let project = Self.projector(ring, spinAngle: spins[i].angle)
            var back: [[Point]] = []
            var front: [[Point]] = []
            var current: (front: Bool, index: Int)?
            func extend(_ isFront: Bool, _ from: Point, _ to: Point) {
                if let open = current, open.front == isFront {
                    if isFront { front[open.index].append(to) } else { back[open.index].append(to) }
                } else if isFront {
                    front.append([from, to]); current = (true, front.count - 1)
                } else {
                    back.append([from, to]); current = (false, back.count - 1)
                }
            }
            var previous = project(0)
            for s in 1...Self.ringSamples {
                let point = project(Double(s) / Double(Self.ringSamples) * 2 * Double.pi)
                let prevFront = previous.z >= 0, currFront = point.z >= 0
                if prevFront != currFront {
                    // Split at the exact z = 0 crossing so the two halves meet without a gap.
                    let k = previous.z / (previous.z - point.z)
                    let cross = Point(x: previous.x + (point.x - previous.x) * k, y: previous.y + (point.y - previous.y) * k, z: 0)
                    extend(prevFront, previous, cross)
                    extend(currFront, cross, point)
                } else {
                    extend(currFront, previous, point)
                }
                previous = point
            }
            // The tail stretches with speed, which reads as motion blur during the kick.
            let light = comets[i]
            let speed = abs(light.speed)
            let tail = min(2.6, 0.35 + 0.1 * speed)
            let segments = Double(Self.cometSegments)
            let comet = (0..<Self.cometSegments).map { j in
                let start = light.angle - tail * Double(j) / segments
                let end = light.angle - tail * Double(j + 1) / segments
                let mid = project((start + end) / 2)
                return Segment(points: [project(start), mid, project(end)], front: mid.z >= 0)
            }
            return RingFrame(back: back, front: front, comet: comet, cometGain: min(1, 0.55 + 0.04 * speed))
        }
    }
}
