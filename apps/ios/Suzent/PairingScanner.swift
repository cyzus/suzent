import SwiftUI
import AVFoundation
import VisionKit
import SuzentCore

struct PairingScanner: View {
    @Bindable var model: MobileModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var allowed: Bool?
    @State private var failed = false
    @State private var torch = false
    @State private var paste = false
    private var found: Bool { model.pairingInvitation != nil || model.awaitingDesktop }
    private var scanning: Bool { !found && !model.busy && model.error == nil && !paste }
    private var cameraLive: Bool { allowed == true && DataScannerViewController.isSupported && !failed }
    private func reset() { model.cancelPairing(); model.error = nil }
    private func setTorch(_ enabled: Bool) {
        guard let device = AVCaptureDevice.default(for: .video), device.hasTorch else { return }
        do { try device.lockForConfiguration(); device.torchMode = enabled ? .on : .off; device.unlockForConfiguration(); torch = enabled }
        catch { torch = false }
    }
    private static let translucent = Color.white.opacity(0.16)

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            if cameraLive {
                ScannerController(active: scanning && scenePhase == .active, onScan: model.stageInvitation, onFailure: { failed = true }).ignoresSafeArea()
                ScanOverlay(scanning: scanning, found: found).ignoresSafeArea().allowsHitTesting(false)
            } else if allowed != nil {
                VStack(spacing: 8) {
                    Text("Camera unavailable").suzentFont(17, weight: .semibold).foregroundStyle(.white)
                    Text("Allow camera access in Settings, or paste the pairing invitation from your desktop.")
                        .suzentFont(15).foregroundStyle(.white.opacity(0.8))
                }.multilineTextAlignment(.center).padding(32)
            }
            VStack(spacing: 0) {
                Button { reset(); dismiss() } label: {
                    Image(systemName: "xmark").font(.system(size: 16, weight: .semibold)).foregroundStyle(.white)
                        .frame(width: 40, height: 40).background(Self.translucent, in: Circle())
                        .frame(width: PresentationTokens.controlHeight, height: PresentationTokens.controlHeight)
                        .contentShape(Rectangle())
                }
                .accessibilityLabel("Cancel pairing")
                .frame(maxWidth: .infinity, alignment: .trailing)
                if !found {
                    VStack(spacing: 6) {
                        Text("Connect your desktop").suzentFont(24, weight: .bold).foregroundStyle(.white).accessibilityAddTraits(.isHeader)
                        Text("Place the pairing code inside the frame").suzentFont(15).foregroundStyle(.white.opacity(0.72))
                    }.multilineTextAlignment(.center).padding(.top, 12).transition(.opacity)
                }
                Spacer(minLength: 0)
            }.padding(.horizontal, 20).padding(.vertical, 8)
            VStack(spacing: 0) {
                Spacer(minLength: 0)
                if found {
                    ScanFoundSheet(model: model, rescan: reset).transition(.move(edge: .bottom).combined(with: .opacity))
                } else {
                    controls.transition(.opacity)
                }
            }
        }
        .animation(reduceMotion ? nil : .spring(response: 0.5, dampingFraction: 0.9), value: found)
        .animation(reduceMotion ? nil : .easeOut(duration: 0.25), value: model.error)
        .task { allowed = await AVCaptureDevice.requestAccess(for: .video) }
        .onChange(of: model.pairingVersion) { _, _ in dismiss() }
        .onChange(of: scenePhase) { _, phase in if phase != .active { setTorch(false) } }
        .onDisappear { setTorch(false) }
        .sheet(isPresented: $paste) {
            VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
                Text("Pairing invitation").suzentFont(PresentationTokens.typeSection, weight: .bold)
                SuzentTextInput(placeholder: "Pairing invitation", text: $model.invitationText, multiline: true)
                Button("Review invitation") { paste = false; model.stageInvitation(model.invitationText) }
                    .buttonStyle(SuzentSoftButtonStyle(prominent: true)).disabled(model.busy || model.invitationText.isEmpty)
                Spacer(minLength: 0)
            }
            .padding(PresentationTokens.spacePage).padding(.top, PresentationTokens.spaceSmall)
            .presentationDetents([.height(280), .large])
            .presentationDragIndicator(.visible)
            .presentationCornerRadius(MobileRadius.sheet)
            .presentationBackground(Color.suzentSurface)
        }
    }

    private var controls: some View {
        VStack(spacing: 14) {
            if let error = model.error {
                ScanCard {
                    HStack(spacing: 12) {
                        Text(error).suzentFont(14).lineSpacing(3).frame(maxWidth: .infinity, alignment: .leading)
                        Button("Scan again", action: reset).suzentFont(15, weight: .semibold).buttonStyle(.borderless)
                            .frame(minHeight: PresentationTokens.controlHeight)
                    }
                }.transition(.offset(y: 12).combined(with: .opacity))
            } else if model.busy {
                ScanCard {
                    PairingProgressRow(status: model.pairingStatus ?? String(localized: "Checking desktop addresses…"), tint: Color.suzentText)
                    Text("Keep Suzent open on your desktop and check Wi-Fi or Tailscale.")
                        .suzentFont(13.5).lineSpacing(3).foregroundStyle(Color.suzentMuted).padding(.top, 8)
                    Button("Cancel pairing", action: model.cancelPairing).suzentFont(15, weight: .semibold).buttonStyle(.borderless)
                        .frame(minHeight: PresentationTokens.controlHeight)
                }
            }
            Text("On desktop, open Settings → Devices → Mobile access, then choose Pair a phone.")
                .suzentFont(13.5).lineSpacing(3).foregroundStyle(.white.opacity(0.72)).multilineTextAlignment(.center)
                .frame(maxWidth: .infinity)
            HStack(spacing: 10) {
                // Translucent over the camera, so the controls sit on the picture instead of boxing it in.
                if cameraLive {
                    Button("Flashlight") { setTorch(!torch) }
                        .buttonStyle(SuzentSoftButtonStyle(expands: false, container: torch ? Color.suzentYellow : Self.translucent,
                                                           content: torch ? .black : .white))
                        .accessibilityAddTraits(torch ? .isSelected : [])
                }
                Button("Paste an invitation instead") { paste = true }
                    .buttonStyle(SuzentSoftButtonStyle(container: Self.translucent, content: .white))
            }
        }.padding(20)
    }
}

private struct ScanCard<Content: View>: View {
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 0) { content }
            .foregroundStyle(Color.suzentText)
            .padding(16).frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
    }
}

/// The recognized desktop, rising from the bottom once a code is read.
private struct ScanFoundSheet: View {
    @Bindable var model: MobileModel
    let rescan: () -> Void

    var body: some View {
        ViewThatFits(in: .vertical) {
            content
            ScrollView { content }
        }
        .frame(maxHeight: 480)
        .background {
            UnevenRoundedRectangle(topLeadingRadius: 24, topTrailingRadius: 24, style: .continuous)
                .fill(Color.suzentSurface).ignoresSafeArea(edges: .bottom)
        }
    }

    private var content: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("Desktop recognized").suzentFont(13, weight: .semibold).foregroundStyle(Color.suzentMuted)
                Spacer(minLength: 8)
                Button("Scan again", action: rescan).suzentFont(14, weight: .semibold).buttonStyle(.borderless)
                    .padding(.horizontal, 8).frame(minHeight: PresentationTokens.controlHeight)
            }
            Text(verbatim: model.pairingPreview?.desktopName ?? String(localized: "Connect to this desktop?"))
                .suzentFont(26, weight: .bold).accessibilityAddTraits(.isHeader).padding(.top, 2)
            Text(verbatim: model.pairingInvitation?.origin ?? "").suzentFont(13).foregroundStyle(Color.suzentMuted).padding(.top, 4)
            if model.awaitingDesktop {
                PairingProgressRow(status: String(localized: "Waiting for desktop approval")).padding(.top, 24)
                Text("Click Allow on your computer to finish connecting.")
                    .suzentFont(13.5).lineSpacing(3).foregroundStyle(Color.suzentMuted).padding(.top, 8)
            } else if let invitation = model.pairingInvitation {
                if let preview = model.pairingPreview { PairingPermissionsView(permissions: preview.permissions).padding(.top, 20) }
                Text(invitation.phoneConfirmation
                     ? String(localized: "Confirm to connect with the permissions shown above. You do not need to approve again on desktop.")
                     : String(localized: "Your desktop will ask you to approve this phone. Node access stays separate."))
                    .suzentFont(13.5).lineSpacing(3).foregroundStyle(Color.suzentMuted).padding(.top, 16)
                if let error = model.error {
                    Text(error).suzentFont(13.5).foregroundStyle(Color.suzentDanger).padding(.top, 12)
                }
                if model.busy {
                    PairingProgressRow(status: model.pairingStatus ?? String(localized: "Finishing connection…")).padding(.top, 16)
                }
                Button(invitation.phoneConfirmation ? String(localized: "Confirm connection") : String(localized: "Request pairing"),
                       action: model.approveDestination)
                    .buttonStyle(SuzentSoftButtonStyle(prominent: true)).disabled(model.busy).padding(.top, 20)
            }
        }
        .foregroundStyle(Color.suzentText)
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 20).padding(.top, 20).padding(.bottom, 16)
    }
}

/// Dims the camera everywhere but a rounded window, marks that window's corners, and sweeps a soft
/// band of light down it while scanning. The window turns green once a code is read.
private struct ScanOverlay: View {
    let scanning: Bool
    let found: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    private static let radius: CGFloat = 28
    private static let foundTint = Color(red: 0xB5 / 255, green: 0xE4 / 255, blue: 0xC3 / 255)

    var body: some View {
        GeometryReader { proxy in
            let side = min(proxy.size.width * 0.72, proxy.size.height * 0.36)
            let offset: CGFloat = found ? -110 : -24
            ZStack {
                ScanScrim(side: side, offsetY: offset, radius: Self.radius)
                    .fill(Color.black.opacity(found ? 0.72 : 0.55), style: FillStyle(eoFill: true))
                Group {
                    if scanning && !reduceMotion { ScanSweep(side: side) }
                    ScanCorners(radius: Self.radius, run: found ? 30 : 22)
                        .stroke(found ? Self.foundTint : .white, style: StrokeStyle(lineWidth: 4, lineCap: .round, lineJoin: .round))
                }
                .frame(width: side, height: side)
                .offset(y: offset)
            }
        }
        .animation(reduceMotion ? nil : .spring(response: 0.5, dampingFraction: 0.9), value: found)
        .accessibilityHidden(true)
    }
}

private struct ScanScrim: Shape {
    let side: CGFloat
    var offsetY: CGFloat
    let radius: CGFloat
    var animatableData: CGFloat {
        get { offsetY }
        set { offsetY = newValue }
    }

    func path(in rect: CGRect) -> Path {
        var path = Path(rect)
        let window = CGRect(x: rect.midX - side / 2, y: rect.midY - side / 2 + offsetY, width: side, height: side)
        path.addRoundedRect(in: window, cornerSize: CGSize(width: radius, height: radius), style: .continuous)
        return path
    }
}

/// Each corner: a quarter arc on the window's rounding with short straight runs either side.
private struct ScanCorners: Shape {
    let radius: CGFloat
    var run: CGFloat
    var animatableData: CGFloat {
        get { run }
        set { run = newValue }
    }

    func path(in rect: CGRect) -> Path {
        var path = Path()
        for (fx, fy) in [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)] {
            let x = rect.minX + fx * rect.width, y = rect.minY + fy * rect.height
            let sx: CGFloat = fx == 0 ? 1 : -1, sy: CGFloat = fy == 0 ? 1 : -1
            path.move(to: CGPoint(x: x, y: y + sy * (radius + run)))
            path.addLine(to: CGPoint(x: x, y: y + sy * radius))
            path.addQuadCurve(to: CGPoint(x: x + sx * radius, y: y), control: CGPoint(x: x, y: y))
            path.addLine(to: CGPoint(x: x + sx * (radius + run), y: y))
        }
        return path
    }
}

/// A soft elliptical glow with no hard edge, fading evenly toward every side, drifting down the window.
private struct ScanSweep: View {
    let side: CGFloat
    @State private var start = Date()

    var body: some View {
        TimelineView(.animation) { timeline in
            Canvas { context, size in
                let p = timeline.date.timeIntervalSince(start).truncatingRemainder(dividingBy: 2.4) / 2.4
                let eased = p * p * (3 - 2 * p)
                let band: CGFloat = 120
                let centre = CGPoint(x: size.width / 2, y: -band / 2 + eased * (size.height + band))
                let r = size.width / 2
                var glow = context
                glow.clip(to: Path(roundedRect: CGRect(origin: .zero, size: size), cornerRadius: 28, style: .continuous))
                glow.translateBy(x: centre.x, y: centre.y)
                glow.scaleBy(x: 1, y: band / size.width)
                glow.fill(Path(ellipseIn: CGRect(x: -r, y: -r, width: 2 * r, height: 2 * r)),
                          with: .radialGradient(Gradient(colors: [.white.opacity(0.16), .clear]), center: .zero, startRadius: 0, endRadius: r))
            }
        }
    }
}

private struct ScannerController: UIViewControllerRepresentable {
    let active: Bool
    let onScan: (String) -> Void
    let onFailure: () -> Void

    func makeUIViewController(context: Context) -> Controller {
        Controller(onScan: onScan, onFailure: onFailure)
    }
    func updateUIViewController(_ controller: Controller, context: Context) { controller.setActive(active) }

    final class Controller: UIViewController, DataScannerViewControllerDelegate {
        private let scanner = DataScannerViewController(recognizedDataTypes: [.barcode(symbologies: [.qr])],
            qualityLevel: .balanced, recognizesMultipleItems: false, isHighlightingEnabled: false)
        private let onScan: (String) -> Void
        private let onFailure: () -> Void
        private var delivered = false
        private var active = true
        func setActive(_ value: Bool) {
            active = value
            if value { delivered = false }
        }

        init(onScan: @escaping (String) -> Void, onFailure: @escaping () -> Void) {
            self.onScan = onScan
            self.onFailure = onFailure
            super.init(nibName: nil, bundle: nil)
        }
        required init?(coder: NSCoder) { nil }
        override func viewDidLoad() {
            super.viewDidLoad()
            scanner.delegate = self
            addChild(scanner)
            view.addSubview(scanner.view)
            scanner.view.frame = view.bounds
            scanner.view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
            scanner.didMove(toParent: self)
        }
        override func viewDidAppear(_ animated: Bool) {
            super.viewDidAppear(animated)
            do { try scanner.startScanning() }
            catch { onFailure() }
        }
        override func viewWillDisappear(_ animated: Bool) {
            scanner.stopScanning()
            super.viewWillDisappear(animated)
        }
        func dataScanner(_ dataScanner: DataScannerViewController, didAdd addedItems: [RecognizedItem], allItems: [RecognizedItem]) {
            guard active, !delivered else { return }
            for item in addedItems {
                if case .barcode(let barcode) = item, let value = barcode.payloadStringValue {
                    delivered = true
                    onScan(value)
                    return
                }
            }
        }
        func dataScanner(_ dataScanner: DataScannerViewController, becameUnavailableWithError error: DataScannerViewController.ScanningUnavailable) {
            onFailure()
        }
    }
}
