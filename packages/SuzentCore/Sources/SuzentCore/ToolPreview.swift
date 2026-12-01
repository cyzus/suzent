import Foundation

/// What an expanded tool step shows: its input, a one-line status, and a typed body instead of raw JSON.
public struct ToolPreview: Sendable, Equatable {
    public let input: ToolInput?
    public let status: ToolStatus?
    public let failed: Bool
    public let body: ToolBody?
}

/// `main` is the argument the call is about; `fields` are the rest as label and value.
public struct ToolInput: Sendable, Equatable {
    public let main: String
    public let code: Bool
    public let fields: [ToolField]
}

public struct ToolField: Sendable, Equatable, Hashable {
    public let label: String
    public let value: String
}

public enum ToolStatus: Sendable, Equatable {
    case exit(Int)
    case lines(start: Int, end: Int, total: Int)
    case matches(count: Int, files: Int?)
    case results(Int)
    case fileChange(created: Bool, added: Int, removed: Int)
    case agent(String)
    case error(String)
}

public enum ToolBody: Sendable, Equatable {
    case code(String)
    case prose(String)
    case diff([DiffLine], more: Int)
    case items([ToolItem], more: Int)
}

public struct DiffLine: Sendable, Equatable, Hashable {
    public let kind: Character
    public let text: String
}

public struct ToolItem: Sendable, Equatable, Hashable {
    public let title: String
    public var detail: String = ""
    public var url: String = ""
}

private let maxItems = 10
private let maxDiffLines = 160
private let mainArgKeys = ["query", "q", "command", "cmd", "url", "path", "file_path", "pattern", "prompt", "content", "text", "description"]
private let commandTools: Set<String> = ["run_command", "start_command", "check_command", "stop_command"]

private struct Envelope {
    let success: Bool?
    let message: String?
    let errorCode: String?
    let metadata: [String: Any]?
}

private func decode(_ raw: String) -> Any? {
    var value: Any = raw
    for attempt in 0..<3 {
        guard let text = value as? String else { return value }
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.first.map({ "{[\"".contains($0) }) == true,
              let next = try? JSONSerialization.jsonObject(with: Data(trimmed.utf8), options: [.fragmentsAllowed]) else { return attempt == 0 ? nil : value }
        value = next
    }
    return value
}

private func envelope(_ raw: String) -> Envelope? {
    guard let value = decode(raw) as? [String: Any],
          value["success"] != nil || value["message"] != nil || value["metadata"] != nil else { return nil }
    return Envelope(success: (value["success"] as? NSNumber).flatMap { CFGetTypeID($0) == CFBooleanGetTypeID() ? $0.boolValue : nil },
                    message: value["message"] as? String,
                    errorCode: (value["error_code"] as? String).flatMap { $0.isEmpty ? nil : $0 },
                    metadata: value["metadata"] as? [String: Any])
}

private func int(_ object: [String: Any]?, _ keys: String...) -> Int? {
    for key in keys { if let number = object?[key] as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID() { return number.intValue } }
    return nil
}

private func text(_ object: [String: Any]?, _ keys: String...) -> String? {
    for key in keys { if let value = object?[key] as? String, !value.trimmingCharacters(in: .whitespaces).isEmpty { return value } }
    return nil
}

private func scalar(_ value: Any?) -> String? {
    switch value {
    case let string as String: return string.trimmingCharacters(in: .whitespaces).isEmpty ? nil : string
    case let number as NSNumber: return CFGetTypeID(number) == CFBooleanGetTypeID() ? (number.boolValue ? "true" : "false") : number.stringValue
    case let array as [Any]:
        let joined = array.compactMap(scalar).joined(separator: ", ")
        return joined.isEmpty ? nil : joined
    default: return nil
    }
}

private func firstLine(_ value: String) -> String {
    String((value.split(separator: "\n", omittingEmptySubsequences: false).first.map(String.init) ?? value).prefix(200))
}

private func input(_ tool: String, _ raw: String) -> ToolInput? {
    guard !raw.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return nil }
    guard let args = decode(raw) as? [String: Any] else { return ToolInput(main: raw.trimmingCharacters(in: .whitespacesAndNewlines), code: true, fields: []) }
    let preferred: [String]
    switch tool {
    case _ where commandTools.contains(tool): preferred = ["content", "command", "cmd", "script", "command_id"]
    case "run_code": preferred = ["code"]
    case "read_file", "write_file", "edit_file": preferred = ["file_path", "path"]
    case "glob_search", "grep_search": preferred = ["pattern"]
    case "agent": preferred = ["description", "prompt"]
    case "browser_action": preferred = ["command"]
    default: preferred = mainArgKeys
    }
    let mainKey = preferred.first { scalar(args[$0]) != nil }
    let code = commandTools.contains(tool) || tool == "run_code"
    // Bodies already show what a file write or edit puts in, so the input stays to the path.
    var hidden: Set<String> = []
    if ["write_file", "edit_file"].contains(tool) { hidden.formUnion(["content", "old_string", "new_string"]) }
    if commandTools.contains(tool) { hidden.insert("description") }
    let fields = args.keys.sorted().filter { $0 != mainKey && !hidden.contains($0) }.compactMap { key in
        scalar(args[key]).map { ToolField(label: key.replacingOccurrences(of: "_", with: " "), value: firstLine($0)) }
    }
    guard let mainKey, let main = scalar(args[mainKey]) else { return fields.isEmpty ? nil : ToolInput(main: "", code: false, fields: fields) }
    return ToolInput(main: main, code: code, fields: fields)
}

/// A short line diff: the unchanged head and tail are trimmed, the changed middle is shown as removed then added.
/// The file change a pending edit or write would make, read from its arguments alone.
public func approvalChange(name: String, args: String) -> ToolBody? {
    guard ["edit_file", "write_file"].contains(canonicalActivityTool(name)),
          let values = decode(args) as? [String: Any],
          let new = (values["new_string"] ?? values["content"]) as? String else { return nil }
    return lineDiff(values["old_string"] as? String ?? "", new)
}

public func lineDiff(_ old: String, _ new: String) -> ToolBody {
    let before = old.components(separatedBy: "\n")
    let after = new.isEmpty && old.isEmpty ? [] : new.components(separatedBy: "\n")
    let previous = old.isEmpty ? [] : before
    var head = 0
    while head < previous.count && head < after.count && previous[head] == after[head] { head += 1 }
    var tail = 0
    while tail < previous.count - head && tail < after.count - head && previous[previous.count - 1 - tail] == after[after.count - 1 - tail] { tail += 1 }
    let context = 2
    var lines = previous[max(0, head - context)..<head].map { DiffLine(kind: " ", text: $0) }
    lines += previous[head..<(previous.count - tail)].map { DiffLine(kind: "-", text: $0) }
    lines += after[head..<(after.count - tail)].map { DiffLine(kind: "+", text: $0) }
    lines += after[(after.count - tail)..<min(after.count, after.count - tail + context)].map { DiffLine(kind: " ", text: $0) }
    return .diff(Array(lines.prefix(maxDiffLines)), more: max(0, lines.count - maxDiffLines))
}

private func unifiedDiff(_ text: String) -> ToolBody? {
    guard text.drop(while: { $0.isWhitespace }).hasPrefix("--- ") else { return nil }
    let lines = text.components(separatedBy: "\n").filter { !$0.hasPrefix("--- ") && !$0.hasPrefix("+++ ") && !$0.hasPrefix("@@") }.map { line -> DiffLine in
        if let first = line.first, first == "+" || first == "-" { return DiffLine(kind: first, text: String(line.dropFirst())) }
        return DiffLine(kind: " ", text: line.hasPrefix(" ") ? String(line.dropFirst()) : line)
    }
    return .diff(Array(lines.prefix(maxDiffLines)), more: max(0, lines.count - maxDiffLines))
}

private func items(_ list: [ToolItem], total: Int? = nil) -> ToolBody {
    .items(Array(list.prefix(maxItems)), more: max(0, (total ?? list.count) - min(list.count, maxItems)))
}

private func domain(_ url: String) -> String {
    let host = url.components(separatedBy: "://").last?.split(separator: "/").first.map(String.init) ?? url
    return host.hasPrefix("www.") ? String(host.dropFirst(4)) : host
}

private func jsonFields(_ value: [String: Any]) -> ToolBody {
    items(value.keys.sorted().compactMap { key in scalar(value[key]).map { ToolItem(title: key.replacingOccurrences(of: "_", with: " "), detail: firstLine($0)) } })
}

private func objects(_ value: Any?) -> [[String: Any]] { (value as? [Any])?.compactMap { $0 as? [String: Any] } ?? [] }

private func trimmed(_ value: String) -> String { value.trimmingCharacters(in: .whitespacesAndNewlines) }

/// Builds the preview from the call's name (canonicalised), arguments and output, using only fields the tools actually return.
public func toolPreview(name: String, args: String, output: String) -> ToolPreview {
    let tool = canonicalActivityTool(name)
    let argValues = decode(args) as? [String: Any]
    let result = envelope(output)
    let metadata = result?.metadata
    let message = result?.message ?? (result == nil ? output : "")
    let exit = int(metadata, "returncode", "exit_code")
    let failed = result?.success == false || result?.errorCode != nil || (exit.map { $0 != 0 } ?? false)
    let inputPreview = input(tool, args)
    if failed {
        let status: ToolStatus? = result?.errorCode.map { .error($0) } ?? exit.map { .exit($0) }
        let body: ToolBody? = trimmed(message).isEmpty ? nil : .code(trimmed(message))
        return ToolPreview(input: inputPreview, status: status, failed: true, body: body)
    }
    if trimmed(output).isEmpty { return ToolPreview(input: inputPreview, status: nil, failed: false, body: nil) }
    if let diff = unifiedDiff(message) { return ToolPreview(input: inputPreview, status: nil, failed: false, body: diff) }
    switch tool {
    case _ where commandTools.contains(tool):
        let body = trimmed(message.components(separatedBy: "\n").drop(while: { $0.hasPrefix("[cwd:") }).joined(separator: "\n"))
        return ToolPreview(input: inputPreview, status: exit.map { .exit($0) }, failed: false, body: body.isEmpty ? nil : .code(body))
    case "read_file":
        var status: ToolStatus?
        if let start = int(metadata, "start_line") {
            status = .lines(start: start, end: int(metadata, "end_line") ?? start, total: int(metadata, "total_lines") ?? 0)
        } else if let match = trimmed(message).firstMatch(of: /^\[Lines (\d+)-(\d+) of (\d+)\]/) {
            status = .lines(start: Int(match.1) ?? 0, end: Int(match.2) ?? 0, total: Int(match.3) ?? 0)
        }
        let body = message.components(separatedBy: "\n").drop(while: { $0.hasPrefix("[Lines ") }).joined(separator: "\n")
            .replacingOccurrences(of: #"\s+$"#, with: "", options: .regularExpression)
        return ToolPreview(input: inputPreview, status: status, failed: false, body: body.isEmpty ? nil : .code(body))
    case "edit_file", "write_file":
        let old = text(metadata, "old_content") ?? text(argValues, "old_string")
        let new = text(metadata, "new_content") ?? text(argValues, "new_string", "content")
        let created = text(metadata, "action") == "create" || (tool == "write_file" && old == nil)
        let status: ToolStatus? = int(metadata, "added_lines").map { .fileChange(created: created, added: $0, removed: int(metadata, "removed_lines") ?? 0) }
        let body: ToolBody?
        if let new { body = lineDiff(old ?? "", new) } else { body = trimmed(message).isEmpty ? nil : .prose(message) }
        return ToolPreview(input: inputPreview, status: status, failed: false, body: body)
    case "glob_search":
        let matches = objects(metadata?["matches"])
        let count = int(metadata, "match_count")
        if matches.isEmpty { return ToolPreview(input: inputPreview, status: count.map { .matches(count: $0, files: nil) }, failed: false, body: .code(trimmed(message))) }
        return ToolPreview(input: inputPreview, status: .matches(count: count ?? matches.count, files: nil), failed: false,
                           body: items(matches.map { ToolItem(title: $0["path"] as? String ?? "") }, total: count))
    case "grep_search":
        let matches = objects(metadata?["matches"]).filter { ($0["is_match"] as? Bool) ?? true }
        let status: ToolStatus? = int(metadata, "match_count").map { .matches(count: $0, files: int(metadata, "file_count")) }
        if matches.isEmpty { return ToolPreview(input: inputPreview, status: status, failed: false, body: .code(trimmed(message))) }
        return ToolPreview(input: inputPreview, status: status, failed: false, body: items(matches.map {
            ToolItem(title: "\($0["path"] as? String ?? ""):\(($0["line"] as? NSNumber)?.intValue ?? 0)", detail: trimmed($0["text"] as? String ?? ""))
        }, total: int(metadata, "match_count")))
    case "web_search":
        var results = objects(metadata?["results"])
        if results.isEmpty { results = objects((decode(message) as? [String: Any])?["results"]) }
        if results.isEmpty { return ToolPreview(input: inputPreview, status: nil, failed: false, body: .prose(message)) }
        return ToolPreview(input: inputPreview, status: .results(int(metadata, "result_count") ?? results.count), failed: false, body: items(results.map {
            let url = $0["url"] as? String ?? ""
            let title = trimmed($0["title"] as? String ?? "")
            return ToolItem(title: title.isEmpty ? url : title, detail: domain(url), url: url)
        }))
    case "agent":
        let summary = text(metadata, "result_summary", "error") ?? message
        return ToolPreview(input: inputPreview, status: text(metadata, "status").map { .agent($0) }, failed: false, body: trimmed(summary).isEmpty ? nil : .prose(summary))
    default:
        let body: ToolBody?
        if result != nil {
            if !trimmed(message).isEmpty { body = .prose(message) }
            else if let metadata, case .items(let list, _) = jsonFields(metadata), !list.isEmpty { body = jsonFields(metadata) }
            else { body = nil }
        } else if let object = decode(output) as? [String: Any] { body = jsonFields(object) }
        else { body = .code(trimmed(output)) }
        return ToolPreview(input: inputPreview, status: nil, failed: false, body: body)
    }
}
