import SwiftUI
import SuzentCore

/// Compact unread count shared by navigation and inbox filters.
struct SuzentCountBadge: View {
    let count: Int

    var body: some View {
        Text(count > 99 ? "99+" : String(count)).font(.system(size: 10, weight: .bold))
            .foregroundStyle(Color.black).padding(.horizontal, 5).frame(minWidth: 18, minHeight: 18)
            .background(Color.suzentYellow, in: Capsule()).fixedSize()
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

/// Where an inbox event went, styled by what happened to it.
struct MailboxStatusPill: View {
    let status: String
    let target: Chat?

    var body: some View {
        HStack(spacing: 4) {
            if let icon { Image(systemName: icon).font(.system(size: 9, weight: .semibold)) }
            label.lineLimit(1)
        }
        .suzentFont(10, design: .monospaced)
        .foregroundStyle(tint)
        .padding(.horizontal, 6).frame(minHeight: 20)
        .background(status == "routed" || status == "unrouted" ? Color.clear : tint.opacity(0.08))
        .overlay {
            if status == "unrouted" { Rectangle().strokeBorder(tint.opacity(0.6), style: StrokeStyle(lineWidth: 1, dash: [3, 2])) }
            else { Rectangle().strokeBorder(status == "routed" ? Color.suzentRowDivider : tint.opacity(0.6), lineWidth: 1) }
        }
        .fixedSize(horizontal: false, vertical: true)
    }

    private var label: Text {
        switch status {
        case "error": Text("Error")
        case "queued": Text("Queued")
        case "notified": Text("Notified")
        case "unrouted": Text("Unrouted")
        default: target.flatMap { $0.title.isEmpty ? nil : Text($0.title) } ?? Text("Delivered")
        }
    }

    private var icon: String? {
        switch status {
        case "error": "exclamationmark.triangle"
        case "queued": "tray.full"
        case "notified": "bell"
        case "routed": "arrow.turn.down.right"
        default: nil
        }
    }

    private var tint: Color {
        switch status {
        case "error": .suzentDanger
        case "queued": .suzentWarning
        case "notified": .suzentInfo
        case "routed": .suzentText
        default: .suzentMuted
        }
    }
}

struct MailboxThreadRow: View {
    let thread: MailboxThread
    let target: Chat?

    /// Like the desktop row: the title first, then where it came from, how many and how long ago.
    var body: some View {
        let latest = thread.latest
        let unread = !thread.unreadIds.isEmpty
        HStack(alignment: .top, spacing: 12) {
            MailboxSourceMark(item: latest, size: 36)
            VStack(alignment: .leading, spacing: 4) {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    if unread {
                        Rectangle().fill(Color.suzentYellow).frame(width: 9, height: 9)
                            .overlay(Rectangle().strokeBorder(Color.suzentOutline, lineWidth: 1)).accessibilityLabel("Unread")
                    }
                    Text(latest.display.title).suzentFont(15, weight: unread ? .semibold : .medium).lineSpacing(3)
                        .foregroundStyle(Color.suzentText).lineLimit(2).multilineTextAlignment(.leading)
                }
                Text(meta(latest)).suzentFont(11, design: .monospaced).foregroundStyle(Color.suzentMuted).lineLimit(1)
                MailboxStatusPill(status: latest.status, target: target).padding(.top, 2)
            }.frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.horizontal, 20).padding(.vertical, 14).contentShape(Rectangle())
        .overlay(alignment: .bottom) { Rectangle().fill(Color.suzentRowDivider).frame(height: 1).padding(.leading, 68).padding(.trailing, 20) }
    }

    private func meta(_ latest: MailboxItem) -> String {
        [latest.display.context ?? latest.display.source,
         thread.items.count > 1 ? "×\(thread.items.count)" : nil,
         suzentParseDate(latest.createdAt).map(mailboxRelativeStamp)].compactMap { $0 }.joined(separator: " · ")
    }
}

/// How long ago, in the phone's language; a date once it is older than a week. A desktop clock a little
/// ahead of the phone's still reads as just now, never as in the future.
func mailboxRelativeStamp(_ date: Date) -> String {
    let now = Date()
    if now.timeIntervalSince(date) > 7 * 86_400 { return date.suzentStamp }
    let formatter = RelativeDateTimeFormatter()
    formatter.unitsStyle = .abbreviated
    return formatter.localizedString(for: min(date, now), relativeTo: now)
}

/// One inbox thread on its own page: what it is, where it went, its history and the latest raw event.
struct MailboxThreadDetail: View {
    @Bindable var model: MobileModel
    let key: String
    let openChat: (Chat) -> Void

    var body: some View {
        Group {
            if let thread = mailboxThreads(model.mailbox.items).first(where: { $0.id == key }) { content(thread) }
            else { ContentUnavailableView("Event unavailable", systemImage: "tray") }
        }
        .background(Color.suzentBackground)
        .navigationBarTitleDisplayMode(.inline)
        .task(id: key) {
            let unread = mailboxThreads(model.mailbox.items).first { $0.id == key }?.unreadIds ?? []
            if !unread.isEmpty { await model.readMailbox(unread) }
        }
    }

    private func content(_ thread: MailboxThread) -> some View {
        let latest = thread.latest
        let target = latest.chatId.flatMap { model.mailboxChats[$0] }
        return ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                HStack(spacing: 12) {
                    MailboxSourceMark(item: latest, size: 36)
                    VStack(alignment: .leading, spacing: 3) {
                        Text(latest.display.source).suzentFont(12, weight: .semibold)
                        if let context = latest.display.context {
                            Text(context).suzentFont(11, design: .monospaced).foregroundStyle(Color.suzentMuted).lineLimit(1)
                        }
                    }
                }
                Text(latest.display.title).suzentFont(18, weight: .semibold).lineSpacing(3).foregroundStyle(Color.suzentText)
                    .frame(maxWidth: .infinity, alignment: .leading).padding(.top, 16).textSelection(.enabled)
                HStack(spacing: 8) {
                    MailboxStatusPill(status: latest.status, target: target)
                    if let date = suzentParseDate(latest.createdAt) {
                        Text(date.suzentStamp).suzentFont(11, design: .monospaced).foregroundStyle(Color.suzentMuted)
                    }
                }.padding(.top, 10)
                if latest.chatId != nil {
                    section(Text("Related conversation"))
                    conversation(target)
                }
                if thread.items.count > 1 {
                    section(Text("Activity · \(thread.items.count)"))
                    VStack(spacing: 0) {
                        ForEach(Array(thread.items.enumerated()), id: \.element.id) { index, item in timelineRow(item, first: index == 0) }
                    }
                }
                let card = latest.card.flatMap { $0.isEmpty ? nil : $0 }
                if let card { MailboxCardView(card: card, eventType: latest.eventType).padding(.top, 20) }
                if !latest.payload.isEmpty {
                    MailboxRawPayload(payload: latest.payload, collapsed: card != nil).padding(.top, 20)
                }
            }.padding(16).padding(.bottom, 24)
        }
    }

    /// The related conversation, drawn like a row in the conversation list.
    private func conversation(_ target: Chat?) -> some View {
        Button { if let target { openChat(target) } } label: {
            HStack(spacing: 6) {
                VStack(alignment: .leading, spacing: 0) {
                    Text(target.flatMap { $0.title.isEmpty ? nil : $0.title } ?? String(localized: "Conversation unavailable"))
                        .suzentFont(PresentationTokens.typeCaption, weight: .medium).lineLimit(1).truncationMode(.tail)
                        .opacity(target == nil ? 0.6 : 1)
                    if let project = target?.projectName, !project.isEmpty {
                        Text(project).suzentFont(PresentationTokens.typeSidebarSection, weight: .medium)
                            .foregroundStyle(Color.suzentMuted).lineLimit(1).frame(minHeight: 16)
                    }
                }
                Spacer(minLength: 0)
                if target?.isRunning == true { RunningMark() }
            }.padding(.vertical, PresentationTokens.spaceRow)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading).contentShape(Rectangle())
        }.buttonStyle(ChatRowButtonStyle(selected: false, divider: true)).disabled(target == nil)
    }

    private func section(_ title: Text) -> some View {
        title.suzentFont(11, design: .monospaced).foregroundStyle(Color.suzentMuted).padding(.top, 24).padding(.bottom, 8)
    }

    private func timelineRow(_ item: MailboxItem, first: Bool) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Rectangle().fill(first ? Color.suzentText : Color.suzentMuted.opacity(0.5)).frame(width: 6, height: 6)
            mailboxActivityText(item).suzentFont(13, weight: item.unread ? .semibold : .regular).foregroundStyle(Color.suzentText)
                .frame(maxWidth: .infinity, alignment: .leading)
            if let date = suzentParseDate(item.createdAt) {
                Text(date.suzentStamp).suzentFont(11, design: .monospaced).foregroundStyle(Color.suzentMuted)
            }
        }.padding(.vertical, 8)
            .overlay(alignment: .bottom) { Rectangle().fill(Color.suzentRowDivider.opacity(0.6)).frame(height: 1) }
    }
}

/// The desktop's summary of an event: status badges, labelled facts, commits, the text and a link out.
struct MailboxCardView: View {
    let card: MailboxCard
    let eventType: String
    @State private var expanded = false
    @Environment(\.openURL) private var openURL

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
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
            if let body = card.body {
                let long = body.count > 560 || body.split(separator: "\n", omittingEmptySubsequences: false).count > 8
                VStack(alignment: .leading, spacing: 4) {
                    SuzentMarkdown(text: expanded || !long ? body : String(body.prefix(560)))
                        .frame(maxHeight: expanded || !long ? nil : 180, alignment: .top).clipped()
                    if long {
                        Button(expanded ? String(localized: "Show less") : String(localized: "Show full text")) { expanded.toggle() }
                            .font(.caption.bold()).foregroundStyle(Color.suzentLink).buttonStyle(.plain).frame(minHeight: 32)
                    }
                }
                .padding(.leading, 14).padding(.trailing, 12).padding(.vertical, 10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.suzentText.opacity(0.04))
                .overlay(alignment: .leading) { Rectangle().fill(Color.suzentYellow).frame(width: 3) }
            }
            if let raw = card.link, let url = URL(string: raw) {
                Button { openURL(url) } label: {
                    HStack(spacing: 6) {
                        if card.github { Image("GitHub").resizable().renderingMode(.template).frame(width: 14, height: 14) }
                        else { Image(systemName: "arrow.up.right.square").font(.system(size: 13)) }
                        Text(card.github ? "Open on GitHub" : "Open source").suzentFont(13, weight: .semibold)
                    }.foregroundStyle(Color.suzentLink)
                }.buttonStyle(.plain).frame(minHeight: 32)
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

/// The payload as sent, behind a toggle when the summary above already reads it out; it can be copied.
private struct MailboxRawPayload: View {
    let payload: String
    let collapsed: Bool
    @State private var open: Bool?

    var body: some View {
        let shown = open ?? !collapsed
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Button(shown ? String(localized: "Hide raw payload") : String(localized: "Raw payload")) { open = !shown }
                Spacer()
                if shown { Button(String(localized: "Copy")) { UIPasteboard.general.string = payload } }
            }.suzentFont(12, design: .monospaced).foregroundStyle(Color.suzentMuted).buttonStyle(.plain).frame(minHeight: 32)
            if shown {
                ScrollView {
                    Text(payload).font(.system(size: 12, design: .monospaced)).lineSpacing(3)
                        .foregroundStyle(Color(presentation: PresentationTokens.text_dark)).textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading).padding(12)
                }.frame(maxHeight: 320).fixedSize(horizontal: false, vertical: true)
                    .background(Color(presentation: PresentationTokens.background_dark))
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
