import SwiftUI
import SuzentCore

private let crownCurve = UnitCurve.bezier(startControlPoint: UnitPoint(x: 0.22, y: 1), endControlPoint: UnitPoint(x: 0.36, y: 1))
private let headStops = [0, 0.26, 0.58, 0.8, 1.0]
private let crownStops = [0, 0.28, 0.58, 0.8, 1.0]
private let crownDuration = 0.62
private let glintDelay = 0.22
private let glintDuration = 0.65

private func keyframe(_ progress: Double, _ stops: [Double], _ values: [Double]) -> Double {
    guard let next = stops.indices.dropFirst().first(where: { progress <= stops[$0] }) else { return values[values.count - 1] }
    let local = (progress - stops[next - 1]) / (stops[next] - stops[next - 1])
    return values[next - 1] + (values[next] - values[next - 1]) * crownCurve.value(at: local)
}

/// Desktop's sidebar coronation (regentMark*Crown in styles.css), in this mark's 24×36 units.
private struct CrownPose {
    var headY = 0.0, headScaleX = 1.0, headScaleY = 1.0, eyesY = 0.0, eyesScaleY = 1.0
    var crownOpacity = 1.0, crownY = 0.0, crownScaleX = 1.0, crownScaleY = 1.0, crownRotation = 0.0, glint = 0.0

    // This mark's circlet floats 1 unit higher above the head than desktop's, so it travels 1 unit further.
    static let rest = CrownPose(headY: -1, crownOpacity: 0, crownY: -5, crownScaleX: 0.72, crownScaleY: 0.72, crownRotation: -10)

    static func at(_ elapsed: Double, eyes: Bool) -> CrownPose {
        let p = min(max(elapsed / crownDuration, 0), 1)
        let g = min(max((elapsed - glintDelay) / glintDuration, 0), 1)
        return CrownPose(
            headY: keyframe(p, headStops, [-1, -2.4, 1.4, -0.2, 0.4]),
            headScaleX: keyframe(p, headStops, [1, 0.95, 0.89, 0.85, 0.86]),
            headScaleY: keyframe(p, headStops, [1, 1.03, 0.81, 0.87, 0.86]),
            eyesY: eyes ? keyframe(p, crownStops, [0, -2.2, 0.6, -0.5, 0]) : 0,
            eyesScaleY: eyes ? keyframe(p, crownStops, [1, 1.08, 0.22, 1.04, 1]) : 1,
            crownOpacity: keyframe(p, crownStops, [0, 1, 1, 1, 1]),
            crownY: keyframe(p, crownStops, [-6, 1.4, 7.1, 5, 5.7]),
            crownScaleX: keyframe(p, crownStops, [0.72, 0.92, 0.92, 0.88, 0.88]),
            crownScaleY: keyframe(p, crownStops, [0.72, 0.92, 0.85, 0.88, 0.88]),
            crownRotation: keyframe(p, crownStops, [-12, 5, -1.5, 0.6, 0]),
            glint: g < 0.45 ? UnitCurve.easeOut.value(at: g / 0.45) : 1 - UnitCurve.easeOut.value(at: (g - 0.45) / 0.55))
    }

    func toward(_ target: CrownPose, _ amount: Double) -> CrownPose {
        func mix(_ from: Double, _ to: Double) -> Double { from + (to - from) * amount }
        return CrownPose(headY: mix(headY, target.headY), headScaleX: mix(headScaleX, target.headScaleX), headScaleY: mix(headScaleY, target.headScaleY),
                         eyesY: mix(eyesY, target.eyesY), eyesScaleY: mix(eyesScaleY, target.eyesScaleY), crownOpacity: mix(crownOpacity, target.crownOpacity),
                         crownY: mix(crownY, target.crownY), crownScaleX: mix(crownScaleX, target.crownScaleX), crownScaleY: mix(crownScaleY, target.crownScaleY),
                         crownRotation: mix(crownRotation, target.crownRotation), glint: mix(glint, target.glint))
    }
}

/// Where a press-driven coronation stands: crowning from the press, or easing back to the bare head after it.
private struct CrownClock {
    var crownedAt: Date?
    var releasedAt: Date?
    var releasedPose = CrownPose.rest

    func pose(at now: Date, eyes: Bool, reduced: Bool) -> CrownPose {
        if reduced { return crownedAt == nil ? .rest : .at(crownDuration, eyes: false) }
        if let crownedAt { return .at(now.timeIntervalSince(crownedAt), eyes: eyes) }
        guard let releasedAt else { return .rest }
        return releasedPose.toward(.rest, UnitCurve.easeOut.value(at: min(now.timeIntervalSince(releasedAt) / 0.26, 1)))
    }

    mutating func crown(at now: Date) {
        crownedAt = now
        releasedAt = nil
    }

    mutating func release(at now: Date, eyes: Bool) {
        guard let started = crownedAt else { return }
        releasedPose = .at(now.timeIntervalSince(started), eyes: eyes)
        crownedAt = nil
        releasedAt = now
    }
}

/// `coronation` nil keeps the circlet on. Otherwise the mark rests as the plain Suzent head, like the desktop
/// sidebar row, and true plays desktop's hover coronation (a phone has no hover, so callers pass the press).
struct RegentMark: View {
    var working = false
    var waiting = false
    var size: CGFloat = 32
    var lastMessageAt: String?
    var coronation: Bool?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var nod = false
    @State private var clock = CrownClock()
    @State private var crownMoving = false

    private func pose(at now: Date) -> CrownPose {
        coronation == nil ? CrownPose() : clock.pose(at: now, eyes: !working, reduced: reduceMotion)
    }

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 30, paused: reduceMotion || scenePhase != .active || (!working && !waiting && !crownMoving))) { context in
            let t = reduceMotion ? 0 : context.date.timeIntervalSinceReferenceDate
            let pose = pose(at: context.date)
            let lift = working && !reduceMotion ? (1 + sin(t * 2)) * pose.crownOpacity : 0
            let scan = working && !reduceMotion ? sin(t * 2) * 1.2 : 0
            Canvas { context, canvas in
                context.scaleBy(x: canvas.width / 24, y: canvas.height / 36)
                let ink = Color.suzentText
                let eyes = Color.suzentBackground
                var head = context
                head.translateBy(x: 12, y: 36 + pose.headY)
                head.scaleBy(x: pose.headScaleX, y: pose.headScaleY)
                head.translateBy(x: -12, y: -36)
                head.fill(Path(roundedRect: CGRect(x: 0, y: 12, width: 24, height: 24), cornerRadius: 4), with: .color(ink))
                var eyeContext = head
                eyeContext.translateBy(x: 12, y: 22.5 + pose.eyesY)
                eyeContext.scaleBy(x: 1, y: pose.eyesScaleY)
                eyeContext.translateBy(x: -12, y: -22.5)
                for x in [5.0, 14.0] {
                    eyeContext.fill(Path(roundedRect: CGRect(x: x + scan, y: 20, width: 5, height: 5), cornerRadius: 1.5), with: .color(eyes))
                }
                guard pose.crownOpacity > 0 else { return }
                var crownContext = context
                crownContext.opacity = pose.crownOpacity
                crownContext.translateBy(x: 12, y: 9.8 + pose.crownY - lift)
                crownContext.scaleBy(x: pose.crownScaleX, y: pose.crownScaleY)
                crownContext.rotate(by: .degrees(pose.crownRotation))
                crownContext.translateBy(x: -12, y: -9.8)
                var crown = Path()
                crown.move(to: CGPoint(x: 3, y: 5))
                crown.addQuadCurve(to: CGPoint(x: 21, y: 5), control: CGPoint(x: 12, y: 1.4))
                crown.addLine(to: CGPoint(x: 21, y: 8))
                crown.addQuadCurve(to: CGPoint(x: 3, y: 8), control: CGPoint(x: 12, y: 11.6))
                crown.closeSubpath()
                crownContext.fill(crown, with: .color(ink))
                var gem = Path()
                gem.move(to: CGPoint(x: 12, y: 5))
                gem.addLine(to: CGPoint(x: 14.4, y: 7.4))
                gem.addLine(to: CGPoint(x: 12, y: 9.8))
                gem.addLine(to: CGPoint(x: 9.6, y: 7.4))
                gem.closeSubpath()
                crownContext.fill(gem, with: .color(eyes))
                if waiting && !working {
                    crownContext.fill(gem, with: .color(Color.suzentYellow.opacity(reduceMotion ? 1 : regentGemPulse(seconds: t))))
                }
                if !waiting && pose.glint > 0 {
                    crownContext.fill(gem, with: .color(Color.suzentYellow.opacity(pose.glint)))
                }
            }
            .rotation3DEffect(.degrees(working && !reduceMotion ? sin(t * 1.4) * 12 : 0), axis: (x: 0, y: 1, z: 0))
        }
        .frame(width: size, height: size * 1.5)
        .rotationEffect(.degrees(nod ? -7 : 0))
        .onChange(of: lastMessageAt) { old, new in
            guard old != nil, new != nil, !reduceMotion else { return }
            withAnimation(.easeInOut(duration: 0.18).repeatCount(2, autoreverses: true)) { nod = true }
        }
        .task(id: lastMessageAt) {
            try? await Task.sleep(for: .milliseconds(750))
            nod = false
        }
        .task(id: coronation) {
            if coronation == true {
                clock.crown(at: Date())
            } else if clock.crownedAt != nil {
                clock.release(at: Date(), eyes: !working)
            } else { return }
            crownMoving = true
            try? await Task.sleep(for: .seconds(glintDelay + glintDuration))
            crownMoving = false
        }
        .accessibilityHidden(true)
    }
}

/// The Regent chat's title: the live, crowned Regent from the home page beside its name and status.
struct RegentIdentity: View {
    var working = false
    var waiting = 0
    var running = 0
    var hasBlockingWait = false

    var body: some View {
        HStack(spacing: 6) {
            // The stage's top margin is room for a tossed crown; the bar has none to spare.
            RegentStage(activity: RegentActivity(working: working, waiting: waiting > 0, unread: false), crowned: true, size: 30)
                .frame(height: 40, alignment: .bottom).clipped()
            VStack(alignment: .leading, spacing: 2) {
                Text("Regent").suzentFont(PresentationTokens.typeControl, weight: .bold)
                RegentStatusLine(working: working, waiting: waiting, running: running, hasBlockingWait: hasBlockingWait)
            }
        }.foregroundStyle(Color.suzentText)
    }
}

/// The home list's Regent entry: one quiet row with the live mark, its name and age, and either the unread message or
/// its status, so the chats below get the screen.
struct RegentHero: View {
    var working = false
    var waiting = 0
    var running = 0
    var hasBlockingWait = false
    var unread = 0
    var lastMessage: String?
    var lastMessageAt: String?
    var coronation: Bool?

    private var previewText: String? {
        guard let raw = lastMessage else { return nil }
        let preview = regentPreview(raw)
        return preview.isEmpty ? nil : preview
    }

    private var stamp: String? {
        lastMessageAt.flatMap(suzentParseDate).map(mailboxRelativeStamp)
    }

    var body: some View {
        HStack(spacing: 10) {
            // As in the chat title, the stage's top margin is room for a tossed crown the row has no height for.
            RegentStage(activity: RegentActivity(working: working, waiting: waiting > 0, unread: unread > 0),
                        unread: unread, pressed: coronation == true, size: 30)
                .frame(height: 48, alignment: .bottom).clipped()
            VStack(alignment: .leading, spacing: 2) {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text("Regent").suzentFont(16, weight: .bold)
                    if let stamp {
                        Text(stamp).suzentFont(PresentationTokens.typeMeta).monospacedDigit()
                            .foregroundStyle(Color.suzentMuted)
                    }
                }
                if unread > 0, let previewText {
                    Text(previewText).suzentFont(PresentationTokens.typeLabel)
                        .lineLimit(1).truncationMode(.tail)
                } else {
                    RegentStatusLine(working: working, waiting: waiting, running: running, hasBlockingWait: hasBlockingWait)
                }
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right").font(.system(size: 12, weight: .semibold)).foregroundStyle(Color.suzentMuted)
                .accessibilityHidden(true)
        }
        .padding(.leading, 8).padding(.trailing, 12).padding(.vertical, 6)
        .overlay(RoundedRectangle(cornerRadius: MobileRadius.card).stroke(Color.suzentLine, lineWidth: 1))
        .foregroundStyle(Color.suzentText)
    }
}

/// Regent's one-line status with exact counts, matching desktop's FocalAgentCard and RegentHeader.
struct RegentStatusLine: View {
    var working = false
    var waiting = 0
    var running = 0
    var hasBlockingWait = false

    private var summary: String {
        var parts: [String] = []
        if working { parts.append(String(localized: "Regent is working")) }
        if waiting > 0 { parts.append(String(format: String(localized: "%lld waiting"), waiting)) }
        if running > 0 { parts.append(String(format: String(localized: "%lld running"), running)) }
        return parts.isEmpty ? String(localized: "All clear") : parts.joined(separator: " · ")
    }

    var body: some View {
        HStack(spacing: 6) {
            if working {
                ChatStatusMark(kind: "running")
            } else if waiting > 0 {
                ChatStatusMark(kind: hasBlockingWait ? "approval" : "reply")
            } else if running > 0 {
                ChatStatusMark(kind: "running")
            }
            Text(summary).lineLimit(1).truncationMode(.tail)
        }
        .suzentFont(PresentationTokens.typeLabel).foregroundStyle(Color.suzentMuted)
    }
}

/// The home Regent acting out its state: the shared `RegentEngine` aims the head and simulates the crown, which only
/// moves because the head does. It rests as the bare Suzent head and a press crowns it, like desktop's sidebar row on
/// hover; a quick tap still plays the whole coronation. The unread badge sits where the crown can bump it.
struct RegentStage: View {
    let activity: RegentActivity
    var unread = 0
    var pressed = false
    /// Always wears the crown, as in Regent's own chat, instead of earning it with a press.
    var crowned = false
    var size: CGFloat = 40
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var engine = RegentEngine()
    @State private var clock = CrownClock()
    private static let margin = 6.0

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 60, paused: reduceMotion || scenePhase != .active)) { context in
            // The wall clock, not the schedule date: a timeline coming back on screen can first replay a stale one.
            let now = Date()
            let frame = engine.frame(activity, at: now.timeIntervalSinceReferenceDate, reduced: reduceMotion, badge: unread > 0)
            let pose = crowned ? .at(glintDelay + glintDuration, eyes: false) : clock.pose(at: now, eyes: activity != .working, reduced: reduceMotion)
            // Margins round the 24×36 mark leave room for nods, a sliding crown and the badge without clipping.
            let unit = size / 24
            Canvas { canvas, _ in
                canvas.scaleBy(x: unit, y: unit)
                canvas.translateBy(x: Self.margin, y: 0)
                draw(frame, pose, in: &canvas)
            }
            .frame(width: (24 + Self.margin * 2) * unit, height: 40 * unit)
            .accessibilityHidden(true)
            .overlay(alignment: .topLeading) {
                if unread > 0 {
                    RegentUnreadBadge(count: unread, ring: Color.suzentBackground)
                        .rotationEffect(.degrees(frame.badgeRotation))
                        .position(x: (RegentGeometry.badgeCenter.x + Self.margin) * unit, y: RegentGeometry.badgeCenter.y * unit)
                }
            }
        }
        .task(id: pressed) {
            if pressed {
                clock.crown(at: Date())
            } else if let started = clock.crownedAt {
                let left = crownDuration - Date().timeIntervalSince(started)
                if left > 0 && !reduceMotion { try? await Task.sleep(for: .seconds(left)) }
                guard !Task.isCancelled else { return }
                clock.release(at: Date(), eyes: activity != .working)
            }
        }
        .onAppear { engine.rest() }
    }

    private func draw(_ frame: RegentFrame, _ pose: CrownPose, in canvas: inout GraphicsContext) {
        let ink = Color.suzentText, face = Color.suzentBackground
        let squash = frame.squash
        var head = canvas
        head.translateBy(x: 12, y: 36)
        head.rotate(by: .degrees(frame.head.rotation))
        head.translateBy(x: 0, y: frame.head.dy + pose.headY)
        head.scaleBy(x: pose.headScaleX * (1 + squash * 0.07), y: pose.headScaleY * (1 - squash * 0.08))
        head.translateBy(x: -12, y: -36)
        head.fill(Path(roundedRect: CGRect(x: 0, y: 12, width: 24, height: 24), cornerRadius: 4), with: .color(ink))
        var eyes = head
        eyes.translateBy(x: 12, y: 22.5 + pose.eyesY)
        eyes.scaleBy(x: 1, y: pose.eyesScaleY)
        eyes.translateBy(x: -12, y: -22.5)
        let eyeHeight = max(0.35, 5 * frame.blink)
        for x in [5.0, 14.0] {
            let eye = CGRect(x: x + frame.head.gazeX, y: 20 + frame.head.gazeY + (5 - eyeHeight) / 2, width: 5, height: eyeHeight)
            eyes.fill(Path(roundedRect: eye, cornerRadius: min(1.5, eyeHeight / 2)), with: .color(face))
        }
        guard pose.crownOpacity > 0 else { return }

        // The coronation pose ends where the engine's crown rests (y 15.5, scale 0.88), so it hands over seamlessly.
        var crown = canvas
        crown.opacity = pose.crownOpacity
        crown.translateBy(x: 12, y: 36)
        crown.rotate(by: .degrees(frame.crownRotation))
        crown.translateBy(x: frame.crownSlide, y: frame.head.dy + frame.crownY)
        crown.translateBy(x: 0, y: 15.5 - 36 + pose.crownY - 5.7)
        crown.scaleBy(x: pose.crownScaleX * (1 + squash * 0.1), y: pose.crownScaleY * (1 - squash * 0.22))
        crown.rotate(by: .degrees(frame.crownSlide * 1.6 + pose.crownRotation))
        crown.translateBy(x: -12, y: -9.8)
        var band = Path()
        band.move(to: CGPoint(x: 3, y: 5))
        band.addQuadCurve(to: CGPoint(x: 21, y: 5), control: CGPoint(x: 12, y: 1.4))
        band.addLine(to: CGPoint(x: 21, y: 8))
        band.addQuadCurve(to: CGPoint(x: 3, y: 8), control: CGPoint(x: 12, y: 11.6))
        band.closeSubpath()
        crown.fill(band, with: .color(ink))
        var gem = Path()
        gem.move(to: CGPoint(x: 12, y: 5))
        gem.addLine(to: CGPoint(x: 14.4, y: 7.4))
        gem.addLine(to: CGPoint(x: 12, y: 9.8))
        gem.addLine(to: CGPoint(x: 9.6, y: 7.4))
        gem.closeSubpath()
        crown.fill(gem, with: .color(face))
        let yellow = max(frame.gemYellow, activity == .waiting ? 0 : pose.glint)
        if yellow > 0 { crown.fill(gem, with: .color(Color.suzentYellow.opacity(yellow))) }
    }
}

/// Regent's unread count in the shared count style; `ring` separates it from the mark it is pinned to.
struct RegentUnreadBadge: View {
    let count: Int
    var ring: Color? = nil

    var body: some View {
        SuzentCountBadge(count: count, minSize: ring == nil ? 20 : 17, ring: ring)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(Text("\(count) unread messages"))
    }
}

struct RegentGreeting: View {
    var onQuickPrompt: ((String) -> Void)? = nil

    private var prompts: [String] {
        [
            String(localized: "What needs my attention right now?"),
            String(localized: "Summarize progress across active projects"),
            String(localized: "Check recent updates and notifications"),
        ]
    }

    var body: some View {
        VStack(spacing: 16) {
            RegentMark(size: 56)
            Text("Regent").suzentFont(PresentationTokens.typeSection, weight: .bold)
            Text("One conversation for all your projects. Ask what needs you, or hand me your next task.")
                .suzentFont(PresentationTokens.typeChat)
                .foregroundStyle(Color.suzentMuted).multilineTextAlignment(.center)
            if let onQuickPrompt {
                VStack(spacing: 8) {
                    ForEach(prompts, id: \.self) { prompt in
                        Button { onQuickPrompt(prompt) } label: {
                            HStack(spacing: 8) {
                                Text(prompt).suzentFont(PresentationTokens.typeCaption, weight: .medium)
                                    .foregroundStyle(Color.suzentText)
                                    .multilineTextAlignment(.leading)
                                Spacer(minLength: 0)
                                Image(systemName: "arrow.up.right").font(.system(size: 11, weight: .semibold))
                                    .foregroundStyle(Color.suzentMuted)
                            }
                            .padding(.horizontal, 12).padding(.vertical, 10)
                            .frame(maxWidth: .infinity, minHeight: 40, alignment: .leading)
                            .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
                            .overlay(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.top, 4)
            }
        }.frame(maxWidth: .infinity).padding(.vertical, 28)
    }
}

/// Three pulsing dots matching desktop's `.regent-typing` while Regent is thinking or streaming.
struct RegentTypingIndicator: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 24, paused: reduceMotion || scenePhase != .active)) { context in
            let t = reduceMotion ? 0 : context.date.timeIntervalSinceReferenceDate
            HStack(spacing: 4) {
                ForEach(0..<3, id: \.self) { index in
                    let phase = (t * 4.2 - Double(index) * 0.7).truncatingRemainder(dividingBy: .pi * 2)
                    let pulse = reduceMotion ? 0.65 : 0.3 + 0.7 * (0.5 + 0.5 * sin(phase))
                    Circle()
                        .fill(Color.suzentMuted)
                        .frame(width: 5, height: 5)
                        .opacity(pulse)
                }
            }
        }
        .accessibilityLabel(Text("Regent is thinking"))
    }
}

/// Plain button that reports its press, so a label can play desktop's hover animation on touch.
struct PressReportingButtonStyle: ButtonStyle {
    @Binding var pressed: Bool

    func makeBody(configuration: Configuration) -> some View {
        configuration.label.onChange(of: configuration.isPressed) { _, isPressed in pressed = isPressed }
    }
}
