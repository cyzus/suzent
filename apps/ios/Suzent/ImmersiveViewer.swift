import SwiftUI
import UIKit
import SuzentCore

/// A full-screen media viewer on black, for use as a full-screen cover. The toolbar and footer stay put while the
/// content pages or zooms, and dragging the content up or down puts it away, uncovering the screen behind.
struct ImmersiveViewer<Content: View, Toolbar: View, Footer: View>: View {
    /// False while an image is zoomed, so it keeps its own panning.
    let canDrag: Bool
    @ViewBuilder let content: () -> Content
    @ViewBuilder let toolbar: (Binding<String?>) -> Toolbar
    @ViewBuilder let footer: () -> Footer
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var offset: CGSize = .zero
    @State private var height: CGFloat = 0
    @State private var closing = false
    @State private var saveNote: String?

    init(canDrag: Bool, @ViewBuilder content: @escaping () -> Content,
         @ViewBuilder toolbar: @escaping (Binding<String?>) -> Toolbar,
         @ViewBuilder footer: @escaping () -> Footer = { EmptyView() }) {
        self.canDrag = canDrag
        self.content = content
        self.toolbar = toolbar
        self.footer = footer
    }

    /// 0 at rest, 1 once the content is half a screen away.
    private var progress: CGFloat { height == 0 ? 0 : min(abs(offset.height) / (height / 2), 1) }
    private var controlsOpacity: CGFloat { max(1 - 4 * progress, 0) }

    var body: some View {
        VStack(spacing: 0) {
            content()
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .scaleEffect(1 - 0.2 * progress).offset(offset)
                .overlay(alignment: .top) { toolbar($saveNote).opacity(controlsOpacity) }
                .overlay(alignment: .bottom) { SaveNote(text: $saveNote).padding(.bottom, 24) }
            footer().opacity(controlsOpacity)
        }
        .background {
            GeometryReader { geometry in
                Color.black.opacity(1 - progress)
                    .onChange(of: geometry.size.height, initial: true) { _, value in height = value }
            }.ignoresSafeArea()
        }
        .background(VerticalPanHost(enabled: canDrag && !closing, onChange: { offset = $0 }, onEnd: release))
        .presentationBackground(.clear)
    }

    private func release(translation: CGSize, velocity: CGFloat) {
        guard SwipeAxisLock.commits(offset: translation.height, velocity: velocity) else {
            withAnimation(reduceMotion ? nil : .spring(duration: 0.28, bounce: 0)) { offset = .zero }
            return
        }
        closing = true
        guard !reduceMotion else { dismiss(); return }
        withAnimation(.easeOut(duration: 0.18)) {
            offset = CGSize(width: translation.width, height: translation.height < 0 ? -height : height)
        } completion: {
            // The content is already off screen, so the cover must not slide down as well.
            var transaction = Transaction()
            transaction.disablesAnimations = true
            withTransaction(transaction) { dismiss() }
        }
    }
}

/// Watches for a one-finger vertical drag anywhere in the presented screen, without taking other touches.
private struct VerticalPanHost: UIViewRepresentable {
    let enabled: Bool
    let onChange: (CGSize) -> Void
    /// The final translation, and the vertical velocity in points per second. Both are zero when cancelled.
    let onEnd: (CGSize, CGFloat) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(enabled: enabled) }

    func makeUIView(context: Context) -> HostView {
        let view = HostView(pan: context.coordinator.pan)
        update(context.coordinator)
        return view
    }

    func updateUIView(_ view: HostView, context: Context) { update(context.coordinator) }

    static func dismantleUIView(_ view: HostView, coordinator: Coordinator) {
        coordinator.pan.view?.removeGestureRecognizer(coordinator.pan)
    }

    private func update(_ coordinator: Coordinator) {
        coordinator.enabled = enabled
        coordinator.onChange = onChange
        coordinator.onEnd = onEnd
    }

    final class HostView: UIView {
        private let pan: UIPanGestureRecognizer

        init(pan: UIPanGestureRecognizer) {
            self.pan = pan
            super.init(frame: .zero)
            isUserInteractionEnabled = false
        }

        required init?(coder: NSCoder) { return nil }

        /// Attaches to the presented controller's view, an ancestor of the pager and the image, so it sees all their touches.
        override func didMoveToWindow() {
            super.didMoveToWindow()
            guard window != nil else { return }
            var responder: UIResponder? = self
            while let current = responder {
                if let controller = current as? UIViewController {
                    controller.view.addGestureRecognizer(pan)
                    return
                }
                responder = current.next
            }
        }
    }

    @MainActor final class Coordinator: NSObject, UIGestureRecognizerDelegate {
        let pan = UIPanGestureRecognizer()
        var enabled: Bool
        var onChange: ((CGSize) -> Void)?
        var onEnd: ((CGSize, CGFloat) -> Void)?

        init(enabled: Bool) {
            self.enabled = enabled
            super.init()
            pan.maximumNumberOfTouches = 1
            pan.delegate = self
            pan.addTarget(self, action: #selector(panned))
        }

        func gestureRecognizerShouldBegin(_ gestureRecognizer: UIGestureRecognizer) -> Bool {
            guard enabled else { return false }
            let travel = pan.translation(in: pan.view)
            let velocity = pan.velocity(in: pan.view)
            return !SwipeAxisLock.angleIsHorizontal(dx: travel.x, dy: travel.y, vx: velocity.x, vy: velocity.y)
        }

        func gestureRecognizer(_ gestureRecognizer: UIGestureRecognizer,
                               shouldRecognizeSimultaneouslyWith other: UIGestureRecognizer) -> Bool {
            // The pager's own pan is exclusive with this one, so a drag either turns the page or puts the viewer away.
            !(other is UIPanGestureRecognizer)
        }

        @objc private func panned() {
            let travel = pan.translation(in: pan.view)
            let translation = CGSize(width: travel.x, height: travel.y)
            switch pan.state {
            case .began, .changed: onChange?(translation)
            case .ended: onEnd?(translation, pan.velocity(in: pan.view).y)
            case .cancelled, .failed: onEnd?(.zero, 0)
            default: break
            }
        }
    }
}
