import Foundation

public enum ReconnectTimeouts {
    public static let debounce: Duration = .milliseconds(300)
    public static let probe: Duration = .milliseconds(4500)
    public static let sessionCheck: Duration = .seconds(5)
    public static let activate: Duration = .seconds(12)
}

public enum PreferredRoute: String, Codable, Sendable, Equatable {
    case direct
    case relay
}

public struct ReconnectBackoff: Sendable, Equatable {
    public let baseMilliseconds: Int
    public let maxMilliseconds: Int
    public let jitterFraction: Double

    public init(baseMilliseconds: Int = 500, maxMilliseconds: Int = 15_000, jitterFraction: Double = 0.2) {
        self.baseMilliseconds = max(1, baseMilliseconds)
        self.maxMilliseconds = max(self.baseMilliseconds, maxMilliseconds)
        self.jitterFraction = min(max(jitterFraction, 0.0), 0.5)
    }

    public func delayMilliseconds(forAttempt attempt: Int, random: () -> Double = { Double.random(in: 0...1) }) -> Int {
        let shift = min(max(0, attempt), 10)
        let exponential = min(maxMilliseconds, baseMilliseconds << shift)
        let unit = min(max(random(), 0.0), 1.0)
        let factor = (1.0 - jitterFraction) + (2.0 * jitterFraction * unit)
        let minFloor = max(1, Int((Double(baseMilliseconds) * (1.0 - jitterFraction)).rounded()))
        let jittered = Int((Double(exponential) * factor).rounded())
        return min(maxMilliseconds, max(minFloor, jittered))
    }

    public func delay(forAttempt attempt: Int, random: () -> Double = { Double.random(in: 0...1) }) -> Duration {
        .milliseconds(delayMilliseconds(forAttempt: attempt, random: random))
    }
}

public enum ReconnectFailureDisposition: Sendable, Equatable {
    case retryable
    case authRevoked
    case authForbidden
    case nonRetryable
    case cancelled
}

public func classifyReconnectError(_ error: Error) -> ReconnectFailureDisposition {
    if error is CancellationError { return .cancelled }
    if let clientError = error as? ClientError {
        switch clientError {
        case .http(401): return .authRevoked
        case .http(403): return .authForbidden
        case .http(let code) where (400..<500).contains(code): return .nonRetryable
        case .http(let code) where (500..<600).contains(code): return .retryable
        case .interrupted: return .retryable
        default: return .nonRetryable
        }
    }
    if let pairingError = error as? PairingError {
        return pairingError == .unreachable ? .retryable : .nonRetryable
    }
    if error is RelayCryptoError { return .nonRetryable }
    if let urlError = error as? URLError {
        if urlError.code == .cancelled { return .cancelled }
        let nonRetryableCodes: Set<URLError.Code> = [
            .serverCertificateUntrusted,
            .serverCertificateHasBadDate,
            .serverCertificateNotYetValid,
            .serverCertificateHasUnknownRoot,
            .clientCertificateRejected,
            .userCancelledAuthentication,
            .badURL,
            .unsupportedURL,
        ]
        return nonRetryableCodes.contains(urlError.code) ? .nonRetryable : .retryable
    }
    return .nonRetryable
}

public struct NetworkPathSnapshot: Sendable, Equatable {
    public let satisfied: Bool
    public let fingerprint: String

    public init(satisfied: Bool, fingerprint: String) {
        self.satisfied = satisfied
        self.fingerprint = fingerprint
    }
}

/// Detects unavailable -> available transitions and active path switches while ignoring the initial snapshot.
public struct NetworkPathTracker: Sendable {
    private var previous: NetworkPathSnapshot?

    public init(initial: NetworkPathSnapshot? = nil) {
        self.previous = initial
    }

    public mutating func update(_ next: NetworkPathSnapshot) -> Bool {
        guard let previous else {
            self.previous = next
            return false
        }
        guard next != previous else { return false }
        let wasSatisfied = previous.satisfied
        self.previous = next
        guard next.satisfied else { return false }
        // Either recovered from offline, or switched interfaces/path while online.
        return !wasSatisfied || next.fingerprint != previous.fingerprint
    }
}

public func withConnectionTimeout<Value: Sendable>(
    _ duration: Duration = ReconnectTimeouts.activate,
    operation: @escaping @Sendable () async throws -> Value
) async throws -> Value {
    try await withThrowingTaskGroup(of: Value.self) { group in
        group.addTask { try await operation() }
        group.addTask {
            try await Task.sleep(for: duration)
            throw URLError(.timedOut)
        }
        defer { group.cancelAll() }
        return try await group.next()!
    }
}

public enum ConnectionRoute: Sendable, Equatable {
    case direct(String)
    case relay
}

private func probeDirectOrigins(
    _ origins: [String],
    timeout: Duration,
    probe: @escaping @Sendable (ConnectionRoute) async throws -> Void
) async throws -> ConnectionRoute? {
    guard !origins.isEmpty else { return nil }
    do {
        return try await withConnectionTimeout(timeout) {
            try await withThrowingTaskGroup(of: ConnectionRoute?.self) { group in
                for origin in origins {
                    let route = ConnectionRoute.direct(origin)
                    group.addTask {
                        do {
                            try Task.checkCancellation()
                            try await probe(route)
                            return route
                        } catch {
                            try Task.checkCancellation()
                            return nil
                        }
                    }
                }
                defer { group.cancelAll() }
                for try await route in group {
                    if let route {
                        try Task.checkCancellation()
                        return route
                    }
                }
                return nil
            }
        }
    } catch {
        try Task.checkCancellation()
        return nil
    }
}

private func probeRelayRoute(
    timeout: Duration,
    probe: @escaping @Sendable (ConnectionRoute) async throws -> Void
) async throws -> ConnectionRoute? {
    do {
        return try await withConnectionTimeout(timeout) { () async throws -> ConnectionRoute in
            try Task.checkCancellation()
            try await probe(.relay)
            return .relay
        }
    } catch {
        try Task.checkCancellation()
        return nil
    }
}

public func resolveConnectionRoute(
    origins: [String],
    hasRelay: Bool,
    preferred: PreferredRoute? = nil,
    probeTimeout: Duration = ReconnectTimeouts.probe,
    probe: @escaping @Sendable (ConnectionRoute) async throws -> Void
) async throws -> ConnectionRoute {
    try Task.checkCancellation()
    var visited = Set<String>()
    let uniqueOrigins = origins.filter { visited.insert($0).inserted }

    switch preferred {
    case .relay:
        if hasRelay, let relay = try await probeRelayRoute(timeout: probeTimeout, probe: probe) {
            return relay
        }
        if let direct = try await probeDirectOrigins(uniqueOrigins, timeout: probeTimeout, probe: probe) {
            return direct
        }
        throw PairingError.unreachable
    case .direct:
        if let direct = try await probeDirectOrigins(uniqueOrigins, timeout: probeTimeout, probe: probe) {
            return direct
        }
        if hasRelay, let relay = try await probeRelayRoute(timeout: probeTimeout, probe: probe) {
            return relay
        }
        throw PairingError.unreachable
    case nil:
        return try await withThrowingTaskGroup(of: ConnectionRoute?.self) { group in
            let routes = uniqueOrigins.map(ConnectionRoute.direct) + (hasRelay ? [.relay] : [])
            for route in routes {
                group.addTask {
                    do {
                        if route == .relay && !uniqueOrigins.isEmpty { try await Task.sleep(for: .milliseconds(300)) }
                        try Task.checkCancellation()
                        try await withConnectionTimeout(probeTimeout) {
                            try await probe(route)
                        }
                        return route
                    } catch {
                        try Task.checkCancellation()
                        return nil
                    }
                }
            }
            defer { group.cancelAll() }
            for try await route in group {
                if let route {
                    try Task.checkCancellation()
                    return route
                }
            }
            throw PairingError.unreachable
        }
    }
}
