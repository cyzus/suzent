import Foundation

/// One mark of a running tool's sketch, in the row's points. Alphas multiply the ink colour.
public enum RunningMark: Sendable, Equatable {
    case rect(x: Double, y: Double, width: Double, height: Double, alpha: Double, radius: Double = 1)
    case frame(x: Double, y: Double, width: Double, height: Double, alpha: Double, lineWidth: Double, radius: Double = 1)
    case dot(x: Double, y: Double, radius: Double, alpha: Double)
    case ring(x: Double, y: Double, radius: Double, alpha: Double, lineWidth: Double)
    case line(x1: Double, y1: Double, x2: Double, y2: Double, alpha: Double, width: Double, dashed: Bool = false)
    /// A horizontal gradient band: `stops` are positions across [x, x + width] and `alphas` their ink alpha.
    case band(x: Double, y: Double, width: Double, height: Double, stops: [Double], alphas: [Double])
}

private let outputLines: [[Double]] = [[30, 22], [18, 34, 12], [40], [12, 26], [24, 18, 20], [36, 14], [16], [28, 30]]
private let codeLines: [[Double]] = [[22, 14, 26], [30, 18], [14, 12, 30], [34, 20], [18, 16, 22], [26, 24], [20, 12, 28], [32, 18]]
private let codeMatches = [-1, 1, -1, -1, 1, -1, -1, 1]
private let chatBubbles: [(mine: Bool, width: Double)] = [(true, 42), (false, 30), (true, 55), (true, 34), (false, 46), (true, 28)]
private let recallLines: [[Double]] = [[18, 26, 12], [30, 16], [14, 22, 20]]
private let crawlNodes: [(x: Double, y: Double, r: Double, from: Double, to: Double)] = [
    (14, 15, 4, 0.02, 0.10), (48, 6, 3, 0.16, 0.24), (84, 23, 3, 0.28, 0.36), (60, 27, 2.5, 0.40, 0.48), (118, 8, 3, 0.52, 0.60), (150, 20, 2.5, 0.62, 0.70),
]
private let crawlLinks: [(x1: Double, y1: Double, x2: Double, y2: Double, from: Double, to: Double)] = [
    (14, 15, 48, 6, 0.08, 0.18), (48, 6, 84, 23, 0.20, 0.30), (14, 15, 60, 27, 0.32, 0.42), (84, 23, 118, 8, 0.44, 0.54), (118, 8, 150, 20, 0.54, 0.64),
]

private let sceneryRidge: [(Double, Double)] = [(4, 22), (40, 22), (62, 12), (76, 17), (98, 6), (124, 20), (140, 15), (156, 22), (216, 22)]
private let sceneryParts: [[(Double, Double)]] = [[(88, 11), (98, 6), (108, 11)], [], [(52, 16), (62, 12), (72, 15)]]
private let sceneryTargets: [(x: Double, y: Double, w: Double, h: Double)] = [(90, 2, 16, 12), (173, 2, 14, 14), (54, 8, 16, 12)]
private let sceneryFocus: [[(Double, Double)]] = [
    [(0, 0.6), (0.04, 0.6), (0.10, 1), (0.20, 1), (0.30, 0), (0.92, 0), (1, 0.6)],
    [(0, 0), (0.33, 0), (0.40, 1), (0.53, 1), (0.62, 0), (1, 0)],
    [(0, 0), (0.66, 0), (0.73, 1), (0.86, 1), (0.95, 0), (1, 0)],
]

/// Linear keyframes: `frames` are (progress, value) pairs in order, starting at 0 and ending at 1.
private func keyframes(_ u: Double, _ frames: [(Double, Double)]) -> Double {
    for (a, b) in zip(frames, frames.dropFirst()) where u <= b.0 {
        return b.0 == a.0 ? b.1 : a.1 + (b.1 - a.1) * (u - a.0) / (b.0 - a.0)
    }
    return frames.last?.1 ?? 0
}

private func clamp01(_ v: Double) -> Double { min(1, max(0, v)) }
private func ramp(_ u: Double, _ a: Double, _ b: Double) -> Double { clamp01((u - a) / (b - a)) }
private func smooth(_ t: Double) -> Double { t * t * (3 - 2 * t) }
private func easeOutBack(_ t: Double) -> Double { let c = 1.70158; let p = t - 1; return 1 + (c + 1) * p * p * p + c * p * p }

/// Layout bounds shared across desktop, iOS and Android for in-flow running tool sketches.
public enum RunningSurfaceLayout {
    public static let minSlotWidth: Double = 64
    public static let maxSlotWidth: Double = 180
}

/// Row-wide ambient surfaces (`generic` sweep, `browser` bottom bar) stay on the row background;
/// all other tool sketches live in an in-flow trailing slot so they never collide with text.
public func runningSurfaceIsRowOverlay(_ kind: String) -> Bool {
    kind == "generic" || kind == "browser"
}

/// Desktop's running-surface effects (RunningEffect.tsx + `.rs-*` CSS), drawn as marks for a `width`×`height` row or slot.
/// `elapsed` is seconds since the tool started running, so a command's Enter flash and first output land on time.
public func runningScene(_ kind: String, elapsed: Double, width: Double, height: Double, inSlot: Bool = false) -> [RunningMark] {
    if inSlot && !runningSurfaceIsRowOverlay(kind) && width < RunningSurfaceLayout.minSlotWidth { return [] }
    var marks: [RunningMark] = []
    let aw = inSlot ? width : min(width * 0.42, 220)
    let ax = inSlot ? 0.0 : width - 8 - aw
    let ay = 2.0, ah = max(0, height - 4)
    let fadeL = { (x: Double) in aw > 0 ? clamp01((x - ax) / (aw * 0.22)) : 0 }
    let fadeV = { (y: Double) in ah > 0 ? min(clamp01((y - ay) / (ah * 0.3)), clamp01((ay + ah - y) / (ah * 0.25))) : 0 }
    func segments(_ widths: [Double], y: Double, alpha: Double, match: Int = -1, faded: Bool = true, vertical: Bool = false) {
        var x = ax
        for (i, w) in widths.enumerated() {
            let wpx = w / 100 * aw
            let a = (i == match ? 0.95 : alpha) * (faded ? fadeL(x + wpx / 2) : 1) * (vertical ? fadeV(y) : 1)
            if y >= ay && y <= ay + ah - 3 && a > 0.01 { marks.append(.rect(x: x, y: y, width: wpx, height: 3, alpha: a)) }
            x += wpx + 5
        }
    }
    func centredRows(_ count: Int, pitch: Double) -> [Double] {
        let top = ay + (ah - (Double(count) * pitch - (pitch - 7))) / 2
        return (0..<count).map { top + Double($0) * pitch }
    }
    // The landscape is drawn in a 220×28 box, scaled to fit the effect area and centred in it.
    let sceneryScale = min(aw / 220, ah / 28)
    func sceneryPoint(_ x: Double, _ y: Double) -> (Double, Double) {
        (ax + (aw - 220 * sceneryScale) / 2 + x * sceneryScale, ay + (ah - 28 * sceneryScale) / 2 + y * sceneryScale)
    }
    func scenery(_ points: [(Double, Double)], alpha: Double, upTo length: Double = .infinity) {
        var left = length
        for (a, b) in zip(points, points.dropFirst()) where left > 0 {
            let span = hypot(b.0 - a.0, b.1 - a.1), part = min(1, left / span)
            left -= span
            let (x1, y1) = sceneryPoint(a.0, a.1), (x2, y2) = sceneryPoint(a.0 + (b.0 - a.0) * part, a.1 + (b.1 - a.1) * part)
            marks.append(.line(x1: x1, y1: y1, x2: x2, y2: y2, alpha: alpha * fadeL((x1 + x2) / 2), width: 1.5))
        }
    }

    switch kind {
    case "command", "commandWatch", "grep":
        let enter = kind == "command" ? 0.25 : 0
        if kind == "command", elapsed >= enter, elapsed < enter + 0.26 {
            let u = (elapsed - enter) / 0.26
            marks.append(.rect(x: inSlot ? ax : 0, y: 0, width: inSlot ? aw : width, height: height, alpha: 0.14 * (u < 0.25 ? u / 0.25 : 1 - (u - 0.25) / 0.75), radius: 0))
        }
        if kind == "command" && elapsed < enter { break }
        let slide = kind == "command" ? (1 - smooth(ramp(elapsed - enter, 0, 0.22))) * ah : 0
        let duration = kind == "grep" ? 6.0 : kind == "commandWatch" ? 4.8 : 2.4
        let step = (cycle(max(0, elapsed - enter - (kind == "command" ? 0.22 : 0)), duration) * 8).rounded(.down)
        let lines = kind == "grep" ? codeLines : outputLines
        for i in 0..<16 {
            let y = ay + slide + Double(i) * 7 - step * 7 + 2
            segments(lines[i % 8], y: y, alpha: 0.26, match: kind == "grep" ? codeMatches[i % 8] : -1, vertical: true)
        }
    case "delegate":
        let u = cycle(elapsed, 1.6), mid = ay + ah / 2
        marks.append(.rect(x: ax, y: mid - 6, width: 12, height: 12, alpha: 0.85, radius: 3))
        marks.append(.frame(x: ax + aw - 12, y: mid - 6, width: 12, height: 12, alpha: 0.8, lineWidth: 1.5, radius: 3))
        let received = u >= 0.78 && u < 0.92 ? 1.0 : u >= 0.70 && u < 0.78 ? ramp(u, 0.70, 0.78) : u >= 0.92 ? 1 - ramp(u, 0.92, 1) : 0
        if received > 0 { marks.append(.rect(x: ax + aw - 10, y: mid - 4, width: 8, height: 8, alpha: 0.9 * received)) }
        let wireInset = min(18.0, aw * 0.24)
        let packetW = min(20.0, max(8.0, aw * 0.24))
        let start = ax + wireInset, wireEnd = max(start, ax + aw - wireInset)
        let span = max(0.0, wireEnd - start - packetW)
        marks.append(.line(x1: start, y1: mid, x2: wireEnd, y2: mid, alpha: 0.3, width: 1, dashed: true))
        let travel = smooth(ramp(u, 0, 0.7))
        let alpha = u < 0.1 ? u / 0.1 : u < 0.7 ? 1 : 0
        if alpha > 0 && wireEnd > start {
            marks.append(.rect(x: start + span * travel, y: mid - 3, width: min(packetW, wireEnd - start), height: 6, alpha: 0.85 * alpha, radius: 3))
        }
    case "skill":
        let current = Int(cycle(elapsed, 2.4) * 3)
        for (i, y) in centredRows(3, pitch: 9).enumerated() {
            marks.append(i == current ? .rect(x: ax, y: y - 0.5, width: 8, height: 8, alpha: 0.9) : .frame(x: ax, y: y - 0.5, width: 8, height: 8, alpha: 0.5, lineWidth: 1))
            marks.append(.rect(x: ax + 13, y: y + 2, width: (aw - 13) * [0.6, 0.75, 0.5][i], height: 3, alpha: i == current ? 0.75 : 0.26))
        }
    case "schedule":
        let u = cycle(elapsed, 2.4), base = ay + ah - 4
        marks.append(.line(x1: ax, y1: base, x2: ax + aw, y2: base, alpha: 0.6, width: 1.5))
        for x in stride(from: ax, to: ax + aw, by: 12) { marks.append(.rect(x: x, y: base - 5, width: 1, height: 5, alpha: 0.5, radius: 0)) }
        let x = ax + aw * (0.05 + 0.53 * smooth(ramp(u, 0, 0.45)))
        let bounce = u < 0.45 ? 0 : u < 0.52 ? -4 * ramp(u, 0.45, 0.52) : u < 0.60 ? -4 * (1 - ramp(u, 0.52, 0.60)) : 0
        marks.append(.rect(x: x + 2.5, y: base - 11, width: 2, height: 11, alpha: 0.9, radius: 0))
        marks.append(.dot(x: x + 3.5, y: base - 13 + bounce, radius: 3.5, alpha: 0.9))
    case "read":
        let u = cycle(elapsed, 2.4)
        for (i, y) in centredRows(3, pitch: 9).enumerated() {
            segments(outputLines[i], y: y + 2, alpha: 0.26)
            let grow = clamp01((u - Double(i) * 0.25) / 0.25)
            let fade = u > 0.85 ? 1 - ramp(u, 0.85, 1) : 1
            if grow > 0 { marks.append(.rect(x: ax, y: y, width: aw * grow, height: 7, alpha: 0.16 * fade * fadeL(ax + aw * grow / 2), radius: 0)) }
        }
    case "edit":
        let u = cycle(elapsed, 2.4), rows = centredRows(3, pitch: 9)
        segments([48], y: rows[0] + 2, alpha: 0.26)
        let old = u < 0.15 ? 1 : u < 0.35 ? 1 - 0.88 * ramp(u, 0.15, 0.35) : 0.12
        segments([70], y: rows[1] + 2, alpha: 0.3 * old)
        let typed = (ramp(u, 0.35, 0.80) * 10).rounded(.down) / 10
        let lineMax = max(0.0, aw - 4) * 0.78
        if typed > 0 { marks.append(.rect(x: ax, y: rows[2] + 2, width: lineMax * typed, height: 3, alpha: 0.7 * fadeL(ax + lineMax * 0.5))) }
        marks.append(.rect(x: ax + lineMax * typed + 2, y: rows[2] - 2, width: 2, height: 11, alpha: 0.95, radius: 0))
    case "browser":
        let u = cycle(elapsed, 1.8)
        let grow = u < 0.7 ? 0.85 * (1 - pow(1 - u / 0.7, 2)) : u < 0.9 ? 0.85 + 0.15 * ramp(u, 0.7, 0.9) : 1
        marks.append(.rect(x: 0, y: height - 3, width: width * grow, height: 3, alpha: 0.85 * (u > 0.9 ? 1 - ramp(u, 0.9, 1) : 1), radius: 0))
    case "image":
        // A line-drawn landscape paints itself: the ridge draws left to right, then the sun pops in.
        let u = cycle(elapsed, 2.4), fade = u > 0.88 ? 1 - ramp(u, 0.88, 1) : 1
        scenery(sceneryRidge, alpha: 0.95 * fade, upTo: 260 * smooth(ramp(u, 0, 0.62)))
        if u >= 0.58 {
            let grow = ramp(u, 0.58, 0.70), scale = u < 0.70 ? 1.25 * grow : 1.25 - 0.25 * ramp(u, 0.70, 0.76)
            let (x, y) = sceneryPoint(180, 9)
            marks.append(.ring(x: x, y: y, radius: 4 * sceneryScale * scale, alpha: 0.95 * grow * fade * fadeL(x), lineWidth: 1.5))
        }
    case "speech":
        for (amplitude, period, duration, alpha) in [(6.5, aw / 4, 1.2, 0.9), (4.0, aw / 2, 1.9, 0.4)] {
            let shift = cycle(elapsed, duration) * aw, mid = ay + ah / 2
            var previous: (Double, Double)?
            for x in stride(from: ax, through: ax + aw, by: 4) {
                let y = mid + amplitude * sin((x - ax + shift) / period * 2 * .pi)
                if let previous {
                    let edge = min(clamp01((x - ax) / (aw * 0.25)), clamp01((ax + aw - x) / (aw * 0.15)))
                    marks.append(.line(x1: previous.0, y1: previous.1, x2: x, y2: y, alpha: alpha * edge, width: 1.6))
                }
                previous = (x, y)
            }
        }
    case "message":
        let step = (cycle(elapsed, 3.0) * 6).rounded(.down)
        for i in 0..<12 {
            let bubble = chatBubbles[i % 6], y = ay + Double(i) * 7 - step * 7 + 3
            let w = bubble.width / 100 * aw, x = bubble.mine ? ax + aw - w : ax
            let a = (bubble.mine ? 0.6 : 0.26) * fadeV(y) * fadeL(x + w / 2)
            if y >= ay && y <= ay + ah - 4 && a > 0.01 { marks.append(.rect(x: x, y: y, width: w, height: 4, alpha: a, radius: 2)) }
        }
    case "tasks":
        let u = cycle(elapsed, 2.4)
        for (i, y) in centredRows(3, pitch: 9).enumerated() {
            marks.append(.frame(x: ax, y: y, width: 7, height: 7, alpha: 0.6, lineWidth: 1.5))
            let on = ramp(u, 0.10 + Double(i) * 0.18, 0.18 + Double(i) * 0.18) * (u > 0.88 ? 1 - ramp(u, 0.88, 1) : 1)
            if on > 0 { marks.append(.rect(x: ax + 3.5 - 2.5 * on, y: y + 3.5 - 2.5 * on, width: 5 * on, height: 5 * on, alpha: 0.95, radius: 0)) }
            marks.append(.rect(x: ax + 13, y: y + 2, width: (aw - 13) * [0.62, 0.48, 0.7][i], height: 3, alpha: 0.26))
        }
    case "web":
        let u = cycle(elapsed, 3.6)
        let group = u < 0.06 ? u / 0.06 : u < 0.86 ? 1 : 1 - ramp(u, 0.86, 1)
        let drift = u < 0.86 ? 4 * (1 - smooth(ramp(u, 0, 0.86))) : -6 * smooth(ramp(u, 0.86, 1))
        let sx = aw / 160, sy = ah / 30
        for link in crawlLinks {
            let drawn = smooth(ramp(u, link.from, link.to))
            guard drawn > 0 else { continue }
            let length = hypot(link.x2 - link.x1, link.y2 - link.y1), part = min(1, 60 * drawn / length)
            marks.append(.line(x1: ax + drift + link.x1 * sx, y1: ay + link.y1 * sy,
                               x2: ax + drift + (link.x1 + (link.x2 - link.x1) * part) * sx, y2: ay + (link.y1 + (link.y2 - link.y1) * part) * sy,
                               alpha: 0.55 * group, width: 1.2))
        }
        for (i, node) in crawlNodes.enumerated() {
            let pop = ramp(u, node.from, node.to)
            guard pop > 0 else { continue }
            marks.append(.dot(x: ax + drift + node.x * sx, y: ay + node.y * sy, radius: node.r * easeOutBack(pop), alpha: (i == 0 ? 0.95 : 0.8) * group))
        }
    case "recall":
        for (row, y) in centredRows(3, pitch: 9).enumerated() {
            var x = ax
            for (index, w) in recallLines[row].enumerated() {
                let delay = Double(row * 3 + index) * 0.37
                let t = cycle(elapsed + delay, 2.2)
                let glow = t < 0.45 ? smooth(t / 0.45) : t < 0.55 ? 1 : 1 - smooth(ramp(t, 0.55, 1))
                let wpx = w / 100 * aw
                marks.append(.rect(x: x, y: y + 2, width: wpx, height: 3, alpha: 0.85 * (0.26 + 0.74 * glow) * fadeL(x + wpx / 2)))
                x += wpx + 5
            }
        }
    case "vision":
        // Corner brackets close in on one part of the landscape after another; the part being looked at brightens.
        let u = cycle(elapsed, 2.4), (sunX, sunY) = sceneryPoint(180, 9)
        scenery(sceneryRidge, alpha: 0.5)
        marks.append(.ring(x: sunX, y: sunY, radius: 4 * sceneryScale, alpha: 0.5 * fadeL(sunX), lineWidth: 1.5))
        for (index, part) in sceneryParts.enumerated() {
            let focus = keyframes(u, sceneryFocus[index])
            guard focus > 0.01 else { continue }
            if part.isEmpty { marks.append(.ring(x: sunX, y: sunY, radius: 4 * sceneryScale, alpha: 0.95 * focus * fadeL(sunX), lineWidth: 1.5)) }
            else { scenery(part, alpha: 0.95 * focus) }
        }
        let legs: [(Double, Double)] = [(0.20, 0.33), (0.53, 0.66), (0.86, 1.0)]
        var box = sceneryTargets[0]
        for (i, leg) in legs.enumerated() where u >= leg.0 {
            let t = smooth(ramp(u, leg.0, leg.1)), from = sceneryTargets[i], to = sceneryTargets[(i + 1) % 3]
            box = (from.x + (to.x - from.x) * t, from.y + (to.y - from.y) * t, from.w + (to.w - from.w) * t, from.h + (to.h - from.h) * t)
        }
        for (cx, cy, dx, dy) in [(box.x, box.y, 1.0, 1.0), (box.x + box.w, box.y, -1.0, 1.0), (box.x + box.w, box.y + box.h, -1.0, -1.0), (box.x, box.y + box.h, 1.0, -1.0)] {
            let (x, y) = sceneryPoint(cx, cy), (hx, _) = sceneryPoint(cx + 5 * dx, cy), (_, vy) = sceneryPoint(cx, cy + 4 * dy)
            marks.append(.line(x1: x, y1: y, x2: hx, y2: y, alpha: 0.95, width: 1.5))
            marks.append(.line(x1: x, y1: y, x2: x, y2: vy, alpha: 0.95, width: 1.5))
        }
    case "list":
        let current = Int(cycle(elapsed, 1.8) * 3), rows = centredRows(3, pitch: 9)
        for (i, y) in rows.enumerated() { segments(outputLines[i + 2], y: y + 2, alpha: 0.26) }
        marks.append(.rect(x: ax, y: rows[current], width: aw, height: 7, alpha: 0.16, radius: 2))
        marks.append(.rect(x: ax, y: rows[current], width: 3, height: 7, alpha: 0.85, radius: 0))
    default:
        // Generic: desktop's soft sweep, two widths wide and tiled.
        let u = cycle(elapsed, 1.4), span = width * 2
        for center in [u * span, u * span - span] {
            marks.append(.band(x: center - width, y: 0, width: span, height: height, stops: [0, 0.35, 0.5, 0.65, 1], alphas: [0, 0.06, 0.15, 0.06, 0]))
        }
    }
    return marks
}
