import SwiftUI
import WebKit
import SuzentCore

/// An agent-rendered surface inside a reply: a card on its own fill with a hairline frame, like a rich message.
struct SurfaceView: View {
    let surface: A2UISurface
    /// Buttons and forms work; false while they cannot be acted on (no permission, a reply is running, answered).
    let interactive: Bool
    var answered = false
    let act: (String, [String: JSONValue]) async -> Bool

    var body: some View {
        if answered, case let .form(fields, _, _, _) = surface.component {
            AnsweredQuestion(title: surface.displayTitle, fields: fields)
        } else {
            card
        }
    }

    private var card: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let title = surface.displayTitle {
                Text(title).suzentFont(PresentationTokens.typeControl, weight: .semibold).lineLimit(2)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            SurfaceComponentView(component: surface.component, interactive: interactive, root: true,
                                 titled: surface.displayTitle != nil, act: act)
                // Each asking of a question starts blank, even when it replaces another in place.
                .id(surface.asking)
        }
        .padding(14)
        .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
    }
}

/// A question form the user has replied to: one line saying so, opening to what it asked. The reply itself
/// follows in the chat.
private struct AnsweredQuestion: View {
    let title: String?
    let fields: [A2UIFormField]
    @State private var open = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button { open.toggle() } label: {
                HStack(spacing: 10) {
                    Text(title ?? fields.first?.label ?? "").font(.subheadline).foregroundStyle(Color.suzentText)
                        .lineLimit(open ? nil : 1).multilineTextAlignment(.leading)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Text("Answered").font(.caption).foregroundStyle(Color.suzentMuted)
                    Image(systemName: "chevron.down").font(.system(size: 11, weight: .semibold)).foregroundStyle(Color.suzentMuted)
                        .rotationEffect(.degrees(open ? 180 : 0)).accessibilityHidden(true)
                }
                .padding(.horizontal, 14).padding(.vertical, 10)
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            if open {
                VStack(alignment: .leading, spacing: 10) {
                    ForEach(fields, id: \.name) { field in
                        VStack(alignment: .leading, spacing: 2) {
                            Text(field.label).font(.subheadline.weight(.medium))
                            ForEach(field.options ?? [], id: \.self) { option in
                                Text(verbatim: "• \(option)").font(.caption).foregroundStyle(Color.suzentMuted)
                            }
                        }
                    }
                }
                .padding(.horizontal, 14).padding(.bottom, 14)
            }
        }
        .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
    }
}

struct SurfaceComponentView: View {
    let component: A2UIComponent
    let interactive: Bool
    /// The surface's own frame already outlines a top-level card.
    var root = false
    /// The surface already shows a title, so a top-level card's own title reads as its subtitle.
    var titled = false
    let act: (String, [String: JSONValue]) async -> Bool

    var body: some View {
        switch component {
        case let .text(content, variant, markdown):
            if markdown { SuzentMarkdown(text: content) }
            else { SurfaceText(content: content, variant: variant) }
        case let .badge(label, color): SurfaceBadge(label: label, color: color)
        case let .button(label, action, context, variant, disabled):
            Button(label) {
                var payload = context
                payload["button_label"] = .string(label)
                Task { _ = await act(action, payload) }
            }
            .buttonStyle(SurfaceButtonStyle(prominent: variant == nil || variant == "primary", destructive: variant == "danger"))
            .disabled(disabled || !interactive)
        case let .table(columns, rows, sortable, searchable):
            SurfaceTable(columns: columns, rows: rows, sortable: sortable, searchable: searchable)
        case let .form(fields, submitLabel, action, paged) where paged && !fields.isEmpty:
            SurfaceQuestion(fields: fields, submitLabel: submitLabel, interactive: interactive) { await act(action, $0) }
        case let .form(fields, submitLabel, action, _):
            SurfaceForm(fields: fields, submitLabel: submitLabel, interactive: interactive) { await act(action, $0) }
        case let .list(items, ordered):
            VStack(alignment: .leading, spacing: 6) {
                ForEach(Array(items.enumerated()), id: \.offset) { index, item in
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text(ordered ? "\(index + 1)." : "•").monospacedDigit().foregroundStyle(Color.suzentMuted)
                        Text(item).suzentFont(PresentationTokens.typeChat)
                    }
                }
            }.frame(maxWidth: .infinity, alignment: .leading)
        case let .progress(value, label): SurfaceProgress(value: value, label: label)
        case .divider: Rectangle().fill(Color.suzentRowDivider).frame(height: 1)
        case let .metric(label, value, delta, trend, caption, sparkline):
            SurfaceMetric(label: label, value: value, delta: delta, trend: trend, caption: caption, sparkline: sparkline ?? [])
        case let .chart(chartType, title, labels, series, unit, _):
            SurfaceChart(chartType: chartType, title: title, labels: labels, series: series, unit: unit)
        case let .callout(title, content, tone, markdown):
            SurfaceCallout(title: title, content: content, tone: tone, markdown: markdown)
        case let .timeline(events):
            SurfaceTimeline(events: events)
        case let .kv(entries, layout):
            SurfaceKeyValue(entries: entries, layout: layout)
        case let .image(src, alt, caption, subtitle, aspect):
            SurfaceImage(src: src, alt: alt, caption: caption, subtitle: subtitle, aspect: aspect)
        case let .html(html, height): SurfaceHTML(html: html, fixedHeight: height, interactive: interactive, act: act)
        case let .card(title, items):
            VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
                if let title, !title.isEmpty {
                    if root && titled { Text(title).font(.subheadline).foregroundStyle(Color.suzentMuted) }
                    else { Text(title).suzentFont(PresentationTokens.typeControl, weight: .bold) }
                }
                children(items)
            }
            .padding(root ? 0 : PresentationTokens.spaceMedium).frame(maxWidth: .infinity, alignment: .leading)
            .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(root ? Color.clear : Color.suzentLine, lineWidth: 1))
        case let .columns(items, _) where items.count == 2 && items.allSatisfy({ if case .button = $0 { true } else { false } }):
            // Two actions share a row, the main one last, where the thumb lands.
            HStack(spacing: 8) {
                ForEach(Array(items.sorted { !primary($0) && primary($1) }.enumerated()), id: \.offset) { _, child in
                    SurfaceComponentView(component: child, interactive: interactive, act: act)
                }
            }
        case let .columns(items, _) where items.allSatisfy({ if case .button = $0 { true } else { false } }):
            // More actions stack on a phone: full-width, main action first, within the thumb's reach.
            VStack(spacing: 8) {
                ForEach(Array(items.sorted { primary($0) && !primary($1) }.enumerated()), id: \.offset) { _, child in
                    SurfaceComponentView(component: child, interactive: interactive, act: act)
                }
            }
        case let .columns(items, ratios):
            RatioColumns(ratios: ratios ?? []) {
                ForEach(Array(items.enumerated()), id: \.offset) { _, child in
                    SurfaceComponentView(component: child, interactive: interactive, act: act)
                }
            }
        case let .stack(items, gap):
            VStack(alignment: .leading, spacing: gap == "sm" ? 6 : gap == "lg" ? 20 : PresentationTokens.spaceMedium) { children(items) }
                .frame(maxWidth: .infinity, alignment: .leading)
        case let .tabs(tabs, defaultTab):
            SurfaceTabs(tabs: tabs, defaultTab: defaultTab, interactive: interactive, act: act)
        case let .collapsible(title, summary, defaultOpen, items):
            SurfaceCollapsible(title: title, summary: summary, defaultOpen: defaultOpen, items: items, interactive: interactive, act: act)
        case .unknown: EmptyView()
        }
    }

    private func primary(_ component: A2UIComponent) -> Bool {
        if case let .button(_, _, _, variant, _) = component { return variant == nil || variant == "primary" }
        return false
    }

    private func children(_ items: [A2UIComponent]) -> some View {
        ForEach(Array(items.enumerated()), id: \.offset) { _, child in
            SurfaceComponentView(component: child, interactive: interactive, act: act)
        }
    }
}

private struct SurfaceText: View {
    let content: String
    let variant: String?

    var body: some View {
        switch variant {
        case "heading": Text(content).suzentFont(PresentationTokens.typeSection, weight: .bold)
        case "subheading": Text(content).font(.subheadline).foregroundStyle(Color.suzentMuted)
        case "caption": Text(content).font(.caption).foregroundStyle(Color.suzentMuted)
        case "code":
            ScrollView(.horizontal) {
                Text(content).font(.system(.footnote, design: .monospaced)).textSelection(.enabled).padding(10)
            }.background(Color.suzentCodeBackground, in: RoundedRectangle(cornerRadius: 6, style: .continuous))
        default: Text(content).suzentFont(PresentationTokens.typeChat).textSelection(.enabled)
        }
    }
}

private struct SurfaceBadge: View {
    let label: String
    let color: String?

    var body: some View {
        // A soft tint with the same hue's dark ink, so a status reads without shouting over the card.
        let (fill, ink): (Color, Color) = switch color {
        case "success": (Self.tone(0xEAF3DE, 0x1F3310), Self.tone(0x3B6D11, 0xA6D46E))
        case "warning": (Self.tone(0xFAEEDA, 0x3A2A0A), Self.tone(0x854F0B, 0xF2C46D))
        case "error": (Self.tone(0xFCEBEB, 0x3D1515), Self.tone(0xA32D2D, 0xF09595))
        case "info": (Self.tone(0xE6F1FB, 0x0E2A45), Self.tone(0x185FA5, 0x85B7EB))
        default: (Color.suzentSelection, Color.suzentText)
        }
        Text(label).font(.caption.weight(.semibold)).padding(.horizontal, 8).padding(.vertical, 3)
            .background(fill, in: RoundedRectangle(cornerRadius: MobileRadius.badge, style: .continuous)).foregroundStyle(ink)
    }
}

extension SurfaceBadge {
    fileprivate static func tone(_ light: UInt32, _ dark: UInt32) -> Color { Color(uiColor: .suzentAdaptive(light: light, dark: dark)) }
}

private struct SurfaceProgress: View {
    let value: Double
    let label: String?

    var body: some View {
        let clamped = min(100, max(0, value))
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                if let label { Text(label).font(.subheadline) }
                Spacer()
                Text("\(Int(clamped.rounded()))%").font(.subheadline.monospacedDigit()).foregroundStyle(Color.suzentMuted)
            }
            GeometryReader { proxy in
                Rectangle().fill(Color.suzentText).frame(width: proxy.size.width * clamped / 100)
            }
            .frame(height: 6).background(Color.suzentSelection).clipShape(RoundedRectangle(cornerRadius: 3, style: .continuous))
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(label ?? "")
        .accessibilityValue("\(Int(clamped.rounded()))%")
    }
}

/// Tables scroll sideways rather than squeezing columns to a phone's width, with optional local search and sort.
private struct SurfaceTable: View {
    let columns: [A2UITableColumn]
    let rows: [[String: JSONValue]]
    let sortable: Bool
    let searchable: Bool
    @State private var query = ""
    @State private var sortKey: String?
    @State private var sortAscending = true

    private var visibleRows: [[String: JSONValue]] {
        let trimmed = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let filtered = (searchable && !trimmed.isEmpty)
            ? rows.filter { row in columns.contains { (row[$0.key]?.displayText ?? "").lowercased().contains(trimmed) } }
            : rows
        guard sortable, let key = sortKey else { return filtered }
        return filtered.enumerated().sorted { lhs, rhs in
            let a = lhs.element[key]?.displayText.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            let b = rhs.element[key]?.displayText.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            if a.isEmpty && b.isEmpty { return lhs.offset < rhs.offset }
            if a.isEmpty { return false }
            if b.isEmpty { return true }
            let cmp = Self.compareCell(a, b)
            if cmp == .orderedSame { return lhs.offset < rhs.offset }
            return sortAscending ? (cmp == .orderedAscending) : (cmp == .orderedDescending)
        }.map(\.element)
    }

    private static func sortableNumber(_ raw: String) -> Double? {
        let cleaned = raw
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: ",", with: "")
            .trimmingCharacters(in: CharacterSet(charactersIn: "$€£¥+% "))
        return Double(cleaned)
    }

    private static func compareCell(_ a: String, _ b: String) -> ComparisonResult {
        if let na = sortableNumber(a), let nb = sortableNumber(b) {
            if na < nb { return .orderedAscending }
            if na > nb { return .orderedDescending }
            return .orderedSame
        }
        return a.localizedStandardCompare(b)
    }

    private func toggleSort(_ key: String) {
        if sortKey != key {
            sortKey = key
            sortAscending = true
        } else if sortAscending {
            sortAscending = false
        } else {
            sortKey = nil
        }
    }

    var body: some View {
        let currentRows = visibleRows
        VStack(alignment: .leading, spacing: 8) {
            if searchable {
                HStack(spacing: 8) {
                    Image(systemName: "magnifyingglass").font(.caption).foregroundStyle(Color.suzentMuted)
                    TextField(String(localized: "Filter rows…"), text: $query)
                        .font(.subheadline)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    if !query.isEmpty {
                        Button { query = "" } label: {
                            Image(systemName: "xmark.circle.fill").font(.caption).foregroundStyle(Color.suzentMuted)
                        }.buttonStyle(.plain)
                    }
                    Text("\(currentRows.count)/\(rows.count)")
                        .suzentFont(PresentationTokens.typeCaption, design: .monospaced)
                        .foregroundStyle(Color.suzentMuted)
                }
                .padding(.horizontal, 10).padding(.vertical, 8)
                .background(Color.suzentSelection.opacity(0.45), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
            }
            if sortable && (2...3).contains(columns.count) {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(columns, id: \.key) { column in
                            let active = sortKey == column.key
                            Button { toggleSort(column.key) } label: {
                                HStack(spacing: 4) {
                                    Text(column.label)
                                    if active {
                                        Image(systemName: sortAscending ? "arrow.up" : "arrow.down").font(.caption2)
                                    }
                                }
                                .suzentFont(PresentationTokens.typeCaption, weight: active ? .semibold : .regular)
                                .padding(.horizontal, 8).padding(.vertical, 4)
                                .background(active ? Color.suzentText : Color.suzentSelection, in: Capsule())
                                .foregroundStyle(active ? Color.suzentSurface : Color.suzentText)
                            }.buttonStyle(.plain)
                        }
                    }
                }
            }
            if currentRows.isEmpty {
                Text(rows.isEmpty ? String(localized: "No data") : String(localized: "No matching rows"))
                    .suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                    .frame(maxWidth: .infinity, alignment: .center).padding(.vertical, 8)
            } else if (2...3).contains(columns.count) {
                rowList(currentRows)
            } else {
                grid(currentRows)
            }
        }
    }

    /// Up to three columns read better on a phone as one line per row: lead value, main text, a muted detail.
    private func rowList(_ currentRows: [[String: JSONValue]]) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(columns.map(\.label).joined(separator: " · ")).suzentFont(PresentationTokens.typeLabel)
                .foregroundStyle(Color.suzentMuted).padding(.bottom, 4)
            ForEach(Array(currentRows.enumerated()), id: \.offset) { _, row in
                let values = columns.map { row[$0.key]?.displayText ?? "" }
                Rectangle().fill(Color.suzentRowDivider).frame(height: 1)
                // The outer cells keep their own width; the main text took all of it and squeezed them out of sight.
                HStack(spacing: 12) {
                    Text(values[0]).suzentFont(PresentationTokens.typeLabel, design: .monospaced).fixedSize()
                    Text(values[1]).font(.subheadline).frame(maxWidth: .infinity, alignment: .leading)
                    if values.count > 2 {
                        Text(values[2]).suzentFont(PresentationTokens.typeLabel).foregroundStyle(Color.suzentMuted)
                            .lineLimit(2).frame(maxWidth: 120, alignment: .trailing).fixedSize(horizontal: false, vertical: true)
                    }
                }.textSelection(.enabled).padding(.vertical, 8).frame(minHeight: 40)
            }
        }
    }

    private func grid(_ currentRows: [[String: JSONValue]]) -> some View {
        ScrollView(.horizontal, showsIndicators: true) {
            Grid(alignment: .leading, horizontalSpacing: 0, verticalSpacing: 0) {
                GridRow {
                    ForEach(columns, id: \.key) { column in
                        if sortable {
                            Button { toggleSort(column.key) } label: {
                                HStack(spacing: 4) {
                                    Text(column.label)
                                    if sortKey == column.key {
                                        Image(systemName: sortAscending ? "arrow.up" : "arrow.down").font(.caption2)
                                    }
                                }
                                .font(.subheadline.weight(.bold))
                                .frame(minWidth: 72, maxWidth: 260, alignment: .leading)
                                .padding(.horizontal, 10).padding(.vertical, 8)
                                .overlay(alignment: .bottom) { Rectangle().fill(Color.suzentRowDivider).frame(height: 1) }
                            }.buttonStyle(.plain)
                        } else {
                            cell(column.label).font(.subheadline.weight(.bold))
                        }
                    }
                }
                ForEach(Array(currentRows.enumerated()), id: \.offset) { _, row in
                    GridRow {
                        ForEach(columns, id: \.key) { column in cell(row[column.key]?.displayText ?? "").font(.subheadline) }
                    }
                }
            }
            // No frame: a heavy rule above the header carries the table, hairlines separate the rows.
            .overlay(alignment: .top) { Rectangle().fill(Color.suzentOutline).frame(height: 2) }
        }
    }

    private func cell(_ text: String) -> some View {
        Text(text).textSelection(.enabled).frame(minWidth: 72, maxWidth: 260, alignment: .leading)
            .padding(.horizontal, 10).padding(.vertical, 8)
            .overlay(alignment: .bottom) { Rectangle().fill(Color.suzentRowDivider).frame(height: 1) }
    }
}

/// Client-side tabbed panel that switches locally without triggering a new model turn.
private struct SurfaceTabs: View {
    let tabs: [A2UITabItem]
    let interactive: Bool
    let act: (String, [String: JSONValue]) async -> Bool
    @State private var selectedIndex: Int

    init(tabs: [A2UITabItem], defaultTab: String?, interactive: Bool, act: @escaping (String, [String: JSONValue]) async -> Bool) {
        self.tabs = tabs
        self.interactive = interactive
        self.act = act
        let target = defaultTab?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let initial: Int
        if !target.isEmpty, let byId = tabs.firstIndex(where: { $0.id == target }) {
            initial = byId
        } else if !target.isEmpty, let byLabel = tabs.firstIndex(where: { $0.label.caseInsensitiveCompare(target) == .orderedSame }) {
            initial = byLabel
        } else {
            initial = 0
        }
        _selectedIndex = State(initialValue: initial)
    }

    var body: some View {
        if tabs.isEmpty {
            EmptyView()
        } else {
            let safeIndex = min(max(0, selectedIndex), tabs.count - 1)
            VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 4) {
                        ForEach(Array(tabs.enumerated()), id: \.offset) { index, tab in
                            let selected = index == safeIndex
                            Button {
                                withAnimation(.easeInOut(duration: 0.15)) { selectedIndex = index }
                            } label: {
                                Text(tab.label)
                                    .suzentFont(PresentationTokens.typeLabel, weight: selected ? .semibold : .medium)
                                    .padding(.horizontal, 12).padding(.vertical, 6)
                                    .background(selected ? Color.suzentSurface : Color.clear,
                                                in: RoundedRectangle(cornerRadius: 6, style: .continuous))
                                    .foregroundStyle(selected ? Color.suzentText : Color.suzentMuted)
                            }.buttonStyle(.plain)
                        }
                    }
                    .padding(3)
                    .background(Color.suzentSelection, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                }
                VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
                    ForEach(Array(tabs[safeIndex].children.enumerated()), id: \.offset) { _, child in
                        SurfaceComponentView(component: child, interactive: interactive, act: act)
                    }
                }
            }
        }
    }
}

/// Expandable disclosure section for progressive detail without leaving the surface.
private struct SurfaceCollapsible: View {
    let title: String
    let summary: String?
    let items: [A2UIComponent]
    let interactive: Bool
    let act: (String, [String: JSONValue]) async -> Bool
    @State private var isOpen: Bool

    init(title: String, summary: String?, defaultOpen: Bool, items: [A2UIComponent], interactive: Bool,
         act: @escaping (String, [String: JSONValue]) async -> Bool) {
        self.title = title
        self.summary = summary
        self.items = items
        self.interactive = interactive
        self.act = act
        _isOpen = State(initialValue: defaultOpen)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button {
                withAnimation(.easeInOut(duration: 0.15)) { isOpen.toggle() }
            } label: {
                HStack(spacing: 8) {
                    Image(systemName: "chevron.right")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(Color.suzentMuted)
                        .rotationEffect(.degrees(isOpen ? 90 : 0))
                    Text(title).suzentFont(PresentationTokens.typeControl, weight: .semibold).foregroundStyle(Color.suzentText)
                    if let summary, !summary.isEmpty {
                        Spacer(minLength: 8)
                        Text(summary).suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted).lineLimit(1)
                    } else {
                        Spacer(minLength: 0)
                    }
                }
                .padding(.horizontal, 12).padding(.vertical, 10)
                .contentShape(Rectangle())
            }.buttonStyle(.plain)
            if isOpen {
                Rectangle().fill(Color.suzentRowDivider).frame(height: 1)
                VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
                    ForEach(Array(items.enumerated()), id: \.offset) { _, child in
                        SurfaceComponentView(component: child, interactive: interactive, act: act)
                    }
                }.padding(12)
            }
        }
        .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
    }
}

/// Side by side when each column gets a usable width, stacked on narrow phones.
private struct RatioColumns: Layout {
    let ratios: [Double]
    private let minimumWidth: CGFloat = 140
    private let spacing: CGFloat = PresentationTokens.spaceMedium

    private func weights(_ count: Int) -> [CGFloat] {
        (0..<count).map { CGFloat($0 < ratios.count && ratios[$0] > 0 ? ratios[$0] : 1) }
    }

    private func widths(_ total: CGFloat, count: Int) -> [CGFloat]? {
        let available = total - spacing * CGFloat(max(0, count - 1))
        let weights = weights(count)
        let sum = weights.reduce(0, +)
        let result = weights.map { available * $0 / sum }
        return result.allSatisfy { $0 >= minimumWidth } ? result : nil
    }

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? 320
        if let widths = widths(width, count: subviews.count) {
            let height = zip(subviews, widths).map { $0.sizeThatFits(ProposedViewSize(width: $1, height: nil)).height }.max() ?? 0
            return CGSize(width: width, height: height)
        }
        let heights = subviews.map { $0.sizeThatFits(ProposedViewSize(width: width, height: nil)).height }
        return CGSize(width: width, height: heights.reduce(0, +) + spacing * CGFloat(max(0, subviews.count - 1)))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        if let widths = widths(bounds.width, count: subviews.count) {
            var x = bounds.minX
            for (subview, width) in zip(subviews, widths) {
                subview.place(at: CGPoint(x: x, y: bounds.minY), proposal: ProposedViewSize(width: width, height: nil))
                x += width + spacing
            }
        } else {
            var y = bounds.minY
            for subview in subviews {
                let height = subview.sizeThatFits(ProposedViewSize(width: bounds.width, height: nil)).height
                subview.place(at: CGPoint(x: bounds.minX, y: y), proposal: ProposedViewSize(width: bounds.width, height: nil))
                y += height + spacing
            }
        }
    }
}

private struct SurfaceForm: View {
    let fields: [A2UIFormField]
    let submitLabel: String?
    let interactive: Bool
    let submit: ([String: JSONValue]) async -> Bool
    @State private var values: [String: JSONValue] = [:]
    @State private var otherText: [String: String] = [:]
    @State private var submitted = false

    var body: some View {
        VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
            ForEach(fields, id: \.name) { field in
                VStack(alignment: .leading, spacing: 6) {
                    // A checkbox carries its label on the switch itself.
                    if field.kind != "checkbox" {
                        HStack(spacing: 2) {
                            Text(field.label).font(.subheadline.weight(.semibold))
                            if field.required == true { Text("*").foregroundStyle(Color.suzentDanger).accessibilityHidden(true) }
                        }
                    }
                    input(field)
                }
            }
            Button(submitLabel ?? String(localized: "Submit")) {
                // Locked while sending so a double tap cannot answer twice; a failed send unlocks it to retry.
                submitted = true
                let answer = payload
                Task { if !(await submit(answer)) { submitted = false } }
            }
            .buttonStyle(SurfaceButtonStyle(prominent: true))
            .padding(.top, 4)
            .disabled(!interactive || submitted || !complete)
        }
        .disabled(!interactive || submitted)
        .onAppear { if values.isEmpty { values = Dictionary(uniqueKeysWithValues: fields.compactMap { f in f.default.map { (f.name, $0) } }) } }
    }

    private var payload: [String: JSONValue] { formPayload(fields, values: values, otherText: otherText) }

    private var complete: Bool {
        fields.filter { $0.required == true }.allSatisfy { field in
            switch payload[field.name] {
            case .string(let text): !text.trimmingCharacters(in: .whitespaces).isEmpty
            case .array(let items): !items.isEmpty
            case .none, .null: false
            default: true
            }
        }
    }

    private func text(_ name: String) -> Binding<String> {
        Binding(get: { values[name]?.displayText ?? "" }, set: { values[name] = .string($0) })
    }

    private func freeText(_ field: A2UIFormField) -> some View {
        TextField(String(localized: "Or type your own"), text: Binding(get: { otherText[field.name] ?? "" }, set: { otherText[field.name] = $0 }))
            .modifier(SurfaceFieldStyle())
    }

    private func selections(_ value: JSONValue?) -> [String] { formSelections(value) }

    @ViewBuilder private func input(_ field: A2UIFormField) -> some View {
        switch field.kind {
        case "number":
            TextField(field.placeholder ?? "", text: text(field.name)).keyboardType(.decimalPad).modifier(SurfaceFieldStyle())
        case "textarea":
            TextField(field.placeholder ?? "", text: text(field.name), axis: .vertical).lineLimit(3...6).modifier(SurfaceFieldStyle())
        case "checkbox":
            Toggle(isOn: Binding(get: { values[field.name] == .bool(true) }, set: { values[field.name] = .bool($0) })) {
                Text(field.label).font(.subheadline.weight(.semibold))
            }.tint(Color.suzentText)
        case "select":
            VStack(alignment: .leading, spacing: 6) {
                Menu {
                    ForEach(field.options ?? [], id: \.self) { option in
                        Button(option) { values[field.name] = .string(option); otherText[field.name] = nil }
                    }
                } label: {
                    HStack {
                        Text(values[field.name]?.displayText.nilIfEmpty ?? field.placeholder ?? String(localized: "Choose"))
                            .foregroundStyle(values[field.name] == nil ? Color.suzentMuted : Color.suzentText)
                        Spacer()
                        Image(systemName: "chevron.up.chevron.down").font(.caption).foregroundStyle(Color.suzentMuted)
                    }.modifier(SurfaceFieldStyle())
                }
                if field.allowFreeText == true { freeText(field) }
            }
        case "multiselect":
            let chosen = Set(selections(values[field.name]))
            VStack(alignment: .leading, spacing: 6) {
                FlowChips(options: field.options ?? [], chosen: chosen) { option in
                    var next = chosen
                    if next.contains(option) { next.remove(option) } else { next.insert(option) }
                    values[field.name] = .array((field.options ?? []).filter(next.contains).map(JSONValue.string))
                }
                if field.allowFreeText == true { freeText(field) }
            }
        default:
            TextField(field.placeholder ?? "", text: text(field.name)).modifier(SurfaceFieldStyle())
        }
    }
}

/// What the agent receives: each field by name. Typed free text replaces a select's choice and joins a
/// multiselect's choices, as on the desktop; number fields are converted only now, so editing keeps "1.".
private func formPayload(_ fields: [A2UIFormField], values: [String: JSONValue], otherText: [String: String]) -> [String: JSONValue] {
var result = values
    for field in fields {
        let typed = (otherText[field.name] ?? "").trimmingCharacters(in: .whitespaces)
        switch field.kind {
        case "number":
            if case .string(let raw) = values[field.name] {
                result[field.name] = Double(raw.replacingOccurrences(of: ",", with: ".")).map(JSONValue.number) ?? .string(raw)
            }
        case "multiselect" where !typed.isEmpty:
            result[field.name] = .array(formSelections(values[field.name]).map(JSONValue.string) + [.string(typed)])
        case "select" where !typed.isEmpty:
            result[field.name] = .string(typed)
        default: break
        }
    }
    for field in fields where result[field.name] == nil {
        switch field.kind {
        case "checkbox": result[field.name] = .bool(false)
        case "multiselect": result[field.name] = .array([])
        default: result[field.name] = .string("")
        }
    }
    return result
}

private func formSelections(_ value: JSONValue?) -> [String] {
    guard case .array(let items) = value else { return [] }
    return items.map(\.displayText)
}

/// ask_question's form, as on the desktop: one question at a time, its choices as rows to tap, with a row
/// that opens for an answer of the user's own.
private struct SurfaceQuestion: View {
    let fields: [A2UIFormField]
    let submitLabel: String?
    let interactive: Bool
    let submit: ([String: JSONValue]) async -> Bool
    @State private var page = 0
    @State private var values: [String: JSONValue] = [:]
    @State private var otherText: [String: String] = [:]
    @State private var writing: String?
    @State private var submitted = false
    @FocusState private var typing: Bool

    private var field: A2UIFormField { fields[min(page, fields.count - 1)] }
    private var isLast: Bool { page >= fields.count - 1 }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if fields.count > 1 {
                HStack {
                    Text("Question \(page + 1) of \(fields.count)").font(.caption).foregroundStyle(Color.suzentMuted)
                    Spacer()
                    HStack(spacing: 4) {
                        ForEach(0..<fields.count, id: \.self) { index in
                            Capsule().fill(index <= page ? Color.suzentText : Color.suzentLine).frame(width: 16, height: 3)
                        }
                    }.accessibilityHidden(true)
                }
            }
            HStack(alignment: .firstTextBaseline, spacing: 2) {
                Text(field.label).suzentFont(PresentationTokens.typeControl, weight: .semibold)
                if field.required == true { Text("*").foregroundStyle(Color.suzentDanger).accessibilityHidden(true) }
            }
            .fixedSize(horizontal: false, vertical: true)
            answers(field).id(field.name)
            HStack(spacing: 8) {
                if page > 0 {
                    Button("Previous") { move(to: page - 1) }.buttonStyle(SurfaceButtonStyle())
                }
                Button("Skip") { advance() }.buttonStyle(SurfaceButtonStyle(quiet: true))
                Button(isLast ? submitLabel ?? String(localized: "Submit") : String(localized: "Next")) { advance() }
                    .buttonStyle(SurfaceButtonStyle(prominent: true))
                    .disabled(!answered(field))
            }
            .padding(.top, 4)
        }
        .disabled(!interactive || submitted)
        .animation(.easeOut(duration: 0.18), value: page)
        .onAppear { if values.isEmpty { values = Dictionary(uniqueKeysWithValues: fields.compactMap { f in f.default.map { (f.name, $0) } }) } }
    }

    private func move(to next: Int) {
        writing = nil
        typing = false
        page = next
    }

    private func advance() {
        guard isLast else { return move(to: page + 1) }
        // Locked while sending so a double tap cannot answer twice; a failed send unlocks it to retry.
        submitted = true
        let answer = formPayload(fields, values: values, otherText: otherText)
        Task { if !(await submit(answer)) { submitted = false } }
    }

    private func answered(_ field: A2UIFormField) -> Bool {
        if !(otherText[field.name] ?? "").trimmingCharacters(in: .whitespaces).isEmpty { return true }
        switch values[field.name] {
        case .string(let text): return !text.trimmingCharacters(in: .whitespaces).isEmpty
        case .array(let items): return !items.isEmpty
        case .none, .null: return false
        default: return true
        }
    }

    @ViewBuilder private func answers(_ field: A2UIFormField) -> some View {
        switch field.kind {
        case "select", "multiselect":
            let multi = field.kind == "multiselect"
            let chosen: Set<String> = multi ? Set(formSelections(values[field.name])) : Set([values[field.name]?.displayText].compactMap { $0 })
            VStack(spacing: 2) {
                ForEach(field.options ?? [], id: \.self) { option in
                    let on = chosen.contains(option)
                    Button {
                        if multi {
                            var next = chosen
                            if on { next.remove(option) } else { next.insert(option) }
                            values[field.name] = .array((field.options ?? []).filter(next.contains).map(JSONValue.string))
                        } else {
                            values[field.name] = .string(option)
                            otherText[field.name] = nil
                            writing = nil
                        }
                    } label: {
                        OptionRow(label: option, on: on, multi: multi)
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(on ? .isSelected : [])
                }
                if field.allowFreeText == true { ownAnswer(field, multi: multi) }
            }
        case "checkbox":
            Toggle(isOn: Binding(get: { values[field.name] == .bool(true) }, set: { values[field.name] = .bool($0) })) {
                Text(field.label).font(.subheadline)
            }.tint(Color.suzentText)
        default:
            TextField(field.placeholder ?? "", text: Binding(get: { values[field.name]?.displayText ?? "" }, set: { values[field.name] = .string($0) }),
                      axis: .vertical)
                .lineLimit(field.kind == "textarea" ? 3...6 : 1...4)
                .keyboardType(field.kind == "number" ? .decimalPad : .default)
                .modifier(SurfaceFieldStyle())
        }
    }

    @ViewBuilder private func ownAnswer(_ field: A2UIFormField, multi: Bool) -> some View {
        let text = otherText[field.name] ?? ""
        if writing == field.name || !text.isEmpty {
            HStack(spacing: 12) {
                OptionMark(on: true, multi: multi)
                TextField(String(localized: "Something else"), text: Binding(get: { otherText[field.name] ?? "" }, set: { otherText[field.name] = $0 }),
                          axis: .vertical)
                    .lineLimit(1...4).font(.subheadline).focused($typing)
            }
            .padding(.horizontal, 12).padding(.vertical, 11)
            .background(Color.suzentSelection, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
        } else {
            Button {
                if !multi { values[field.name] = nil }
                writing = field.name
                typing = true
            } label: {
                OptionRow(label: String(localized: "Something else…"), on: false, multi: multi, placeholder: true)
            }
            .buttonStyle(.plain)
        }
    }
}

private struct OptionRow: View {
    let label: String
    let on: Bool
    let multi: Bool
    var placeholder = false

    var body: some View {
        HStack(spacing: 12) {
            OptionMark(on: on, multi: multi, dashed: placeholder)
            Text(label).font(.subheadline.weight(on ? .medium : .regular))
                .foregroundStyle(placeholder ? Color.suzentMuted : Color.suzentText)
                .multilineTextAlignment(.leading)
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 12).padding(.vertical, 11)
        .frame(minHeight: 44)
        .background(on ? Color.suzentSelection : Color.clear, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
        .contentShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
    }
}

/// A radio for one answer, a check box for several.
private struct OptionMark: View {
    let on: Bool
    let multi: Bool
    var dashed = false

    var body: some View {
        let stroke = StrokeStyle(lineWidth: 1.5, dash: dashed ? [2.5, 2.5] : [])
        Group {
            if multi {
                RoundedRectangle(cornerRadius: 5, style: .continuous)
                    .fill(on ? Color.suzentText : Color.clear)
                    .overlay(RoundedRectangle(cornerRadius: 5, style: .continuous).stroke(on ? Color.clear : Color.suzentMuted, style: stroke))
                    .overlay(Image(systemName: "checkmark").font(.system(size: 10, weight: .bold)).foregroundStyle(Color.suzentBackground).opacity(on ? 1 : 0))
            } else if on {
                Circle().strokeBorder(Color.suzentText, lineWidth: 5.5)
            } else {
                Circle().stroke(Color.suzentMuted, style: stroke).padding(0.75)
            }
        }
        .frame(width: 18, height: 18)
        .accessibilityHidden(true)
    }
}

/// One dark main action per card; other actions sit on a soft gray fill, and `quiet` ones are plain text.
private struct SurfaceButtonStyle: ButtonStyle {
    var prominent = false
    var destructive = false
    var quiet = false
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .suzentFont(PresentationTokens.typeControl, weight: .semibold)
            .lineLimit(1).minimumScaleFactor(0.85)
            .padding(.horizontal, 12)
            .foregroundStyle(prominent ? Color.suzentBackground : destructive ? Color.suzentDanger : quiet ? Color.suzentMuted : Color.suzentText)
            .frame(maxWidth: .infinity, minHeight: 44)
            .background(prominent ? Color.suzentText : quiet ? Color.clear : Color.suzentSelection,
                        in: RoundedRectangle(cornerRadius: 10, style: .continuous))
            .contentShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
            .opacity(!enabled ? PresentationTokens.disabledAlpha : configuration.isPressed ? 0.75 : 1)
    }
}

private struct SurfaceFieldStyle: ViewModifier {
    func body(content: Content) -> some View {
        content.font(.subheadline).padding(.horizontal, 10).padding(.vertical, 10)
            .frame(maxWidth: .infinity, minHeight: 40, alignment: .leading)
            .background(Color.suzentBackground, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
    }
}

private struct FlowChips: View {
    let options: [String]
    let chosen: Set<String>
    let toggle: (String) -> Void

    var body: some View {
        WrapLayout(spacing: 8) {
            ForEach(options, id: \.self) { option in
                let on = chosen.contains(option)
                Button { toggle(option) } label: {
                    Text(option).font(.subheadline.weight(on ? .semibold : .regular))
                        .padding(.horizontal, 10).padding(.vertical, 8)
                        .background(on ? Color.suzentText : Color.suzentBackground, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                        .foregroundStyle(on ? Color.suzentBackground : Color.suzentText)
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(on ? .isSelected : [])
            }
        }
    }
}

struct WrapLayout: Layout {
    let spacing: CGFloat

    private func itemProposal(_ view: LayoutSubview, width: CGFloat) -> ProposedViewSize {
        view.sizeThatFits(.unspecified).width > width ? ProposedViewSize(width: width, height: nil) : .unspecified
    }

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? 320
        return CGSize(width: width, height: rows(width, subviews).last.map { $0.y + $0.height } ?? 0)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        for row in rows(bounds.width, subviews) {
            for (index, x) in row.items { subviews[index].place(at: CGPoint(x: bounds.minX + x, y: bounds.minY + row.y), proposal: itemProposal(subviews[index], width: bounds.width)) }
        }
    }

    private func rows(_ width: CGFloat, _ subviews: Subviews) -> [(y: CGFloat, height: CGFloat, items: [(Int, CGFloat)])] {
        var rows: [(y: CGFloat, height: CGFloat, items: [(Int, CGFloat)])] = []
        var x: CGFloat = 0, y: CGFloat = 0, height: CGFloat = 0
        var items: [(Int, CGFloat)] = []
        for (index, subview) in subviews.enumerated() {
            let size = subview.sizeThatFits(itemProposal(subview, width: width))
            if x > 0, x + size.width > width {
                rows.append((y, height, items)); y += height + spacing; x = 0; height = 0; items = []
            }
            items.append((index, x)); x += size.width + spacing; height = max(height, size.height)
        }
        if !items.isEmpty { rows.append((y, height, items)) }
        return rows
    }
}

private struct SurfaceMetric: View {
    let label: String
    let value: String
    let delta: String?
    let trend: String?
    let caption: String?
    let sparkline: [Double]

    private var trendColor: Color {
        switch trend {
        case "up": Color.green
        case "down": Color.red
        default: Color.suzentMuted
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(label.uppercased()).suzentFont(PresentationTokens.typeCaption, weight: .semibold)
                    .foregroundStyle(Color.suzentMuted).lineLimit(1)
                Spacer(minLength: 4)
                if let delta, !delta.isEmpty {
                    let prefix = trend == "up" ? "↗ " : (trend == "down" ? "↘ " : "")
                    Text(prefix + delta).suzentFont(PresentationTokens.typeCaption, weight: .semibold, design: .monospaced)
                        .foregroundStyle(trendColor)
                }
            }
            HStack(alignment: .bottom, spacing: 8) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(value).font(.title2.weight(.bold).monospacedDigit())
                    if let caption, !caption.isEmpty {
                        Text(caption).suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                    }
                }
                Spacer(minLength: 4)
                if sparkline.count >= 2 {
                    GeometryReader { proxy in
                        let minV = sparkline.min() ?? 0
                        let maxV = sparkline.max() ?? 1
                        let span = max(maxV - minV, 1e-6)
                        Path { path in
                            for (idx, val) in sparkline.enumerated() {
                                let x = proxy.size.width * CGFloat(idx) / CGFloat(sparkline.count - 1)
                                let y = proxy.size.height * (1 - CGFloat((val - minV) / span))
                                if idx == 0 { path.move(to: CGPoint(x: x, y: y)) } else { path.addLine(to: CGPoint(x: x, y: y)) }
                            }
                        }
                        .stroke(trendColor, style: StrokeStyle(lineWidth: 1.75, lineCap: .round, lineJoin: .round))
                    }
                    .frame(width: 68, height: 24)
                }
            }
        }
        .padding(12)
        .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
    }
}

private struct SurfaceChart: View {
    let chartType: String
    let title: String?
    let labels: [String]
    let series: [A2UIChartSeries]
    let unit: String?

    private static let palette: [Color] = [.blue, .green, .orange, .red, .purple, .gray]

    private func seriesColor(_ s: A2UIChartSeries, index: Int) -> Color {
        switch s.color {
        case "info": .blue
        case "success": .green
        case "warning": .orange
        case "error": .red
        case "muted": Color.suzentMuted
        case "accent": Color.suzentText
        default: Self.palette[index % Self.palette.count]
        }
    }

    private func format(_ v: Double) -> String {
        let sign = v < 0 ? "-" : ""
        let absV = abs(v)
        let base = absV.rounded() == absV ? String(Int64(absV)) : String(format: "%.1f", absV)
        guard let unit, !unit.isEmpty else { return sign + base }
        if ["$", "€", "£", "¥"].contains(unit) { return "\(sign)\(unit)\(base)" }
        if unit == "%" { return "\(sign)\(base)%" }
        return "\(sign)\(base) \(unit)"
    }

    var body: some View {
        let allValues = series.flatMap(\.values)
        let maxAbs = max(allValues.map { abs($0) }.max() ?? 1, 1e-6)
        VStack(alignment: .leading, spacing: 10) {
            if let title, !title.isEmpty {
                Text(title).suzentFont(PresentationTokens.typeControl, weight: .semibold)
            }
            if series.count > 1 {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 10) {
                        ForEach(Array(series.enumerated()), id: \.offset) { sIdx, s in
                            HStack(spacing: 5) {
                                RoundedRectangle(cornerRadius: 2).fill(seriesColor(s, index: sIdx)).frame(width: 8, height: 8)
                                Text(s.name).suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                            }
                        }
                    }
                }
            }
            ForEach(Array(labels.enumerated()), id: \.offset) { idx, label in
                VStack(alignment: .leading, spacing: 4) {
                    Text(label).suzentFont(PresentationTokens.typeCaption, weight: .semibold).foregroundStyle(Color.suzentMuted)
                    ForEach(Array(series.enumerated()), id: \.offset) { sIdx, s in
                        let val = idx < s.values.count ? s.values[idx] : 0
                        let fraction = min(1, abs(val) / maxAbs)
                        let color = series.count > 1 ? seriesColor(s, index: sIdx) : Color.suzentText
                        VStack(alignment: .leading, spacing: 2) {
                            HStack {
                                if series.count > 1 {
                                    Text(s.name).font(.caption2).foregroundStyle(Color.suzentMuted)
                                }
                                Spacer()
                                Text(format(val)).suzentFont(PresentationTokens.typeCaption, weight: .semibold, design: .monospaced)
                            }
                            GeometryReader { proxy in
                                Rectangle().fill(color)
                                    .frame(width: proxy.size.width * CGFloat(fraction))
                            }
                            .frame(height: series.count > 1 ? 5 : 6)
                            .background(Color.suzentSelection)
                            .clipShape(RoundedRectangle(cornerRadius: 3, style: .continuous))
                        }
                    }
                }
            }
        }
        .padding(12)
        .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
    }
}

private struct SurfaceCallout: View {
    let title: String?
    let content: String
    let tone: String?
    let markdown: Bool

    private var accent: Color {
        switch tone {
        case "success": Color.green
        case "warning": Color.orange
        case "error": Color.red
        case "neutral": Color.suzentMuted
        default: Color.blue
        }
    }

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Rectangle().fill(accent).frame(width: 3)
            VStack(alignment: .leading, spacing: 4) {
                if let title, !title.isEmpty {
                    Text(title).suzentFont(PresentationTokens.typeControl, weight: .semibold)
                }
                if markdown { SuzentMarkdown(text: content) } else { Text(content).font(.subheadline) }
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(accent.opacity(0.08), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
    }
}

private struct SurfaceTimeline: View {
    let events: [A2UITimelineItem]

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            ForEach(Array(events.enumerated()), id: \.offset) { _, event in
                HStack(alignment: .top, spacing: 10) {
                    let color: Color = switch event.status {
                    case "active": .blue
                    case "error": .red
                    case "pending": Color.suzentMuted
                    default: .green
                    }
                    Circle().fill(event.status == "pending" ? Color.clear : color)
                        .overlay(Circle().strokeBorder(color, lineWidth: 1.5))
                        .frame(width: 10, height: 10).padding(.top, 5)
                    VStack(alignment: .leading, spacing: 2) {
                        HStack {
                            Text(event.title).font(.subheadline.weight(.semibold))
                            Spacer()
                            if let time = event.time, !time.isEmpty {
                                Text(time).suzentFont(PresentationTokens.typeCaption, design: .monospaced).foregroundStyle(Color.suzentMuted)
                            }
                        }
                        if let desc = event.description, !desc.isEmpty {
                            Text(desc).suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                        }
                    }
                }
            }
        }
    }
}

private struct SurfaceKeyValue: View {
    let entries: [A2UIKeyValueItem]
    let layout: String?

    private func isCompact(_ value: String) -> Bool {
        let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
        let ascii = trimmed.unicodeScalars.allSatisfy { $0.isASCII }
        return ascii ? trimmed.count <= 20 : trimmed.count <= 8
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(entries.enumerated()), id: \.offset) { idx, entry in
                if idx > 0 { Rectangle().fill(Color.suzentRowDivider).frame(height: 1) }
                if isCompact(entry.value) {
                    HStack(alignment: .firstTextBaseline, spacing: 12) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(entry.label).suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                            if let hint = entry.hint, !hint.isEmpty {
                                Text(hint).font(.caption2).foregroundStyle(Color.suzentMuted)
                            }
                        }
                        Spacer()
                        Text(entry.value).suzentFont(PresentationTokens.typeLabel, weight: .semibold, design: .monospaced)
                            .multilineTextAlignment(.trailing)
                            .textSelection(.enabled)
                    }
                    .padding(.vertical, 8)
                } else {
                    VStack(alignment: .leading, spacing: 3) {
                        Text(entry.label).suzentFont(PresentationTokens.typeCaption, weight: .semibold).foregroundStyle(Color.suzentMuted)
                        Text(entry.value).font(.subheadline).textSelection(.enabled)
                        if let hint = entry.hint, !hint.isEmpty {
                            Text(hint).font(.caption2).foregroundStyle(Color.suzentMuted)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.vertical, 8)
                }
            }
        }
    }
}

private struct SurfaceImage: View {
    let src: String
    let alt: String
    let caption: String?
    let subtitle: String?
    let aspect: String?

    private var aspectRatio: CGFloat? {
        switch aspect {
        case "square": 1
        case "video", "wide": 16 / 9
        case "portrait": 3 / 4
        default: nil
        }
    }

    var body: some View {
        if let url = URL(string: src.trimmingCharacters(in: .whitespacesAndNewlines)),
           ["http", "https"].contains(url.scheme?.lowercased() ?? "") {
            VStack(spacing: 6) {
                AsyncImage(url: url) { phase in
                    switch phase {
                    case .success(let image):
                        if let ratio = aspectRatio {
                            image.resizable().scaledToFill().aspectRatio(ratio, contentMode: .fill).clipped()
                        } else {
                            image.resizable().scaledToFit()
                        }
                    default:
                        Color.suzentSelection.frame(height: 120)
                    }
                }
                .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: 8, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
                .accessibilityLabel(alt.isEmpty ? (caption ?? "") : alt)
                if let caption, !caption.isEmpty {
                    Text(caption).suzentFont(PresentationTokens.typeControl, weight: .semibold)
                }
                if let subtitle, !subtitle.isEmpty {
                    Text(subtitle).suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted)
                }
            }
        }
    }
}

/// Agent HTML in an isolated web view: no cookies or storage shared with anything, links open outside the app,
/// and `postMessage({type: 'a2ui:action'})` reaches the agent like a button.
private struct SurfaceHTML: View {
    let html: String
    let fixedHeight: Double?
    let interactive: Bool
    let act: (String, [String: JSONValue]) async -> Bool
    @State private var measured: CGFloat?
    @State private var revealed = false
    /// A page already measured was shown before and is cached, so only a first load gets the placeholder.
    @State private var firstLoad: Bool

    init(html: String, fixedHeight: Double?, interactive: Bool, act: @escaping (String, [String: JSONValue]) async -> Bool) {
        self.html = html
        self.fixedHeight = fixedHeight
        self.interactive = interactive
        self.act = act
        _firstLoad = State(initialValue: SurfacePages.shared.height(html) == nil)
    }

    var body: some View {
        let waiting = firstLoad && !revealed
        // The agent's height is only a first guess until the page reports its content height; a page seen before
        // starts at the height it last measured, so scrolling back to it does not jump.
        ZStack {
            HTMLWebView(html: html, interactive: interactive, act: act) { measured = $0 }
                .opacity(waiting ? 0 : 1)
            if waiting { SuzentShimmer().transition(.opacity) }
        }
        .frame(height: measured ?? SurfacePages.shared.height(html) ?? fixedHeight.map { CGFloat($0) } ?? 120)
        .onChange(of: measured != nil) { _, loaded in
            guard loaded, !revealed else { return }
            withAnimation(.easeOut(duration: 0.22)) { revealed = true }
        }
    }
}

/// Connects a cached page to whichever view is showing it now, and handles its messages and navigation.
private final class SurfaceBridge: NSObject, WKScriptMessageHandler, WKNavigationDelegate {
    let html: String
    var interactive = false
    var act: (String, [String: JSONValue]) async -> Bool = { _, _ in false }
    var resize: (CGFloat) -> Void = { _ in }
    init(html: String) { self.html = html }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let text = message.body as? String,
              let body = try? JSONDecoder().decode([String: JSONValue].self, from: Data(text.utf8)) else { return }
        switch body["kind"]?.text {
        case "height":
            guard case .number(let value) = body["height"] else { return }
            let height = min(max(CGFloat(value), 40), 5000)
            Task { @MainActor in SurfacePages.shared.remember(html, height: height) }
            resize(height)
        case "action":
            guard interactive, let action = body["action"]?.text, !action.isEmpty else { return }
            var context: [String: JSONValue] = [:]
            if case .object(let values) = body["context"] { context = values }
            let act = act
            Task { @MainActor in _ = await act(action, context) }
        default: break
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
        // The surface's own document loads in place; anything the user follows opens in the browser.
        if action.navigationType == .linkActivated, let url = action.request.url, ["http", "https", "mailto"].contains(url.scheme ?? "") {
            UIApplication.shared.open(url)
            decisionHandler(.cancel)
        } else if action.targetFrame?.isMainFrame == true, action.navigationType != .other {
            decisionHandler(.cancel)
        } else { decisionHandler(.allow) }
    }
}

/// Loaded pages and their content heights, kept while their reply scrolls off screen. The transcript drops
/// off-screen rows, so without this every return reloaded the page (a blank flash) and re-measured it (a jump).
@MainActor private final class SurfacePages {
    static let shared = SurfacePages()
    private let limit = 4
    private var pages: [(html: String, view: WKWebView, bridge: SurfaceBridge)] = []
    private var heights: [String: CGFloat] = [:]
    private var heightOrder: [String] = []

    func height(_ html: String) -> CGFloat? { heights[html] }

    func remember(_ html: String, height: CGFloat) {
        if heights.updateValue(height, forKey: html) == nil { heightOrder.append(html) }
        if heightOrder.count > 32 { heights[heightOrder.removeFirst()] = nil }
    }

    func obtain(_ html: String) -> (WKWebView, SurfaceBridge) {
        if let index = pages.firstIndex(where: { $0.html == html }) {
            let page = pages.remove(at: index)
            pages.append(page)
            return (page.view, page.bridge)
        }
        let bridge = SurfaceBridge(html: html)
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.userContentController.add(bridge, name: "surface")
        let view = WKWebView(frame: .zero, configuration: configuration)
        view.navigationDelegate = bridge
        view.isOpaque = false
        view.backgroundColor = .clear
        view.scrollView.isScrollEnabled = false
        view.loadHTMLString(surfaceHTMLDocument(html), baseURL: nil)
        pages.append((html, view, bridge))
        // Pages on screen stay; the cache may run over its limit until one scrolls away.
        while pages.count > limit, let index = pages.firstIndex(where: { $0.view.superview == nil && $0.html != html }) {
            let page = pages.remove(at: index)
            page.view.stopLoading()
            page.view.configuration.userContentController.removeScriptMessageHandler(forName: "surface")
        }
        return (view, bridge)
    }
}

private struct HTMLWebView: UIViewRepresentable {
    let html: String
    let interactive: Bool
    let act: (String, [String: JSONValue]) async -> Bool
    let resize: (CGFloat) -> Void

    /// Hosts the cached page, so swapping the page for another surface replaces the subview, not this container.
    func makeUIView(context: Context) -> UIView {
        let container = UIView()
        container.backgroundColor = .clear
        attach(to: container)
        return container
    }

    func updateUIView(_ container: UIView, context: Context) { attach(to: container) }

    private func attach(to container: UIView) {
        let (view, bridge) = SurfacePages.shared.obtain(html)
        bridge.interactive = interactive
        bridge.act = act
        bridge.resize = resize
        guard view.superview !== container else { return }
        container.subviews.forEach { $0.removeFromSuperview() }
        view.frame = container.bounds
        view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        container.addSubview(view)
    }
}

private extension String {
    var nilIfEmpty: String? { isEmpty ? nil : self }
}
