import SwiftUI
import SuzentCore

/// The desktop's board marks, drawn as small solid dots on the phone: yellow while a chat needs an answer or approval,
/// blue while it runs, and green once resolved. A chat that only waits on a reply gets none: its section heading says so.
struct ChatBoardMark: View {
    let row: ChatBoardRow
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var dim = false

    static func shows(_ row: ChatBoardRow) -> Bool { !(row.state == .waiting && !row.blocksChat) }

    var body: some View {
        Circle()
            .fill(fill)
            .frame(width: 8, height: 8)
            .opacity(row.state == .running && dim ? 0.35 : 1)
            .onAppear {
                guard row.state == .running, !reduceMotion else { return }
                withAnimation(.easeInOut(duration: 0.9).repeatForever(autoreverses: true)) { dim = true }
            }
            .accessibilityHidden(true)
    }

    private var fill: Color {
        switch row.state {
        case .waiting: Color.suzentYellow
        case .running: Color.suzentLink
        case .idle: Color.suzentMuted.opacity(0.35)
        case .resolved: Color(presentation: PresentationTokens.green)
        }
    }
}

/// One chat on the home board, drawn like every other chat row: its mark in the shared leading column,
/// title and age, why it waits or where it stands, and its task progress. Swipe to resolve it, or to reopen a resolved one.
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
            HStack(alignment: .top, spacing: 0) {
                VStack(alignment: .leading, spacing: 3) {
                    HStack(alignment: .center, spacing: 8) {
                        Text(row.title).suzentFont(16.5, weight: .medium)
                            .foregroundStyle(Color.suzentText).lineLimit(1).truncationMode(.tail)
                        Spacer(minLength: 0)
                        if ChatBoardMark.shows(row) { ChatBoardMark(row: row) }
                        if let stamp { Text(stamp).suzentFont(12.5, weight: .medium).monospacedDigit().foregroundStyle(Color.suzentMuted).lineLimit(1) }
                    }
                    if let reason {
                        Text(reason).suzentFont(14.5)
                            .foregroundStyle(row.state == .waiting ? Color.suzentText : Color.suzentMuted)
                            .lineLimit(compact ? 1 : 2).fixedSize(horizontal: false, vertical: true)
                    }
                    if hasMeta {
                        // Icons instead of dot-joined words: the section heading and the mark already say why it waits.
                        HStack(spacing: 14) {
                            if taskTotal > 0 {
                                HStack(spacing: 5) {
                                    TaskProgressRing(done: row.doneTasks, total: taskTotal)
                                    Text(verbatim: "\(row.doneTasks)/\(taskTotal)").monospacedDigit()
                                }.accessibilityElement(children: .ignore)
                                    .accessibilityLabel(Text("\(row.doneTasks)/\(taskTotal) tasks"))
                            }
                            if let project = row.projectName {
                                HStack(spacing: 4) {
                                    Image(systemName: "folder").font(.system(size: 11, weight: .medium)).accessibilityHidden(true)
                                    Text(project).lineLimit(1).truncationMode(.tail)
                                }
                            }
                        }
                        .suzentFont(12.5, weight: .medium).foregroundStyle(Color.suzentMuted).padding(.top, 2)
                    }
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, 12).padding(.vertical, 12)
            .frame(maxWidth: .infinity, minHeight: 58, alignment: .leading).contentShape(Rectangle())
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

    private var stamp: String? { row.lastActiveAt.flatMap(suzentParseDate).map { chatListStamp($0) } }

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

    private var taskTotal: Int { row.openTasks + row.doneTasks }

    private var hasMeta: Bool { taskTotal > 0 || row.projectName != nil }
}

/// A small ring that fills as a chat's tasks are done.
struct TaskProgressRing: View {
    let done: Int
    let total: Int

    var body: some View {
        ZStack {
            Circle().stroke(Color.suzentMuted.opacity(0.3), lineWidth: 2)
            Circle().trim(from: 0, to: total > 0 ? CGFloat(done) / CGFloat(total) : 0)
                .stroke(Color.suzentMuted, style: StrokeStyle(lineWidth: 2, lineCap: .round))
                .rotationEffect(.degrees(-90))
        }.frame(width: 11, height: 11).accessibilityHidden(true)
    }
}

/// Every chat row on the home list shares one leading column, so pins and board marks line up and
/// plain chats start at the same edge.
enum ChatRowLead {
    static let width: CGFloat = 12
    static let spacing: CGFloat = 10
    /// The rows' left edge, where the leading column starts; headings line up with it.
    static let edge: CGFloat = 12
}

/// A quiet sentence-case heading for the home list, on the rows' left edge, with an optional count after a dot.
struct ChatListHeading: View {
    let title: Text
    var count: Int? = nil

    init(title: LocalizedStringKey, count: Int? = nil) {
        self.title = Text(title)
        self.count = count
    }

    init(verbatim: String) {
        title = Text(verbatim: verbatim)
    }

    var body: some View {
        HStack(spacing: 0) {
            title
            if let count { Text(" · \(count)").monospacedDigit() }
        }
        .suzentFont(13, weight: .semibold)
        .foregroundStyle(Color.suzentMuted)
        .padding(.leading, ChatRowLead.edge)
        .padding(.top, 10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isHeader)
    }
}

/// A chat's time as a messaging app shows it: the clock today, then yesterday, the weekday within the week,
/// the date this year, and the full short date before that.
func chatListStamp(_ date: Date, calendar: Calendar = .current, now: Date = .now) -> String {
    if calendar.isDate(date, inSameDayAs: now) { return date.formatted(date: .omitted, time: .shortened) }
    let day = calendar.startOfDay(for: date)
    let days = calendar.dateComponents([.day], from: day, to: calendar.startOfDay(for: now)).day ?? 0
    if days == 1 { return String(localized: "Yesterday") }
    if days > 1 && days < 7 { return date.formatted(.dateTime.weekday(.abbreviated)) }
    if calendar.isDate(date, equalTo: now, toGranularity: .year) { return date.formatted(.dateTime.month(.abbreviated).day()) }
    return date.formatted(date: .numeric, time: .omitted)
}
