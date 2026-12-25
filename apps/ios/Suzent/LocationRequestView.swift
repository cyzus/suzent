import CoreLocation
import SuzentCore
import SwiftUI

/// get_location's card: nothing is read until the user taps Share, and each request asks again.
struct LocationRequestView: View {
    let reason: String
    let precise: Bool
    let interactive: Bool
    let act: (String, [String: JSONValue]) async -> Bool

    private enum Step { case asking, finding, denied, unavailable, answered }
    @State private var step = Step.asking
    @State private var finder = LocationFinder()
    @Environment(\.openURL) private var openURL

    private var busy: Bool { step == .finding || step == .answered }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Share your location?").suzentFont(PresentationTokens.typeControl, weight: .semibold)
            if !reason.isEmpty { Text(reason).suzentFont(PresentationTokens.typeChat) }
            VStack(alignment: .leading, spacing: 2) {
                if precise { Text("Exact position") } else { Text("Approximate, within about 1 km") }
                Text("Shared once. It is added to this conversation and sent to your AI model.")
            }
            .font(.caption).foregroundStyle(Color.suzentMuted)
            if step == .denied {
                Text("Allow location access in Settings to share it.").font(.caption).foregroundStyle(Color.suzentDanger)
            } else if step == .unavailable {
                Text("Your location isn’t available. Check that location is turned on, then try again.")
                    .font(.caption).foregroundStyle(Color.suzentDanger)
            }
            HStack(spacing: 8) {
                Button("Not now") { Task { await answer(declinedLocation) } }.buttonStyle(SurfaceButtonStyle())
                Button { Task { await share() } } label: {
                    if step == .finding { Text("Finding your location…") } else { Text("Share once") }
                }
                .buttonStyle(SurfaceButtonStyle(prominent: true))
            }
            .disabled(!interactive || busy)
            if step == .denied {
                Button("Open Settings") {
                    if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                }
                .buttonStyle(SurfaceButtonStyle(quiet: true))
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func share() async {
        step = .finding
        switch await finder.find(precise: precise) {
        case .found(let location):
            await answer(locationAnswer(latitude: location.coordinate.latitude, longitude: location.coordinate.longitude,
                                        accuracy: max(location.horizontalAccuracy, 0), precise: precise))
        case .denied: step = .denied
        case .unavailable: step = .unavailable
        }
    }

    private func answer(_ value: [String: JSONValue]) async {
        step = .answered
        if !(await act("location", value)) { step = .asking }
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
