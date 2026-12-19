import SwiftUI
import WebKit
import SuzentCore

/// The desktop's living star chart, the same code in a web view: the identity's body with the
/// user's devices orbiting it. A tap on a moon selects its device, reported through the
/// `starChart` message handler; the selection made in the app is sent back with the identity.
struct IdentityStarChartView: UIViewRepresentable {
    let identity: IdentityRoster
    let phoneKey: String?
    var selected: String?
    var status: [String: DevicePresence] = [:]
    var onSelect: (String?) -> Void = { _ in }
    @Environment(\.colorScheme) private var colorScheme

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.userContentController.add(context.coordinator, name: "starChart")
        let view = WKWebView(frame: .zero, configuration: configuration)
        view.isOpaque = false
        view.backgroundColor = .clear
        view.scrollView.isScrollEnabled = false
        view.scrollView.bounces = false
        view.navigationDelegate = context.coordinator
        // An https origin makes the page a secure context, which the chart's hashing needs.
        view.loadHTMLString(IdentityStarChartBundle.html, baseURL: URL(string: "https://identity.suzent.invalid/"))
        return view
    }

    func updateUIView(_ view: WKWebView, context: Context) {
        let chinese = Bundle.main.preferredLocalizations.first?.hasPrefix("zh") == true
        let state = IdentityStarChartBundle.state(identity, phoneKey: phoneKey, dark: colorScheme == .dark, chinese: chinese,
                                                  selected: selected, status: status)
        context.coordinator.onSelect = onSelect
        context.coordinator.script = "window.updateStarChart?.(\(state))"
        context.coordinator.update(view)
    }

    static func dismantleUIView(_ view: WKWebView, coordinator: Coordinator) {
        view.stopLoading()
        view.navigationDelegate = nil
        view.configuration.userContentController.removeScriptMessageHandler(forName: "starChart")
    }

    final class Coordinator: NSObject, WKNavigationDelegate, WKScriptMessageHandler {
        var script = ""
        var onSelect: (String?) -> Void = { _ in }
        private var loaded = false
        private var sent = ""
        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            loaded = true
            update(webView)
        }
        func update(_ view: WKWebView) {
            guard loaded, script != sent else { return }
            sent = script
            view.evaluateJavaScript(script, completionHandler: nil)
        }
        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
            decisionHandler(action.navigationType == .other ? .allow : .cancel)
        }
        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            if let selection = StarChartSelection(message: message.body) { onSelect(selection.deviceKey) }
        }
    }
}

/// What a selected device's card offers: its settings, or switching to it.
struct DeviceCardAction {
    let title: LocalizedStringKey
    let systemImage: String
    var enabled = true
    let perform: () -> Void
}

/// The device selected in the star chart, at a size a phone can read: what it is, whether it is
/// reachable, and what it may do.
struct IdentityDeviceCard: View {
    let device: IdentityRoster.Device
    let thisPhone: Bool
    let presence: DevicePresence?
    var action: DeviceCardAction?
    let close: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: PresentationTokens.spaceSmall) {
            HStack(alignment: .top, spacing: PresentationTokens.spaceMedium) {
                Image(systemName: device.isPhone ? "iphone" : "laptopcomputer")
                    .font(.system(size: 20)).foregroundStyle(Color.suzentText).frame(width: 28, height: 28)
                VStack(alignment: .leading, spacing: 4) {
                    Text(device.name).suzentFont(PresentationTokens.typeControl, weight: .bold)
                        .foregroundStyle(Color.suzentText).lineLimit(2)
                    HStack(spacing: 6) {
                        if thisPhone || presence != nil {
                            Circle().fill(presence == .offline ? Color.suzentMuted : Color(presentation: PresentationTokens.green))
                                .frame(width: 8, height: 8)
                        }
                        statusLine.suzentFont(PresentationTokens.typeLabel, design: .monospaced)
                            .foregroundStyle(Color.suzentMuted).lineLimit(1)
                    }
                }
                Spacer(minLength: 0)
                Button(action: close) {
                    Image(systemName: "xmark").font(.system(size: 14, weight: .semibold))
                }.buttonStyle(SuzentIconButtonStyle()).accessibilityLabel(Text("Close"))
                    .padding(.top, -10).padding(.trailing, -10)
            }
            HStack(spacing: PresentationTokens.spaceSmall) {
                PresetTag(preset: device.preset)
                Text(device.preset.hint).suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentText)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let action {
                Button(action: action.perform) { Label(action.title, systemImage: action.systemImage) }
                    .buttonStyle(SuzentButtonStyle()).padding(.top, 4).disabled(!action.enabled)
            }
        }
        .padding(PresentationTokens.spaceMedium)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.card, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: MobileRadius.card, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
        .accessibilityElement(children: .contain)
    }

    private var statusLine: Text {
        let kind: Text = switch device.platform {
        case "ios": Text("iPhone")
        case "android": Text("Android phone")
        case nil: Text("Computer")
        default: Text("Phone")
        }
        if thisPhone { return Text("\(kind) · \(Text("This phone"))") }
        switch presence {
        case .online: return Text("\(kind) · \(Text("Online"))")
        case .offline: return Text("\(kind) · \(Text("Offline"))")
        case nil: return kind
        }
    }
}

/// The star chart with the card of the device selected in it or in the list below.
struct IdentityChartSection: View {
    let identity: IdentityRoster
    let phoneKey: String?
    var status: [String: DevicePresence] = [:]
    @Binding var selection: String?
    var action: (IdentityRoster.Device) -> DeviceCardAction? = { _ in nil }
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: PresentationTokens.spaceSmall) {
            IdentityStarChartView(identity: identity, phoneKey: phoneKey, selected: selection, status: status) { key in
                withAnimation(reduceMotion ? nil : .snappy) { selection = key }
            }
            .aspectRatio(524.0 / 304.0, contentMode: .fit)
            .accessibilityLabel(Text("\(identity.name)'s star chart"))
            if let key = selection, let device = identity.device(key) {
                IdentityDeviceCard(device: device, thisPhone: phoneKey.flatMap(identity.device)?.id == device.id,
                                   presence: status[device.key], action: action(device)) {
                    withAnimation(reduceMotion ? nil : .snappy) { selection = nil }
                }
                .transition(.opacity)
            }
        }
    }
}

/// The identity's generated avatar, drawn as the desktop draws it.
struct CelestialAvatarView: View {
    let userKey: String
    var size: CGFloat = 40
    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        let ops = CelestialAvatar.ops(userKeyHex: userKey)
        // As the desktop's chart does in dark mode: light engraving on the dark card; accents keep their colour.
        let palette = colorScheme == .dark
            ? Palette(ink: Color(presentation: PresentationTokens.text_dark), card: Color(presentation: PresentationTokens.card_dark))
            : Palette(ink: Color(presentation: CelestialAvatar.ink), card: Color(presentation: CelestialAvatar.card))
        Canvas { context, canvas in
            context.scaleBy(x: canvas.width / 128, y: canvas.height / 128)
            for op in ops { Self.draw(op, in: &context, palette: palette) }
        }
        .frame(width: size, height: size)
        .clipShape(RoundedRectangle(cornerRadius: size * 0.22, style: .continuous))
        .accessibilityHidden(true)
    }

    private struct Palette {
        let ink: Color
        let card: Color

        func color(_ value: UInt32) -> Color {
            switch value {
            case CelestialAvatar.ink: ink
            case CelestialAvatar.card: card
            default: Color(presentation: value)
            }
        }
    }

    private static func draw(_ op: CelestialAvatar.Op, in context: inout GraphicsContext, palette: Palette) {
        switch op {
        case let .draw(shape, style):
            let path = path(shape)
            if let fill = style.fill { context.fill(path, with: .color(palette.color(fill))) }
            if let stroke = style.stroke {
                context.stroke(path, with: .color(palette.color(stroke)),
                               style: StrokeStyle(lineWidth: style.width, lineCap: style.roundCap ? .round : .butt,
                                                  dash: style.dash.map { CGFloat($0) }))
            }
        case let .hatch(cx, cy, r, angle, gap, width):
            var inner = context
            inner.clip(to: Path(ellipseIn: CGRect(x: cx - r, y: cy - r, width: 2 * r, height: 2 * r)))
            inner.rotate(by: .degrees(angle))
            // In the rotated frame the pattern tiles from the origin; a tile shows only the right half of its line.
            let reach = hypot(cx, cy) + r + gap
            var lines = Path()
            var x = (-reach / gap).rounded(.down) * gap
            while x <= reach {
                lines.addRect(CGRect(x: x, y: -reach, width: width / 2, height: 2 * reach))
                x += gap
            }
            inner.fill(lines, with: .color(palette.ink))
        case let .clip(cx, cy, r, ops):
            var inner = context
            inner.clip(to: Path(ellipseIn: CGRect(x: cx - r, y: cy - r, width: 2 * r, height: 2 * r)))
            for op in ops { draw(op, in: &inner, palette: palette) }
        case let .rotate(degrees, cx, cy, ops):
            var inner = context
            inner.translateBy(x: cx, y: cy)
            inner.rotate(by: .degrees(degrees))
            inner.translateBy(x: -cx, y: -cy)
            for op in ops { draw(op, in: &inner, palette: palette) }
        }
    }

    private static func path(_ shape: CelestialAvatar.Shape) -> Path {
        switch shape {
        case let .circle(cx, cy, r):
            return Path(ellipseIn: CGRect(x: cx - r, y: cy - r, width: 2 * r, height: 2 * r))
        case let .ellipse(cx, cy, rx, ry):
            return Path(ellipseIn: CGRect(x: cx - rx, y: cy - ry, width: 2 * rx, height: 2 * ry))
        case let .halfEllipse(cx, cy, rx, ry, upper):
            var path = Path()
            for step in 0...48 {
                let t = Double.pi * Double(step) / 48
                let point = CGPoint(x: cx - rx * cos(t), y: cy + (upper ? -1 : 1) * ry * sin(t))
                if step == 0 { path.move(to: point) } else { path.addLine(to: point) }
            }
            return path
        case let .line(from, to):
            var path = Path()
            path.move(to: CGPoint(x: from.x, y: from.y))
            path.addLine(to: CGPoint(x: to.x, y: to.y))
            return path
        case let .polyline(points), let .polygon(points):
            var path = Path()
            path.addLines(points.map { CGPoint(x: $0.x, y: $0.y) })
            if case .polygon = shape { path.closeSubpath() }
            return path
        case let .roundedRect(x, y, width, height, radius):
            return Path(roundedRect: CGRect(x: x, y: y, width: width, height: height), cornerRadius: radius)
        }
    }
}

extension IdentityRoster.Preset {
    var label: LocalizedStringKey {
        switch self {
        case .full: "Full control"
        case .chat: "Chat only"
        case .read: "Read only"
        }
    }

    var hint: LocalizedStringKey {
        switch self {
        case .full: "Everything, including adding devices"
        case .chat: "Read and send messages"
        case .read: "Read conversations without sending"
        }
    }
}

/// A small spaced-capitals tag, the device list's preset marker.
private struct PresetTag: View {
    let preset: IdentityRoster.Preset

    var body: some View {
        Text(preset.label).textCase(.uppercase).tracking(1)
            .suzentFont(PresentationTokens.typeSidebarSection, weight: .black)
            .padding(.horizontal, 6).padding(.vertical, 2)
            .foregroundStyle(preset == .full ? Color.black : Color.suzentText)
            .background(preset == .full ? Color(presentation: PresentationTokens.green) : Color.suzentSurface,
                        in: RoundedRectangle(cornerRadius: MobileRadius.badge, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: MobileRadius.badge, style: .continuous)
                .strokeBorder(preset == .full ? Color.clear : Color.suzentLine, lineWidth: 1))
    }
}

/// Settings' entry to the identity, heading the page: a large avatar, the user's name and what this phone may do.
struct IdentityProfileHeader: View {
    let identity: IdentityRoster
    let phone: IdentityRoster.Device?

    var body: some View {
        HStack(spacing: PresentationTokens.spacePage) {
            CelestialAvatarView(userKey: identity.userKey, size: 60)
            VStack(alignment: .leading, spacing: 6) {
                Text(identity.name).suzentFont(PresentationTokens.typeSection, weight: .bold)
                    .foregroundStyle(Color.suzentText).lineLimit(1)
                if let phone {
                    HStack(spacing: 8) {
                        Text("This phone").suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                        PresetTag(preset: phone.preset)
                    }
                } else {
                    Text("This phone is not one of your devices").suzentFont(PresentationTokens.typeCaption)
                        .foregroundStyle(Color.suzentMuted).lineLimit(1)
                }
            }
            Spacer(minLength: 8)
            Image(systemName: "chevron.right").font(.system(size: 13, weight: .semibold)).foregroundStyle(Color.suzentMuted)
        }
        .padding(.horizontal, PresentationTokens.spacePage).padding(.vertical, 20)
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }
}

/// Shown while a computer has yet to answer this phone's request to join the identity.
struct IdentityPendingNotice: View {
    let desktopName: String

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Waiting for \(desktopName) to add this phone")
                .suzentFont(PresentationTokens.typeControl, weight: .semibold).foregroundStyle(Color.black)
            Text("On the computer, open Settings → Devices and click Add to my devices next to this phone.")
                .suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.black)
        }
        .padding(PresentationTokens.spaceMedium)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.suzentYellow, in: RoundedRectangle(cornerRadius: MobileRadius.card, style: .continuous))
        .accessibilityElement(children: .combine)
    }
}

/// A device from the roster that this phone does not connect to: one of the user's phones, or a
/// computer this phone has not paired with.
struct IdentityDeviceRow: View {
    let device: IdentityRoster.Device
    let detail: Text
    var dimmed = false
    var selected = false

    var body: some View {
        HStack(spacing: PresentationTokens.spaceMedium) {
            Image(systemName: device.isPhone ? "iphone" : "laptopcomputer")
                .font(.system(size: 17)).foregroundStyle(Color.suzentText).frame(width: 24)
            VStack(alignment: .leading, spacing: 3) {
                Text(device.name).suzentFont(PresentationTokens.typeControl, weight: .semibold).foregroundStyle(Color.suzentText).lineLimit(1)
                detail.suzentFont(PresentationTokens.typeLabel, design: .monospaced).foregroundStyle(Color.suzentMuted).lineLimit(1)
            }
            Spacer(minLength: 8)
            PresetTag(preset: device.preset)
        }
        .opacity(dimmed ? 0.55 : 1)
        .padding(.horizontal, PresentationTokens.spaceMedium).padding(.vertical, 12)
        .frame(maxWidth: .infinity, minHeight: 60, alignment: .leading)
        .background(Color.suzentSurface)
        .clipShape(RoundedRectangle(cornerRadius: MobileRadius.card, style: .continuous))
        .overlay(IdentitySelectionOutline(selected: selected))
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

/// A row's hairline, or a solid outline while its device is selected in the star chart.
struct IdentitySelectionOutline: View {
    let selected: Bool

    var body: some View {
        RoundedRectangle(cornerRadius: MobileRadius.card, style: .continuous)
            .strokeBorder(selected ? Color.suzentText : Color.suzentLine, lineWidth: selected ? 1.5 : 1)
    }
}

/// The offline demo's identity page: a sample identity's star chart and devices, so the chart can
/// be tried without a computer.
struct DemoIdentityPage: View {
    let sample: DemoIdentity
    let openDemoSettings: () -> Void
    @State private var selection: String?

    var body: some View {
        let identity = sample.roster
        ScrollViewReader { scroller in
            ScrollView {
                VStack(alignment: .leading, spacing: PresentationTokens.spaceSmall) {
                    IdentityChartSection(identity: identity, phoneKey: sample.phoneKey, status: sample.status,
                                         selection: $selection) { device in
                        device.key == sample.desktopKey
                            ? DeviceCardAction(title: "Offline demo", systemImage: "play.circle", perform: openDemoSettings) : nil
                    }.id("chart")
                    Text(identity.name).suzentFont(PresentationTokens.typeTitle, weight: .bold).foregroundStyle(Color.suzentText)
                        .padding(.top, PresentationTokens.spaceSmall).padding(.bottom, PresentationTokens.spaceMedium)
                    DesktopListLabel(title: "Your computers").padding(.bottom, 4)
                    rows(identity.devices.filter { !$0.isPhone }, scroller: scroller)
                    DesktopListLabel(title: "Your phones").padding(.top, PresentationTokens.spaceMedium).padding(.bottom, 4)
                    rows(identity.devices.filter(\.isPhone), scroller: scroller)
                    Text("A sample identity with sample devices. Tap a device in the star chart or in the list to see what it can do.")
                        .suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                        .padding(.top, PresentationTokens.spaceSmall)
                }.padding(PresentationTokens.spacePage)
            }
            .background(Color.suzentBackground)
            .navigationTitle("Identity").navigationBarTitleDisplayMode(.inline)
        }
    }

    private func rows(_ devices: [IdentityRoster.Device], scroller: ScrollViewProxy) -> some View {
        ForEach(devices) { device in
            Button {
                selection = selection == device.id ? nil : device.id
                if selection != nil { withAnimation { scroller.scrollTo("chart", anchor: .top) } }
            } label: {
                IdentityDeviceRow(device: device, detail: detail(device), selected: selection == device.id)
            }.buttonStyle(.plain)
        }
    }

    private func detail(_ device: IdentityRoster.Device) -> Text {
        if device.key == sample.phoneKey { return Text("This phone") }
        switch sample.status[device.key] {
        case .online: return Text("Online")
        case .offline: return Text("Offline")
        case nil: return identityOrigin(device.origin)
        }
    }
}

func identityOrigin(_ origin: IdentityRoster.Origin) -> Text {
    switch origin {
    case .first: Text("First device")
    case .recoveryPhrase: Text("Joined with the recovery phrase")
    case .addedBy(let name): Text("Added by \(name)")
    case .addedByRemoved: Text("Added by a removed device")
    }
}
