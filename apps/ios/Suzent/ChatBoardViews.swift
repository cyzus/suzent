import SwiftUI
import SuzentCore

/// The desktop's board marks: an outline square while a chat waits on a reply, a yellow one while it needs
/// an answer or approval, blue while it runs, and green once resolved.
struct ChatBoardMark: View {
    let row: ChatBoardRow
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var dim = false

    var body: some View {
        RoundedRectangle(cornerRadius: 2, style: .continuous)
            .fill(fill)
            .overlay {
                RoundedRectangle(cornerRadius: 2, style: .continuous)
                    .strokeBorder(outline, lineWidth: row.state == .waiting && !row.blocksChat ? 2 : 1)
            }
            .frame(width: 10, height: 10)
            .opacity(row.state == .running && dim ? 0.35 : 1)
            .onAppear {
                guard row.state == .running, !reduceMotion else { return }
                withAnimation(.easeInOut(duration: 0.9).repeatForever(autoreverses: true)) { dim = true }
            }
            .accessibilityHidden(true)
    }

    private var fill: Color {
        switch row.state {
        case .waiting: row.blocksChat ? Color.suzentYellow : .clear
        case .running: Color.suzentLink
        case .idle: Color.suzentMuted.opacity(0.35)
        case .resolved: Color(presentation: PresentationTokens.green)
        }
    }

    private var outline: Color {
        switch row.state {
        case .waiting: row.blocksChat ? Color.black.opacity(0.25) : Color.suzentMuted
        case .resolved: Color.black.opacity(0.15)
        default: .clear
        }
    }
}

/// One chat on the home board: its mark and thread spine, title and age, why it waits or where it stands,
/// and its task progress. Swipe to resolve it, or to reopen a resolved one.
struct ChatBoardRowView: View {
    let row: ChatBoardRow
    var selected = false
    let enabled: Bool
    let canManage: Bool
    let resolve: (Bool) -> Void
    let open: () -> Void
    @State private var swiped = 0

    /// Desktop parity: a pending question or approval has to be answered in the chat first.
    private var resolvable: Bool { row.state != .resolved && !row.blocksChat }
    private var compact: Bool { row.state != .waiting }

    var body: some View {
        Button(action: open) {
            HStack(alignment: .top, spacing: 10) {
                VStack(spacing: 5) {
                    ChatBoardMark(row: row).padding(.top, 4)
                    Rectangle().fill(Color.suzentLine).frame(width: 1.5).frame(maxHeight: .infinity)
                }.frame(width: 12)
                VStack(alignment: .leading, spacing: 3) {
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text(row.title).suzentFont(PresentationTokens.typeCaption, weight: .semibold)
                            .foregroundStyle(Color.suzentText).lineLimit(1).truncationMode(.tail)
                        Spacer(minLength: 0)
                        if let stamp { Text(stamp).suzentFont(11, weight: .medium).monospacedDigit().foregroundStyle(Color.suzentMuted).lineLimit(1) }
                    }
                    if let reason {
                        Text(reason).suzentFont(12.5)
                            .foregroundStyle(row.state == .waiting ? Color.suzentText : Color.suzentMuted)
                            .lineLimit(compact ? 1 : 2).fixedSize(horizontal: false, vertical: true)
                    }
                    if let meta {
                        Text(meta).suzentFont(11, weight: .medium).monospacedDigit()
                            .foregroundStyle(Color.suzentMuted).lineLimit(1).truncationMode(.tail)
                    }
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, 12).padding(.vertical, 9)
            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading).contentShape(Rectangle())
        }.buttonStyle(ChatRowButtonStyle(selected: selected)).disabled(!enabled)
            .contentShape(.contextMenuPreview, Rectangle())
            .contextMenu {
                if enabled {
                    Button(action: open) { Label("Open chat", systemImage: "bubble.left") }
                    if canManage {
                        if row.state == .resolved {
                            Button { resolve(false) } label: { Label("Reopen", systemImage: "arrow.uturn.backward") }
                        } else {
                            Button { resolve(true) } label: { Label("Mark resolved", systemImage: "checkmark") }
                                .disabled(!resolvable)
                        }
                    }
                }
            }
            .directionalSwipe(enabled: enabled && canManage,
                leading: row.state == .resolved ? SuzentSwipeAction(title: "Reopen", systemImage: "arrow.uturn.backward",
                    tint: Color.suzentMuted, ink: Color.suzentText) { swiped += 1; resolve(false) } : nil,
                trailing: resolvable ? SuzentSwipeAction(title: "Resolve", systemImage: "checkmark",
                    tint: Color(presentation: PresentationTokens.green), ink: .black) { swiped += 1; resolve(true) } : nil)
            .suzentFeedback(.success, trigger: swiped)
            .accessibilityElement(children: .combine)
            .accessibilityValue(Text(stateLabel))
            .accessibilityActions {
                if enabled && canManage {
                    if row.state == .resolved { Button("Reopen") { resolve(false) } }
                    else if resolvable { Button("Mark resolved") { resolve(true) } }
                }
            }
    }

    private var stamp: String? { row.lastActiveAt.flatMap(suzentParseDate).map(mailboxRelativeStamp) }

    private var reason: String? {
        let text = row.state == .waiting ? (row.waitingReason ?? row.summary ?? waitingLabel) : row.summary
        return text.map { $0.replacingOccurrences(of: "**", with: "").replacingOccurrences(of: "`", with: "") }
    }

    private var waitingLabel: String? {
        switch row.waitingKind {
        case "question": String(localized: "Asked you")
        case "approval": String(localized: "Needs approval")
        case "task": String(localized: "Blocked")
        case "reply": String(localized: "Your turn")
        default: nil
        }
    }

    private var stateLabel: String {
        switch row.state {
        case .waiting: waitingLabel ?? String(localized: "Waiting on you")
        case .running: String(localized: "Running")
        case .idle: String(localized: "Idle")
        case .resolved: String(localized: "Resolved")
        }
    }

    private var meta: String? {
        var parts: [String] = []
        if row.state == .waiting, let waitingLabel { parts.append(waitingLabel) }
        let total = row.openTasks + row.doneTasks
        if total > 0 { parts.append(String(localized: "\(row.doneTasks)/\(total) tasks")) }
        if let project = row.projectName { parts.append(project) }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }
}

/// A board section's heading, like the desktop's: a label and how many chats it holds.
struct ChatBoardHeading: View {
    let title: LocalizedStringKey
    let count: Int

    var body: some View {
        HStack {
            Text(title).textCase(.uppercase).tracking(1.6)
            Spacer()
            Text("\(count)").monospacedDigit()
        }
        .suzentFont(PresentationTokens.typeSidebarSection, weight: .heavy)
        .foregroundStyle(Color.suzentMuted)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isHeader)
    }
}
