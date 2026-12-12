import SwiftUI
import SuzentCore

struct SuzentSegmentedTabs<Selection: Hashable>: View {
    let options: [Selection]
    @Binding var selection: Selection
    var enabled = true
    let title: (Selection) -> LocalizedStringKey
    @Namespace private var slider
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        HStack(spacing: 0) {
            ForEach(options, id: \.self) { option in
                let selected = selection == option
                Button {
                    withAnimation(reduceMotion ? nil : .easeOut(duration: 0.3)) { selection = option }
                } label: {
                    Text(title(option)).suzentFont(PresentationTokens.typeCaption, weight: selected ? .semibold : .regular)
                        .lineLimit(1).minimumScaleFactor(0.8)
                        .foregroundStyle(selected ? Color.suzentTabBlockText : Color.suzentMuted)
                        .frame(maxWidth: .infinity, minHeight: 40)
                        .background {
                            if selected {
                                RoundedRectangle(cornerRadius: max(PresentationTokens.radiusControl - 3, 0), style: .continuous)
                                    .fill(Color.suzentTabBlock)
                                    .matchedGeometryEffect(id: "selection", in: slider)
                            }
                        }
                        .contentShape(Rectangle())
                }.buttonStyle(.plain).disabled(!enabled)
                    .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
            }
        }.padding(3)
            .background(Color.suzentTabTrack, in: RoundedRectangle(cornerRadius: PresentationTokens.radiusControl, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: PresentationTokens.radiusControl, style: .continuous)
                .strokeBorder(Color.suzentOutline, lineWidth: 1))
            .opacity(enabled ? 1 : PresentationTokens.disabledAlpha)
            .dynamicTypeSize(...DynamicTypeSize.accessibility2)
    }
}

/// Light text tabs for filtering a phone list: the chosen one in bold ink, the rest muted, no frame.
/// The Chats and Inbox tabs share it so their filters read the same way.
struct SuzentTextTabs<Selection: Hashable>: View {
    let options: [Selection]
    @Binding var selection: Selection
    var enabled = true
    let title: (Selection) -> LocalizedStringKey

    var body: some View {
        HStack(spacing: 4) {
            ForEach(options, id: \.self) { option in
                let selected = selection == option
                Button { selection = option } label: {
                    Text(title(option)).suzentFont(14, weight: selected ? .bold : .medium)
                        .foregroundStyle(selected ? Color.suzentText : Color.suzentMuted)
                        .padding(.horizontal, 12).frame(minHeight: 44).contentShape(Rectangle())
                }.buttonStyle(.plain).disabled(!enabled)
                    .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
            .opacity(enabled ? 1 : PresentationTokens.disabledAlpha)
            .accessibilityElement(children: .contain)
    }
}
