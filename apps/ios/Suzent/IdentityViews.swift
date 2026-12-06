import SwiftUI
import WebKit
import SuzentCore

/// The desktop's living star chart, the same code in a web view: the identity's body with the
/// user's devices orbiting it. Taps reach it as pointer events, so a device shows its label.
struct IdentityStarChartView: UIViewRepresentable {
    let identity: IdentityRoster
    let phoneKey: String?
    @Environment(\.colorScheme) private var colorScheme

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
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
        let state = IdentityStarChartBundle.state(identity, phoneKey: phoneKey, dark: colorScheme == .dark, chinese: chinese)
        context.coordinator.script = "window.updateStarChart?.(\(state))"
        context.coordinator.update(view)
    }

    static func dismantleUIView(_ view: WKWebView, coordinator: Coordinator) {
        view.stopLoading()
        view.navigationDelegate = nil
    }

    final class Coordinator: NSObject, WKNavigationDelegate {
        var script = ""
        private var loaded = false
        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            loaded = true
            update(webView)
        }
        func update(_ view: WKWebView) {
            if loaded { view.evaluateJavaScript(script, completionHandler: nil) }
        }
        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
            decisionHandler(action.navigationType == .other ? .allow : .cancel)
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
}

/// A small spaced-capitals tag, the device list's preset marker.
private struct PresetTag: View {
    let preset: IdentityRoster.Preset

    var body: some View {
        Text(preset.label).textCase(.uppercase).tracking(1)
            .suzentFont(PresentationTokens.typeSidebarSection, weight: .black)
            .padding(.horizontal, 6).padding(.vertical, 2)
            .foregroundStyle(preset == .full ? Color.black : Color.suzentText)
            .background(preset == .full ? Color(presentation: PresentationTokens.green) : Color.suzentSurface)
            .overlay(Rectangle().strokeBorder(preset == .full ? Color.black : Color.suzentOutline, lineWidth: 1.5))
    }
}

/// Settings' entry to the identity: avatar, the user's name and what this phone may do.
struct IdentityCard: View {
    let identity: IdentityRoster
    let phone: IdentityRoster.Device?

    var body: some View {
        HStack(spacing: PresentationTokens.spaceMedium) {
            CelestialAvatarView(userKey: identity.userKey, size: 44)
            VStack(alignment: .leading, spacing: 3) {
                Text(identity.name).suzentFont(PresentationTokens.typeControl, weight: .semibold)
                    .foregroundStyle(Color.suzentText).lineLimit(1)
                Group {
                    if let phone { Text("This phone · \(Text(phone.preset.label))") }
                    else { Text("This phone is not one of your devices") }
                }.suzentFont(PresentationTokens.typeLabel, design: .monospaced).foregroundStyle(Color.suzentMuted).lineLimit(1)
            }
            Spacer(minLength: 8)
            Image(systemName: "chevron.right").font(.system(size: 13, weight: .semibold)).foregroundStyle(Color.suzentMuted)
        }
        .padding(.horizontal, PresentationTokens.spaceMedium).padding(.vertical, 12)
        .frame(maxWidth: .infinity, minHeight: 68, alignment: .leading)
        .background(Color.suzentSurface)
        .overlay(Rectangle().strokeBorder(Color.suzentLine, lineWidth: 1))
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
        .background(Color.suzentYellow)
        .overlay(Rectangle().strokeBorder(Color.black, lineWidth: PresentationTokens.borderWidth))
        .accessibilityElement(children: .combine)
    }
}

/// The identity as this phone sees it: who it belongs to and the user's devices. Read only; the
/// computers keep the recovery phrase and change names and permissions.
struct IdentityPage: View {
    let identity: IdentityRoster
    let phoneKey: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: PresentationTokens.spaceSmall) {
                IdentityStarChartView(identity: identity, phoneKey: phoneKey)
                    .aspectRatio(524.0 / 304.0, contentMode: .fit)
                    .accessibilityLabel(Text("\(identity.name)'s star chart"))
                Text(identity.name).suzentFont(PresentationTokens.typeTitle, weight: .bold).foregroundStyle(Color.suzentText)
                    .padding(.top, PresentationTokens.spaceSmall).padding(.bottom, PresentationTokens.spaceMedium)
                DesktopListLabel(title: "Your devices").padding(.bottom, 4)
                VStack(spacing: 0) {
                    ForEach(identity.devices) { device in
                        row(device)
                        if device.id != identity.devices.last?.id { Rectangle().fill(Color.suzentLine).frame(height: 1) }
                    }
                }
                .background(Color.suzentSurface)
                .overlay(Rectangle().strokeBorder(Color.suzentLine, lineWidth: 1))
                Text("Change your name, avatar, recovery phrase and device permissions on one of your computers.")
                    .suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                    .padding(.top, PresentationTokens.spaceSmall)
            }.padding(PresentationTokens.spacePage)
        }
        .background(Color.suzentBackground)
        .navigationTitle("Identity").navigationBarTitleDisplayMode(.inline)
    }

    private func row(_ device: IdentityRoster.Device) -> some View {
        let mine = phoneKey.map { identity.device($0)?.id == device.id } ?? false
        return HStack(spacing: PresentationTokens.spaceMedium) {
            Image(systemName: device.isPhone ? "iphone" : "laptopcomputer")
                .font(.system(size: 17)).foregroundStyle(Color.suzentText).frame(width: 24)
            VStack(alignment: .leading, spacing: 3) {
                Text(device.name).suzentFont(PresentationTokens.typeControl, weight: .semibold).foregroundStyle(Color.suzentText).lineLimit(1)
                Group {
                    if mine { Text("This phone") } else { origin(device.origin) }
                }.suzentFont(PresentationTokens.typeLabel, design: .monospaced).foregroundStyle(Color.suzentMuted).lineLimit(1)
            }
            Spacer(minLength: 8)
            PresetTag(preset: device.preset)
        }
        .padding(.horizontal, PresentationTokens.spaceMedium).padding(.vertical, 12)
        .frame(maxWidth: .infinity, minHeight: 60, alignment: .leading)
        .accessibilityElement(children: .combine)
    }

    private func origin(_ origin: IdentityRoster.Origin) -> Text {
        switch origin {
        case .first: Text("First device")
        case .recoveryPhrase: Text("Joined with the recovery phrase")
        case .addedBy(let name): Text("Added by \(name)")
        case .addedByRemoved: Text("Added by a removed device")
        }
    }
}
