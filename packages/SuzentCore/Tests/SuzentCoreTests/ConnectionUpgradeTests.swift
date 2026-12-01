import Foundation
import Testing
@testable import SuzentCore

@MainActor private final class UpgradeState {
    var current = true
    var idle = false
    var installed: [Int] = []
    var discarded: [Int] = []
}

/// Polls instead of sleeping a fixed time: the upgrade loop's timing varies widely on CI runners.
@MainActor private func waitUntil(
    timeout: Duration = .seconds(5),
    sourceLocation: SourceLocation = #_sourceLocation,
    _ condition: @MainActor () -> Bool
) async throws {
    let deadline = ContinuousClock.now + timeout
    while !condition() {
        guard ContinuousClock.now < deadline else {
            Issue.record("Condition not met within \(timeout)", sourceLocation: sourceLocation)
            return
        }
        try await Task.sleep(for: .milliseconds(10))
    }
}

@MainActor @Test func upgradeWaitsForIdleWithoutResettingSession() async throws {
    let state = UpgradeState()
    let upgrade = ConnectionUpgrade<Int>()
    upgrade.start(prepare: { 1 }, isCurrent: { state.current }, isIdle: { state.idle },
                  validate: { _ in }, install: { state.installed.append($0) }, discard: { candidate in
        state.discarded.append(candidate)
    })
    try await Task.sleep(for: .milliseconds(50))
    #expect(state.installed.isEmpty)
    state.idle = true
    try await waitUntil { !state.installed.isEmpty || !state.discarded.isEmpty }
    #expect(state.installed == [1])
    #expect(state.discarded.isEmpty)
    upgrade.cancel()
}

@MainActor @Test func staleUpgradeDiscardsCandidate() async throws {
    let state = UpgradeState()
    let upgrade = ConnectionUpgrade<Int>()
    upgrade.start(prepare: { 1 }, isCurrent: { state.current }, isIdle: { state.idle },
                  validate: { _ in }, install: { state.installed.append($0) }, discard: { candidate in
        state.discarded.append(candidate)
    })
    try await Task.sleep(for: .milliseconds(50))
    state.current = false
    state.idle = true
    try await waitUntil { !state.discarded.isEmpty || !state.installed.isEmpty }
    #expect(state.installed.isEmpty)
    #expect(state.discarded == [1])
    upgrade.cancel()
}

@MainActor @Test func cancelledUpgradeClosesPreparedClient() async throws {
    let state = UpgradeState()
    let upgrade = ConnectionUpgrade<Int>()
    upgrade.start(prepare: { 1 }, isCurrent: { true }, isIdle: { false },
                  validate: { _ in }, install: { state.installed.append($0) }, discard: { candidate in
        state.discarded.append(candidate)
    })
    try await Task.sleep(for: .milliseconds(50))
    upgrade.cancel()
    try await waitUntil { !state.discarded.isEmpty || !state.installed.isEmpty }
    #expect(state.installed.isEmpty)
    #expect(state.discarded == [1])
}

@MainActor @Test func failedUpgradeDoesNotInstall() async throws {
    let state = UpgradeState()
    let upgrade = ConnectionUpgrade<Int>()
    upgrade.start(prepare: { throw URLError(.cannotConnectToHost) }, isCurrent: { true }, isIdle: { true },
                  validate: { _ in }, install: { state.installed.append($0) }, discard: { candidate in
        state.discarded.append(candidate)
    })
    try await Task.sleep(for: .milliseconds(50))
    #expect(state.installed.isEmpty)
    #expect(state.discarded.isEmpty)
}

@MainActor @Test func lostDirectRouteAfterIdleWaitKeepsRelay() async throws {
    let state = UpgradeState()
    let upgrade = ConnectionUpgrade<Int>()
    var validated = false
    upgrade.start(prepare: { 1 }, isCurrent: { true }, isIdle: { state.idle },
                  validate: { _ in validated = true; throw URLError(.cannotConnectToHost) },
                  install: { state.installed.append($0) }, discard: { state.discarded.append($0) })
    try await Task.sleep(for: .milliseconds(50))
    #expect(!validated)
    state.idle = true
    try await waitUntil { !state.discarded.isEmpty || !state.installed.isEmpty }
    #expect(validated)
    #expect(state.installed.isEmpty)
    #expect(state.discarded == [1])
    upgrade.cancel()
}

@MainActor @Test func sessionChangeDuringValidationDiscardsDirectRoute() async throws {
    let state = UpgradeState()
    let upgrade = ConnectionUpgrade<Int>()
    upgrade.start(prepare: { 1 }, isCurrent: { state.current }, isIdle: { true },
                  validate: { _ in
        await Task.yield()
        state.current = false
    }, install: { state.installed.append($0) }, discard: { state.discarded.append($0) })
    try await waitUntil { !state.discarded.isEmpty || !state.installed.isEmpty }
    #expect(state.installed.isEmpty)
    #expect(state.discarded == [1])
    upgrade.cancel()
}

@MainActor @Test func workStartingDuringValidationDefersInstallation() async throws {
    let state = UpgradeState()
    state.idle = true
    var validations = 0
    let upgrade = ConnectionUpgrade<Int>()
    upgrade.start(prepare: { 1 }, isCurrent: { true }, isIdle: { state.idle },
                  validate: { _ in
        validations += 1
        if validations == 1 { state.idle = false }
    }, install: { state.installed.append($0) }, discard: { state.discarded.append($0) })
    try await waitUntil { validations == 1 }
    #expect(state.installed.isEmpty)
    state.idle = true
    try await waitUntil { !state.installed.isEmpty || !state.discarded.isEmpty }
    #expect(validations == 2)
    #expect(state.installed == [1])
    #expect(state.discarded.isEmpty)
    upgrade.cancel()
}
