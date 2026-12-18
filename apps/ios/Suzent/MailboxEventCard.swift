import SwiftUI
import SuzentCore

/// Compact unread count shared by navigation and inbox filters.
/// The one notification count style, shared with desktop: a small ink tile with a light numeral, inverted in dark mode.
/// `ring` cuts the tile out of whatever it overlaps, such as an icon or the Regent mark, in that surface's colour.
struct SuzentCountBadge: View {
    let count: Int
    var minSize: CGFloat = 18
    var ring: Color? = nil

    var body: some View {
        Text(verbatim: count > 99 ? "99+" : String(count))
            .font(.system(size: 10, weight: .heavy).monospacedDigit()).foregroundStyle(Color.suzentCountBadgeInk)
            .padding(.horizontal, 4).frame(minWidth: minSize, minHeight: minSize)
            .background(Color.suzentCountBadge, in: RoundedRectangle(cornerRadius: 4, style: .continuous))
            .padding(ring == nil ? 0 : 1.5)
            .background(ring ?? .clear, in: RoundedRectangle(cornerRadius: 5.5, style: .continuous))
            .fixedSize()
    }
}

/// What sent an inbox thread: a kind icon, or the source's initials.
struct MailboxSourceMark: View {
    let item: MailboxItem
    var size: CGFloat = 32

    var body: some View {
        let muted = item.status == "unrouted"
        Group {
            if item.source.lowercased() == "github" {
                Image("GitHub").resizable().renderingMode(.template).frame(width: size * 0.5, height: size * 0.5)
            } else if let icon { Image(systemName: icon).font(.system(size: size * 0.45, weight: .medium)) }
            else {
                Text(String(item.source.filter { $0.isLetter || $0.isNumber }.prefix(2)).uppercased().ifEmpty("?"))
                    .font(.system(size: 11, weight: .semibold, design: .monospaced))
            }
        }
        .foregroundStyle(muted ? Color.suzentMuted : Color.suzentText)
        .frame(width: size, height: size)
        .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: PresentationTokens.radiusControl, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: PresentationTokens.radiusControl, style: .continuous)
            .strokeBorder(Color.suzentLine, lineWidth: 1))
        .accessibilityHidden(true)
    }

    private var icon: String? {
        switch item.sourceKind {
        case "schedule": "clock"
        case "agent_inbox": "bubble.left.and.bubble.right"
        case "peer": "desktopcomputer"
        case "email": "envelope"
        default: item.display.icon == "code" ? "arrow.triangle.branch" : nil
        }
    }
}

/// Where an inbox event went, as a small coloured mark rather than a boxed pill.
struct MailboxStatusMark: View {
    let status: String
    let target: Chat?

    var body: some View {
        HStack(spacing: 4) {
            Image(systemName: icon).font(.system(size: 9, weight: .bold)).accessibilityHidden(true)
            label.lineLimit(1).truncationMode(.tail)
        }
        .suzentFont(11, weight: .medium)
        .foregroundStyle(tint)
    }

    private var label: Text {
        switch status {
        case "error": Text("Delivery failed")
        case "queued": Text("Queued")
        case "notified": Text("For you")
        case "unrouted": Text("Not routed")
        default: target.flatMap { $0.title.isEmpty ? nil : Text($0.title) } ?? Text("Delivered")
        }
    }

    private var icon: String {
        switch status {
        case "error": "exclamationmark.triangle.fill"
        case "queued": "tray.full"
        case "notified": "bell"
        case "unrouted": "questionmark.circle"
        default: "arrow.turn.down.right"
        }
    }

    private var tint: Color {
        switch status {
        case "error": .suzentDanger
        case "queued": .suzentWarning
        case "unrouted": .suzentWarning
        default: .suzentMuted
        }
    }
}

struct MailboxThreadRow: View {
    let thread: MailboxThread
    let target: Chat?

    /// Who sent it and when, the title, a two-line preview, then where it went.
    var body: some View {
        let latest = thread.latest
        let unread = thread.isUnread
        HStack(alignment: .top, spacing: 10) {
            Circle().fill(unread ? Color.suzentYellow : Color.clear)
                .overlay(Circle().strokeBorder(unread ? Color.suzentOutline : Color.clear, lineWidth: 1))
                .frame(width: 10, height: 10).padding(.top, 13).accessibilityHidden(true)
            MailboxSourceMark(item: latest, size: 36)
            VStack(alignment: .leading, spacing: 3) {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text(source(latest)).suzentFont(12, weight: .semibold).foregroundStyle(unread ? Color.suzentText : Color.suzentMuted)
                        .lineLimit(1)
                    if thread.items.count > 1 {
                        Text("\(thread.items.count)").suzentFont(11, design: .monospaced).foregroundStyle(Color.suzentMuted)
                    }
                    Spacer(minLength: 4)
                    if let date = mailboxDate(latest.createdAt) {
                        Text(mailboxRelativeStamp(date)).suzentFont(11, design: .monospaced).foregroundStyle(Color.suzentMuted).lineLimit(1)
                    }
                }
                Text(latest.display.title).suzentFont(15, weight: unread ? .bold : .regular).lineSpacing(2)
                    .foregroundStyle(Color.suzentText).lineLimit(2).multilineTextAlignment(.leading)
                if let snippet = mailboxSnippet(latest) {
                    Text(snippet).suzentFont(13).lineSpacing(2).foregroundStyle(Color.suzentMuted).lineLimit(2)
                        .multilineTextAlignment(.leading)
                }
                MailboxStatusMark(status: latest.status, target: target).padding(.top, 3)
            }.frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.leading, 10).padding(.trailing, 20).padding(.vertical, 12)
        .background(Color.suzentBackground)
        .contentShape(Rectangle())
        .overlay(alignment: .bottom) { Rectangle().fill(Color.suzentLine).frame(height: 1).padding(.leading, 68) }
        .accessibilityElement(children: .combine)
        .accessibilityLabel(unread ? Text("Unread") + Text(", ") + Text(latest.display.title) : Text(latest.display.title))
    }

    private func source(_ latest: MailboxItem) -> String {
        latest.display.context.map { "\(latest.display.source) · \($0)" } ?? latest.display.source
    }
}

/// How long ago, in the phone's language; a date once it is older than a week. A desktop clock a little
/// ahead of the phone's still reads as just now, never as in the future.
func mailboxRelativeStamp(_ date: Date) -> String {
    let now = Date()
    if now.timeIntervalSince(date) > 7 * 86_400 { return date.suzentStamp }
    if now.timeIntervalSince(date) < 60 { return String(localized: "now") }
    let formatter = RelativeDateTimeFormatter()
    formatter.unitsStyle = .abbreviated
    return formatter.localizedString(for: min(date, now), relativeTo: now)
}

/// One inbox thread on its own page: where it came from, what it says, and what to do next.
struct MailboxThreadDetail: View {
    @Bindable var model: MobileModel
    let key: String
    let openChat: (Chat) -> Void
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL

    var body: some View {
        let thread = mailboxThreads(model.mailbox.items).first(where: { $0.id == key })
        Group {
            if let thread { content(thread) }
            else { ContentUnavailableView("Event unavailable", systemImage: "tray") }
        }
        .background(Color.suzentBackground)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if let thread {
                ToolbarItem(placement: .topBarTrailing) {
                    Menu {
                        if thread.isUnread {
                            Button { Task { await model.readMailbox(thread.unreadIds) } } label: { Label("Mark read", systemImage: "envelope.open") }
                        } else if model.mailboxUnreadSupported && thread.latest.status == "notified" {
                            Button { Task { await model.unreadMailbox([thread.latest.id]); dismiss() } } label: {
                                Label("Mark unread", systemImage: "envelope.badge")
                            }
                        }
                        Button { Task { await model.archiveMailbox(thread) }; dismiss() } label: { Label("Archive", systemImage: "archivebox") }
                    } label: { Image(systemName: "ellipsis") }.accessibilityLabel("More")
                }
            }
        }
        .task(id: key) {
            let unread = mailboxThreads(model.mailbox.items).first { $0.id == key }?.unreadIds ?? []
            if !unread.isEmpty { await model.readMailbox(unread) }
        }
    }

    private func content(_ thread: MailboxThread) -> some View {
        let latest = thread.latest
        let target = latest.chatId.flatMap { model.mailboxChats[$0] }
        let card = latest.card.flatMap { $0.isEmpty ? nil : $0 }
        return ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                HStack(spacing: 12) {
                    MailboxSourceMark(item: latest, size: 36)
                    VStack(alignment: .leading, spacing: 3) {
                        Text(latest.display.source).suzentFont(13, weight: .semibold)
                        Text(context(latest, target: target)).suzentFont(12).foregroundStyle(Color.suzentMuted).lineLimit(2)
                    }
                }
                Text(latest.display.title).suzentFont(22, weight: .bold).lineSpacing(4).foregroundStyle(Color.suzentText)
                    .frame(maxWidth: .infinity, alignment: .leading).padding(.top, 18).textSelection(.enabled)
                HStack(spacing: 10) {
                    MailboxStatusMark(status: latest.status, target: target)
                    if let date = mailboxDate(latest.createdAt) {
                        Text(date.suzentStamp).suzentFont(12, design: .monospaced).foregroundStyle(Color.suzentMuted)
                    }
                }.padding(.top, 10)
                if card?.body == nil, let snippet = mailboxSnippet(latest) {
                    Text(snippet).suzentFont(16).lineSpacing(5).foregroundStyle(Color.suzentText).textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading).padding(.top, 20)
                }
                if let card { MailboxCardView(card: card, eventType: latest.eventType).padding(.top, 20) }
                if thread.items.count > 1 {
                    section(Text("Activity · \(thread.items.count)"))
                    VStack(spacing: 0) {
                        ForEach(Array(thread.items.enumerated()), id: \.element.id) { index, item in timelineRow(item, first: index == 0) }
                    }
                }
                if latest.hasRawPayload {
                    MailboxRawPayload(item: latest, collapsed: true) {
                        await model.loadMailboxPayload(latest)
                    }.padding(.top, 24)
                }
            }.padding(.horizontal, 20).padding(.top, 12).padding(.bottom, 24)
        }
        .safeAreaInset(edge: .bottom, spacing: 0) { actions(latest, target: target, link: card?.link, github: card?.github == true) }
    }

    /// The source's context and the conversation it went to, in one line under the sender.
    private func context(_ latest: MailboxItem, target: Chat?) -> String {
        let chat = target.flatMap { $0.title.isEmpty ? nil : String(localized: "In \($0.title)") }
        return [latest.display.context, chat].compactMap { $0 }.joined(separator: " · ").ifEmpty(latest.eventType)
    }

    /// The next step: open or reply in the conversation, else open the source; nothing when neither exists.
    @ViewBuilder private func actions(_ latest: MailboxItem, target: Chat?, link: String?, github: Bool) -> some View {
        let url = link.flatMap(URL.init(string:))
        if target != nil || url != nil {
            VStack(spacing: 10) {
                if let target {
                    Button { openChat(target) } label: {
                        Label(latest.sourceKind == "agent_inbox" ? "Reply in conversation" : "Open conversation",
                              systemImage: latest.sourceKind == "agent_inbox" ? "arrowshape.turn.up.left" : "bubble.left")
                    }.buttonStyle(SuzentButtonStyle(prominent: true))
                }
                if let url {
                    Button { openURL(url) } label: {
                        Label(github ? "Open on GitHub" : "Open source", systemImage: "arrow.up.right.square")
                    }.buttonStyle(SuzentButtonStyle(prominent: target == nil, quiet: target != nil))
                }
            }.padding(.horizontal, 16).padding(.top, 12).padding(.bottom, 8)
                .background(Color.suzentBackground)
                .overlay(alignment: .top) { Rectangle().fill(Color.suzentLine).frame(height: 1) }
        }
    }

    private func section(_ title: Text) -> some View {
        title.suzentFont(11, design: .monospaced).foregroundStyle(Color.suzentMuted).padding(.top, 28).padding(.bottom, 8)
    }

    private func timelineRow(_ item: MailboxItem, first: Bool) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Rectangle().fill(first ? Color.suzentText : Color.suzentMuted.opacity(0.5)).frame(width: 6, height: 6)
            mailboxActivityText(item).suzentFont(14, weight: item.unread ? .semibold : .regular).foregroundStyle(Color.suzentText)
                .frame(maxWidth: .infinity, alignment: .leading)
            if let date = mailboxDate(item.createdAt) {
                Text(date.suzentStamp).suzentFont(11, design: .monospaced).foregroundStyle(Color.suzentMuted)
            }
        }.padding(.vertical, 10)
            .overlay(alignment: .bottom) { Rectangle().fill(Color.suzentLine).frame(height: 1) }
    }
}

/// The desktop's summary of an event: the text first, then status badges, labelled facts and commits.
struct MailboxCardView: View {
    let card: MailboxCard
    let eventType: String
    @State private var expanded = false

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            if let body = card.body {
                let long = body.count > 900 || body.split(separator: "\n", omittingEmptySubsequences: false).count > 14
                VStack(alignment: .leading, spacing: 4) {
                    SuzentMarkdown(text: expanded || !long ? body : String(body.prefix(900)))
                        .frame(maxHeight: expanded || !long ? nil : 320, alignment: .top).clipped()
                    if long {
                        Button(expanded ? String(localized: "Show less") : String(localized: "Show full text")) { expanded.toggle() }
                            .suzentFont(13, weight: .semibold).foregroundStyle(Color.suzentLink).buttonStyle(.plain).frame(minHeight: 44)
                    }
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
            if !card.badges.isEmpty || !eventType.isEmpty {
                WrapLayout(spacing: 6) {
                    if !eventType.isEmpty {
                        Text(eventType).suzentFont(11, design: .monospaced).foregroundStyle(Color.suzentMuted)
                            .padding(.horizontal, 6).padding(.vertical, 2).overlay(Rectangle().strokeBorder(Color.suzentLine, lineWidth: 1))
                    }
                    ForEach(card.badges, id: \.self) { MailboxBadgeChip(badge: $0) }
                }
            }
            if !card.facts.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(card.facts, id: \.self) { fact in
                        HStack(alignment: .firstTextBaseline, spacing: 12) {
                            Text(fact.raw ? fact.label : mailboxFieldLabel(fact.label)).suzentFont(12).foregroundStyle(Color.suzentMuted)
                                .lineLimit(1).frame(width: 72, alignment: .leading)
                            Text(fact.value).suzentFont(12, design: fact.mono ? .monospaced : .default).foregroundStyle(Color.suzentText)
                                .textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                        }
                    }
                }
            }
            if !card.commits.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(card.commits, id: \.self) { commit in
                        HStack(alignment: .firstTextBaseline, spacing: 8) {
                            Text(commit.sha).suzentFont(12, design: .monospaced).foregroundStyle(Color.suzentLink)
                            Text(commit.message).suzentFont(12).lineLimit(2).frame(maxWidth: .infinity, alignment: .leading)
                            if let author = commit.author { Text("@\(author)").suzentFont(11, design: .monospaced).foregroundStyle(Color.suzentMuted) }
                        }
                    }
                    if card.moreCommits > 0 {
                        Text("+\(card.moreCommits) more commits").suzentFont(12).foregroundStyle(Color.suzentMuted)
                    }
                }
            }
        }
    }
}

/// A status word coloured by what it means: red for failures, green for success, amber while waiting.
private struct MailboxBadgeChip: View {
    let badge: MailboxBadge

    var body: some View {
        let (fill, ink): (Color, Color) = switch badge.tone {
        case "success": (Color(presentation: PresentationTokens.green).opacity(0.22), .suzentText)
        case "danger": (Color.suzentDanger.opacity(0.14), .suzentDanger)
        case "warning": (Color.suzentWarning.opacity(0.16), .suzentText)
        case "info": (Color.suzentInfo.opacity(0.14), .suzentInfo)
        default: (Color.suzentText.opacity(0.06), .suzentText)
        }
        Text(badge.label).suzentFont(11, weight: .medium, design: badge.mono ? .monospaced : .default).foregroundStyle(ink)
            .lineLimit(1).padding(.horizontal, 6).padding(.vertical, 2).background(fill)
    }
}

/// The payload as sent, behind a toggle when the summary above already reads it out; loads on demand when shortened.
private struct MailboxRawPayload: View {
    let item: MailboxItem
    let collapsed: Bool
    let loadFull: () async -> String?
    @State private var open: Bool?
    @State private var fullPayload: String?
    @State private var loading = false

    private var displayedPayload: String { fullPayload ?? item.payload }

    var body: some View {
        let shown = open ?? !collapsed
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Button(shown ? String(localized: "Hide raw payload") : String(localized: "Raw payload")) { open = !shown }
                Spacer()
                if shown && !loading {
                    Button(String(localized: "Copy")) { UIPasteboard.general.string = displayedPayload }
                }
            }.suzentFont(12, design: .monospaced).foregroundStyle(Color.suzentMuted).buttonStyle(.plain).frame(minHeight: 32)
            if shown {
                if loading {
                    ProgressView().frame(maxWidth: .infinity, minHeight: 56)
                        .background(Color(presentation: PresentationTokens.background_dark))
                } else {
                    ScrollView {
                        Text(displayedPayload).font(.system(size: 12, design: .monospaced)).lineSpacing(3)
                            .foregroundStyle(Color(presentation: PresentationTokens.text_dark)).textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading).padding(12)
                    }.frame(maxHeight: 320).fixedSize(horizontal: false, vertical: true)
                        .background(Color(presentation: PresentationTokens.background_dark))
                }
            }
        }
        .task(id: "\(item.id):\(shown)") {
            guard shown, item.needsPayloadFetch, fullPayload == nil else { return }
            loading = true
            defer { loading = false }
            if let loaded = await loadFull() {
                fullPayload = loaded
            }
        }
    }
}

private func mailboxFieldLabel(_ key: String) -> String {
    switch key {
    case "actor": String(localized: "Actor")
    case "branch": String(localized: "Branch")
    case "commit": String(localized: "Commit")
    case "workflow": String(localized: "Check")
    case "repo": String(localized: "Repository")
    case "assignees": String(localized: "Assignees")
    case "events": String(localized: "Events")
    case "from": String(localized: "From")
    case "account": String(localized: "Mailbox")
    case "date": String(localized: "Date")
    default: key
    }
}

/// A thread step: its activity, and the label or detail it touched; plain events fall back to their title.
func mailboxActivityText(_ item: MailboxItem) -> Text {
    let presentation = item.display
    let action: Text? = switch presentation.activity {
    case "created": Text("Opened")
    case "closed": Text("Closed")
    case "reopened": Text("Reopened")
    case "updated": Text("Updated")
    case "edited": Text("Edited")
    case "label_added": Text("Label added")
    case "label_removed": Text("Label removed")
    case "assigned": Text("Assigned")
    case "unassigned": Text("Unassigned")
    case "review_ready": Text("Ready for review")
    case "draft": Text("Draft")
    default: nil
    }
    guard let action else { return Text(presentation.title) }
    guard let detail = presentation.detail else { return action }
    return action + Text(" · \(detail)")
}

private extension String {
    func ifEmpty(_ fallback: String) -> String { isEmpty ? fallback : self }
}
