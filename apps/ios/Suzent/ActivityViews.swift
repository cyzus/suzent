import SwiftUI
import SuzentCore

private struct RailChoicesKey: EnvironmentKey {
    static let defaultValue: RailChoices? = nil
}

private struct RailScopeKey: EnvironmentKey {
    static let defaultValue = ""
}

private struct RailSheetKey: EnvironmentKey {
    static let defaultValue: RailSheetState? = nil
}

/// Fetches the whole call behind a shortened history entry.
struct ToolDetailLoader {
    let load: @MainActor (String) async -> ToolDetail?
}

private struct ToolDetailLoaderKey: EnvironmentKey {
    static let defaultValue: ToolDetailLoader? = nil
}

struct RailSheetTarget: Identifiable, Equatable {
    let key: String
    var parts: [MessagePart]
    var live: Bool
    var current: Bool
    var id: String { key }
}

/// The open sheet follows its rail's parts while that rail is on screen, so a live turn keeps streaming into it.
@MainActor @Observable final class RailSheetState {
    var target: RailSheetTarget?

    func open(_ target: RailSheetTarget) { self.target = target }
    func refresh(key: String, parts: [MessagePart], live: Bool, current: Bool) {
        guard var shown = target, shown.key == key, shown.parts != parts || shown.live != live || shown.current != current else { return }
        shown.parts = parts; shown.live = live; shown.current = current
        target = shown
    }
}

extension EnvironmentValues {
    var railChoices: RailChoices? {
        get { self[RailChoicesKey.self] }
        set { self[RailChoicesKey.self] = newValue }
    }

    var railScope: String {
        get { self[RailScopeKey.self] }
        set { self[RailScopeKey.self] = newValue }
    }

    /// Opens a rail's steps in a sheet; without one, the rail expands in place.
    var railSheet: RailSheetState? {
        get { self[RailSheetKey.self] }
        set { self[RailSheetKey.self] = newValue }
    }

    var toolDetails: ToolDetailLoader? {
        get { self[ToolDetailLoaderKey.self] }
        set { self[ToolDetailLoaderKey.self] = newValue }
    }
}

private func activityToneColor(_ tone: ActivityTone) -> Color {
    switch tone {
    case .idle: return .suzentMuted
    case .streaming: return .suzentText
    case .waiting: return .orange
    case .failed: return .suzentDanger
    }
}

private let activityDisclosureAnimation = Animation.spring(duration: 0.3, bounce: 0)

/// Animates a disclosure's real height and clips its content, like Compose's expandVertically. Inserting
/// and removing views instead let removed content fade over siblings that were already sliding up.
private struct ActivityReveal<Content: View>: View {
    let expanded: Bool
    /// Shown open from its first frame at its natural height, as when a finished live turn becomes the saved reply.
    var opensInPlace = false
    @ViewBuilder let content: () -> Content
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var height: CGFloat = 0
    @State private var rendered = false

    var body: some View {
        VStack(spacing: 0) {
            if rendered || expanded {
                content().fixedSize(horizontal: false, vertical: true)
                    .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { measured in
                        // The first measurement after opening arrives outside the toggle's transaction.
                        if expanded && height == 0 && !reduceMotion && !opensInPlace { withAnimation(activityDisclosureAnimation) { height = measured } }
                        else { height = measured }
                    }
            }
        }
        .frame(height: expanded ? (opensInPlace && height == 0 ? nil : height) : 0, alignment: .top)
        .clipped()
        .opacity(expanded ? 1 : 0)
        .accessibilityHidden(!expanded)
        .task(id: expanded) {
            if expanded { rendered = true }
            else {
                if !reduceMotion { try? await Task.sleep(for: .milliseconds(300)) }
                guard !Task.isCancelled else { return }
                rendered = false
            }
        }
    }
}

struct ActivityTurn: View {
    let parts: [MessagePart]
    var live = false
    var regent = false
    var compact = false
    var workedSeconds: Int?
    var citationSources: [CitationSource] = []
    var bubbleMenu: AnyView?
    /// A reply that just finished streaming arrives open, as the live turn looked, and then folds its work away.
    var foldOnAppear = false
    /// Shown at the end of the work's line, for a reply with nothing below it to carry a footer.
    var timestamp: String?
    @State private var expandedChoice: Bool?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.railSheet) private var railSheet
    @Environment(\.railChoices) private var railChoices
    @Environment(\.railScope) private var railScope
    private var folding: Bool { foldOnAppear && !reduceMotion && !live }
    private var expanded: Bool { expandedChoice ?? folding }

    var body: some View {
        let start = activityFinalStart(parts)
        // Regent's bubbles and surfaces stay visible when the work above them folds away.
        let work = Array(parts.prefix(start)).filter { $0.regentBubble != true && $0.type != "a2ui" && $0.type != "incoming-message" }
        let persistent = Array(parts.prefix(start)).filter { $0.regentBubble == true || $0.type == "a2ui" || $0.type == "incoming-message" }
        let pending = work.contains { $0.state == "approval-requested" && ($0.output ?? "").isEmpty }
        let placement = botPlacement(parts, live: live, latest: !compact, regent: regent)
        let showDisclosure = !live && !work.isEmpty
        // Work that is one run of steps with no words between them opens straight into its steps.
        let chunks = activityChunks(work)
        let singleRail = chunks.count == 1 && !["text", "a2ui", "incoming-message"].contains(chunks[0].first?.type ?? "") ? chunks[0] : nil
        VStack(alignment: .leading, spacing: 10) {
            if placement == .assembly {
                AssemblyBadge(thinking: true).transition(.opacity.combined(with: .scale(scale: 0.96, anchor: .topLeading)))
            }
            if live {
                ActivityContent(parts: parts, live: true, citationSources: citationSources, regent: regent, showBot: placement == .rail)
                let liveMedia = mediaItems(parts)
                if !liveMedia.isEmpty { MediaGallery(items: liveMedia) }
            }
            else {
                // Each gap lives inside what it leads to, so a collapsed reveal or an empty reply adds no spacing.
                VStack(alignment: .leading, spacing: 0) {
                    if showDisclosure {
                        HStack(spacing: 8) {
                            Button {
                                if let railSheet, let singleRail, !pending {
                                    let key = railChunkKey(singleRail, index: 0)
                                    railSheet.open(RailSheetTarget(key: railChoices != nil && !railScope.isEmpty ? "\(railScope):\(key)" : key,
                                                                   parts: singleRail, live: false, current: true))
                                } else {
                                    withAnimation(reduceMotion ? nil : activityDisclosureAnimation) { expandedChoice = !expanded }
                                }
                            } label: {
                                HStack(spacing: 5) {
                                    Text(workedSeconds.map { String(localized: "Worked for \(activityDuration($0))") } ?? String(localized: "Activity"))
                                    if expanded || pending { Image(systemName: "chevron.down") }
                                }.suzentFont(PresentationTokens.typeMeta, design: .monospaced).foregroundStyle(Color.suzentMuted)
                                    .frame(minHeight: 44).contentShape(Rectangle())
                            }.buttonStyle(.plain).accessibilityValue(expanded || pending ? Text("Expanded") : Text("Collapsed"))
                            if let timestamp {
                                Spacer(minLength: 0)
                                Text(suzentParseDate(timestamp)?.suzentStamp ?? timestamp).suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted).lineLimit(1)
                            }
                        }
                    }
                    ActivityReveal(expanded: expanded || pending, opensInPlace: folding) {
                        ActivityContent(parts: work, citationSources: citationSources, regent: regent, showBot: placement == .rail).padding(.top, 10)
                    }
                    let media = mediaItems(parts)
                    if !media.isEmpty { MediaGallery(items: media).padding(.top, showDisclosure ? 10 : 0) }
                    let reply = persistent + Array(parts.dropFirst(start))
                    if !reply.isEmpty {
                        ActivityContent(parts: reply, citationSources: citationSources, regent: regent, bubbleMenu: bubbleMenu)
                            .padding(.top, showDisclosure || !media.isEmpty ? 10 : 0)
                    }
                }
            }
            if live && placement == .footer {
                SuzentBotBadge(parts: parts, streaming: true, toolOverride: "write_file", size: 40).frame(minHeight: 40)
                    .transition(.opacity.combined(with: .scale(scale: 0.96, anchor: .topLeading)))
            }
            let sent = sentMediaItems(parts)
            if !sent.isEmpty { SentFilesSection(items: sent) }
        }.frame(maxWidth: .infinity, alignment: .leading)
            .animation(reduceMotion ? nil : .easeInOut(duration: 0.3), value: placement)
            .onChange(of: live) { old, new in if old && !new { expandedChoice = false } }
            .task {
                guard folding, expandedChoice == nil else { return }
                try? await Task.sleep(for: .milliseconds(60))
                withAnimation(activityDisclosureAnimation) { expandedChoice = false }
            }
    }
}

struct ActivityRail: View {
    let parts: [MessagePart]
    let live: Bool
    let current: Bool
    var expansionKey = ""
    var showBot = false
    @State private var localChoice: Bool?
    @Environment(\.railChoices) private var railChoices
    @Environment(\.railScope) private var railScope
    @Environment(\.railSheet) private var railSheet
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    private var sheetKey: String { storedKey.isEmpty ? expansionKey : storedKey }
    private var storedKey: String { railChoices != nil && !railScope.isEmpty ? "\(railScope):\(expansionKey)" : "" }
    private var choice: Bool? {
        // Read the local choice even when the store already has one, so a later tap still refreshes the row.
        let local = localChoice
        if !storedKey.isEmpty, let stored = railChoices?.choice(storedKey) { return stored }
        return local
    }
    private var waiting: Bool { parts.contains { $0.state == "approval-requested" && ($0.output ?? "").isEmpty } }
    // With a sheet the rail stays one line showing the latest step; approvals have their own cards.
    private var expanded: Bool { railSheet == nil && railExpanded(choice: choice, live: live, current: current, waiting: waiting) }
    private var running: Bool { live && current && parts.contains { $0.state == "running" || $0.type == "reasoning" } }
    private var accent: Color { activityToneColor(activityHeaderTone(parts, live: live, current: current)) }
    /// Desktop's collapsed current header: a running tool's surface, or the soft sweep before any tool.
    private var headerSurface: String? {
        guard live, current, !expanded, !waiting, parts.last?.type != "reasoning" else { return nil }
        if let tool = parts.last(where: { $0.type == "tool" && $0.state == "running" && ($0.output ?? "").isEmpty }) { return activityRunningSurface(tool.toolName ?? "") }
        return parts.contains { $0.type == "tool" } ? nil : "generic"
    }
    private var headerOverlaySurface: String? { headerSurface.flatMap { runningSurfaceIsRowOverlay($0) ? $0 : nil } }
    private var headerSlotSurface: String? { headerSurface.flatMap { runningSurfaceIsRowOverlay($0) ? nil : $0 } }
    private var isFileSummary: Bool {
        running && !expanded && !waiting && parts.last.map { $0.type == "tool" && activityToolIsFilePath($0) } == true
    }
    private var totals: String { railTotals(parts, live: live) }
    private var summary: String {
        if waiting { return String(localized: "Approval required") }
        if !running || expanded { return totals.isEmpty ? String(localized: "Reasoning") : totals }
        guard let latest = parts.last else { return String(localized: "Activity") }
        return latest.type == "reasoning" ? String(localized: "Thinking") : activityToolLabel(latest)
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button {
                if let railSheet { railSheet.open(RailSheetTarget(key: sheetKey, parts: parts, live: live, current: current)); return }
                let next = !expanded
                if !storedKey.isEmpty { railChoices?.set(storedKey, expanded: next) }
                withAnimation(reduceMotion ? nil : activityDisclosureAnimation) { localChoice = next }
            } label: {
                HStack(spacing: 8) {
                    if showBot && current && (!expanded || waiting) {
                        SuzentBotBadge(parts: parts, streaming: live)
                    } else if !expanded && parts.last?.type != "reasoning", let tool = parts.last(where: { $0.type == "tool" }) {
                        ActivityToolIcon(part: tool, running: running && tool.state == "running", color: accent).frame(width: 20, height: 20)
                    }
                    // Desktop's collapsed header carries a streaming thought on the word itself.
                    if running && !expanded && !waiting && parts.last?.type == "reasoning" {
                        ThinkingLabel(text: summary).layoutPriority(1)
                    } else {
                        Text(summary).lineLimit(1).truncationMode(isFileSummary ? .middle : .tail).layoutPriority(1)
                    }
                    if let slotKind = headerSlotSurface {
                        RunningSurfaceSlot(kind: slotKind)
                    } else {
                        Spacer(minLength: 0)
                    }
                    Text("\(activityStepCount(parts)) steps").suzentFont(PresentationTokens.typeSidebarSection, design: .monospaced).fixedSize()
                    Image(systemName: "chevron.right").font(.system(size: 10, weight: .semibold)).rotationEffect(.degrees(expanded ? 90 : 0))
                }.suzentFont(PresentationTokens.typeLabel, weight: .medium).foregroundStyle(accent)
                    .padding(.horizontal, 2).frame(minHeight: 44).contentShape(Rectangle())
                    .background { RunningSurface(kind: headerOverlaySurface) }
            }.buttonStyle(.plain).accessibilityValue(expanded ? Text("Expanded") : Text("Collapsed"))
                .overlay(alignment: .bottom) { Rectangle().fill(Color.suzentText.opacity(0.1)).frame(height: 1) }
                .onChange(of: storedKey) { _, _ in localChoice = nil }
                .onChange(of: parts) { _, next in railSheet?.refresh(key: sheetKey, parts: next, live: live, current: current) }
                .onChange(of: live) { _, next in railSheet?.refresh(key: sheetKey, parts: parts, live: next, current: current) }
            ActivityReveal(expanded: expanded) {
                VStack(spacing: 0) {
                    let rows = activityRows(parts)
                    ForEach(Array(rows.enumerated()), id: \.offset) { index, part in
                        ToolActivityBlock(part: part, live: live, first: index == 0, last: index == rows.count - 1, current: current)
                    }
                }.padding(.top, 4).padding(.bottom, 4)
            }
        }
    }
}

struct ToolActivityBlock: View {
    let part: MessagePart
    let live: Bool
    var first = true
    var last = true
    var current = true
    @State private var expanded = false
    @State private var detail: ToolDetail?
    @State private var loadingDetail = false
    @Environment(\.toolDetails) private var toolDetails
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    private var shortened: Bool { part.truncated == true }
    private var failed: Bool { activityFailed(part) }
    private var pending: Bool { part.state == "approval-requested" && (part.output ?? "").isEmpty }
    private var active: Bool { !failed && !pending && live && current && (part.state == "running" || (last && part.type == "reasoning")) }
    private var color: Color { activityToneColor(activityItemTone(failed: failed, pending: pending, active: active)) }
    private var surface: String? { part.type == "tool" && active && (part.output ?? "").isEmpty ? activityRunningSurface(part.toolName ?? "") : nil }
    private var overlaySurface: String? { surface.flatMap { runningSurfaceIsRowOverlay($0) ? $0 : nil } }
    private var slotSurface: String? { surface.flatMap { runningSurfaceIsRowOverlay($0) ? nil : $0 } }
    private var status: String { failed ? String(localized: "Failed") : pending ? String(localized: "Approval required") : active ? String(localized: "Running") : String(localized: "Completed") }
    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Color.clear.frame(width: 10)
            VStack(alignment: .leading, spacing: 0) {
                Button {
                    withAnimation(reduceMotion ? nil : activityDisclosureAnimation) { expanded.toggle() }
                } label: {
                    HStack(spacing: 8) {
                        ActivityToolIcon(part: part, running: active, color: color).frame(width: 18, height: 18)
                        VStack(alignment: .leading, spacing: 3) {
                            // Desktop names a thought "Thinking" while it streams and "Thought" once it lands.
                            if part.type == "reasoning" && active {
                                ThinkingLabel(text: String(localized: "Thinking")).suzentFont(PresentationTokens.typeLabel).foregroundStyle(Color.suzentText)
                            } else {
                                Text(part.type == "reasoning" ? String(localized: "Thought") : canonicalActivityTool(part.toolName ?? "").replacingOccurrences(of: "_", with: " "))
                                    .suzentFont(PresentationTokens.typeLabel).foregroundStyle(Color.suzentMuted).lineLimit(1)
                            }
                            if part.type == "tool" {
                                Text(activityToolLabel(part)).suzentFont(PresentationTokens.typeSidebarSection, design: .monospaced)
                                    .foregroundStyle(Color.suzentMuted).lineLimit(1)
                                    .truncationMode(activityToolIsFilePath(part) ? .middle : .tail)
                            }
                        }.layoutPriority(1)
                        if let slotKind = slotSurface {
                            RunningSurfaceSlot(kind: slotKind)
                        } else {
                            Spacer(minLength: 0)
                        }
                        if active || pending || failed {
                            Text(status).suzentFont(9, weight: .medium).foregroundStyle(color).lineLimit(1).fixedSize()
                        }
                        Image(systemName: "chevron.right").font(.system(size: 9)).rotationEffect(.degrees(expanded ? 90 : 0)).foregroundStyle(Color.suzentMuted)
                    }.padding(.horizontal, 8).frame(minHeight: 46).contentShape(Rectangle())
                        .background { RunningSurface(kind: overlaySurface) }
                        .overlay {
                            if surface != nil {
                                RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous)
                                    .strokeBorder(Color.suzentLine, lineWidth: 1)
                            }
                        }
                }.buttonStyle(.plain).accessibilityValue(Text(status))
                if !expanded && failed {
                    Text(String(activityDetail(part.output, output: true).prefix(180))).suzentFont(PresentationTokens.typeMeta, design: .monospaced)
                        .foregroundStyle(Color.suzentDanger).lineLimit(2).padding(.horizontal, 8).padding(.bottom, 8)
                }
                ActivityReveal(expanded: expanded) {
                    VStack(alignment: .leading, spacing: 12) {
                        if loadingDetail {
                            Text("Loading the full output…").suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
                        } else if shortened && detail?.truncated != false {
                            Text("Shortened on the phone; the desktop has the full output.").suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
                        }
                        if part.type == "tool" {
                            let args = detail?.args ?? part.args ?? ""
                            let output = detail?.output ?? part.output ?? ""
                            ToolPreviewView(preview: toolPreview(name: part.toolName ?? "", args: args, output: output), rawArgs: args, rawOutput: output)
                        }
                        ActivityDetailView(title: "Reasoning", value: part.text ?? "", code: false)
                    }.padding(.leading, 8).padding(.vertical, 8).frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }.fixedSize(horizontal: false, vertical: true)
            .task(id: expanded) {
                guard expanded, shortened, detail == nil, let toolDetails, let id = part.toolCallId, !id.isEmpty else { return }
                loadingDetail = true
                detail = await toolDetails.load(id)
                loadingDetail = false
            }
            // Drawn over the block's real height so neighbouring rows join into one rail through the dot.
            .background(alignment: .topLeading) {
                GeometryReader { proxy in
                    let center: CGFloat = 23
                    Path { path in
                        if !first { path.move(to: CGPoint(x: 5, y: 0)); path.addLine(to: CGPoint(x: 5, y: center)) }
                        if !last { path.move(to: CGPoint(x: 5, y: center)); path.addLine(to: CGPoint(x: 5, y: proxy.size.height)) }
                    }.stroke(Color.suzentText.opacity(0.13), lineWidth: 1)
                    // Desktop's activity-rail-dot-pulse: fades to .45 and shrinks to .88 and back.
                    TimelineView(.animation(minimumInterval: 1.0 / 30, paused: !active || reduceMotion)) { timeline in
                        let pulse = active && !reduceMotion ? keyframe(cycle(timeline.date.timeIntervalSinceReferenceDate, 1.2), [0, 0.5, 1], [1, 0, 1], .easeInOut) : 1
                        Circle().fill(color.opacity((active || pending || failed ? 1 : 0.35) * (0.45 + 0.55 * pulse))).frame(width: 6, height: 6)
                            .scaleEffect(0.88 + 0.12 * pulse)
                            .position(x: 5, y: center)
                    }
                }.accessibilityHidden(true)
            }
    }
}

private struct ToolSectionLabel: View {
    let title: LocalizedStringKey
    let copy: String
    var body: some View {
        HStack {
            Text(title).suzentFont(PresentationTokens.typeSidebarSection, weight: .semibold).textCase(.uppercase).foregroundStyle(Color.suzentMuted)
            Spacer()
            if !copy.isEmpty {
                Button { UIPasteboard.general.string = copy } label: { Image(systemName: "doc.on.doc").font(.system(size: 11)).frame(width: 44, height: 30) }
                    .buttonStyle(.plain).accessibilityLabel("Copy activity details")
            }
        }
    }
}

private func toolStatusText(_ status: ToolStatus) -> String {
    switch status {
    case .exit(let code): String(format: String(localized: "exit %d"), code)
    case .lines(let start, let end, let total): String(format: String(localized: "Lines %d–%d of %d"), start, end, total)
    case .matches(let count, let files?): String(format: String(localized: "%d matches in %d files"), count, files)
    case .matches(let count, nil): String(format: String(localized: "%d matches"), count)
    case .results(let count): String(format: String(localized: "%d results"), count)
    case .fileChange(true, let added, _): String(format: String(localized: "New file · +%d"), added)
    case .fileChange(false, let added, let removed): "+\(added) −\(removed)"
    case .agent(let status): status.replacingOccurrences(of: "_", with: " ")
    case .error(let code): code.replacingOccurrences(of: "_", with: " ").lowercased()
    }
}

/// A tool's input and result in the shape the call has: a command, a diff, a list of matches or links, or plain text.
private struct ToolPreviewView: View {
    let preview: ToolPreview
    let rawArgs: String
    let rawOutput: String
    @Environment(\.openURL) private var openURL
    private let codeBackground = Color.suzentText.opacity(0.05)

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let input = preview.input {
                VStack(alignment: .leading, spacing: 6) {
                    ToolSectionLabel(title: "Input", copy: rawArgs)
                    if !input.main.isEmpty {
                        if input.code {
                            ScrollView { Text(input.main).suzentFont(PresentationTokens.typeMeta, design: .monospaced).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading) }
                                .frame(maxHeight: 160).padding(8).background(codeBackground)
                        } else {
                            Text(input.main).suzentFont(PresentationTokens.typeLabel, weight: .medium).lineLimit(4).textSelection(.enabled)
                        }
                    }
                    ForEach(input.fields, id: \.self) { field in
                        HStack(alignment: .top, spacing: 10) {
                            Text(field.label).foregroundStyle(Color.suzentMuted).lineLimit(1).frame(width: 84, alignment: .leading)
                            Text(field.value).lineLimit(2)
                        }.suzentFont(PresentationTokens.typeMeta)
                    }
                }
            }
            if preview.status != nil || preview.body != nil {
                VStack(alignment: .leading, spacing: 6) {
                    ToolSectionLabel(title: "Output", copy: rawOutput)
                    if let status = preview.status {
                        Text(toolStatusText(status)).suzentFont(PresentationTokens.typeMeta, design: .monospaced)
                            .foregroundStyle(preview.failed ? Color.suzentDanger : Color.suzentMuted)
                    }
                    switch preview.body {
                    case .code(let text):
                        ScrollView {
                            Text(String(text.prefix(12000))).suzentFont(PresentationTokens.typeMeta, design: .monospaced).textSelection(.enabled)
                                .foregroundStyle(preview.failed ? Color.suzentDanger : Color.suzentText).frame(maxWidth: .infinity, alignment: .leading)
                        }.frame(maxHeight: 220).padding(8).background(codeBackground)
                    case .prose(let text):
                        ScrollView { SuzentMarkdown(text: String(text.prefix(12000)), textSize: PresentationTokens.typeLabel) }.frame(maxHeight: 220)
                    case .diff(let lines, let more):
                        ScrollView([.horizontal, .vertical]) {
                            VStack(alignment: .leading, spacing: 0) {
                                ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                                    Text("\(String(line.kind)) \(line.text)").suzentFont(PresentationTokens.typeMeta, design: .monospaced)
                                        .foregroundStyle(line.kind == " " ? Color.suzentMuted : Color.suzentText)
                                        .padding(.horizontal, 4)
                                        .background(line.kind == "+" ? Color.green.opacity(0.14) : line.kind == "-" ? Color.suzentDanger.opacity(0.14) : .clear)
                                }
                                if more > 0 { Text(String(format: String(localized: "%d more"), more)).suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted) }
                            }
                        }.frame(maxHeight: 260)
                    case .items(let items, let more):
                        VStack(alignment: .leading, spacing: 6) {
                            ForEach(items, id: \.self) { item in
                                VStack(alignment: .leading, spacing: 1) {
                                    Text(item.title).suzentFont(PresentationTokens.typeMeta, design: item.url.isEmpty ? .monospaced : .default)
                                        .foregroundStyle(item.url.isEmpty ? Color.suzentText : Color.suzentLink).lineLimit(2)
                                    if !item.detail.isEmpty { Text(item.detail).suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted).lineLimit(2) }
                                }
                                .contentShape(Rectangle())
                                .onTapGesture { if item.url.hasPrefix("http"), let url = URL(string: item.url) { openURL(url) } }
                            }
                            if more > 0 { Text(String(format: String(localized: "%d more"), more)).suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted) }
                        }
                    case nil: EmptyView()
                    }
                }
            }
        }
    }
}

private struct ActivityDetailView: View {
    let title: LocalizedStringKey
    let value: String
    let code: Bool
    @State private var showAll = false
    var body: some View {
        if !value.isEmpty {
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Text(title).suzentFont(PresentationTokens.typeSidebarSection, weight: .semibold).textCase(.uppercase).foregroundStyle(Color.suzentMuted)
                    Spacer()
                    Button { UIPasteboard.general.string = value } label: { Image(systemName: "doc.on.doc").font(.system(size: 11)).frame(width: 44, height: 30) }
                        .buttonStyle(.plain).accessibilityLabel("Copy activity details")
                }
                let visible = showAll ? value : String(value.prefix(12000))
                ScrollView(code ? [.horizontal, .vertical] : [.vertical]) {
                    if code { Text(visible).suzentFont(PresentationTokens.typeMeta, design: .monospaced).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading) }
                    else { SuzentMarkdown(text: visible, textSize: PresentationTokens.typeLabel) }
                }.frame(maxHeight: 220)
                if value.count > 12000 && !showAll { Button("Show full details") { showAll = true }.font(.caption) }
            }
        }
    }
}

/// Desktop's ToolGroupIcon: the tool's Heroicon, moving while it runs; reasoning keeps its sparkles.
struct ActivityToolIcon: View {
    let part: MessagePart
    let running: Bool
    let color: Color
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    private var approval: String? {
        if part.state == "approval-requested" && (part.output ?? "").isEmpty { return "pending" }
        return ["denied", "rejected"].contains(part.state ?? "") ? "denied" : nil
    }
    private var animation: String {
        part.type == "tool" ? activityToolAnimation(part.toolName ?? "", approval: approval, running: running, hasOutput: !(part.output ?? "").isEmpty) : "none"
    }
    var body: some View {
        if part.type != "tool" {
            Image(systemName: "sparkles").font(.system(size: 14)).foregroundStyle(color).accessibilityHidden(true)
        } else {
            if animation != "none" {
                SharedToolGlyph(tool: part.toolName ?? "", animation: animation, color: color)
            } else {
                Image("Tools/\(activityToolIcon(part.toolName ?? "", approval: approval))").resizable().renderingMode(.template)
                    .foregroundStyle(color).accessibilityHidden(true)
            }
        }
    }
}

private func drawRunningMarks(_ marks: [SuzentCore.RunningMark], in context: inout GraphicsContext, ink: Color) {
    for mark in marks {
        switch mark {
        case let .rect(x, y, width, height, alpha, radius):
            context.fill(Path(roundedRect: CGRect(x: x, y: y, width: width, height: height), cornerRadius: radius), with: .color(ink.opacity(alpha)))
        case let .frame(x, y, width, height, alpha, lineWidth, radius):
            let inset = lineWidth / 2
            context.stroke(Path(roundedRect: CGRect(x: x + inset, y: y + inset, width: width - lineWidth, height: height - lineWidth), cornerRadius: radius),
                           with: .color(ink.opacity(alpha)), lineWidth: lineWidth)
        case let .dot(x, y, radius, alpha):
            context.fill(Path(ellipseIn: CGRect(x: x - radius, y: y - radius, width: radius * 2, height: radius * 2)), with: .color(ink.opacity(alpha)))
        case let .ring(x, y, radius, alpha, lineWidth):
            context.stroke(Path(ellipseIn: CGRect(x: x - radius, y: y - radius, width: radius * 2, height: radius * 2)), with: .color(ink.opacity(alpha)), lineWidth: lineWidth)
        case let .line(x1, y1, x2, y2, alpha, width, dashed):
            var path = Path()
            path.move(to: CGPoint(x: x1, y: y1))
            path.addLine(to: CGPoint(x: x2, y: y2))
            context.stroke(path, with: .color(ink.opacity(alpha)), style: StrokeStyle(lineWidth: width, lineCap: .round, dash: dashed ? [2, 3] : []))
        case let .band(x, y, width, height, stops, alphas):
            let gradient = Gradient(stops: zip(stops, alphas).map { .init(color: ink.opacity($1), location: $0) })
            context.fill(Path(CGRect(x: x, y: y, width: width, height: height)),
                         with: .linearGradient(gradient, startPoint: CGPoint(x: x, y: 0), endPoint: CGPoint(x: x + width, y: 0)))
        }
    }
}

/// Desktop's row-wide running surface (`generic` sweep / `browser` bottom bar), timed from when it started.
struct RunningSurface: View {
    let kind: String?
    @State private var start = Date()
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        Group {
            if let kind { scene(kind) }
        }
        .onChange(of: kind) { _, _ in start = Date() }
    }

    private func scene(_ kind: String) -> some View {
        TimelineView(.animation(minimumInterval: 1.0 / 30, paused: reduceMotion || scenePhase != .active)) { timeline in
            Canvas { context, size in
                let elapsed = reduceMotion ? 1.2 : timeline.date.timeIntervalSince(start)
                drawRunningMarks(runningScene(kind, elapsed: elapsed, width: size.width, height: size.height), in: &context, ink: Color.suzentText)
            }
        }
        .clipped()
        .accessibilityHidden(true)
    }
}

/// In-flow running tool sketch slot: claims remaining row width (up to 180pt) and hides below 64pt so text never overlaps.
struct RunningSurfaceSlot: View {
    let kind: String
    @State private var start = Date()
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 30, paused: reduceMotion || scenePhase != .active)) { timeline in
            Canvas { context, size in
                let availWidth = Double(size.width)
                let slotWidth = min(availWidth, RunningSurfaceLayout.maxSlotWidth)
                guard slotWidth >= RunningSurfaceLayout.minSlotWidth else { return }
                let elapsed = reduceMotion ? 1.2 : timeline.date.timeIntervalSince(start)
                var shifted = context
                shifted.translateBy(x: CGFloat(availWidth - slotWidth), y: 0)
                drawRunningMarks(runningScene(kind, elapsed: elapsed, width: slotWidth, height: Double(size.height), inSlot: true), in: &shifted, ink: Color.suzentText)
            }
        }
        .frame(minWidth: 0, maxWidth: .infinity)
        .frame(height: 24)
        .clipped()
        .allowsHitTesting(false)
        .accessibilityHidden(true)
        .onChange(of: kind) { _, _ in start = Date() }
    }
}

/// Desktop's reasoning-thinking-label: a pale notch sweeping across the word while an ink bar wipes over it.
/// Ink is the surrounding foreground style, so callers colour it the way they colour plain text.
struct ThinkingLabel: View {
    let text: String
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        if reduceMotion {
            Text(text).lineLimit(1).truncationMode(.tail)
        } else {
            TimelineView(.animation(minimumInterval: 1.0 / 30, paused: scenePhase != .active)) { timeline in
                let frame = thinkingLabelFrame(seconds: timeline.date.timeIntervalSinceReferenceDate)
                // The sweep image is four words wide; background-position p puts its left edge at -3p of the word.
                let start = -3 * frame.sweep
                Text(text).lineLimit(1).truncationMode(.tail)
                    .hidden()
                    .overlay {
                        Rectangle().foregroundStyle(.foreground)
                            .mask(Text(text).lineLimit(1).truncationMode(.tail))
                            .mask(LinearGradient(stops: [.init(color: .black, location: 0), .init(color: .black, location: 0.4),
                                                         .init(color: .black.opacity(0.15), location: 0.47), .init(color: .black.opacity(0.15), location: 0.53),
                                                         .init(color: .black, location: 0.6), .init(color: .black, location: 1)],
                                                 startPoint: UnitPoint(x: start, y: 0.5), endPoint: UnitPoint(x: start + 4, y: 0.5)))
                    }
                    .overlay {
                        GeometryReader { proxy in
                            Rectangle().foregroundStyle(.foreground)
                                .frame(width: proxy.size.width * (frame.barEnd - frame.barStart), height: proxy.size.height * 1.3)
                                .offset(x: proxy.size.width * frame.barStart, y: -proxy.size.height * 0.15)
                        }
                    }
            }
        }
    }
}

private func railTotals(_ parts: [MessagePart], live: Bool) -> String {
    activitySummary(parts, live: live).map { entry in
        let format: String
        switch entry.kind {
        case "running": format = String(localized: "In progress: %d")
        case "commands": format = String(localized: "Commands run: %d")
        case "read": format = String(localized: "Files read: %d")
        case "changed": format = String(localized: "Files modified: %d")
        case "searches": format = String(localized: "Searches: %d")
        case "web": format = String(localized: "Pages visited: %d")
        case "delegated": format = String(localized: "Tasks delegated: %d")
        case "agents": format = String(localized: "Agent check-ins: %d")
        case "tasks": format = String(localized: "Task updates: %d")
        case "memory": format = String(localized: "Memory updates: %d")
        case "skills": format = String(localized: "Skills used: %d")
        case "tools": format = String(localized: "Tool calls: %d")
        case "failed": format = String(localized: "Failed calls: %d")
        default: format = String(localized: "Other actions: %d")
        }
        return String(format: format, entry.count)
    }.joined(separator: " · ")
}

/// A rail's steps, opened on the latest one and following new ones while the turn runs.
struct RailSheetView: View {
    let target: RailSheetTarget
    @Environment(\.dismiss) private var dismiss
    private var rows: [MessagePart] { activityRows(target.parts) }
    private var accent: Color { activityToneColor(activityHeaderTone(target.parts, live: target.live, current: target.current)) }
    var body: some View {
        VStack(spacing: 0) {
            SuzentDetailHeader(dismiss: { dismiss() }) {
                HStack {
                    Text("Activity").suzentFont(18, weight: .bold).accessibilityAddTraits(.isHeader)
                    Spacer(minLength: 8)
                    Text("\(activityStepCount(target.parts)) steps")
                        .suzentFont(PresentationTokens.typeMeta, design: .monospaced).foregroundStyle(accent)
                }
            }
            let totals = railTotals(target.parts, live: target.live)
            if !totals.isEmpty {
                Text(totals).suzentFont(PresentationTokens.typeLabel, weight: .medium).foregroundStyle(accent).lineLimit(2)
                    .frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 20).padding(.top, 10)
            }
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 0) {
                        ForEach(Array(rows.enumerated()), id: \.offset) { index, part in
                            ToolActivityBlock(part: part, live: target.live, first: index == 0, last: index == rows.count - 1, current: target.current).id(index)
                        }
                    }.padding(.horizontal, 12).padding(.vertical, 4)
                }
                .onAppear { if !rows.isEmpty { proxy.scrollTo(rows.count - 1, anchor: .bottom) } }
                .onChange(of: rows.count) { _, count in
                    if target.live, count > 0 { withAnimation { proxy.scrollTo(count - 1, anchor: .bottom) } }
                }
            }
        }.background(Color.suzentSurface)
    }
}
