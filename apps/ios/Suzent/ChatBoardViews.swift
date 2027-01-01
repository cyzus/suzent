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
    @State private var briefOpen = false
    @State private var actionFailed = false
    @State private var sentReply: Int?
    @State private var editing: ReplyEdit?

    var body: some View {
        let rows = model.board.filter { $0.state != .idle || $0.todo?.kind == "review" }
        let projects = Array(Set((rows.compactMap(\.projectName) + model.nextSteps.compactMap(\.projectName)).filter { !$0.isEmpty })).sorted()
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
                            RegentFilterChip(label: String(localized: "All"), count: rows.count + model.nextSteps.count, active: active == nil) { project = nil }
                            ForEach(projects, id: \.self) { name in
                                RegentFilterChip(label: name, count: rows.filter { $0.projectName == name }.count + model.nextSteps.filter { $0.projectName == name }.count, active: active == name) {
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
                    HStack(spacing: 7) {
                        RegentMark(size: 17).accessibilityHidden(true)
                        Text("Suggested next steps") + Text(" · \(steps.count)")
                    }.suzentFont(13, weight: .semibold).foregroundStyle(Color.suzentMuted)
                        .accessibilityAddTraits(.isHeader)
                        .padding(.leading, ChatRowLead.edge).padding(.top, 16).sidebarListRow()
                    ForEach(steps) { step in
                        RegentStepCard(model: model, step: step, showProject: active == nil, onEdit: {
                            editing = ReplyEdit(text: step.message) { text in
                                await model.sendStep(step, text: text)
                            }
                        }) { start in
                            Task {
                                let ok = start ? await model.sendStep(step, text: step.message) : await model.dismissStep(step)
                                if ok {
                                    if start { dismiss() }
                                } else { actionFailed = true }
                            }
                        }.padding(.horizontal, 16).sidebarListRow()
                    }
                }
                if !running.isEmpty {
                    ChatListHeading(title: "Running", count: running.count).sidebarListRow()
                    rowsView(running, scope: "running")
                }
                let brief = RegentBrief(chats: model.board.filter { active == nil || $0.projectName == active },
                                        messages: model.selected?.messages ?? [])
                if let brief, brief.talkedToday {
                    DisclosureGroup(isExpanded: $briefOpen) {
                        DailyBriefCard(brief: brief, showTitle: false, open: open)
                    } label: {
                        Text("Daily brief").suzentFont(14, weight: .semibold)
                    }.padding(.horizontal, 16).sidebarListRow()
                }
                if waiting.isEmpty && running.isEmpty && reviews.isEmpty && steps.isEmpty && brief?.talkedToday != true {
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
            .overlay(alignment: .bottom) {
                if sentReply != nil {
                    SuzentToast(message: String(localized: "Reply sent"), systemImage: "checkmark")
                        .padding(16).allowsHitTesting(false)
                }
            }
            .task(id: sentReply) {
                guard sentReply != nil else { return }
                try? await Task.sleep(for: .seconds(3))
                if !Task.isCancelled { sentReply = nil }
            }
            .navigationTitle("Tasks")
            .sheet(item: $editing) { ReplyEditor(edit: $0) }
            .alert("Couldn’t update this suggestion", isPresented: $actionFailed) {
                Button("OK", role: .cancel) {}
            } message: { Text("Check the latest suggestions and try again.") }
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
                RegentTodoCard(model: model, row: row, todo: todo, editing: $editing, onSent: { sentReply = todo.id }) { actionFailed = true }
                    .padding(.horizontal, 16).padding(.bottom, 12).sidebarListRow()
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

struct ReplyEdit: Identifiable {
    let id = UUID()
    let text: String
    let send: @MainActor (String) async -> Bool
}

struct ReplyEditor: View {
    let edit: ReplyEdit
    @Environment(\.dismiss) private var dismiss
    @State private var text: String
    @State private var sending = false
    @State private var failed = false
    @FocusState private var focused: Bool

    init(edit: ReplyEdit) {
        self.edit = edit
        _text = State(initialValue: edit.text)
    }

    var body: some View {
        NavigationStack {
            VStack {
                TextEditor(text: $text).suzentFont(PresentationTokens.typeChat)
                    .focused($focused).disabled(sending)
                if failed { Text("Couldn’t send. Your edits are still here.").foregroundStyle(Color.suzentDanger) }
            }
            .padding(16).navigationTitle("Edit before sending").navigationBarTitleDisplayMode(.inline)
            .onAppear { focused = true }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() }.disabled(sending) }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Send") {
                        sending = true
                        Task {
                            if await edit.send(text.trimmingCharacters(in: .whitespacesAndNewlines)) { dismiss() }
                            else { failed = true; sending = false }
                        }
                    }.disabled(sending || text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
        }.interactiveDismissDisabled(sending).presentationDetents([.medium, .large])
    }
}

struct RegentTodoCard: View {
    let model: MobileModel
    let row: ChatBoardRow
    let todo: RegentTodo
    @Binding var editing: ReplyEdit?
    var onSent: () -> Void = {}
    let onFailure: () -> Void

    private func send(_ index: Int, text: String) async -> Bool {
        guard await model.answerTodo(row, option: index, text: text) else { return false }
        onSent()
        return true
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(todo.title).suzentFont(14, weight: .semibold)
            if let outcome = todo.outcome, !outcome.isEmpty {
                Text(outcome).suzentFont(13).foregroundStyle(Color.suzentMuted)
            }
            if model.canReply(to: row) {
                WrapLayout(spacing: 8) {
                    ForEach(Array(todo.options.enumerated()), id: \.offset) { index, option in
                        RegentReplyOption(option: option, edit: {
                            editing = ReplyEdit(text: option) { text in
                                await send(index, text: text)
                            }
                        }) {
                            Task {
                                if !(await send(index, text: option)) { onFailure() }
                            }
                        }.disabled(model.busy)
                    }
                }
            }
        }
    }
}

private struct RegentReplyOption: View {
    let option: String
    let edit: () -> Void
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
            }
            .accessibilityHint("Send now")
            .contextMenu { Button("Edit before sending", action: edit) }
            .accessibilityAction(named: Text("Edit before sending"), edit)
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

private struct RegentStepCard: View {
    let model: MobileModel
    let step: RegentStep
    let showProject: Bool
    let onEdit: () -> Void
    let act: (Bool) -> Void

    private var content: some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(step.title).suzentFont(15, weight: .semibold)
            Text(step.why).suzentFont(13).foregroundStyle(Color.suzentMuted)
                .lineLimit(model.canStartStep ? 2 : nil).lineSpacing(2).fixedSize(horizontal: false, vertical: true)
            if showProject, let project = step.projectName, !project.isEmpty {
                Text(project).suzentFont(11.5).foregroundStyle(Color.suzentMuted).padding(.top, 3)
            }
        }.padding(.horizontal, 14).padding(.vertical, 12).frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.control))
        .overlay(RoundedRectangle(cornerRadius: MobileRadius.control).strokeBorder(Color.suzentLine, lineWidth: 1))
        .contentShape(Rectangle())
    }

    var body: some View {
        Group {
            if model.canStartStep {
                Button { act(true) } label: { content }
                    .buttonStyle(.plain)
                    .disabled(model.streaming || model.selected?.isRunning == true)
                    .accessibilityHint("Start")
                    .accessibilityAction(named: Text("Edit before sending"), onEdit)
            } else { content }
        }
        .contextMenu {
            if model.canStartStep {
                Button("Edit before sending", action: onEdit)
                    .disabled(model.streaming || model.selected?.isRunning == true)
            }
            if model.canDismissStep { Button("Not this one") { act(false) } }
        }
        .swipeActions(edge: .trailing, allowsFullSwipe: false) {
            if model.canDismissStep { Button("Not this one") { act(false) }.tint(.secondary) }
        }
        .disabled(model.pendingStep != nil || model.busy)
        .overlay { if model.pendingStep == step.id { ProgressView().controlSize(.small) } }
    }
}

struct DailyBriefCard: View {
    let brief: RegentBrief
    var showTitle = true
    let open: (ChatBoardRow) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                if showTitle {
                    Text("Daily brief").suzentFont(15, weight: .semibold)
                    Spacer()
                }
                Text("Since \(brief.since.formatted(.dateTime.month().day()))")
                    .suzentFont(12).foregroundStyle(Color.suzentMuted)
            }
            ForEach(brief.items) { row in
                Button { open(row) } label: {
                    HStack(alignment: .top, spacing: 8) {
                        ChatStatusMark(kind: row.state == .resolved || row.todo?.kind == "review" ? "resolved" : "idle")
                            .frame(width: 14, height: 18)
                        VStack(alignment: .leading, spacing: 3) {
                            Text(row.title).suzentFont(14, weight: .medium).lineLimit(2)
                            if let summary = row.todo?.outcome ?? row.summary, !summary.isEmpty {
                                Text(summary).suzentFont(13).foregroundStyle(Color.suzentMuted).lineLimit(2)
                            }
                        }
                        Spacer(minLength: 2)
                        if let number = row.pr?.number {
                            Text("#\(number)").suzentFont(12).foregroundStyle(Color.suzentMuted)
                        }
                        Image(systemName: "chevron.right").font(.system(size: 11)).foregroundStyle(Color.suzentMuted).padding(.top, 4)
                    }.frame(minHeight: 44).contentShape(Rectangle())
                }.buttonStyle(.plain)
            }
            HStack(spacing: 12) {
                if brief.more > 0 { Text("\(brief.more) more") }
                if brief.running > 0 { Text("\(brief.running) running") }
                if brief.waiting > 0 { Text("\(brief.waiting) waiting") }
            }.suzentFont(12).foregroundStyle(Color.suzentMuted)
        }.padding(14)
            .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.control))
            .overlay(RoundedRectangle(cornerRadius: MobileRadius.control).strokeBorder(Color.suzentLine, lineWidth: 1))
    }
}
