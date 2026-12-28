import CoreLocation
import SuzentCore
import UIKit

/// Asks the user before each `location.get` request; nothing is read until they tap Share.
@MainActor
final class LocationPrompt {
    private let finder = LocationFinder()
    /// Its own window, so the question also shows above an open sheet.
    private var window: UIWindow?
    private var expired = false
    private var choice: CheckedContinuation<Bool, Never>?

    /// True until the answer is ready, including while iOS asks for its own permission.
    private(set) var active = false

    /// The Node reply to send back, or nil when the request expired unanswered.
    func answer(_ request: LocationRequest) async -> [String: Any]? {
        guard !request.reason.isEmpty else { return request.refused(.noReason) }
        guard !active else { return request.refused(.busy) }
        active = true
        defer { active = false }
        let expiry = Task { [weak self] in
            try await Task.sleep(for: .seconds(LocationRequest.timeout))
            self?.dismiss()
        }
        defer { expiry.cancel() }
        guard await ask(request) else { return expired ? nil : request.refused(.declined) }
        let outcome = await finder.find(precise: request.precise)
        guard !expired else { return nil }
        switch outcome {
        case .found(let location):
            return request.shared(latitude: location.coordinate.latitude, longitude: location.coordinate.longitude,
                                  accuracy: max(location.horizontalAccuracy, 0))
        case .denied:
            offerSettings()
            return request.refused(.denied)
        case .unavailable:
            return request.refused(.unavailable)
        }
    }

    /// Takes the question away when nobody waits for the answer any more.
    func dismiss() {
        expired = true
        choose(false)
    }

    private func ask(_ request: LocationRequest) async -> Bool {
        expired = false
        let accuracy = request.precise ? String(localized: "Exact position") : String(localized: "Approximate, within about 1 km")
        let privacy = String(localized: "Shared once. It is added to the conversation and sent to your AI model.")
        let alert = UIAlertController(title: String(localized: "Share your location?"),
                                      message: "\(request.reason)\n\n\(accuracy)\n\(privacy)", preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: String(localized: "Not now"), style: .cancel) { [weak self] _ in self?.choose(false) })
        let share = UIAlertAction(title: String(localized: "Share once"), style: .default) { [weak self] _ in self?.choose(true) }
        alert.addAction(share)
        alert.preferredAction = share
        return await withCheckedContinuation { continuation in
            choice = continuation
            if !show(alert) { dismiss() }
        }
    }

    private func choose(_ share: Bool) {
        guard let waiting = choice else { return }
        choice = nil
        window?.isHidden = true
        window = nil
        waiting.resume(returning: share)
    }

    private func offerSettings() {
        let alert = UIAlertController(title: String(localized: "Share your location?"),
                                      message: String(localized: "Allow location access in Settings to share it."), preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: String(localized: "Not now"), style: .cancel) { [weak self] _ in self?.window = nil })
        alert.addAction(UIAlertAction(title: String(localized: "Open Settings"), style: .default) { [weak self] _ in
            self?.window = nil
            if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
        })
        _ = show(alert)
    }

    private func show(_ alert: UIAlertController) -> Bool {
        let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
        guard let scene = scenes.first(where: { $0.activationState == .foregroundActive }) ?? scenes.first else { return false }
        let window = UIWindow(windowScene: scene)
        window.rootViewController = UIViewController()
        window.overrideUserInterfaceStyle = scene.windows.first?.overrideUserInterfaceStyle ?? .unspecified
        window.windowLevel = .alert
        window.isHidden = false
        self.window = window
        window.rootViewController?.present(alert, animated: true)
        return true
    }
}

/// One fix while the app is in use: asks for permission the first time, then reads the position once.
@MainActor
private final class LocationFinder: NSObject, @preconcurrency CLLocationManagerDelegate {
    enum Outcome { case found(CLLocation), denied, unavailable }

    private let manager = CLLocationManager()
    private var waiting: CheckedContinuation<Outcome, Never>?

    override init() {
        super.init()
        manager.delegate = self
    }

    func find(precise: Bool) async -> Outcome {
        guard waiting == nil else { return .unavailable }
        manager.desiredAccuracy = precise ? kCLLocationAccuracyBest : kCLLocationAccuracyKilometer
        return await withCheckedContinuation { continuation in
            waiting = continuation
            if manager.authorizationStatus == .notDetermined { manager.requestWhenInUseAuthorization() } else { proceed() }
        }
    }

    private func proceed() {
        guard waiting != nil else { return }
        switch manager.authorizationStatus {
        case .authorizedWhenInUse, .authorizedAlways: manager.requestLocation()
        case .notDetermined: break
        default: finish(.denied)
        }
    }

    private func finish(_ outcome: Outcome) {
        waiting?.resume(returning: outcome)
        waiting = nil
    }

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) { proceed() }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        finish(locations.last.map(Outcome.found) ?? .unavailable)
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        finish((error as? CLError)?.code == .denied ? .denied : .unavailable)
    }
}
