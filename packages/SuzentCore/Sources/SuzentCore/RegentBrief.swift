import Foundation

public struct RegentBrief: Sendable {
    public let since: Date
    public let talkedToday: Bool
    public let items: [ChatBoardRow]
    public let more: Int
    public let running: Int
    public let waiting: Int

    public init?(chats: [ChatBoardRow], messages: [ChatMessage], now: Date = .now, calendar: Calendar = .current) {
        let parser = ISO8601DateFormatter()
        let precise = ISO8601DateFormatter()
        precise.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        func date(_ raw: String) -> Date? {
            precise.date(from: raw) ?? parser.date(from: raw) ??
                precise.date(from: raw + "Z") ?? parser.date(from: raw + "Z")
        }
        func shift(_ date: Date, days: Int) -> Date {
            calendar.date(byAdding: .day, value: days, to: date) ?? date
        }
        func boundary(_ date: Date) -> Date {
            let start = calendar.date(bySettingHour: 5, minute: 0, second: 0, of: date) ?? calendar.startOfDay(for: date)
            return start > date ? shift(start, days: -1) : start
        }
        let today = boundary(now)
        var from = shift(today, days: -1)
        var talked = false
        // Stored user turns may only have a timestamp on the following response.
        var following: Date?
        for message in messages.reversed() {
            following = message.timestamp.flatMap(date) ?? following
            guard message.role == "user" else { continue }
            if let stamp = following, stamp < today {
                from = max(boundary(stamp), shift(today, days: -7))
                break
            }
            talked = true
        }
        var moved: [(row: ChatBoardRow, finished: Bool, time: Date)] = []
        for row in chats where row.state == .resolved || row.state == .idle {
            let raw = row.state == .resolved ? row.resolvedAt : row.lastActiveAt
            guard let time = raw.flatMap(date), time >= from else { continue }
            moved.append((row, row.state == .resolved || row.todo?.kind == "review", time))
        }
        guard !moved.isEmpty else { return nil }
        moved.sort { $0.finished == $1.finished ? $0.time > $1.time : $0.finished }
        since = from
        talkedToday = talked
        items = moved.prefix(5).map(\.row)
        more = moved.count - items.count
        running = chats.filter { $0.state == .running }.count
        waiting = chats.filter { $0.state == .waiting }.count
    }
}
