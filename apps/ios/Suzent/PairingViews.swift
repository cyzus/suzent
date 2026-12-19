import SwiftUI
import SuzentCore

let suzentPrivacyPolicyURL = URL(string: "https://suzent.com/mobile-privacy")!

/// A rounded, borderless, shadowless button for onboarding and connection screens, where the framed
/// `SuzentButtonStyle` reads as a hard box. Prominent fills with brand blue; otherwise a quiet tint.
struct SuzentSoftButtonStyle: ButtonStyle {
    var prominent = false
    var expands = true
    var container: Color? = nil
    var content: Color? = nil
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .suzentFont(16, weight: .semibold)
            .multilineTextAlignment(.center)
            .foregroundStyle(content ?? (prominent ? Color.suzentBackground : Color.suzentText))
            .padding(.horizontal, 20).padding(.vertical, 12)
            .frame(maxWidth: expands ? .infinity : nil, minHeight: 52)
            .background(container ?? (prominent ? Color.suzentText : Color.suzentSelection),
                        in: RoundedRectangle(cornerRadius: 14, style: .continuous))
            .contentShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
            .opacity(!enabled ? PresentationTokens.disabledAlpha : configuration.isPressed ? 0.82 : 1)
    }
}

/// A spinner beside a status line.
struct PairingProgressRow: View {
    let status: String
    var tint: Color = Color.suzentMuted

    var body: some View {
        HStack(spacing: PresentationTokens.spaceMedium) {
            ProgressView().tint(tint)
            Text(status).foregroundStyle(tint).fixedSize(horizontal: false, vertical: true)
        }.accessibilityElement(children: .combine)
    }
}

struct PairingView: View {
    @Bindable var model: MobileModel
    @State private var scanner = false
    @State private var pasting = false

    var body: some View {
        Group {
            if !model.awaitingDesktop && model.pairingInvitation == nil && (!model.busy || model.startingDemo) { welcome } else { progress }
        }
        .fullScreenCover(isPresented: $scanner) { PairingScanner(model: model) }
    }

    private var welcome: some View {
        GeometryReader { proxy in
            ScrollView {
                // Only what pairing needs: who this is, where to pair on the desktop, and the scan.
                VStack(spacing: 0) {
                    Spacer(minLength: PresentationTokens.spaceLarge)
                    StartupCube().frame(width: 168, height: 168)
                    Text("Your Suzent, together.").suzentFont(28, weight: .bold).accessibilityAddTraits(.isHeader)
                        .multilineTextAlignment(.center).padding(.top, PresentationTokens.spaceLarge)
                    Text("Pair from your desktop: Settings → Devices")
                        .suzentFont(15).foregroundStyle(Color.suzentMuted).multilineTextAlignment(.center).padding(.top, 10)
                    Spacer(minLength: PresentationTokens.spaceLarge)
                    Button("Scan desktop QR code") { scanner = true }
                        .buttonStyle(SuzentSoftButtonStyle(prominent: true))
                    HStack(spacing: PresentationTokens.spaceSmall) {
                        Button("Paste invitation") { pasting = true }.buttonStyle(.borderless)
                        Text(verbatim: "·").accessibilityHidden(true)
                        Button("Demo") { Task { await model.startDemo() } }.buttonStyle(.borderless)
                            .accessibilityLabel("Try offline demo")
                        Text(verbatim: "·").accessibilityHidden(true)
                        Link("Privacy", destination: suzentPrivacyPolicyURL).accessibilityLabel("Privacy policy")
                    }
                    .suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                    .frame(maxWidth: .infinity, minHeight: PresentationTokens.controlHeight).padding(.top, 8)
                }
                .padding(.horizontal, 20).padding(.bottom, PresentationTokens.spaceSmall)
                .frame(maxWidth: 480).frame(maxWidth: .infinity, minHeight: proxy.size.height)
            }.scrollBounceBehavior(.basedOnSize)
        }
        .sheet(isPresented: $pasting) {
            VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
                Text("Pairing invitation").suzentFont(PresentationTokens.typeSection, weight: .bold)
                SuzentTextInput(placeholder: "Pairing invitation", text: $model.invitationText, multiline: true)
                Button("Review invitation") { pasting = false; model.stageInvitation(model.invitationText) }
                    .buttonStyle(SuzentSoftButtonStyle(prominent: true)).disabled(model.invitationText.isEmpty)
                Spacer(minLength: 0)
            }
            .padding(PresentationTokens.spacePage).padding(.top, PresentationTokens.spaceSmall)
            .presentationDetents([.height(280), .large])
            .presentationDragIndicator(.visible)
            .presentationCornerRadius(MobileRadius.sheet)
            .presentationBackground(Color.suzentSurface)
        }
    }

    private var progress: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                GreetingCube(engaged: model.busy || model.awaitingDesktop).frame(width: 88, height: 88).offset(x: -6).padding(.top, 32)
                if model.awaitingDesktop {
                    heading("Waiting for desktop approval")
                    Text("Click Allow on your computer to finish connecting.").suzentFont(15.5).lineSpacing(4)
                        .foregroundStyle(Color.suzentMuted).padding(.top, 8)
                    PairingProgressRow(status: String(localized: "Waiting for desktop approval")).padding(.top, 28)
                    Button("Cancel pairing", action: model.cancelPairing).buttonStyle(SuzentSoftButtonStyle()).padding(.top, 32)
                } else if let invitation = model.pairingInvitation {
                    Text("Connect to this desktop?").suzentFont(15, weight: .medium).foregroundStyle(Color.suzentMuted).padding(.top, 16)
                    Text(verbatim: model.pairingPreview?.desktopName ?? invitation.origin).suzentFont(26, weight: .bold)
                        .accessibilityAddTraits(.isHeader).padding(.top, 4)
                    Text(verbatim: invitation.origin).suzentFont(13).foregroundStyle(Color.suzentMuted).textSelection(.enabled).padding(.top, 4)
                    if let preview = model.pairingPreview { PairingPermissionsView(permissions: preview.permissions).padding(.top, 28) }
                    Text(invitation.phoneConfirmation
                         ? String(localized: "Confirm to connect with the permissions shown above. You do not need to approve again on desktop.")
                         : String(localized: "Your desktop will ask you to approve this phone. Node access stays separate."))
                        .suzentFont(13.5).lineSpacing(3).foregroundStyle(Color.suzentMuted).padding(.top, 20)
                    if model.busy {
                        PairingProgressRow(status: model.pairingStatus ?? String(localized: "Finishing connection…")).padding(.top, 20)
                    }
                    Button(invitation.phoneConfirmation ? String(localized: "Confirm connection") : String(localized: "Request pairing"),
                           action: model.approveDestination)
                        .buttonStyle(SuzentSoftButtonStyle(prominent: true)).disabled(model.busy).padding(.top, 28)
                    Button("Cancel pairing", action: model.cancelPairing).disabled(model.busy)
                        .suzentFont(15, weight: .medium).foregroundStyle(Color.suzentText).buttonStyle(.borderless)
                        .frame(maxWidth: .infinity, minHeight: PresentationTokens.controlHeight).padding(.top, 6)
                } else {
                    heading("Your Suzent, together.")
                    PairingProgressRow(status: model.pairingStatus ?? String(localized: "Checking desktop addresses…")).padding(.top, 20)
                    Button("Cancel pairing", action: model.cancelPairing).buttonStyle(SuzentSoftButtonStyle()).padding(.top, 32)
                }
            }
            .padding(.horizontal, 20).padding(.bottom, PresentationTokens.spaceLarge)
            .frame(maxWidth: 480, alignment: .leading).frame(maxWidth: .infinity)
        }
    }

    private func heading(_ title: LocalizedStringKey) -> some View {
        Text(title).suzentFont(26, weight: .bold).accessibilityAddTraits(.isHeader).padding(.top, 16)
    }
}

/// The desktop's startup mark: a dark cube turning in 3D inside two counter-rotating orbits.
struct StartupCube: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var started = Date()

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 60, paused: reduceMotion || scenePhase != .active)) { timeline in
            Canvas { context, size in
                let t = reduceMotion ? 0 : timeline.date.timeIntervalSince(started)
                // Leave room for the orbit dot, which rides on the outer ring.
                let unit = (min(size.width, size.height) - 10) / 160
                let center = CGPoint(x: size.width / 2, y: size.height / 2)
                let orbitTurn = t / 12 * 2 * .pi
                let outer = Path(ellipseIn: CGRect(x: center.x - 80 * unit, y: center.y - 80 * unit, width: 160 * unit, height: 160 * unit))
                context.stroke(outer, with: .color(Color.suzentLine), lineWidth: 1)
                var dashed = context
                dashed.translateBy(x: center.x, y: center.y)
                dashed.rotate(by: .radians(-t / 18 * 2 * .pi))
                dashed.stroke(Path(ellipseIn: CGRect(x: -62 * unit, y: -62 * unit, width: 124 * unit, height: 124 * unit)),
                              with: .color(Color.suzentMuted.opacity(0.45)), style: StrokeStyle(lineWidth: 1, dash: [3, 3]))
                // A little smaller than desktop's, so no corner ever reaches the outer orbit and its dot.
                for face in StartupCubeFaces.faces(seconds: t, half: 34 * unit, perspective: 520 * unit) {
                    var path = Path()
                    path.addLines(face.points.map { CGPoint(x: center.x + $0.x, y: center.y + $0.y) })
                    path.closeSubpath()
                    context.fill(path, with: .color(Color(white: 0.047).opacity(0.96 * face.opacity)))
                    context.stroke(path, with: .color(.white.opacity(0.22 * face.opacity)), lineWidth: 1)
                }
                let dot = CGPoint(x: center.x + cos(orbitTurn) * 80 * unit, y: center.y + sin(orbitTurn) * 80 * unit)
                context.fill(Path(ellipseIn: CGRect(x: dot.x - 4, y: dot.y - 4, width: 8, height: 8)), with: .color(Color.suzentText))
            }
        }
        .accessibilityHidden(true)
    }
}

/// Projects the desktop's `suzentCoreTurn` keyframes (CSS 3D, perspective 520px) to 2D faces, far side first.
enum StartupCubeFaces {
    struct Face { let points: [CGPoint]; let opacity: Double }

    private static let corners: [[Double]] = [[-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1], [-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1]]
    private static let sides: [(indices: [Int], opacity: Double)] = [
        ([0, 1, 2, 3], 1), ([5, 4, 7, 6], 0.72), ([1, 5, 6, 2], 0.86), ([4, 0, 3, 7], 0.58), ([4, 5, 1, 0], 0.92), ([3, 2, 6, 7], 0.5),
    ]
    private static let ease = UnitCurve.bezier(startControlPoint: UnitPoint(x: 0.45, y: 0), endControlPoint: UnitPoint(x: 0.25, y: 1))

    static func faces(seconds: Double, half: Double, perspective: Double) -> [Face] {
        let phase = seconds.truncatingRemainder(dividingBy: 7) / 3.5
        let second = phase >= 1
        let k = ease.value(at: second ? phase - 1 : phase)
        let pitch = (second ? -12 + (-20 + 12) * k : -20 + (-12 + 20) * k) * .pi / 180
        let yaw = (second ? 212 + 180 * k : 32 + 180 * k) * .pi / 180
        let turned = corners.map { c -> [Double] in
            let x = c[0] * cos(yaw) + c[2] * sin(yaw), z = -c[0] * sin(yaw) + c[2] * cos(yaw), y = c[1]
            return [x * half, (y * cos(pitch) - z * sin(pitch)) * half, (y * sin(pitch) + z * cos(pitch)) * half]
        }
        return sides
            .map { side in (side, side.indices.reduce(0) { $0 + turned[$1][2] }) }
            .sorted { $0.1 < $1.1 }
            .map { side, _ in
                Face(points: side.indices.map { i in
                    let scale = perspective / (perspective - turned[i][2])
                    return CGPoint(x: turned[i][0] * scale, y: turned[i][1] * scale)
                }, opacity: side.opacity)
            }
    }
}

struct ClientPermissionsView: View {
    let device: ClientDevice
    let origin: String

    var body: some View {
        VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
            Text(device.displayName).font(.headline)
            Text(origin).font(.caption.monospaced()).foregroundStyle(Color.suzentMuted)
            Label(device.permissions.allChats ? String(localized: "All conversations")
                : String(localized: "Shared conversations: \(device.permissions.chatIds.count)"), systemImage: "text.bubble")
            if device.permissions.allChats { Text("Regent can coordinate work across all your projects.").font(.footnote).foregroundStyle(Color.suzentMuted) }
            permission("Create conversations", enabled: device.permissions.createChats)
            permission("Manage conversations", enabled: device.permissions.manageChats == true)
            permission("Send messages", enabled: device.permissions.send)
            permission("Stop responses", enabled: device.permissions.stop)
            permission("Approve tool requests", enabled: device.permissions.approveTools == true)
            Text("Manage or revoke access in desktop Settings → Devices → Mobile access.")
                .font(.footnote).foregroundStyle(Color.suzentMuted)
            Text("Tool requests follow the conversation policy. Node access is separate.")
                .font(.footnote).foregroundStyle(Color.suzentMuted)
        }
    }
    private func permission(_ title: LocalizedStringKey, enabled: Bool) -> some View {
        HStack { Text(title); Spacer(); Text(enabled ? String(localized: "Allowed") : String(localized: "Not allowed")).foregroundStyle(Color.suzentMuted) }
    }
}



/// What the desktop will let this phone do, as hairline-split label and value rows.
struct PairingPermissionsView: View {
    let permissions: ClientPermissions

    private var full: Bool {
        permissions.allChats && permissions.createChats && permissions.manageChats == true && permissions.send
            && permissions.stop && permissions.approveTools == true
    }

    private var rows: [(label: Text, value: Text?)] {
        if full { return [(Text("Full access"), Text("All conversations, messaging, and tool approvals."))] }
        func allowed(_ on: Bool) -> Text { on ? Text("Allowed") : Text("Not allowed") }
        return [
            (permissions.allChats ? Text("All conversations") : Text("Shared conversations: \(permissions.chatIds.count)"), nil),
            (Text("Manage conversations"), allowed(permissions.manageChats == true)),
            (Text("Create conversations"), allowed(permissions.createChats)),
            (Text("Send messages"), allowed(permissions.send)),
            (Text("Stop responses"), allowed(permissions.stop)),
            (Text("Approve tool requests"), allowed(permissions.approveTools == true)),
        ]
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(rows.enumerated()), id: \.offset) { index, row in
                HStack(spacing: 12) {
                    row.label.suzentFont(15.5, weight: full && index == 0 ? .semibold : .regular)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    if let value = row.value {
                        value.suzentFont(14).foregroundStyle(Color.suzentMuted).multilineTextAlignment(.trailing)
                    }
                }
                .padding(.vertical, 12).frame(minHeight: 48)
                .overlay(alignment: .top) { Rectangle().fill(Color.suzentHairline).frame(height: 1) }
                .accessibilityElement(children: .combine)
            }
            if permissions.allChats {
                Text("Regent can coordinate work across all your projects.")
                    .suzentFont(13.5).lineSpacing(3).foregroundStyle(Color.suzentMuted)
                    .frame(maxWidth: .infinity, alignment: .leading).padding(.top, 12)
                    .overlay(alignment: .top) { Rectangle().fill(Color.suzentHairline).frame(height: 1) }
            }
        }
    }
}
