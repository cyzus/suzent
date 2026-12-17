import SwiftUI
import SuzentCore

/// Server categories by source, chosen from the header menu so the scope tabs keep the full width.
private enum InboxSource: String, CaseIterable {
    case all, notifications, external, agent
    var title: LocalizedStringKey {
        switch self {
        case .all: "All sources"
        case .notifications: "Notifications"
        case .external: "External"
        case .agent: "Agent"
        }
    }
}

private extension MailboxScope {
    var title: LocalizedStringKey {
        switch self {
        case .unread: "Unread"
        case .all: "All"
        case .needsYou: "Needs you"
        }
    }
}

private extension MailboxDay {
    var title: LocalizedStringKey {
        switch self {
        case .today: "Today"
        case .yesterday: "Yesterday"
        case .earlier: "Earlier"
        }
    }
}

struct MailboxView<TaskContent: View>: View {
    @Bindable var model: MobileModel
    let openThread: (String) -> Void
    @ViewBuilder let tasks: () -> TaskContent
    @State private var showTasks = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(spacing: 0) {
            header
            Rectangle().fill(Color.suzentLine).frame(height: 1)
            if showTasks {
                tasks()
            } else if !model.mailboxSupported {
                ContentUnavailableView("Inbox unavailable", systemImage: "tray", description: Text("Update the desktop to use the mobile inbox."))
            } else {
                filters
                messages
            }
        }.background(Color.suzentBackground)
            .overlay(alignment: .bottom) {
                if model.mailboxUndo != nil && !showTasks {
                    MailboxUndoToast { Task { await model.undoMailboxArchive() } }
                        .transition(reduceMotion ? .opacity : .move(edge: .bottom).combined(with: .opacity))
                }
            }
            .animation(reduceMotion ? nil : .easeOut(duration: 0.2), value: model.mailboxUndo?.token)
            .onAppear { model.mailboxVisible = true }
            .onDisappear { model.mailboxVisible = false }
            .task { await model.refreshMailbox() }
    }

    private var header: some View {
        ZStack {
            VStack(spacing: 4) {
                Text(showTasks ? "Scheduled tasks" : "Inbox").suzentFont(18, weight: .bold)
                if let desktop = model.activeDesktop, !model.isDemo {
                    Text(desktop.name).suzentFont(11).foregroundStyle(Color.suzentMuted).lineLimit(1)
                }
            }.padding(.horizontal, 96)
            HStack(spacing: 0) {
                if showTasks {
                    Button { showTasks = false } label: {
                        Image(systemName: "chevron.left").font(.system(size: 17, weight: .medium)).frame(width: 44, height: 44)
                    }.buttonStyle(SuzentIconButtonStyle()).accessibilityLabel("Inbox")
                }
                Spacer()
                if !showTasks {
                    Menu {
                        if model.mailboxSupported {
                            Section("Source") {
                                Picker("Source", selection: Binding(
                                    get: { InboxSource(rawValue: model.mailboxCategory) ?? .all },
                                    set: { next in Task { await model.changeMailbox(category: next.rawValue) } }
                                )) {
                                    ForEach(InboxSource.allCases, id: \.self) { Text($0.title).tag($0) }
                                }.pickerStyle(.inline).disabled(model.mailboxBusy)
                            }
                            Button { Task { await model.readMailbox() } } label: { Label("Mark all read", systemImage: "envelope.open") }
                                .disabled(model.mailboxUnreadCount == 0 || model.mailboxBusy)
                            Button { Task { await model.refresh() } } label: { Label("Refresh", systemImage: "arrow.clockwise") }
                            Divider()
                        }
                        Button { showTasks = true } label: { Label("Scheduled tasks", systemImage: "clock") }
                    } label: {
                        Image(systemName: "ellipsis").font(.system(size: 17, weight: .medium)).frame(width: 44, height: 44)
                            .contentShape(Rectangle())
                    }.buttonStyle(SuzentIconButtonStyle()).accessibilityLabel("More")
                }
            }.padding(.horizontal, 6).foregroundStyle(Color.suzentText)
        }.frame(maxWidth: .infinity, minHeight: 60)
    }

    private var filters: some View {
        let source = InboxSource(rawValue: model.mailboxCategory) ?? .all
        return VStack(alignment: .leading, spacing: 0) {
            // Plain text tabs like the Chats tab's list picker; a framed control outweighed the messages.
            SuzentTextTabs(options: MailboxScope.allCases, selection: $model.mailboxScope, title: \.title)
                .padding(.leading, -6)
            if source != .all {
                Button { Task { await model.changeMailbox(category: InboxSource.all.rawValue) } } label: {
                    HStack(spacing: 6) {
                        Text(source.title).suzentFont(PresentationTokens.typeCaption, weight: .semibold)
                        Image(systemName: "xmark").font(.system(size: 10, weight: .bold))
                    }.foregroundStyle(Color.suzentText).padding(.horizontal, 10).frame(minHeight: 30)
                        .overlay(Rectangle().stroke(Color.suzentText, lineWidth: 2))
                        .frame(minHeight: 44).contentShape(Rectangle())
                }.buttonStyle(.plain).disabled(model.mailboxBusy)
                    .accessibilityLabel("Clear source filter").accessibilityValue(Text(source.title))
            }
        }.padding(.horizontal, 16).padding(.top, 4).padding(.bottom, source == .all ? 4 : 0)
    }

    private var messages: some View {
        let threads = mailboxVisibleThreads(mailboxThreads(model.mailbox.items), scope: model.mailboxScope, archived: model.mailboxArchived)
        let sections = mailboxSections(threads)
        return ScrollView {
            LazyVStack(spacing: 0, pinnedViews: [.sectionHeaders]) {
                if let error = model.mailboxError {
                    VStack(alignment: .leading, spacing: 8) {
                        Text(error).foregroundStyle(Color.suzentDanger).suzentFont(13)
                        Button("Refresh") { Task { await model.refreshMailbox() } }.suzentFont(13).foregroundStyle(Color.suzentText)
                    }.frame(maxWidth: .infinity, alignment: .leading).padding(16)
                }
                if threads.isEmpty && model.mailboxError == nil {
                    if model.mailboxLoading { MailboxLoadingRows() } else { emptyState }
                }
                ForEach(sections) { section in
                    Section {
                        ForEach(section.threads) { thread in
                            row(thread).task(id: "\(model.mailboxOffset)-\(model.mailboxBusy || model.mailboxLoading)") {
                                if thread.id == threads.last?.id { Task { await model.loadMoreMailbox() } }
                            }
                        }
                    } header: {
                        Text(section.day.title).suzentFont(11, weight: .semibold, design: .monospaced).foregroundStyle(Color.suzentMuted)
                            .textCase(.uppercase).frame(maxWidth: .infinity, alignment: .leading)
                            .padding(.horizontal, 20).padding(.top, 14).padding(.bottom, 6).background(Color.suzentBackground)
                            .accessibilityAddTraits(.isHeader)
                    }
                }
                if model.mailboxLoading && !threads.isEmpty { ProgressView().padding(16) }
                if model.device?.permissions.allChats != true {
                    Text("Only events linked to shared conversations are shown.").suzentFont(11).foregroundStyle(Color.suzentMuted)
                        .multilineTextAlignment(.center).padding(.horizontal, 32).padding(.vertical, 16)
                }
            }.padding(.bottom, 72)
        }.refreshable { await model.refresh() }
    }

    @ViewBuilder private var emptyState: some View {
        let (icon, message): (String, LocalizedStringKey) = switch model.mailboxScope {
        case .unread: ("checkmark.circle", "You're all caught up.")
        case .needsYou: ("hand.thumbsup", "Nothing needs you right now.")
        case .all: ("tray", "No inbox messages")
        }
        VStack(spacing: 4) {
            SuzentEmptyState(systemImage: icon, message: message)
            if model.mailbox.hasMore {
                Button("Load older messages") { Task { await model.loadMoreMailbox() } }
                    .buttonStyle(SuzentButtonStyle(compact: true))
            } else if model.mailboxScope != .all {
                Button("Show all") { model.mailboxScope = .all }.buttonStyle(SuzentButtonStyle(compact: true, quiet: true))
            }
        }.padding(.top, 40)
    }

    private func row(_ thread: MailboxThread) -> some View {
        let readAction = readToggle(thread)
        return Button { openThread(thread.id) } label: {
            MailboxThreadRow(thread: thread, target: thread.latest.chatId.flatMap { model.mailboxChats[$0] })
        }.buttonStyle(.plain)
            .contentShape(.contextMenuPreview, Rectangle())
            .contextMenu {
                Button { openThread(thread.id) } label: { Label("Open", systemImage: "arrow.up.right") }
                if let readAction { Button(action: readAction.action) { Label(readAction.title, systemImage: readAction.systemImage) } }
                Button { archive(thread) } label: { Label("Archive", systemImage: "archivebox") }
            }
            .directionalSwipe(enabled: !model.mailboxBusy, leading: readAction,
                trailing: SuzentSwipeAction(title: "Archive", systemImage: "archivebox", tint: Color.suzentText,
                                            ink: Color.suzentBackground) { archive(thread) })
            .accessibilityActions {
                if let readAction { Button(readAction.title, action: readAction.action) }
                Button("Archive") { archive(thread) }
            }
    }

    private func readToggle(_ thread: MailboxThread) -> SuzentSwipeAction? {
        if thread.isUnread {
            return SuzentSwipeAction(title: "Mark read", systemImage: "envelope.open", tint: Color(presentation: PresentationTokens.blue)) {
                Task { await model.readMailbox(thread.unreadIds) }
            }
        }
        guard model.mailboxUnreadSupported, thread.latest.status == "notified" else { return nil }
        return SuzentSwipeAction(title: "Mark unread", systemImage: "envelope.badge", tint: Color.suzentYellow, ink: .black) {
            Task { await model.unreadMailbox([thread.latest.id]) }
        }
    }

    private func archive(_ thread: MailboxThread) {
        Task { await model.archiveMailbox(thread) }
    }
}

/// Placeholder rows while the first page loads, shaped like the real ones.
private struct MailboxLoadingRows: View {
    var body: some View {
        VStack(spacing: 0) {
            ForEach(0..<4, id: \.self) { _ in
                HStack(alignment: .top, spacing: 12) {
                    RoundedRectangle(cornerRadius: PresentationTokens.radiusControl).frame(width: 36, height: 36)
                    VStack(alignment: .leading, spacing: 8) {
                        Rectangle().frame(width: 120, height: 10)
                        Rectangle().frame(maxWidth: .infinity).frame(height: 12)
                        Rectangle().frame(width: 200, height: 10)
                    }
                }.foregroundStyle(Color.suzentLine).padding(.leading, 34).padding(.trailing, 20).padding(.vertical, 16)
            }
        }.accessibilityElement(children: .ignore).accessibilityLabel("Loading inbox")
    }
}

private struct MailboxUndoToast: View {
    let undo: () -> Void

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "archivebox").font(.system(size: 14, weight: .medium)).accessibilityHidden(true)
            Text("Archived").suzentFont(PresentationTokens.typeCaption).frame(maxWidth: .infinity, alignment: .leading)
            Button("Undo", action: undo).suzentFont(PresentationTokens.typeCaption, weight: .bold)
                .frame(minWidth: 44, minHeight: PresentationTokens.controlHeight).contentShape(Rectangle()).buttonStyle(.plain)
        }.padding(.leading, 14).padding(.trailing, 8).padding(.vertical, 2)
            .foregroundStyle(Color.suzentText)
            .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: PresentationTokens.radiusCard, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: PresentationTokens.radiusCard, style: .continuous)
                .strokeBorder(Color.suzentOutline, lineWidth: PresentationTokens.borderWidth))
            .padding(.horizontal, 12).padding(.bottom, 8)
            .accessibilityElement(children: .contain)
    }
}
