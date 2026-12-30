import Foundation

/// A paired desktop credential. The field names are the Keychain JSON shape and must stay stable.
public struct Connection: Codable, Sendable, Equatable {
    public var origins: [String]?
    public var tls: DeviceTrust?
    public var previousOrigins: [String]?
    public var previousTLS: DeviceTrust?
    public var origin: String
    public let hostToken: String
    public var nodeToken: String
    public var clientProtocol: Int?
    public var previousToken: String?
    public var previousOrigin: String?
    /// The desktop's relay, tried after the direct origins.
    public var relay: RelayRoute?
    /// The route kind that last connected successfully, prioritized on the next reconnect.
    public var lastRoute: PreferredRoute?

    public init(origins: [String]? = nil, tls: DeviceTrust? = nil, previousOrigins: [String]? = nil, previousTLS: DeviceTrust? = nil,
                origin: String, hostToken: String, nodeToken: String = "", clientProtocol: Int? = nil,
                previousToken: String? = nil, previousOrigin: String? = nil, relay: RelayRoute? = nil,
                lastRoute: PreferredRoute? = nil) {
        self.origins = origins; self.tls = tls; self.previousOrigins = previousOrigins; self.previousTLS = previousTLS
        self.origin = origin; self.hostToken = hostToken; self.nodeToken = nodeToken; self.clientProtocol = clientProtocol
        self.previousToken = previousToken; self.previousOrigin = previousOrigin; self.relay = relay; self.lastRoute = lastRoute
    }

    public init(from decoder: any Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        origins = try values.decodeIfPresent([String].self, forKey: .origins)
        tls = try values.decodeIfPresent(DeviceTrust.self, forKey: .tls)
        previousOrigins = try values.decodeIfPresent([String].self, forKey: .previousOrigins)
        previousTLS = try values.decodeIfPresent(DeviceTrust.self, forKey: .previousTLS)
        origin = try values.decode(String.self, forKey: .origin)
        hostToken = try values.decode(String.self, forKey: .hostToken)
        nodeToken = try values.decodeIfPresent(String.self, forKey: .nodeToken) ?? ""
        clientProtocol = try values.decodeIfPresent(Int.self, forKey: .clientProtocol)
        previousToken = try values.decodeIfPresent(String.self, forKey: .previousToken)
        previousOrigin = try values.decodeIfPresent(String.self, forKey: .previousOrigin)
        relay = try? values.decodeIfPresent(RelayRoute.self, forKey: .relay)
        lastRoute = try? values.decodeIfPresent(PreferredRoute.self, forKey: .lastRoute)
    }

    public var host: String { URLComponents(string: origin)?.host ?? origin }

    /// Pinned trust identifies a desktop across address changes; without it only a shared address can.
    public func matches(tls other: DeviceTrust?, origins candidates: [String]) -> Bool {
        if let tls, let other { return tls.fingerprint.lowercased() == other.fingerprint.lowercased() }
        let mine = Set(([origin] + (origins ?? [])).compactMap(normalizedOrigin))
        return candidates.compactMap(normalizedOrigin).contains { mine.contains($0) }
    }

    public func matches(_ invitation: PairingInvitation) -> Bool {
        matches(tls: invitation.tls, origins: [invitation.origin] + (invitation.origins ?? []))
    }
}

/// The addresses a desktop answers on now, and the CA that signs its certificate for them.
public struct DirectRoute: Decodable, Sendable, Equatable {
    public let origins: [String]
    public let tls: DeviceTrust

    public init(origins: [String], tls: DeviceTrust) { self.origins = origins; self.tls = tls }
}

extension Connection {
    private static let maxOrigins = 6

    /// Takes over the desktop's current addresses, ahead of the ones already known. They only count
    /// under the CA this phone pinned. Pairing through the relay never sees that CA, so a phone without
    /// one accepts it over the relay, whose end-to-end key the QR code pinned.
    public mutating func follow(_ route: DirectRoute, viaRelay: Bool) {
        let known = origins ?? []
        if tls == nil {
            guard viaRelay, ([origin] + known).allSatisfy(isLocalOrigin),
                  (try? route.tls.certificate()) != nil else { return }
        } else if tls?.fingerprint != route.tls.fingerprint { return }
        var visited = Set<String>()
        let current = route.origins.filter { (try? Backend($0, allowHTTP: false)) != nil }
        origins = Array((current + known).filter { visited.insert($0).inserted }.prefix(Self.maxOrigins))
        tls = tls ?? route.tls
    }
}

/// No public CA vouches for an IP address or a .local name, so pinning the device CA loses nothing.
private func isLocalOrigin(_ raw: String) -> Bool {
    guard let host = URLComponents(string: raw)?.host?.lowercased() else { return false }
    return host.hasSuffix(".local") || host.contains(":") || host.allSatisfy { $0.isNumber || $0 == "." }
}

public func normalizedOrigin(_ raw: String) -> String? {
    guard let parts = URLComponents(string: raw.trimmingCharacters(in: .whitespacesAndNewlines)),
          let scheme = parts.scheme?.lowercased(), let host = parts.host?.lowercased(), !host.isEmpty else { return nil }
    let port = parts.port.flatMap { (scheme == "https" && $0 == 443) || (scheme == "http" && $0 == 80) ? nil : $0 }
    return "\(scheme)://\(host)\(port.map { ":\($0)" } ?? "")"
}

public struct SavedDesktop: Codable, Sendable, Equatable, Identifiable {
    public let id: String
    public var name: String
    public var connection: Connection

    public init(id: String = UUID().uuidString, name: String, connection: Connection) {
        self.id = id; self.name = name; self.connection = connection
    }
}

public struct SavedDesktops: Codable, Sendable, Equatable {
    public var activeId: String?
    public var desktops: [SavedDesktop]

    public init(activeId: String? = nil, desktops: [SavedDesktop] = []) {
        self.activeId = activeId; self.desktops = desktops
    }

    public var active: SavedDesktop? { desktops.first { $0.id == activeId } }

    public func desktop(_ id: String) -> SavedDesktop? { desktops.first { $0.id == id } }

    public func matching(_ invitation: PairingInvitation) -> SavedDesktop? {
        desktops.first { $0.connection.matches(invitation) }
    }

    public mutating func upsert(_ desktop: SavedDesktop) {
        if let index = desktops.firstIndex(where: { $0.id == desktop.id }) { desktops[index] = desktop }
        else { desktops.append(desktop) }
    }

    public mutating func update(_ id: String, connection: Connection) {
        guard let index = desktops.firstIndex(where: { $0.id == id }) else { return }
        desktops[index].connection = connection
    }

    public mutating func rename(_ id: String, to name: String) {
        let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, let index = desktops.firstIndex(where: { $0.id == id }) else { return }
        desktops[index].name = trimmed
    }

    /// Removing the active desktop hands the session to the first remaining one, if any.
    public mutating func remove(_ id: String) {
        desktops.removeAll { $0.id == id }
        if activeId == id || active == nil { activeId = desktops.first?.id }
    }

    public static func legacy(_ connection: Connection, id: String = UUID().uuidString) -> SavedDesktops {
        SavedDesktops(activeId: id, desktops: [SavedDesktop(id: id, name: connection.host, connection: connection)])
    }

    /// Accepts both the list payload and the single-connection payload written by earlier versions.
    public static func decode(_ data: Data) throws -> SavedDesktops {
        let decoder = JSONDecoder()
        if let list = try? decoder.decode(SavedDesktops.self, from: data) { return list }
        return legacy(try decoder.decode(Connection.self, from: data))
    }
}
