import SwiftUI
import SuzentCore
import MarkdownUI
import SafariServices
import ImageIO

extension Color {
    static let suzentBackground = Color(uiColor: .suzentAdaptive(light: PresentationTokens.canvas_light, dark: PresentationTokens.canvas_dark))
    static let suzentSurface = Color(uiColor: .suzentAdaptive(light: PresentationTokens.card_light, dark: PresentationTokens.card_dark))
    static let suzentLine = Color(uiColor: .suzentAdaptive(light: PresentationTokens.line_light, dark: PresentationTokens.line_dark))
    static let suzentText = Color(uiColor: .suzentAdaptive(light: PresentationTokens.black, dark: PresentationTokens.text_dark))
    static let suzentMuted = Color(uiColor: .suzentAdaptive(light: PresentationTokens.muted_light, dark: PresentationTokens.muted_dark))
    static let suzentOutline = Color(uiColor: .suzentAdaptive(light: PresentationTokens.black, dark: PresentationTokens.outline_dark))
    static let suzentShadow = Color(uiColor: .suzentAdaptive(light: PresentationTokens.black, dark: PresentationTokens.shadow_dark))
    static let userMessageText = Color(uiColor: .suzentAdaptive(light: 0x000000, dark: 0xE4E4E7))
    static let suzentSelection = Color(uiColor: .suzentAdaptive(light: PresentationTokens.selection_light, dark: PresentationTokens.selection_dark))
    static let suzentHairline = Color(uiColor: .suzentAdaptive(light: PresentationTokens.hairline_light, dark: PresentationTokens.hairline_dark))
    static let suzentUserBubble = Color(uiColor: .suzentAdaptive(light: 0xEBEBEB, dark: PresentationTokens.card_dark))
    static let suzentRowDivider = Color(uiColor: .suzentAdaptive(light: PresentationTokens.line_light, dark: PresentationTokens.line_dark))
    static let suzentLink = Color(uiColor: .suzentAdaptive(light: PresentationTokens.blue, dark: PresentationTokens.link_dark))
    static let suzentCodeBackground = Color(uiColor: .suzentAdaptive(light: PresentationTokens.code_bg, dark: PresentationTokens.surface_dark))
    static let suzentCodeText = Color(uiColor: .suzentAdaptive(light: PresentationTokens.code_text, dark: PresentationTokens.text_dark))
    static let suzentCodeHeader = Color(uiColor: .suzentAdaptive(light: PresentationTokens.black, dark: PresentationTokens.code_header_dark))
    static let suzentInlineCodeBackground = Color(uiColor: .suzentAdaptive(light: PresentationTokens.inline_code_bg_light, dark: PresentationTokens.inline_code_bg_dark))
    static let suzentInlineCodeBorder = Color(uiColor: .suzentAdaptive(light: PresentationTokens.inline_code_border_light, dark: PresentationTokens.inline_code_border_dark))
    static let suzentInlineCodeText = Color(uiColor: .suzentAdaptive(light: PresentationTokens.inline_code_text_light, dark: PresentationTokens.inline_code_text_dark))
    static let suzentCodeSurface = Color(uiColor: .suzentAdaptive(light: PresentationTokens.code_surface_light, dark: PresentationTokens.code_surface_dark))
    static let suzentCodeSurfaceText = Color(uiColor: .suzentAdaptive(light: PresentationTokens.code_text, dark: PresentationTokens.code_text_dark))
    static let suzentCodeSurfaceHeader = Color(uiColor: .suzentAdaptive(light: PresentationTokens.code_header_light, dark: PresentationTokens.table_header_dark))
    static let suzentCodeSurfaceHeaderText = Color(uiColor: .suzentAdaptive(light: PresentationTokens.code_header_text_light, dark: PresentationTokens.code_header_text_dark))
    static let suzentTableHeader = Color(uiColor: .suzentAdaptive(light: PresentationTokens.table_header_light, dark: PresentationTokens.table_header_dark))
    static let suzentTableStripe = Color(uiColor: .suzentAdaptive(light: PresentationTokens.table_stripe_light, dark: PresentationTokens.table_stripe_dark))
    static let suzentTableBorder = Color(uiColor: .suzentAdaptive(light: PresentationTokens.table_border_light, dark: PresentationTokens.table_border_dark))
    static let suzentDanger = Color(uiColor: .suzentAdaptive(light: PresentationTokens.danger, dark: PresentationTokens.danger_dark))
    /// The shared accent. Light mode keeps the bright yellow; dark mode uses the deeper one.
    static let suzentYellow = Color(uiColor: .suzentAdaptive(light: PresentationTokens.yellow, dark: PresentationTokens.yellow_dark))
    static let suzentCountBadge = Color(uiColor: .suzentAdaptive(light: PresentationTokens.count_badge_light, dark: PresentationTokens.count_badge_dark))
    static let suzentCountBadgeInk = Color(uiColor: .suzentAdaptive(light: PresentationTokens.count_badge_ink_light, dark: PresentationTokens.count_badge_ink_dark))
    static let suzentInfo = Color(uiColor: .suzentAdaptive(light: PresentationTokens.info, dark: PresentationTokens.info_dark))
    static let suzentWarning = Color(uiColor: .suzentAdaptive(light: PresentationTokens.warning, dark: PresentationTokens.warning_dark))
    static let suzentErrorSurface = Color(uiColor: .suzentAdaptive(light: PresentationTokens.error_surface, dark: PresentationTokens.error_surface_dark))
    /// The desktop artifact covers' colours for a file extension.
    static func suzentFileCover(_ ext: String) -> Color {
        let cover = PresentationTokens.fileCovers[ext] ?? PresentationTokens.fileCovers["default"]!
        return Color(uiColor: .suzentAdaptive(light: cover.light, dark: cover.dark))
    }
    /// Segmented tabs, as the desktop's BrutalSegmentedTabs: grey track, black block (yellow in dark).
    static let suzentTabTrack = Color(uiColor: .suzentAdaptive(light: PresentationTokens.code_bg, dark: PresentationTokens.code_header_dark))
    static let suzentTabBlock = Color(uiColor: .suzentAdaptive(light: PresentationTokens.black, dark: PresentationTokens.yellow_dark))
    static let suzentTabBlockText = Color(uiColor: .suzentAdaptive(light: PresentationTokens.white, dark: PresentationTokens.black))

    init(presentation value: UInt32) {
        self.init(.sRGB, red: Double((value >> 16) & 255) / 255,
                  green: Double((value >> 8) & 255) / 255, blue: Double(value & 255) / 255, opacity: 1)
    }
}

extension UIColor {
    static func suzentAdaptive(light: UInt32, dark: UInt32) -> UIColor {
        UIColor { traits in
            let value = traits.userInterfaceStyle == .dark ? dark : light
            return UIColor(red: CGFloat((value >> 16) & 255) / 255,
                           green: CGFloat((value >> 8) & 255) / 255,
                           blue: CGFloat(value & 255) / 255, alpha: 1)
        }
    }
}

/// Token-sized text that still follows Dynamic Type, scaled against the nearest text style.
private struct SuzentScaledFont: ViewModifier {
    @ScaledMetric private var size: Double
    let weight: Font.Weight
    let design: Font.Design

    init(size: Double, weight: Font.Weight, design: Font.Design, relativeTo style: Font.TextStyle?) {
        _size = ScaledMetric(wrappedValue: size, relativeTo: style ?? Self.style(for: size))
        self.weight = weight
        self.design = design
    }

    static func style(for size: Double) -> Font.TextStyle {
        switch size {
        case ..<11.5: .caption2
        case ..<12.5: .caption
        case ..<13.5: .footnote
        case ..<15.5: .subheadline
        case ..<18: .body
        case ..<21: .title3
        case ..<26: .title2
        case ..<32: .title
        default: .largeTitle
        }
    }

    func body(content: Content) -> some View { content.font(.system(size: size, weight: weight, design: design)) }
}

extension View {
    func suzentFont(_ size: Double, weight: Font.Weight = .regular, design: Font.Design = .default, relativeTo style: Font.TextStyle? = nil) -> some View {
        modifier(SuzentScaledFont(size: size, weight: weight, design: design, relativeTo: style))
    }
}

func suzentParseDate(_ raw: String) -> Date? {
    let parser = ISO8601DateFormatter()
    parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    return parser.date(from: raw) ?? ISO8601DateFormatter().date(from: raw)
}

extension Date {
    /// Same day → time; same year → month, day and time; otherwise a short date. 12/24 h follows the system.
    var suzentStamp: String {
        let calendar = Calendar.current
        if calendar.isDateInToday(self) { return formatted(date: .omitted, time: .shortened) }
        if calendar.isDate(self, equalTo: .now, toGranularity: .year) {
            return formatted(.dateTime.month(.abbreviated).day().hour().minute())
        }
        return formatted(date: .numeric, time: .omitted)
    }
}

/// Corner radii for the phone. The shared tokens are square for the desktop's brutalist frame; on a touch screen
/// rounded surfaces read as one family with the system's own sheets and keyboards.
enum MobileRadius {
    static let badge: CGFloat = 6
    static let control: CGFloat = 12
    /// Pictures and agent pages in a conversation: their own content carries the shape, so the frame stays quiet.
    static let media: CGFloat = 8
    static let card: CGFloat = 16
    static let bubble: CGFloat = 20
    static let sheet: CGFloat = 28
}

/// A user bubble. The corner nearest the screen edge stays tighter, so the bubble reads as coming from that side.
private let userBubbleShape = UnevenRoundedRectangle(topLeadingRadius: MobileRadius.bubble, bottomLeadingRadius: MobileRadius.bubble,
                                                     bottomTrailingRadius: 6, topTrailingRadius: MobileRadius.bubble, style: .continuous)

/// Desktop-aligned Regent reply container: full-width borderless prose with a compact top identity row
/// on the active/latest turn, freeing horizontal reading width on narrow phones.
struct RegentReplyRow<Content: View>: View {
    var live = false
    var showHeader = true
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            if showHeader {
                HStack(spacing: 6) {
                    RegentMark(working: live, size: 18)
                    Text("Regent").suzentFont(PresentationTokens.typeLabel, weight: .semibold)
                        .foregroundStyle(Color.suzentText)
                    if live {
                        RegentTypingIndicator().padding(.leading, 2)
                    }
                }
            }
            content.frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Clickable outgoing dispatch links under a Regent reply, mirroring desktop's DispatchReference.
struct DispatchReferenceView: View {
    let chats: [LinkedChat]
    let onOpenChat: (String, String) -> Void
    @State private var expanded = false

    var body: some View {
        if chats.isEmpty { EmptyView() }
        else if let single = chats.count == 1 ? chats.first : nil {
            let label = single.title ?? single.id
            Button { onOpenChat(single.id, label) } label: {
                HStack(spacing: 6) {
                    Image(systemName: "paperplane").font(.system(size: 11, weight: .semibold))
                    Text(String(format: String(localized: "Sent to %@"), label))
                        .suzentFont(PresentationTokens.typeLabel, weight: .medium)
                        .lineLimit(1).truncationMode(.tail)
                    Spacer(minLength: 0)
                    Image(systemName: "chevron.right").font(.system(size: 10, weight: .semibold))
                }
                .foregroundStyle(Color.suzentMuted)
                .padding(.horizontal, 10).padding(.vertical, 8)
                .frame(maxWidth: .infinity, minHeight: 36, alignment: .leading)
                .background(Color.suzentSurface)
                .overlay(Rectangle().strokeBorder(Color.suzentLine, lineWidth: 1))
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
        } else {
            VStack(alignment: .leading, spacing: 4) {
                Button { expanded.toggle() } label: {
                    HStack(spacing: 6) {
                        Image(systemName: "paperplane").font(.system(size: 11, weight: .semibold))
                        Text(String(format: String(localized: "Sent to %lld chats"), chats.count))
                            .suzentFont(PresentationTokens.typeLabel, weight: .medium)
                        Spacer(minLength: 0)
                        Image(systemName: expanded ? "chevron.up" : "chevron.down").font(.system(size: 10, weight: .semibold))
                    }
                    .foregroundStyle(Color.suzentMuted)
                    .padding(.horizontal, 10).padding(.vertical, 8)
                    .frame(maxWidth: .infinity, minHeight: 36, alignment: .leading)
                    .background(Color.suzentSurface)
                    .overlay(Rectangle().strokeBorder(Color.suzentLine, lineWidth: 1))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                if expanded {
                    VStack(alignment: .leading, spacing: 0) {
                        ForEach(chats) { chat in
                            let label = chat.title ?? chat.id
                            Button { onOpenChat(chat.id, label) } label: {
                                HStack(spacing: 6) {
                                    Image(systemName: "bubble.left.and.bubble.right").font(.system(size: 11))
                                    Text(label).suzentFont(PresentationTokens.typeLabel).lineLimit(1).truncationMode(.tail)
                                    Spacer(minLength: 0)
                                    Image(systemName: "chevron.right").font(.system(size: 10, weight: .semibold))
                                }
                                .foregroundStyle(Color.suzentText)
                                .padding(.horizontal, 10).padding(.vertical, 8)
                                .frame(maxWidth: .infinity, minHeight: 36, alignment: .leading)
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    .padding(.leading, 10)
                    .overlay(alignment: .leading) {
                        Rectangle().fill(Color.suzentLine).frame(width: 2)
                    }
                }
            }
        }
    }
}

struct MessageView: View {
    let message: DisplayMessage
    var regent = false
    var isLatest = false
    var showRegentHeader = false
    var fallbackModel: String?
    var canRetry = false
    var canEdit = false
    var canFork = false
    var onAction: (String, String?) -> Void = { _, _ in }
    var onOpenChat: ((String, String) -> Void)? = nil
    var foldOnAppear = false
    private var user: Bool { message.role == "user" }
    /// An older reply that is only work is one line: its time sits beside the work, not alone on a line below.
    private var stampBesideWork: Bool { !isLatest && !regent && isWorkOnly(message) && message.citationSources.isEmpty }
    /// A footer with nothing to show takes no space.
    private var showsFooter: Bool {
        ["user", "assistant"].contains(message.role) && (isLatest || !user && !message.citationSources.isEmpty || message.timestamp != nil && !stampBesideWork)
    }
    @Environment(\.colorScheme) private var colorScheme
    @State private var copies = 0
    @State private var copied = false
    @State private var editing = false
    @State private var edited = ""
    @State private var confirming: String?
    @State private var sourcesOpen = false
    @State private var selecting = false
    @State private var modelDetails: String?

    var body: some View {
        VStack(spacing: 10) {
        if ["system_triggered", "trigger"].contains(message.role) {
            let entries = message.triggers.isEmpty ? [TriggerEntry(trigger: parseTrigger(message.text), timestamp: message.timestamp)] : message.triggers
            if entries.contains(where: { !$0.trigger.source.isEmpty || !$0.trigger.body.isEmpty || $0.trigger.kind != .other }) {
                TriggerRowView(entries: entries, citationSources: message.citationSources)
            }
        } else if user, message.files.isEmpty, let label = canvasActionLabel(message.text) {
            // A surface action reads as what was pressed, like the desktop's canvas pill.
            HStack(spacing: 6) {
                Spacer(minLength: 40)
                Image(systemName: "arrow.turn.down.right").font(.caption)
                Text(label).suzentFont(PresentationTokens.typeCaption, weight: .semibold).lineLimit(2)
            }
            .foregroundStyle(Color.suzentMuted)
            .accessibilityElement(children: .combine)
            .accessibilityLabel(Text("Chose \(label)"))
        } else if user {
            HStack {
                Spacer(minLength: 40)
                VStack(alignment: .trailing, spacing: PresentationTokens.spaceSmall) {
                    if let sender = message.sentBy {
                        Text(message.forwarded ? String(localized: "Your message, passed on by Regent")
                             : message.sentVia.map { String(format: String(localized: "Sent by %@ via %@"), sender, $0) } ?? String(format: String(localized: "Sent by %@"), sender))
                            .suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted).lineLimit(1)
                    }
                    let media = message.files.compactMap { $0.media }
                    if !media.isEmpty { MediaGallery(items: media) }
                    ForEach(Array(message.files.filter { $0.media == nil }.enumerated()), id: \.offset) { _, file in
                        AttachmentChip(name: file.filename, mimeType: file.mimeType, foreground: .userMessageText)
                    }
                    if !message.text.isEmpty {
                        // Desktop's user bubble: zinc-800 on the dark page, a quiet gray on the light one; yellow stays for actions.
                        Text(message.text).suzentFont(PresentationTokens.typeChat).lineSpacing(3)
                            .padding(.horizontal, 14).padding(.vertical, 9)
                            .foregroundStyle(Color.suzentText)
                            .background(Color.suzentUserBubble, in: userBubbleShape)
                            .contentShape(.contextMenuPreview, userBubbleShape)
                            .contextMenu { menuItems }
                    }
                    if let note = message.regentNote { RegentNoteView(note: note) }
                    if let context = message.context { PromptContextView(context: context) }
                }
                .frame(maxWidth: 320, alignment: .trailing)
            }
        } else {
            VStack(alignment: .leading, spacing: 10) {
                if !message.triggers.isEmpty {
                    TriggerReferenceView(entries: message.triggers, citationSources: message.citationSources)
                }
                if regent {
                    let dispatched = linkedChatsFromParts(message.parts)
                    RegentReplyRow(live: false, showHeader: showRegentHeader) {
                        ActivityTurn(parts: message.parts, regent: regent, compact: !isLatest,
                                     workedSeconds: message.workedSeconds, citationSources: message.citationSources,
                                     bubbleMenu: AnyView(menuItems), foldOnAppear: foldOnAppear)
                    }
                    if !dispatched.isEmpty, let onOpenChat {
                        DispatchReferenceView(chats: dispatched, onOpenChat: onOpenChat)
                    }
                } else {
                    ActivityTurn(parts: message.parts, regent: regent, compact: !isLatest,
                                 workedSeconds: message.workedSeconds, citationSources: message.citationSources, bubbleMenu: nil,
                                 foldOnAppear: foldOnAppear, timestamp: stampBesideWork ? message.timestamp : nil)
                }
            }.frame(maxWidth: .infinity, alignment: .leading)
        }
        if let reaction = message.reaction, !reaction.isEmpty {
            // Tucked over the bubble's bottom edge like the desktop tapback, using warm tokens.json paper tones.
            Text(reaction).suzentFont(PresentationTokens.typeCaption).padding(.horizontal, 6).padding(.vertical, 2)
                .frame(minWidth: 28, minHeight: 24)
                .background(Color.suzentSurface, in: Capsule())
                .overlay(Capsule().strokeBorder(Color.suzentLine, lineWidth: 1))
                .padding(.trailing, 12).padding(.top, -18)
                .frame(maxWidth: .infinity, alignment: .trailing).accessibilityLabel(Text("Regent reacted \(reaction)"))
        }
        if showsFooter {
            // Long replies keep their text selectable, so they take the long-press menu on this row; Regent's
            // short bubbles carry the menu themselves as well.
            footer.contentShape(Rectangle()).contentShape(.contextMenuPreview, Rectangle()).contextMenu { menuItems }
        }
        }
        .suzentFeedback(.impact(weight: .light), trigger: copies)
        .task(id: copies) {
            guard copies > 0 else { return }
            copied = true
            try? await Task.sleep(for: .seconds(1.8))
            copied = false
        }
        .sheet(isPresented: Binding(get: { modelDetails != nil }, set: { if !$0 { modelDetails = nil } })) {
            SuzentDetailSheet(title: String(localized: "Model")) {
                Text(modelDetails ?? "").suzentFont(PresentationTokens.typeChat).textSelection(.enabled)
            }
        }
        .alert(confirming == "fork" ? String(localized: "Branch conversation") : String(localized: "Retry reply"),
               isPresented: Binding(get: { confirming != nil }, set: { if !$0 { confirming = nil } })) {
            Button("Cancel", role: .cancel) { confirming = nil }
            Button("Confirm") {
                if let confirming { onAction(confirming, nil) }
                confirming = nil
            }
        } message: {
            Text(confirming == "fork" ? String(localized: "Create a new conversation from this message.") : String(localized: "Replace the latest reply by running the last user message again."))
        }
        .sheet(isPresented: $editing) {
            NavigationStack {
                TextEditor(text: $edited).suzentFont(PresentationTokens.typeChat)
                    .padding(PresentationTokens.spaceMedium)
                    .overlay(Rectangle().strokeBorder(Color.suzentOutline, lineWidth: PresentationTokens.borderWidth))
                    .padding(20)
                    .navigationTitle("Edit and resend").navigationBarTitleDisplayMode(.inline)
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) { Button("Cancel") { editing = false } }
                        ToolbarItem(placement: .confirmationAction) {
                            Button("Send") { onAction("edit", edited); editing = false }
                                .disabled(edited.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                        }
                    }
            }.presentationDetents([.medium, .large]).presentationCornerRadius(MobileRadius.sheet)
        }
        .sheet(isPresented: $selecting) {
            SuzentDetailSheet(title: String(localized: "Select text")) {
                Text(message.text).suzentFont(PresentationTokens.typeChat).textSelection(.enabled)
            }
        }
        .sheet(isPresented: $sourcesOpen) {
            CitationSourcesSheet(sources: message.citationSources.map(CitationPreview.init))
        }
    }

    /// Your own message: copy, select, and on the latest one edit or regenerate. A reply: copy, select, share,
    /// branch and its sources; regenerating a reply stays in the row of icons under the latest one.
    @ViewBuilder private var menuItems: some View {
        if !message.text.isEmpty {
            Button { copy() } label: { Label("Copy", systemImage: "doc.on.doc") }
            Button { selecting = true } label: { Label("Select text", systemImage: "selection.pin.in.out") }
        }
        if user {
            if canEdit { Button { startEditing() } label: { Label("Edit and resend", systemImage: "pencil") } }
            if canRetry { Button { confirming = "retry" } label: { Label("Retry reply", systemImage: "arrow.clockwise") } }
        } else {
            if !message.text.isEmpty { ShareLink(item: message.text) { Label("Share", systemImage: "square.and.arrow.up") } }
            if canFork { Button { confirming = "fork" } label: { Label("Branch conversation", systemImage: "arrow.triangle.branch") } }
            if !message.citationSources.isEmpty {
                Button { sourcesOpen = true } label: { Label("Sources", systemImage: "globe") }
            }
        }
    }

    private var footer: some View {
        HStack(alignment: .center, spacing: 12) {
            if !user && botPlacement(message.parts, live: false, latest: isLatest, regent: regent) == .footer {
                // The idle footer has no new errors to detect. Pending approvals use the rail.
                SuzentBotBadge(parts: [], streaming: false, size: 40).frame(width: 48, height: 48, alignment: .leading)
            }
        VStack(alignment: .trailing, spacing: 2) {
        HStack(spacing: 5) {
            Spacer(minLength: 0)
            if isLatest {
                if !message.text.isEmpty {
                    Button { copy() } label: { footerIcon(copied ? "checkmark" : "doc.on.doc") }
                        .accessibilityLabel(copied ? String(localized: "Copied") : String(localized: "Copy message"))
                    ShareLink(item: message.text) { footerIcon("square.and.arrow.up") }
                        .accessibilityLabel(String(localized: "Share"))
                }
                if canEdit {
                    Button { startEditing() } label: { footerIcon("pencil") }.accessibilityLabel(String(localized: "Edit and resend"))
                }
                if canRetry {
                    Button { confirming = "retry" } label: { footerIcon("arrow.clockwise") }.accessibilityLabel(String(localized: "Retry reply"))
                }
                if canFork {
                    Button { confirming = "fork" } label: { footerIcon("arrow.triangle.branch") }.accessibilityLabel(String(localized: "Branch conversation"))
                }
            }
            if !user && !message.citationSources.isEmpty {
                Button { sourcesOpen = true } label: {
                    Label("\(message.citationSources.count)", systemImage: "globe")
                        .suzentFont(PresentationTokens.typeMeta).lineLimit(1).fixedSize().frame(minHeight: 36)
                }.accessibilityLabel(Text("Sources")).accessibilityValue(Text("\(message.citationSources.count)"))
            }
        }
        HStack(spacing: 6) {
            Spacer(minLength: 0)
            if isLatest, !user, let model = message.model ?? fallbackModel, !model.isEmpty {
                Button { modelDetails = model } label: {
                    HStack(spacing: 4) {
                        Image(systemName: "cpu").font(.system(size: 10))
                        Text(model.split(separator: "/", maxSplits: 1).last.map(String.init) ?? model)
                            .suzentFont(PresentationTokens.typeMeta, weight: .medium).lineLimit(1).truncationMode(.tail)
                    }.frame(minHeight: 36).contentShape(Rectangle())
                }.layoutPriority(-1).accessibilityLabel(model)
                    .accessibilityHint(String(localized: "View full model name"))
            }
            HStack(spacing: 8) {
                if let raw = message.timestamp {
                    if let date = suzentParseDate(raw) { Text(date.suzentStamp) } else { Text(raw) }
                }
            }.suzentFont(PresentationTokens.typeMeta).lineLimit(1).layoutPriority(1)
        }
        }.frame(maxWidth: .infinity, alignment: .trailing)
        }.buttonStyle(.plain).foregroundStyle(Color.suzentMuted)
            .frame(maxWidth: .infinity, minHeight: isLatest ? 36 : 20, alignment: user ? .trailing : .leading)
    }

    private func footerIcon(_ name: String) -> some View {
        Image(systemName: name).font(.system(size: 13, weight: .regular))
            .frame(width: 32, height: 36).contentShape(Rectangle())
    }

    private func copy() {
        UIPasteboard.general.string = message.text
        copies += 1
    }

    private func startEditing() {
        edited = message.text
        editing = true
    }
}

private func triggerSymbol(_ kind: TriggerKind) -> String {
    switch kind {
    case .agent: "bubble.left.and.bubble.right"
    case .scheduled: "clock"
    case .goal: "flag"
    case .other: "bolt"
    }
}

private func triggerSource(_ trigger: ParsedTrigger) -> String {
    if trigger.kind == .goal { return String(localized: "Goal mode") }
    return trigger.source.isEmpty ? String(localized: "Background event") : trigger.source
}

private func triggerTime(_ raw: String?) -> String? {
    guard let raw, let date = suzentParseDate(raw) else { return nil }
    return date.suzentStamp
}

private func triggerAlertLabel(_ alert: TriggerAlert) -> String {
    switch alert {
    case .blocked: String(localized: "Session blocked")
    case .waiting: String(localized: "Waiting for reply")
    case .failed: String(localized: "Run failed")
    }
}

struct SuzentDetailHeader<Title: View>: View {
    let dismiss: () -> Void
    @ViewBuilder var title: () -> Title

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                title().frame(maxWidth: .infinity, alignment: .leading)
                Button(action: dismiss) {
                    Image(systemName: "xmark").font(.system(size: 15, weight: .medium))
                        .foregroundStyle(Color.suzentMuted)
                        .frame(width: 44, height: 44).contentShape(Rectangle())
                }.buttonStyle(.plain).accessibilityLabel("Dismiss")
            }.padding(.leading, 20).padding(.trailing, 8).padding(.top, 20).padding(.bottom, 4)
            Rectangle().fill(Color.suzentLine).frame(height: 1)
        }
    }
}

private struct SuzentDetailSheet<Content: View>: View {
    let title: String
    @ViewBuilder var content: () -> Content
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(spacing: 0) {
            SuzentDetailHeader(dismiss: { dismiss() }) {
                Text(title).suzentFont(18, weight: .bold).lineLimit(2).accessibilityAddTraits(.isHeader)
            }
            ScrollView {
                content().frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 20).padding(.vertical, 16)
            }
        }
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
        .presentationCornerRadius(MobileRadius.sheet)
        .presentationBackground(Color.suzentSurface)
    }
}

/// A reminder's full text in a sheet: reports run long, and opening them inline pushed the whole chat around.
private struct TriggerSheet: View {
    let entries: [TriggerEntry]
    let citationSources: [CitationSource]

    var body: some View {
        SuzentDetailSheet(title: triggerSource(entries[entries.count - 1].trigger)) {
            VStack(alignment: .leading, spacing: 20) {
                ForEach(Array(entries.reversed().enumerated()), id: \.offset) { _, entry in
                    VStack(alignment: .leading, spacing: 8) {
                        HStack(spacing: 6) {
                            Image(systemName: triggerSymbol(entry.trigger.kind)).font(.system(size: 11)).accessibilityHidden(true)
                            Text(triggerTime(entry.timestamp) ?? triggerSource(entry.trigger)).suzentFont(PresentationTokens.typeMeta)
                        }.foregroundStyle(Color.suzentMuted)
                        if !entry.trigger.body.isEmpty {
                            SuzentMarkdown(text: entry.trigger.body, citationSources: citationSources)
                        }
                    }
                }
            }
        }
    }
}

/// What started a turn without the user: another chat's message, a scheduled task, goal mode
/// or a background result. One quiet line; repeats that got no reply arrive merged.
/// The background an ACP client or chat app gave the agent with this prompt, kept out of the bubble like on desktop.
private struct PromptContextView: View {
    let context: String
    @State private var open = false
    var body: some View {
        VStack(alignment: .trailing, spacing: 4) {
            Button { open.toggle() } label: {
                HStack(spacing: 4) {
                    Text(String(format: String(localized: "Context shown to the agent · %d KB"), (context.utf8.count + 1023) / 1024))
                    Image(systemName: "chevron.right").font(.system(size: 9)).rotationEffect(.degrees(open ? 90 : 0))
                }.suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
            }.buttonStyle(.plain)
            if open {
                ScrollView { Text(context).suzentFont(PresentationTokens.typeMeta, design: .monospaced).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading) }
                    .frame(maxHeight: 240).padding(8).background(Color.suzentText.opacity(0.05))
            }
        }
    }
}

/// A message another agent sent while this turn was running: Regent's relays read as the person's request, the rest as triggers.
struct IncomingMessageRow: View {
    let text: String
    let citationSources: [CitationSource]
    var body: some View {
        if let relayed = parseRegentRequest(text) {
            VStack(alignment: .trailing, spacing: 4) {
                Text(relayed.quoted ? String(localized: "Your message, passed on by Regent") : String(format: String(localized: "Sent by %@"), regentName))
                    .suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
                Text(relayed.text).suzentFont(PresentationTokens.typeChat).lineSpacing(3).foregroundStyle(Color.suzentText)
                    .padding(.horizontal, 14).padding(.vertical, 9)
                    .background(Color.suzentUserBubble, in: userBubbleShape)
                if let note = relayed.note { RegentNoteView(note: note) }
            }.frame(maxWidth: .infinity, alignment: .trailing)
        } else {
            TriggerRowView(entries: [TriggerEntry(trigger: parseTrigger(text), timestamp: nil)], citationSources: citationSources)
        }
    }
}

/// What Regent added under the person's words it passed on, quieter than the words themselves.
private struct RegentNoteView: View {
    let note: String
    @State private var open = false

    var body: some View {
        Button { open = true } label: {
            Label("Regent’s note", systemImage: "text.bubble")
                .suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
                .frame(minHeight: 44).contentShape(Rectangle())
        }.buttonStyle(.plain)
        .sheet(isPresented: $open) {
            SuzentDetailSheet(title: String(localized: "Regent’s note")) {
                SuzentMarkdown(text: note)
            }
        }
    }
}

/// The stack counts the same source groups that open beneath it.
private struct TriggerRowView: View {
    let entries: [TriggerEntry]
    let citationSources: [CitationSource]
    @State private var expanded = false

    /// Consecutive repeats of one trigger stay together, so the stack lists each source once.
    private var groups: [[TriggerEntry]] {
        entries.reduce(into: [[TriggerEntry]]()) { groups, entry in
            if groups.last?.last?.trigger.key == entry.trigger.key { groups[groups.count - 1].append(entry) } else { groups.append([entry]) }
        }
    }

    var body: some View {
        let groups = groups
        if groups.count > 1 {
            let alerts = groups.compactMap { $0.last?.trigger.alert }
            VStack(alignment: .leading, spacing: 0) {
                Button { withAnimation(.easeInOut(duration: 0.25)) { expanded.toggle() } } label: {
                    HStack(spacing: 8) {
                        Image(systemName: "bell").font(.system(size: 13)).accessibilityHidden(true)
                        Text("\(groups.count) events").suzentFont(PresentationTokens.typeCaption, weight: .medium)
                            .foregroundStyle(Color.primary).lineLimit(1).fixedSize()
                        if !expanded, let first = alerts.first {
                            let status = alerts.allSatisfy { $0 == first } ? triggerAlertLabel(first) : String(localized: "Need attention")
                            Text("\(alerts.count) · \(status)").suzentFont(PresentationTokens.typeMeta)
                        }
                        Spacer(minLength: 4)
                        if !expanded, let time = triggerTime(entries.last?.timestamp) { Text(time).suzentFont(PresentationTokens.typeMeta) }
                        Image(systemName: expanded ? "chevron.down" : "chevron.right").font(.system(size: 11))
                    }.frame(minHeight: 44).contentShape(Rectangle())
                }.buttonStyle(.plain)
                    .accessibilityValue(expanded ? Text("Expanded") : Text("Collapsed"))
                if expanded {
                    VStack(alignment: .leading, spacing: 0) {
                        ForEach(Array(groups.enumerated()), id: \.offset) { _, group in
                            TriggerLine(entries: group, citationSources: citationSources)
                        }
                    }
                    .padding(.leading, 14)
                    .transition(.opacity.combined(with: .move(edge: .top)))
                }
            }.foregroundStyle(Color.suzentMuted).frame(maxWidth: .infinity, alignment: .leading).clipped()
        } else {
            TriggerLine(entries: entries, citationSources: citationSources)
        }
    }
}

private struct TriggerLine: View {
    let entries: [TriggerEntry]
    let citationSources: [CitationSource]
    @State private var open = false

    private var last: TriggerEntry { entries[entries.count - 1] }
    private var hasDetails: Bool { entries.contains { !$0.trigger.body.isEmpty } }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Button { if hasDetails { open = true } } label: {
                HStack(spacing: 8) {
                    Image(systemName: triggerSymbol(last.trigger.kind)).font(.system(size: 13)).accessibilityHidden(true)
                    Text(triggerSource(last.trigger)).suzentFont(PresentationTokens.typeCaption, weight: .medium)
                        .foregroundStyle(Color.primary).lineLimit(1)
                    Spacer(minLength: 4)
                    if let alert = last.trigger.alert {
                        Text(triggerAlertLabel(alert)).suzentFont(PresentationTokens.typeMeta).layoutPriority(1)
                    }
                    if entries.count > 1 {
                        Text(verbatim: "×\(entries.count)").suzentFont(PresentationTokens.typeMeta, design: .monospaced)
                    }
                    if let time = triggerTime(last.timestamp) { Text(time).suzentFont(PresentationTokens.typeMeta) }
                }.frame(minHeight: hasDetails ? 44 : 28).contentShape(Rectangle())
            }.buttonStyle(.plain).disabled(!hasDetails)
        }
        .sheet(isPresented: $open) { TriggerSheet(entries: entries, citationSources: citationSources) }.foregroundStyle(Color.suzentMuted).frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The trigger a reply answers, as one line at the top of that reply.
struct TriggerReferenceView: View {
    let entries: [TriggerEntry]
    let citationSources: [CitationSource]
    @State private var open = false

    private var last: TriggerEntry { entries[entries.count - 1] }
    private var hasDetails: Bool { entries.contains { !$0.trigger.body.isEmpty } }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Button { if hasDetails { open = true } } label: {
                HStack(spacing: 6) {
                    Image(systemName: "arrow.turn.down.right").font(.system(size: 11)).accessibilityHidden(true)
                    Image(systemName: triggerSymbol(last.trigger.kind)).font(.system(size: 11)).accessibilityHidden(true)
                    Text("Replying to \(triggerSource(last.trigger))").suzentFont(PresentationTokens.typeLabel).lineLimit(1)
                    if entries.count > 1 {
                        Text(verbatim: "×\(entries.count)").suzentFont(PresentationTokens.typeMeta, design: .monospaced)
                    }
                    if let alert = last.trigger.alert {
                        Text(triggerAlertLabel(alert)).suzentFont(PresentationTokens.typeMeta).layoutPriority(1)
                    }
                }.frame(maxWidth: .infinity, minHeight: hasDetails ? 44 : 24, alignment: .leading).contentShape(Rectangle())
            }.buttonStyle(.plain).disabled(!hasDetails)
        }
        .sheet(isPresented: $open) { TriggerSheet(entries: entries, citationSources: citationSources) }.foregroundStyle(Color.suzentMuted).frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// A list row: a quiet rounded fill while pressed or selected, the way the system's own lists answer a touch.
struct ChatRowButtonStyle: ButtonStyle {
    var selected: Bool
    var destructive = false
    var divider = false
    /// A faint rule above the row, inset from both edges, between rows of one group.
    var hairline = false
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .foregroundStyle(destructive ? Color.suzentDanger : Color.primary)
            .background {
                RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous)
                    .fill(configuration.isPressed ? Color.suzentText.opacity(0.07) : selected ? Color.suzentSelection : Color.clear)
                    .padding(.horizontal, 8).padding(.vertical, 2)
                    .animation(.easeOut(duration: configuration.isPressed ? 0.05 : 0.25), value: configuration.isPressed)
            }
            .background(Color.suzentBackground)
            .overlay(alignment: .top) {
                if hairline { Rectangle().fill(Color.suzentHairline).frame(height: 1).padding(.horizontal, 20) }
            }
            .overlay(alignment: .bottom) {
                if divider { Rectangle().fill(Color.suzentLine).frame(height: 1) }
            }
            .opacity(enabled ? 1 : PresentationTokens.disabledAlpha)
    }
}

/// A soft rounded fill: the desktop's black frame and offset shadow read as a hard box on a phone.
struct SuzentButtonStyle: ButtonStyle {
    var prominent = false
    var compact = false
    var quiet = false
    var destructive = false
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .suzentFont(PresentationTokens.typeControl, weight: .semibold)
            .padding(.horizontal, compact ? PresentationTokens.spaceMedium : PresentationTokens.spacePage)
            .padding(.vertical, PresentationTokens.spaceSmall)
            .frame(maxWidth: compact ? nil : .infinity, minHeight: compact ? PresentationTokens.controlHeight : 48)
            .foregroundStyle(destructive ? Color.suzentDanger : prominent ? Color.suzentBackground : Color.suzentText)
            .background(prominent ? Color.suzentText : quiet ? Color.clear : Color.suzentSelection,
                        in: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
            .contentShape(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
            .opacity(!enabled ? PresentationTokens.disabledAlpha : configuration.isPressed ? 0.82 : 1)
    }
}

/// Header icon control: 44 target, no border or shadow, quiet pressed fill (desktop header icons).
struct SuzentIconButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .foregroundStyle(Color.suzentText)
            .frame(width: PresentationTokens.controlHeight, height: PresentationTokens.controlHeight)
            .background(configuration.isPressed ? Color.suzentText.opacity(PresentationTokens.pressedAlpha) : Color.clear, in: Circle())
            .opacity(enabled ? 1 : PresentationTokens.disabledAlpha)
    }
}

/// Plain navigation row, mirroring the desktop sidebar's New chat row: icon, label, pressed fill.
struct SuzentRowButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .padding(.horizontal, 8)
            .padding(.vertical, 6)
            .frame(maxWidth: .infinity, minHeight: 40, alignment: .leading)
            .background(configuration.isPressed ? Color.suzentText.opacity(PresentationTokens.pressedAlpha) : Color.clear,
                        in: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
            .opacity(enabled ? 1 : PresentationTokens.disabledAlpha)
    }
}

struct SuzentTextInput: View {
    let placeholder: LocalizedStringKey
    @Binding var text: String
    var multiline = false
    @FocusState private var focused: Bool
    var body: some View {
        TextField(placeholder, text: $text, axis: multiline ? .vertical : .horizontal)
            .suzentFont(PresentationTokens.typeControl)
            .lineLimit(multiline ? 3...6 : 1...1)
            .textInputAutocapitalization(.never).autocorrectionDisabled()
            .focused($focused).padding(PresentationTokens.spaceMedium)
            .frame(minHeight: PresentationTokens.controlHeight)
            .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous)
                .stroke(focused ? Color.suzentLink : Color.suzentLine, lineWidth: focused ? 1.5 : 1))
    }
}

/// The one toast shape: a rounded, borderless pill with a soft shadow, a leading icon, the message and an optional
/// text action. Errors tint it red; other notices use the inverse surface.
struct SuzentToast: View {
    let message: String
    var systemImage = "exclamationmark.circle"
    var error = false
    var actionLabel: LocalizedStringKey? = nil
    var actionColor: Color? = nil
    var action: () -> Void = {}
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let dark = scheme == .dark
        let fill = error ? Color.suzentErrorSurface : dark ? Color.suzentSurface : Color.suzentText
        let ink = error || dark ? Color.suzentText : Color.suzentBackground
        HStack(spacing: 12) {
            Image(systemName: systemImage).font(.system(size: 16, weight: .semibold))
                .foregroundStyle(error ? Color.suzentDanger : ink)
            Text(message).suzentFont(14).foregroundStyle(ink)
                .frame(maxWidth: .infinity, alignment: .leading).fixedSize(horizontal: false, vertical: true)
                .padding(.vertical, 14)
            if let actionLabel {
                Button(action: action) {
                    Text(actionLabel).suzentFont(14, weight: .semibold).foregroundStyle(actionColor ?? ink)
                        .padding(.horizontal, 12).frame(minHeight: 44).contentShape(Rectangle())
                }.buttonStyle(.plain)
            }
        }.padding(.leading, 16).padding(.trailing, actionLabel == nil ? 16 : 4)
            .frame(minHeight: 52)
            .background(fill, in: RoundedRectangle(cornerRadius: 16, style: .continuous))
            .shadow(color: .black.opacity(0.18), radius: 12, y: 4)
            .padding(.horizontal, 12).padding(.vertical, 10)
            .accessibilityElement(children: .contain)
    }
}

/// Transient error, as a red-tinted toast. Never yellow, which is reserved for accents.
struct SuzentErrorToast: View {
    let message: String
    let dismiss: () -> Void
    var body: some View {
        SuzentToast(message: message, error: true, actionLabel: "Dismiss", action: dismiss)
    }
}

struct SuzentEmptyState: View {
    var systemImage: String
    var message: LocalizedStringKey

    var body: some View {
        VStack(spacing: 12) {
            Image(systemName: systemImage).font(.system(size: 32, weight: .medium)).foregroundStyle(Color.suzentMuted)
            Text(message).suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                .multilineTextAlignment(.center)
        }
        .frame(maxWidth: .infinity).padding(.horizontal, 32).padding(.vertical, 36)
        .accessibilityElement(children: .combine)
    }
}

struct SuzentWordmark: View {
    var body: some View {
        HStack(spacing: 10) {
            Rectangle().frame(width: 10, height: 10)
            Text("SUZENT").suzentFont(PresentationTokens.typeTitle, weight: .black).lineLimit(1).minimumScaleFactor(0.75)
            Rectangle().frame(width: 10, height: 10)
        }.accessibilityElement(children: .ignore).accessibilityLabel("Suzent")
    }
}

private struct CitationPreview {
    let url: URL?
    let title: String
    let snippet: String
    let favicon: String?

    init(_ source: CitationSource) {
        self.init(url: source.url.flatMap { URL(string: $0) }, title: source.title,
                  snippet: source.snippet ?? "", favicon: source.favicon)
    }

    init(url: URL?, title: String, snippet: String, favicon: String?) {
        self.url = url.flatMap { link in
            guard let scheme = link.scheme?.lowercased(), ["http", "https"].contains(scheme),
                  let host = link.host, !host.isEmpty else { return nil }
            return link
        }
        self.title = title
        self.snippet = snippet
        self.favicon = favicon
    }
}

private struct CitationSourcesSheet: View {
    let sources: [CitationPreview]
    var icons: [String: UIImage] = [:]
    @State private var browserLink: URL?

    var body: some View {
        SuzentDetailSheet(title: String(localized: "Sources")) {
            VStack(spacing: 0) {
                ForEach(sources.indices, id: \.self) { index in
                    let source = sources[index]
                    if index > 0 { Divider() }
                    if let url = source.url {
                        sourceText(source)
                            .contentShape(Rectangle())
                            .onTapGesture { browserLink = url }
                            .accessibilityAddTraits(.isLink)
                            .accessibilityAction(named: Text("Read article")) { browserLink = url }
                            .overlay(alignment: .topTrailing) {
                                Menu {
                                    Button { UIPasteboard.general.url = url } label: {
                                        Label("Copy link", systemImage: "doc.on.doc")
                                    }
                                    Button { UIApplication.shared.open(url) } label: {
                                        Label("Open externally", systemImage: "arrow.up.right.square")
                                    }
                                } label: {
                                    Image(systemName: "ellipsis").foregroundStyle(Color.suzentMuted)
                                        .frame(width: 44, height: 44).contentShape(Rectangle())
                                }.accessibilityLabel("More source actions")
                            }
                    } else {
                        sourceText(source)
                    }
                }
            }
        }
        .sheet(isPresented: Binding(get: { browserLink != nil }, set: { if !$0 { browserLink = nil } })) {
            if let browserLink { CitationBrowser(url: browserLink).ignoresSafeArea() }
        }
    }

    private func sourceText(_ source: CitationPreview) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            if let host = source.url?.host {
                HStack(spacing: 8) {
                    if let favicon = source.favicon, let image = icons[favicon] {
                        Image(uiImage: image).resizable().scaledToFit().frame(width: 16, height: 16)
                    } else {
                        Image(systemName: "globe").frame(width: 16, height: 16)
                    }
                    Text(host.hasPrefix("www.") ? String(host.dropFirst(4)) : host).lineLimit(1)
                }.font(.caption).foregroundStyle(Color.suzentMuted).padding(.trailing, 44).frame(minHeight: 44)
            }
            Text(source.title).font(.headline).textSelection(.enabled)
            if !source.snippet.isEmpty {
                Text(source.snippet).font(.subheadline).foregroundStyle(Color.suzentMuted)
                    .lineLimit(6).textSelection(.enabled)
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, source.url == nil ? 16 : 0).padding(.bottom, 16)
    }
}

@MainActor
private final class CitationIcons: ObservableObject {
    @Published var images: [String: UIImage] = [:]

    func load(_ urls: [String]) async {
        let missing = Array(Set(urls).filter { images[$0] == nil })
        for start in stride(from: 0, to: missing.count, by: 4) {
            guard !Task.isCancelled else { return }
            let batch = Array(missing[start..<min(start + 4, missing.count)])
            let loaded = await withTaskGroup(of: (String, UIImage?).self) { group in
                for raw in batch { group.addTask { (raw, await CitationIconLoader.shared.load(raw)) } }
                var result: [String: UIImage] = [:]
                for await (raw, image) in group { if let image { result[raw] = image } }
                return result
            }
            guard !Task.isCancelled else { return }
            if !loaded.isEmpty { images.merge(loaded) { _, new in new } }
        }
    }
}

private actor CitationIconLoader {
    static let shared = CitationIconLoader()
    private let cache = NSCache<NSString, UIImage>()
    private var pending: [String: Task<UIImage?, Never>] = [:]

    func load(_ raw: String) async -> UIImage? {
        if let image = cache.object(forKey: raw as NSString) { return image }
        if let task = pending[raw] { return await task.value }
        guard let url = URL(string: raw), url.scheme == "https" else { return nil }
        let task = Task { await Self.download(url) }
        pending[raw] = task
        let image = await task.value
        pending[raw] = nil
        if let image {
            cache.countLimit = 128
            cache.setObject(image, forKey: raw as NSString)
        }
        return image
    }

    private static let session = URLSession(configuration: .ephemeral)
    private nonisolated static func download(_ url: URL) async -> UIImage? {
        do {
            let (bytes, response) = try await Self.session.bytes(for: URLRequest(url: url, timeoutInterval: 8))
            guard (response as? HTTPURLResponse)?.statusCode == 200 else { return nil }
            var data = Data()
            for try await byte in bytes {
                data.append(byte)
                if data.count > 262144 { break }
            }
            guard data.count <= 262144, let source = CGImageSourceCreateWithData(data as CFData, nil),
                  let thumbnail = CGImageSourceCreateThumbnailAtIndex(source, 0, [
                    kCGImageSourceCreateThumbnailFromImageAlways: true,
                    kCGImageSourceShouldCacheImmediately: true,
                    kCGImageSourceThumbnailMaxPixelSize: 64
                  ] as CFDictionary) else { return nil }
            return UIImage(cgImage: thumbnail)
        } catch { return nil }
    }
}

private struct CitationBrowser: UIViewControllerRepresentable {
    let url: URL
    func makeUIViewController(context: Context) -> SFSafariViewController { SFSafariViewController(url: url) }
    func updateUIViewController(_ controller: SFSafariViewController, context: Context) {}
}

private struct CitationParagraph: UIViewRepresentable {
    let markdown: String
    let selectedURL: URL?
    let sources: [CitationSource]
    let icons: [String: UIImage]
    let onOpen: (URL) -> Void
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize

    func makeCoordinator() -> Coordinator { Coordinator(onOpen: onOpen) }
    func makeUIView(context: Context) -> UITextView {
        let view = UITextView()
        view.isEditable = false
        view.isScrollEnabled = false
        view.backgroundColor = .clear
        view.textContainerInset = .zero
        view.textContainer.lineFragmentPadding = 0
        view.delegate = context.coordinator
        return view
    }
    func updateUIView(_ view: UITextView, context: Context) {
        let coordinator = context.coordinator
        coordinator.onOpen = onOpen
        let dark = colorScheme == .dark
        let pointSize = UIFontMetrics(forTextStyle: .body).scaledValue(for: CGFloat(PresentationTokens.typeChat),
            compatibleWith: UITraitCollection(preferredContentSizeCategory: UIContentSizeCategory(dynamicTypeSize)))
        let iconVersions = coordinator.iconURLs.reduce(into: [String: ObjectIdentifier]()) { result, url in
            if let image = icons[url] { result[url] = ObjectIdentifier(image) }
        }
        if coordinator.markdown == markdown, coordinator.sources == sources, coordinator.dark == dark,
           coordinator.pointSize == pointSize, coordinator.iconVersions == iconVersions {
            if coordinator.selectedURL != selectedURL {
                for url in [coordinator.selectedURL, selectedURL].compactMap({ $0 }) {
                    guard let badge = coordinator.badges[url] else { continue }
                    badge.attachment.image = url == selectedURL ? badge.highlighted : badge.normal
                    view.layoutManager.invalidateDisplay(forCharacterRange: badge.range)
                }
                coordinator.selectedURL = selectedURL
            }
            return
        }
        let parsed: AttributedString
        if coordinator.markdown == markdown, let cached = coordinator.parsed { parsed = cached }
        else { parsed = (try? AttributedString(markdown: markdown, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace))) ?? AttributedString(markdown) }
        coordinator.parsed = parsed
        coordinator.markdown = markdown
        coordinator.sources = sources
        coordinator.dark = dark
        coordinator.pointSize = pointSize
        coordinator.selectedURL = selectedURL
        coordinator.badges = [:]
        coordinator.iconURLs = []
        let result = NSMutableAttributedString(parsed)
        let all = NSRange(location: 0, length: result.length)
        let font = UIFont.systemFont(ofSize: pointSize)
        result.addAttributes([.font: font, .foregroundColor: UIColor.suzentAdaptive(light: PresentationTokens.black, dark: PresentationTokens.text_dark)], range: all)
        for run in parsed.runs {
            let range = NSRange(run.range, in: parsed)
            if run.inlinePresentationIntent?.contains(.stronglyEmphasized) == true {
                result.addAttribute(.font, value: UIFont.boldSystemFont(ofSize: font.pointSize), range: range)
            }
        }
        var links: [(NSRange, URL)] = []
        result.enumerateAttribute(.link, in: all) { value, range, _ in
            if let url = value as? URL, url.scheme == "suzent-citation" { links.append((range, url)) }
        }
        for (range, url) in links.reversed() {
            let label = String(result.attributedSubstring(from: range).string.dropFirst(3))
            let sourceID = url.lastPathComponent.split(separator: ",").first.map(String.init)
            let favicon = sources.first { $0.id == sourceID }?.favicon
            if let favicon { coordinator.iconURLs.insert(favicon) }
            let icon = favicon.flatMap { icons[$0] }
            let badgeFont = UIFont.systemFont(ofSize: font.pointSize * 0.72, weight: .medium)
            let selected = selectedURL == url
            let ink: UIColor = dark && !selected ? .white : .darkGray
            let attributes: [NSAttributedString.Key: Any] = [.font: badgeFont, .foregroundColor: ink]
            let size = (label as NSString).size(withAttributes: attributes)
            let iconSize = badgeFont.pointSize
            let bounds = CGRect(x: 0, y: 0, width: ceil(size.width) + 14 + iconSize + 4, height: ceil(size.height) + 6)
            func renderImage(selected: Bool) -> UIImage {
                let key = Coordinator.BadgeKey(label: label, dark: dark, selected: selected, icon: icon.map(ObjectIdentifier.init))
                if let cached = coordinator.badgeImages[key] { return cached }
                let image = UIGraphicsImageRenderer(size: bounds.size).image { _ in
                    let path = UIBezierPath(roundedRect: bounds.insetBy(dx: 0.5, dy: 0.5), cornerRadius: bounds.height / 2)
                    (selected ? UIColor(red: 0.74, green: 0.84, blue: 1, alpha: 1) : UIColor(white: dark ? 0.19 : 0.96, alpha: 1)).setFill()
                    path.fill()
                    UIColor(white: dark ? 0.38 : 0.8, alpha: 1).setStroke()
                    path.lineWidth = 0.5
                    path.stroke()
                    if let icon { icon.draw(in: CGRect(x: 7, y: (bounds.height - iconSize) / 2, width: iconSize, height: iconSize)) }
                    let textAttributes: [NSAttributedString.Key: Any] = [.font: badgeFont, .foregroundColor: dark && !selected ? UIColor.white : UIColor.darkGray]
                    if icon == nil { ("↗" as NSString).draw(at: CGPoint(x: 7, y: 3), withAttributes: textAttributes) }
                    (label as NSString).draw(at: CGPoint(x: 7 + iconSize + 4, y: 3), withAttributes: textAttributes)
                }
                if coordinator.badgeImages.count >= 128 { coordinator.badgeImages.removeAll() }
                coordinator.badgeImages[key] = image
                return image
            }
            let normal = renderImage(selected: false)
            let highlighted = renderImage(selected: true)
            let attachment = NSTextAttachment()
            attachment.image = selected ? highlighted : normal
            attachment.bounds = CGRect(x: 0, y: font.descender - 1, width: bounds.width, height: bounds.height)
            let badge = NSMutableAttributedString(attachment: attachment)
            badge.addAttributes([.link: url, .accessibilitySpeechSpellOut: false], range: NSRange(location: 0, length: 1))
            result.replaceCharacters(in: range, with: badge)
            coordinator.badges[url] = Coordinator.Badge(attachment: attachment, normal: normal, highlighted: highlighted, range: .init(location: 0, length: 1))
        }
        result.enumerateAttribute(.link, in: NSRange(location: 0, length: result.length)) { value, range, _ in
            if let url = value as? URL { coordinator.badges[url]?.range = range }
        }
        coordinator.iconVersions = coordinator.iconURLs.reduce(into: [:]) { versions, url in
            if let image = icons[url] { versions[url] = ObjectIdentifier(image) }
        }
        coordinator.measuredSize = nil
        view.attributedText = result
        view.linkTextAttributes = [.foregroundColor: UIColor.suzentAdaptive(light: PresentationTokens.blue, dark: PresentationTokens.link_dark)]
        view.tintColor = .clear
        view.accessibilityLabel = String(parsed.characters)
    }
    func sizeThatFits(_ proposal: ProposedViewSize, uiView: UITextView, context: Context) -> CGSize? {
        guard let width = proposal.width else { return nil }
        if let cached = context.coordinator.measuredSize, cached.width == width { return cached }
        let measured = uiView.sizeThatFits(CGSize(width: width, height: .greatestFiniteMagnitude))
        context.coordinator.measuredSize = CGSize(width: width, height: measured.height)
        return context.coordinator.measuredSize
    }
    final class Coordinator: NSObject, UITextViewDelegate {
        struct BadgeKey: Hashable {
            let label: String
            let dark: Bool
            let selected: Bool
            let icon: ObjectIdentifier?
        }
        struct Badge {
            let attachment: NSTextAttachment
            let normal: UIImage
            let highlighted: UIImage
            var range: NSRange
        }
        var markdown: String?
        var parsed: AttributedString?
        var sources: [CitationSource] = []
        var dark = false
        var pointSize: CGFloat = 0
        var selectedURL: URL?
        var iconURLs: Set<String> = []
        var iconVersions: [String: ObjectIdentifier] = [:]
        var badges: [URL: Badge] = [:]
        var badgeImages: [BadgeKey: UIImage] = [:]
        var measuredSize: CGSize?
        var onOpen: (URL) -> Void
        init(onOpen: @escaping (URL) -> Void) { self.onOpen = onOpen }
        func textView(_ textView: UITextView, shouldInteractWith URL: URL, in characterRange: NSRange, interaction: UITextItemInteraction) -> Bool {
            if ["http", "https", "suzent-citation"].contains(URL.scheme) { onOpen(URL) }
            return false
        }
    }
}

@MainActor
private final class CitationContentCache {
    private var text: String?
    private var sources: [CitationSource] = []
    private var linked = ""

    func content(_ text: String, sources: [CitationSource]) -> String {
        if self.text != text || self.sources != sources {
            linked = markdownWithCitationLinks(text, sources: sources, badges: true)
            self.text = text
            self.sources = sources
        }
        return linked
    }
}

/// Stored per desktop session. Only parsed content is reused, never link
/// callbacks, rendered views or the current appearance.
@MainActor final class ChatMarkdownCache {
    private final class Entry {
        let content: MarkdownContent
        init(_ content: MarkdownContent) { self.content = content }
    }
    private let entries = NSCache<NSString, Entry>()

    init() {
        entries.countLimit = 48
        entries.totalCostLimit = 512 * 1024
    }

    func content(_ text: String) -> MarkdownContent {
        let key = text as NSString
        if let entry = entries.object(forKey: key) { return entry.content }
        let content = MarkdownContent(text)
        entries.setObject(Entry(content), forKey: key, cost: text.utf8.count)
        return content
    }

    func clear() { entries.removeAllObjects() }
}

private struct ChatMarkdownCacheKey: EnvironmentKey {
    static let defaultValue: ChatMarkdownCache? = nil
}

extension EnvironmentValues {
    var chatMarkdownCache: ChatMarkdownCache? {
        get { self[ChatMarkdownCacheKey.self] }
        set { self[ChatMarkdownCacheKey.self] = newValue }
    }
}

struct SuzentMarkdown: View {
    let text: String
    var citationSources: [CitationSource] = []
    var textSize: Double = PresentationTokens.typeChat
    /// Off where a long press should open a context menu instead of starting a text selection.
    var selectable = true
    @State private var pendingLink: URL?
    @StateObject private var icons = CitationIcons()
    @State private var contentCache = CitationContentCache()
    @Environment(\.chatMarkdownCache) private var markdownCache
    @ScaledMetric(relativeTo: .body) private var scale: Double = 100
    @ViewBuilder private var markdown: some View {
        let linked = contentCache.content(text, sources: citationSources)
        VStack(alignment: .leading, spacing: 12) {
            ForEach(Array(markdownPieces(linked).enumerated()), id: \.offset) { _, piece in
                switch piece {
                case .markdown(let part):
                    let rendered = Markdown(markdownCache?.content(part) ?? MarkdownContent(part)).markdownTheme(suzentMarkdownTheme)
                    if selectable { rendered.textSelection(.enabled) } else { rendered }
                case .inline(let part):
                    let paragraph = InlineCodeParagraph(text: part) { pendingLink = $0 }
                    if selectable { paragraph.textSelection(.enabled) } else { paragraph.textSelection(.disabled) }
                }
            }
        }
    }

    var body: some View {
        markdown
            .environment(\.openURL, OpenURLAction { url in
                guard ["http", "https", "suzent-citation"].contains(url.scheme?.lowercased()) else { return .discarded }
                pendingLink = url
                return .handled
            })
            .task(id: citationSources.compactMap(\.favicon)) { await icons.load(citationSources.compactMap(\.favicon)) }
            .sheet(isPresented: Binding(
                get: { pendingLink != nil },
                set: { if !$0 { pendingLink = nil } }
            )) {
                CitationSourcesSheet(sources: previewSources, icons: icons.images)
            }
    }

    private var previewSources: [CitationPreview] {
        guard let link = pendingLink else { return [] }
        if link.scheme == "suzent-citation" {
            return link.lastPathComponent.split(separator: ",").compactMap { id in
                citationSources.first(where: { $0.id == id }).map(CitationPreview.init)
            }
        }
        let source = citationSources.first { $0.url == link.absoluteString }
        return [CitationPreview(url: link, title: source?.title ?? link.host ?? link.absoluteString, snippet: source?.snippet ?? "", favicon: source?.favicon)]
    }

    private var suzentMarkdownTheme: Theme {
        Theme.gitHub
                // Chat-sized headings without rules under them, so a reply reads as a message rather than a document.
                .heading1 { configuration in
                    configuration.label.markdownTextStyle { FontWeight(.semibold); FontSize(.em(1.3)) }.markdownMargin(top: 8, bottom: 4)
                }
                .heading2 { configuration in
                    configuration.label.markdownTextStyle { FontWeight(.semibold); FontSize(.em(1.18)) }.markdownMargin(top: 8, bottom: 4)
                }
                .heading3 { configuration in
                    configuration.label.markdownTextStyle { FontWeight(.semibold); FontSize(.em(1.08)) }.markdownMargin(top: 6, bottom: 4)
                }
                // Desktop's table: zinc header, faint stripes and soft rules in a rounded frame, with roomier cells for touch.
                .table { configuration in
                    configuration.label
                        .markdownTableBorderStyle(.init(.insideBorders, color: Color.suzentTableBorder))
                        .markdownTableBackgroundStyle(.alternatingRows(Color.clear, Color.suzentTableStripe, header: Color.suzentTableHeader))
                        .clipShape(RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous).stroke(Color.suzentTableBorder, lineWidth: 1))
                        .markdownMargin(top: 0, bottom: 12)
                }
                .tableCell { configuration in
                    configuration.label
                        .markdownTextStyle {
                            FontSize(textSize * 0.9 * scale / 100)
                            if configuration.row == 0 { FontWeight(.semibold) }
                        }
                        .padding(.horizontal, 10).padding(.vertical, 7)
                }
                .paragraph { configuration in
                    if !citationSources.isEmpty && configuration.content.renderMarkdown().contains("suzent-citation://") {
                        CitationParagraph(markdown: configuration.content.renderMarkdown(), selectedURL: pendingLink, sources: citationSources, icons: icons.images) { pendingLink = $0 }
                    } else { configuration.label }
                }
                .text {
                    ForegroundColor(Color.suzentText)
                    BackgroundColor(.clear)
                    FontSize(textSize * scale / 100)
                }
                .code {
                    FontFamilyVariant(.monospaced)
                    FontWeight(.medium)
                    ForegroundColor(Color.suzentInlineCodeText)
                    BackgroundColor(Color.suzentInlineCodeBackground)
                }
                .link {
                    ForegroundColor(Color.suzentLink)
                }
                .codeBlock { configuration in
                    VStack(alignment: .leading, spacing: 0) {
                        Text(configuration.language?.uppercased() ?? "CODE")
                            .font(.system(.caption, design: .monospaced).weight(.semibold))
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(.horizontal, 12).padding(.vertical, 8)
                            .foregroundStyle(Color.suzentCodeSurfaceHeaderText)
                            .background(Color.suzentCodeSurfaceHeader)
                        Rectangle().fill(Color.suzentInlineCodeBorder).frame(height: 1)
                        // Long lines wrap rather than scroll sideways, so the whole block reads without panning.
                        configuration.label
                            .markdownTextStyle {
                                FontFamilyVariant(.monospaced)
                                FontSize(13 * scale / 100)
                                ForegroundColor(Color.suzentCodeSurfaceText)
                                BackgroundColor(.clear)
                            }
                            .relativeLineSpacing(.em(0.3))
                            .fixedSize(horizontal: false, vertical: true)
                            .padding(.horizontal, 14).padding(.vertical, 12)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(Color.suzentCodeSurface)
                    }.clipShape(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous).stroke(Color.suzentInlineCodeBorder, lineWidth: 1))
                        .markdownMargin(top: 8, bottom: 16)
                }
    }
}

/// How surfaces in the transcript act; set once by the conversation so every reply shares it.
struct SurfaceHandler {
    let interactive: (A2UISurface) -> Bool
    /// The user has written since this question form was asked.
    let answered: (A2UISurface) -> Bool
    /// Resolves to whether the action was delivered.
    let act: (A2UISurface, String, [String: JSONValue]) async -> Bool
}

private struct SurfaceHandlerKey: EnvironmentKey {
    nonisolated(unsafe) static let defaultValue: SurfaceHandler? = nil
}

extension EnvironmentValues {
    var surfaceHandler: SurfaceHandler? {
        get { self[SurfaceHandlerKey.self] }
        set { self[SurfaceHandlerKey.self] = newValue }
    }
}

let liveGrowthAnimation = Animation.easeOut(duration: 0.22)

/// Grows a live turn to each new height over a moment instead of in one frame, so what sits under the text
/// (the bot, the end of the list) glides down rather than dropping a line at a time.
struct SmoothGrowth: ViewModifier {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var height: CGFloat?

    func body(content: Content) -> some View {
        content.fixedSize(horizontal: false, vertical: true)
            .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { measured in
                if height == nil || reduceMotion { height = measured }
                else { withAnimation(liveGrowthAnimation) { height = measured } }
            }
            .frame(height: height, alignment: .top)
            .clipped()
    }
}

/// Streamed text as it should read: arrivals come in bursts, so the shown prefix glides toward the received text
/// instead, never more than about a quarter second behind it.
struct PacedText<Content: View>: View {
    let text: String
    let live: Bool
    @ViewBuilder let content: (String) -> Content
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var shown: Int?
    @State private var latest = Latest()

    private final class Latest { var text = ""; var live = false }

    init(text: String, live: Bool, @ViewBuilder content: @escaping (String) -> Content) {
        self.text = text
        self.live = live
        self.content = content
        // Opening a chat mid-reply shows what already arrived rather than typing it out again.
        _shown = State(initialValue: live && text.count < 80 ? 0 : nil)
    }

    var body: some View {
        latest.text = text
        latest.live = live
        let visible = reduceMotion ? nil : shown
        return content(visible.map { $0 >= text.count ? text : String(text.prefix($0)) } ?? text)
            .task(id: shown == nil) {
                guard !reduceMotion, shown != nil else { return }
                var carry = 0.0
                // About 30 updates a second: each one lays the markdown out again.
                while !Task.isCancelled {
                    try? await Task.sleep(for: .milliseconds(33))
                    let goal = latest.text.count
                    let current = min(shown ?? goal, goal)
                    let backlog = goal - current
                    if backlog <= 0 {
                        if !latest.live { shown = nil; return }
                        continue
                    }
                    carry += max(120, Double(backlog) / 0.25) / 30
                    let step = max(1, Int(carry))
                    carry -= Double(step)
                    let next = min(goal, current + step)
                    if next >= goal && !latest.live { shown = nil; return }
                    shown = next
                }
            }
    }
}

struct ActivityContent: View {
    @Environment(\.surfaceHandler) private var surfaceHandler
    let parts: [MessagePart]
    var live = false
    var citationSources: [CitationSource] = []
    var regent = false
    var showBot = false
    /// Regent's reply actions, opened by a long press on its bubbles like the user's own messages.
    var bubbleMenu: AnyView?
    var body: some View {
        let chunks = activityChunks(parts)
        VStack(alignment: .leading, spacing: 12) {
            ForEach(Array(chunks.enumerated()), id: \.offset) { index, chunk in
                if chunk.first?.type == "text" {
                    let markdown = PacedText(text: chunk.first?.text ?? "", live: live) { shown in
                        SuzentMarkdown(text: shown, citationSources: citationSources, selectable: bubbleMenu == nil)
                    }
                    if regent, let bubbleMenu {
                        markdown.frame(maxWidth: .infinity, alignment: .leading)
                            .contentShape(Rectangle())
                            .contentShape(.contextMenuPreview, Rectangle())
                            .contextMenu { bubbleMenu }
                    } else {
                        markdown.frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                else if chunk.first?.type == "incoming-message" { IncomingMessageRow(text: chunk.first?.text ?? "", citationSources: citationSources) }
                else if chunk.first?.type == "a2ui", let surface = chunk.first?.surface {
                    SurfaceView(surface: surface, interactive: surfaceHandler?.interactive(surface) ?? false,
                                answered: surfaceHandler?.answered(surface) ?? false) { action, context in
                        await surfaceHandler?.act(surface, action, context) ?? false
                    }
                }
                else { ActivityRail(parts: chunk, live: live, current: index == chunks.count - 1, expansionKey: railChunkKey(chunk, index: index), showBot: showBot) }
            }
        }
    }
}

struct ApprovalCards: View {
    let model: MobileModel
    private var canDecide: Bool { model.device?.permissions.approveTools == true }
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            ForEach(model.pendingApprovals) { request in ApprovalCard(model: model, request: request, canDecide: canDecide) }
            if !canDecide {
                Text("Approve on desktop, or pair again with tool approval access.").suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
            } else if model.pendingApprovals.count > 1 {
                Text("Choose for each pending tool to continue.").suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
            }
        }
    }
}

/// One pending tool call: what it is, what it will run with, and the choices, laid out like the tool step it becomes.
private struct ApprovalCard: View {
    let model: MobileModel
    let request: ApprovalRequest
    let canDecide: Bool
    @State private var showAll = false
    @State private var choices = 0
    @State private var allowed = false
    private var input: ToolInput? { toolPreview(name: request.toolName, args: request.args, output: "").input }
    private var title: String {
        let name = canonicalActivityTool(request.toolName).replacingOccurrences(of: "_", with: " ").trimmingCharacters(in: .whitespaces)
        return name.isEmpty ? request.toolName : name.prefix(1).uppercased() + name.dropFirst()
    }

    var body: some View {
        let input = input
        let main = input.map(\.main) ?? request.args.trimmingCharacters(in: .whitespacesAndNewlines)
        let fields = input?.fields ?? []
        let long = main.count > 160 || main.split(separator: "\n", omittingEmptySubsequences: false).count > 4 || fields.count > 3
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 10) {
                Image("Tools/\(activityToolIcon(request.toolName))").resizable().renderingMode(.template).frame(width: 18, height: 18)
                    .foregroundStyle(.black).frame(width: 28, height: 28)
                    .background(Color.suzentYellow, in: RoundedRectangle(cornerRadius: 6, style: .continuous))
                    .accessibilityHidden(true)
                Text(title).suzentFont(PresentationTokens.typeControl, weight: .semibold).lineLimit(1)
                Spacer(minLength: 0)
            }
            // Only the details and the reason scroll, in whatever height is left: the tool's name above and the choices below always stay in view.
            ViewThatFits(in: .vertical) {
                scrolling(input, long: long)
                ScrollView { scrolling(input, long: long) }
            }
            if canDecide && !request.actions.isEmpty {
                // Allow sits last, under the thumb; choices with long ACP labels stack instead of squeezing.
                let actions = request.actions.filter { $0.behavior != "allow" } + request.actions.filter { $0.behavior == "allow" }
                if actions.count <= 2 && actions.allSatisfy({ ($0.label ?? "").count <= 16 }) {
                    HStack(spacing: 8) { ForEach(actions) { choiceButton($0) } }
                } else {
                    VStack(spacing: 6) { ForEach(actions) { choiceButton($0) } }
                }
            }
        // Framed like the composer below it: a light line and soft corners, no offset shadow.
        }.padding(12).background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
            .suzentFeedback(trigger: choices) { _, _ in allowed ? .success : .warning }
    }

    // A long reason scrolls with the details; held outside, it took the height and left the command a clipped sliver.
    @ViewBuilder private func scrolling(_ input: ToolInput?, long: Bool) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            details(input)
            if long || input != nil {
                // An inline link flush with the details: a 32pt minimum height left it floating in its own band.
                Button(showAll ? String(localized: "Show less") : String(localized: "Show all")) { showAll.toggle() }
                    .suzentFont(PresentationTokens.typeLabel, weight: .semibold).foregroundStyle(Color.suzentLink)
                    .buttonStyle(.plain).padding(.vertical, 2).contentShape(Rectangle())
            }
            if !request.reason.isEmpty {
                HStack(spacing: 8) {
                    Rectangle().fill(Color.suzentYellow).frame(width: 3)
                    Text(request.reason).suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
                }.fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    @ViewBuilder private func details(_ input: ToolInput?) -> some View {
        let main = input.map(\.main) ?? request.args.trimmingCharacters(in: .whitespacesAndNewlines)
        let code = input?.code ?? true
        let fields = input?.fields ?? []
        VStack(alignment: .leading, spacing: 10) {
            if !main.isEmpty {
                if code {
                    Text(main).suzentFont(PresentationTokens.typeMeta, design: .monospaced).textSelection(.enabled).lineLimit(showAll ? nil : 4)
                        .frame(maxWidth: .infinity, alignment: .leading).padding(8)
                        .background(Color.suzentText.opacity(0.05), in: RoundedRectangle(cornerRadius: 6, style: .continuous))
                } else {
                    Text(main).suzentFont(PresentationTokens.typeLabel).textSelection(.enabled).lineLimit(showAll ? nil : 4)
                }
            }
            ForEach(showAll ? fields : Array(fields.prefix(3)), id: \.self) { field in
                HStack(alignment: .top, spacing: 10) {
                    Text(field.label).foregroundStyle(Color.suzentMuted).lineLimit(1).frame(width: 84, alignment: .leading)
                    Text(field.value).lineLimit(showAll ? nil : 2)
                }.suzentFont(PresentationTokens.typeMeta)
            }
            if case .diff(let lines, let more)? = approvalChange(name: request.toolName, args: request.args) {
                let shown = showAll ? lines : Array(lines.prefix(8))
                ScrollView(.horizontal) {
                    VStack(alignment: .leading, spacing: 0) {
                        ForEach(Array(shown.enumerated()), id: \.offset) { _, line in
                            Text("\(String(line.kind)) \(line.text)").suzentFont(PresentationTokens.typeMeta, design: .monospaced)
                                .foregroundStyle(line.kind == " " ? Color.suzentMuted : Color.suzentText)
                                .padding(.horizontal, 8)
                                .background(line.kind == "+" ? Color.green.opacity(0.14) : line.kind == "-" ? Color.suzentDanger.opacity(0.14) : .clear)
                        }
                        let hidden = lines.count - shown.count + more
                        if hidden > 0 {
                            Text(String(format: String(localized: "%d more"), hidden)).suzentFont(PresentationTokens.typeMeta)
                                .foregroundStyle(Color.suzentMuted).padding(.horizontal, 8)
                        }
                    }.padding(.vertical, 6)
                }.frame(maxWidth: .infinity, alignment: .leading)
                    .background(Color.suzentText.opacity(0.05), in: RoundedRectangle(cornerRadius: 6, style: .continuous))
            }
            // The summary above trims long values; everything being authorised stays one tap away, untrimmed.
            if showAll && input != nil {
                VStack(alignment: .leading, spacing: 4) {
                    Text(String(localized: "Input").uppercased()).font(.system(size: 10, weight: .semibold)).foregroundStyle(Color.suzentMuted)
                    Text(request.args).suzentFont(PresentationTokens.typeMeta, design: .monospaced).textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading).padding(8)
                        .background(Color.suzentText.opacity(0.05), in: RoundedRectangle(cornerRadius: 6, style: .continuous))
                }
            }
        }
    }

    private func choiceButton(_ action: ApprovalAction) -> some View {
        Button {
            allowed = action.behavior == "allow"
            choices += 1
            Task { await model.chooseApproval(request, action: action) }
        } label: {
            let allow = action.behavior == "allow"
            HStack(spacing: 6) {
                if model.approvalChoices[request.id] == action.id {
                    if model.approvalBusy { ProgressView().controlSize(.small).tint(allow ? Color.suzentBackground : Color.suzentText) }
                    else { Image(systemName: "checkmark").font(.footnote.bold()) }
                }
                Text(action.label.flatMap { $0.isEmpty ? nil : $0 } ?? (allow ? String(localized: "Allow once") : String(localized: "Reject")))
                    .lineLimit(2)
            }.suzentFont(PresentationTokens.typeControl, weight: .semibold)
                .foregroundStyle(allow ? Color.suzentBackground : Color.suzentText)
                .padding(.horizontal, 12).padding(.vertical, 8).frame(maxWidth: .infinity, minHeight: 40)
                .background(allow ? Color.suzentText : Color.suzentSurface,
                            in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(allow ? Color.clear : Color.suzentLine, lineWidth: 1))
                .contentShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
        // The tapped choice stays lit with a spinner while it is sent; the others step back.
        }.buttonStyle(.plain)
            .opacity(model.checkingApprovals || model.approvalBusy && model.approvalChoices[request.id] != action.id ? PresentationTokens.disabledAlpha : 1)
            .disabled(model.approvalBusy || model.checkingApprovals)
    }
}


struct GreetingCube: View {
    let engaged: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.colorScheme) private var colorScheme
    @State private var started = Date()
    @State private var orbits = GreetingOrbitState()
    @State private var clock = FrameClock()

    /// When the orbits were last stepped; kept out of view state so stepping inside a draw never invalidates the view.
    private final class FrameClock { var last: Date? }

    var body: some View {
        let dark = colorScheme == .dark
        TimelineView(.animation(minimumInterval: 1.0 / 60, paused: reduceMotion || scenePhase != .active)) { timeline in
            Canvas { context, size in
                if reduceMotion {
                    orbits.settle(engaged: engaged)
                } else {
                    let dt = clock.last.map { min(max(timeline.date.timeIntervalSince($0), 0), 0.05) } ?? 0
                    clock.last = timeline.date
                    orbits.step(engaged: engaged, dt: dt)
                }
                context.scaleBy(x: size.width / 160, y: size.height / 160)
                let ink: UInt32 = dark ? PresentationTokens.text_dark : PresentationTokens.black
                let marks = GreetingCubeScene.frame(seconds: timeline.date.timeIntervalSince(started), engaged: engaged,
                                                    reduced: reduceMotion, inkColor: ink, dark: dark, orbits: orbits)
                for mark in marks {
                    var path = Path()
                    for (index, point) in mark.points.enumerated() {
                        let position = CGPoint(x: point.x, y: point.y)
                        if index == 0 { path.move(to: position) } else { path.addLine(to: position) }
                    }
                    if !mark.open && mark.points.count > 2 { path.closeSubpath() }
                    let color = Color(presentation: mark.color).opacity(mark.alpha)
                    if mark.stroke {
                        context.stroke(path, with: .color(color), style: StrokeStyle(lineWidth: mark.width, lineCap: .round, lineJoin: .round))
                    } else if let to = mark.gradientTo {
                        let bounds = path.boundingRect
                        context.fill(path, with: .linearGradient(Gradient(colors: [color, Color(presentation: to).opacity(mark.alpha)]),
                                                                 startPoint: bounds.origin, endPoint: CGPoint(x: bounds.maxX, y: bounds.maxY)))
                    } else {
                        context.fill(path, with: .color(color))
                    }
                }
            }
        }
        // Desktop halo: a faint glow behind the cube that brightens while engaged.
        .background {
            GeometryReader { proxy in
                let radius = min(proxy.size.width, proxy.size.height) * 0.5
                RadialGradient(colors: [dark ? .white.opacity(0.07) : .black.opacity(0.055), .clear],
                               center: UnitPoint(x: 0.5, y: 0.45), startRadius: 0, endRadius: radius * (engaged ? 1.08 : 1))
                    .opacity(engaged ? 1 : 0.6)
                    .animation(.easeInOut(duration: 0.6), value: engaged)
            }
        }
        .accessibilityHidden(true)
    }
}

/// Dims what is pressed, nothing more: for controls whose own shape already says they can be tapped.
struct SuzentPressStyle: ButtonStyle {
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.opacity(!enabled ? PresentationTokens.disabledAlpha : configuration.isPressed ? 0.82 : 1)
    }
}

struct SuzentSelectionTrigger: View {
    let value: String
    var prefix: String? = nil
    let action: () -> Void
    var body: some View {
        Button(action: action) {
            HStack(spacing: 8) {
                if let prefix { Text(prefix).foregroundStyle(Color.suzentMuted).lineLimit(1) }
                Text(value).lineLimit(1).truncationMode(.middle)
                Image(systemName: "chevron.down").font(.system(size: 12, weight: .semibold))
            }.suzentFont(PresentationTokens.typeControl, weight: .semibold)
                .padding(.horizontal, 16).padding(.vertical, 8).frame(minHeight: 40)
                .foregroundStyle(Color.suzentText)
                .background(Color.suzentSelection, in: Capsule())
                .contentShape(Capsule())
        }.buttonStyle(SuzentPressStyle())
    }
}

/// Picker content for a bottom sheet: a plain title row over a hairline, a yellow check on the chosen row, 48 minimum rows.
struct SuzentSelectionPanel: View {
    let title: String
    let options: [(id: String, title: String)]
    let selected: String
    var modelPicker: Bool = false
    var defaultModel: String? = nil
    var starredModels: Set<String> = []
    var canManageModels = false
    var modelsBusy = false
    var modelsError: String? = nil
    var refreshModels: (() -> Void)? = nil
    var toggleStar: ((String) -> Void)? = nil
    @AppStorage("suzent.modelPicker.collapsedGroups") private var collapsedJSON = "[]"
    let dismiss: () -> Void
    let choose: (String) -> Void
    @State private var query = ""
    @AccessibilityFocusState private var titleFocused: Bool

    private var groups: [(title: String, options: [(id: String, title: String)])] {
        let search = query.trimmingCharacters(in: .whitespacesAndNewlines)
        let filtered = options.filter { $0.id.isEmpty || search.isEmpty || $0.title.localizedCaseInsensitiveContains(search) }
        guard modelPicker else { return [(title: "", options: filtered)] }
        let defaults = filtered.filter { $0.id.isEmpty }
        let models = Dictionary(grouping: filtered.filter { !$0.id.isEmpty }) { option in
            option.id.firstIndex(of: "/").map { String(option.id[..<$0]) } ?? String(localized: "Models")
        }
        let favorites = filtered.filter { starredModels.contains($0.id) }
        return [(title: "", options: defaults)]
            + (favorites.isEmpty ? [] : [(title: String(localized: "★ Favorites"), options: favorites)])
            + models.keys.sorted().map { (title: $0, options: models[$0] ?? []) }
    }

    private var collapsedGroups: Set<String> {
        Set((try? JSONDecoder().decode([String].self, from: Data(collapsedJSON.utf8))) ?? [])
    }

    private func toggleGroup(_ title: String) {
        guard query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        var collapsed = collapsedGroups
        if !collapsed.insert(title).inserted { collapsed.remove(title) }
        if let data = try? JSONEncoder().encode(collapsed.sorted()) { collapsedJSON = String(decoding: data, as: UTF8.self) }
    }
    var body: some View {
        VStack(spacing: 0) {
            SuzentDetailHeader(dismiss: dismiss) {
                Text(title).suzentFont(18, weight: .bold).lineLimit(2)
                    .accessibilityAddTraits(.isHeader).accessibilityFocused($titleFocused)
            }
            if modelPicker {
                VStack(alignment: .leading, spacing: 12) {
                    Text("Applies to your next message in this conversation.").suzentFont(13).foregroundStyle(Color.suzentMuted)
                    if let modelsError {
                        HStack {
                            Text(modelsError).suzentFont(13).foregroundStyle(.red)
                            Button("Try again") { refreshModels?() }.disabled(modelsBusy)
                        }
                    }
                    TextField(String(localized: "Search models"), text: $query)
                        .autocorrectionDisabled().textInputAutocapitalization(.never)
                        .padding(.horizontal, 14).frame(minHeight: 48)
                        .overlay(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous).stroke(Color.suzentLine, lineWidth: 1))
                }.padding(.horizontal, 20).padding(.vertical, 12)
            }
            ScrollView {
                LazyVStack(spacing: 0) {
                    if modelPicker && groups.allSatisfy({ $0.options.allSatisfy { $0.id.isEmpty } }) {
                        Text("No matching models").foregroundStyle(.secondary).padding(16)
                    }
                    ForEach(groups, id: \.title) { group in
                        if !group.title.isEmpty {
                            Button { toggleGroup(group.title) } label: {
                                HStack(spacing: 12) {
                                    Image(systemName: !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !collapsedGroups.contains(group.title) ? "chevron.down" : "chevron.right")
                                        .font(.system(size: 12, weight: .semibold)).foregroundStyle(Color.suzentMuted).frame(width: 14)
                                    Text(group.title).suzentFont(13, weight: .semibold, design: .monospaced)
                                    Spacer()
                                    Text("\(group.options.count)").suzentFont(13)
                                }.padding(16).frame(minHeight: 48).contentShape(Rectangle())
                            }.buttonStyle(.plain)
                                .accessibilityValue(!query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !collapsedGroups.contains(group.title) ? String(localized: "Expanded") : String(localized: "Collapsed"))
                        }
                        if group.title.isEmpty || !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !collapsedGroups.contains(group.title) {
                            ForEach(group.options, id: \.id) { option in
                                HStack(spacing: 0) {
                                    Button { choose(option.id); dismiss() } label: {
                                        HStack(spacing: 12) {
                                            VStack(alignment: .leading, spacing: 4) {
                                                Text(modelPicker && !option.id.isEmpty && option.title.contains("/") ? String(option.title.split(separator: "/", maxSplits: 1, omittingEmptySubsequences: false)[1]) : option.title)
                                                    .suzentFont(15, weight: option.id == selected ? .semibold : .regular).multilineTextAlignment(.leading)
                                                if modelPicker && option.id.isEmpty, let defaultModel {
                                                    Text(defaultModel).suzentFont(13).foregroundStyle(Color.suzentMuted).multilineTextAlignment(.leading)
                                                }
                                            }
                                            Spacer(minLength: 8)
                                            if option.id == selected {
                                                Image(systemName: "checkmark").font(.system(size: 11, weight: .bold)).foregroundStyle(.black)
                                                    .frame(width: 18, height: 18)
                                                    .background(Color.suzentYellow, in: RoundedRectangle(cornerRadius: MobileRadius.badge, style: .continuous))
                                            }
                                        }.padding(16).frame(maxWidth: .infinity, minHeight: 48, alignment: .leading)
                                            .contentShape(Rectangle())
                                    }.buttonStyle(.plain).accessibilityAddTraits(option.id == selected ? .isSelected : [])
                                    if modelPicker && !option.id.isEmpty && canManageModels {
                                        Button { toggleStar?(option.id) } label: {
                                            Image(systemName: starredModels.contains(option.id) ? "star.fill" : "star").frame(width: 48, height: 48)
                                        }.buttonStyle(.plain).disabled(modelsBusy)
                                            .accessibilityLabel(starredModels.contains(option.id) ? String(localized: "Remove favorite") : String(localized: "Add favorite"))
                                            .accessibilityValue(option.title)
                                    }
                                }.foregroundStyle(Color.suzentText)
                                Rectangle().fill(Color.suzentLine).frame(height: 1).padding(.horizontal, 20)
                            }
                        }
                    }
                }
            }
        }.background(Color.suzentSurface)
            .onAppear { titleFocused = true }
            // A long model list opens at its full height, so scrolling it never also resizes the sheet.
            .presentationDetents(modelPicker ? [.large] : [.medium, .large])
            .presentationDragIndicator(.visible)
            .presentationCornerRadius(MobileRadius.sheet)
            .presentationBackground(Color.suzentSurface)
    }
}


struct SuzentLogoMark: View {
    var eyeOffset: CGSize = .zero
    var blink: Double = 1
    var body: some View {
        Canvas { context, size in
            context.scaleBy(x: size.width / 24, y: size.height / 24)
            for (index, rect) in SuzentLogoGeometry.rectangles.enumerated() {
                let eye = index > 0
                let height = rect[3] * (eye ? blink : 1)
                let bounds = CGRect(x: rect[0] + (eye ? eyeOffset.width : 0),
                                    y: rect[1] + (eye ? eyeOffset.height + (rect[3] - height) / 2 : 0),
                                    width: rect[2], height: height)
                context.fill(Path(roundedRect: bounds, cornerRadius: min(rect[4], height / 2)), with: .color(eye ? .white : .black))
            }
        }.accessibilityLabel("Suzent")
    }
}


struct ReconnectIndicator: View {
    let active: Bool
    var stage: Int = 0
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @State private var began = Date()
    @State private var stageFloat: Double = 0
    @State private var waveAmp: Double = 10

    private func drawNode(
        _ context: inout GraphicsContext, cx: Double, cy: Double, boxSize: Double,
        gaze: Double, eyeY: Double, blink: Double, tiltDeg: Double, liftPx: Double,
        hollow: Bool, ink: Color, surface: Color
    ) {
        var ctx = context
        let pivot = CGPoint(x: cx, y: cy + liftPx + boxSize * 0.32)
        ctx.translateBy(x: pivot.x, y: pivot.y)
        ctx.rotate(by: .degrees(tiltDeg))
        ctx.translateBy(x: -pivot.x, y: -pivot.y)

        let s = boxSize / 24.0
        let x0 = cx - boxSize / 2.0
        let y0 = cy + liftPx - boxSize / 2.0
        let bodyRect = CGRect(x: x0, y: y0, width: 24 * s, height: 24 * s)
        let bodyPath = Path(roundedRect: bodyRect, cornerRadius: 4.2 * s)
        ctx.fill(bodyPath, with: .color(hollow ? surface : ink))
        if hollow {
            ctx.stroke(bodyPath, with: .color(ink), lineWidth: 1.6 * s)
        }
        for index in 1..<SuzentLogoGeometry.rectangles.count {
            let rect = SuzentLogoGeometry.rectangles[index]
            let eh = max(0.35, rect[3] * blink)
            let ew = rect[2] * (1.0 + (1.0 - blink) * 0.12)
            let ex = x0 + (rect[0] + gaze - (ew - rect[2]) / 2.0) * s
            let ey = y0 + (rect[1] + eyeY + (rect[3] - eh) / 2.0) * s
            let eyeRect = CGRect(x: ex, y: ey, width: ew * s, height: eh * s)
            let eyePath = Path(roundedRect: eyeRect, cornerRadius: min(rect[4], eh / 2.0) * s)
            ctx.fill(eyePath, with: .color(hollow ? ink : surface))
        }
    }

    var body: some View {
        let animated = active && !reduceMotion && scenePhase == .active
        let ink = Color.suzentText
        let surface = Color.suzentSurface
        let subtle = Color.suzentMuted.opacity(0.22)
        let yellow = Color.suzentYellow
        TimelineView(.animation(minimumInterval: 1.0 / 30, paused: !animated)) { timeline in
            let t = animated ? timeline.date.timeIntervalSince(began) : 0
            let blinkPeriod = stage == 2 ? 1.2 : 2.7
            let bc = t.truncatingRemainder(dividingBy: blinkPeriod)
            let blink: Double = {
                guard animated else { return 1 }
                if bc < 0.14 { return 1 - 0.88 * sin((bc / 0.14) * .pi) }
                if stage == 2, bc >= 0.22, bc < 0.36 { return 1 - 0.88 * sin(((bc - 0.22) / 0.14) * .pi) }
                return 1
            }()
            let floatWave = animated ? sin(t * 3.4) : 0
            let lLift = animated ? (stage == 3 ? -abs(sin(t * 6.0)) * 7.0 : floatWave * 2.5) : 0
            let rLift = animated && stage >= 2 ? -floatWave * 2.5 : 0
            let lTilt = animated ? (stage == 0 ? sin(t * 2.5) * 4.5 : (stage == 1 ? -4.0 : 0)) : 0
            let rTilt = animated && stage >= 2 ? sin(t * 2.5) * -3.0 : 0
            let eyeY: Double = stage == 1 ? -0.9 : (stage == 3 ? -0.35 : 0)

            Canvas { context, size in
                let cy = size.height / 2.0 - 10.0
                let leftX = 48.0
                let rightX = size.width - 48.0
                let span = rightX - leftX
                let freq = stage == 1 ? 2.5 : 1.5
                let phaseSpeed = stage == 3 ? -7.5 : 5.2

                // 1. Dual silk sine waves
                for w in 0...1 {
                    var path = Path()
                    let steps = 56
                    for i in 0...steps {
                        let u = Double(i) / Double(steps)
                        let x = leftX + u * span
                        let env = sin(u * .pi)
                        let yOff = (1.0 - u) * lLift * 0.4 + u * rLift * 0.4
                        let y = cy + yOff + sin(u * .pi * 2.0 * freq - t * phaseSpeed + Double(w) * .pi) * waveAmp * env
                        if i == 0 { path.move(to: CGPoint(x: x, y: y)) }
                        else { path.addLine(to: CGPoint(x: x, y: y)) }
                    }
                    context.stroke(path, with: .color(ink.opacity(w == 0 ? 0.88 : 0.20)), lineWidth: w == 0 ? 1.8 : 1.2)
                }

                // 2. Flowing energy beads
                if animated {
                    let beadCount = stage >= 2 ? 3 : 2
                    for b in 0..<beadCount {
                        var u = (t * (stage == 3 ? 0.95 : 0.58) + Double(b) / Double(beadCount)).truncatingRemainder(dividingBy: 1.0)
                        if u < 0 { u += 1.0 }
                        if stage == 3 { u = 1.0 - u }
                        let x = leftX + u * span
                        let env = sin(u * .pi)
                        let yOff = (1.0 - u) * lLift * 0.4 + u * rLift * 0.4
                        let y = cy + yOff + sin(u * .pi * 2.0 * freq - t * phaseSpeed) * waveAmp * env
                        let r = 3.8
                        let beadRect = CGRect(x: x - r, y: y - r, width: r * 2, height: r * 2)
                        let beadPath = Path(ellipseIn: beadRect)
                        context.fill(beadPath, with: .color(yellow))
                        context.stroke(beadPath, with: .color(ink), lineWidth: 1.4)
                    }
                }

                // 3. Left & Right Nodes
                drawNode(&context, cx: leftX, cy: cy, boxSize: 44, gaze: 1.25, eyeY: eyeY, blink: blink,
                         tiltDeg: lTilt, liftPx: lLift, hollow: false, ink: ink, surface: surface)
                drawNode(&context, cx: rightX, cy: cy, boxSize: 44, gaze: stage >= 2 ? -1.25 : 0, eyeY: 0,
                         blink: stage >= 2 ? blink : 1, tiltDeg: rTilt, liftPx: rLift, hollow: stage < 2, ink: ink, surface: surface)

                // Direct and relay probes share the connection stage.
                if active {
                    let pillY = size.height - 10.0
                    let gap = 5.0
                    let baseW = 8.0
                    let activeW = 24.0
                    let h = 4.5
                    var widths = [Double](repeating: 0, count: 3)
                    var factors = [Double](repeating: 0, count: 3)
                    var totalW = gap * 2.0
                    for i in 0..<3 {
                        let dist = abs(max(0, stageFloat - 1) - Double(i))
                        let af = max(0, min(1, 1.0 - dist))
                        let s = af * af * (3.0 - 2.0 * af)
                        let w = baseW + (activeW - baseW) * s
                        widths[i] = w; factors[i] = s; totalW += w
                    }
                    var px = (size.width - totalW) / 2.0
                    for i in 0..<3 {
                        let w = widths[i]
                        let s = factors[i]
                        let done = Double(i) < max(0, stageFloat - 1) - 0.1
                        let fill: Color = s > 0.5 ? yellow : (done ? ink : subtle)
                        let rect = CGRect(x: px, y: pillY - h / 2.0, width: w, height: h)
                        let pillPath = Path(roundedRect: rect, cornerRadius: h / 2.0)
                        context.fill(pillPath, with: .color(fill))
                        context.stroke(pillPath, with: .color(ink), lineWidth: 1.0)
                        px += w + gap
                    }
                }
            }
        }.frame(width: 260, height: 136)
            .accessibilityElement(children: .ignore).accessibilityLabel("Suzent")
            .onAppear {
                stageFloat = Double(stage)
                waveAmp = stage == 0 ? 10 : (stage == 1 ? 14 : (stage == 2 ? 1.4 : 4))
            }
            .onChange(of: stage) { _, next in
                let targetAmp: Double = next == 0 ? 10 : (next == 1 ? 14 : (next == 2 ? 1.4 : 4))
                if reduceMotion {
                    stageFloat = Double(next)
                    waveAmp = targetAmp
                } else {
                    withAnimation(.spring(response: 0.42, dampingFraction: 0.72)) {
                        stageFloat = Double(next)
                        waveAmp = targetAmp
                    }
                }
            }
            .onChange(of: active) { _, active in if active { began = Date() } }
            .onChange(of: scenePhase) { _, phase in if phase == .active { began = Date() } }
    }
}

struct StreamingPulse: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 20, paused: reduceMotion || scenePhase != .active)) { timeline in
            let phase = timeline.date.timeIntervalSinceReferenceDate * 4
            HStack(spacing: 3) {
                ForEach(0..<3) { index in
                    Rectangle().fill(Color.suzentText)
                        .frame(width: 4, height: 4)
                        .opacity(reduceMotion ? 0.7 : 0.3 + 0.7 * (sin(phase - Double(index) * 0.8) + 1) / 2)
                }
            }.frame(width: 18, height: 12)
        }.accessibilityHidden(true)
    }
}

struct AssemblyBadge: View {
    let thinking: Bool
    var parts: [MessagePart] = []
    var streaming = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.scenePhase) private var scenePhase
    @State private var started = Date()

    var body: some View {
        if thinking {
            TimelineView(.animation(minimumInterval: 1.0 / 60, paused: reduceMotion || scenePhase != .active)) { timeline in
                Canvas { context, size in
                    let scale = min(size.width / 320, size.height / 108)
                    context.translateBy(x: (size.width - 320 * scale) / 2, y: (size.height - 108 * scale) / 2)
                    context.scaleBy(x: scale, y: scale)
                    for mark in AssemblyScene.frame(
                        seconds: timeline.date.timeIntervalSince(started),
                        reduced: reduceMotion,
                        dark: colorScheme == .dark
                    ) {
                        var path = Path()
                        for (index, point) in mark.points.enumerated() {
                            let position = CGPoint(x: point.x, y: point.y)
                            if index == 0 { path.move(to: position) } else { path.addLine(to: position) }
                        }
                        if mark.points.count > 2 { path.closeSubpath() }
                        let shading = GraphicsContext.Shading.color(Color(presentation: mark.color).opacity(mark.alpha))
                        if mark.stroke {
                            context.stroke(path, with: shading, style: StrokeStyle(lineWidth: mark.width, lineCap: .square, lineJoin: .miter))
                        } else {
                            context.fill(path, with: shading)
                        }
                    }
                }
            }.frame(maxWidth: 320).frame(height: 108)
                .background(Color.suzentSurface)
                .clipShape(RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous).stroke(Color.suzentLine, lineWidth: 1))
                .accessibilityElement(children: .ignore).accessibilityLabel("Suzent")
        } else { RobotBadge(parts: parts, streaming: streaming) }
    }
}

/// Desktop's Suzent bot, drawn from the shared scene core. Pauses when motion is reduced or the app is backgrounded.
struct RobotBadge: View {
    let parts: [MessagePart]
    let streaming: Bool
    var body: some View { SuzentBotBadge(parts: parts, streaming: streaming) }
}

private struct ChatContentFrameKey: PreferenceKey {
    static var defaultValue: CGRect { .zero }
    static func reduce(value: inout CGRect, nextValue: () -> CGRect) { value = nextValue() }
}

// Scroll measurements drive imperative scrolling, not rendered content. Keeping
// them unobserved avoids rebuilding the message list on every scroll frame.
private final class ChatScrollTracking {
    var following = true
    var dragging = false
    var contentFrame = CGRect.zero
    var axis = SwipeAxisLock()
}

private extension View {
    /// Opens at the bottom, but keeps the top fixed when content resizes so a toggled disclosure
    /// grows and shrinks below its header instead of pulling the transcript after it.
    @ViewBuilder func chatScrollAnchor(startsAtBottom: Bool) -> some View {
        if #available(iOS 18, *) {
            defaultScrollAnchor(startsAtBottom ? .bottom : .top, for: .initialOffset)
                .defaultScrollAnchor(.top, for: .sizeChanges)
        } else {
            defaultScrollAnchor(startsAtBottom ? .bottom : .top)
        }
    }
}

struct FollowingChatScrollView<Content: View>: View {
    let openedVersion: Int
    let sentVersion: Int
    let startsAtBottom: Bool
    /// Follow height growth only while a reply streams; a disclosure the user toggles must stay where they tapped.
    var live = false
    var prependedVersion = 0
    var prependedAnchorID: String? = nil
    var onReachTop: (() -> Void)? = nil
    let dismissKeyboard: () -> Void
    @ViewBuilder let content: () -> Content
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var tracking = ChatScrollTracking()

    var body: some View {
        GeometryReader { viewport in
            ScrollViewReader { reader in
                ScrollView {
                    content()
                        .background(GeometryReader { geometry in
                            Color.clear.preference(key: ChatContentFrameKey.self,
                                                   value: geometry.frame(in: .named("chat-viewport")))
                        })
                }
                .coordinateSpace(name: "chat-viewport")
                .contentShape(Rectangle())
                .scrollDismissesKeyboard(.interactively)
                .chatScrollAnchor(startsAtBottom: startsAtBottom)
                .simultaneousGesture(TapGesture().onEnded(dismissKeyboard))
                .simultaneousGesture(DragGesture(minimumDistance: SwipeAxisLock.minTravel)
                    .onChanged { value in
                        // A horizontal-dominant drag is a back swipe or row action, not the reader leaving the tail.
                        let axis = tracking.axis.update(dx: value.translation.width, dy: value.translation.height)
                        if axis == .vertical {
                            tracking.dragging = true
                            tracking.following = false
                        }
                    }
                    .onEnded { _ in
                        let vertical = tracking.axis.axis == .vertical
                        tracking.axis.reset()
                        tracking.dragging = false
                        if vertical {
                            tracking.following = tracking.contentFrame.maxY <= viewport.size.height + 2
                        }
                    })
                .onPreferenceChange(ChatContentFrameKey.self) { frame in
                    let heightChanged = abs(frame.height - tracking.contentFrame.height) > 0.5
                    tracking.contentFrame = frame
                    if !tracking.following && !tracking.dragging && frame.maxY <= viewport.size.height + 2 {
                        tracking.following = true
                    }
                    // Scroll only after layout adds height, never for each received token.
                    if heightChanged && live && tracking.following && !tracking.dragging && startsAtBottom {
                        // Glides with the live turn's own growth, so the text slides up rather than jumping a line.
                        withAnimation(reduceMotion ? nil : liveGrowthAnimation) { reader.scrollTo("bottom", anchor: .bottom) }
                    }
                    if !tracking.following && frame.minY >= -120 {
                        onReachTop?()
                    }
                }
                .onChange(of: prependedVersion) { _, _ in
                    if let anchor = prependedAnchorID {
                        reader.scrollTo(anchor, anchor: .top)
                    }
                }
                .onChange(of: viewport.size.height) { _, _ in
                    if tracking.following && !tracking.dragging && startsAtBottom { reader.scrollTo("bottom", anchor: .bottom) }
                }
                .onChange(of: openedVersion) { _, _ in
                    tracking.following = true
                    reader.scrollTo("bottom", anchor: .bottom)
                }
                .onChange(of: sentVersion) { _, _ in
                    tracking.following = true
                    withAnimation(reduceMotion ? nil : .easeOut(duration: 0.12)) {
                        reader.scrollTo("bottom", anchor: .bottom)
                    }
                }
            }
        }
    }
}

/// A chat's "working now" mark: robot heads ride a belt through a scan line and come out yellow, done.
/// It loops without a seam and holds one frame under reduced motion.
struct RunningMark: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 30, paused: reduceMotion || scenePhase != .active)) { context in
            let frame = conveyorFrame(seconds: reduceMotion ? 0 : context.date.timeIntervalSinceReferenceDate)
            Canvas { canvas, size in
                canvas.scaleBy(x: size.width / Conveyor.width, y: size.height / Conveyor.height)
                draw(frame, in: &canvas)
            }
        }
        .frame(width: 56, height: 28)
        .accessibilityElement().accessibilityLabel(Text("Running"))
    }

    private func draw(_ frame: ConveyorFrame, in canvas: inout GraphicsContext) {
        let yellow = Color.suzentYellow
        canvas.clip(to: Path(CGRect(x: 0, y: 0, width: Conveyor.width, height: Conveyor.height)))
        canvas.fill(Path(CGRect(x: Conveyor.scanX - 1.4, y: 1, width: 2.8, height: Conveyor.beltY - 1.5)), with: .color(yellow.opacity(0.28)))
        canvas.stroke(Path { $0.move(to: CGPoint(x: Conveyor.scanX, y: 1)); $0.addLine(to: CGPoint(x: Conveyor.scanX, y: Conveyor.beltY)) },
                      with: .color(yellow), lineWidth: 0.9)
        canvas.stroke(Path { $0.move(to: CGPoint(x: 0, y: Conveyor.beltY)); $0.addLine(to: CGPoint(x: Conveyor.width, y: Conveyor.beltY)) },
                      with: .color(Color.suzentMuted), lineWidth: 0.9)
        var ticks = Path()
        for index in -1...9 {
            let x = frame.beltOffset + Double(index) * Conveyor.tickSpacing
            ticks.move(to: CGPoint(x: x, y: Conveyor.beltY + 0.8)); ticks.addLine(to: CGPoint(x: x - 1.4, y: Conveyor.beltY + 2.3))
        }
        canvas.stroke(ticks, with: .color(Color.suzentMuted), lineWidth: 0.6)
        for x in frame.cubes {
            head(at: x, done: false, in: &canvas)
            var scanned = canvas
            scanned.clip(to: Path(CGRect(x: Conveyor.scanX, y: 0, width: Conveyor.width, height: Conveyor.height)))
            head(at: x, done: true, in: &scanned)
        }
    }

    /// The logo head on the 24-unit grid, waiting (squinting, plain, muted outline) or done (eyes open, yellow).
    private func head(at x: Double, done: Bool, in canvas: inout GraphicsContext) {
        let unit = Conveyor.cube / 24
        let body = Path(roundedRect: CGRect(x: x, y: Conveyor.cubeTop, width: Conveyor.cube, height: Conveyor.cube), cornerRadius: 4.2 * unit)
        canvas.fill(body, with: .color(done ? Color.suzentYellow : Color.suzentSurface))
        if !done { canvas.stroke(body, with: .color(Color.suzentMuted), lineWidth: 0.6) }
        let height = done ? 5.0 : 1.25
        for eye in SuzentLogoGeometry.rectangles.dropFirst() {
            let rect = CGRect(x: x + eye[0] * unit, y: Conveyor.cubeTop + (eye[1] + (5 - height) / 2) * unit, width: eye[2] * unit, height: height * unit)
            canvas.fill(Path(roundedRect: rect, cornerRadius: min(eye[4], height / 2) * unit), with: .color(done ? Color.black : Color.suzentText))
        }
    }
}
