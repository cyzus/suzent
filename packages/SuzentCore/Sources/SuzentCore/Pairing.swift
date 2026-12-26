import Foundation
import CryptoKit

public struct ClientPermissions: Codable, Sendable {
    public let chatIds: [String]
    public let allChats: Bool
    public let createChats: Bool
    public var manageChats: Bool? = nil
    public let send: Bool
    public let stop: Bool
    public let approveTools: Bool?
}

public struct ClientDevice: Codable, Sendable {
    public let deviceId: String
    public let displayName: String
    public let platform: String
    public let permissions: ClientPermissions
}

public struct ClientSession: Decodable, Sendable {
    public let device: ClientDevice
    public let clientProtocol: Int
    public let streamProtocols: [Int]
    public let pairingRepair: Int?
    public let attachments: Int?
    public let scheduledTasks: Int?
    public var mailbox: Int? = nil
    /// The desktop can mark inbox notifications unread again.
    public var mailboxUnread: Int? = nil
    public var chatPagination: Int? = nil
    public var messagePagination: Int? = nil
    public var resourceApi: Int? = nil
    public var voice: Int? = nil
    /// The desktop creates a new call's chat itself and drops it if the call sends nothing.
    public var voiceNewChat: Int? = nil
    public var chatOverview: Int? = nil
    /// The desktop serves Regent's board of chats by where they stand.
    public var chatStates: Int? = nil
    public var surfaces: Int? = nil
    public var steer: Int? = nil
    /// Sends may say the phone's time zone.
    public var timeZone: Int? = nil
    /// The Node connection accepts this phone's own credential, with no second approval.
    public var phoneNode: Int? = nil
    public var toolDetail: Int? = nil
    public var artifacts: Int? = nil
    public var desktopName: String? = nil
    /// The desktop's identity device key, so the phone can find it in the user's roster.
    public var deviceKey: String? = nil
    /// The desktop's current relay, so a phone paired before the relay was set up learns it.
    public var relay: RelayRoute? = nil
    /// Where the desktop answers directly right now, so the phone follows it to a new address.
    public var direct: DirectRoute? = nil
    /// The desktop serves individual mailbox item payloads on demand.
    public var mailboxItem: Int? = nil
    /// Live unread inbox notification count included in session polls.
    public var mailboxUnreadCount: Int? = nil
    /// The desktop serves resized image thumbnails for artifact files via `?w=`.
    public var artifactThumbs: Int? = nil

    public var supportsAttachments: Bool { attachments == 1 }
    public var supportsScheduledTasks: Bool { scheduledTasks == 1 }
    public var supportsChatOverview: Bool { chatOverview == 1 }
    public var supportsChatStates: Bool { chatStates == 1 }
    public var supportsSurfaces: Bool { surfaces == 1 }
    public var supportsSteer: Bool { steer == 1 }
    public var supportsPhoneNode: Bool { phoneNode == 1 }
    public var supportsToolDetail: Bool { toolDetail == 1 }
    public var supportsArtifacts: Bool { artifacts == 1 }
    public var supportsMessagePagination: Bool { messagePagination == 1 }
    public var supportsVoiceNewChat: Bool { voiceNewChat == 1 }
    public var supportsMailboxUnread: Bool { mailboxUnread == 1 }
    public var supportsMailboxItem: Bool { mailboxItem == 1 }
    public var supportsArtifactThumbs: Bool { artifactThumbs == 1 }

    public func validate() throws {
        guard clientProtocol == 1, streamProtocols.contains(1) else { throw PairingError.incompatible }
    }
}

public struct MobileCapabilities: Decodable, Sendable {
    public let clientProtocol: Int
    public let pairingProtocol: Int
    public let streamProtocols: [Int]
    public let pairingRepair: Int?
    public let installationId: Int?
    public let identity: Int?
    public let pqKey: Int?
    public var pushAlerts: Int? = nil

    public var supportsPushAlerts: Bool { (pushAlerts ?? 0) >= 1 }
    /// Version 2 lets the phone choose the optional `reply` and `inbox` alerts.
    public var supportsAlertCategories: Bool { (pushAlerts ?? 0) >= 2 }

    public func validate() throws {
        guard clientProtocol == 1, pairingProtocol == 1, streamProtocols.contains(1) else {
            throw PairingError.incompatible
        }
    }
}

public struct PairingInvitation: Decodable, Sendable {
    public var tls: DeviceTrust?
    public let tlsFingerprint: String?
    public var secure: Bool { tls != nil || tlsFingerprint != nil }
    public let type: String
    public let pairingProtocol: Int
    public let approval: String?
    public var phoneConfirmation: Bool { approval == "phone" }
    public var origin: String
    public var origins: [String]?
    public let pairingId: String
    public let invitation: String
    public let expiresAt: Double
    /// Set when the desktop has a relay: the fallback when none of the origins answer.
    public var relay: RelayRoute?

    public static func parse(_ text: String, allowHTTP: Bool = false, now: Date = Date()) throws -> Self {
        guard text.utf8.count <= 4096 else { throw PairingError.invalidInvitation }
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        var value: Self
        do { value = try decoder.decode(Self.self, from: Data(text.utf8)) }
        catch { throw PairingError.invalidInvitation }
        guard value.type == "suzent.mobile", [1, 2, 3].contains(value.pairingProtocol) else { throw PairingError.incompatible }
        guard (value.pairingProtocol == 2) == (value.tls != nil),
              (value.pairingProtocol == 3) == (value.tlsFingerprint != nil),
              value.tlsFingerprint.map({ $0.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil }) ?? true else {
            throw PairingError.invalidInvitation
        }
        if let tls = value.tls { _ = try tls.certificate() }
        guard value.approval == nil || value.approval == "phone" else { throw PairingError.incompatible }
        guard value.expiresAt > now.timeIntervalSince1970 else { throw PairingError.expired }
        guard value.pairingId.range(of: "^[a-f0-9]{32}$", options: .regularExpression) != nil,
              value.invitation.range(of: "^[A-Za-z0-9_-]{40,64}$", options: .regularExpression) != nil else {
            throw PairingError.invalidInvitation
        }
        guard (value.origins?.count ?? 0) <= 6 else { throw PairingError.invalidInvitation }
        var candidates: [String] = []
        for origin in [value.origin] + (value.origins ?? []) {
            _ = try Backend(origin, allowHTTP: true)
            if !candidates.contains(origin) { candidates.append(origin) }
        }
        guard candidates.count <= 6 else { throw PairingError.invalidInvitation }
        if value.pairingProtocol != 1, candidates.contains(where: { URL(string: $0)?.scheme != "https" }) {
            throw PairingError.invalidInvitation
        }
        let usable = try candidates.filter { try Backend($0, allowHTTP: true).url.scheme == "https" || allowHTTP }
        guard let first = usable.first else { throw PairingError.invalidInvitation }
        value.origin = first
        value.origins = usable
        value.relay = value.relay?.validated(allowHTTP: allowHTTP)
        return value
    }

    public func resolving<Value: Sendable>(probe: @escaping @Sendable (String) async throws -> Value) async throws -> (invitation: Self, value: Value) {
        try Task.checkCancellation()
        guard expiresAt > Date().timeIntervalSince1970 else { throw PairingError.expired }
        return try await withThrowingTaskGroup(of: (String, Value)?.self) { group in
            for candidate in origins ?? [origin] {
                group.addTask {
                    do { return (candidate, try await probe(candidate)) }
                    catch { try Task.checkCancellation(); return nil }
                }
            }
            for try await result in group {
                if let (candidate, value) = result {
                    group.cancelAll()
                    try Task.checkCancellation()
                    guard expiresAt > Date().timeIntervalSince1970 else { throw PairingError.expired }
                    var invitation = self
                    invitation.origin = candidate
                    return (invitation, value)
                }
            }
            throw secure ? PairingError.secureConnection : PairingError.unreachable
        }
    }

}

public struct PairingPreview: Decodable, Sendable {
    public let pairingId: String
    public let approval: String
    public let desktopName: String
    public let permissions: ClientPermissions
    public let expiresAt: Double

    public func validate(_ invitation: PairingInvitation) throws {
        guard pairingId == invitation.pairingId, approval == "phone" else { throw PairingError.invalidInvitation }
        guard expiresAt > Date().timeIntervalSince1970 else { throw PairingError.expired }
    }
}

public struct PairingClaim: Decodable, Sendable {
    public let serverProof: String?
    public let pickupSecret: String
    public let expiresAt: Double
}

public struct PairingResult: Decodable, Sendable {
    public let status: String
    public let token: String?
    public let reused: Bool?
    public let device: ClientDevice?
    /// The signed roster, when the computer added this phone to the user's identity.
    public var identityRoster: Data?

    private enum CodingKeys: String, CodingKey { case status, token, reused, device }
}

public enum PairingError: Error, LocalizedError {
    case invalidInvitation, incompatible, expired, denied, unreachable, secureConnection

    public var errorDescription: String? {
        switch self {
        case .invalidInvitation: return String(localized: "Invalid pairing invitation. Scan a new QR code from your desktop.")
        case .incompatible: return String(localized: "This backend is incompatible. Update Suzent on your desktop and phone.")
        case .expired: return String(localized: "Pairing expired. Generate a new QR code on your desktop.")
        case .unreachable: return String(localized: "None of the desktop addresses could be reached with a compatible protocol. Check Wi-Fi or Tailscale and update the desktop app.")
        case .secureConnection: return String(localized: "Could not establish a trusted connection. Check the network, or scan again if the desktop identity changed.")
        case .denied: return String(localized: "Pairing was declined on the desktop.")
        }
    }
}


public func pairingRepairProof(token: String, invitation: PairingInvitation, side: String) -> String {
    let key = SymmetricKey(data: SHA256.hash(data: Data(token.utf8)))
    let message = "suzent-mobile-repair-v1:\(side):\(invitation.pairingId):\(invitation.invitation)"
    return HMAC<SHA256>.authenticationCode(for: Data(message.utf8), using: key)
        .map { String(format: "%02x", $0) }.joined()
}
