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
            .foregroundStyle(content ?? (prominent ? Color.white : Color.suzentText))
            .padding(.horizontal, 20).padding(.vertical, 12)
            .frame(maxWidth: expands ? .infinity : nil, minHeight: 52)
            .background(container ?? (prominent ? Color(presentation: PresentationTokens.blue) : Color.suzentSelection),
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
                VStack(alignment: .leading, spacing: 0) {
                    Spacer(minLength: PresentationTokens.spaceLarge)
                    GreetingCube(engaged: false).frame(width: 112, height: 112).offset(x: -8)
                    Text("Your Suzent, together.").suzentFont(28, weight: .bold).accessibilityAddTraits(.isHeader)
                        .padding(.top, PresentationTokens.spaceMedium)
                    Text("Connect to your desktop. Continue conversations wherever you are.")
                        .suzentFont(15.5).lineSpacing(4).foregroundStyle(Color.suzentMuted).padding(.top, 8)
                    PairingSteps().padding(.top, 36)
                    Spacer(minLength: PresentationTokens.spaceLarge)
                    Button("Scan desktop QR code") { scanner = true }
                        .buttonStyle(SuzentSoftButtonStyle(prominent: true))
                    Button("Paste an invitation instead") { pasting = true }
                        .suzentFont(15, weight: .medium).foregroundStyle(Color.suzentText).buttonStyle(.borderless)
                        .frame(maxWidth: .infinity, minHeight: PresentationTokens.controlHeight).padding(.top, 6)
                    HStack(spacing: PresentationTokens.spaceSmall) {
                        Button("Try offline demo") { Task { await model.startDemo() } }.buttonStyle(.borderless)
                        Text(verbatim: "·").accessibilityHidden(true)
                        Link("Privacy policy", destination: suzentPrivacyPolicyURL)
                    }
                    .suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                    .frame(maxWidth: .infinity, minHeight: PresentationTokens.controlHeight).padding(.top, 4)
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

/// The three things to do on the desktop, as numbered rows split by hairlines.
private struct PairingSteps: View {
    private let steps: [LocalizedStringKey] = [
        "On your desktop, open Settings → Devices → Mobile access",
        "Choose Pair a phone to show a QR code",
        "Scan it with this phone, then choose Allow on the desktop",
    ]

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Three steps").suzentFont(13, weight: .semibold).foregroundStyle(Color.suzentMuted)
                .accessibilityAddTraits(.isHeader).padding(.bottom, 4)
            ForEach(steps.indices, id: \.self) { index in
                HStack(alignment: .center, spacing: 0) {
                    Text(verbatim: "\(index + 1)").suzentFont(15, weight: .bold).foregroundStyle(Color.suzentMuted).frame(width: 28, alignment: .leading)
                    Text(steps[index]).suzentFont(15.5).lineSpacing(4).fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                }
                .padding(.vertical, 12).frame(minHeight: 52)
                .overlay(alignment: .top) { if index > 0 { Rectangle().fill(Color.suzentHairline).frame(height: 1) } }
                .accessibilityElement(children: .combine)
            }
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
