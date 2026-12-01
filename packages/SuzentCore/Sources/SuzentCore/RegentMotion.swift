import Foundation

/// What the home Regent is acting out, most urgent first: working outranks waiting, which outranks unread.
public enum RegentActivity: Sendable, Equatable {
    case idle, working, waiting, unread

    public init(working: Bool, waiting: Bool, unread: Bool) {
        self = working ? .working : waiting ? .waiting : unread ? .unread : .idle
    }
}

/// The ways Regent looks busy while it coordinates, played in turn.
public enum RegentWorkAct: Sendable, Equatable, CaseIterable {
    /// Looks left, centre and right with a small nod at each, checking on every project.
    case rollCall
    /// Turns the whole head slowly to one side, holds, then to the other.
    case patrol
    /// Dips quickly and steadily, like stamping approvals.
    case stamp
    /// Looks down at the list and reads a row left to right, nodding at its end.
    case review

    /// Each act runs whole loops so it hands over at a calm moment.
    var duration: Double {
        switch self {
        case .rollCall: 7.8
        case .patrol: 6
        case .stamp: 5
        case .review: 5.2
        }
    }
}

/// Where the head is aiming, in the mark's 24×36 units. Rotation is degrees, clockwise, about the head's bottom
/// centre (12, 36); `dy` moves the head down; the gaze moves both eyes.
public struct RegentHeadPose: Sendable, Equatable {
    public var rotation = 0.0, dy = 0.0, gazeX = 0.0, gazeY = 0.0

    public init(rotation: Double = 0, dy: Double = 0, gazeX: Double = 0, gazeY: Double = 0) {
        (self.rotation, self.dy, self.gazeX, self.gazeY) = (rotation, dy, gazeX, gazeY)
    }

    public static let rest = RegentHeadPose()

    public func mixed(to other: RegentHeadPose, _ amount: Double) -> RegentHeadPose {
        func mix(_ a: Double, _ b: Double) -> Double { a + (b - a) * amount }
        return RegentHeadPose(rotation: mix(rotation, other.rotation), dy: mix(dy, other.dy),
                              gazeX: mix(gazeX, other.gazeX), gazeY: mix(gazeY, other.gazeY))
    }
}

private func clamped(_ value: Double) -> Double { min(1, max(0, value)) }
private func smooth(_ value: Double) -> Double { let v = clamped(value); return v * v * (3 - 2 * v) }
private func easeInOut(_ value: Double) -> Double {
    let v = clamped(value)
    return v < 0.5 ? 4 * v * v * v : 1 - pow(-2 * v + 2, 3) / 2
}
private func span(_ t: Double, _ from: Double, _ to: Double) -> Double { clamped((t - from) / (to - from)) }
private func bump(_ t: Double, _ from: Double, _ to: Double) -> Double { t > from && t < to ? sin(span(t, from, to) * .pi) : 0 }
private func wrap(_ t: Double, _ period: Double) -> Double { let r = t.truncatingRemainder(dividingBy: period); return r < 0 ? r + period : r }

/// Two slow, unrelated sines: a drift that never visibly repeats, like the chat bot's idle sway at half the size.
private func drift(_ t: Double, _ scale: Double) -> Double { scale * (sin(0.5 * t) + 0.4 * sin(0.17 * t)) }

/// Which working act plays at `seconds`, and how far into it.
public func regentWorkAct(at seconds: Double) -> (act: RegentWorkAct, elapsed: Double) {
    let acts = RegentWorkAct.allCases
    var local = wrap(seconds, acts.reduce(0) { $0 + $1.duration })
    for act in acts {
        if local < act.duration { return (act, local) }
        local -= act.duration
    }
    return (acts[0], 0)
}

private func workPose(_ act: RegentWorkAct, _ t: Double) -> RegentHeadPose {
    var pose = RegentHeadPose(rotation: drift(t, 0.5))
    switch act {
    case .rollCall:
        let spots = [-1.5, 0, 1.5], local = wrap(t, 3.9)
        let index = Int(local / 1.3) % 3, beat = local.truncatingRemainder(dividingBy: 1.3)
        let previous = spots[(index + 2) % 3]
        pose.gazeX = previous + (spots[index] - previous) * easeInOut(span(beat, 0, 0.25))
        pose.gazeY = 0.3
        let nod = bump(beat, 0.5, 0.85)
        pose.rotation += pose.gazeX * 1.2 + nod * 1.2
        pose.dy = nod * 1.4
    case .patrol:
        let local = wrap(t, 6)
        let side = easeInOut(span(local, 0.2, 1.1)) * (1 - easeInOut(span(local, 2.6, 3.5)))
            - easeInOut(span(local, 3.5, 4.4)) * (1 - easeInOut(span(local, 5.6, 6)))
        pose.rotation -= 9 * side
        pose.gazeX = -1.7 * side
        pose.gazeY = -0.2
    case .stamp:
        let local = wrap(t, 1.25)
        let down = local < 0.12 ? smooth(local / 0.12) : local < 0.2 ? 1 : 1 - smooth(span(local, 0.2, 0.6))
        pose.dy = down * 2.4
        pose.rotation += down * 1.5
        pose.gazeY = 1.1
    case .review:
        let local = wrap(t, 2.6)
        let nod = bump(local, 1.95, 2.45)
        pose.gazeX = -1.3 + 2.6 * easeInOut(span(local, 0.1, 1.8))
        pose.gazeY = 1.5
        pose.rotation += pose.gazeX * 0.5 + nod * 1.2
        pose.dy = nod * 1.3
    }
    return pose
}

/// Where the head aims for `activity` at `seconds`. Working acts hand over to each other through a blend.
public func regentHeadPose(_ activity: RegentActivity, seconds t: Double) -> RegentHeadPose {
    switch activity {
    case .idle:
        let local = wrap(t, 12)
        let left = easeInOut(span(local, 2, 2.4)) * (1 - easeInOut(span(local, 4.2, 4.6)))
        let right = easeInOut(span(local, 6.5, 6.9)) * (1 - easeInOut(span(local, 7.8, 8.2)))
        // Tilting too far lets the crown slide; straightening up afterwards brings it back.
        let over = easeInOut(span(local, 9.4, 9.9)) * (1 - easeInOut(span(local, 10.6, 11.2)))
        return RegentHeadPose(rotation: drift(t, 0.6) - 5 * left + 4 * right + 11 * over,
                              gazeX: -1.5 * left + 1.4 * right + 0.9 * over, gazeY: -0.4 * over)
    case .working:
        let (act, elapsed) = regentWorkAct(at: t)
        let pose = workPose(act, t)
        guard elapsed < regentBlendDuration else { return pose }
        let acts = RegentWorkAct.allCases
        let previous = acts[(acts.firstIndex(of: act)! + acts.count - 1) % acts.count]
        return workPose(previous, t).mixed(to: pose, easeInOut(elapsed / regentBlendDuration))
    case .waiting:
        let local = wrap(t, 3.6)
        let nod = bump(local, 2, 2.35) + bump(local, 2.45, 2.8)
        return RegentHeadPose(rotation: drift(t, 0.6) + nod * 2, dy: nod * 2.2, gazeY: -0.2)
    case .unread:
        let local = wrap(t, 6.5)
        let look = easeInOut(span(local, 3, 3.4)) * (1 - easeInOut(span(local, 5.2, 5.7)))
        let tilt = easeInOut(span(local, 3.2, 3.7)) * (1 - easeInOut(span(local, 4.9, 5.5)))
        return RegentHeadPose(rotation: drift(t, 0.6) + 12 * tilt, gazeX: 1.6 * look, gazeY: -1.2 * look)
    }
}

/// Seconds a change of state, or of working act, takes to blend.
public let regentBlendDuration = 0.6

/// Blinks at uneven gaps, closing, holding, then opening a touch past round before settling, with one double blink.
public func regentBlink(seconds: Double) -> Double {
    let local = wrap(seconds, 14.5)
    for start in [0.4, 3.9, 4.25, 8.6, 12.1] {
        let elapsed = local - start
        if elapsed >= 0 && elapsed < 0.07 { return 0.05 }
        if elapsed >= 0.07 && elapsed < 0.15 { return 0.05 + 1.03 * smooth((elapsed - 0.07) / 0.08) }
        if elapsed >= 0.15 && elapsed < 0.3 { return 1.08 - 0.08 * smooth((elapsed - 0.15) / 0.15) }
    }
    return 1
}

/// Desktop's regentGemPulse: the gem eases from plain to brand yellow and back every 1.6s while something waits.
public func regentGemPulse(seconds: Double) -> Double { 0.5 - 0.5 * cos(wrap(seconds, 1.6) / 1.6 * 2 * .pi) }

/// One drawn frame of the home Regent, in the mark's 24×36 units.
public struct RegentFrame: Sendable, Equatable {
    public var head = RegentHeadPose.rest
    public var blink = 1.0
    /// The crown's drop relative to its seat (negative is up, in the air), its tilt, and its slide along the head.
    public var crownY = 0.0, crownRotation = 0.0, crownSlide = 0.0
    /// 0 at rest, up to about 0.3 as head and crown flatten on a landing.
    public var squash = 0.0
    /// How yellow the gem is now: 0 plain, 1 the brand yellow it pulses to while something waits on you.
    public var gemYellow = 0.0
    public var badgeRotation = 0.0

    public init() {}
}

/// Geometry the engine collides against, shared with the views that draw it.
public enum RegentGeometry {
    /// Unread badge centre and half size (the 20pt badge on the 40pt home mark); the crown stops against its left edge.
    public static let badgeCenter = (x: 28.5, y: 14.0)
    public static let badgeHalf = 6.0
    /// The crown's right edge at rest, so the engine knows where the badge is touched.
    public static let crownRight = 19.92
    static let slideLimit = 5.0
}

/// The home Regent's motion: the head aims at its state's pose, blended over changes, and the crown is a body that
/// rests on the head under gravity, swings with its tilt, slides when it leans, and lands with a squash.
/// Call `frame` with a steadily increasing clock; it advances the physics since the previous call.
public final class RegentEngine {
    private struct Spring {
        var x = 0.0, v = 0.0
        mutating func step(toward target: Double, stiffness: Double, damping: Double, _ dt: Double) {
            v += (stiffness * (target - x) - damping * v) * dt
            x += v * dt
        }
    }

    private var activity = RegentActivity.idle
    private var blendFrom = RegentHeadPose.rest
    private var changedAt: Double?
    private var lastTime: Double?
    private var lastHead = RegentHeadPose.rest
    private var crownY = 0.0, crownVelocity = 0.0
    private var tilt = Spring(), slide = Spring(), squash = Spring(), badge = Spring()
    private var tint = 0.0
    private var pendingToss = false
    private var restPending = false

    public init() {}

    /// Flick the crown up; it flies and lands on its own.
    public func toss() { pendingToss = true }

    /// Start the next frame at rest, as when the stage comes back on screen.
    public func rest() { restPending = true }

    public func frame(_ next: RegentActivity, at seconds: Double, reduced: Bool, badge hasBadge: Bool) -> RegentFrame {
        if next != activity {
            blendFrom = lastHead
            changedAt = seconds
            activity = next
        }
        let tintTarget = activity == .waiting ? 1.0 : 0.0
        // Back from a pause (another screen, the background): start at rest rather than replay a stale toss.
        if restPending || lastTime.map({ seconds - $0 > 0.5 }) == true { settle(at: seconds) }
        guard !reduced else {
            lastTime = seconds
            tint = tintTarget
            var frame = RegentFrame()
            frame.gemYellow = tint
            return frame
        }
        let elapsed = min(max(seconds - (lastTime ?? seconds), 0), 0.05)
        lastTime = seconds
        let steps = 4, dt = elapsed / Double(steps)
        var head = lastHead
        for index in 1...steps {
            let time = seconds - elapsed + dt * Double(index)
            head = pose(at: time)
            if dt > 0 { step(head, dt, hasBadge) }
        }
        tint += (tintTarget - tint) * min(1, elapsed * 6)
        var frame = RegentFrame()
        frame.head = head
        frame.blink = regentBlink(seconds: seconds)
        frame.crownY = crownY - head.dy
        frame.crownRotation = tilt.x
        frame.crownSlide = slide.x
        frame.squash = max(0, -squash.x / 60)
        frame.gemYellow = tint * regentGemPulse(seconds: seconds)
        frame.badgeRotation = badge.x * 0.6
        return frame
    }

    private func settle(at time: Double) {
        let head = regentHeadPose(activity, seconds: time)
        lastHead = head
        changedAt = nil
        crownY = head.dy
        crownVelocity = 0
        tilt = Spring(x: head.rotation)
        slide = Spring()
        squash = Spring()
        badge = Spring()
        pendingToss = false
        restPending = false
        lastTime = time
        tint = activity == .waiting ? 1 : 0
    }

    private func pose(at time: Double) -> RegentHeadPose {
        let target = regentHeadPose(activity, seconds: time)
        guard let changedAt, time - changedAt < regentBlendDuration else { return target }
        return blendFrom.mixed(to: target, easeInOut((time - changedAt) / regentBlendDuration))
    }

    private func step(_ head: RegentHeadPose, _ dt: Double, _ hasBadge: Bool) {
        let headVelocity = (head.dy - lastHead.dy) / dt
        lastHead = head
        if pendingToss {
            pendingToss = false
            crownVelocity = -42
            squash.v += 40
        }
        crownVelocity += 140 * dt
        crownY += crownVelocity * dt
        if crownY >= head.dy {
            if crownVelocity - headVelocity > 6 { squash.v -= (crownVelocity - headVelocity) * 1.6 }
            crownY = head.dy
            crownVelocity = headVelocity + (headVelocity - crownVelocity) * 0.15
        }
        tilt.step(toward: head.rotation, stiffness: 140, damping: 13, dt)
        let level = abs(head.rotation) < 4
        slide.v += (sin(tilt.x * .pi / 180) * 60 - 6 * slide.v - (level ? 45 * slide.x : 0)) * dt
        slide.x += slide.v * dt
        let badgeLeft = RegentGeometry.badgeCenter.x - RegentGeometry.badgeHalf - RegentGeometry.crownRight
        let right = hasBadge ? min(RegentGeometry.slideLimit, badgeLeft) : RegentGeometry.slideLimit
        if slide.x > right {
            if hasBadge && right < RegentGeometry.slideLimit && slide.v > 1 { badge.v += slide.v * 40 }
            slide.x = right
            slide.v = -slide.v * 0.25
        }
        if slide.x < -RegentGeometry.slideLimit {
            slide.x = -RegentGeometry.slideLimit
            slide.v = -slide.v * 0.25
        }
        squash.step(toward: 0, stiffness: 320, damping: 16, dt)
        badge.step(toward: 0, stiffness: 180, damping: 6, dt)
    }
}
