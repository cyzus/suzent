import CryptoKit
import Foundation

/// This phone's device key in the user's Suzent identity, and the bytes it signs.
///
/// Keys are Ed25519, written as the computers write them: hex of `08 01 12 20` followed by the
/// 32 key bytes. A proof signs `suzent-phone-key-v1`, a big-endian length, and
/// `<purpose>:<subject>:<key hex>`.
public struct PhoneKey: Sendable {
    private static let keyPrefix = Data([0x08, 0x01, 0x12, 0x20])
    private static let domain = Data("suzent-phone-key-v1".utf8)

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
