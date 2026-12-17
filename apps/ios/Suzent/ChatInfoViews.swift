import SwiftUI
import SuzentCore

/// The desktop sidebar's plan and context sections, sized for a phone sheet or the iPad inspector column.
struct ChatInfoPanel: View {
    let model: MobileModel
    let chatID: String
    /// Opens a chat from Regent's work queue in place of Regent's.
    var openChat: (String, String) -> Void = { _, _ in }
    /// Jumps to the Inbox tab from Regent's unread mailbox preview.
    var openInbox: (() -> Void)? = nil
    @State private var overview: ChatOverview?
    @State private var loaded = false
    @State private var refreshNonce = 0

    private var running: Bool { model.streaming || model.selected?.isRunning == true }
    private var canManage: Bool { model.device?.permissions.manageChats == true }

    private func reloadNow() async {
        if let next = await model.overview(chatID) { overview = next }
        loaded = true
    }

    var body: some View {
        VStack(spacing: 0) {
            // Closing is the sheet's drag or the header toggle, so the title stands alone.
            Text(model.selected?.isRegent == true ? LocalizedStringKey("Regent") : LocalizedStringKey("Conversation info"))
                .suzentFont(PresentationTokens.typeControl, weight: .semibold)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .padding(.horizontal, PresentationTokens.spacePage).padding(.top, 8)
                .accessibilityAddTraits(.isHeader)
            Rectangle().fill(Color.suzentOutline).frame(height: PresentationTokens.borderWidthHeavy)
            ScrollView {
                VStack(alignment: .leading, spacing: PresentationTokens.spaceLarge) {
                    if let overview {
                        if model.selected?.isRegent == true {
                            RegentWorkQueue(
                                rows: overview.workQueue,
                                canManage: canManage,
                                openChat: openChat,
                                onResolve: { targetID in
                                    if await model.resolveQueuedChat(targetID) { await reloadNow() }
                                }
                            )
                            if let panel = overview.regentPanel {
                                RegentAutomationSection(
                                    panel: panel,
                                    canManage: canManage,
                                    onToggleHeartbeat: { enabled in
                                        if await model.setRegentHeartbeat(enabled) { await reloadNow() }
                                    },
                                    onCancelWakeup: { jobID in
                                        if await model.cancelRegentWakeup(jobID) { await reloadNow() }
                                    }
                                )
                                RegentMailboxSection(
                                    panel: panel,
                                    openInbox: openInbox,
                                    onMarkRead: { itemID in
                                        if await model.markMailboxItemRead(itemID) { await reloadNow() }
                                    }
                                )
                            }
                        }
                        else { PlanSection(overview: overview) }
                        ContextSection(context: overview.context)
                    } else if loaded {
                        Text("Conversation info is unavailable right now.").foregroundStyle(Color.suzentMuted)
                    } else {
                        ProgressView().frame(maxWidth: .infinity).padding(.top, PresentationTokens.spaceLarge)
                    }
                }.padding(PresentationTokens.spacePage).frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .background(Color.suzentBackground)
        .foregroundStyle(Color.suzentText)
        .task(id: "\(chatID):\(refreshNonce)") {
            if overview == nil { loaded = false }
            while !Task.isCancelled {
                let next = await model.overview(chatID)
                if Task.isCancelled { return }
                if let next { overview = next }
                loaded = true
                // Other conversations can move while Regent itself is idle.
                try? await Task.sleep(for: .seconds(running || model.selected?.isRegent == true ? 4 : 15))
            }
        }
        .onChange(of: chatID) { _, _ in overview = nil; loaded = false }
    }
}

/// Desktop's RegentQueue: project filter, waiting chats (blocking first), expandable running chats,
/// task progress, relative timestamps, and inline Resolve action.
private struct RegentWorkQueue: View {
    let rows: [ChatOverview.WorkChat]?
    let canManage: Bool
    let openChat: (String, String) -> Void
    let onResolve: (String) async -> Void
    @State private var selectedProject: String? = nil
    @State private var showAllWaiting = false
    @State private var showAllRunning = false
    @State private var resolvingID: String? = nil
    private static let waitingPreview = 4, runningPreview = 3

    var body: some View {
        VStack(alignment: .leading, spacing: PresentationTokens.spaceSmall) {
            InfoSectionHeader(title: "Work queue", trailing: rows.map { $0.isEmpty ? nil : "\($0.count)" } ?? nil)
            if let rows {
                let projectNames = Array(Set(rows.compactMap { $0.projectName?.isEmpty == false ? $0.projectName : nil })).sorted()
                let activeProject = selectedProject.flatMap { projectNames.contains($0) ? $0 : nil }
                if projectNames.count > 1 {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 6) {
                            filterChip(label: String(localized: "All"), count: rows.count, active: activeProject == nil) {
                                selectedProject = nil
                            }
                            ForEach(projectNames, id: \.self) { name in
                                let count = rows.filter { $0.projectName == name }.count
                                filterChip(label: name, count: count, active: activeProject == name) {
                                    selectedProject = activeProject == name ? nil : name
                                }
                            }
                        }
                    }
                }
                let filtered = activeProject == nil ? rows : rows.filter { $0.projectName == activeProject }
                if filtered.isEmpty {
                    Text("No conversations are waiting or running.").foregroundStyle(Color.suzentMuted)
                }
                let waiting = filtered.filter { $0.state == "waiting" }
                    .sorted { blocking($0) < blocking($1) }
                let running = filtered.filter { $0.state == "running" }
                if !waiting.isEmpty {
                    Text("Needs your attention · \(waiting.count)").font(.subheadline.weight(.semibold))
                    ForEach(showAllWaiting || activeProject != nil ? waiting : Array(waiting.prefix(Self.waitingPreview))) { row($0) }
                    if activeProject == nil && waiting.count > Self.waitingPreview {
                        Button(showAllWaiting ? String(localized: "Show less") : String(localized: "Show \(waiting.count - Self.waitingPreview) more")) {
                            showAllWaiting.toggle()
                        }
                        .suzentFont(PresentationTokens.typeMeta, weight: .bold).foregroundStyle(Color.suzentMuted)
                        .buttonStyle(.plain).frame(minHeight: 32)
                    }
                }
                if !running.isEmpty {
                    Text("Running · \(running.count)").font(.subheadline.weight(.semibold)).padding(.top, 4)
                    ForEach(showAllRunning || activeProject != nil ? running : Array(running.prefix(Self.runningPreview))) { row($0) }
                    if activeProject == nil && running.count > Self.runningPreview {
                        Button(showAllRunning ? String(localized: "Show less") : String(localized: "Show \(running.count - Self.runningPreview) more")) {
                            showAllRunning.toggle()
                        }
                        .suzentFont(PresentationTokens.typeMeta, weight: .bold).foregroundStyle(Color.suzentMuted)
                        .buttonStyle(.plain).frame(minHeight: 32)
                    }
                }
            } else {
                Text("Work queue is unavailable. Update the connected desktop to view it.").foregroundStyle(Color.suzentMuted)
            }
        }
    }

    private func filterChip(label: String, count: Int, active: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text("\(label) · \(count)")
                .suzentFont(PresentationTokens.typeMeta, weight: active ? .bold : .medium)
                .monospacedDigit()
                .foregroundStyle(active ? Color.suzentTabBlockText : Color.suzentText)
                .padding(.horizontal, 10).padding(.vertical, 6)
                .background(active ? Color.suzentTabBlock : Color.suzentSurface)
                .overlay(Rectangle().strokeBorder(active ? Color.suzentTabBlock : Color.suzentLine, lineWidth: 1))
        }
        .buttonStyle(.plain)
    }

    /// An open question or approval blocks the chat outright, so it comes first.
    private func blocking(_ chat: ChatOverview.WorkChat) -> Int {
        chat.blocksChat ? 0 : 1
    }

    private func kindReason(_ kind: String?) -> String? {
        switch kind {
        case "question": String(localized: "Waiting for your answer")
        case "approval": String(localized: "Waiting for approval")
        case nil: nil
        default: String(localized: "Waiting for your input")
        }
    }

    private func row(_ chat: ChatOverview.WorkChat) -> some View {
        func present(_ text: String?) -> String? { text.flatMap { $0.isEmpty ? nil : $0 } }
        let reason = chat.state == "waiting"
            ? present(chat.waitingReason) ?? kindReason(chat.waitingKind == "reply" ? nil : chat.waitingKind)
                ?? present(chat.summary) ?? kindReason(chat.waitingKind)
            : present(chat.summary)
        let totalTasks = (chat.openTasks ?? 0) + (chat.doneTasks ?? 0)
        var metaParts: [String] = []
        if let project = present(chat.projectName) { metaParts.append(project) }
        if totalTasks > 0 { metaParts.append(String(localized: "\(chat.doneTasks ?? 0)/\(totalTasks) tasks")) }
        let meta = metaParts.joined(separator: " · ")
        let stamp = chat.lastActiveAt.flatMap(suzentParseDate).map(mailboxRelativeStamp)
        let resolvable = canManage && !chat.blocksChat
        return HStack(alignment: .top, spacing: 8) {
            Button { openChat(chat.chatId, chat.title) } label: {
                HStack(alignment: .top, spacing: 10) {
                    ChatStatusMark(kind: chat.state == "running" ? "running" : chat.waitingKind ?? "reply").padding(.top, 5)
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(alignment: .firstTextBaseline, spacing: 6) {
                            Text(chat.title).suzentFont(PresentationTokens.typeLabel, weight: .medium).lineLimit(1)
                            Spacer(minLength: 0)
                            if let stamp {
                                Text(stamp).suzentFont(PresentationTokens.typeMeta).monospacedDigit()
                                    .foregroundStyle(Color.suzentMuted).lineLimit(1)
                            }
                        }
                        if let reason {
                            Text(reason).suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted).lineLimit(2)
                        }
                        if !meta.isEmpty {
                            Text(meta).suzentFont(PresentationTokens.typeMeta).monospacedDigit()
                                .foregroundStyle(Color.suzentMuted).lineLimit(1)
                        }
                    }
                }
                .padding(.vertical, 6).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            if resolvable {
                Button {
                    resolvingID = chat.chatId
                    Task {
                        await onResolve(chat.chatId)
                        resolvingID = nil
                    }
                } label: {
                    Image(systemName: "checkmark")
                        .font(.system(size: 11, weight: .bold))
                        .foregroundStyle(Color.suzentMuted)
                        .frame(width: 30, height: 30)
                        .overlay(Rectangle().strokeBorder(Color.suzentLine, lineWidth: 1))
                }
                .buttonStyle(.plain)
                .disabled(resolvingID == chat.chatId)
                .opacity(resolvingID == chat.chatId ? PresentationTokens.disabledAlpha : 1)
                .padding(.top, 2)
                .accessibilityLabel("Mark resolved")
            }
        }
    }
}

/// Heartbeat toggle and scheduled wake-ups for Regent, mirroring desktop's RegentRightPanel.
private struct RegentAutomationSection: View {
    let panel: ChatOverview.RegentPanel
    let canManage: Bool
    let onToggleHeartbeat: (Bool) async -> Void
    let onCancelWakeup: (Int) async -> Void
    @State private var heartbeatBusy = false
    @State private var cancellingID: Int? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
            InfoSectionHeader(title: "Heartbeat & wake-ups")
            if let hb = panel.heartbeat {
                HStack(spacing: 12) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Heartbeat").suzentFont(PresentationTokens.typeLabel, weight: .semibold)
                        Text(heartbeatStatusText(hb)).suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
                    }
                    Spacer()
                    if canManage {
                        Button {
                            guard !heartbeatBusy else { return }
                            heartbeatBusy = true
                            Task {
                                await onToggleHeartbeat(!hb.enabled)
                                heartbeatBusy = false
                            }
                        } label: {
                            Text(hb.enabled ? String(localized: "On") : String(localized: "Off"))
                                .suzentFont(PresentationTokens.typeMeta, weight: .bold)
                                .foregroundStyle(hb.enabled ? Color.suzentTabBlockText : Color.suzentText)
                                .padding(.horizontal, 12).padding(.vertical, 6)
                                .background(hb.enabled ? Color.suzentTabBlock : Color.suzentSurface)
                                .overlay(Rectangle().strokeBorder(hb.enabled ? Color.suzentTabBlock : Color.suzentOutline, lineWidth: 1))
                        }
                        .buttonStyle(.plain)
                        .disabled(heartbeatBusy)
                        .opacity(heartbeatBusy ? PresentationTokens.disabledAlpha : 1)
                    }
                }
            }
            if panel.wakeups.isEmpty {
                Text("No scheduled wake-ups.").suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
            } else {
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(panel.wakeups) { wakeup in
                        HStack(alignment: .top, spacing: 8) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(wakeupTime(wakeup)).suzentFont(PresentationTokens.typeMeta, weight: .bold, design: .monospaced)
                                Text(wakeup.name).suzentFont(PresentationTokens.typeLabel).lineLimit(2)
                                if let err = wakeup.lastError, !err.isEmpty {
                                    Text(err).suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentDanger).lineLimit(2)
                                }
                            }
                            Spacer(minLength: 0)
                            if canManage {
                                Button {
                                    cancellingID = wakeup.id
                                    Task {
                                        await onCancelWakeup(wakeup.id)
                                        cancellingID = nil
                                    }
                                } label: {
                                    Image(systemName: "xmark")
                                        .font(.system(size: 11, weight: .bold))
                                        .foregroundStyle(Color.suzentMuted)
                                        .frame(width: 28, height: 28)
                                        .overlay(Rectangle().strokeBorder(Color.suzentLine, lineWidth: 1))
                                }
                                .buttonStyle(.plain)
                                .disabled(cancellingID == wakeup.id)
                                .opacity(cancellingID == wakeup.id ? PresentationTokens.disabledAlpha : 1)
                                .accessibilityLabel("Cancel wake-up")
                            }
                        }
                    }
                }
            }
        }
    }

    private func heartbeatStatusText(_ hb: ChatOverview.RegentPanel.Heartbeat) -> String {
        if !hb.enabled { return String(localized: "Off") }
        if let mins = hb.intervalMinutes, mins > 0 {
            return String(format: String(localized: "On · %lldm"), mins)
        }
        return String(localized: "On")
    }

    private func wakeupTime(_ wakeup: ChatOverview.RegentPanel.Wakeup) -> String {
        if let raw = wakeup.nextRunAt, let date = suzentParseDate(raw) { return date.suzentStamp }
        return wakeup.schedule
    }
}

/// Unread inbox preview inside Regent's console drawer, with inline mark-read and jump to Inbox.
private struct RegentMailboxSection: View {
    let panel: ChatOverview.RegentPanel
    let openInbox: (() -> Void)?
    let onMarkRead: (Int) async -> Void
    @State private var readingID: Int? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: PresentationTokens.spaceSmall) {
            HStack(alignment: .center) {
                InfoSectionHeader(title: "Unread inbox", trailing: panel.mailboxUnread > 0 ? "\(panel.mailboxUnread)" : nil)
            }
            if panel.mailboxPreview.isEmpty {
                Text("No unread notifications.").suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
            } else {
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(panel.mailboxPreview) { item in
                        HStack(alignment: .top, spacing: 8) {
                            VStack(alignment: .leading, spacing: 2) {
                                HStack(alignment: .firstTextBaseline, spacing: 6) {
                                    Text(item.title).suzentFont(PresentationTokens.typeLabel, weight: .semibold).lineLimit(1)
                                    Spacer(minLength: 0)
                                    if let raw = item.createdAt, let date = suzentParseDate(raw) {
                                        Text(mailboxRelativeStamp(date)).suzentFont(PresentationTokens.typeMeta).monospacedDigit()
                                            .foregroundStyle(Color.suzentMuted)
                                    }
                                }
                                if let summary = item.summary, !summary.isEmpty {
                                    Text(summary).suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted).lineLimit(2)
                                }
                            }
                            Button {
                                readingID = item.id
                                Task {
                                    await onMarkRead(item.id)
                                    readingID = nil
                                }
                            } label: {
                                Image(systemName: "checkmark")
                                    .font(.system(size: 11, weight: .bold))
                                    .foregroundStyle(Color.suzentMuted)
                                    .frame(width: 28, height: 28)
                                    .overlay(Rectangle().strokeBorder(Color.suzentLine, lineWidth: 1))
                            }
                            .buttonStyle(.plain)
                            .disabled(readingID == item.id)
                            .opacity(readingID == item.id ? PresentationTokens.disabledAlpha : 1)
                            .accessibilityLabel("Mark read")
                        }
                    }
                }
            }
            if let openInbox {
                Button(action: openInbox) {
                    HStack(spacing: 4) {
                        Text("Open inbox").suzentFont(PresentationTokens.typeMeta, weight: .bold)
                        Image(systemName: "chevron.right").font(.system(size: 9, weight: .bold))
                    }
                    .foregroundStyle(Color.suzentMuted)
                    .frame(minHeight: 28)
                }
                .buttonStyle(.plain)
            }
        }
    }
}

/// Desktop's ChatStatusMark: a blocking question or approval is a yellow square, an ordinary wait a grey outline,
/// and running a pulsing blue square.
struct ChatStatusMark: View {
    let kind: String
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.colorScheme) private var colorScheme
    @State private var dimmed = false

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: 2)
        Group {
            switch kind {
            case "approval", "question":
                shape.fill(Color.suzentYellow).overlay(shape.strokeBorder(Color.black.opacity(0.25), lineWidth: 1))
            case "running":
                shape.fill(Color.suzentLink).opacity(dimmed ? 0.5 : 1)
                    .onAppear {
                        guard !reduceMotion else { return }
                        withAnimation(.easeInOut(duration: 1).repeatForever(autoreverses: true)) { dimmed = true }
                    }
            default:
                shape.strokeBorder(Color(presentation: colorScheme == .dark ? 0xA3A3A3 : 0x737373), lineWidth: 2)
            }
        }
        .frame(width: 8, height: 8)
        .accessibilityHidden(true)
    }
}

private struct InfoSectionHeader: View {
    let title: LocalizedStringKey
    var trailing: String? = nil

    var body: some View {
        VStack(spacing: 6) {
            HStack {
                Text(title).font(.system(size: PresentationTokens.typeSidebarSection, weight: .bold))
                    .tracking(1.2).textCase(.uppercase).foregroundStyle(Color.suzentMuted)
                Spacer()
                if let trailing {
                    Text(trailing).font(.system(size: PresentationTokens.typeMeta).monospaced()).foregroundStyle(Color.suzentMuted)
                }
            }
            Rectangle().fill(Color.suzentRowDivider).frame(height: 1)
        }
    }
}

private struct PlanSection: View {
    let overview: ChatOverview

    var body: some View {
        VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
            InfoSectionHeader(title: "Plan", trailing: overview.tasks.isEmpty ? nil : "\(overview.completedCount)/\(overview.tasks.count)")
            if let goal = overview.goal {
                VStack(alignment: .leading, spacing: 4) {
                    Text(goal.objective).suzentFont(PresentationTokens.typeControl, weight: .semibold)
                    HStack(spacing: 6) {
                        Text(goalStatus(goal.status)).font(.caption.weight(.semibold))
                            .padding(.horizontal, 6).padding(.vertical, 2)
                            .background(goal.status == "active" ? Color.suzentYellow : Color.suzentSelection)
                            .foregroundStyle(goal.status == "active" ? Color.black : Color.suzentText)
                        if let turns = goal.turnsElapsed, let max = goal.maxTurns, max > 0 {
                            Text("Turn \(turns) of \(max)").font(.caption).foregroundStyle(Color.suzentMuted)
                        }
                    }
                }
            }
            if overview.tasks.isEmpty {
                if overview.goal == nil {
                    Text("No plan yet. When the agent breaks work into steps, they appear here.")
                        .font(.subheadline).foregroundStyle(Color.suzentMuted)
                }
            } else {
                PlanProgressBar(tasks: overview.tasks)
                VStack(alignment: .leading, spacing: PresentationTokens.spaceRow) {
                    ForEach(overview.tasks) { task in PlanTaskRow(task: task) }
                }
            }
        }
    }

    private func goalStatus(_ status: String) -> LocalizedStringKey {
        switch status {
        case "active": "In progress"
        case "paused": "Paused"
        case "completed": "Completed"
        default: LocalizedStringKey(status.capitalized)
        }
    }
}

private struct PlanProgressBar: View {
    let tasks: [ChatOverview.PlanTask]

    var body: some View {
        HStack(spacing: 3) {
            ForEach(tasks) { task in
                Rectangle().fill(planColor(task.status)).frame(height: 6)
            }
        }.accessibilityHidden(true)
    }
}

private func planColor(_ status: String) -> Color {
    switch status {
    case "completed": Color(presentation: PresentationTokens.green)
    case "in_progress": Color.suzentYellow
    case "blocked": Color.suzentDanger
    default: Color.suzentSelection
    }
}

private struct PlanTaskRow: View {
    let task: ChatOverview.PlanTask

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Circle().fill(planColor(task.status)).frame(width: 8, height: 8)
                .overlay(Circle().stroke(Color.suzentOutline.opacity(task.status == "pending" ? 0.4 : 0), lineWidth: 1))
            VStack(alignment: .leading, spacing: 2) {
                Text(task.title).suzentFont(PresentationTokens.typeChat)
                    .strikethrough(task.status == "cancelled")
                    .foregroundStyle(task.isDone ? Color.suzentMuted : Color.suzentText)
                if task.status == "in_progress", let active = task.activeForm, !active.isEmpty {
                    Text(active).font(.caption).foregroundStyle(Color.suzentMuted)
                } else if task.status == "blocked" {
                    Text("Waiting on an earlier step").font(.caption).foregroundStyle(Color.suzentMuted)
                }
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityValue(statusLabel)
    }

    private var statusLabel: Text {
        switch task.status {
        case "completed": Text("Done")
        case "in_progress": Text("In progress")
        case "blocked": Text("Blocked")
        case "cancelled": Text("Cancelled")
        default: Text("Not started")
        }
    }
}

private struct ContextSection: View {
    let context: ChatOverview.Context
    @Environment(\.colorScheme) private var colorScheme
    private var palette: [UInt32] {
        [
            PresentationTokens.blue,
            PresentationTokens.green,
            colorScheme == .dark ? PresentationTokens.yellow_dark : PresentationTokens.yellow,
            colorScheme == .dark ? PresentationTokens.muted_dark : PresentationTokens.muted_light,
            PresentationTokens.gray,
        ]
    }

    var body: some View {
        VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
            InfoSectionHeader(title: "Context", trailing: context.percent.map { percentText($0) })
            if let used = context.usedTokens {
                VStack(alignment: .leading, spacing: 4) {
                    if let percent = context.percent {
                        Text(percentText(percent)).font(.system(size: PresentationTokens.typeTitle, weight: .bold).monospacedDigit())
                    }
                    Text(context.limit.map { String(localized: "\(compactTokens(used)) of \(compactTokens($0)) tokens") }
                         ?? String(localized: "\(compactTokens(used)) tokens"))
                        .font(.subheadline.monospacedDigit()).foregroundStyle(Color.suzentMuted)
                }
                if let limit = context.limit, limit > 0 { usageBar(used: used, limit: limit) }
                if !context.categories.isEmpty {
                    VStack(spacing: 8) {
                        ForEach(Array(context.categories.enumerated()), id: \.element.id) { index, category in
                            HStack(spacing: 10) {
                                Rectangle().fill(swatch(index)).frame(width: 10, height: 10)
                                    .overlay(Rectangle().stroke(Color.suzentOutline, lineWidth: 1))
                                Text(categoryLabel(category.id)).font(.subheadline)
                                Spacer()
                                Text(compactTokens(category.tokens)).font(.subheadline.monospacedDigit()).foregroundStyle(Color.suzentMuted)
                            }
                        }
                    }
                }
                if let reserve = context.reserveTokens, reserve > 0 {
                    Text("\(compactTokens(reserve)) kept free for the reply and summaries.")
                        .font(.caption).foregroundStyle(Color.suzentMuted)
                }
            } else {
                Text("Context usage appears after the first reply.").font(.subheadline).foregroundStyle(Color.suzentMuted)
            }
        }
    }

    private func usageBar(used: Int, limit: Int) -> some View {
        let categoryTotal = context.categories.reduce(0) { $0 + $1.tokens }
        let filled = min(1, Double(used) / Double(limit))
        return GeometryReader { proxy in
            HStack(spacing: 0) {
                if categoryTotal > 0 {
                    ForEach(Array(context.categories.enumerated()), id: \.element.id) { index, category in
                        Rectangle().fill(swatch(index))
                            .frame(width: proxy.size.width * filled * Double(category.tokens) / Double(categoryTotal))
                    }
                } else {
                    Rectangle().fill(Color(presentation: PresentationTokens.blue)).frame(width: proxy.size.width * filled)
                }
                Spacer(minLength: 0)
            }
        }
        .frame(height: 12)
        .background(Color.suzentSelection)
        .overlay(Rectangle().stroke(Color.suzentOutline, lineWidth: PresentationTokens.borderWidth))
        .accessibilityHidden(true)
    }

    private func swatch(_ index: Int) -> Color {
        let token = palette[index % palette.count]
        return token == PresentationTokens.yellow ? Color.suzentYellow : Color(presentation: token)
    }

    private func categoryLabel(_ id: String) -> LocalizedStringKey {
        switch id {
        case "messages": "Messages"
        case "tool_results": "Tool calls & results"
        case "system_tools": "System tools"
        case "mcp_tools": "MCP tools"
        case "system_prompt": "System instructions"
        case "skills": "Skills"
        case "memory": "Memory & project context"
        case "repository": "Repository instructions"
        default: "Other content"
        }
    }
}

private func percentText(_ percent: Double) -> String {
    percent >= 1 || percent == 0 ? "\(Int(percent.rounded()))%" : "<1%"
}

func compactTokens(_ tokens: Int) -> String {
    tokens.formatted(.number.notation(.compactName).precision(.fractionLength(0...1)))
}

/// The desktop's sidebar glyph, turned to the edge the panel opens from: a frame whose panel fills in while it is open.
struct PanelToggleIcon: View {
    enum Edge { case trailing, bottom }
    let open: Bool
    let edge: Edge

    var body: some View {
        Canvas { context, size in
            let unit = size.width / 24
            let frame = CGRect(x: 4 * unit, y: 4 * unit, width: 16 * unit, height: 16 * unit)
            let divider = (open ? 15 : 16.5) * unit
            let panel = edge == .trailing
                ? CGRect(x: divider, y: frame.minY, width: frame.maxX - divider, height: frame.height)
                : CGRect(x: frame.minX, y: divider, width: frame.width, height: frame.maxY - divider)
            if open {
                var fill = context
                fill.opacity = 0.22
                fill.fill(Path(panel), with: .foreground)
            }
            var lines = Path(roundedRect: frame, cornerRadius: 2 * unit)
            lines.move(to: CGPoint(x: panel.minX, y: panel.minY))
            lines.addLine(to: edge == .trailing ? CGPoint(x: panel.minX, y: panel.maxY) : CGPoint(x: panel.maxX, y: panel.minY))
            context.stroke(lines, with: .foreground, lineWidth: 2 * unit)
        }
        .frame(width: 24, height: 24)
        .animation(.easeInOut(duration: 0.3), value: open)
        .accessibilityHidden(true)
    }
}
