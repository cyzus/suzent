import SwiftUI
import SuzentCore

enum HomeTab: Hashable, CaseIterable { case chats, inbox, files, settings }

/// Which conversation list fills the home sidebar.
enum HomeListMode: String { case recent, projects }

/// Compact-width home navigation: a floating capsule of icon-only tabs. It lives in the stack's root view,
/// so pushed pages cover it. The selected tab's block slides between tabs and its icon plays once. Dragging
/// along the bar carries the block under the finger, switching pages as it crosses each tab, and letting go
/// settles it on the nearest tab.
struct HomeTabBar: View {
    @Binding var selection: HomeTab
    var unread: Int = 0
    /// Where the block sits while a finger drags it, in tab widths from the first tab; nil when not dragging.
    @State private var dragged: CGFloat?
    @State private var width: CGFloat = 0
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private static let tabs = HomeTab.allCases
    private static let settle = Animation.spring(response: 0.32, dampingFraction: 0.82)

    private var hovered: HomeTab {
        guard let dragged else { return selection }
        return Self.tabs[Int(dragged.rounded())]
    }

    var body: some View {
        HStack(spacing: 0) {
            ForEach(Self.tabs, id: \.self) { item($0) }
        }
        .background(alignment: .leading) { block }
        .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { width = $0 }
        .highPriorityGesture(drag)
        // A tick each time the dragged block crosses onto another tab, but not on pickup or release.
        .suzentFeedback(trigger: dragged == nil ? nil : hovered) { old, new in old != nil && new != nil ? .selection : nil }
        .padding(.horizontal, 24).padding(.top, 6).padding(.bottom, 2)
        .frame(maxWidth: 440)
        .frame(maxWidth: .infinity)
        .background(Color.suzentBackground.ignoresSafeArea(edges: .bottom))
        .dynamicTypeSize(...DynamicTypeSize.accessibility2)
    }

    private var block: some View {
        let slot = width / CGFloat(Self.tabs.count)
        let position = dragged ?? CGFloat(Self.tabs.firstIndex(of: selection) ?? 0)
        return Capsule().fill(Color.suzentText.opacity(0.09))
            .frame(width: 64, height: 44)
            .scaleEffect(dragged == nil || reduceMotion ? 1 : 1.08)
            .offset(x: slot * position + (slot - 64) / 2)
    }

    private var drag: some Gesture {
        DragGesture(minimumDistance: 8)
            .onChanged { value in
                guard width > 0 else { return }
                let slot = width / CGFloat(Self.tabs.count)
                let position = min(max(value.location.x / slot - 0.5, 0), CGFloat(Self.tabs.count - 1))
                withAnimation(reduceMotion ? nil : .interactiveSpring(response: 0.18, dampingFraction: 0.86)) { dragged = position }
                // The page follows the block, so what is under the finger is already showing when it lets go.
                let under = Self.tabs[Int(position.rounded())]
                if under != selection { withAnimation(reduceMotion ? nil : Self.settle) { selection = under } }
            }
            .onEnded { _ in
                withAnimation(reduceMotion ? nil : Self.settle) { dragged = nil }
            }
    }

    private func item(_ tab: HomeTab) -> some View {
        let selected = selection == tab
        return Button {
            withAnimation(reduceMotion ? nil : Self.settle) { selection = tab }
        } label: {
            HomeTabIcon(tab: tab, selected: selected)
                .foregroundStyle(hovered == tab ? Color.suzentText : Color.suzentMuted)
                .overlay(alignment: .topTrailing) {
                    if tab == .inbox && unread > 0 { SuzentCountBadge(count: unread, ring: Color.suzentBackground).offset(x: 13.5, y: -7.5) }
                }
                .frame(width: 64, height: 44)
                .frame(maxWidth: .infinity, minHeight: 48)
                .contentShape(Rectangle())
        }.buttonStyle(TabPressStyle(reduceMotion: reduceMotion))
            .accessibilityLabel(tab.title)
            .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
    }
}

/// Presses the icon in slightly, so a tap registers before the tab's own motion plays.
private struct TabPressStyle: ButtonStyle {
    let reduceMotion: Bool
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed && !reduceMotion ? 0.9 : 1)
            .animation(.spring(response: 0.25, dampingFraction: 0.7), value: configuration.isPressed)
    }
}

extension HomeTab {
    var title: Text {
        switch self {
        case .chats: Text("Chats")
        case .inbox: Text("Inbox")
        case .files: Text("Files")
        case .settings: Text("Me")
        }
    }
}

/// A tab's 24pt line icon. Each plays one short motion when its tab is chosen: the two bubbles answer each
/// other, a letter flutters into the tray, the files fan out, the moon circles the planet.
struct HomeTabIcon: View {
    let tab: HomeTab
    let selected: Bool
    @State private var start: Date?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        TimelineView(.animation(paused: start == nil)) { context in
            let t = start.map { context.date.timeIntervalSince($0) } ?? .infinity
            Canvas { ctx, _ in
                // The canvas leaves a margin around the 24pt icon so parts can swing past its edge mid-motion.
                ctx.translateBy(x: TabGlyph.margin, y: TabGlyph.margin)
                TabGlyph(t: t < TabGlyph.length ? t : .infinity).draw(tab, in: ctx)
            }
            .frame(width: 24 + 2 * TabGlyph.margin, height: 24 + 2 * TabGlyph.margin)
        }
        .frame(width: 24, height: 24)
        .onChange(of: selected) { _, now in if now && !reduceMotion { start = .now } }
        .task(id: start) {
            guard start != nil else { return }
            try? await Task.sleep(for: .seconds(TabGlyph.length))
            if !Task.isCancelled { start = nil }
        }
        .accessibilityHidden(true)
    }
}

/// Draws one tab glyph `t` seconds into its motion, in 24pt icon space; `.infinity` is the resting pose.
private struct TabGlyph {
    static let margin: CGFloat = 6
    static let length: Double = 1.6
    let t: Double

    func draw(_ tab: HomeTab, in ctx: GraphicsContext) {
        switch tab {
        case .chats: chats(ctx)
        case .inbox: inbox(ctx)
        case .files: files(ctx)
        case .settings: planet(ctx)
        }
    }

    private func chats(_ ctx: GraphicsContext) {
        let back = ctx.scaled(gather(t, 0.78, 0.09, 20, 0.4), about: CGPoint(x: 4.4, y: 15.5))
        stroke(back, bubble(x: 2, y: 3, w: 13, h: 9.5, tailRight: false))
        let typed = inOut((t - 0.05) / 0.25)
        if typed > 0 {
            var text = Path()
            text.move(to: CGPoint(x: 5.5, y: 6.7)); text.addLine(to: CGPoint(x: 5.5 + 6 * typed, y: 6.7))
            text.move(to: CGPoint(x: 5.5, y: 9.3)); text.addLine(to: CGPoint(x: 5.5 + 3 * typed, y: 9.3))
            stroke(back, text, width: 1.6)
        }
        // The reply answers a beat after the first bubble, then its dots appear one by one.
        let front = ctx.scaled(gather(t - 0.13, 0.68, 0.09, 20, 0.4), about: CGPoint(x: 19.6, y: 21.5))
        let reply = bubble(x: 9, y: 10, w: 13, h: 8.5, tailRight: true)
        clear(front, reply)
        stroke(front, reply)
        for (i, x) in [12.3, 15.5, 18.7].enumerated() {
            let r = 1.1 * clamp(spring(t - 0.3 - Double(i) * 0.07, 0, 1, 26, 0.4))
            if r > 0 { front.fill(circle(CGPoint(x: x, y: 14.25), r), with: .foreground) }
        }
    }

    private func inbox(_ ctx: GraphicsContext) {
        var rim = Path()
        rim.move(to: CGPoint(x: 3, y: 13.5)); rim.addLine(to: CGPoint(x: 5.2, y: 9.5))
        rim.addLine(to: CGPoint(x: 18.8, y: 9.5)); rim.addLine(to: CGPoint(x: 21, y: 13.5))
        stroke(ctx, rim)
        // The letter tips in from above and settles into the tray, behind its front wall.
        let letter = ctx.moved(0, spring(t, -9, 0, 15, 0.55))
            .rotated(spring(t, -28, 0, 13, 0.42), about: CGPoint(x: 12, y: 14.5))
        let envelope = Path(CGRect(x: 7, y: 6, width: 10, height: 8.5))
        clear(letter, envelope)
        stroke(letter, envelope)
        var flap = Path()
        flap.move(to: CGPoint(x: 7, y: 6)); flap.addLine(to: CGPoint(x: 12, y: 9.6)); flap.addLine(to: CGPoint(x: 17, y: 6))
        stroke(letter, flap)
        var wall = Path()
        wall.move(to: CGPoint(x: 3, y: 13.5)); wall.addLine(to: CGPoint(x: 8.2, y: 13.5))
        wall.addLine(to: CGPoint(x: 9.6, y: 16.2)); wall.addLine(to: CGPoint(x: 14.4, y: 16.2))
        wall.addLine(to: CGPoint(x: 15.8, y: 13.5)); wall.addLine(to: CGPoint(x: 21, y: 13.5))
        wall.addLine(to: CGPoint(x: 21, y: 19)); wall.addQuadCurve(to: CGPoint(x: 19, y: 21), control: CGPoint(x: 21, y: 21))
        wall.addLine(to: CGPoint(x: 5, y: 21)); wall.addQuadCurve(to: CGPoint(x: 3, y: 19), control: CGPoint(x: 3, y: 21))
        wall.closeSubpath()
        clear(ctx, wall)
        stroke(ctx, wall)
    }

    private func files(_ ctx: GraphicsContext) {
        let fan = gather(t, 0.3, 0.1, 20, 0.4)
        stroke(ctx.rotated(-9 * fan, about: CGPoint(x: 9.5, y: 18.5)),
               Path(roundedRect: CGRect(x: 4.5, y: 4.5, width: 10, height: 14), cornerRadius: 1.8))
        let front = ctx.moved(0, kick(t, -3, 15, 0.35)).rotated(6 * fan, about: CGPoint(x: 14.5, y: 19.5))
        let card = Path(roundedRect: CGRect(x: 9.5, y: 5.5, width: 10, height: 14), cornerRadius: 1.8)
        clear(front, card)
        stroke(front, card)
        var text = Path()
        for (y, w) in [(10.2, 4.4), (13.1, 4.4), (16, 2.4)] {
            text.move(to: CGPoint(x: 12.3, y: y)); text.addLine(to: CGPoint(x: 12.3 + w, y: y))
        }
        stroke(front, text, width: 1.5)
    }

    private func planet(_ ctx: GraphicsContext) {
        let center = CGPoint(x: 12, y: 12)
        let ring = ctx.rotated(-20, about: center)
        stroke(ring, Path(ellipseIn: CGRect(x: 1.5, y: 9, width: 21, height: 6)), width: 1.5)
        // The moon rests up and to the right; the planet hides it while it passes behind.
        let angle = (-22 + 360 * inOut(t / 0.8)) * .pi / 180
        let moon = CGPoint(x: 12 + 10.5 * cos(angle), y: 12 + 3 * sin(angle))
        let behind = sin(angle) < 0
        func drawMoon() {
            clear(ring, circle(moon, 2.7))
            ring.fill(circle(moon, 2), with: .foreground)
        }
        if behind { drawMoon() }
        let body = ctx.scaled(gather(t, 0.86, 0.08, 20, 0.4), about: center)
        clear(body, circle(center, 5.8))
        stroke(body, circle(center, 5.8))
        // The near half of the ring crosses in front of the planet, with a gap cut either side of it.
        var near = Path()
        for step in 0...24 {
            let a = Double.pi * (1 - Double(step) / 24)
            let p = CGPoint(x: 12 + 10.5 * cos(a), y: 12 + 3 * sin(a))
            if step == 0 { near.move(to: p) } else { near.addLine(to: p) }
        }
        var gap = ring
        gap.blendMode = .clear
        gap.stroke(near, with: .color(.black), style: StrokeStyle(lineWidth: 3.2, lineCap: .butt))
        stroke(ring, near, width: 1.5)
        if !behind { drawMoon() }
    }

    private func stroke(_ ctx: GraphicsContext, _ path: Path, width: CGFloat = 1.8) {
        ctx.stroke(path, with: .foreground, style: StrokeStyle(lineWidth: width, lineCap: .round, lineJoin: .round))
    }

    /// Clears what is already drawn under `path`, so an overlapping part cuts out the strokes beneath it.
    private func clear(_ ctx: GraphicsContext, _ path: Path) {
        var ctx = ctx
        ctx.blendMode = .clear
        ctx.fill(path, with: .color(.black))
    }

    private func circle(_ c: CGPoint, _ r: CGFloat) -> Path {
        Path(ellipseIn: CGRect(x: c.x - r, y: c.y - r, width: 2 * r, height: 2 * r))
    }

    private func bubble(x: CGFloat, y: CGFloat, w: CGFloat, h: CGFloat, tailRight: Bool) -> Path {
        let r: CGFloat = 3
        var p = Path()
        p.move(to: CGPoint(x: x + r, y: y))
        p.addLine(to: CGPoint(x: x + w - r, y: y))
        p.addQuadCurve(to: CGPoint(x: x + w, y: y + r), control: CGPoint(x: x + w, y: y))
        p.addLine(to: CGPoint(x: x + w, y: y + h - r))
        p.addQuadCurve(to: CGPoint(x: x + w - r, y: y + h), control: CGPoint(x: x + w, y: y + h))
        if tailRight {
            p.addLine(to: CGPoint(x: x + w - r + 0.6, y: y + h + 3))
            p.addLine(to: CGPoint(x: x + w - r - 3.4, y: y + h))
        } else {
            p.addLine(to: CGPoint(x: x + r + 3.4, y: y + h))
            p.addLine(to: CGPoint(x: x + r - 0.6, y: y + h + 3))
        }
        p.addLine(to: CGPoint(x: x + r, y: y + h))
        p.addQuadCurve(to: CGPoint(x: x, y: y + h - r), control: CGPoint(x: x, y: y + h))
        p.addLine(to: CGPoint(x: x, y: y + r))
        p.addQuadCurve(to: CGPoint(x: x + r, y: y), control: CGPoint(x: x, y: y))
        p.closeSubpath()
        return p
    }

    /// A damped spring from `from` to `to`, `t` seconds after release.
    private func spring(_ t: Double, _ from: Double, _ to: Double, _ w: Double, _ z: Double) -> Double {
        if t < 0 { return from }
        if !t.isFinite { return to }
        return to + (from - to) * exp(-z * w * t) * cos(w * (1 - z * z).squareRoot() * t)
    }

    /// Eases from rest to `pulled` over `d` seconds, then springs back to 1 past rest.
    private func gather(_ t: Double, _ pulled: Double, _ d: Double, _ w: Double, _ z: Double) -> Double {
        if t < 0 { return 1 }
        if t < d { return 1 + (pulled - 1) * sin(t / d * .pi / 2) }
        return spring(t - d, pulled, 1, w, z)
    }

    /// A push that swings out to about `a` and dies back to zero.
    private func kick(_ t: Double, _ a: Double, _ w: Double, _ z: Double) -> Double {
        guard t >= 0, t.isFinite else { return 0 }
        return a * exp(-z * w * t) * sin(w * (1 - z * z).squareRoot() * t)
    }

    private func inOut(_ x: Double) -> Double {
        let x = clamp(x)
        return x < 0.5 ? 2 * x * x : 1 - pow(-2 * x + 2, 2) / 2
    }

    private func clamp(_ x: Double) -> Double { min(max(x, 0), 1) }
}

private extension GraphicsContext {
    func moved(_ dx: CGFloat, _ dy: CGFloat) -> GraphicsContext {
        var c = self
        c.translateBy(x: dx, y: dy)
        return c
    }

    func rotated(_ degrees: Double, about p: CGPoint) -> GraphicsContext {
        var c = self
        c.translateBy(x: p.x, y: p.y)
        c.rotate(by: .degrees(degrees))
        c.translateBy(x: -p.x, y: -p.y)
        return c
    }

    func scaled(_ s: CGFloat, about p: CGPoint) -> GraphicsContext {
        var c = self
        c.translateBy(x: p.x, y: p.y)
        c.scaleBy(x: s, y: s)
        c.translateBy(x: -p.x, y: -p.y)
        return c
    }
}

/// Everything the agent made or sent, across conversations.
struct HomeListPicker: View {
    @Binding var selection: HomeListMode
    let modes: [HomeListMode]

    var body: some View {
        SuzentTextTabs(options: modes, selection: $selection, title: title)
            .accessibilityLabel(Text("Show conversations"))
    }

    private func title(_ mode: HomeListMode) -> LocalizedStringKey {
        switch mode {
        case .recent: "Recent"
        case .projects: "Projects"
        }
    }


}

/// Settings' entry to the desktop list: the connected desktop as a card.
struct DesktopCard: View {
    let desktop: SavedDesktop
    let origin: String
    var connected = true

    var body: some View {
        DesktopSwitchCard(desktop: desktop, active: true, connected: connected, origin: origin,
                          trailing: Image(systemName: "chevron.right").font(.system(size: 13, weight: .semibold)).foregroundStyle(Color.suzentMuted))
    }
}

/// The scheme is noise in a narrow row and pushes the host and port out of view.
func displayOrigin(_ origin: String) -> String {
    var value = origin
    for scheme in ["https://", "http://"] where value.hasPrefix(scheme) { value.removeFirst(scheme.count) }
    return value.hasSuffix("/") ? String(value.dropLast()) : value
}

/// Section label for desktop lists, in the sidebar's spaced capitals.
struct DesktopListLabel: View {
    let title: LocalizedStringKey

    var body: some View {
        Text(title).textCase(.uppercase).tracking(1.6)
            .suzentFont(PresentationTokens.typeSidebarSection, weight: .bold).foregroundStyle(Color.suzentMuted)
            .frame(maxWidth: .infinity, alignment: .leading)
            .accessibilityAddTraits(.isHeader)
    }
}

/// A green dot and "Connected", or a grey one and "Not connected".
struct DesktopStateLine: View {
    let connected: Bool

    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(connected ? Color(presentation: PresentationTokens.green) : Color.suzentLine)
                .frame(width: 7, height: 7)
                .accessibilityHidden(true)
            Text(connected ? LocalizedStringKey("Connected") : LocalizedStringKey("Not connected"))
                .suzentFont(PresentationTokens.typeLabel).foregroundStyle(Color.suzentMuted).lineLimit(1)
        }
    }
}

/// The connection line: a green dot while this phone is linked to the desktop, then its address.
struct DesktopStatusLine: View {
    let origin: String
    var connected = false

    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(connected ? Color(presentation: PresentationTokens.green) : Color.suzentLine)
                .frame(width: 7, height: 7)
                .accessibilityHidden(true)
            Group {
                if connected { Text("Connected").fixedSize(); Text(verbatim: "·").accessibilityHidden(true) }
                Text(origin).lineLimit(1).truncationMode(.middle)
            }.suzentFont(PresentationTokens.typeLabel, design: .monospaced).foregroundStyle(Color.suzentMuted)
        }
    }
}

/// One saved desktop as a switcher card. The current one carries a yellow tag; a desktop being checked shows a spinner; the rest point onward, since tapping switches to them. `trailing` replaces that end slot. Unframed, it is a bare row for lists that draw their own separators.
struct DesktopSwitchCard<Trailing: View>: View {
    let desktop: SavedDesktop
    var active = false
    var checking = false
    var connected = false
    /// The address actually reached, when it differs from the one saved at pairing.
    var origin: String?
    var framed = true
    let trailing: Trailing?

    var body: some View {
        HStack(spacing: PresentationTokens.spaceMedium) {
            VStack(alignment: .leading, spacing: 3) {
                Text(desktop.name).suzentFont(PresentationTokens.typeControl, weight: .semibold)
                    .foregroundStyle(Color.suzentText).lineLimit(1)
                if checking {
                    Text("Checking…").suzentFont(PresentationTokens.typeLabel, design: .monospaced).foregroundStyle(Color.suzentMuted)
                } else {
                    DesktopStatusLine(origin: displayOrigin(origin ?? desktop.connection.origin), connected: connected)
                }
            }
            Spacer(minLength: 8)
            if let trailing {
                trailing
            } else if checking {
                ProgressView().controlSize(.small)
            } else if active {
                Text("Current").textCase(.uppercase).tracking(1)
                    .suzentFont(PresentationTokens.typeSidebarSection, weight: .black).foregroundStyle(Color.black)
                    .padding(.horizontal, 6).padding(.vertical, 2)
                    .background(Color.suzentYellow, in: RoundedRectangle(cornerRadius: MobileRadius.badge, style: .continuous))
            } else {
                Image(systemName: "chevron.right").font(.system(size: 13, weight: .semibold)).foregroundStyle(Color.suzentMuted)
            }
        }
        .padding(.horizontal, framed ? PresentationTokens.spaceMedium : 0).padding(.vertical, 12)
        .frame(maxWidth: .infinity, minHeight: 68, alignment: .leading)
        .background {
            if framed {
                RoundedRectangle(cornerRadius: MobileRadius.card, style: .continuous).fill(Color.suzentSurface)
                    .overlay(RoundedRectangle(cornerRadius: MobileRadius.card, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
            }
        }
        .contentShape(Rectangle())
    }
}

extension DesktopSwitchCard where Trailing == EmptyView {
    init(desktop: SavedDesktop, active: Bool = false, checking: Bool = false, connected: Bool = false) {
        self.init(desktop: desktop, active: active, checking: checking, connected: connected, origin: nil, trailing: nil)
    }
}

/// Every saved desktop in one sheet, for the chat list and the connecting screen: tapping another switches to it,
/// abandoning any connection attempt in progress, and the last row starts pairing a new one.
struct DesktopPickerSheet: View {
    @Bindable var model: MobileModel
    let pair: () -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Switch desktop").suzentFont(PresentationTokens.typeSection, weight: .bold)
                .accessibilityAddTraits(.isHeader).padding(.bottom, 8)
            ViewThatFits(in: .vertical) {
                rows
                ScrollView { rows }.frame(maxHeight: 420)
            }
            Button { dismiss(); pair() } label: {
                HStack(spacing: 12) {
                    Image(systemName: "plus").font(.system(size: 16, weight: .semibold)).frame(width: 18)
                    Text("Pair another desktop").suzentFont(PresentationTokens.typeControl, weight: .semibold)
                    Spacer(minLength: 0)
                }
                .foregroundStyle(Color.suzentText)
                .frame(maxWidth: .infinity, minHeight: 56).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(model.streaming || (model.busy && !model.reconnecting))
            .overlay(alignment: .top) { Rectangle().fill(Color.suzentHairline).frame(height: 1) }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 20).padding(.top, PresentationTokens.spaceLarge).padding(.bottom, 16)
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
        .presentationCornerRadius(MobileRadius.sheet)
        .presentationBackground(Color.suzentSurface)
    }

    private var rows: some View {
        VStack(spacing: 0) {
            ForEach(Array(model.desktops.enumerated()), id: \.element.id) { index, desktop in
                row(desktop).overlay(alignment: .top) {
                    if index > 0 { Rectangle().fill(Color.suzentHairline).frame(height: 1) }
                }
            }
        }
    }

    private func row(_ desktop: SavedDesktop) -> some View {
        let active = desktop.id == model.activeDesktopId
        let checking = model.checkingDesktopId == desktop.id
        return Button {
            guard !active else { return }
            dismiss()
            Task { await model.switchDesktop(desktop.id) }
        } label: {
            DesktopSwitchCard(desktop: desktop, active: active, checking: checking, origin: nil, framed: false,
                              trailing: active && !checking ? Text("Current").font(.footnote.weight(.semibold)).foregroundStyle(Color.suzentMuted) : nil)
        }
        .buttonStyle(.plain)
        // Picking one abandons the attempt in progress, so rows stay tappable while it runs.
        .disabled(model.busy && !model.reconnecting)
        .accessibilityLabel(active ? Text(desktop.name) : Text("Switch to \(desktop.name)"))
        .accessibilityAddTraits(active ? .isSelected : [])
    }
}

/// Every desktop this phone knows. With an identity it is the identity page: the star chart, then
/// the user's computers, their phones, and desktops shared with this phone by someone else's setup.
struct DesktopsPage: View {
    @Bindable var model: MobileModel
    var openDesktopSettings: () -> Void = {}
    let pairAnother: () -> Void
    @State private var forgetting: SavedDesktop?
    @State private var selectedDevice: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: PresentationTokens.spaceSmall) {
                if let identity = model.identity {
                    identityHeader(identity)
                    let mine = model.desktops.filter(model.isInIdentity)
                    let elsewhere = model.identityComputersElsewhere
                    let phones = identity.devices.filter(\.isPhone)
                    let others = model.desktops.filter { !model.isInIdentity($0) }
                    if !mine.isEmpty || !elsewhere.isEmpty {
                        DesktopListLabel(title: "Your computers").padding(.bottom, 4)
                        rows(mine)
                        ForEach(elsewhere) { device in
                            selectable(device) {
                                IdentityDeviceRow(device: device, detail: elsewhereDetail(device),
                                                  dimmed: model.computer(for: device)?.online != true, selected: $0)
                            }
                        }
                    }
                    if !phones.isEmpty {
                        DesktopListLabel(title: "Your phones").padding(.top, PresentationTokens.spaceMedium).padding(.bottom, 4)
                        ForEach(phones) { device in
                            selectable(device) { IdentityDeviceRow(device: device, detail: phoneDetail(device, identity: identity), selected: $0) }
                        }
                    }
                    if !others.isEmpty {
                        DesktopListLabel(title: "Other desktops").padding(.top, PresentationTokens.spaceMedium).padding(.bottom, 4)
                        rows(others)
                    }
                } else {
                    DesktopListLabel(title: "Paired desktops").padding(.bottom, 4)
                    rows(model.desktops)
                }
                Button { model.beginPairing(repairActive: false); pairAnother() } label: {
                    Label("Pair another desktop", systemImage: "plus")
                }.buttonStyle(SuzentButtonStyle())
                    .disabled(model.busy || model.streaming || model.checkingDesktopId != nil)
                    .padding(.top, PresentationTokens.spaceSmall)
                Text(model.identity == nil ? "Each desktop keeps its own conversations, access and Node pairing."
                     : "Change your name, avatar, recovery phrase and device permissions on one of your computers. Each desktop keeps its own conversations and Node pairing.")
                    .suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                    .padding(.top, PresentationTokens.spaceSmall)
            }.padding(PresentationTokens.spacePage)
        }
        .background(Color.suzentBackground)
        .navigationTitle(model.identity == nil ? "Desktops" : "Identity").navigationBarTitleDisplayMode(.inline)
        .alert("Forget this desktop?", isPresented: Binding(get: { forgetting != nil }, set: { if !$0 { forgetting = nil } }), presenting: forgetting) { desktop in
            Button("Cancel", role: .cancel) {}
            Button("Forget", role: .destructive) { model.forgetDesktop(desktop.id) }
        } message: { desktop in
            Text("This phone will need to pair again before it can reach \(desktop.name). To revoke access, also remove its credentials on the desktop.")
        }
    }

    private func identityHeader(_ identity: IdentityRoster) -> some View {
        VStack(alignment: .leading, spacing: PresentationTokens.spaceSmall) {
            IdentityChartSection(identity: identity, phoneKey: model.phoneKey, status: presence(identity),
                                 selection: $selectedDevice) { device in cardAction(device, identity: identity) }
            Text(identity.name).suzentFont(PresentationTokens.typeTitle, weight: .bold).foregroundStyle(Color.suzentText)
                .padding(.top, PresentationTokens.spaceSmall).padding(.bottom, PresentationTokens.spaceMedium)
        }
    }

    /// The paired desktop a roster device is, if this phone has paired with it.
    private func pairedDesktop(_ device: IdentityRoster.Device, identity: IdentityRoster) -> SavedDesktop? {
        model.desktops.first { PhoneIdentityStore.desktopKey($0.id).flatMap(identity.device)?.id == device.id }
    }

    /// Only the desktop this phone is connected to is known to be online.
    private func presence(_ identity: IdentityRoster) -> [String: DevicePresence] {
        // The paired computer reports whether it can reach the computers this phone hasn't paired with.
        var status: [String: DevicePresence] = [:]
        for device in identity.devices {
            if let computer = model.computer(for: device) { status[device.key] = computer.online ? .online : .offline }
        }
        if model.connected, let active = model.activeDesktop,
           let device = PhoneIdentityStore.desktopKey(active.id).flatMap(identity.device) { status[device.key] = .online }
        return status
    }

    private func elsewhereDetail(_ device: IdentityRoster.Device) -> Text {
        guard let computer = model.computer(for: device) else { return Text("Not paired here") }
        if model.connectingComputer == device.key { return Text("Connecting…") }
        return computer.online ? Text("Not paired yet · can connect") : Text("Not paired yet · offline")
    }

    private func cardAction(_ device: IdentityRoster.Device, identity: IdentityRoster) -> DeviceCardAction? {
        guard let desktop = pairedDesktop(device, identity: identity) else {
            guard let computer = model.computer(for: device) else { return nil }
            if model.connectingComputer == device.key {
                return DeviceCardAction(title: "Connecting…", systemImage: "desktopcomputer", enabled: false) {}
            }
            guard computer.online else { return nil }
            return DeviceCardAction(title: "Connect to \(computer.name)", systemImage: "link") {
                Task { await model.connectComputer(device) }
            }
        }
        if desktop.id == model.activeDesktopId { return DeviceCardAction(title: "This desktop", systemImage: "desktopcomputer", perform: openDesktopSettings) }
        return DeviceCardAction(title: "Switch to \(desktop.name)", systemImage: "arrow.left.arrow.right") {
            Task { await model.switchDesktop(desktop.id) }
        }
    }

    private func selectable(_ device: IdentityRoster.Device, @ViewBuilder row: (Bool) -> some View) -> some View {
        Button { selectedDevice = selectedDevice == device.id ? nil : device.id } label: { row(selectedDevice == device.id) }
            .buttonStyle(.plain)
    }

    private func phoneDetail(_ device: IdentityRoster.Device, identity: IdentityRoster) -> Text {
        if let key = model.phoneKey, identity.device(key)?.id == device.id { return Text("This phone") }
        return identityOrigin(device.origin)
    }

    private func rows(_ desktops: [SavedDesktop]) -> some View {
        ForEach(desktops) { desktop in
            row(desktop)
                .overlay { if isSelected(desktop) { IdentitySelectionOutline(selected: true) } }
                .directionalSwipe(enabled: model.checkingDesktopId == nil && !model.streaming,
                    trailing: SuzentSwipeAction(title: "Forget", systemImage: "trash", tint: Color.suzentDanger) {
                        forgetting = desktop
                    })
                .accessibilityActions {
                    Button("Forget") { forgetting = desktop }
                }
        }
    }

    private func isSelected(_ desktop: SavedDesktop) -> Bool {
        guard let selectedDevice, let identity = model.identity else { return false }
        return PhoneIdentityStore.desktopKey(desktop.id).flatMap(identity.device)?.id == selectedDevice
    }

    private func row(_ desktop: SavedDesktop) -> some View {
        let active = desktop.id == model.activeDesktopId && model.connected
        return Button { if !active { Task { await model.switchDesktop(desktop.id) } } } label: {
            DesktopSwitchCard(desktop: desktop, active: active, checking: model.checkingDesktopId == desktop.id, connected: active)
        }.buttonStyle(.plain)
            // Not disabled when active: a disabled row renders dimmed and reads as unavailable.
            .disabled(model.busy || model.checkingDesktopId != nil)
            .accessibilityAddTraits(active ? .isSelected : [])
    }
}
