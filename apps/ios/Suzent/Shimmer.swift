import SwiftUI

/// A loading placeholder: the selection tint with a soft highlight sweeping across, still when Reduce Motion is on.
struct SuzentShimmer<S: Shape>: View {
    let shape: S
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    init(shape: S) { self.shape = shape }

    var body: some View {
        shape.fill(Color.suzentSelection)
            .overlay {
                if !reduceMotion {
                    TimelineView(.animation) { context in
                        let period = 1.3
                        let sweep = -1 + 3 * context.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: period) / period
                        LinearGradient(colors: [.clear, Color.suzentText.opacity(0.06), .clear],
                                       startPoint: UnitPoint(x: sweep - 0.5, y: 0), endPoint: UnitPoint(x: sweep + 0.5, y: 0.3))
                    }
                }
            }
            .clipShape(shape)
            .accessibilityHidden(true)
    }
}

extension SuzentShimmer where S == RoundedRectangle {
    init() { self.init(shape: RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous)) }
}
