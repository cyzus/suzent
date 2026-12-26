import Foundation

/// An agent-rendered surface (desktop A2UI): a component tree shown in the chat.
public struct A2UISurface: Decodable, Sendable, Equatable, Identifiable {
    public let id: String
    public let title: String?
    public let component: A2UIComponent
    public let target: String?
    public let rev: Double?
    /// Rendered by ask_question: the agent waits for the answer instead of a new message.
    public let deferred: Bool?

    public var isDeferred: Bool { deferred == true }

    /// The title worth showing: older desktops sent a question form's internal id as its title.
    public var displayTitle: String? { title.flatMap { $0.isEmpty || $0 == id ? nil : $0 } }

    /// One asking of a question form; the id alone repeats when the same form is asked again.
    public struct Asking: Hashable, Sendable {
        public let id: String
        public let rev: Double?
    }

    /// Set for ask_question's forms only.
    public var asking: Asking? {
        guard case .form(_, _, "submit_question", _) = component else { return nil }
        return Asking(id: id, rev: rev)
    }

    private enum Keys: String, CodingKey { case id, title, component, target, rev, deferred }

    /// A malformed surface degrades to an empty one instead of failing the message that carries it.
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: Keys.self)
        id = (try? c.decodeIfPresent(String.self, forKey: .id)) ?? ""
        title = try? c.decodeIfPresent(String.self, forKey: .title)
        component = (try? c.decode(A2UIComponent.self, forKey: .component)) ?? .unknown("")
        target = try? c.decodeIfPresent(String.self, forKey: .target)
        rev = try? c.decodeIfPresent(Double.self, forKey: .rev)
        deferred = try? c.decodeIfPresent(Bool.self, forKey: .deferred)
    }
}

/// Decodes one child, keeping its siblings when it is malformed.
private struct LossyComponent: Decodable {
    let value: A2UIComponent
    init(from decoder: Decoder) throws { value = (try? A2UIComponent(from: decoder)) ?? .unknown("") }
}

public struct A2UITableColumn: Decodable, Sendable, Equatable {
    public let key: String
    public let label: String
}

public struct A2UIFormField: Decodable, Sendable, Equatable {
    public let name: String
    public let label: String
    public let type: String?
    public let options: [String]?
    public let allowFreeText: Bool?
    public let required: Bool?
    public let `default`: JSONValue?
    public let placeholder: String?

    enum CodingKeys: String, CodingKey {
        case name, label, type, options, required, placeholder, `default`
        case allowFreeText = "allow_free_text"
    }

    public var kind: String { type ?? "text" }
}

public struct A2UITabItem: Decodable, Sendable, Equatable {
    public let id: String?
    public let label: String
    public let children: [A2UIComponent]

    private enum Keys: String, CodingKey { case id, label, children }

    public init(id: String? = nil, label: String, children: [A2UIComponent]) {
        self.id = id
        self.label = label
        self.children = children
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: Keys.self)
        id = try c.decodeIfPresent(String.self, forKey: .id)
        label = try c.decode(String.self, forKey: .label)
        children = (try c.decodeIfPresent([LossyComponent].self, forKey: .children) ?? []).map(\.value)
    }
}

public struct A2UIChartSeries: Decodable, Sendable, Equatable {
    public let name: String
    public let values: [Double]
    public let color: String?
}

public struct A2UITimelineItem: Decodable, Sendable, Equatable {
    public let title: String
    public let time: String?
    public let description: String?
    public let status: String?
}

public struct A2UIKeyValueItem: Decodable, Sendable, Equatable {
    public let label: String
    public let value: String
    public let hint: String?
    public let copyable: Bool?
}

public indirect enum A2UIComponent: Decodable, Sendable, Equatable {
    case text(content: String, variant: String?, markdown: Bool)
    case badge(label: String, color: String?)
    case button(label: String, action: String, context: [String: JSONValue], variant: String?, disabled: Bool)
    case table(columns: [A2UITableColumn], rows: [[String: JSONValue]], sortable: Bool = false, searchable: Bool = false)
    /// `paged` (ask_question) shows one field at a time, as on the desktop.
    case form(fields: [A2UIFormField], submitLabel: String?, action: String, paged: Bool)
    case list(items: [String], ordered: Bool)
    case progress(value: Double, label: String?)
    case divider
    case metric(label: String, value: String, delta: String?, trend: String?, caption: String?, sparkline: [Double]?)
    case chart(chartType: String, title: String?, labels: [String], series: [A2UIChartSeries], unit: String?, height: Double?)
    case callout(title: String?, content: String, tone: String?, markdown: Bool)
    case timeline(events: [A2UITimelineItem])
    case kv(entries: [A2UIKeyValueItem], layout: String?)
    case image(src: String, alt: String, caption: String?, subtitle: String?, aspect: String?)
    case html(html: String, height: Double?)
    case card(title: String?, children: [A2UIComponent])
    case columns(children: [A2UIComponent], ratios: [Double]?)
    case stack(children: [A2UIComponent], gap: String?)
    case tabs(tabs: [A2UITabItem], defaultTab: String?)
    case collapsible(title: String, summary: String?, defaultOpen: Bool, children: [A2UIComponent])
    /// A component this app version does not know; it renders nothing rather than failing the whole surface.
    case unknown(String)

    private enum Keys: String, CodingKey {
        case type, content, variant, markdown, label, color, action, context, disabled, columns, rows
        case sortable, searchable, tabs, summary
        case delta, trend, caption, sparkline, labels, series, unit, tone, events, entries, layout
        case src, alt, subtitle, aspect
        case fields, items, ordered, value, html, height, title, children, ratios, gap, paged
        case submitLabel = "submit_label"
        case defaultTab = "default_tab"
        case defaultOpen = "default_open"
        case chartType = "chart_type"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: Keys.self)
        let type = try c.decode(String.self, forKey: .type)
        func children() throws -> [A2UIComponent] { (try c.decodeIfPresent([LossyComponent].self, forKey: .children) ?? []).map(\.value) }
        switch type {
        case "text":
            self = .text(content: try c.decodeIfPresent(String.self, forKey: .content) ?? "",
                         variant: try c.decodeIfPresent(String.self, forKey: .variant),
                         markdown: try c.decodeIfPresent(Bool.self, forKey: .markdown) ?? false)
        case "badge": self = .badge(label: try c.decode(String.self, forKey: .label), color: try c.decodeIfPresent(String.self, forKey: .color))
        case "button":
            self = .button(label: try c.decode(String.self, forKey: .label), action: try c.decode(String.self, forKey: .action),
                           context: try c.decodeIfPresent([String: JSONValue].self, forKey: .context) ?? [:],
                           variant: try c.decodeIfPresent(String.self, forKey: .variant),
                           disabled: try c.decodeIfPresent(Bool.self, forKey: .disabled) ?? false)
        case "table":
            self = .table(columns: try c.decodeIfPresent([A2UITableColumn].self, forKey: .columns) ?? [],
                          rows: try c.decodeIfPresent([[String: JSONValue]].self, forKey: .rows) ?? [],
                          sortable: try c.decodeIfPresent(Bool.self, forKey: .sortable) ?? false,
                          searchable: try c.decodeIfPresent(Bool.self, forKey: .searchable) ?? false)
        case "form":
            self = .form(fields: try c.decodeIfPresent([A2UIFormField].self, forKey: .fields) ?? [],
                         submitLabel: try c.decodeIfPresent(String.self, forKey: .submitLabel),
                         action: try c.decodeIfPresent(String.self, forKey: .action) ?? "submit",
                         paged: (try? c.decodeIfPresent(Bool.self, forKey: .paged)) ?? false)
        case "list": self = .list(items: try c.decodeIfPresent([String].self, forKey: .items) ?? [], ordered: try c.decodeIfPresent(Bool.self, forKey: .ordered) ?? false)
        case "progress": self = .progress(value: try c.decodeIfPresent(Double.self, forKey: .value) ?? 0, label: try c.decodeIfPresent(String.self, forKey: .label))
        case "divider": self = .divider
        case "metric":
            let valText = (try? c.decode(String.self, forKey: .value))
                ?? (try? c.decode(JSONValue.self, forKey: .value).displayText) ?? ""
            self = .metric(label: try c.decodeIfPresent(String.self, forKey: .label) ?? "",
                           value: valText,
                           delta: try c.decodeIfPresent(String.self, forKey: .delta),
                           trend: try c.decodeIfPresent(String.self, forKey: .trend),
                           caption: try c.decodeIfPresent(String.self, forKey: .caption),
                           sparkline: try c.decodeIfPresent([Double].self, forKey: .sparkline))
        case "chart":
            self = .chart(chartType: try c.decodeIfPresent(String.self, forKey: .chartType) ?? "bar",
                          title: try c.decodeIfPresent(String.self, forKey: .title),
                          labels: try c.decodeIfPresent([String].self, forKey: .labels) ?? [],
                          series: try c.decodeIfPresent([A2UIChartSeries].self, forKey: .series) ?? [],
                          unit: try c.decodeIfPresent(String.self, forKey: .unit),
                          height: try c.decodeIfPresent(Double.self, forKey: .height))
        case "callout":
            self = .callout(title: try c.decodeIfPresent(String.self, forKey: .title),
                            content: try c.decodeIfPresent(String.self, forKey: .content) ?? "",
                            tone: try c.decodeIfPresent(String.self, forKey: .tone),
                            markdown: try c.decodeIfPresent(Bool.self, forKey: .markdown) ?? true)
        case "timeline":
            self = .timeline(events: try c.decodeIfPresent([A2UITimelineItem].self, forKey: .events) ?? [])
        case "kv":
            self = .kv(entries: try c.decodeIfPresent([A2UIKeyValueItem].self, forKey: .entries) ?? [],
                       layout: try c.decodeIfPresent(String.self, forKey: .layout))
        case "image":
            self = .image(src: try c.decodeIfPresent(String.self, forKey: .src) ?? "",
                          alt: try c.decodeIfPresent(String.self, forKey: .alt) ?? "",
                          caption: try c.decodeIfPresent(String.self, forKey: .caption),
                          subtitle: try c.decodeIfPresent(String.self, forKey: .subtitle),
                          aspect: try c.decodeIfPresent(String.self, forKey: .aspect))
        case "html": self = .html(html: try c.decodeIfPresent(String.self, forKey: .html) ?? "", height: try c.decodeIfPresent(Double.self, forKey: .height))
        case "card": self = .card(title: try c.decodeIfPresent(String.self, forKey: .title), children: try children())
        case "columns": self = .columns(children: try children(), ratios: try c.decodeIfPresent([Double].self, forKey: .ratios))
        case "stack": self = .stack(children: try children(), gap: try c.decodeIfPresent(String.self, forKey: .gap))
        case "tabs":
            self = .tabs(tabs: try c.decodeIfPresent([A2UITabItem].self, forKey: .tabs) ?? [],
                         defaultTab: try c.decodeIfPresent(String.self, forKey: .defaultTab))
        case "collapsible":
            self = .collapsible(title: try c.decodeIfPresent(String.self, forKey: .title) ?? "",
                                summary: try c.decodeIfPresent(String.self, forKey: .summary),
                                defaultOpen: try c.decodeIfPresent(Bool.self, forKey: .defaultOpen) ?? false,
                                children: try children())
        default: self = .unknown(type)
        }
    }

    public var typeName: String {
        switch self {
        case .text: "text"
        case .badge: "badge"
        case .button: "button"
        case .table: "table"
        case .form: "form"
        case .list: "list"
        case .progress: "progress"
        case .divider: "divider"
        case .metric: "metric"
        case .chart: "chart"
        case .callout: "callout"
        case .timeline: "timeline"
        case .kv: "kv"
        case .image: "image"
        case .html: "html"
        case .card: "card"
        case .columns: "columns"
        case .stack: "stack"
        case .tabs: "tabs"
        case .collapsible: "collapsible"
        case .unknown: "unknown"
        }
    }

    /// Every component in the tree, depth first, this one included.
    public var flattened: [A2UIComponent] {
        switch self {
        case .card(_, let children), .columns(let children, _), .stack(let children, _), .collapsible(_, _, _, let children):
            [self] + children.flatMap(\.flattened)
        case .tabs(let tabs, _):
            [self] + tabs.flatMap { $0.children.flatMap(\.flattened) }
        default: [self]
        }
    }
}

extension JSONValue: Equatable {
    public static func == (lhs: JSONValue, rhs: JSONValue) -> Bool {
        switch (lhs, rhs) {
        case let (.string(a), .string(b)): a == b
        case let (.number(a), .number(b)): a == b
        case let (.bool(a), .bool(b)): a == b
        case let (.object(a), .object(b)): a == b
        case let (.array(a), .array(b)): a == b
        case (.null, .null): true
        default: false
        }
    }

    /// How a value reads in a table cell or a question answer.
    public var displayText: String {
        switch self {
        case .string(let value): value
        case .number(let value): value.rounded() == value && abs(value) < 1e15 ? String(Int64(value)) : String(value)
        case .bool(let value): value ? "true" : "false"
        case .null: ""
        case .array(let values): values.map(\.displayText).joined(separator: ", ")
        case .object: (try? String(data: JSONEncoder().encode(self), encoding: .utf8)) ?? ""
        }
    }

    var foundationValue: Any {
        switch self {
        case .string(let value): value
        case .number(let value): value.rounded() == value && abs(value) < 1e15 ? Int64(value) as Any : value
        case .bool(let value): value
        case .null: NSNull()
        case .array(let values): values.map(\.foundationValue)
        case .object(let values): values.mapValues(\.foundationValue)
        }
    }
}

/// What the agent reads when a button or form on an ordinary surface is used: the desktop's canvas message.
public func canvasActionMessage(action: String, context: [String: JSONValue], surfaceID: String) -> String {
    var rest = context
    let label = rest.removeValue(forKey: "button_label")?.displayText
    if !surfaceID.isEmpty, rest["surface_id"] == nil { rest["surface_id"] = .string(surfaceID) }
    var message = "[canvas: \(action)]"
    if let label, !label.isEmpty { message += " \"\(label)\"" }
    if !rest.isEmpty { message += " " + compactJSON(rest) }
    return message
}

/// Askings of question forms the user has written since, which are not offered again (desktop `isAnsweredQuestion`).
public func answeredQuestions(_ messages: [ChatMessage]) -> Set<A2UISurface.Asking> {
    guard let lastUser = messages.lastIndex(where: { $0.role == "user" }) else { return [] }
    return Set(messages.prefix(lastUser).flatMap(\.parts).compactMap { $0.surface?.asking })
}

/// A question form that did not hold the turn open is answered as the user's next message. A question left
/// blank says so with `skipped`, so it cannot be mistaken for a lost answer.
public func questionAnswerText(_ context: [String: JSONValue], skipped: String) -> String {
    if let label = context["button_label"]?.displayText.trimmingCharacters(in: .whitespacesAndNewlines), !label.isEmpty { return label }
    return context.filter { $0.key != "button_label" && $0.key != "surface_id" }
        .sorted { $0.key < $1.key }
        .map { question, value in
            let answer = value.displayText.trimmingCharacters(in: .whitespacesAndNewlines)
            return "\(question): \(answer.isEmpty ? skipped : answer)"
        }
        .joined(separator: "\n")
}

/// What a blocked ask_question receives: the form values, or the pressed button's label as `answer`.
public func deferredAnswer(_ context: [String: JSONValue]) -> [String: JSONValue] {
    var answer = context
    if let label = answer.removeValue(forKey: "button_label") { answer["answer"] = label }
    return answer
}

/// The label of a user message that came from a surface action, or nil for an ordinary message.
public func canvasActionLabel(_ text: String) -> String? {
    guard let match = text.firstMatch(of: /^\[canvas: ([^\]]+)\](?: "([^"]*)")?/) else { return nil }
    if let label = match.2, !label.isEmpty { return String(label) }
    return String(match.1)
}

public func compactJSON(_ value: [String: JSONValue]) -> String {
    let object = value.mapValues(\.foundationValue)
    guard let data = try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys, .withoutEscapingSlashes]) else { return "{}" }
    return String(data: data, encoding: .utf8) ?? "{}"
}

extension JSONValue {
    /// A surface carried inside a stream event or a message part.
    func decodeSurface() -> A2UISurface? {
        guard let data = try? JSONEncoder().encode(self) else { return nil }
        return try? JSONDecoder().decode(A2UISurface.self, from: data)
    }
}

public let surfaceHTMLCSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'; object-src 'none'"

/// Agent HTML written for a desktop iframe, made to fit a phone reply: strict CSP blocking silent network
/// exfiltration, Suzent design tokens, a phone viewport, standards mode, and the desktop's auto-size shim.
/// It reports `{kind: "height"}` as content grows (fonts, images, script output) and forwards
/// `postMessage({type: "a2ui:action"})` as `{kind: "action"}`. Phones always size to content: a fixed
/// height would need scrolling inside the page, which the chat's own scroll takes over.
public func surfaceHTMLDocument(_ html: String) -> String {
    var document = html
    let doctype = document.range(of: #"^\s*<!doctype[^>]*>"#, options: [.regularExpression, .caseInsensitive])
    var head = #"<meta http-equiv="Content-Security-Policy" content="\#(surfaceHTMLCSP)">"#
    if document.range(of: #"<meta[^>]+name=["']?viewport"#, options: [.regularExpression, .caseInsensitive]) == nil {
        head += #"<meta name="viewport" content="width=device-width, initial-scale=1">"#
    }
    // Phone defaults come before the agent's markup and match nothing more specific than a bare tag, so any style
    // the agent wrote wins. They go after the agent's doctype, which has to stay first.
    head += surfaceHTMLBaseStyle
    if document.range(of: #"<style|<link[^>]+stylesheet"#, options: [.regularExpression, .caseInsensitive]) == nil {
        head += surfaceHTMLControlStyle
    }
    if let doctype { document.insert(contentsOf: head, at: doctype.upperBound) } else { document = "<!DOCTYPE html>\n" + head + document }
    return document + "\n" + surfaceHTMLShim
}

/// Every page on a phone: Suzent design tokens, the system font, and pictures that fit.
let surfaceHTMLBaseStyle = #"<style>:root{color-scheme:light dark;--suzent-bg:#fafafa;--suzent-surface:#ffffff;--suzent-surface-subtle:#f5f5f5;--suzent-fg:#18181b;--suzent-fg-muted:#52525b;--suzent-border:#d4d4d8;--suzent-border-subtle:#e5e5e5;--suzent-accent:#18181b;--suzent-accent-fg:#ffffff;--suzent-success:#15803d;--suzent-warning:#a16207;--suzent-error:#b91c1c;--suzent-info:#1d4ed8;--suzent-font-sans:-apple-system,system-ui,Roboto,sans-serif;--suzent-font-mono:ui-monospace,SFMono-Regular,Menlo,monospace;--suzent-radius:6px}@media (prefers-color-scheme:dark){:root{--suzent-bg:#18181b;--suzent-surface:#27272a;--suzent-surface-subtle:#1f1f23;--suzent-fg:#f4f4f5;--suzent-fg-muted:#a1a1aa;--suzent-border:#3f3f46;--suzent-border-subtle:#27272a;--suzent-accent:#f4f4f5;--suzent-accent-fg:#18181b;--suzent-success:#86efac;--suzent-warning:#fde047;--suzent-error:#fca5a5;--suzent-info:#93c5fd}}:where(body){margin:0;font:15px/1.45 var(--suzent-font-sans);color:var(--suzent-fg);-webkit-text-size-adjust:100%}:where(img,svg,video,canvas){max-width:100%;height:auto}:where(body){accent-color:var(--suzent-accent)}</style>"#

/// What unstyled controls look like on a phone: soft gray controls and a dark submit button, as the native cards draw
/// them. Only for a page with no styles of its own: it would otherwise round corners the page drew square, and only
/// where the page filled them in.
let surfaceHTMLControlStyle = #"<style>:where(button,input,select,textarea){font:inherit;color:inherit}:where(button){min-height:44px;padding:0 16px;border:0;border-radius:10px;background:rgba(127,127,127,.14);font-weight:600}:where(button[type=submit],button.primary){background:#18181b;color:#fff}@media (prefers-color-scheme:dark){:where(button[type=submit],button.primary){background:#f4f4f5;color:#18181b}}:where(button:active){opacity:.75}:where(input,select,textarea){padding:10px 12px;border:0;border-radius:10px;background:rgba(127,127,127,.1)}:where(table){border-collapse:collapse}:where(th,td){padding:6px 8px;border-bottom:1px solid rgba(127,127,127,.2);text-align:left}:where(th){font-weight:600}:where(a){color:#0066ff}@media (prefers-color-scheme:dark){:where(a){color:#5c9dff}}</style>"#

let surfaceHTMLShim = #"""
<style>html, body { height: auto !important; min-height: 0 !important; }</style>
<script>
(function () {
  function post(body) {
    var text = JSON.stringify(body);
    if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.surface) window.webkit.messageHandlers.surface.postMessage(text);
    else if (window.SuzentSurface) window.SuzentSurface.post(text);
  }
  window.addEventListener('message', function (event) {
    var data = event.data;
    if (data && data.type === 'a2ui:action' && typeof data.action === 'string') post({ kind: 'action', action: data.action, context: data.context || {} });
  });
  var pending = false;
  var previous = 0;
  function measure() {
    pending = false;
    var body = document.body;
    if (!body || !document.documentElement.clientWidth) return;
    var style = getComputedStyle(body);
    var height = Math.ceil(Math.max(body.scrollHeight, body.getBoundingClientRect().height) + (parseFloat(style.marginTop) || 0) + (parseFloat(style.marginBottom) || 0));
    if (height > 0 && height !== previous) { previous = height; post({ kind: 'height', height: height }); }
  }
  function schedule() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(measure);
  }
  window.addEventListener('load', schedule);
  window.addEventListener('resize', schedule);
  document.addEventListener('load', schedule, true);
  if (window.ResizeObserver) {
    var observer = new ResizeObserver(schedule);
    observer.observe(document.documentElement);
    observer.observe(document.body);
  }
  new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true, attributes: true, characterData: true });
  if (document.fonts) document.fonts.ready.then(schedule);
  schedule();
})();
</script>
"""#
