import Foundation

/// What `POST /v1/subscriptions` returns: `sendToken` goes to the desktop, `phoneSecret` stays on the phone.
public struct ForwarderSubscription: Decodable, Sendable, Equatable {
    public let subscriptionId: String
    public let sendToken: String
    public let phoneSecret: String
}

/// The phone's side of one desktop's alert subscription, kept in secure storage.
public struct PushSubscriptionRecord: Codable, Sendable, Equatable {
    public let subscriptionId: String
    public let phoneSecret: String
    /// The provider token the forwarder last accepted, so an unchanged token is only marked as seen.
    public var pushToken: String?
    /// Kept so a category change can repeat `PUT mobile/client/push`; records saved before categories have none.
    public var sendToken: String?
    public var replies: Bool
    public var inbox: Bool

    /// The optional categories `PUT mobile/client/push` lists in `events`.
    public var events: [String] {
        (replies ? ["reply"] : []) + (inbox ? ["inbox"] : [])
    }

    /// What the desktop holds: a record saved without a send token never sent `events`, so it has none.
    public var desktopReplies: Bool { sendToken != nil && replies }
    public var desktopInbox: Bool { sendToken != nil && inbox }

    public init(subscriptionId: String, phoneSecret: String, pushToken: String? = nil,
                sendToken: String? = nil, replies: Bool = true, inbox: Bool = false) {
        self.subscriptionId = subscriptionId
        self.phoneSecret = phoneSecret
        self.pushToken = pushToken
        self.sendToken = sendToken
        self.replies = replies
        self.inbox = inbox
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        subscriptionId = try container.decode(String.self, forKey: .subscriptionId)
        phoneSecret = try container.decode(String.self, forKey: .phoneSecret)
        pushToken = try container.decodeIfPresent(String.self, forKey: .pushToken)
        sendToken = try container.decodeIfPresent(String.self, forKey: .sendToken)
        replies = try container.decodeIfPresent(Bool.self, forKey: .replies) ?? true
        inbox = try container.decodeIfPresent(Bool.self, forKey: .inbox) ?? false
    }

    public static func decodeMap(_ data: Data) throws -> [String: PushSubscriptionRecord] {
        try JSONDecoder().decode([String: PushSubscriptionRecord].self, from: data)
    }

    public static func encodeMap(_ records: [String: PushSubscriptionRecord]) throws -> Data {
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        return try encoder.encode(records)
    }
}

public enum PushForwarderError: Error, Sendable, Equatable {
    /// The subscription no longer exists or its credential was refused.
    case gone
    case http(Int)
    case invalidResponse
}

/// The official alert forwarder. It is a public HTTPS service, so it uses system trust rather than
/// a desktop's pinned certificate.
public struct PushForwarder: Sendable {
    public static let defaultBaseURL = URL(string: "https://push.suzent.com")!

    public enum Environment: String, Sendable {
        case sandbox, production
    }

    public let baseURL: URL
    private let session: URLSession

    public init(baseURL: URL = PushForwarder.defaultBaseURL, session: URLSession? = nil) {
        self.baseURL = baseURL
        if let session {
            self.session = session
        } else {
            let config = URLSessionConfiguration.ephemeral
            config.timeoutIntervalForRequest = 20
            config.urlCache = nil
            self.session = URLSession(configuration: config)
        }
    }

    public static func hex(_ token: Data) -> String {
        token.map { String(format: "%02x", $0) }.joined()
    }

    public func register(environment: Environment, app: String, pushToken: String) async throws -> ForwarderSubscription {
        let body = ["platform": "ios", "env": environment.rawValue, "app": app, "push_token": pushToken]
        let (data, status) = try await send("v1/subscriptions", method: "POST", body: body, secret: nil)
        guard status == 201 || status == 200 else { throw PushForwarderError.http(status) }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        guard let subscription = try? decoder.decode(ForwarderSubscription.self, from: data) else {
            throw PushForwarderError.invalidResponse
        }
        return subscription
    }

    /// Replaces the provider token, or with `nil` only marks the subscription as seen.
    public func update(phoneSecret: String, pushToken: String?) async throws {
        let body = pushToken.map { ["push_token": $0] } ?? [:]
        let (_, status) = try await send("v1/subscriptions/self", method: "PATCH", body: body, secret: phoneSecret)
        switch status {
        case 200..<300: return
        case 401, 404: throw PushForwarderError.gone
        default: throw PushForwarderError.http(status)
        }
    }

    /// A subscription that is already gone counts as deleted.
    public func delete(phoneSecret: String) async throws {
        let (_, status) = try await send("v1/subscriptions/self", method: "DELETE", body: nil, secret: phoneSecret)
        guard (200..<300).contains(status) || status == 404 else { throw PushForwarderError.http(status) }
    }

    private func send(_ path: String, method: String, body: [String: String]?, secret: String?) async throws -> (Data, Int) {
        var request = URLRequest(url: baseURL.appendingPathComponent(path))
        request.httpMethod = method
        if let secret { request.setValue("Bearer \(secret)", forHTTPHeaderField: "Authorization") }
        if let body {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONEncoder().encode(body)
        }
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw PushForwarderError.invalidResponse }
        return (data, http.statusCode)
    }
}
