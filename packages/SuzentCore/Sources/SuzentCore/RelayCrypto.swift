import CryptoKit
import Foundation

/// The phone's half of `suzent-e2e/1`, the end-to-end encryption between a paired phone and its
/// desktop over a self-hosted relay, and of `suzent-e2e/2`, which adds ML-KEM-768 on iOS 26 and
/// later. docs/08-developing/protocols/relay.md describes the format and
/// packages/mobile-contract/relay-e2e-*vectors.json pin it.
public enum RelayCryptoError: Error, Sendable {
    case invalidKey, handshake, authentication, malformed
}

/// The phone's handshake secrets. With a KEM seed it offers `suzent-e2e/2` and accepts only that.
public struct RelayHandshake {
    let ephemeral: P256.KeyAgreement.PrivateKey
    let kemSeed: Data?
    let kemPublic: Data

    public init(ephemeral: P256.KeyAgreement.PrivateKey = .init()) {
        self.ephemeral = ephemeral
        kemSeed = nil
        kemPublic = Data()
    }

    @available(iOS 26, macOS 26, *)
    init(ephemeral: P256.KeyAgreement.PrivateKey = .init(), kem: MLKEM768.PrivateKey) {
        self.ephemeral = ephemeral
        kemSeed = kem.seedRepresentation
        kemPublic = kem.publicKey.rawRepresentation
    }

    /// A fresh handshake: hybrid when the desktop advertises `e2e` 2 and this OS has ML-KEM.
    public static func start(hybrid: Bool) -> RelayHandshake {
        if hybrid {
            if #available(iOS 26, macOS 26, *) {
                if let kem = try? MLKEM768.PrivateKey() { return RelayHandshake(kem: kem) }
            }
        }
        return RelayHandshake()
    }

    public var firstMessage: Data { ephemeral.publicKey.x963Representation + kemPublic }
}

public enum RelayCrypto {
    static let protocolName = Data("suzent-e2e/1".utf8)
    static let protocolNameV2 = Data("suzent-e2e/2".utf8)
    static let pointSize = 65
    static let tagSize = 16
    static let kemPublicSize = 1184
    static let kemCiphertextSize = 1088

    struct Keys {
        let transcript: Data
        let confirm: SymmetricKey
        let phoneToDesktop: SymmetricKey
        let desktopToPhone: SymmetricKey
    }

    public static func publicKey(_ data: Data) throws -> P256.KeyAgreement.PublicKey {
        guard data.count == pointSize, data.first == 0x04 else { throw RelayCryptoError.invalidKey }
        do { return try P256.KeyAgreement.PublicKey(x963Representation: data) }
        catch { throw RelayCryptoError.invalidKey }
    }

    static func nonce(_ counter: UInt64) throws -> AES.GCM.Nonce {
        var bytes = Data(count: 4)
        withUnsafeBytes(of: counter.bigEndian) { bytes.append(contentsOf: $0) }
        return try AES.GCM.Nonce(data: bytes)
    }

    /// `kem` is the phone's ML-KEM public key, the desktop's ciphertext and the shared secret, for v2.
    static func derive(channel: String, staticPublic: Data, phoneEphemeral: Data, desktopEphemeral: Data,
                       es: SharedSecret, ee: SharedSecret, kem: (publicKey: Data, ciphertext: Data, shared: Data)? = nil) -> Keys {
        let name = kem == nil ? protocolName : protocolNameV2
        var hasher = SHA256()
        hasher.update(data: name)
        hasher.update(data: Data(SHA256.hash(data: Data(channel.utf8))))
        hasher.update(data: staticPublic)
        hasher.update(data: phoneEphemeral)
        hasher.update(data: kem?.publicKey ?? Data())
        hasher.update(data: desktopEphemeral)
        hasher.update(data: kem?.ciphertext ?? Data())
        let transcript = Data(hasher.finalize())
        let ikm = es.withUnsafeBytes { Data($0) } + ee.withUnsafeBytes { Data($0) } + (kem?.shared ?? Data())
        let okm = HKDF<SHA256>.deriveKey(inputKeyMaterial: SymmetricKey(data: ikm), salt: transcript,
                                         info: name + Data(" keys".utf8), outputByteCount: 96)
        let raw = okm.withUnsafeBytes { Data($0) }
        return Keys(transcript: transcript,
                    confirm: SymmetricKey(data: raw.subdata(in: 0..<32)),
                    phoneToDesktop: SymmetricKey(data: raw.subdata(in: 32..<64)),
                    desktopToPhone: SymmetricKey(data: raw.subdata(in: 64..<96)))
    }

    /// Checks the desktop's reply against the static key from the pairing QR code and opens the session.
    public static func finish(handshake: RelayHandshake, staticKey: Data, channel: String,
                              reply: Data) throws -> RelaySession {
        let reply = Data(reply)
        let ciphertextSize = handshake.kemSeed == nil ? 0 : kemCiphertextSize
        guard reply.count == pointSize + ciphertextSize + tagSize else { throw RelayCryptoError.handshake }
        let desktopEphemeral = reply.subdata(in: 0..<pointSize)
        let ciphertext = reply.subdata(in: pointSize..<(pointSize + ciphertextSize))
        let peer = try publicKey(desktopEphemeral)
        let desktopStatic = try publicKey(staticKey)
        var kem: (publicKey: Data, ciphertext: Data, shared: Data)?
        if let seed = handshake.kemSeed {
            guard #available(iOS 26, macOS 26, *) else { throw RelayCryptoError.handshake }
            do {
                let secret = try MLKEM768.PrivateKey(seedRepresentation: seed, publicKey: nil).decapsulate(ciphertext)
                kem = (handshake.kemPublic, ciphertext, secret.withUnsafeBytes { Data($0) })
            } catch { throw RelayCryptoError.handshake }
        }
        let ephemeral = handshake.ephemeral
        let keys = derive(channel: channel, staticPublic: staticKey,
                          phoneEphemeral: ephemeral.publicKey.x963Representation,
                          desktopEphemeral: desktopEphemeral,
                          es: try ephemeral.sharedSecretFromKeyAgreement(with: desktopStatic),
                          ee: try ephemeral.sharedSecretFromKeyAgreement(with: peer), kem: kem)
        do {
            let box = try AES.GCM.SealedBox(nonce: nonce(0), ciphertext: Data(),
                                            tag: reply.subdata(in: (pointSize + ciphertextSize)..<reply.count))
            _ = try AES.GCM.open(box, using: keys.confirm, authenticating: keys.transcript)
        } catch { throw RelayCryptoError.handshake }
        return RelaySession(send: keys.phoneToDesktop, receive: keys.desktopToPhone)
    }

    public static func finish(ephemeral: P256.KeyAgreement.PrivateKey, staticKey: Data, channel: String,
                              reply: Data) throws -> RelaySession {
        try finish(handshake: RelayHandshake(ephemeral: ephemeral), staticKey: staticKey, channel: channel, reply: reply)
    }

    /// The desktop's half. Only tests use it, as a stand-in for the Python implementation.
    static func respond(staticKey: P256.KeyAgreement.PrivateKey, channel: String, first: Data,
                        ephemeral: P256.KeyAgreement.PrivateKey = .init()) throws -> (reply: Data, session: RelaySession) {
        let first = Data(first)
        let phonePoint = first.prefix(pointSize)
        let phone = try publicKey(Data(phonePoint))
        var kem: (publicKey: Data, ciphertext: Data, shared: Data)?
        switch first.count {
        case pointSize: break
        case pointSize + kemPublicSize:
            guard #available(iOS 26, macOS 26, *) else { throw RelayCryptoError.handshake }
            let kemPublic = first.subdata(in: pointSize..<first.count)
            let result = try MLKEM768.PublicKey(rawRepresentation: kemPublic).encapsulate()
            kem = (kemPublic, result.encapsulated, result.sharedSecret.withUnsafeBytes { Data($0) })
        default: throw RelayCryptoError.handshake
        }
        let desktopEphemeral = ephemeral.publicKey.x963Representation
        let keys = derive(channel: channel, staticPublic: staticKey.publicKey.x963Representation,
                          phoneEphemeral: Data(phonePoint), desktopEphemeral: desktopEphemeral,
                          es: try staticKey.sharedSecretFromKeyAgreement(with: phone),
                          ee: try ephemeral.sharedSecretFromKeyAgreement(with: phone), kem: kem)
        let proof = try AES.GCM.seal(Data(), using: keys.confirm, nonce: nonce(0), authenticating: keys.transcript)
        return (desktopEphemeral + (kem?.ciphertext ?? Data()) + proof.tag,
                RelaySession(send: keys.desktopToPhone, receive: keys.phoneToDesktop))
    }
}

/// AES-256-GCM in each direction with per-direction message counters as nonces, so a replayed,
/// dropped or reordered message fails to decrypt.
public final class RelaySession: @unchecked Sendable {
    private let sendKey: SymmetricKey
    private let receiveKey: SymmetricKey
    private let lock = NSLock()
    private var sent: UInt64 = 0
    private var received: UInt64 = 0

    init(send: SymmetricKey, receive: SymmetricKey) {
        sendKey = send
        receiveKey = receive
    }

    public func encrypt(_ plaintext: Data) throws -> Data {
        try lock.withLock {
            let box = try AES.GCM.seal(plaintext, using: sendKey, nonce: RelayCrypto.nonce(sent))
            sent += 1
            return box.ciphertext + box.tag
        }
    }

    public func decrypt(_ message: Data) throws -> Data {
        try lock.withLock {
            let message = Data(message)
            guard message.count >= RelayCrypto.tagSize else { throw RelayCryptoError.authentication }
            let split = message.count - RelayCrypto.tagSize
            do {
                let box = try AES.GCM.SealedBox(nonce: RelayCrypto.nonce(received),
                                                ciphertext: message.subdata(in: 0..<split),
                                                tag: message.subdata(in: split..<message.count))
                let plaintext = try AES.GCM.open(box, using: receiveKey)
                received += 1
                return plaintext
            } catch { throw RelayCryptoError.authentication }
        }
    }
}
