import SwiftUI
import SuzentCore
import MarkdownUI

@MainActor enum SwitchTest {
    static let enabled = ProcessInfo.processInfo.arguments.contains("-switchbench")
    static var start: Double = 0
    static var target = ""
    static var samples: [String] = []
    static var round = 0
    static func frame(_ id: String, live: Bool) {
        guard target == id, live == (id == "bench-live"), start > 0 else { return }
        let ms = (CACurrentMediaTime() - start) * 1000
        start = 0
        let line = "BENCH \(id) \(round) \(ms)"
        print(line)
        samples.append(line)
        try? samples.joined(separator: "\n").write(to: URL.documentsDirectory.appending(path: "bench.txt"), atomically: true, encoding: .utf8)
    }
}

@main struct SuzentApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @State private var model = MobileModel()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            ContentView(model: model)
                .appPreferences()
                .onChange(of: phase) { _, phase in
                    if phase == .background { model.voice.stop() }
                    model.setForeground(phase == .active)
                }
        }
    }
}

private enum SettingsPage: Hashable { case desktops, demo, desktop, preferences, about }
private enum Route: Hashable { case search, conversation, mailbox(String), settings(SettingsPage) }

private struct SidebarFoldAnchorKey: PreferenceKey {
    static var defaultValue: Anchor<CGRect>? { nil }
    static func reduce(value: inout Anchor<CGRect>?, nextValue: () -> Anchor<CGRect>?) {
        value = value ?? nextValue()
    }
}

extension View {
    /// Keeps the Suzent sidebar look inside a plain List: no separators or row fill, page gutters.
    func sidebarListRow(_ vertical: CGFloat = 6) -> some View {
        listRowInsets(EdgeInsets(top: vertical, leading: 16, bottom: vertical, trailing: 16))
            .listRowSeparator(.hidden)
            .listRowBackground(Color.clear)
    }

    func sidebarTreeListRow(top: CGFloat, bottom: CGFloat) -> some View {
        listRowInsets(EdgeInsets(top: top, leading: 16, bottom: bottom, trailing: 16))
            .listRowSeparator(.hidden)
            .listRowBackground(Color.clear)
    }
}

/// Draws vertical continuation guides and L/T elbows matching the desktop ChatList tree.
private struct SidebarTreeConnectors: View {
    let visualDepth: Int
    let isLastSibling: Bool
    let ancestorHasNext: [Bool]
    /// An open parent starts the stem its children hang from, just under its title.
    var stem = false

    static let baseLeading: CGFloat = 12
    static let step: CGFloat = 16
    private static let guideOffset: CGFloat = 6
    private static let armLength: CGFloat = 6

    var body: some View {
        Canvas { context, size in
            let strokeColor = Color.suzentMuted.opacity(0.38)
            let strokeStyle = StrokeStyle(lineWidth: 1, lineCap: .square, lineJoin: .miter)
            if stem {
                let x = Self.baseLeading + CGFloat(visualDepth) * Self.step + Self.guideOffset + 0.5
                var line = Path()
                line.move(to: CGPoint(x: x, y: visualDepth > 0 ? size.height / 2 + 9 : size.height - 10))
                line.addLine(to: CGPoint(x: x, y: size.height))
                context.stroke(line, with: .color(strokeColor), style: strokeStyle)
            }
            guard visualDepth > 0 else { return }
            let guideCount = max(0, visualDepth - 1)
            for level in 0..<guideCount {
                guard level < ancestorHasNext.count, ancestorHasNext[level] else { continue }
                let x = Self.baseLeading + CGFloat(level) * Self.step + Self.guideOffset + 0.5
                var guide = Path()
                guide.move(to: CGPoint(x: x, y: 0))
                guide.addLine(to: CGPoint(x: x, y: size.height))
                context.stroke(guide, with: .color(strokeColor), style: strokeStyle)
            }
            let branchX = Self.baseLeading + CGFloat(visualDepth - 1) * Self.step + Self.guideOffset + 0.5
            let midY = floor(size.height / 2) + 0.5
            var branch = Path()
            if isLastSibling {
                branch.move(to: CGPoint(x: branchX, y: 0))
                branch.addLine(to: CGPoint(x: branchX, y: midY))
                branch.addLine(to: CGPoint(x: branchX + Self.armLength, y: midY))
            } else {
                branch.move(to: CGPoint(x: branchX, y: 0))
                branch.addLine(to: CGPoint(x: branchX, y: size.height))
                branch.move(to: CGPoint(x: branchX, y: midY))
                branch.addLine(to: CGPoint(x: branchX + Self.armLength, y: midY))
            }
            context.stroke(branch, with: .color(strokeColor), style: strokeStyle)
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

private struct SidebarFoldControl: View {
    let count: Int
    var hasForkDescendant: Bool = false
    let expanded: Bool
    /// Beside a title only the number fits; the full wording stays in the accessibility label.
    var compact = false
    let toggle: () -> Void

    private var accessibilityText: Text {
        if hasForkDescendant {
            return expanded ? Text("Collapse nested chats: \(count)") : Text("Expand nested chats: \(count)")
        }
        return expanded ? Text("Collapse sub-agents: \(count)") : Text("Expand sub-agents: \(count)")
    }

    var body: some View {
        // Turn-arrow, tabular count and chevron; the press area reaches past the glyphs so a thumb finds it.
        Button(action: toggle) {
            HStack(spacing: 3) {
                Image(systemName: "arrow.turn.down.right")
                    .font(.system(size: 9, weight: .semibold))
                    .opacity(0.8)
                Group {
                    if compact {
                        Text(verbatim: "\(count)")
                    } else if hasForkDescendant {
                        Text("\(count) nested")
                    } else {
                        Text("\(count) sub-agents")
                    }
                }
                .monospacedDigit()
                Image(systemName: "chevron.right").font(.system(size: 9, weight: .semibold))
                    .rotationEffect(.degrees(expanded ? 90 : 0))
            }.suzentFont(PresentationTokens.typeSidebarSection, weight: .medium)
                .foregroundStyle(expanded ? Color.suzentText : Color.suzentMuted)
                .padding(.horizontal, compact ? 6 : 0)
                .padding(.vertical, 2)
                .frame(minHeight: 20).contentShape(Rectangle())
        }.buttonStyle(.plain)
            .accessibilityLabel(accessibilityText)
    }
}

/// Single-field text entry presented as a sheet with Cancel and Save in the toolbar.
private struct TextEntrySheet: View {
    let title: LocalizedStringKey
    let placeholder: LocalizedStringKey
    @Binding var text: String
    let save: () -> Void
    @Environment(\.dismiss) private var dismiss
    @FocusState private var focused: Bool
    private var valid: Bool {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        return !trimmed.isEmpty && trimmed.count <= 200
    }

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading) {
                TextField(placeholder, text: $text).suzentFont(PresentationTokens.typeControl)
                    .focused($focused).submitLabel(.done)
                    .onSubmit { if valid { save(); dismiss() } }
                    .padding(PresentationTokens.spaceMedium).frame(minHeight: PresentationTokens.controlHeight)
                    .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous)
                        .stroke(focused ? Color.suzentLink : Color.suzentLine, lineWidth: focused ? 1.5 : 1))
                Spacer()
            }.padding(20)
                .navigationTitle(title).navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
                    ToolbarItem(placement: .confirmationAction) { Button("Save") { save(); dismiss() }.disabled(!valid) }
                }
                .onAppear { focused = true }
        }.presentationDetents([.medium]).presentationCornerRadius(MobileRadius.sheet)
    }
}

private struct ChatSidebarRow: View {
    let entry: SidebarChatEntry
    let selected: Bool
    let parentTitle: String?
    let isSearching: Bool
    let toggleChildren: () -> Void
    let enabled: Bool
    let canManage: Bool
    let projects: [Project]
    let manage: (String, String?) -> Void
    /// Inside a project the project's name would only repeat its heading.
    var showProject = true
    let open: () -> Void
    @State private var renaming = false
    @State private var deleting = false
    @State private var title = ""
    @State private var swipedPin = 0
    @State private var swipedDelete = 0
    private var chat: Chat { entry.chat }
    private var visualDepth: Int { entry.visualDepth }
    private var logicalDepth: Int { entry.depth }
    private var childCount: Int { entry.childCount }
    private var childrenExpanded: Bool { entry.isExpanded }
    private var nested: Bool { visualDepth > 0 }
    private var clamped: Bool { entry.clamped }
    private var isSubagentChild: Bool { nested && entry.relation == .subagent }
    private var pinned: Bool { chat.pinned == true }
    private var running: Bool { chat.isRunning == true }
    private var effectiveStatus: SidebarTreeStatus? { entry.status }
    private var unread: Bool { (chat.unreadCount ?? 0) > 0 && !selected }
    private var swipeable: Bool { enabled && canManage && !running }
    private var stamp: String? {
        chat.updatedAt.flatMap(suzentParseDate).map { chatListStamp($0) }
    }
    private var showFoldControl: Bool { childCount > 0 && !isSearching }
    private var resolvedParentTitle: String? {
        let candidate = entry.parentTitle ?? parentTitle
        return (candidate ?? "").isEmpty ? nil : candidate
    }

    /// The latest message under the title, as in a messaging app; sub-chats inside a tree stay one line.
    private var preview: String? { nested ? nil : chatListPreview(chat.lastMessage) }

    private var meta: Text? {
        if nested {
            if clamped, let parent = resolvedParentTitle {
                return entry.relation == .fork ? Text("Branched from \(parent)") : Text("Sub-agent of \(parent)")
            }
            return nil
        }
        if chat.isSubagent { return resolvedParentTitle.map { Text("Sub-agent of \($0)") } ?? Text("Sub-agent") }
        if chat.isFork { return resolvedParentTitle.map { Text("Branched from \($0)") } }
        if chat.isScheduled { return Text("Scheduled task") }
        return nil
    }

    /// The project goes with a folder, as on the board rows above; a branch keeps its own label beside it.
    private var project: String? {
        guard showProject, !nested, !chat.isSubagent, !chat.isScheduled, let name = chat.projectName, !name.isEmpty else { return nil }
        return name
    }

    var body: some View {
        Button(action: open) {
            VStack(alignment: .leading, spacing: 2) {
                HStack(alignment: .center, spacing: 6) {
                    if chat.isFork {
                        Image(systemName: "arrow.triangle.branch")
                            .font(.system(size: 12, weight: .medium))
                            .foregroundStyle(Color.suzentMuted)
                            .accessibilityHidden(true)
                    }
                    if clamped {
                        Text(verbatim: "L\(logicalDepth + 1)")
                            .suzentFont(PresentationTokens.typeSidebarSection, weight: .bold)
                            .monospacedDigit()
                            .foregroundStyle(Color.suzentMuted)
                            .padding(.horizontal, 4)
                            .padding(.vertical, 1)
                            .overlay(
                                RoundedRectangle(cornerRadius: MobileRadius.badge, style: .continuous)
                                    .strokeBorder(Color.suzentMuted.opacity(0.45), lineWidth: 1)
                            )
                    }
                    HStack(spacing: 5) {
                        Text(chat.title)
                            .suzentFont(isSubagentChild ? 14.5 : nested ? 15 : 16.5, weight: unread ? .heavy : .medium)
                            .foregroundStyle(isSubagentChild && !selected ? Color.suzentMuted : Color.suzentText)
                            .lineLimit(1).truncationMode(.tail)
                        if pinned && !nested {
                            Image(systemName: "pin.fill").font(.system(size: 10, weight: .semibold))
                                .foregroundStyle(Color.suzentMuted).accessibilityLabel("Pinned")
                        }
                        // On the title line, so a chat with children is no taller than one without.
                        if showFoldControl {
                            SidebarFoldControl(count: childCount, hasForkDescendant: entry.hasForkDescendant,
                                               expanded: childrenExpanded, compact: true, toggle: {})
                                .hidden()
                                .anchorPreference(key: SidebarFoldAnchorKey.self, value: .bounds) { $0 }
                        }
                    }
                    Spacer(minLength: 0)
                    if unread && preview == nil { SuzentCountBadge(count: chat.unreadCount ?? 0) }
                    // Desktop parity: active/rolled-up status mark replaces the age stamp.
                    if let status = effectiveStatus {
                        ChatStatusMark(kind: status.kind)
                    } else if let stamp {
                        Text(stamp).suzentFont(12.5, weight: .medium).monospacedDigit()
                            .foregroundStyle(Color.suzentMuted).lineLimit(1)
                    }
                }
                // Weight alone barely shows in dark mode, so an unread chat also shows its count.
                if let preview {
                    HStack(spacing: 8) {
                        Text(preview).suzentFont(14.5).foregroundStyle(Color.suzentMuted)
                            .lineLimit(1).truncationMode(.tail)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        if unread { SuzentCountBadge(count: chat.unreadCount ?? 0) }
                    }
                }
                if meta != nil || project != nil {
                    HStack(spacing: 14) {
                        if let project {
                            HStack(spacing: 4) {
                                Image(systemName: "folder").font(.system(size: 11, weight: .medium)).accessibilityHidden(true)
                                Text(project).lineLimit(1).truncationMode(.tail)
                            }
                        }
                        if let meta { meta.lineLimit(1).truncationMode(.tail) }
                    }
                    .suzentFont(12.5, weight: .medium)
                    .foregroundStyle(Color.suzentMuted)
                    .padding(.top, 2)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }.padding(.leading, SidebarTreeConnectors.baseLeading + CGFloat(visualDepth) * SidebarTreeConnectors.step).padding(.trailing, 12)
                .padding(.vertical, nested ? 8 : 12)
                .frame(maxWidth: .infinity, minHeight: nested ? 42 : 58, alignment: .leading)
                .contentShape(Rectangle())
                .overlay {
                    SidebarTreeConnectors(
                        visualDepth: visualDepth,
                        isLastSibling: entry.isLastSibling,
                        ancestorHasNext: entry.ancestorHasNext,
                        stem: childrenExpanded && showFoldControl
                    )
                }
        }.buttonStyle(ChatRowButtonStyle(selected: selected)).disabled(!enabled)
            // The fold control sits over a hidden placeholder so it is not a button nested inside the row button.
            .overlayPreferenceValue(SidebarFoldAnchorKey.self) { anchor in
                GeometryReader { proxy in
                    if let anchor, showFoldControl {
                        let rect = proxy[anchor]
                        SidebarFoldControl(
                            count: childCount,
                            hasForkDescendant: entry.hasForkDescendant,
                            expanded: childrenExpanded,
                            compact: true,
                            toggle: toggleChildren
                        )
                            .frame(width: rect.width, height: rect.height)
                            .offset(x: rect.minX, y: rect.minY)
                    }
                }
            }
            .contentShape(.contextMenuPreview, Rectangle())
            .contextMenu { if enabled { menuItems } }
            .directionalSwipe(enabled: swipeable,
                leading: SuzentSwipeAction(title: pinned ? "Unpin" : "Pin", systemImage: pinned ? "pin.slash" : "pin",
                    tint: pinned ? Color.suzentMuted : Color.suzentText,
                    ink: pinned ? Color.suzentText : Color.suzentBackground) {
                    swipedPin += 1
                    manage(pinned ? "unpin" : "pin", nil)
                },
                trailing: SuzentSwipeAction(title: "Delete", systemImage: "trash", tint: Color.suzentDanger) {
                    // The dialog confirms; the row itself springs back.
                    swipedDelete += 1
                    deleting = true
                })
            .suzentFeedback(.success, trigger: swipedPin)
            .suzentFeedback(.warning, trigger: swipedDelete)
            .accessibilityActions {
                if enabled && canManage {
                    Button(pinned ? "Unpin" : "Pin") { manage(pinned ? "unpin" : "pin", nil) }
                    Button("Rename") { startRename() }
                    if !running { Button("Delete") { deleting = true } }
                }
            }
            .sheet(isPresented: $renaming) {
                TextEntrySheet(title: "Rename", placeholder: "Conversation title", text: $title) {
                    manage("rename", title.trimmingCharacters(in: .whitespacesAndNewlines))
                }
            }
            .alert("Delete conversation?", isPresented: $deleting) {
                Button("Cancel", role: .cancel) {}
                Button("Delete", role: .destructive) { manage("delete", nil) }
            } message: { Text("This deletes the conversation on all devices and cannot be undone.") }
    }

    @ViewBuilder private var menuItems: some View {
        if !canManage {
            Button("Enable Manage conversations in desktop Settings → Mobile access.") {}.disabled(true)
        } else {
            Button { manage(pinned ? "unpin" : "pin", nil) } label: {
                Label(pinned ? LocalizedStringKey("Unpin") : LocalizedStringKey("Pin"), systemImage: pinned ? "pin.slash" : "pin")
            }
            Button { startRename() } label: { Label("Rename", systemImage: "pencil") }
            Menu {
                ForEach(projects) { project in
                    Button { manage("move", project.id) } label: {
                        if project.id == chat.projectId { Label(project.name, systemImage: "checkmark") } else { Text(project.name) }
                    }.disabled(project.id == chat.projectId)
                }
            } label: { Label("Move to project", systemImage: "folder") }
                .disabled(running || projects.isEmpty)
            Divider()
            Button(role: .destructive) { deleting = true } label: { Label("Delete conversation", systemImage: "trash") }
                .disabled(running)
        }
    }

    private func startRename() {
        title = chat.title
        renaming = true
    }
}

private struct HiddenAtOnce: ViewModifier {
    let hidden: Bool
    func body(content: Content) -> some View {
        content.opacity(hidden ? 0 : 1).animation(nil, value: hidden)
    }
}

private struct TranscriptTaskKey: Equatable {
    let chatID: String
    let version: Int
    let messageCount: Int
    let offset: Int
    let liveTools: Set<String>
    let liveShown: Bool

    /// The transcript itself, apart from which tools are live.
    func sameTranscript(_ other: TranscriptTaskKey?) -> Bool {
        guard let other else { return false }
        return chatID == other.chatID && version == other.version && messageCount == other.messageCount && offset == other.offset
    }
}

/// Holds a finished live turn until the transcript that replaces it has been laid out: clearing it first left a
/// blank frame, then the reply popped back in. Plain fields read during the body, so the hold starts in the same
/// frame the live parts clear.
private final class LiveHandoff {
    private var held: [MessagePart] = []
    private var keyWhileLive: TranscriptTaskKey?
    private(set) var holding = false
    /// The newest saved reply arrives open and folds its work away, as the live turn did.
    var foldNewest = false

    func parts(live: [MessagePart], key: TranscriptTaskKey, preparedKey: TranscriptTaskKey?) -> [MessagePart] {
        if !live.isEmpty {
            held = live; keyWhileLive = key; holding = false
            return live
        }
        guard !held.isEmpty else { return live }
        if keyWhileLive?.chatID != key.chatID { release(fold: false); return live }
        if key.sameTranscript(keyWhileLive) || key.sameTranscript(preparedKey) {
            release(fold: !key.sameTranscript(keyWhileLive))
            return live
        }
        holding = true
        return held
    }

    func giveUp() { release(fold: false) }

    private func release(fold: Bool) {
        held = []; keyWhileLive = nil; holding = false
        if fold { foldNewest = true }
    }
}

struct ContentView: View {
    @Bindable var model: MobileModel
    @State private var path: [Route] = []
    @State private var detailPath: [Route] = []
    @AppStorage(StoredPreference.appearance) private var appearance: AppearancePreference = .system
    @State private var preparedChatID = ""
    @State private var preparedOffset = 0
    @State private var preparedRows: [DisplayMessage] = []
    @State private var preparedKey: TranscriptTaskKey?
    @State private var handoff = LiveHandoff()
    @State private var handoffTick = 0
    @State private var prependedAnchorID: String? = nil
    @State private var prependedAnchorVersion = 0
    @State private var positionedOpenedVersion = -1
    @State private var tailPositionVersion = 0
    @State private var showSettings = false
    @State private var repairScanner = false
    @State private var pickingDesktop = false
    @State private var showConnectionHelp = false
    @State private var confirmForget = false
    @State private var search = ""
    /// The phone search page's query; the inline `search` field only exists on wide layouts.
    @State private var searchText = ""
    @State private var expandedProject: String? = nil
    @AppStorage("homeListMode") private var listMode: HomeListMode = .recent
    @State private var expandedAgents: Set<String> = []
    @State private var collapsedAgents: Set<String> = []
    @State private var regentPressed = false
    @State private var boardWaitingExpanded = false
    @State private var boardResolvedOpen = false
    @State private var tab: HomeTab = .chats
    /// Whether the last tab switch moved right along the bar, so the new page slides in from that side.
    @State private var tabForward = true
    @State private var mailboxOpen = false
    @State private var mailboxPath: [String] = []
    @State private var sidebarVisibility: NavigationSplitViewVisibility = .all
    @FocusState private var composing: Bool
    @State private var dictation = HoldDictation()
    @State private var keyboardVisible = false
    @State private var attachmentsExpanded = false
    @State private var railChoices = RailChoices()
    @State private var railSheet = RailSheetState()
    @State private var streamGeneration = 0
    @State private var sawStreaming = false
    @State private var showModelPicker = false
    @State private var showProjectPicker = false
    @State private var showInfo = false
    @State private var showTasks = false
    @State private var editingReply: ReplyEdit?
    @State private var returnToRegent = false
    @State private var sends = 0
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.horizontalSizeClass) private var sizeClass

    private var wide: Bool { sizeClass == .regular }

    private var conversationVisible: Bool {
        model.connected && !showSettings && model.selected != nil && (wide || path.last == .conversation)
    }

    private var projects: [Project] {
        // Android dedupes the merged list; keep the same guarantee so duplicate ids
        // cannot reach ForEach identity or the activity lookup.
        var result: [Project] = []
        for project in model.projects where !result.contains(where: { $0.id == project.id }) {
            result.append(project)
        }
        for chat in model.chats {
            if let id = chat.projectId, !result.contains(where: { $0.id == id }) {
                result.append(Project(id: id, name: chat.projectName ?? id))
            }
        }
        // The recent page is newest-first (updated_at desc), so a project's earliest chat index
        // there is its latest activity. Mirrors the desktop sidebar's sortedProjects ordering
        // without adding a timestamp to the mobile payload. model.chats is not ranked: opening a
        // project appends its page there, which would reorder the projects on every expand.
        var activity: [String: Int] = [:]
        for (index, chat) in model.pageChats(ChatPageQuery()).enumerated() {
            guard let id = chat.projectId, activity[id] == nil else { continue }
            activity[id] = index
        }
        var serverOrder: [String: Int] = [:]
        for (index, project) in result.enumerated() where serverOrder[project.id] == nil { serverOrder[project.id] = index }
        return result.sorted { lhs, rhs in
            let left = activity[lhs.id] ?? Int.max
            let right = activity[rhs.id] ?? Int.max
            if left != right { return left < right }
            return (serverOrder[lhs.id] ?? 0) < (serverOrder[rhs.id] ?? 0)
        }
    }

    var body: some View {
        Group {
            if !model.connected { unconnected }
            else if wide {
                NavigationSplitView(columnVisibility: $sidebarVisibility) {
                    sidebar(home: false)
                        .navigationSplitViewColumnWidth(PresentationTokens.sidebarWidth)
                        .toolbar(removing: .sidebarToggle)
                        .toolbar {
                            ToolbarItem(placement: .topBarTrailing) {
                                Button { mailboxPath = []; mailboxOpen = true } label: {
                                    Image(systemName: "tray").overlay(alignment: .topTrailing) {
                                        if model.mailboxUnreadCount > 0 { SuzentCountBadge(count: model.mailboxUnreadCount, ring: Color.suzentBackground).offset(x: 13.5, y: -9.5) }
                                    }
                                }.accessibilityLabel("Inbox")
                            }
                        }
                        .sheet(isPresented: $mailboxOpen) {
                            NavigationStack(path: $mailboxPath) {
                                MailboxView(model: model, openThread: { mailboxPath.append($0) }, tasks: { inboxTasks })
                                    .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { mailboxOpen = false } } }
                                    .navigationDestination(for: String.self) { key in
                                        MailboxThreadDetail(model: model, key: key, openChat: openSidebarChat)
                                    }
                            }
                        }
                } detail: {
                    NavigationStack(path: $detailPath) {
                        detail.background(NavigationPopGuard())
                            .navigationDestination(for: Route.self) { route in
                                if case .settings(let page) = route { settingsSubpage(page) }
                            }
                    }
                }.navigationSplitViewStyle(.balanced)
            } else {
                NavigationStack(path: $path) {
                    VStack(spacing: 0) {
                        // The new page slides a short way in from the side of the tab you tapped. SwiftUI keeps a
                        // removed view on screen until the animation ends, so the old page is hidden without
                        // animating rather than left under the new one. Reduce Motion switches at once.
                        ZStack {
                            Group {
                                switch tab {
                                case .chats: sidebar(home: true)
                                case .inbox: MailboxView(model: model, openThread: { path.append(.mailbox($0)) }, tasks: { inboxTasks })
                                case .files: FilesTabView(model: model, openChat: openSidebarChat)
                                case .settings: settingsTab
                                }
                            }.id(tab)
                                .transition(.asymmetric(
                                    insertion: reduceMotion ? .identity : .offset(x: tabForward ? 24 : -24),
                                    removal: .modifier(active: HiddenAtOnce(hidden: true), identity: HiddenAtOnce(hidden: false))))
                        }.frame(maxHeight: .infinity).clipped()
                            .animation(.easeOut(duration: 0.2), value: tab)
                        HomeTabBar(selection: Binding(get: { tab }, set: { next in
                            let order = HomeTab.allCases
                            tabForward = (order.firstIndex(of: next) ?? 0) >= (order.firstIndex(of: tab) ?? 0)
                            tab = next
                        }), unread: model.mailboxUnreadCount)
                    }.ignoresSafeArea(.keyboard, edges: .bottom)
                        .background(NavigationPopGuard())
                        .toolbar(.hidden, for: .navigationBar)
                        .navigationDestination(for: Route.self) { route in
                            switch route {
                            case .search: searchPage
                            case .conversation: detail
                            case .mailbox(let key): MailboxThreadDetail(model: model, key: key, openChat: openSidebarChat)
                            case .settings(let page): settingsSubpage(page)
                            }
                        }
                }
            }
        }
        .background(Color.suzentBackground)
        .foregroundStyle(Color.suzentText)
        // The compact home keeps its tab bar uncovered.
        .overlay {
            if conversationVisible && dictation.active && !dictation.released {
                DictationOverlay(hold: dictation)
                    .transition(reduceMotion ? .opacity : .opacity.combined(with: .offset(y: 14)))
            }
        }
        .animation(reduceMotion ? nil : .easeOut(duration: 0.17), value: dictation.active && !dictation.released)
        .onChange(of: dictation.active) { if dictation.active { composing = false } }
        .overlay(alignment: .bottom) { toastHost(!conversationVisible).padding(.bottom, !wide && model.connected && path.isEmpty ? 64 : 0) }
        .task {
            if SwitchTest.enabled { await runSwitchTest() }
            else if model.canReconnect && !model.connected { await model.connect() }
        }
        .tint(Color.suzentText)
        .task(id: model.connected) { if model.connected { await model.watchNavigation() } }
        .task(id: model.error) {
            guard let error = model.error else { return }
            AccessibilityNotification.Announcement(error).post()
            try? await Task.sleep(for: .seconds(6))
            if !Task.isCancelled && model.error == error { model.error = nil }
        }
        .onChange(of: model.selected?.isRegent == true && conversationVisible, initial: true) { _, visible in
            model.regentVisible = visible
        }
        .onChange(of: conversationVisible, initial: true) { _, visible in model.chatVisible = visible }
        .onChange(of: model.connected) { _, connected in
            showModelPicker = false; showProjectPicker = false; path = []; detailPath = []
            if !connected { showSettings = false }
        }
        .onChange(of: path) { _, path in
            if path.isEmpty { composing = false; attachmentsExpanded = false }
            if !path.contains(.search) { searchText = "" }
            if path.last != .conversation { showInfo = false; showTasks = false }
            // Leaving the chat ends the trip from Regent, as on Android: a later chat should not offer the way back.
            if !path.contains(.conversation) { returnToRegent = false }
        }
        .onChange(of: model.activeDesktopId) { _, _ in
            search = ""; searchText = ""; expandedProject = nil; expandedAgents = []; collapsedAgents = []
            if !path.isEmpty { path = [] }
            if !detailPath.isEmpty { detailPath = [] }
        }
        .onChange(of: model.selected == nil) { _, missing in
            if missing && path.last == .conversation { path.removeLast() }
        }
        .onChange(of: wide) { _, wide in
            detailPath = []
            if wide {
                showSettings = tab == .settings
            } else {
                if showSettings { tab = .settings }
                showSettings = false
                path = tab != .settings && model.selected != nil ? [.conversation] : []
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillShowNotification)) { _ in keyboardVisible = true }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillHideNotification)) { _ in keyboardVisible = false }
        .sheet(isPresented: $showModelPicker) {
            SuzentSelectionPanel(title: String(localized: "Choose model"),
                options: [(id: "", title: String(localized: "Conversation default"))] + Array(Set(model.modelCatalog?.models ?? model.selected?.models ?? [])).sorted().map { (id: $0, title: $0) },
                selected: model.selectedModel ?? "", modelPicker: true, defaultModel: model.selected?.model,
                starredModels: Set(model.modelCatalog?.starredModels ?? []), canManageModels: model.modelCatalog?.canManage ?? false,
                modelsBusy: model.modelCatalogBusy, modelsError: model.modelCatalogError,
                refreshModels: { Task { await model.loadModelCatalog(refresh: model.modelCatalog != nil) } },
                toggleStar: { id in Task { await model.loadModelCatalog(toggling: id) } },
                dismiss: { showModelPicker = false }) {
                    model.selectModel($0.isEmpty ? nil : $0)
                }.onAppear {
                    Task { await model.loadModelCatalog() }
                }
        }
        .sheet(isPresented: $showProjectPicker) {
            SuzentSelectionPanel(title: String(localized: "Creating in"),
                options: model.projects.map { (id: $0.id, title: $0.name) },
                selected: model.selected?.projectId ?? "", dismiss: { showProjectPicker = false }) { id in
                    model.selected?.projectId = id
                    model.selected?.projectName = model.projects.first { $0.id == id }?.name
                }
        }
        .suzentFeedback(.impact(weight: .light), trigger: sends)
        .onChange(of: model.isDemo) { _, _ in
            showSettings = false; path = []; detailPath = []; tab = .chats; showModelPicker = false; showProjectPicker = false; composing = false
        }
        .onChange(of: model.sentVersion) { _, _ in composing = false }
        .sheet(isPresented: $pickingDesktop) {
            DesktopPickerSheet(model: model) { startPairing() }
        }
        .fullScreenCover(isPresented: $repairScanner) { PairingScanner(model: model) }
    }

    @ViewBuilder private func toastHost(_ visible: Bool) -> some View {
        ZStack {
            if visible, let error = model.error {
                SuzentErrorToast(message: error) { model.error = nil }
                    .transition(reduceMotion ? .opacity : .move(edge: .bottom).combined(with: .opacity))
            }
        }.animation(reduceMotion ? nil : .easeInOut(duration: 0.22), value: model.error)
    }

    private func runSwitchTest() async {
        try? await Task.sleep(for: .seconds(1))
        await model.startDemo()
        try? await Task.sleep(for: .seconds(2))
        showConversation()
        let rows = (0..<22).map { n in
            ChatMessage(role: n % 2 == 0 ? "user" : "assistant", content: n % 2 == 0 ? "Question \(n)" :
                "### Result \(n)\n" + String(repeating: "Some **formatted** output and `code`. ", count: 36))
        }
        let tools = (0..<149).map { n in MessagePart(type: "tool", toolName: "read", output: String(repeating: "data", count: 1024), toolCallId: "tool\(n)", state: "completed") }
        let parts = tools + [MessagePart(type: "text", text: rows[21].content)]
        var control = Chat(id: "bench-control", title: "Control")
        control.messages = Array(rows.prefix(2))
        model.seedTest(control)
        for kind in ["history", "live"] {
            var target = Chat(id: "bench-\(kind)", title: kind)
            target.messages = Array(rows.dropLast())
            if kind == "history" { target.messages?.append(ChatMessage(role: "assistant", content: rows[21].content, parts: parts)) }
            model.seedTest(target)
            let summary = Chat(id: target.id, title: kind)
            Task { await model.open(summary) }
            try? await Task.sleep(for: .milliseconds(400))
            if kind == "live" { model.liveParts = parts }
            try? await Task.sleep(for: .seconds(2))
            for n in 0..<7 {
                Task { await model.open(control) }
                try? await Task.sleep(for: .milliseconds(800))
                SwitchTest.target = target.id
                SwitchTest.round = n
                SwitchTest.start = CACurrentMediaTime()
                Task { await model.open(summary) }
                try? await Task.sleep(for: .milliseconds(1200))
            }
        }
        print("BENCH done")
    }

    private func showConversation() {
        composing = false
        showSettings = false
        detailPath = []
        // Opened from search results or an inbox thread, back returns there.
        guard !wide, path.last != .conversation else { return }
        switch path.last {
        case .search, .mailbox: path.append(.conversation)
        default: path = [.conversation]
        }
    }

    private func openSettings() {
        composing = false
        detailPath = []
        if wide { showSettings = true } else { tab = .settings; path = [] }
    }

    private func newConversation() {
        composing = false
        returnToRegent = false
        Task {
            await model.createChat()
            if model.selected != nil { showConversation() }
        }
    }

    private var unconnected: some View {
        VStack(spacing: 0) {
            Group {
                if model.canReconnect {
                    Text("SUZENT").tracking(2).suzentFont(13, weight: .semibold)
                        .foregroundStyle(Color.suzentMuted).frame(maxWidth: .infinity, alignment: .leading)
                } else { SuzentWordmark() }
            }.frame(maxWidth: .infinity, minHeight: PresentationTokens.controlHeight)
                .padding(.horizontal, 12).padding(.vertical, 6)
            if model.canReconnect {
                VStack {
                    Spacer(minLength: 20)
                    VStack(spacing: 21) {
                        ReconnectIndicator(active: model.busy, stage: model.reconnectStage)
                        Text(model.busy ? String(localized: "Connecting to Suzent") : String(localized: "Reconnect to desktop"))
                            .suzentFont(21, weight: .medium).multilineTextAlignment(.center)
                        VStack(spacing: 6) {
                            if let desktop = model.desktops.first(where: { $0.id == (model.checkingDesktopId ?? model.activeDesktopId) }) {
                                HStack(spacing: 6) {
                                    Image(systemName: "desktopcomputer").font(.system(size: 12, weight: .medium))
                                    Text(desktop.name).lineLimit(1)
                                }.suzentFont(PresentationTokens.typeCaption, weight: .medium).foregroundStyle(Color.suzentMuted)
                            }
                            Group {
                                Text(model.busy ? (model.reconnectStatus ?? "") : "").suzentFont(PresentationTokens.typeCaption, weight: .semibold, design: .monospaced)
                                    .tracking(0.8).foregroundStyle(Color.suzentMuted)
                                    .multilineTextAlignment(.center)
                                    .fixedSize(horizontal: false, vertical: true)
                            }.frame(minHeight: 16)
                        }
                        Group {
                            if model.busy {
                                if model.reconnecting { Button("Cancel") { model.cancelReconnect() } }
                            } else { Button("Reconnect to desktop") { Task { await model.connect() } } }
                        }.suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                            .buttonStyle(.plain).frame(minHeight: 44)
                    }
                    Spacer(minLength: 20)
                    HStack {
                        // Switching and pairing share one picker, so the connecting screen keeps to the one desktop it is trying.
                        let canSwitch = model.desktops.count > 1
                        Button(canSwitch ? "Switch desktop" : "Pair another desktop") {
                            if canSwitch { pickingDesktop = true } else { startPairing() }
                        }.disabled(model.busy && !model.reconnecting)
                        Spacer(minLength: 12)
                        Button("Connection help") { showConnectionHelp = true }
                    }.suzentFont(PresentationTokens.typeLabel).foregroundStyle(Color.suzentMuted)
                        .frame(minHeight: 44).buttonStyle(.plain)
                }.padding(.horizontal, 24).padding(.bottom, 20)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .confirmationDialog("Connection help", isPresented: $showConnectionHelp, titleVisibility: .visible) {
                        Button("Pair again") { model.beginPairing(repairActive: true); repairScanner = true }.disabled(model.busy || model.streaming)
                        Button("Forget connection", role: .destructive) { model.forget() }.disabled(model.busy)
                        Button("Cancel", role: .cancel) { }
                    } message: { Text("Check that Suzent is running on your desktop and both devices are online.") }
            } else {
                PairingView(model: model)
            }
        }.frame(maxWidth: .infinity, maxHeight: .infinity).background(Color.suzentBackground)
    }

    private func startPairing() {
        model.cancelReconnect()
        model.error = nil
        model.beginPairing(repairActive: false)
        repairScanner = true
    }

    @ViewBuilder private var detail: some View {
        Group {
            if showSettings { settings.navigationTitle("Settings") }
            else if let chat = model.selected { conversation(chat) }
            else if model.busy { ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity) }
            else {
                Text("Select a conversation or start a new one.").foregroundStyle(Color.suzentMuted)
                    .padding().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .background(Color.suzentBackground)
        // A trailing column on iPad and a resizable sheet on iPhone, from the same panel.
        .inspector(isPresented: Binding(get: { showInfo && infoAvailable }, set: { showInfo = $0 })) {
            if let id = model.selected?.id {
                ChatInfoPanel(
                    model: model,
                    chatID: id,
                    openChat: { queued, title in
                        showInfo = false
                        openFromRegent(chatID: queued, title: title)
                    }
                )
                    .presentationDetents([.medium, .large])
                    .presentationDragIndicator(.visible)
                    .inspectorColumnWidth(min: 280, ideal: PresentationTokens.sidebarWidth, max: 420)
            }
        }
        .fullScreenCover(isPresented: $showTasks) {
            RegentBoardPage(model: model) { row in
                showTasks = false
                openFromRegent(chatID: row.chatId, title: row.title)
            }
        }
        .navigationBarTitleDisplayMode(.inline)
        .toolbarRole(.editor)
        .navigationBarBackButtonHidden(backToRegent)
        .toolbar {
            // Opened from Regent: the one back button leads to Regent, and says so with its mark.
            if backToRegent {
                ToolbarItem(placement: .topBarLeading) {
                    Button(action: returnBackToRegent) {
                        HStack(spacing: 3) {
                            Image(systemName: "chevron.left").font(.system(size: 17, weight: .semibold))
                            RegentMark(size: 17)
                        }
                    }.accessibilityLabel("Back to Regent")
                }
            }
            if wide && sidebarVisibility == .detailOnly {
                ToolbarItem(placement: .topBarLeading) {
                    Button { withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.25)) { sidebarVisibility = .all } } label: {
                        Image(systemName: "sidebar.left")
                    }.accessibilityLabel("Show sidebar")
                }
            }
            if !showSettings {
                ToolbarItem(placement: .principal) { conversationTitle.dynamicTypeSize(...DynamicTypeSize.accessibility3) }
                if infoAvailable { ToolbarItem(placement: .topBarTrailing) {
                    Button { showInfo.toggle() } label: { PanelToggleIcon(open: showInfo, edge: wide ? .trailing : .bottom, size: 27) }
                        .accessibilityLabel("Conversation info")
                        .accessibilityAddTraits(showInfo ? .isSelected : [])
                } }
                // Regent is one standing conversation: its chat trades the new-chat button for its tasks.
                if let regent = model.selected, regent.isRegent, !regent.id.isEmpty, model.boardSupported { ToolbarItem(placement: .topBarTrailing) {
                    let waiting = regent.regent?.waiting ?? 0
                    Button { showInfo = false; showTasks = true } label: {
                        // Same box as the panel icon beside it, so the two glyphs read at one size; the badge rides
                        // its corner, still inside the bar's glass capsule.
                        Image(systemName: "list.clipboard").font(.system(size: 16, weight: .medium))
                            .frame(width: 27, height: 27)
                            .overlay(alignment: .topTrailing) {
                                if waiting > 0 { SuzentCountBadge(count: waiting, minSize: 15, ring: Color.suzentBackground).offset(x: 7, y: -3) }
                            }
                    }
                    .accessibilityLabel(waiting > 0 ? Text("Tasks, \(waiting) waiting on you") : Text("Tasks"))
                } }
                if !sidebarShown && model.selected?.isRegent != true { ToolbarItem(placement: .topBarTrailing) {
                    Button(action: newConversation) { Image(systemName: "square.and.pencil").font(.system(size: 20, weight: .medium)) }
                        .accessibilityLabel("New conversation")
                        .disabled(model.busy || model.device?.permissions.createChats != true)
                } }
            }
        }
    }

    private var infoAvailable: Bool {
        guard let chat = model.selected, !showSettings else { return false }
        return model.overviewSupported && !chat.id.isEmpty
    }

    /// The iPad sidebar already carries the wordmark and the create button.
    private var sidebarShown: Bool { wide && sidebarVisibility != .detailOnly }

    @ViewBuilder private var conversationTitle: some View {
        if let chat = model.selected, !chat.id.isEmpty {
            if chat.isRegent {
                RegentIdentity(
                    working: model.streaming || chat.isRunning == true,
                    waiting: chat.regent?.waiting ?? 0,
                    running: chat.regent?.running ?? 0,
                    hasBlockingWait: chat.regent?.hasBlockingWait ?? false
                )
            } else {
                // Title first, project beneath it in small type: the bar is chrome, so the messages get the room.
                VStack(spacing: 1) {
                    Text(chat.title).suzentFont(15.5, weight: .semibold)
                        .lineLimit(1).truncationMode(.tail)
                    if let project = chat.projectName {
                        Text(project).suzentFont(11.5).foregroundStyle(Color.suzentMuted).lineLimit(1)
                    }
                }.padding(.horizontal, 8).multilineTextAlignment(.center)
            }
        } else if !sidebarShown { SuzentWordmark() }
    }

    private func regentHero(_ regent: Chat) -> some View {
        Button { openSidebarChat(regent) } label: {
            RegentHero(working: regent.isRunning == true || (model.selected?.isRegent == true && model.streaming),
                       waiting: regent.regent?.waiting ?? 0,
                       running: regent.regent?.running ?? 0,
                       hasBlockingWait: regent.regent?.hasBlockingWait ?? false,
                       unread: model.selected?.isRegent == true ? 0 : regent.regent?.unread ?? 0,
                       lastMessage: regent.regent?.lastMessage,
                       lastMessageAt: regent.regent?.lastMessageAt, coronation: regentPressed)
                .frame(maxWidth: .infinity).padding(.vertical, 18).contentShape(Rectangle())
                .overlay(alignment: .bottom) { Rectangle().fill(Color.suzentText.opacity(0.08)).frame(height: 1) }
        }.buttonStyle(PressReportingButtonStyle(pressed: $regentPressed)).disabled(model.busy)
    }

    private func sidebar(home: Bool) -> some View {
        let searchQuery = ChatPageQuery("search", value: search.trimmingCharacters(in: .whitespacesAndNewlines))
        let boardStatuses = sidebarBoardStatuses(model.board)
        // The board lifts waiting, running and resolved chats out of Recent, like the desktop's left board.
        let boardIDs = Set(model.board.filter { $0.state != .idle }.map(\.chatId))
        // A pinned chat shows once: under Waiting while it needs you, otherwise in its pinned place.
        let waitingIDs = Set(model.board.filter { $0.state == .waiting }.map(\.chatId))
        let pinnedPage = model.pageChats(ChatPageQuery("pinned"))
        let pinnedRows = sidebarChats(pinnedPage, search: "", expanded: expandedAgents, collapsed: collapsedAgents, boardStatuses: boardStatuses, hiding: waitingIDs)
        let pinnedOwnedIDs = Set(pinnedPage.map(\.id)).subtracting(waitingIDs)
        let recentRows = sidebarChats(model.pageChats(ChatPageQuery()), search: "", expanded: expandedAgents, collapsed: collapsedAgents, boardStatuses: boardStatuses, hiding: boardIDs.union(pinnedOwnedIDs))
        let board = model.board.filter { row in row.state == .waiting || !pinnedRows.contains { $0.id == row.chatId } }
        let mode = listMode
        return VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 12) {
                // The wordmark, not the logo face: Regent's row right below already shows the face.
                SuzentWordmark()
                Spacer()
                if home {
                    // Phones search on their own page, so results never share the screen with the home list.
                    Button { path = [.search] } label: {
                        Image(systemName: "magnifyingglass").font(.system(size: 20, weight: .medium)).frame(width: 44, height: 44)
                    }.buttonStyle(.plain).accessibilityLabel("Search chats")
                } else {
                    HStack(spacing: 2) {
                        Button { withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.25)) { sidebarVisibility = .detailOnly } } label: {
                            Image(systemName: "sidebar.left").font(.system(size: 18)).frame(width: 44, height: 44)
                        }.buttonStyle(.plain).accessibilityLabel("Hide sidebar")
                        Button(action: openSettings) {
                            Image(systemName: "gearshape").font(.system(size: 20)).frame(width: 44, height: 44)
                        }.buttonStyle(.plain).accessibilityLabel("Settings")
                        newConversationIcon
                    }
                }
            }.frame(minHeight: 44).padding(.leading, 20).padding(.trailing, home ? 20 : 14).padding(.top, 4).padding(.bottom, home ? 0 : 4)
                .dynamicTypeSize(...DynamicTypeSize.accessibility3)
            if let desktop = model.activeDesktop, !model.isDemo {
                desktopSwitcher(desktop).padding(.horizontal, 20)
            }
            // The phone scrolls Regent and the list picker away with the chats, so the rows get the screen.
            if !home, let regent = model.chats.first(where: { $0.isRegent }) {
                regentHero(regent).padding(.horizontal, 16)
            }
            if !home {
                HStack(spacing: 8) {
                    Image(systemName: "magnifyingglass").font(.system(size: 14, weight: .medium))
                    TextField("Search chats", text: $search).suzentFont(14)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    if !search.isEmpty {
                        Button { search = "" } label: { Image(systemName: "xmark").font(.system(size: 12, weight: .semibold)) }
                            .buttonStyle(.plain).frame(minWidth: 28, minHeight: 36).accessibilityLabel("Clear search")
                    }
                }.padding(.horizontal, 10).frame(minHeight: 38)
                    .background(Color.suzentBackground, in: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous)
                        .strokeBorder(Color.suzentOutline, lineWidth: 1))
                    .padding(.horizontal, 16).padding(.top, 8).padding(.bottom, 12)
            }
            if search.isEmpty && !home {
                HomeListPicker(selection: $listMode, modes: [.recent, .projects]).padding(.horizontal, 16)
            }
            ScrollViewReader { reader in
                List {
                    Color.clear.frame(height: 0).id("sidebar-top").sidebarListRow(0).accessibilityHidden(true)
                    if home {
                        if let regent = model.chats.first(where: { $0.isRegent }) { regentHero(regent).sidebarListRow(0) }
                        if search.isEmpty {
                            HomeListPicker(selection: $listMode, modes: [.recent, .projects]).sidebarListRow(4)
                        }
                    }
                    if !search.isEmpty {
                        ChatListHeading(title: "Search results").sidebarListRow()
                        let rows = sidebarChats(model.pageChats(searchQuery), search: search, expanded: expandedAgents, collapsed: collapsedAgents, boardStatuses: boardStatuses)
                        conversationRows(rows, scope: "search", isSearching: true)
                        pageFooter(searchQuery)
                        if rows.isEmpty && model.chatPages[searchQuery] != nil {
                            SuzentEmptyState(systemImage: "magnifyingglass", message: "No matching chats").sidebarListRow()
                        }
                    } else {
                        switch mode {
                        case .recent:
                            // Pinned chats are the user's own picks, so they stay on top; the board follows.
                            if !pinnedRows.isEmpty {
                                conversationRows(pinnedRows, scope: "pinned")
                                pageFooter(ChatPageQuery("pinned"))
                            }
                            boardSections(board)
                            // One unbroken run, as in a messaging app; a hairline only parts it from the board above.
                            if !recentRows.isEmpty && board.contains(where: { $0.state == .waiting || $0.state == .running }) {
                                Rectangle().fill(Color.suzentText.opacity(0.08)).frame(height: 1).padding(.vertical, 10)
                                    .sidebarListRow().accessibilityHidden(true)
                            }
                            conversationRows(recentRows, scope: "recent")
                            pageFooter(ChatPageQuery())
                            resolvedFold(board)
                            if pinnedRows.isEmpty && recentRows.isEmpty && boardIDs.isEmpty {
                                SuzentEmptyState(systemImage: "bubble.left.and.bubble.right", message: "No chats yet").sidebarListRow()
                            }
                        case .projects:
                            ForEach(projects) { project in projectSection(project) }
                            if projects.isEmpty {
                                SuzentEmptyState(systemImage: "folder", message: "No projects yet").sidebarListRow()
                            }
                        }
                    }
                }
                .listStyle(.plain)
                .scrollContentBackground(.hidden)
                .environment(\.defaultMinListRowHeight, 0)
                .refreshable { await model.refresh() }
                .contentMargins(.bottom, home ? 88 : 0, for: .scrollContent)
                .overlay(alignment: .bottomTrailing) { if home { newConversationFloatingButton } }
                .task(id: "\(search):\(model.navigationVersion)") {
                    guard !search.isEmpty else { return }
                    do { try await Task.sleep(for: .milliseconds(300)); try Task.checkCancellation() }
                    catch { return }
                    await model.loadPage(searchQuery)
                }
                .onChange(of: model.selected?.id) { _, _ in expandSelectedAgents() }
                .onChange(of: model.chats.map(\.id)) { _, _ in expandSelectedAgents() }
                .onChange(of: model.pinnedVersion) { _, _ in
                    withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.22)) {
                        reader.scrollTo("sidebar-top", anchor: .top)
                    }
                }
            }
        }
        .background(Color.suzentBackground)
        // The list keeps its branded header; pushed pages use the system bar and its back gesture.
        .toolbar(.hidden, for: .navigationBar)
    }

    /// What waits on you first, then what is running: the desktop Regent board's order, above the
    /// ordinary Recent list. Resolved chats fold away at the bottom of the list.
    @ViewBuilder private func boardSections(_ board: [ChatBoardRow]) -> some View {
        let waiting = board.filter { $0.state == .waiting }.enumerated()
            .sorted { ($0.element.blocksChat ? 0 : 1, $0.offset) < ($1.element.blocksChat ? 0 : 1, $1.offset) }.map(\.element)
        let running = board.filter { $0.state == .running }
        let preview = 4
        if !waiting.isEmpty {
            ChatListHeading(title: "Waiting on you", count: waiting.count).sidebarListRow()
            boardRows(boardWaitingExpanded ? waiting : Array(waiting.prefix(preview)), scope: "board-waiting")
            if waiting.count > preview {
                Button {
                    withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.18)) { boardWaitingExpanded.toggle() }
                } label: {
                    HStack(spacing: 4) {
                        Text(boardWaitingExpanded ? "Show less" : "\(waiting.count - preview) more")
                        Image(systemName: "chevron.down").font(.system(size: 9, weight: .bold))
                            .rotationEffect(.degrees(boardWaitingExpanded ? 180 : 0))
                    }.suzentFont(PresentationTokens.typeSidebarSection, weight: .bold).foregroundStyle(Color.suzentMuted)
                        .padding(.leading, ChatRowLead.edge).frame(maxWidth: .infinity, minHeight: 32, alignment: .leading).contentShape(Rectangle())
                }.buttonStyle(.plain).sidebarListRow(0)
            }
        }
        if !running.isEmpty {
            ChatListHeading(title: "Running", count: running.count).sidebarListRow()
            boardRows(running, scope: "board-running")
        }
    }

    /// Resolved board chats, folded behind a quiet link at the end of the list.
    @ViewBuilder private func resolvedFold(_ board: [ChatBoardRow]) -> some View {
        let resolved = board.filter { $0.state == .resolved }
        if !resolved.isEmpty {
            Button {
                withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.18)) { boardResolvedOpen.toggle() }
            } label: {
                HStack(spacing: 0) {
                    Text("Resolved")
                    Text(" · \(resolved.count)").monospacedDigit()
                    Image(systemName: "chevron.right").font(.system(size: 10, weight: .bold)).padding(.leading, 6)
                        .rotationEffect(.degrees(boardResolvedOpen ? 90 : 0))
                }.suzentFont(13, weight: .semibold).foregroundStyle(Color.suzentMuted)
                    .padding(.leading, ChatRowLead.edge)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading).contentShape(Rectangle())
            }.buttonStyle(.plain)
                .accessibilityValue(boardResolvedOpen ? Text("Expanded") : Text("Collapsed"))
                .sidebarListRow()
            if boardResolvedOpen { boardRows(resolved, scope: "board-resolved") }
        }
    }

    /// Only a chat stopped on a question or an approval gets a card; the rest stay plain rows, resolved by swipe.
    private func boardRows(_ rows: [ChatBoardRow], scope: String) -> some View {
        ForEach(rows.map { ("\(scope):\($0.id)", $0) }, id: \.0) { item in
            let row = item.1
            let selected = wide && model.selected?.id == row.chatId && !showSettings
            let open = { openSidebarChat(model.chats.first { $0.id == row.chatId } ?? Chat(id: row.chatId, title: row.title)) }
            Group {
                if row.state == .waiting && row.blocksChat {
                    ChatBoardWaitingCard(row: row, selected: selected, enabled: !model.busy, open: open)
                } else {
                    ChatBoardRowView(row: row, selected: selected, enabled: !model.busy,
                                     canManage: model.device?.permissions.manageChats == true,
                                     resolve: { resolved in Task { await model.resolveBoardChat(row.chatId, resolved: resolved) } },
                                     open: open)
                }
            }.sidebarListRow(2)
        }
    }

    /// The sidebar header's create button, shared by the phone home and the iPad sidebar; drawn like the
    /// header's other icons so nothing in the header is heavier than the rest.
    private var newConversationIcon: some View {
        Button(action: newConversation) {
            Image(systemName: "square.and.pencil").font(.system(size: 20, weight: .medium))
                .frame(width: 44, height: 44).contentShape(Rectangle())
        }.buttonStyle(.plain).accessibilityLabel("New conversation")
            .disabled(model.busy || model.device?.permissions.createChats != true)
    }

    /// New chat on the phone home, where the thumb rests; the iPad sidebar keeps the header icon.
    @ViewBuilder private var newConversationFloatingButton: some View {
        if model.device?.permissions.createChats == true {
            Button { if !model.busy { newConversation() } } label: {
                Image(systemName: "square.and.pencil").font(.system(size: 22, weight: .semibold))
                    .foregroundStyle(Color.black)
                    .frame(width: 56, height: 56)
                    .background(Color.suzentYellow, in: RoundedRectangle(cornerRadius: MobileRadius.card, style: .continuous))
                    .shadow(color: .black.opacity(0.18), radius: 8, y: 3)
            }.buttonStyle(SuzentPressStyle()).accessibilityLabel("New conversation")
                .padding(.trailing, 16).padding(.bottom, 16)
        }
    }

    private var searchPage: some View {
        let term = searchText.trimmingCharacters(in: .whitespacesAndNewlines)
        let query = ChatPageQuery("search", value: term)
        return VStack(spacing: 0) {
            HStack(spacing: 12) {
                SearchPageField(text: $searchText)
                Button("Cancel") { path = [] }.buttonStyle(.plain).frame(minHeight: 44)
            }.padding(.horizontal, 16).padding(.top, 4).padding(.bottom, 8)
                .dynamicTypeSize(...DynamicTypeSize.accessibility3)
            List {
                if term.isEmpty {
                    SuzentEmptyState(systemImage: "magnifyingglass", message: "Search the titles of every chat this phone can read.").sidebarListRow()
                } else {
                    let rows = sidebarChats(model.pageChats(query), search: term, expanded: expandedAgents, collapsed: collapsedAgents, boardStatuses: sidebarBoardStatuses(model.board))
                    conversationRows(rows, scope: "search", isSearching: true)
                    pageFooter(query)
                    if rows.isEmpty && model.chatPages[query] != nil {
                        SuzentEmptyState(systemImage: "magnifyingglass", message: "No matching chats").sidebarListRow()
                    }
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .scrollDismissesKeyboard(.immediately)
            .environment(\.defaultMinListRowHeight, 0)
            .task(id: "\(term):\(model.navigationVersion)") {
                guard !term.isEmpty else { return }
                do { try await Task.sleep(for: .milliseconds(300)); try Task.checkCancellation() }
                catch { return }
                await model.loadPage(query)
            }
        }
        .background(Color.suzentBackground)
        .toolbar(.hidden, for: .navigationBar)
    }

    @ViewBuilder private func pageFooter(_ query: ChatPageQuery) -> some View {
        if model.loadingPages.contains(query) {
            ProgressView().frame(maxWidth: .infinity, minHeight: 44).accessibilityLabel("Loading conversations").sidebarListRow()
        } else if model.chatPages[query]?.nextOffset != nil || model.chatPages[query] == nil {
            Button("Load more") { Task { await model.loadPage(query, more: model.chatPages[query] != nil) } }
                .font(.caption).foregroundStyle(Color.suzentMuted).frame(maxWidth: .infinity, minHeight: 44)
                .contentShape(Rectangle()).buttonStyle(.plain).sidebarListRow()
        }
    }

    @ViewBuilder private func projectSection(_ project: Project) -> some View {
        let query = ChatPageQuery("project", value: project.id)
        let boardStatuses = sidebarBoardStatuses(model.board)
        let rows = sidebarChats(model.pageChats(query), search: "", expanded: expandedAgents, collapsed: collapsedAgents, boardStatuses: boardStatuses)
        let projectStatus = sidebarProjectStatus(
            projectID: project.id,
            projectName: project.name,
            projectRunning: project.running == true,
            loadedRows: rows,
            board: model.board
        )
        let projectOpen = expandedProject == project.id
        let isOpen = projectOpen || !search.isEmpty
        Button {
            expandedProject = projectOpen ? nil : project.id
        } label: {
            // A group label like the day headings, so a project never reads as one more chat; unread lifts it to ink.
            let label = !isOpen && project.unread == true ? Color.suzentText : Color.suzentMuted
            HStack(spacing: 8) {
                HStack(spacing: 4) {
                    Text(project.name).suzentFont(14, weight: .semibold).lineLimit(1).truncationMode(.tail)
                    Image(systemName: "chevron.right").font(.system(size: 10, weight: .semibold))
                        .rotationEffect(.degrees(isOpen ? 90 : 0))
                }.foregroundStyle(label)
                Spacer(minLength: 0)
                if let projectStatus { ChatStatusMark(kind: projectStatus.kind) }
                Text("\(project.chatCount ?? rows.count)").suzentFont(13).monospacedDigit().foregroundStyle(Color.suzentMuted)
            }
            .padding(.horizontal, ChatRowLead.edge)
            .frame(maxWidth: .infinity, minHeight: 48, alignment: .leading)
            .contentShape(Rectangle())
        }.buttonStyle(ChatRowButtonStyle(selected: false, hairline: projects.first?.id != project.id))
            .accessibilityValue(isOpen ? Text("Expanded") : Text("Collapsed"))
            .sidebarListRow(1)
            .task(id: "\(isOpen):\(model.navigationVersion)") {
                if isOpen { await model.loadPage(query) }
            }
        if isOpen {
            conversationRows(rows, scope: "project:\(project.id)", spacing: 0, showProject: false)
            pageFooter(query)
        }
    }

    /// One List holds every section and a chat can sit in several (Recent and its project), so row
    /// identity is scoped per section; a shared chat id makes the List reorder rows on expand.
    private func toggleAgentExpansion(_ id: String, currentlyExpanded: Bool) {
        if currentlyExpanded {
            expandedAgents.remove(id)
            collapsedAgents.insert(id)
        } else {
            collapsedAgents.remove(id)
            expandedAgents.insert(id)
        }
    }

    private func conversationRows(_ entries: [SidebarChatEntry], scope: String, spacing: CGFloat = 2, isSearching: Bool = false,
                                  showProject: Bool = true) -> some View {
        ForEach(Array(entries.enumerated()).map { ("\(scope):\($0.element.id)", $0.offset, $0.element) }, id: \.0) { item in
            let entry = item.2
            let chat = entry.chat
            let fallbackParentTitle = chat.isSubagent
                ? model.chats.first { $0.id == chat.parentChatId }?.title
                : (chat.isFork ? (model.chats.first { $0.id == chat.forkedFromChatId }?.title ?? chat.forkedFromChatTitle) : nil)
            let topInset: CGFloat = entry.depth > 0 ? 0 : spacing
            let continuesTree = entry.isExpanded || (entry.depth > 0 && (!entry.isLastSibling || entry.ancestorHasNext.contains(true)))
            let bottomInset: CGFloat = continuesTree ? 0 : spacing
            ChatSidebarRow(entry: entry,
                           selected: wide && model.selected?.id == chat.id && !showSettings,
                           parentTitle: fallbackParentTitle,
                           isSearching: isSearching,
                           toggleChildren: {
                withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.16)) {
                    toggleAgentExpansion(chat.id, currentlyExpanded: entry.isExpanded)
                }
            },
                           enabled: !model.busy, canManage: model.device?.permissions.manageChats == true,
                           projects: model.projects, manage: { action, value in
                Task { await model.manageChat(chat, action: action, value: value) }
            }, showProject: showProject) { openSidebarChat(chat) }
                .sidebarTreeListRow(top: topInset, bottom: bottomInset)
        }
    }

    private func openSidebarChat(_ chat: Chat) {
        mailboxOpen = false
        returnToRegent = false
        showConversation()
        Task { await model.open(chat) }
    }

    /// Jumps from Regent's dispatch link or work queue into a session while keeping a one-tap way back.
    private func openFromRegent(chatID: String, title: String) {
        let fromRegent = model.selected?.isRegent == true
        let target = model.chats.first { $0.id == chatID } ?? Chat(id: chatID, title: title)
        if fromRegent && !target.isRegent { returnToRegent = true }
        else if target.isRegent { returnToRegent = false }
        Task { await model.open(target) }
    }

    private var backToRegent: Bool {
        returnToRegent && !showSettings && model.selected.map { !$0.isRegent && !$0.id.isEmpty } == true
    }

    private func returnBackToRegent() {
        returnToRegent = false
        guard let regent = model.chats.first(where: { $0.isRegent }) else { return }
        Task { await model.open(regent) }
    }

    private func expandSelectedAgents() {
        guard let selectedID = model.selected?.id else { return }
        let parents = sidebarAncestorIDs(for: selectedID, in: model.chats)
        expandedAgents.formUnion(parents)
        collapsedAgents.subtract(parents)
    }

    /// Desktop status line order: paused (with failure) → failed → next run → active;
    /// a running task keeps the marker and still reports the schedule.
    private func scheduledTaskStatus(_ task: ScheduledTask) -> String {
        if !task.active { return task.unresolvedError ? String(localized: "Paused · Failed") : String(localized: "Paused") }
        if task.unresolvedError { return String(localized: "Last run failed") }
        if let raw = task.nextRunAt, let date = suzentParseDate(raw) {
            return String(localized: "Next run: \(date.suzentStamp)")
        }
        return String(localized: "Active")
    }

    private func scheduledTaskActivity(_ task: ScheduledTask) -> String {
        let raw = task.failureHandled ? task.chatUpdatedAt : task.lastRunAt
        return raw.flatMap(suzentParseDate)?.suzentStamp ?? String(localized: "Not yet")
    }

    private func scheduledTaskRow(_ task: ScheduledTask, root: SidebarChatEntry?) -> some View {
        Button {
            if let id = task.chatId { openSidebarChat(model.chats.first { $0.id == id } ?? Chat(id: id, title: task.name)) }
        } label: {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 0) {
                    Text(task.name).suzentFont(PresentationTokens.typeCaption, weight: .medium)
                        .lineLimit(1).truncationMode(.tail)
                    HStack(spacing: 6) {
                        if task.isRunning { Rectangle().fill(Color.suzentLink).frame(width: 8, height: 8) }
                        Text(scheduledTaskStatus(task)).lineLimit(1).truncationMode(.tail)
                        if let root, root.childCount > 0 {
                            Text("·")
                            SidebarFoldControl(count: root.childCount, hasForkDescendant: root.hasForkDescendant, expanded: root.isExpanded, toggle: {}).hidden()
                                .anchorPreference(key: SidebarFoldAnchorKey.self, value: .bounds) { $0 }
                        }
                    }.suzentFont(PresentationTokens.typeSidebarSection, weight: .medium)
                        .foregroundStyle(Color.suzentMuted)
                    if task.chatId == nil {
                        Text("No conversation yet").suzentFont(PresentationTokens.typeSidebarSection, weight: .medium)
                            .foregroundStyle(Color.suzentMuted)
                    }
                }.frame(maxWidth: .infinity, alignment: .leading)
                Text(scheduledTaskActivity(task))
                    .suzentFont(PresentationTokens.typeSidebarSection, weight: .medium).monospacedDigit()
                    .foregroundStyle(Color.suzentMuted).lineLimit(1).padding(.leading, 8)
            }.padding(.horizontal, 12).padding(.vertical, PresentationTokens.spaceRow).frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
        }.buttonStyle(ChatRowButtonStyle(selected: wide && task.chatId != nil && model.selected?.id == task.chatId && !showSettings))
            .disabled(model.busy || task.chatId == nil)
            .overlayPreferenceValue(SidebarFoldAnchorKey.self) { anchor in
                GeometryReader { proxy in
                    if let anchor, let root {
                        let rect = proxy[anchor]
                        SidebarFoldControl(count: root.childCount, hasForkDescendant: root.hasForkDescendant, expanded: root.isExpanded) {
                            toggleAgentExpansion(root.id, currentlyExpanded: root.isExpanded)
                        }
                        .frame(width: rect.width, height: rect.height)
                        .offset(x: rect.minX, y: rect.minY)
                    }
                }
            }
    }

    private var settings: some View {
        Form {
            if let profile = settingsProfile {
                Section {
                } header: {
                    NavigationLink(value: Route.settings(.desktops)) {
                        IdentityProfileHeader(identity: profile.identity, phone: profile.phone)
                    }.buttonStyle(.plain).textCase(nil)
                        .padding(.horizontal, -PresentationTokens.spacePage)
                }
            }
            if !model.isDemo, model.identityStatus == "pending", let desktop = model.activeDesktop {
                Section {
                } header: {
                    IdentityPendingNotice(desktopName: desktop.name).textCase(nil)
                        .padding(.horizontal, -PresentationTokens.spacePage)
                }
            }
            if !model.isDemo, model.identity == nil, let desktop = model.activeDesktop {
                // In the header, so the grouped list neither clips the card nor adds its own chevron.
                Section {
                } header: {
                    VStack(alignment: .leading, spacing: PresentationTokens.spaceSmall) {
                        HStack {
                            settingsHeader("Connection")
                            Spacer()
                            if model.desktops.count > 1 { Text("\(model.desktops.count) desktops").foregroundStyle(Color.suzentMuted) }
                        }
                        NavigationLink(value: Route.settings(.desktops)) {
                            DesktopCard(desktop: desktop, origin: model.origin, connected: model.connected)
                        }.buttonStyle(.plain).textCase(nil)
                            // Out to the grouped rows' edges, which sit wider than header text.
                            .padding(.horizontal, -PresentationTokens.spacePage)
                    }
                }
            }
            Section {
                if model.isDemo {
                    NavigationLink(value: Route.settings(.demo)) {
                        settingsDirectoryRow(icon: "play.circle", title: "Offline demo")
                    }
                } else {
                    NavigationLink(value: Route.settings(.desktop)) {
                        HStack(spacing: PresentationTokens.spaceMedium) {
                            settingsIcon("desktopcomputer")
                            VStack(alignment: .leading, spacing: 3) {
                                if let desktop = model.activeDesktop {
                                    Text(verbatim: desktop.name).foregroundStyle(Color.suzentText).lineLimit(1)
                                    DesktopStateLine(connected: model.connected)
                                } else {
                                    Text("This desktop").foregroundStyle(Color.suzentText)
                                }
                            }
                        }
                    }.accessibilityHint(Text("This desktop"))
                }
            } header: {
                if model.isDemo || model.identity != nil || model.activeDesktop == nil { settingsHeader("Connection") }
            }
            Section {
                NavigationLink(value: Route.settings(.preferences)) {
                    HStack(spacing: PresentationTokens.spaceMedium) {
                        settingsIcon("slider.horizontal.3")
                        Text("Preferences").foregroundStyle(Color.suzentText)
                        Spacer(minLength: 8)
                        Text(appearance.title).suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                    }
                }
                NavigationLink(value: Route.settings(.about)) {
                    HStack(spacing: PresentationTokens.spaceMedium) {
                        settingsIcon("info.circle")
                        Text("About").foregroundStyle(Color.suzentText)
                        Spacer(minLength: 8)
                        if let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String {
                            Text(verbatim: version).suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                        }
                    }
                }
            } header: {
                settingsHeader("App")
            }
        }
        .formStyle(.grouped)
        .scrollContentBackground(.hidden)
        .background(Color.suzentBackground)
        .tint(Color.suzentText)
    }

    /// The identity heading the page, or the demo's sample one.
    private var settingsProfile: (identity: IdentityRoster, phone: IdentityRoster.Device?)? {
        if model.isDemo {
            guard let sample = model.demoIdentity else { return nil }
            return (sample.roster, sample.phoneKey.flatMap(sample.roster.device))
        }
        guard let identity = model.identity else { return nil }
        return (identity, model.identityPhone)
    }

    private func settingsIcon(_ name: String) -> some View {
        Image(systemName: name)
            .font(.system(size: 16, weight: .medium))
            .foregroundStyle(Color.suzentText)
            .frame(width: 22)
    }

    private func settingsDirectoryRow(icon: String, title: LocalizedStringKey) -> some View {
        HStack(spacing: PresentationTokens.spaceMedium) {
            settingsIcon(icon)
            Text(title).foregroundStyle(Color.suzentText)
        }
    }

    private func openSettings(_ page: SettingsPage) {
        if wide { detailPath.append(.settings(page)) } else { path.append(.settings(page)) }
    }

    @ViewBuilder private func settingsSubpage(_ page: SettingsPage) -> some View {
        switch page {
        case .desktops:
            if model.isDemo, let sample = model.demoIdentity {
                DemoIdentityPage(sample: sample) { openSettings(.demo) }
            } else {
                DesktopsPage(model: model, openDesktopSettings: { openSettings(.desktop) }) { repairScanner = true }
            }
        case .demo: demoSettingsPage
        case .desktop: desktopSettingsPage
        case .preferences: preferencesSettingsPage
        case .about: aboutSettingsPage
        }
    }

    private var demoSettingsPage: some View {
        Form {
            Section {
                Button("Reset demo") { Task { await model.resetDemo() } }.disabled(model.busy)
                Button("Exit demo") { model.exitDemo() }.disabled(model.busy)
            } footer: {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Explore with sample data. No desktop, API key, or internet required.")
                    Text("Pairing and Node connections require a real desktop. Attachments stay on this device and are not analysed.")
                }.foregroundStyle(Color.suzentMuted)
            }
        }
        .formStyle(.grouped)
        .scrollContentBackground(.hidden)
        .background(Color.suzentBackground)
        .tint(Color.suzentText)
        .navigationTitle("Offline demo")
        .navigationBarTitleDisplayMode(.inline)
    }

    private var desktopSettingsPage: some View {
        Form {
            // Everything here applies to the connected desktop only, so it lives in one section.
            Section {
                if let desktop = model.activeDesktop {
                    VStack(alignment: .leading, spacing: 3) {
                        Text(desktop.name).suzentFont(PresentationTokens.typeControl, weight: .semibold).lineLimit(1)
                        DesktopStatusLine(origin: displayOrigin(model.origin), connected: model.connected)
                    }.accessibilityElement(children: .combine)
                }
                NavigationLink {
                    ScrollView {
                        if let device = model.device {
                            ClientPermissionsView(device: device, origin: model.origin)
                                .frame(maxWidth: .infinity, alignment: .leading).padding(PresentationTokens.spacePage)
                        }
                    }.background(Color.suzentBackground)
                        .navigationTitle("Permissions").navigationBarTitleDisplayMode(.inline)
                } label: { Text("Permissions") }.disabled(model.device == nil)
                if !model.nodeAutomatic {
                    Toggle(isOn: Binding(get: { model.nodeEnabled }, set: { model.toggleNode($0) })) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Enable foreground Node")
                            if model.nodeEnabled {
                                Text(model.nodeStatus).font(.caption).foregroundStyle(Color.suzentMuted)
                            }
                        }
                    }.tint(Color.suzentYellow)
                }
                if model.pushAlertsSupported {
                    Toggle(isOn: Binding(get: { model.alertsEnabled }, set: { enabled in Task { await model.setAlerts(enabled) } })) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Alerts")
                            if let notice = model.alertsNotice {
                                Text(notice).font(.caption).foregroundStyle(Color.suzentDanger)
                            }
                        }
                    }.tint(Color.suzentYellow).disabled(model.alertsBusy || !model.connected)
                    if model.alertCategoriesSupported, let record = model.activeAlertRecord {
                        let locked = record.sendToken == nil
                        Toggle(isOn: Binding(get: { record.desktopReplies }, set: { on in Task { await model.setAlertCategories(replies: on, inbox: record.inbox) } })) {
                            alertCategoryLabel("Replies", detail: "When a reply finishes and you're not looking at it on the computer")
                        }.tint(Color.suzentYellow).padding(.leading, PresentationTokens.spacePage)
                            .disabled(locked || model.alertsBusy || !model.connected)
                        Toggle(isOn: Binding(get: { record.desktopInbox }, set: { on in Task { await model.setAlertCategories(replies: record.replies, inbox: on) } })) {
                            alertCategoryLabel("Inbox", detail: "Inbox messages, scheduled task results and Regent reports")
                        }.tint(Color.suzentYellow).padding(.leading, PresentationTokens.spacePage)
                            .disabled(locked || model.alertsBusy || !model.connected)
                        if locked {
                            Text("Turn Alerts off and on again to choose these.")
                                .font(.caption).foregroundStyle(Color.suzentMuted)
                                .padding(.leading, PresentationTokens.spacePage)
                        }
                    }
                }
                Button("Pair again") { model.beginPairing(repairActive: true); repairScanner = true }.disabled(model.busy || model.streaming)
                Button("Forget this desktop", role: .destructive) { confirmForget = true }
                    .foregroundStyle(Color.suzentDanger).disabled(model.busy)
            } footer: {
                VStack(alignment: .leading, spacing: PresentationTokens.spaceSmall) {
                    if model.pushAlertsSupported {
                        Text("Alerts buzz this phone when a chat is waiting for your approval or answer.")
                    }
                    Text("To revoke access, also remove its credentials on the desktop.")
                }.foregroundStyle(Color.suzentMuted)
            }
        }
        .formStyle(.grouped)
        .scrollContentBackground(.hidden)
        .background(Color.suzentBackground)
        .tint(Color.suzentText)
        .navigationTitle("This desktop")
        .navigationBarTitleDisplayMode(.inline)
        .alert("Forget this desktop?", isPresented: $confirmForget) {
            Button("Cancel", role: .cancel) {}
            Button("Forget", role: .destructive) { model.forget() }
        } message: { Text("This phone will need to pair again before it can reach your desktop.") }
    }

    private var preferencesSettingsPage: some View {
        Form {
            PreferencesSection(onAutoplaySpeechChanged: { model.setAutoplaySpeech($0) })
            DictationPacks()
        }
        .formStyle(.grouped)
        .scrollContentBackground(.hidden)
        .background(Color.suzentBackground)
        .tint(Color.suzentText)
        .navigationTitle("Preferences")
        .navigationBarTitleDisplayMode(.inline)
    }

    private var aboutSettingsPage: some View {
        Form {
            Section {
                if !model.isDemo {
                    Button("Try offline demo") { Task { await model.startDemo() } }.disabled(model.busy || model.streaming)
                }
                Link("Privacy policy", destination: suzentPrivacyPolicyURL)
            }
        }
        .formStyle(.grouped)
        .scrollContentBackground(.hidden)
        .background(Color.suzentBackground)
        .tint(Color.suzentText)
        .navigationTitle("About")
        .navigationBarTitleDisplayMode(.inline)
    }

    /// The chat list's desktop button: names the computer in use, and opens the picker to move to another one.
    private func desktopSwitcher(_ desktop: SavedDesktop) -> some View {
        let target = model.desktops.first { $0.id == model.checkingDesktopId }
        return Button { pickingDesktop = true } label: {
            HStack(spacing: 8) {
                if let target {
                    ProgressView().controlSize(.small)
                    Text("Switching to \(target.name)…").lineLimit(1).truncationMode(.tail)
                } else {
                    Image(systemName: "desktopcomputer").font(.system(size: 15, weight: .medium)).foregroundStyle(Color.suzentMuted)
                    Text(desktop.name).lineLimit(1).truncationMode(.tail)
                    if model.connectionStalled {
                        Text("· \(String(localized: "Reconnecting…"))").suzentFont(PresentationTokens.typeLabel)
                            .foregroundStyle(Color.suzentMuted).lineLimit(1).fixedSize()
                    }
                    Image(systemName: "chevron.down").font(.system(size: 12, weight: .semibold)).foregroundStyle(Color.suzentMuted)
                }
            }.suzentFont(PresentationTokens.typeControl, weight: .medium).foregroundStyle(Color.suzentText)
                .padding(.horizontal, 14).frame(minHeight: 44)
                .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain).disabled(target != nil)
        .accessibilityLabel(target.map { Text("Switching to \($0.name)…") } ?? Text("Desktop: \(desktop.name)"))
        .accessibilityHint(Text("Switch desktop"))
        .padding(.vertical, 4)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func tabHeader(_ title: LocalizedStringKey) -> some View {
        Text(title).suzentFont(PresentationTokens.typeControl, weight: .bold)
            .frame(maxWidth: .infinity, minHeight: 44).padding(.top, 4).padding(.bottom, 4)
            .overlay(alignment: .bottom) { Rectangle().fill(Color.suzentText.opacity(0.08)).frame(height: 1) }
            .accessibilityAddTraits(.isHeader)
    }

    private var settingsTab: some View {
        VStack(spacing: 0) {
            tabHeader("Me")
            settings.scrollContentBackground(.hidden)
        }.background(Color.suzentBackground)
    }

    private var inboxTasks: some View {
        VStack(spacing: 0) {
            List { taskRows(scope: "tasks") }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .environment(\.defaultMinListRowHeight, 0)
            .refreshable { await model.refresh() }
        }.background(Color.suzentBackground)
    }

    @ViewBuilder private func taskRows(scope: String) -> some View {
        let groups = scheduledSidebarGroups(model.chats, tasks: model.scheduledTasks, search: "", expanded: expandedAgents, collapsed: collapsedAgents, boardStatuses: sidebarBoardStatuses(model.board))
        if groups.isEmpty {
            SuzentEmptyState(systemImage: "clock", message: "No scheduled tasks on \(model.activeDesktop?.name ?? model.origin)").sidebarListRow()
        }
        ForEach(groups) { group in
            if let task = group.task {
                scheduledTaskRow(task, root: group.root).sidebarListRow()
            } else if let root = group.root { conversationRows([root], scope: scope) }
            conversationRows(group.children, scope: scope, spacing: 0)
        }
    }

    private func settingsHeader(_ title: LocalizedStringKey) -> some View {
        Text(title).foregroundStyle(Color.suzentMuted)
    }

    private func alertCategoryLabel(_ title: LocalizedStringKey, detail: LocalizedStringKey) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title)
            Text(detail).font(.caption).foregroundStyle(Color.suzentMuted)
        }
    }

    private func conversation(_ chat: Chat) -> some View {
        let liveToolIDs = Set(model.liveParts.filter { $0.type == "tool" }.compactMap(\.toolCallId))
        let taskKey = TranscriptTaskKey(
            chatID: chat.id,
            version: model.transcriptVersion,
            messageCount: (chat.messages ?? []).count,
            offset: chat.messageOffset ?? 0,
            liveTools: liveToolIDs,
            liveShown: !model.liveParts.isEmpty
        )
        let cached = model.cachedRows(chat, tools: liveToolIDs, live: taskKey.liveShown)
        // Seed the bottom-anchored scroll view with the latest exchange. SwiftUI
        // otherwise measures offscreen Markdown before placing the bottom anchor.
        let opening = preparedChatID != chat.id
        let savedMessages = opening ? Array((cached ?? []).suffix(taskKey.liveShown ? 1 : 2))
            : (cached ?? preparedRows)
        _ = handoffTick  // read so the hold's timeouts redraw the conversation
        let liveParts = withoutStoredTriggers(handoff.parts(live: model.liveParts, key: taskKey, preparedKey: preparedKey), messages: chat.messages ?? [])
        let holding = handoff.holding
        let foldNewest = handoff.foldNewest
        let preparingHistory = cached == nil && !(chat.messages ?? []).isEmpty && preparedChatID != chat.id
        let loadingHistory = (model.openingChatID == chat.id && (chat.messages ?? []).isEmpty) || preparingHistory
        return GeometryReader { viewport in
        ZStack(alignment: .bottom) {
        VStack(spacing: 0) {
            FollowingChatScrollView(openedVersion: tailPositionVersion, sentVersion: model.sentVersion,
                                   startsAtBottom: !chat.id.isEmpty, live: model.streaming || !liveParts.isEmpty,
                                   prependedVersion: prependedAnchorVersion, prependedAnchorID: prependedAnchorID,
                                   onReachTop: {
                                       if chat.hasOlderMessages && !loadingHistory && !model.loadingOlderMessages {
                                           model.loadOlderMessages()
                                       }
                                   },
                                   dismissKeyboard: { composing = false; attachmentsExpanded = false }) {
                    LazyVStack(alignment: .leading, spacing: PresentationTokens.spaceLarge) {
                        if chat.id.isEmpty { startPage(chat) }
                        let continued = chat.isRegent ? nil : continuedReply(savedMessages, live: liveParts)
                        let messages = chat.isRegent ? regentMessages(savedMessages, liveParts: liveParts)
                            : continued == nil ? savedMessages : Array(savedMessages.dropLast())
                        if loadingHistory { HistoryLoadingIndicator() }
                        if chat.hasOlderMessages && !loadingHistory {
                            HStack {
                                Spacer()
                                if model.loadingOlderMessages {
                                    ProgressView().controlSize(.small)
                                } else {
                                    Button("Load earlier messages") { model.loadOlderMessages() }
                                        .buttonStyle(.plain)
                                        .suzentFont(PresentationTokens.typeLabel, weight: .medium)
                                        .foregroundStyle(Color.suzentMuted)
                                        .frame(minHeight: 36)
                                }
                                Spacer()
                            }
                            .id("older-messages")
                        }
                        if !loadingHistory && chat.isRegent && messages.isEmpty && !model.streaming {
                            RegentGreeting(onQuickPrompt: model.device?.permissions.send == true ? { prompt in
                                Task { await model.sendPrompt(prompt) }
                            } : nil)
                        }
                        if let source = chat.forkedFromChatId {
                            // Desktop's "Continued from" marker: this conversation was branched from another one.
                            Button {
                                var origin = Chat(id: source, title: chat.forkedFromChatTitle ?? "")
                                if let listed = model.chats.first(where: { $0.id == source }) { origin = listed }
                                Task { await model.open(origin) }
                            } label: {
                                HStack(spacing: 6) {
                                    Image(systemName: "arrow.triangle.branch").font(.system(size: 12))
                                    Text((chat.forkedFromChatTitle ?? "").isEmpty ? String(localized: "Continued from another conversation")
                                         : String(format: String(localized: "Continued from %@"), chat.forkedFromChatTitle ?? "")).lineLimit(1)
                                }.suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted).frame(minHeight: 36)
                            }.buttonStyle(.plain)
                        }
                        let hasLiveMessage = model.streaming || !liveParts.isEmpty
                        let liveNow = model.streaming || holding
                        let idle = !model.busy && !hasLiveMessage && chat.isRunning != true
                        let lastUserLocal = (chat.messages ?? []).lastIndex { $0.role == "user" }
                        let lastUser = lastUserLocal.map { (chat.messageOffset ?? 0) + $0 }
                        let canReplay = !chat.isRegent && idle && (chat.model != nil || !(chat.models ?? []).isEmpty) && lastUser != nil && model.device?.permissions.send == true && model.device?.permissions.manageChats == true
                        let lastAssistantIndex = messages.lastIndex { $0.role == "assistant" }
                        ForEach(Array(messages.enumerated()), id: \.element.messageIndex) { index, message in
                            MessageView(message: message, regent: chat.isRegent, isLatest: !hasLiveMessage && index == messages.count - 1,
                                showRegentHeader: chat.isRegent && !hasLiveMessage && index == lastAssistantIndex,
                                fallbackModel: chat.model,
                                canRetry: canReplay && (message.messageIndex == lastUser || (index == messages.count - 1 && message.role == "assistant")),
                                canEdit: canReplay && message.role == "user" && message.messageIndex == lastUser,
                                canFork: !chat.isRegent && idle && message.role == "assistant" && model.device?.permissions.createChats == true,
                                onAction: { action, text in Task { await model.messageAction(message, action: action, text: text) } },
                                onOpenChat: chat.isRegent ? { id, title in openFromRegent(chatID: id, title: title) } : nil,
                                foldOnAppear: foldNewest && index == lastAssistantIndex)
                                .environment(\.railScope, railScope(chatId: chat.id, messageKey: "m\(message.messageIndex)"))
                                .onAppear { if index == messages.count - 1 { SwitchTest.frame(chat.id, live: false) } }
                                .id("\(chat.id)-m-\(message.messageIndex)")
                        }
                        if hasLiveMessage && !(model.attaching && liveParts.isEmpty) {
                            VStack(alignment: .leading, spacing: 10) {
                                // The live turn wears the saved reply's layout, so finishing never shifts or rewraps it.
                                if chat.isRegent {
                                    let isUserTurn = messages.last?.role == "user"
                                    RegentReplyRow(live: liveNow, showHeader: true) {
                                        ActivityTurn(parts: regentDisplayParts(liveParts, live: liveNow, suppressQuietPrefix: !isUserTurn), live: liveNow, regent: true, citationSources: model.liveCitationSources)
                                    }
                                } else {
                                    let sources = (continued?.citationSources ?? []) + model.liveCitationSources.filter { source in
                                        continued?.citationSources.contains { $0.id == source.id } != true
                                    }
                                    if let triggers = continued?.triggers, !triggers.isEmpty { TriggerReferenceView(entries: triggers, citationSources: sources) }
                                    ActivityTurn(parts: continued.map { normalizeParts($0.parts + liveParts) } ?? liveParts, live: liveNow, regent: false, citationSources: sources)
                                }
                            }
                            .onAppear { SwitchTest.frame(chat.id, live: true) }
                            .modifier(SmoothGrowth())
                            .environment(\.railScope, railScope(chatId: chat.id, messageKey: "live\(streamGeneration)"))
                        }
                        if chat.isRegent && idle && !loadingHistory,
                           let brief = RegentBrief(chats: model.board, messages: chat.messages ?? []), !brief.talkedToday {
                            DailyBriefCard(brief: brief) { row in openFromRegent(chatID: row.id, title: row.title) }
                        }
                        if idle && !loadingHistory && !chat.isRegent && messages.last?.role != "user",
                           model.device?.permissions.send == true,
                           let row = model.board.first(where: { $0.chatId == chat.id }),
                           let todo = row.todo, !todo.options.isEmpty {
                            RegentTodoCard(model: model, row: row, todo: todo, editing: $editingReply, onFailure: {
                                if model.error == nil { model.error = String(localized: "Couldn’t update this suggestion") }
                            }).id(todo.id)
                        }
                        Color.clear.frame(height: 1).id("bottom")
                    }.padding(16).readingWidth()
                    .environment(\.surfaceHandler, surfaceHandler(chat))
            }.id(chat.id).environment(\.railChoices, railChoices)
                .environment(\.chatMarkdownCache, model.markdownCache)
                .environment(\.mediaLoader, MediaLoader(
                    load: { [model, chatID = chat.id] item in await model.mediaFile(chatID, item: item) },
                    video: { [model, chatID = chat.id] item in model.mediaVideo(chatID, item: item) }))
                .environment(\.speechPlayer, InlineSpeechPlayer(
                    state: { [model] item in model.speech.state(for: item.id) },
                    toggle: { [model, chatID = chat.id] item in model.speech.toggle(chatID: chatID, item: item) }))
                .environment(\.railSheet, railSheet)
                .environment(\.toolDetails, ToolDetailLoader { [model, chatID = chat.id] id in await model.toolDetail(chatID, toolCallID: id) })
                .sheet(item: $editingReply) { ReplyEditor(edit: $0) }
                .sheet(item: Binding(get: { railSheet.target }, set: { railSheet.target = $0 })) { target in
                    RailSheetView(target: target)
                        .environment(\.toolDetails, ToolDetailLoader { [model, chatID = chat.id] id in await model.toolDetail(chatID, toolCallID: id) })
                        .presentationDetents([.fraction(0.6), .large]).presentationDragIndicator(.visible)
                        .presentationCornerRadius(MobileRadius.sheet)
                }
            if !model.pendingApprovals.isEmpty {
                // Pinned above the composer so a pending decision never scrolls out of reach.
                // Not scrolled as a whole: each card scrolls its own details so its choices never leave the screen.
                ApprovalCards(model: model).frame(maxHeight: viewport.size.height * 0.5)
                    .padding(.horizontal, 12).padding(.top, 4).padding(.bottom, 8).readingWidth()
            }
            toastHost(conversationVisible)
            composer(chat).readingWidth()
        }.frame(width: viewport.size.width, height: viewport.size.height)
        // A sheet like the chat info: it covers the conversation instead of pushing it up.
        AttachmentPanel(model: model, expanded: $attachmentsExpanded)
        }.clipped()
        }.onChange(of: composing) { _, focused in if focused { attachmentsExpanded = false } }
            .onChange(of: chat.id) { _, _ in
                attachmentsExpanded = false
                railChoices.clear()
                railSheet.target = nil
                let step = nextStreamGeneration(0, wasStreaming: false, streaming: model.streaming)
                streamGeneration = step.generation
                sawStreaming = step.streaming
            }
            .onChange(of: model.streaming, initial: true) { _, streaming in
                let step = nextStreamGeneration(streamGeneration, wasStreaming: sawStreaming, streaming: streaming)
                streamGeneration = step.generation
                sawStreaming = step.streaming
            }
            .task(id: holding) {
                guard holding else { return }
                try? await Task.sleep(for: .milliseconds(1500))
                guard !Task.isCancelled else { return }
                handoff.giveUp(); handoffTick += 1
            }
            .task(id: foldNewest) {
                guard foldNewest else { return }
                try? await Task.sleep(for: .milliseconds(1200))
                guard !Task.isCancelled else { return }
                handoff.foldNewest = false; handoffTick += 1
            }
            .task(id: taskKey) {
                let source = chat.messages ?? []
                let offset = chat.messageOffset ?? 0
                let id = chat.id
                let live = liveToolIDs
                let hideDrafts = taskKey.liveShown
                let previousChatID = preparedChatID
                let previousOffset = preparedOffset
                let previousFirstID = preparedRows.first.map { "m-\($0.messageIndex)" }
                if source.isEmpty {
                    preparedRows = []
                    preparedChatID = id
                    preparedOffset = offset
                    preparedKey = taskKey
                    if model.openingChatID != id && positionedOpenedVersion != model.openedVersion {
                        positionedOpenedVersion = model.openedVersion
                        tailPositionVersion += 1
                    }
                    return
                }
                let rows: [DisplayMessage]
                if let cached {
                    if opening && savedMessages.count < cached.count {
                        await Task.yield()
                        guard !Task.isCancelled else { return }
                    }
                    rows = cached
                } else {
                    rows = await Task.detached(priority: .userInitiated) {
                        presentMessages(source, liveToolIds: live, indexOffset: offset, hideDrafts: hideDrafts)
                    }.value
                    guard !Task.isCancelled else { return }
                    model.rememberRows(rows, chat: chat, tools: live, live: hideDrafts)
                }
                preparedRows = rows
                preparedChatID = id
                preparedOffset = offset
                preparedKey = taskKey
                if previousChatID == id && offset < previousOffset, let anchor = previousFirstID {
                    prependedAnchorID = anchor
                    prependedAnchorVersion += 1
                } else if previousChatID != id || positionedOpenedVersion != model.openedVersion {
                    positionedOpenedVersion = model.openedVersion
                    tailPositionVersion += 1
                }
            }
            .onChange(of: model.openedVersion) { _, opened in
                if preparedChatID == chat.id && !loadingHistory && positionedOpenedVersion != opened {
                    positionedOpenedVersion = opened
                    tailPositionVersion += 1
                }
            }
            .task(id: "\(chat.id):\(model.openedVersion)") { await model.watchApprovals(chat.id) }
            .onDisappear { model.voice.stop() }
    }

    private func surfaceHandler(_ chat: Chat) -> SurfaceHandler {
        let answered = answeredQuestions(chat.messages ?? [])
        let idle = !model.busy && !model.streaming && chat.isRunning != true
        let canSend = model.device?.permissions.send == true && !chat.id.isEmpty
        return SurfaceHandler(
            // A blocked question is answered while the run waits; anything else starts a new turn.
            interactive: { surface in
                canSend && (surface.isDeferred ? model.surfacesSupported : idle && !(surface.asking.map(answered.contains) ?? false))
            },
            answered: { surface in surface.asking.map(answered.contains) ?? false },
            act: { surface, action, context in await model.act(on: surface, action: action, context: context) })
    }

    private func composer(_ chat: Chat) -> some View {
        let canDictate = !model.voice.active && !model.busy && model.device?.permissions.send == true
        let holdField = canDictate && (dictation.active ? dictation.field : !composing && model.draft.isEmpty && !attachmentsExpanded)
        let actionWidth: CGFloat = (composerAction(chat) == .redirect ? 88 : 44) + (canDictate && !holdField ? 44 : 0)
        let finishDictation: (String, Bool) -> Void = { text, send in
            guard model.selected?.id == chat.id else { return }
            if send && !model.streaming && chat.isRunning != true && (!chat.id.isEmpty || model.device?.permissions.createChats == true) {
                sends += 1
                Task { @MainActor in
                    guard model.selected?.id == chat.id else { return }
                    await model.sendPrompt(text)
                }
            } else {
                model.draft = dictation.appending(text, to: model.draft)
                composing = true
            }
        }
        // A new chat's box is roomier, still one line: the page has nothing else to read. Its contents sit a
        // uniform inset from the edge, so the plus and the send button are concentric with its rounded ends.
        let fresh = chat.id.isEmpty
        let inset: CGFloat = fresh ? 10 : 4
        let radius: CGFloat = 22 + inset
        return VStack(alignment: .leading, spacing: 8) {
            QueuedMessagesView(model: model)
            if model.voice.active {
                VoiceCubeView(voice: model.voice).frame(height: 112).accessibilityHidden(true)
                HStack(spacing: 10) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(model.voice.status).suzentFont(14, weight: .medium)
                        if !model.voice.transcript.isEmpty {
                            Text(model.voice.transcript).suzentFont(14).lineLimit(3)
                        }
                    }.frame(maxWidth: .infinity, alignment: .leading)

                }.padding(.horizontal, 4)
            }
            PendingAttachmentStrip(model: model)
            DictationHint(hold: dictation)
            HStack(alignment: .center) {
                if model.attachmentsSupported && model.device?.permissions.send == true {
                    Button {
                        withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.2)) {
                            attachmentsExpanded.toggle()
                            if attachmentsExpanded { composing = false }
                        }
                    } label: {
                        // The plus turns into a close mark while the tray is open.
                        Image(systemName: "plus").font(.system(size: 20)).foregroundStyle(Color.suzentMuted)
                            .rotationEffect(.degrees(attachmentsExpanded ? 45 : 0)).frame(width: 44, height: 44)
                    }.buttonStyle(.plain).accessibilityLabel("Attach")
                        .disabled(model.busy || model.attachments.count >= maxAttachments)
                }
                TextField("Message", text: Binding(
                    get: { model.draft },
                    set: { if !dictation.active { model.draft = $0 } }
                ), axis: .vertical).lineLimit(composing || dictation.active ? 1...6 : 1...1).focused($composing)
                    .allowsHitTesting(!holdField && !dictation.active)
                    .tint(Color.suzentLink)
                    // One line is exactly 44pt, the height of the buttons beside it, so the send button lines up with it.
                    .suzentFont(PresentationTokens.typeChat).padding(.horizontal, 4).padding(.vertical, 10).frame(minHeight: 44).disabled(model.busy)
                    .opacity(holdField ? 0 : 1)
                    .overlay {
                        if holdField {
                            DictationButton(hold: dictation, onTap: { composing = true }, onResult: finishDictation).id(chat.id)
                        }
                    }
                if !composing { Color.clear.frame(width: actionWidth, height: 44) }
            }
            if composing { HStack(spacing: 8) {
                Button {
                    composing = false; showModelPicker = true
                } label: {
                    HStack(spacing: 6) {
                        Text(model.selectedModel ?? chat.model ?? chat.acpAgent ?? String(localized: "Desktop model")).lineLimit(1).truncationMode(.middle)
                        Image(systemName: "chevron.down").font(.system(size: 10, weight: .semibold))
                    }.suzentFont(PresentationTokens.typeLabel, weight: .medium).foregroundStyle(Color.suzentMuted).frame(minHeight: 44)
                        // Inset so the label clears the pill's rounded corner.
                        .padding(.leading, 12)
                }.buttonStyle(.plain)
                .disabled(model.busy || model.streaming || (chat.model == nil && (chat.models ?? []).isEmpty) || model.device?.permissions.send != true)
                Spacer(minLength: 8)
                Color.clear.frame(width: actionWidth, height: 44)
            }.transition(.move(edge: .top).combined(with: .opacity)) }
        }.padding(inset)
            // A light pill, so the conversation above stays the focus; the round send button sits concentric in its end.
            .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: radius, style: .continuous))
            .dynamicTypeSize(...DynamicTypeSize.accessibility3)
            // The keyboard's own spring, so the second row grows with the keyboard instead of racing it.
            .animation(reduceMotion ? nil : .interpolatingSpring(mass: 3, stiffness: 1000, damping: 500), value: composing)
            .overlay(alignment: .bottomTrailing) {
                HStack(spacing: 0) {
                    if canDictate && !holdField {
                        DictationButton(hold: dictation, onTap: nil, onResult: finishDictation).id(chat.id)
                    }
                    if !dictation.active {
                        if composerAction(chat) == .redirect { sendAction(chat, action: .queue) }
                        sendAction(chat, action: composerAction(chat))
                    }
                }.frame(width: actionWidth, alignment: .leading).padding(inset)
            }
            .task(id: QueueRelease(chat: chat.id, queued: model.queued.map(\.id), busy: model.busy || model.approvalBusy,
                                   running: model.streaming || chat.isRunning == true, waiting: !model.pendingApprovals.isEmpty)) {
                model.releaseQueued()
            }
            .overlay(RoundedRectangle(cornerRadius: radius, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
            .padding(.horizontal, 12).padding(.bottom, 8)
    }

    private func startPage(_ chat: Chat) -> some View {
        // One size whether or not the keyboard is up: engaging lifts the cube and brings in its orbits, as on desktop.
        // With the keyboard up only the gaps tighten, leaving room above for the orbits.
        VStack(spacing: keyboardVisible ? 10 : 20) {
            GreetingCube(engaged: keyboardVisible).frame(width: 160, height: 160)
            TimelineView(.periodic(from: .now, by: 60)) { context in
                let hour = Calendar.current.component(.hour, from: context.date)
                let greeting: LocalizedStringKey = hour < 5 ? "Night owl?" : hour < 12 ? "Good morning." : hour < 17 ? "Keep building." : hour < 21 ? "Good evening." : "Bed time? Or maybe late night coding?"
                Text(greeting).textCase(.uppercase).suzentFont(30, weight: .black)
                    .multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true)
            }
            SuzentSelectionTrigger(value: chat.projectName ?? String(localized: "Home"), prefix: String(localized: "Creating in")) {
                composing = false; showProjectPicker = true
            }.disabled(model.busy || model.projects.isEmpty)
            if model.isDemo {
                ForEach(model.demoPrompts, id: \.self) { prompt in
                    Button(prompt) { model.draft = prompt; sends += 1; Task { await model.send() } }
                        .buttonStyle(SuzentButtonStyle()).disabled(model.busy || model.streaming)
                }
            }
        }.frame(maxWidth: .infinity).padding(.horizontal, 8).padding(.top, keyboardVisible ? 20 : 32).padding(.bottom, 12)
            .animation(reduceMotion ? nil : .easeInOut(duration: 0.3), value: keyboardVisible)
    }

    private func composerAction(_ chat: Chat) -> ComposerAction {
        let text = !model.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        return ComposerAction.resolve(
            hasContent: text || !model.attachments.isEmpty,
            busy: model.busy, running: model.streaming || chat.isRunning == true,
            voiceActive: model.voice.active, voiceConnecting: model.voice.animationState == "connecting",
            canRedirect: text && model.redirectSupported)
    }

    private func sendAction(_ chat: Chat, action: ComposerAction) -> some View {
        let loading = action == .loading || (action == .stop && model.stopInFlight)
        let label: String = switch action {
        case .voice: String(localized: "Start voice conversation")
        case .send: String(localized: "Send")
        case .loading: String(localized: "Processing…")
        case .connecting: String(localized: "Cancel voice connection")
        case .hangUp: String(localized: "End voice conversation")
        case .stop: model.stopInFlight ? String(localized: "Stopping…") : String(localized: "Stop")
        case .queue: String(localized: "Queue until this turn ends")
        case .redirect: String(localized: "Redirect the agent")
        }
        let symbol: String = switch action {
        case .stop: "stop.fill"
        case .hangUp: "phone.down.fill"
        case .voice: "waveform"
        case .queue: "text.badge.plus"
        case .redirect: "arrow.uturn.right"
        default: "arrow.up"
        }
        let fill: Color = switch action {
        case .stop, .hangUp: Color(presentation: PresentationTokens.danger)
        case .redirect: Color(presentation: PresentationTokens.yellow)
        case .queue: Color.suzentSurface
        default: Color.suzentText
        }
        let tint: Color = action == .redirect ? .black : action == .queue ? Color.suzentText : Color.suzentBackground
        return Button {
            switch action {
            case .voice: composing = false; model.startVoice()
            case .hangUp, .connecting: model.voice.stop()
            case .loading: break
            case .stop:
                guard model.device?.permissions.stop == true else {
                    model.error = String(localized: "Change this phone’s permissions in desktop Settings → Devices to use this action."); return
                }
                Task { await model.stop() }
            case .send:
                guard model.device?.permissions.send == true else {
                    model.error = String(localized: "Change this phone’s permissions in desktop Settings → Devices to use this action."); return
                }
                guard !chat.id.isEmpty || model.device?.permissions.createChats == true else {
                    model.error = String(localized: "Enable Create conversations for this phone, or open an existing conversation."); return
                }
                sends += 1
                Task { await model.send() }
            case .queue, .redirect:
                guard model.device?.permissions.send == true else {
                    model.error = String(localized: "Change this phone’s permissions in desktop Settings → Devices to use this action."); return
                }
                if action == .queue { model.queue() } else { Task { await model.redirect() } }
            }
        } label: {
            Group {
                if loading || action == .connecting { ProgressView().tint(tint) }
                else { Image(systemName: symbol).font(.system(size: action == .stop ? 14 : 20, weight: .bold)) }
            }.foregroundStyle(tint).frame(width: 36, height: 36)
                // Round, concentric with the pill around it; only the pale queue button needs a line to stand out.
                .background(fill, in: Circle())
                .overlay(Circle()
                    .strokeBorder(action == .queue ? Color.suzentLine : .clear, lineWidth: 1))
                .padding(4).contentShape(Rectangle())
        }.buttonStyle(.plain).disabled(loading).accessibilityLabel(label)
    }

}

/// What decides whether the next queued message can go out; any change re-checks it.
private struct QueueRelease: Equatable {
    let chat: String
    let queued: [UUID]
    let busy: Bool
    let running: Bool
    let waiting: Bool
}

private extension View {
    /// Keeps lines readable when the conversation fills a wide iPad column.
    func readingWidth() -> some View { frame(maxWidth: 760).frame(maxWidth: .infinity) }
}

/// Owns its focus: focus state held by the root view does not reach a pushed navigation destination.
private struct SearchPageField: View {
    @Binding var text: String
    @FocusState private var focused: Bool

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass").foregroundStyle(Color.suzentMuted)
            TextField("Search chats", text: $text).suzentFont(16)
                .textInputAutocapitalization(.never).autocorrectionDisabled()
                .submitLabel(.search).focused($focused)
            if !text.isEmpty {
                Button { text = ""; focused = true } label: {
                    Image(systemName: "xmark.circle.fill").foregroundStyle(Color.suzentMuted)
                }.buttonStyle(.plain).frame(minWidth: 32, minHeight: 42).accessibilityLabel("Clear search")
            }
        }.padding(.horizontal, 12).frame(minHeight: 42)
            .background(Color.suzentText.opacity(0.04), in: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
            // Only on the way in: coming back from a result should not raise the keyboard again. Focus set
            // during the push transition is dropped, so it waits for the page to settle.
            .task {
                guard text.isEmpty else { return }
                try? await Task.sleep(for: .milliseconds(450))
                focused = true
            }
    }
}

private struct HistoryLoadingIndicator: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var visible = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            bar(0.72)
            bar(0.94)
            bar(0.48)
        }
        .opacity(visible ? 1 : 0)
        .frame(maxWidth: .infinity, minHeight: 68, alignment: .topLeading)
        .animation(reduceMotion ? nil : .easeOut(duration: 0.18), value: visible)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Loading conversation")
        .accessibilityHidden(!visible)
        .task {
            try? await Task.sleep(for: .milliseconds(180))
            guard !Task.isCancelled else { return }
            visible = true
        }
    }

    private func bar(_ fraction: CGFloat) -> some View {
        RoundedRectangle(cornerRadius: MobileRadius.badge, style: .continuous)
            .fill(Color.suzentLine)
            .frame(height: 12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .scaleEffect(x: fraction, y: 1, anchor: .leading)
            .opacity(reduceMotion ? 0.7 : 1)
    }
}
