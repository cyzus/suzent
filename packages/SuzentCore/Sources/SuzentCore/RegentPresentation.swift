import Foundation

private let regentReactions: Set<String> = ["👍", "❤️", "👀", "✅", "🎉", "😂", "🤔", "🙏", ""]
private let chatLinkTools: Set<String> = ["agent_dispatch", "mailbox"]

public struct LinkedChat: Sendable, Equatable, Identifiable {
    public let id: String
    public let title: String?
    public init(id: String, title: String? = nil) {
        self.id = id
        self.title = title
    }
}

/// Incrementally extracts message strings from partial JSON args of `send_message`,
/// e.g. `{"messages": ["First", "Second in prog`. Drops incomplete trailing escape
/// sequences and stops safely if any non-string element appears.
public func extractStreamingRegentMessages(_ rawArgs: String?) -> [String] {
    guard let rawArgs, !rawArgs.isEmpty else { return [] }
    let chars = Array(rawArgs.unicodeScalars)
    let count = chars.count
    var i = 0

    func skipWs() {
        while i < count {
            let v = chars[i].value
            if v == 0x20 || v == 0x09 || v == 0x0A || v == 0x0D { i += 1 } else { break }
        }
    }

    func scanString() -> (value: String, closed: Bool)? {
        guard i < count, chars[i] == "\"" else { return nil }
        i += 1
        var out = ""
        while i < count {
            let ch = chars[i]
            if ch == "\"" {
                i += 1
                return (out, true)
            }
            if ch == "\\" {
                if i + 1 >= count {
                    i = count
                    return (out, false)
                }
                let esc = chars[i + 1]
                switch esc {
                case "\"", "\\", "/":
                    out.unicodeScalars.append(esc)
                    i += 2
                case "b":
                    out.append("\u{0008}")
                    i += 2
                case "f":
                    out.append("\u{000C}")
                    i += 2
                case "n":
                    out.append("\n")
                    i += 2
                case "r":
                    out.append("\r")
                    i += 2
                case "t":
                    out.append("\t")
                    i += 2
                case "u":
                    if i + 6 > count {
                        i = count
                        return (out, false)
                    }
                    let hex = String(String.UnicodeScalarView(chars[(i + 2)..<(i + 6)]))
                    guard let code = UInt32(hex, radix: 16) else { return nil }
                    if code >= 0xD800 && code <= 0xDBFF {
                        let rem = count - (i + 6)
                        if rem < 6 {
                            let tail = String(String.UnicodeScalarView(chars[(i + 6)..<count]))
                            if tail.isEmpty || tail == "\\" || (tail.hasPrefix("\\u") && tail.dropFirst(2).allSatisfy(\.isHexDigit)) {
                                i = count
                                return (out, false)
                            }
                            return nil
                        }
                        guard chars[i + 6] == "\\", chars[i + 7] == "u" else { return nil }
                        let lowHex = String(String.UnicodeScalarView(chars[(i + 8)..<(i + 12)]))
                        guard let low = UInt32(lowHex, radix: 16), low >= 0xDC00 && low <= 0xDFFF else { return nil }
                        let combined = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)
                        guard let scalar = UnicodeScalar(combined) else { return nil }
                        out.unicodeScalars.append(scalar)
                        i += 12
                    } else if code >= 0xDC00 && code <= 0xDFFF {
                        return nil
                    } else {
                        guard let scalar = UnicodeScalar(code) else { return nil }
                        out.unicodeScalars.append(scalar)
                        i += 6
                    }
                default:
                    return nil
                }
            } else {
                out.unicodeScalars.append(ch)
                i += 1
            }
        }
        return (out, false)
    }

    func skipValue() -> Bool {
        skipWs()
        guard i < count else { return false }
        let ch = chars[i]
        if ch == "\"" {
            guard let s = scanString(), s.closed else { return false }
            return true
        }
        if ch == "{" || ch == "[" {
            let open = ch
            let close: UnicodeScalar = ch == "{" ? "}" : "]"
            var depth = 0
            while i < count {
                let c = chars[i]
                if c == "\"" {
                    guard let s = scanString(), s.closed else { return false }
                    continue
                }
                if c == open { depth += 1 }
                else if c == close {
                    depth -= 1
                    if depth == 0 { i += 1; return true }
                }
                i += 1
            }
            return false
        }
        while i < count && chars[i] != "," && chars[i] != "}" && chars[i] != "]" { i += 1 }
        return i < count
    }

    skipWs()
    guard i < count, chars[i] == "{" else { return [] }
    i += 1

    while i < count {
        skipWs()
        if i >= count || chars[i] == "}" { return [] }
        if chars[i] == "," { i += 1; continue }
        guard let key = scanString(), key.closed else { return [] }
        skipWs()
        guard i < count, chars[i] == ":" else { return [] }
        i += 1
        skipWs()
        if key.value != "messages" {
            if !skipValue() { return [] }
            continue
        }
        guard i < count, chars[i] == "[" else { return [] }
        i += 1
        var messages: [String] = []
        while i < count {
            skipWs()
            if i >= count || chars[i] == "]" { break }
            if chars[i] == "," { i += 1; continue }
            guard let item = scanString() else { return [] }
            if !item.value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                messages.append(item.value)
            }
            if !item.closed { break }
        }
        return messages
    }
    return []
}

private func isQuietStreamingPrefix(_ text: String, suppressQuietPrefix: Bool) -> Bool {
    guard suppressQuietPrefix else { return false }
    let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
    return !trimmed.isEmpty && "HEARTBEAT_OK".hasPrefix(trimmed)
}

private func regentMetadata(_ part: MessagePart) -> [String: Any]? {
    guard part.type == "tool", part.state == "completed" || part.state == nil,
          part.outcome == nil,
          let data = part.output?.data(using: .utf8),
          let result = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
          result["success"] as? Bool == true else { return nil }
    return result["metadata"] as? [String: Any]
}

/// Every distinct local session linked by completed `agent_dispatch` or `mailbox` tool calls, in order.
public func linkedChatsFromParts(_ parts: [MessagePart]) -> [LinkedChat] {
    var seen = Set<String>()
    var links: [LinkedChat] = []
    for part in normalizeParts(parts) where part.type == "tool" {
        guard let toolName = part.toolName, chatLinkTools.contains(canonicalActivityTool(toolName)) else { continue }
        guard let meta = regentMetadata(part),
              let id = meta["agent_id"] as? String, !id.isEmpty,
              let rawTitle = meta["agent_title"] as? String else { continue }
        if seen.insert(id).inserted {
            let trimmed = rawTitle.trimmingCharacters(in: .whitespacesAndNewlines)
            links.append(LinkedChat(id: id, title: trimmed.isEmpty ? nil : trimmed))
        }
    }
    return links
}

public func regentReaction(_ parts: [MessagePart]) -> String? {
    var reaction: String?
    for part in normalizeParts(parts) where part.toolName == "react_to_message" {
        if let emoji = regentMetadata(part)?["regent_reaction"] as? String, regentReactions.contains(emoji) { reaction = emoji }
    }
    return reaction
}

public func regentDisplayParts(_ parts: [MessagePart], live: Bool = false, suppressQuietPrefix: Bool? = nil) -> [MessagePart] {
    let suppressPrefix = suppressQuietPrefix ?? live
    return normalizeParts(parts).flatMap { part -> [MessagePart] in
        let text = (part.text ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if part.type == "text", isQuietReply(text) || isQuietStreamingPrefix(text, suppressQuietPrefix: suppressPrefix) { return [] }
        if part.toolName == "send_message", let texts = regentMetadata(part)?["regent_messages"] as? [String],
           !texts.isEmpty, texts.allSatisfy({ !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }) {
            return texts.enumerated().compactMap { index, text in
                if isQuietReply(text) { return nil }
                var bubble = MessagePart(type: "text", text: text, messageId: "\(part.toolCallId ?? ""):\(index)")
                bubble.regentBubble = true
                return bubble
            }
        }
        if part.toolName == "react_to_message", regentReaction([part]) != nil { return [] }
        if ["send_message", "react_to_message"].contains(part.toolName ?? ""), part.state == "running", (part.output ?? "").isEmpty {
            if live, part.toolName == "send_message", let args = part.args, !args.isEmpty {
                let streamed = extractStreamingRegentMessages(args)
                return streamed.enumerated().compactMap { index, item in
                    if isQuietReply(item) || isQuietStreamingPrefix(item, suppressQuietPrefix: suppressPrefix) { return nil }
                    var bubble = MessagePart(type: "text", text: item, messageId: "\(part.toolCallId ?? "send"):\(index)")
                    bubble.regentBubble = true
                    return bubble
                }
            }
            return []
        }
        return [part]
    }
}

public func regentMessages(_ rows: [DisplayMessage], liveParts: [MessagePart] = []) -> [DisplayMessage] {
    var result: [DisplayMessage] = []
    var userIndex: Int?
    for row in rows {
        if row.role == "user" { userIndex = result.count; result.append(row); continue }
        // Background wake-ups, including a reply that carries its trigger, must never react to an earlier user turn.
        if ["system_triggered", "trigger"].contains(row.role) || !row.triggers.isEmpty { userIndex = nil }
        if let index = userIndex, let reaction = regentReaction(row.parts) { result[index].reaction = reaction }
        let parts = regentDisplayParts(row.parts)
        if !parts.isEmpty {
            var shown = row
            shown.parts = parts
            result.append(shown)
        } else if !row.triggers.isEmpty {
            result.append(DisplayMessage(role: "system_triggered", parts: [], citationSources: row.citationSources,
                                         timestamp: row.timestamp, messageIndex: row.messageIndex, triggers: row.triggers))
        }
    }
    if let index = userIndex, let reaction = regentReaction(liveParts) { result[index].reaction = reaction }
    // A run of background reminders reads as one stack rather than a row and a message gap each.
    func isReminder(_ row: DisplayMessage) -> Bool { ["system_triggered", "trigger"].contains(row.role) }
    func entries(_ row: DisplayMessage) -> [TriggerEntry] {
        row.triggers.isEmpty ? [TriggerEntry(trigger: parseTrigger(row.text), timestamp: row.timestamp)] : row.triggers
    }
    var stacked: [DisplayMessage] = []
    for row in result {
        // Rows citing different sources stay apart: a stack renders every entry against one source list.
        if let previous = stacked.last, isReminder(previous), isReminder(row), row.citationSources == previous.citationSources {
            stacked[stacked.count - 1].triggers = entries(previous) + entries(row)
            stacked[stacked.count - 1].timestamp = row.timestamp
        } else {
            stacked.append(row)
        }
    }
    return stacked
}
