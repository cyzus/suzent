import SwiftUI
import SuzentCore

enum HomeTab: Hashable, CaseIterable { case chats, inbox, files, settings }

/// Which conversation list fills the home sidebar.
enum HomeListMode: String { case recent, projects }

/// Compact-width home navigation: a floating capsule of icon-only tabs. It lives in the stack's root view,
/// so pushed pages cover it. The selected tab's block slides between tabs and its icon plays once.
struct HomeTabBar: View {
    @Binding var selection: HomeTab
    var unread: Int = 0
    @Namespace private var block
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        HStack(spacing: 0) {
            ForEach(HomeTab.allCases, id: \.self) { item($0) }
        }
        .padding(.horizontal, 24).padding(.top, 6).padding(.bottom, 2)
        .frame(maxWidth: 440)
        .frame(maxWidth: .infinity)
        .background(Color.suzentBackground.ignoresSafeArea(edges: .bottom))
        .dynamicTypeSize(...DynamicTypeSize.accessibility2)
    }

    private func item(_ tab: HomeTab) -> some View {
        let selected = selection == tab
        return Button {
            withAnimation(reduceMotion ? nil : .spring(response: 0.32, dampingFraction: 0.82)) { selection = tab }
        } label: {
            HomeTabIcon(tab: tab, selected: selected)
                .foregroundStyle(selected ? Color.suzentText : Color.suzentMuted)
                .overlay(alignment: .topTrailing) {
                    if tab == .inbox && unread > 0 { SuzentCountBadge(count: unread).offset(x: 12, y: -6) }
                }
                .frame(width: 64, height: 44)
                .background {
                    if selected {
                        Capsule().fill(Color.suzentText.opacity(0.09)).matchedGeometryEffect(id: "block", in: block)
                    }
                }
                .frame(maxWidth: .infinity, minHeight: 48)
                .contentShape(Rectangle())
        }.buttonStyle(.plain)
            .accessibilityLabel(tab.title)
            .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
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

/// A tab's 24pt line icon. Each plays one short motion when its tab is chosen: a reply pops up, a letter
/// drops into the tray, the files fan out, the moon circles the planet.
struct HomeTabIcon: View {
    let tab: HomeTab
    let selected: Bool
    @State private var plays = 0
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        KeyframeAnimator(initialValue: Motion(), trigger: plays) { motion in
            // Overlapping parts cut the strokes beneath them out, whatever sits behind the bar.
            glyph(motion).frame(width: 24, height: 24).compositingGroup()
        } keyframes: { _ in
            KeyframeTrack(\.pop) {
                CubicKeyframe(0.2, duration: 0.01)
                SpringKeyframe(1, duration: 0.4, spring: .bouncy)
            }
            KeyframeTrack(\.drop) {
                CubicKeyframe(-8, duration: 0.01)
                SpringKeyframe(0, duration: 0.45, spring: .bouncy)
            }
            KeyframeTrack(\.fan) {
                CubicKeyframe(0, duration: 0.01)
                SpringKeyframe(1, duration: 0.45, spring: .bouncy)
            }
            KeyframeTrack(\.orbit) {
                CubicKeyframe(0, duration: 0.01)
                CubicKeyframe(1, duration: 0.8)
            }
        }
        .onChange(of: selected) { _, now in if now && !reduceMotion { plays += 1 } }
        .accessibilityHidden(true)
    }

    struct Motion {
        var pop: Double = 1
        var drop: Double = 0
        var fan: Double = 1
        var orbit: Double = 1
    }

    private var line: StrokeStyle { StrokeStyle(lineWidth: selected ? 2 : 1.7, lineCap: .round, lineJoin: .round) }

    @ViewBuilder private func glyph(_ m: Motion) -> some View {
        switch tab {
        case .chats:
            ZStack {
                Bubble(tailLeft: true).stroke(style: line).frame(width: 14, height: 11).position(x: 9, y: 9)
                ZStack {
                    Bubble(tailLeft: false).fill(.black).blendMode(.destinationOut).frame(width: 13, height: 10)
                    Bubble(tailLeft: false).stroke(style: line).frame(width: 13, height: 10)
                    HStack(spacing: 2) { ForEach(0..<3, id: \.self) { _ in Circle().frame(width: 2, height: 2) } }.offset(y: -1)
                }.scaleEffect(m.pop, anchor: .bottomTrailing).position(x: 15.5, y: 15)
            }
        case .inbox:
            ZStack {
                ZStack {
                    Rectangle().fill(.black).blendMode(.destinationOut).frame(width: 10, height: 7)
                    Envelope().stroke(style: line).frame(width: 10, height: 7)
                }.offset(y: m.drop).opacity(m.drop < -6 ? 0 : 1).position(x: 12, y: 7)
                Tray().stroke(style: line).frame(width: 18, height: 10).position(x: 12, y: 16)
            }
        case .files:
            ZStack {
                RoundedRectangle(cornerRadius: 1.5).stroke(style: line).frame(width: 10, height: 14)
                    .rotationEffect(.degrees(-9 * m.fan), anchor: .bottom).position(x: 9.5, y: 11.5)
                ZStack(alignment: .topLeading) {
                    RoundedRectangle(cornerRadius: 1.5).fill(.black).blendMode(.destinationOut)
                    RoundedRectangle(cornerRadius: 1.5).stroke(style: line)
                    VStack(alignment: .leading, spacing: 2.5) {
                        Capsule().frame(width: 5, height: 1.4)
                        Capsule().frame(width: 5, height: 1.4)
                        Capsule().frame(width: 3, height: 1.4)
                    }.padding(.leading, 2.5).padding(.top, 4)
                }.frame(width: 10, height: 14)
                    .rotationEffect(.degrees(6 * m.fan), anchor: .bottom).position(x: 14.5, y: 12.5)
            }
        case .settings:
            // The moon rests up and to the right of the planet so it never sits clipped at the ring's tip.
            let angle = (-35 + 360 * m.orbit) * .pi / 180
            ZStack {
                Ellipse().stroke(lineWidth: 1.1).opacity(0.55).frame(width: 21, height: 8).position(x: 12, y: 12)
                    .rotationEffect(.degrees(-20))
                Circle().fill(.black).blendMode(.destinationOut).frame(width: 10, height: 10).position(x: 12, y: 12)
                Circle().stroke(style: line).frame(width: 10, height: 10).position(x: 12, y: 12)
                Circle().frame(width: 3.6, height: 3.6).position(x: 12 + 10.5 * cos(angle), y: 12 + 4 * sin(angle))
                    .rotationEffect(.degrees(-20))
            }
        }
    }
}

private struct Bubble: Shape {
    let tailLeft: Bool
    func path(in r: CGRect) -> Path {
        var p = Path(roundedRect: CGRect(x: r.minX, y: r.minY, width: r.width, height: r.height * 0.8), cornerRadius: 2.5)
        let baseY = r.minY + r.height * 0.8
        let x = tailLeft ? r.minX + r.width * 0.25 : r.maxX - r.width * 0.25
        p.move(to: CGPoint(x: x - 2, y: baseY))
        p.addLine(to: CGPoint(x: tailLeft ? x - 1.5 : x + 1.5, y: r.maxY))
        p.addLine(to: CGPoint(x: x + (tailLeft ? 2 : -2), y: baseY))
        return p
    }
}

private struct Envelope: Shape {
    func path(in r: CGRect) -> Path {
        var p = Path(r)
        p.move(to: CGPoint(x: r.minX, y: r.minY))
        p.addLine(to: CGPoint(x: r.midX, y: r.midY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.minY))
        return p
    }
}

private struct Tray: Shape {
    func path(in r: CGRect) -> Path {
        var p = Path()
        p.move(to: CGPoint(x: r.minX + 2, y: r.minY))
        p.addLine(to: CGPoint(x: r.minX, y: r.minY + r.height * 0.4))
        p.addLine(to: CGPoint(x: r.minX, y: r.maxY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.maxY))
        p.addLine(to: CGPoint(x: r.maxX, y: r.minY + r.height * 0.4))
        p.addLine(to: CGPoint(x: r.maxX - 2, y: r.minY))
        p.move(to: CGPoint(x: r.minX, y: r.minY + r.height * 0.4))
        p.addLine(to: CGPoint(x: r.minX + r.width * 0.3, y: r.minY + r.height * 0.4))
        p.addLine(to: CGPoint(x: r.minX + r.width * 0.38, y: r.minY + r.height * 0.65))
        p.addLine(to: CGPoint(x: r.maxX - r.width * 0.38, y: r.minY + r.height * 0.65))
        p.addLine(to: CGPoint(x: r.maxX - r.width * 0.3, y: r.minY + r.height * 0.4))
        p.addLine(to: CGPoint(x: r.maxX, y: r.minY + r.height * 0.4))
        return p
    }
}

/// Everything the agent made or sent, across conversations.
struct HomeListPicker: View {
    @Binding var selection: HomeListMode
    let modes: [HomeListMode]

    var body: some View {
        HStack(spacing: 4) {
            ForEach(modes, id: \.self) { mode in
                Button { selection = mode } label: {
                    Text(title(mode)).suzentFont(14, weight: selection == mode ? .bold : .medium)
                        .foregroundStyle(selection == mode ? Color.suzentText : Color.suzentMuted)
                        .padding(.horizontal, 12).frame(minHeight: 44).contentShape(Rectangle())
                }.buttonStyle(.plain)
                    .accessibilityAddTraits(selection == mode ? .isSelected : [])
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
            .accessibilityElement(children: .contain)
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

/// The connection line: a green square while this phone is linked to the desktop, then its address.
struct DesktopStatusLine: View {
    let origin: String
    var connected = false

    var body: some View {
        HStack(spacing: 6) {
            Rectangle().fill(connected ? Color(presentation: PresentationTokens.green) : Color.suzentLine)
                .frame(width: 7, height: 7).overlay(Rectangle().strokeBorder(Color.black, lineWidth: 1))
                .accessibilityHidden(true)
            Group {
                if connected { Text("Connected").fixedSize(); Text(verbatim: "·").accessibilityHidden(true) }
                Text(origin).lineLimit(1).truncationMode(.middle)
            }.suzentFont(PresentationTokens.typeLabel, design: .monospaced).foregroundStyle(Color.suzentMuted)
        }
    }
}

/// One saved desktop as a switcher card. The current one carries a yellow tag; a desktop being checked shows a spinner; the rest point onward, since tapping switches to them. `trailing` replaces that end slot.
struct DesktopSwitchCard<Trailing: View>: View {
    let desktop: SavedDesktop
    var active = false
    var checking = false
    var connected = false
    /// The address actually reached, when it differs from the one saved at pairing.
    var origin: String?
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
                    .background(Color.suzentYellow).overlay(Rectangle().strokeBorder(Color.black, lineWidth: 1.5))
            } else {
                Image(systemName: "chevron.right").font(.system(size: 13, weight: .semibold)).foregroundStyle(Color.suzentMuted)
            }
        }
        .padding(.horizontal, PresentationTokens.spaceMedium).padding(.vertical, 12)
        .frame(maxWidth: .infinity, minHeight: 68, alignment: .leading)
        .background(Color.suzentSurface)
        .overlay(Rectangle().strokeBorder(Color.suzentLine, lineWidth: 1))
        .contentShape(Rectangle())
    }
}

extension DesktopSwitchCard where Trailing == EmptyView {
    init(desktop: SavedDesktop, active: Bool = false, checking: Bool = false, connected: Bool = false) {
        self.init(desktop: desktop, active: active, checking: checking, connected: connected, origin: nil, trailing: nil)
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
                            selectable(device) { IdentityDeviceRow(device: device, detail: Text("Not paired here"), dimmed: true, selected: $0) }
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
        guard model.connected, let active = model.activeDesktop,
              let device = PhoneIdentityStore.desktopKey(active.id).flatMap(identity.device) else { return [:] }
        return [device.key: .online]
    }

    private func cardAction(_ device: IdentityRoster.Device, identity: IdentityRoster) -> DeviceCardAction? {
        guard let desktop = pairedDesktop(device, identity: identity) else { return nil }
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
