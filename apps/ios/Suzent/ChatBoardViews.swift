import SwiftUI
import SuzentCore

extension ChatBoardRow {
    /// The mark beside the title, or nil for a chat that only waits on a reply: its section heading says so.
    var markKind: String? { state == .waiting ? (blocksChat ? waitingKind : nil) : state.rawValue }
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
                        if let kind = row.markKind { ChatStatusMark(kind: kind) }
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

/// A chat stopped on a question or a tool approval, as a card at the top of the home list: what it asks, and a button
/// that takes you to answer it. It has no resolve, since the answer has to be given in the chat.
struct ChatBoardWaitingCard: View {
    let row: ChatBoardRow
    var selected = false
    let enabled: Bool
    let open: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Button(action: open) {
                VStack(alignment: .leading, spacing: 4) {
                    HStack(alignment: .center, spacing: 8) {
                        Text(row.title).suzentFont(16, weight: .semibold)
                            .foregroundStyle(Color.suzentText).lineLimit(1).truncationMode(.tail)
                        Spacer(minLength: 0)
                        if let kind = row.markKind { ChatStatusMark(kind: kind) }
                        if let stamp { Text(stamp).suzentFont(12.5, weight: .medium).monospacedDigit().foregroundStyle(Color.suzentMuted).lineLimit(1) }
                    }
                    if let reason {
                        Text(reason).suzentFont(14).foregroundStyle(Color.suzentMuted)
                            .lineLimit(2).fixedSize(horizontal: false, vertical: true)
                    }
                }.frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
            }.buttonStyle(.plain)
            Button(action: open) {
                Text(row.waitingKind == "approval" ? "Review" : "Answer")
                    .suzentFont(13, weight: .semibold).foregroundStyle(Color.black)
                    .padding(.horizontal, 12).frame(minHeight: 32)
                    .background(Color.suzentYellow, in: RoundedRectangle(cornerRadius: MobileRadius.control))
                    .padding(.vertical, 6).contentShape(Rectangle())
            }.buttonStyle(.plain)
        }
        .padding(.horizontal, 14).padding(.top, 12).padding(.bottom, 6)
        .background(selected ? Color.suzentText.opacity(0.07) : Color.clear, in: RoundedRectangle(cornerRadius: MobileRadius.card))
        .overlay(RoundedRectangle(cornerRadius: MobileRadius.card).stroke(Color.suzentLine, lineWidth: 1))
        .padding(.vertical, 4)
        .disabled(!enabled)
        .accessibilityElement(children: .contain)
        .accessibilityValue(Text(waitingLabel))
    }

    private var stamp: String? { row.lastActiveAt.flatMap(suzentParseDate).map { chatListStamp($0) } }

    private var reason: String? {
        (row.waitingReason ?? row.summary ?? waitingLabel)
            .map { $0.replacingOccurrences(of: "**", with: "").replacingOccurrences(of: "`", with: "") }
    }

    private var waitingLabel: String {
        row.waitingKind == "approval" ? String(localized: "Needs approval") : String(localized: "Asked you")
    }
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

/// Regent's tasks on a page of their own, opened from its chat: the work it coordinates, as on desktop's Regent
/// sidebar, without the plain recent chats the home list also carries. Waiting comes first, questions and approvals
/// ahead; resolved chats fold away at the end.
struct RegentBoardPage: View {
    let model: MobileModel
    let open: (ChatBoardRow) -> Void
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var project: String?
    @State private var resolvedOpen = false

    var body: some View {
        let rows = model.board.filter { $0.state != .idle || $0.todo?.kind == "review" }
        let projects = Array(Set(rows.compactMap { $0.projectName?.isEmpty == false ? $0.projectName : nil })).sorted()
        let active = project.flatMap { projects.contains($0) ? $0 : nil }
        let shown = active == nil ? rows : rows.filter { $0.projectName == active }
        let waiting = shown.filter { $0.state == .waiting }.enumerated()
            .sorted { ($0.element.blocksChat ? 0 : 1, $0.offset) < ($1.element.blocksChat ? 0 : 1, $1.offset) }.map(\.element)
        let reviews = shown.filter { $0.todo?.kind == "review" }
        let steps = model.nextSteps.filter { active == nil || $0.projectName == active }
        let running = shown.filter { $0.state == .running }
        let resolved = shown.filter { $0.state == .resolved }
        NavigationStack {
            List {
                if projects.count > 1 {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 6) {
                            RegentFilterChip(label: String(localized: "All"), count: rows.count, active: active == nil) { project = nil }
                            ForEach(projects, id: \.self) { name in
                                RegentFilterChip(label: name, count: rows.filter { $0.projectName == name }.count, active: active == name) {
                                    project = active == name ? nil : name
                                }
                            }
                        }.padding(.horizontal, 16)
                    }
                    .listRowInsets(EdgeInsets(top: 12, leading: 0, bottom: 4, trailing: 0))
                    .listRowSeparator(.hidden).listRowBackground(Color.clear)
                }
                if !waiting.isEmpty {
                    ChatListHeading(title: "Waiting on you", count: waiting.count).sidebarListRow()
                    rowsView(waiting, scope: "waiting")
                }
                if !reviews.isEmpty {
                    ChatListHeading(title: "Ready for review", count: reviews.count).sidebarListRow()
                    rowsView(reviews, scope: "reviews")
                }
                if !steps.isEmpty {
                    ChatListHeading(title: "Suggested next steps", count: steps.count).sidebarListRow()
                    ForEach(steps) { step in
                        VStack(alignment: .leading, spacing: 4) {
                            if let project = step.projectName { Text(project).suzentFont(12).foregroundStyle(Color.suzentMuted) }
                            Text(step.title).suzentFont(15, weight: .semibold)
                            Text(step.why).suzentFont(14).foregroundStyle(Color.suzentMuted)
                        }.padding(16).sidebarListRow()
                    }
                }
                if !running.isEmpty {
                    ChatListHeading(title: "Running", count: running.count).sidebarListRow()
                    rowsView(running, scope: "running")
                }
                if waiting.isEmpty && running.isEmpty && reviews.isEmpty && steps.isEmpty {
                    SuzentEmptyState(systemImage: "list.clipboard", message: "No conversations are waiting or running.")
                        .padding(.top, 24).sidebarListRow()
                }
                if !resolved.isEmpty {
                    Button {
                        withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.18)) { resolvedOpen.toggle() }
                    } label: {
                        HStack(spacing: 0) {
                            Text("Resolved")
                            Text(" · \(resolved.count)").monospacedDigit()
                            Image(systemName: "chevron.right").font(.system(size: 10, weight: .bold)).padding(.leading, 6)
                                .rotationEffect(.degrees(resolvedOpen ? 90 : 0))
                        }.suzentFont(13, weight: .semibold).foregroundStyle(Color.suzentMuted)
                            .padding(.leading, ChatRowLead.edge)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading).contentShape(Rectangle())
                    }.buttonStyle(.plain)
                        .accessibilityValue(resolvedOpen ? Text("Expanded") : Text("Collapsed"))
                        .sidebarListRow()
                    if resolvedOpen { rowsView(resolved, scope: "resolved") }
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .background(Color.suzentBackground)
            .navigationTitle("Tasks")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button { dismiss() } label: { Image(systemName: "chevron.left") }.accessibilityLabel("Back")
                }
            }
        }
    }

    private func rowsView(_ rows: [ChatBoardRow], scope: String) -> some View {
        ForEach(rows.map { ("\(scope):\($0.id)", $0) }, id: \.0) { item in
            let row = item.1
            ChatBoardRowView(row: row, enabled: !model.busy, canManage: model.device?.permissions.manageChats == true,
                             resolve: { resolved in Task { await model.resolveBoardChat(row.chatId, resolved: resolved) } }) {
                open(row)
            }.sidebarListRow(2)
            if let todo = row.todo {
                RegentTodoCard(todo: todo, canReply: !model.busy && model.device?.permissions.send == true) { option in
                    model.prepareReply(row, option: option)
                    open(row)
                }.padding(.horizontal, 16).padding(.bottom, 12).sidebarListRow()
            }
        }
    }
}

/// A project filter for Regent's work: inked when it is the one applied.
struct RegentFilterChip: View {
    let label: String
    let count: Int
    let active: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text("\(label) · \(count)")
                .suzentFont(PresentationTokens.typeMeta, weight: active ? .bold : .medium)
                .monospacedDigit()
                .foregroundStyle(active ? Color.suzentTabBlockText : Color.suzentText)
                .padding(.horizontal, 10).padding(.vertical, 6)
                .background(active ? Color.suzentTabBlock : Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous).strokeBorder(active ? Color.suzentTabBlock : Color.suzentLine, lineWidth: 1))
        }
        .buttonStyle(.plain)
    }
}

struct RegentTodoCard: View {
    let todo: RegentTodo
    var canReply = true
    let choose: (String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(todo.title).suzentFont(14, weight: .semibold)
            if let outcome = todo.outcome, !outcome.isEmpty {
                Text(outcome).suzentFont(13).foregroundStyle(Color.suzentMuted)
            }
            if canReply {
                ForEach(Array(todo.options.enumerated()), id: \.offset) { _, option in
                    RegentReplyOption(option: option) { choose(option) }
                }
            }
        }
    }
}

private struct RegentReplyOption: View {
    let option: String
    let choose: () -> Void
    @State private var expanded = false
    @State private var fullHeight: CGFloat = 0
    @State private var visibleHeight: CGFloat = 0

    var body: some View {
        HStack(spacing: 0) {
            Button(action: choose) {
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Image(systemName: "arrow.up.right").foregroundStyle(Color.suzentMuted)
                    Text(option).lineLimit(expanded ? nil : 2).fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { visibleHeight = $0 }
                        .background {
                            Text(option).fixedSize(horizontal: false, vertical: true).hidden()
                                .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { fullHeight = $0 }
                        }
                }.multilineTextAlignment(.leading).padding(12).frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
            }.accessibilityHint("Add to draft")
            if expanded || (visibleHeight > 0 && fullHeight > visibleHeight + 0.5) {
                Button { expanded.toggle() } label: {
                    Image(systemName: expanded ? "chevron.up" : "chevron.down").frame(width: 44, height: 44)
                }.accessibilityLabel(expanded ? Text("Show less") : Text("Show full text"))
            }
        }.buttonStyle(.plain).suzentFont(14)
            .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.control))
            .overlay(RoundedRectangle(cornerRadius: MobileRadius.control).strokeBorder(Color.suzentLine, lineWidth: 1))
    }
}
