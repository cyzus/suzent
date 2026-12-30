import Foundation
import Testing
@testable import SuzentCore

@Test func connectionCompletesBeforeDeadline() async throws {
    let value = try await withConnectionTimeout(.seconds(1)) { 42 }
    #expect(value == 42)
}

@Test func stalledConnectionTimesOut() async {
    do {
        try await withConnectionTimeout(.milliseconds(20)) {
            try await Task.sleep(for: .seconds(60))
        }
        Issue.record("A stalled connection must time out")
    } catch {
        #expect((error as? URLError)?.code == .timedOut)
    }
}

@Test func cancelledConnectionDoesNotWaitForDeadline() async {
    let attempt = Task {
        try await withConnectionTimeout(.seconds(60)) {
            try await Task.sleep(for: .seconds(60))
        }
    }
    attempt.cancel()
    do {
        try await attempt.value
        Issue.record("A cancelled connection must not succeed")
    } catch {
        #expect(error is CancellationError)
    }
}

@Test func reconnectRacesSlowAddressesAndCancelsLosers() async throws {
    let route = try await withConnectionTimeout(.seconds(2)) {
        try await resolveConnectionRoute(origins: ["slow", "fast"], hasRelay: true) { route in
            if route != .direct("fast") { try await Task.sleep(for: .seconds(60)) }
        }
    }
    #expect(route == .direct("fast"))
}

@Test func reconnectRelayDoesNotWaitForDirectTimeout() async throws {
    let route = try await withConnectionTimeout(.seconds(2)) {
        try await resolveConnectionRoute(origins: ["slow"], hasRelay: true) { route in
            if route != .relay { try await Task.sleep(for: .seconds(60)) }
        }
    }
    #expect(route == .relay)
}

@Test func reconnectReportsAllRoutesFailing() async {
    do {
        _ = try await resolveConnectionRoute(origins: ["one", "two"], hasRelay: true) { _ in
            throw URLError(.cannotConnectToHost)
        }
        Issue.record("Unreachable routes must fail")
    } catch { #expect(error is PairingError) }
}

@Test func reconnectCancellationDoesNotBecomeUnreachable() async {
    let attempt = Task {
        try await resolveConnectionRoute(origins: ["slow"], hasRelay: true) { _ in
            try await Task.sleep(for: .seconds(60))
        }
    }
    attempt.cancel()
    do {
        _ = try await attempt.value
        Issue.record("Cancelled reconnect must not succeed")
    } catch { #expect(error is CancellationError) }
}

@Test func reconnectBackoffGrowsExponentiallyCapsAtFifteenSecondsAndJitters() {
    let backoff = ReconnectBackoff()
    #expect(backoff.delayMilliseconds(forAttempt: 0, random: { 0.5 }) == 500)
    #expect(backoff.delayMilliseconds(forAttempt: 1, random: { 0.5 }) == 1000)
    #expect(backoff.delayMilliseconds(forAttempt: 2, random: { 0.5 }) == 2000)
    #expect(backoff.delayMilliseconds(forAttempt: 3, random: { 0.5 }) == 4000)
    #expect(backoff.delayMilliseconds(forAttempt: 4, random: { 0.5 }) == 8000)
    #expect(backoff.delayMilliseconds(forAttempt: 5, random: { 0.5 }) == 15_000)
    #expect(backoff.delayMilliseconds(forAttempt: 12, random: { 0.5 }) == 15_000)

    #expect(backoff.delayMilliseconds(forAttempt: 0, random: { 0.0 }) == 400)
    #expect(backoff.delayMilliseconds(forAttempt: 0, random: { 1.0 }) == 600)
    #expect(backoff.delayMilliseconds(forAttempt: 8, random: { 0.0 }) == 12_000)
    #expect(backoff.delayMilliseconds(forAttempt: 8, random: { 1.0 }) == 15_000)
}

@Test func reconnectErrorClassificationSeparatesAuthClientAndTransientErrors() {
    #expect(classifyReconnectError(ClientError.http(401)) == .authRevoked)
    #expect(classifyReconnectError(ClientError.http(403)) == .authForbidden)
    #expect(classifyReconnectError(ClientError.http(400)) == .nonRetryable)
    #expect(classifyReconnectError(ClientError.http(404)) == .nonRetryable)
    #expect(classifyReconnectError(ClientError.http(408)) == .nonRetryable)
    #expect(classifyReconnectError(ClientError.http(429)) == .nonRetryable)
    #expect(classifyReconnectError(ClientError.http(500)) == .retryable)
    #expect(classifyReconnectError(ClientError.http(503)) == .retryable)
    #expect(classifyReconnectError(URLError(.timedOut)) == .retryable)
    #expect(classifyReconnectError(URLError(.notConnectedToInternet)) == .retryable)
    #expect(classifyReconnectError(URLError(.networkConnectionLost)) == .retryable)
    #expect(classifyReconnectError(URLError(.serverCertificateUntrusted)) == .nonRetryable)
    #expect(classifyReconnectError(URLError(.cancelled)) == .cancelled)
    #expect(classifyReconnectError(CancellationError()) == .cancelled)
    #expect(classifyReconnectError(PairingError.unreachable) == .retryable)
    #expect(classifyReconnectError(PairingError.incompatible) == .nonRetryable)
    #expect(classifyReconnectError(RelayCryptoError.malformed) == .nonRetryable)
}

@Test func networkPathTrackerTriggersOnRecoveryAndPathSwitchOnly() {
    var tracker = NetworkPathTracker()
    let wifi = NetworkPathSnapshot(satisfied: true, fingerprint: "wifi:en0|exp=false|con=false")
    let offline = NetworkPathSnapshot(satisfied: false, fingerprint: "offline")
    let cellular = NetworkPathSnapshot(satisfied: true, fingerprint: "cellular:pdp_ip0|exp=true|con=false")
    let wifiVpn = NetworkPathSnapshot(satisfied: true, fingerprint: "other:utun3,wifi:en0|exp=false|con=false")

    // Swift Testing's #expect captures operands as immutable values, so a
    // mutating call has to happen before the macro sees it.
    let firstSnapshot = tracker.update(wifi)
    #expect(!firstSnapshot)
    let repeatedSnapshot = tracker.update(wifi)
    #expect(!repeatedSnapshot)
    let toOffline = tracker.update(offline)
    #expect(!toOffline)
    let recoveredWifi = tracker.update(wifi)
    #expect(recoveredWifi)
    let toCellular = tracker.update(cellular)
    #expect(toCellular)
    let repeatedCellular = tracker.update(cellular)
    #expect(!repeatedCellular)
    let toWifiVpn = tracker.update(wifiVpn)
    #expect(toWifiVpn)
}

private actor ProbeRecorder {
    var routes: [ConnectionRoute] = []
    func record(_ route: ConnectionRoute) { routes.append(route) }
}

@Test func preferredRelayProbesRelayFirstAndFallsBackToDirectOnFailure() async throws {
    let recorder = ProbeRecorder()
    let wonRelay = try await resolveConnectionRoute(origins: ["https://lan.example"], hasRelay: true, preferred: .relay) { route in
        await recorder.record(route)
    }
    #expect(wonRelay == .relay)
    #expect(await recorder.routes == [.relay])

    let fallbackRecorder = ProbeRecorder()
    let fellBack = try await resolveConnectionRoute(
        origins: ["https://lan.example"],
        hasRelay: true,
        preferred: .relay,
        probeTimeout: .milliseconds(80)
    ) { route in
        await fallbackRecorder.record(route)
        if route == .relay { try await Task.sleep(for: .seconds(5)) }
    }
    #expect(fellBack == .direct("https://lan.example"))
    #expect(await fallbackRecorder.routes == [.relay, .direct("https://lan.example")])
}

@Test func preferredDirectProbesDirectFirstAndFallsBackToRelayOnTimeout() async throws {
    let recorder = ProbeRecorder()
    let wonDirect = try await resolveConnectionRoute(origins: ["https://lan.example"], hasRelay: true, preferred: .direct) { route in
        await recorder.record(route)
    }
    #expect(wonDirect == .direct("https://lan.example"))
    #expect(await recorder.routes == [.direct("https://lan.example")])

    let fallbackRecorder = ProbeRecorder()
    let fellBack = try await resolveConnectionRoute(
        origins: ["https://lan.example"],
        hasRelay: true,
        preferred: .direct,
        probeTimeout: .milliseconds(80)
    ) { route in
        await fallbackRecorder.record(route)
        if route != .relay { try await Task.sleep(for: .seconds(5)) }
    }
    #expect(fellBack == .relay)
    #expect(await fallbackRecorder.routes == [.direct("https://lan.example"), .relay])
}
