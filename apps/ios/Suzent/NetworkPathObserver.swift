import Foundation
import Network
import SuzentCore

/// Monitors system network path availability and interface switches via `NWPathMonitor`.
final class NetworkPathObserver: @unchecked Sendable {
    private let lock = NSLock()
    private let queue = DispatchQueue(label: "com.suzent.mobile.network", qos: .utility)
    private var monitor: NWPathMonitor?
    private var tracker = NetworkPathTracker()

    func start(onReconnectTrigger: @escaping @Sendable () -> Void) {
        stop()
        let nextMonitor = NWPathMonitor()
        lock.withLock {
            tracker = NetworkPathTracker()
            monitor = nextMonitor
        }
        nextMonitor.pathUpdateHandler = { [weak self] path in
            guard let self else { return }
            let snapshot = Self.snapshot(of: path)
            let shouldReconnect = self.lock.withLock { self.tracker.update(snapshot) }
            if shouldReconnect { onReconnectTrigger() }
        }
        nextMonitor.start(queue: queue)
    }

    func stop() {
        let active: NWPathMonitor? = lock.withLock {
            defer { monitor = nil }
            return monitor
        }
        active?.pathUpdateHandler = nil
        active?.cancel()
    }

    deinit {
        stop()
    }

    private static func snapshot(of path: NWPath) -> NetworkPathSnapshot {
        let satisfied = path.status == .satisfied
        guard satisfied else {
            return NetworkPathSnapshot(satisfied: false, fingerprint: "offline")
        }
        let interfaces = path.availableInterfaces
            .map { "\($0.type.suzentLabel):\($0.name)" }
            .sorted()
            .joined(separator: ",")
        let fingerprint = "\(interfaces)|exp=\(path.isExpensive)|con=\(path.isConstrained)"
        return NetworkPathSnapshot(satisfied: true, fingerprint: fingerprint)
    }
}

private extension NWInterface.InterfaceType {
    var suzentLabel: String {
        switch self {
        case .wifi: return "wifi"
        case .cellular: return "cellular"
        case .wiredEthernet: return "ethernet"
        case .loopback: return "loopback"
        case .other: return "other"
        @unknown default: return "unknown"
        }
    }
}
