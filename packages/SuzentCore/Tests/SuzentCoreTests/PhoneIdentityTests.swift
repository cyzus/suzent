import CryptoKit
import Foundation
import Testing
@testable import SuzentCore

// Made by the desktop's own code (suzent.identity.keys and suzent.mobile.identity), so the phone
// and the computer agree on the key encoding and the proof bytes. CryptoKit signs with fresh
// randomness, so the signature is checked by verifying it rather than by comparing bytes.
private let seed = Data((0..<32).map(UInt8.init))
private let keyHex = "0801122003a107bff3ce10be1d70dd18e74bc09967e4d6309ba50d5f1ddc8664125531b8"
private let messageHex = "73757a656e742d70686f6e652d6b65792d76310000006f636c61696d3a3030303030303030303030303030303030303030303030303030303030303030"
    + "3a303830313132323030336131303762666633636531306265316437306464313865373462633039393637653464363330396261353064356631646463383636343132353533316238"
private let desktopProof = "e129d1906b79d53bd4764cba879f81abf5d06a752235e08a9e26f586a1e11e83709883495bd0b1514778f95406e61c12753fa22f8f896be459bbe6d6c91ebe09"

private func bytes(_ hex: String) -> Data {
    var data = Data()
    var index = hex.startIndex
    while index < hex.endIndex {
        let next = hex.index(index, offsetBy: 2)
        data.append(UInt8(hex[index..<next], radix: 16)!)
        index = next
    }
    return data
}

@Test func phoneKeyAndProofMatchTheComputer() throws {
    let key = try PhoneKey(seed: seed)
    #expect(key.publicHex == keyHex)
    let message = PhoneKey.proofMessage(purpose: "claim", subject: String(repeating: "0", count: 32), keyHex: key.publicHex)
    #expect(message == bytes(messageHex))
    let publicKey = try Curve25519.Signing.PublicKey(rawRepresentation: bytes(keyHex).dropFirst(4))
    let proof = try key.proof(purpose: "claim", subject: String(repeating: "0", count: 32))
    #expect(publicKey.isValidSignature(bytes(proof), for: message))
    #expect(publicKey.isValidSignature(bytes(desktopProof), for: message))
}

@Test func phoneKeySurvivesItsSeed() throws {
    let key = PhoneKey.generate()
    #expect(try PhoneKey(seed: key.seed).publicHex == key.publicHex)
    #expect(PhoneKey.generate().publicHex != key.publicHex)
}

@Test func identityStatusReadsTheRoster() throws {
    let joined = try IdentityStatus(json: Data(#"{"status":"joined","roster":{"body":{"version":3}}}"#.utf8))
    #expect(joined.status == "joined")
    #expect(IdentityStatus.version(of: try #require(joined.roster)) == 3)
    let pending = try IdentityStatus(json: Data(#"{"status":"pending"}"#.utf8))
    #expect(pending.roster == nil)
    let collected = try IdentityStatus.roster(in: ["identity": ["roster": ["body": ["version": 5]]]])
    #expect(IdentityStatus.version(of: try #require(collected)) == 5)
}

@Test func phonePqKeyAnnouncementMatchesTheComputer() throws {
    let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
    let data = try Data(contentsOf: root.appendingPathComponent("mobile-contract/phone-pq-key-vectors.json"))
    let vectors = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
    let announced = try #require(vectors["announcement"] as? [String: String])
    let key = try PhoneKey(seed: bytes(vectors["ed25519_seed"] as! String))
    #expect(PhoneKey.pqSeed(key.seed) == bytes(vectors["ml_dsa_seed"] as! String))
    guard #available(iOS 26, macOS 26, *) else { return }
    let ours = try key.pqAnnouncement()
    #expect(ours["pq_key"] == announced["pq_key"])
    let pqPublic = try key.pqPrivateKey().publicKey
    let message = PhoneKey.pqKeyMessage(keyHex: key.publicHex, pqPublic: pqPublic.rawRepresentation)
    #expect(message == bytes(vectors["message"] as! String))
    let edPublic = try Curve25519.Signing.PublicKey(rawRepresentation: bytes(key.publicHex).dropFirst(4))
    for signature in [ours["sig"]!, announced["sig"]!] {
        #expect(edPublic.isValidSignature(bytes(signature), for: message))
    }
    for signature in [ours["pq_sig"]!, announced["pq_sig"]!] {
        let raw = try #require(Data(base64URL: signature))
        #expect(pqPublic.isValidSignature(raw, for: message))
    }
}
