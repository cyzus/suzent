import Foundation
import Testing
@testable import SuzentCore

private let userKey = "0801122011223344556677889900aabbccddeeff00112233445566778899aabbccdd"
private let laptop = "08011220" + String(repeating: "a1", count: 32)
private let mini = "08011220" + String(repeating: "b2", count: 32)
private let phone = "08011220" + String(repeating: "c3", count: 32)
private let restored = "08011220" + String(repeating: "d4", count: 32)

private func link(_ signer: String, _ subject: String) -> [String: Any] {
    ["signer_pubkey_hex": signer, "subject_pubkey_hex": subject, "sig": "00"]
}

private func roster(_ devices: [[String: Any]], version: Int = 3) throws -> Data {
    try JSONSerialization.data(withJSONObject: [
        "body": [
            "user_key": userKey, "version": version, "issued_at": 1.0,
            "profile": ["name": "Mira", "avatar": ["kind": "generated", "style": "celestial", "version": 1]],
            "devices": devices, "revoked": [],
        ],
        "signer_pubkey_hex": laptop, "sig": "00",
    ])
}

@Test func rosterNamesWhoAddedEachDevice() throws {
    let data = try roster([
        ["device_key": phone, "name": "Mira's iPhone", "preset": "chat", "can_link": false, "platform": "ios",
         "chain": [link(userKey, laptop), link(laptop, phone)], "added_at": 30.0],
        ["device_key": laptop, "name": "MacBook Pro", "preset": "full", "can_link": true,
         "chain": [link(userKey, laptop)], "added_at": 10.0],
        ["device_key": mini, "name": "Mac mini", "preset": "read", "can_link": true,
         "chain": [link(userKey, String(repeating: "e5", count: 32)), link(String(repeating: "e5", count: 32), mini)], "added_at": 20.0],
        ["device_key": restored, "name": "Workstation", "preset": "full", "can_link": true,
         "chain": [link(userKey, restored)], "added_at": 40.0],
    ])
    let identity = try #require(IdentityRoster(json: data))
    #expect(identity.name == "Mira")
    #expect(identity.version == 3)
    #expect(identity.devices.map(\.name) == ["MacBook Pro", "Mac mini", "Mira's iPhone", "Workstation"])
    #expect(identity.devices.map(\.origin) == [.first, .addedByRemoved, .addedBy("MacBook Pro"), .recoveryPhrase])
    #expect(identity.devices.map(\.preset) == [.full, .read, .chat, .full])
    #expect(identity.devices.map(\.isPhone) == [false, false, true, false])
}

@Test func rosterFindsADeviceWrittenWithoutItsPrefix() throws {
    let data = try roster([["device_key": phone, "name": "Phone", "chain": [link(userKey, phone)], "added_at": 1.0]])
    let identity = try #require(IdentityRoster(json: data))
    #expect(identity.device(String(phone.dropFirst(8)).uppercased())?.name == "Phone")
    #expect(identity.device(laptop) == nil)
}

@Test func rosterWithoutAProfileIsNotRead() throws {
    let data = try JSONSerialization.data(withJSONObject: ["body": ["user_key": userKey, "version": 1, "devices": []]])
    #expect(IdentityRoster(json: data) == nil)
}

// The desktop picks the body and the accent from sha256("sky" + key bytes); these were worked out
// with Node from the same rule, so the phone draws the same avatar the computers show.
@Test func avatarPicksTheSameBodyAsTheDesktop() {
    let digest = CelestialAvatar.digest(userKeyHex: userKey)
    #expect(digest.prefix(4).map { String(format: "%02x", $0) }.joined() == "f9b8119c")
    #expect(Int(digest[0]) % 5 == 4)
    #expect(Int(digest[31]) % 8 == 7)
    let ops = CelestialAvatar.ops(userKeyHex: userKey)
    guard case .clip(_, _, _, let body) = ops[1] else { Issue.record("The body is drawn inside the frame"); return }
    #expect(body.contains { if case .rotate = $0 { true } else { false } })
}

@Test func everyAvatarBodyDraws() {
    let digest = CelestialAvatar.digest(userKeyHex: userKey)
    for kind in 0..<8 {
        let ops = CelestialAvatar.ops(digest: digest, kind: kind)
        guard case .clip(_, _, _, let body) = ops[1] else { Issue.record("No body for kind \(kind)"); continue }
        #expect(!body.isEmpty)
    }
}

@Test func starChartStateMarksThisPhone() throws {
    let data = try roster([
        ["device_key": laptop, "name": "MacBook Pro", "preset": "full", "chain": [link(userKey, laptop)], "added_at": 10.0],
        ["device_key": phone, "name": "Phone", "preset": "chat", "platform": "ios",
         "chain": [link(userKey, laptop), link(laptop, phone)], "added_at": 20.0],
    ])
    let identity = try #require(IdentityRoster(json: data))
    let json = IdentityStarChartBundle.state(identity, phoneKey: phone, dark: true, chinese: true)
    let state = try #require(try JSONSerialization.jsonObject(with: Data(json.utf8)) as? [String: Any])
    #expect(state["dark"] as? Bool == true)
    #expect(state["locale"] as? String == "zh-CN")
    let chart = try #require(state["identity"] as? [String: Any])
    #expect((chart["profile"] as? [String: Any])?["name"] as? String == "Mira")
    let devices = try #require(chart["devices"] as? [[String: Any]])
    #expect(devices.map { $0["this_device"] as? Bool } == [false, true])
    #expect(devices.map { $0["preset"] as? String } == ["full", "chat"])
    #expect(!IdentityStarChartBundle.html.isEmpty)
}

@Test func starChartStateCarriesSelectionAndPresence() throws {
    let data = try roster([
        ["device_key": laptop, "name": "MacBook Pro", "preset": "full", "chain": [link(userKey, laptop)], "added_at": 10.0],
    ])
    let identity = try #require(IdentityRoster(json: data))
    let json = IdentityStarChartBundle.state(identity, phoneKey: nil, dark: false, chinese: false,
                                             selected: laptop, status: [laptop: .online])
    let state = try #require(try JSONSerialization.jsonObject(with: Data(json.utf8)) as? [String: Any])
    #expect(state["selected"] as? String == laptop)
    #expect((state["status"] as? [String: String])?[laptop] == "online")
    let cleared = IdentityStarChartBundle.state(identity, phoneKey: nil, dark: false, chinese: false)
    #expect(cleared.contains(#""selected":null"#))
}

@Test func starChartSelectionReadsTheChartsMessages() {
    #expect(StarChartSelection(message: ["type": "select", "device_key": "abc"])?.deviceKey == "abc")
    #expect(StarChartSelection(message: ["type": "select", "device_key": NSNull()])?.deviceKey == nil)
    #expect(StarChartSelection(message: ["type": "select"]) != nil)
    #expect(StarChartSelection(message: ["type": "other"]) == nil)
    #expect(StarChartSelection(json: #"{"type":"select","device_key":"k"}"#)?.deviceKey == "k")
    #expect(StarChartSelection(json: "nope") == nil)
}

@MainActor @Test func demoHasASampleIdentityWithThisPhone() throws {
    let demo = try DemoClient()
    let sample = try #require(demo.identity)
    #expect(sample.roster.devices.count >= 4)
    let phone = try #require(sample.phoneKey.flatMap(sample.roster.device))
    #expect(phone.platform == "ios")
    #expect(sample.status.values.contains(.online) && sample.status.values.contains(.offline))
    #expect(sample.desktopKey.flatMap(sample.roster.device)?.isPhone == false)
}

@Test func sessionNamesTheDesktopsDeviceKey() throws {
    let json = #"{"device":{"device_id":"d","display_name":"n","platform":"ios","permissions":{"chat_ids":[],"all_chats":true,"create_chats":true,"send":true,"stop":true,"approve_tools":true}},"client_protocol":1,"stream_protocols":[1],"device_key":"\#(laptop)"}"#
    let decoder = JSONDecoder(); decoder.keyDecodingStrategy = .convertFromSnakeCase
    #expect(try decoder.decode(ClientSession.self, from: Data(json.utf8)).deviceKey == laptop)
}
