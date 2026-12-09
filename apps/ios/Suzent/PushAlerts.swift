import Foundation
import UIKit
import UserNotifications

/// Hands the APNs device token and alert taps from the app delegate to the model.
@MainActor final class RemoteNotifications {
    static let shared = RemoteNotifications()

    private(set) var token: Data?
    private var delivered: Data?
    private var waiting: [CheckedContinuation<Data, Error>] = []
    private var attempt = UUID()
    private var pendingOpen: String?

    /// Called once per launch with the first token, and again whenever it changes.
    var onToken: ((Data) -> Void)? {
        didSet { if let token { deliver(token) } }
    }

    /// Called with the `subscription_id` of a tapped alert.
    var onOpen: ((String) -> Void)? {
        didSet {
            guard let onOpen, let pending = pendingOpen else { return }
            pendingOpen = nil
            onOpen(pending)
        }
    }

    func register() {
        UIApplication.shared.registerForRemoteNotifications()
    }

    func requestToken() async throws -> Data {
        try await withCheckedThrowingContinuation { continuation in
            waiting.append(continuation)
            guard waiting.count == 1 else { return }
            let current = UUID()
            attempt = current
            register()
            Task {
                try? await Task.sleep(for: .seconds(30))
                if attempt == current { failed(URLError(.timedOut)) }
            }
        }
    }

    func received(_ token: Data) {
        self.token = token
        attempt = UUID()
        let resumed = waiting
        waiting = []
        resumed.forEach { $0.resume(returning: token) }
        deliver(token)
    }

    func failed(_ error: Error) {
        attempt = UUID()
        let resumed = waiting
        waiting = []
        resumed.forEach { $0.resume(throwing: error) }
    }

    func open(_ subscriptionID: String) {
        if let onOpen { onOpen(subscriptionID) } else { pendingOpen = subscriptionID }
    }

    private func deliver(_ token: Data) {
        guard let onToken, delivered != token else { return }
        delivered = token
        onToken(token)
    }
}

final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        if !PushStore.load().isEmpty { application.registerForRemoteNotifications() }
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        RemoteNotifications.shared.received(deviceToken)
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        RemoteNotifications.shared.failed(error)
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
                                            willPresent notification: UNNotification) async -> UNNotificationPresentationOptions {
        // A reply alert is about what the user is already looking at in the app.
        let payload = notification.request.content.userInfo["suzent"] as? [String: Any]
        return payload?["type"] as? String == "reply" ? [] : [.banner, .sound]
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse) async {
        let payload = response.notification.request.content.userInfo["suzent"] as? [String: Any]
        guard let subscriptionID = payload?["subscription_id"] as? String else { return }
        await MainActor.run { RemoteNotifications.shared.open(subscriptionID) }
    }
}
