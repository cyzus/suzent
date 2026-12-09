import Foundation
import Testing
@testable import SuzentCore

private struct Captured: Sendable {
    let method: String
    let path: String
    let authorization: String?
    let contentType: String?
    let body: [String: String]?
}

/// Answers requests per host, so tests using different hosts can run side by side.
private final class ForwarderStub: URLProtocol, @unchecked Sendable {
    private static let lock = NSLock()
    nonisolated(unsafe) private static var replies: [String: (Int, Data)] = [:]
    nonisolated(unsafe) private static var captured: [String: [Captured]] = [:]

    static func reply(host: String, status: Int, json: String = "") {
        lock.withLock { replies[host] = (status, Data(json.utf8)); captured[host] = [] }
    }

    static func requests(host: String) -> [Captured] { lock.withLock { captured[host] ?? [] } }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        let host = request.url?.host ?? ""
        var bodyData = request.httpBody
        if bodyData == nil, let stream = request.httpBodyStream {
            stream.open()
            var data = Data()
            var buffer = [UInt8](repeating: 0, count: 4096)
            while stream.hasBytesAvailable {
                let read = stream.read(&buffer, maxLength: buffer.count)
                if read <= 0 { break }
                data.append(buffer, count: read)
            }
            stream.close()
            bodyData = data
        }
        let body = bodyData.flatMap { try? JSONDecoder().decode([String: String].self, from: $0) }
        let entry = Captured(method: request.httpMethod ?? "GET", path: request.url?.path ?? "",
                             authorization: request.value(forHTTPHeaderField: "Authorization"),
                             contentType: request.value(forHTTPHeaderField: "Content-Type"), body: body)
        let (status, data) = Self.lock.withLock {
            Self.captured[host, default: []].append(entry)
            return Self.replies[host] ?? (500, Data())
        }
        let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: data)
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

private func forwarder(_ host: String) -> PushForwarder {
    let config = URLSessionConfiguration.ephemeral
    config.protocolClasses = [ForwarderStub.self]
    return PushForwarder(baseURL: URL(string: "https://\(host)")!, session: URLSession(configuration: config))
}

@Test func registerSendsTheSubscriptionWithoutCredentials() async throws {
    let host = "register.forwarder.test"
    ForwarderStub.reply(host: host, status: 201, json: #"{"subscription_id":"sub_1","send_token":"szp_a","phone_secret":"szr_b"}"#)
    let subscription = try await forwarder(host).register(environment: .sandbox, app: "com.suzent.mobile", pushToken: "abcd")
    #expect(subscription == ForwarderSubscription(subscriptionId: "sub_1", sendToken: "szp_a", phoneSecret: "szr_b"))
    let request = try #require(ForwarderStub.requests(host: host).first)
    #expect(request.method == "POST")
    #expect(request.path == "/v1/subscriptions")
    #expect(request.authorization == nil)
    #expect(request.contentType == "application/json")
    #expect(request.body == ["platform": "ios", "env": "sandbox", "app": "com.suzent.mobile", "push_token": "abcd"])
}

@Test func registerRejectsFailuresAndMalformedReplies() async throws {
    let refused = "refused.forwarder.test"
    ForwarderStub.reply(host: refused, status: 400)
    await #expect(throws: PushForwarderError.http(400)) {
        _ = try await forwarder(refused).register(environment: .production, app: "com.suzent.mobile", pushToken: "ab")
    }
    let malformed = "malformed.forwarder.test"
    ForwarderStub.reply(host: malformed, status: 201, json: #"{"subscription_id":"sub_1"}"#)
    await #expect(throws: PushForwarderError.invalidResponse) {
        _ = try await forwarder(malformed).register(environment: .production, app: "com.suzent.mobile", pushToken: "ab")
    }
}

@Test func updateSendsThePhoneSecretAndToken() async throws {
    let host = "update.forwarder.test"
    ForwarderStub.reply(host: host, status: 204)
    try await forwarder(host).update(phoneSecret: "szr_b", pushToken: "beef")
    try await forwarder(host).update(phoneSecret: "szr_b", pushToken: nil)
    let requests = ForwarderStub.requests(host: host)
    #expect(requests.map(\.method) == ["PATCH", "PATCH"])
    #expect(requests.allSatisfy { $0.path == "/v1/subscriptions/self" && $0.authorization == "Bearer szr_b" })
    #expect(requests.map(\.body) == [["push_token": "beef"], [:]])
}

@Test func updateMapsMissingSubscriptionsToGone() async throws {
    for (index, status) in [401, 404].enumerated() {
        let host = "gone\(index).forwarder.test"
        ForwarderStub.reply(host: host, status: status)
        await #expect(throws: PushForwarderError.gone) { try await forwarder(host).update(phoneSecret: "szr_b", pushToken: nil) }
    }
    let host = "unavailable.forwarder.test"
    ForwarderStub.reply(host: host, status: 503)
    await #expect(throws: PushForwarderError.http(503)) { try await forwarder(host).update(phoneSecret: "szr_b", pushToken: nil) }
}

@Test func deleteSendsThePhoneSecretAndAcceptsAMissingSubscription() async throws {
    let host = "delete.forwarder.test"
    ForwarderStub.reply(host: host, status: 404)
    try await forwarder(host).delete(phoneSecret: "szr_b")
    let request = try #require(ForwarderStub.requests(host: host).first)
    #expect(request.method == "DELETE")
    #expect(request.path == "/v1/subscriptions/self")
    #expect(request.authorization == "Bearer szr_b")
    #expect(request.body == nil)
    let failing = "delete-failing.forwarder.test"
    ForwarderStub.reply(host: failing, status: 500)
    await #expect(throws: PushForwarderError.http(500)) { try await forwarder(failing).delete(phoneSecret: "szr_b") }
}

@Test func deviceTokensEncodeAsLowercaseHex() {
    #expect(PushForwarder.hex(Data([0x00, 0x0f, 0xab, 0xff])) == "000fabff")
    #expect(PushForwarder.hex(Data()) == "")
}

@Test func subscriptionRecordsRoundTrip() throws {
    let records = [
        "desk": PushSubscriptionRecord(subscriptionId: "sub_1", phoneSecret: "szr_b", pushToken: "ab"),
        "other": PushSubscriptionRecord(subscriptionId: "sub_2", phoneSecret: "szr_c", pushToken: nil,
                                        sendToken: "szp_d", replies: false, inbox: true),
    ]
    #expect(try PushSubscriptionRecord.decodeMap(PushSubscriptionRecord.encodeMap(records)) == records)
}

@Test func subscriptionRecordsSavedBeforeCategoriesGetTheDefaults() throws {
    let records = try PushSubscriptionRecord.decodeMap(Data(#"{"desk":{"subscriptionId":"sub_1","phoneSecret":"szr_b","pushToken":"ab"}}"#.utf8))
    let record = try #require(records["desk"])
    #expect(record == PushSubscriptionRecord(subscriptionId: "sub_1", phoneSecret: "szr_b", pushToken: "ab"))
    #expect(record.sendToken == nil)
    #expect(record.replies)
    #expect(!record.inbox)
}

@Test func subscriptionRecordsListTheChosenEvents() {
    var record = PushSubscriptionRecord(subscriptionId: "sub_1", phoneSecret: "szr_b")
    #expect(record.events == ["reply"])
    record.inbox = true
    #expect(record.events == ["reply", "inbox"])
    record.replies = false
    #expect(record.events == ["inbox"])
    record.inbox = false
    #expect(record.events == [])
}

@Test func recordsWithoutASendTokenShowNoCategories() {
    let legacy = PushSubscriptionRecord(subscriptionId: "sub_1", phoneSecret: "szr_b", replies: true, inbox: true)
    #expect(!legacy.desktopReplies)
    #expect(!legacy.desktopInbox)
    let current = PushSubscriptionRecord(subscriptionId: "sub_1", phoneSecret: "szr_b", sendToken: "szp_a", replies: true, inbox: false)
    #expect(current.desktopReplies)
    #expect(!current.desktopInbox)
}

@Test func pushSendTokenBodyListsEventsOnlyWhenGiven() throws {
    func decoded(_ data: Data) throws -> [String: Any] {
        try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
    }
    let categories = try decoded(SuzentClient.pushSendTokenBody("szp_a", events: ["reply", "inbox"]))
    #expect(categories["send_token"] as? String == "szp_a")
    #expect(categories["events"] as? [String] == ["reply", "inbox"])
    let none = try decoded(SuzentClient.pushSendTokenBody("szp_a", events: []))
    #expect(none["events"] as? [String] == [])
    let legacy = try decoded(SuzentClient.pushSendTokenBody("szp_a", events: nil))
    #expect(legacy.keys.sorted() == ["send_token"])
}

@Test func capabilitiesAdvertisePushAlerts() throws {
    let decoder = JSONDecoder()
    decoder.keyDecodingStrategy = .convertFromSnakeCase
    let advertised = try decoder.decode(MobileCapabilities.self, from: Data(#"{"client_protocol":1,"pairing_protocol":1,"stream_protocols":[1],"push_alerts":1}"#.utf8))
    #expect(advertised.supportsPushAlerts)
    #expect(!advertised.supportsAlertCategories)
    let categories = try decoder.decode(MobileCapabilities.self, from: Data(#"{"client_protocol":1,"pairing_protocol":1,"stream_protocols":[1],"push_alerts":2}"#.utf8))
    #expect(categories.supportsPushAlerts)
    #expect(categories.supportsAlertCategories)
    let absent = try decoder.decode(MobileCapabilities.self, from: Data(#"{"client_protocol":1,"pairing_protocol":1,"stream_protocols":[1]}"#.utf8))
    #expect(!absent.supportsPushAlerts)
    #expect(!absent.supportsAlertCategories)
}
