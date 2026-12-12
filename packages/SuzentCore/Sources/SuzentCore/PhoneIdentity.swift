import CryptoKit
import Foundation

/// This phone's device key in the user's Suzent identity, and the bytes it signs.
///
/// Keys are Ed25519, written as the computers write them: hex of `08 01 12 20` followed by the
/// 32 key bytes. A proof signs `suzent-phone-key-v1`, a big-endian length, and
/// `<purpose>:<subject>:<key hex>`.
///
/// On iOS 26 and later the phone also has an ML-DSA-65 key from the same seed, as the computers make
/// theirs: HKDF-SHA256 with info `suzent-device-ml-dsa-65-v1` gives the ML-DSA seed. Its announcement
/// signs `suzent-device-pq-key-v1`, a big-endian length, the device key and the ML-DSA key, with both keys.
public struct PhoneKey: Sendable {
    private static let keyPrefix = Data([0x08, 0x01, 0x12, 0x20])
    private static let domain = Data("suzent-phone-key-v1".utf8)
    private static let pqKeyInfo = Data("suzent-device-ml-dsa-65-v1".utf8)
    private static let pqKeyDomain = Data("suzent-device-pq-key-v1".utf8)

    private let key: Curve25519.Signing.PrivateKey

    public init(seed: Data) throws {
        key = try Curve25519.Signing.PrivateKey(rawRepresentation: seed)
    }

    public static func generate() -> PhoneKey {
        // A fresh key always has a valid 32-byte seed.
        try! PhoneKey(seed: Curve25519.Signing.PrivateKey().rawRepresentation)
    }

    public var seed: Data { key.rawRepresentation }

    public var publicHex: String { hex(Self.keyPrefix + key.publicKey.rawRepresentation) }

    public func sign(_ message: Data) throws -> String { hex(try key.signature(for: message)) }

    /// Shows the computer this phone holds the key, for one pairing or one join request.
    public func proof(purpose: String, subject: String) throws -> String {
        try sign(Self.proofMessage(purpose: purpose, subject: subject, keyHex: publicHex))
    }

    public static func proofMessage(purpose: String, subject: String, keyHex: String) -> Data {
        let payload = Data("\(purpose):\(subject):\(keyHex.lowercased())".utf8)
        var length = UInt32(payload.count).bigEndian
        return domain + Data(bytes: &length, count: 4) + payload
    }

    public static func pqSeed(_ seed: Data) -> Data {
        HKDF<SHA256>.deriveKey(inputKeyMaterial: SymmetricKey(data: seed), info: pqKeyInfo, outputByteCount: 32)
            .withUnsafeBytes { Data($0) }
    }

    public static func pqKeyMessage(keyHex: String, pqPublic: Data) -> Data {
        var payload = Data()
        var index = keyHex.startIndex
        while index < keyHex.endIndex {
            let next = keyHex.index(index, offsetBy: 2)
            payload.append(UInt8(keyHex[index..<next], radix: 16) ?? 0)
            index = next
        }
        payload += pqPublic
        var length = UInt32(payload.count).bigEndian
        return pqKeyDomain + Data(bytes: &length, count: 4) + payload
    }

    @available(iOS 26, macOS 26, *)
    public func pqPrivateKey() throws -> MLDSA65.PrivateKey {
        try MLDSA65.PrivateKey(seedRepresentation: Self.pqSeed(seed), publicKey: nil)
    }

    /// This phone's ML-DSA key, signed by its device key and by itself, for `POST /mobile/client/identity/pq-key`.
    @available(iOS 26, macOS 26, *)
    public func pqAnnouncement() throws -> [String: String] {
        let key = try pqPrivateKey()
        let pqPublic = key.publicKey.rawRepresentation
        let message = Self.pqKeyMessage(keyHex: publicHex, pqPublic: pqPublic)
        return [
            "pq_key": unpaddedBase64URL(pqPublic),
            "sig": try sign(message),
            "pq_sig": unpaddedBase64URL(try key.signature(for: message)),
        ]
    }
}

private func unpaddedBase64URL(_ data: Data) -> String {
    data.base64EncodedString()
        .replacingOccurrences(of: "+", with: "-")
        .replacingOccurrences(of: "/", with: "_")
        .replacingOccurrences(of: "=", with: "")
}

/// Where this phone stands in the identity on one computer, from `GET /mobile/client/identity`.
public struct IdentityStatus: Sendable {
    public let status: String
    /// The signed roster as the computer sent it, kept as JSON.
    public let roster: Data?

    public init(json: Data) throws {
        guard let object = try JSONSerialization.jsonObject(with: json) as? [String: Any] else {
            throw ClientError.invalidResponse
        }
        status = object["status"] as? String ?? ""
        roster = try Self.roster(in: object)
    }

    /// The roster inside a response that carries one at `roster` or at `identity.roster`.
    static func roster(in object: [String: Any]) throws -> Data? {
        let value = (object["identity"] as? [String: Any])?["roster"] ?? object["roster"]
        guard let value = value as? [String: Any] else { return nil }
        return try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])
    }

    /// A roster's version, so a phone keeps only the newest one it has seen.
    public static func version(of roster: Data) -> Int? {
        guard let object = try? JSONSerialization.jsonObject(with: roster) as? [String: Any],
              let body = object["body"] as? [String: Any] else { return nil }
        return (body["version"] as? NSNumber)?.intValue
    }
}

private func hex(_ data: some DataProtocol) -> String { data.map { String(format: "%02x", $0) }.joined() }

/// What a phone shows of the user's identity, read from the signed roster it keeps.
public struct IdentityRoster: Equatable, Sendable {
    public enum Preset: String, Sendable { case full, chat, read }

    public enum Origin: Equatable, Sendable {
        case first
        case recoveryPhrase
        case addedBy(String)
        case addedByRemoved
    }

    public struct Device: Equatable, Sendable, Identifiable {
        public let key: String
        public let name: String
        public let preset: Preset
        /// "ios" or "android" for phones; nil for computers.
        public let platform: String?
        public let addedAt: Double
        public let origin: Origin
        public var id: String { key }
        public var isPhone: Bool { platform != nil }
    }

    public let userKey: String
    public let name: String
    public let version: Int
    public let devices: [Device]

    /// Nil when the roster is not one this app can read.
    public init?(json: Data) {
        guard let object = try? JSONSerialization.jsonObject(with: json) as? [String: Any],
              let body = object["body"] as? [String: Any],
              let userKey = body["user_key"] as? String,
              let profile = body["profile"] as? [String: Any],
              let name = profile["name"] as? String,
              let version = (body["version"] as? NSNumber)?.intValue,
              let rawDevices = body["devices"] as? [[String: Any]] else { return nil }
        struct Raw { let key, name: String; let preset: Preset; let platform: String?; let addedAt: Double; let signer: String? }
        let raws = rawDevices.compactMap { device -> Raw? in
            guard let key = device["device_key"] as? String, let name = device["name"] as? String else { return nil }
            let signer = ((device["chain"] as? [[String: Any]])?.last?["signer_pubkey_hex"] as? String).map(Self.canonical)
            return Raw(key: key, name: name, preset: Preset(rawValue: device["preset"] as? String ?? "full") ?? .full,
                       platform: device["platform"] as? String, addedAt: (device["added_at"] as? NSNumber)?.doubleValue ?? 0,
                       signer: signer == Self.canonical(userKey) ? nil : signer)
        }
        // As the computers word it: the earliest device the recovery phrase vouched for is the first one.
        let first = raws.filter { $0.signer == nil }.min { $0.addedAt < $1.addedAt }?.key
        let devices = raws.map { raw in
            let origin: Origin
            if raw.key == first { origin = .first }
            else if let signer = raw.signer {
                origin = raws.first { Self.canonical($0.key) == signer }.map { .addedBy($0.name) } ?? .addedByRemoved
            } else { origin = .recoveryPhrase }
            return Device(key: raw.key, name: raw.name, preset: raw.preset, platform: raw.platform, addedAt: raw.addedAt, origin: origin)
        }.sorted { $0.addedAt < $1.addedAt }
        self.userKey = userKey
        self.name = name
        self.version = version
        self.devices = devices
    }

    public func device(_ key: String) -> Device? {
        let wanted = Self.canonical(key)
        return devices.first { Self.canonical($0.key) == wanted }
    }

    /// Keys compare by their last 32 bytes, whatever prefix and case they were written with.
    static func canonical(_ key: String) -> String { String(key.lowercased().suffix(64)) }
}

/// Whether one of the user's devices can be reached right now.
public enum DevicePresence: String, Sendable { case online, offline }

/// The offline demo's stand-in identity, read from the demo fixture.
public struct DemoIdentity: Equatable, Sendable {
    public let roster: IdentityRoster
    public let phoneKey: String?
    /// The computer the demo plays the part of.
    public let desktopKey: String?
    public let status: [String: DevicePresence]
}

/// What the chart reports when the user taps it: a device's key, or nil when the selection is cleared.
public struct StarChartSelection: Equatable, Sendable {
    public let deviceKey: String?

    /// Nil for a message that is not a selection.
    public init?(message: Any) {
        guard let object = message as? [String: Any], object["type"] as? String == "select" else { return nil }
        deviceKey = object["device_key"] as? String
    }

    public init?(json: String) {
        guard let object = try? JSONSerialization.jsonObject(with: Data(json.utf8)) else { return nil }
        self.init(message: object)
    }
}

/// The desktop's identity star chart, bundled by `npm run build:mobile-star-chart` for the phones'
/// web views, and the state it is drawn from.
public enum IdentityStarChartBundle {
    public static var html: String {
        guard let url = Bundle.module.url(forResource: "identity-star-chart", withExtension: "html"),
              let html = try? String(contentsOf: url, encoding: .utf8) else { return "" }
        return html
    }

    /// The argument to `window.updateStarChart`: the identity as the desktop's chart reads it, the
    /// device selected in the app, and which devices are online when the app knows.
    public static func state(_ identity: IdentityRoster, phoneKey: String?, dark: Bool, chinese: Bool,
                             selected: String? = nil, status: [String: DevicePresence] = [:]) -> String {
        let mine = phoneKey.flatMap { identity.device($0)?.id }
        let devices: [[String: Any]] = identity.devices.map { device in
            ["device_key": device.key, "name": device.name, "preset": device.preset.rawValue,
             "added_at": device.addedAt, "this_device": device.id == mine, "platform": device.platform ?? NSNull()]
        }
        let state: [String: Any] = [
            "identity": ["user_key": identity.userKey, "version": identity.version,
                         "profile": ["name": identity.name], "devices": devices],
            "dark": dark, "locale": chinese ? "zh-CN" : "en",
            "selected": selected ?? NSNull(), "status": status.mapValues(\.rawValue),
        ]
        let data = (try? JSONSerialization.data(withJSONObject: state, options: [.sortedKeys])) ?? Data("{}".utf8)
        return String(decoding: data, as: UTF8.self)
    }
}
