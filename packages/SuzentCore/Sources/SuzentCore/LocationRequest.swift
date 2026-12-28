import Foundation

/// The agent asks where the phone is. The user answers every request on the phone.
public struct LocationRequest: Sendable, Equatable {
    /// Matches the timeout the capability declares, after which nobody waits for the answer.
    public static let timeout = 90.0

    public let id: String
    public let reason: String
    public let precise: Bool

    /// Nil when the message is not a `location.get` invocation.
    public init?(_ message: [String: Any]) {
        guard message["type"] as? String == "invoke", message["command"] as? String == "location.get",
              let id = message["request_id"] as? String else { return nil }
        let params = message["params"] as? [String: Any] ?? [:]
        self.id = id
        reason = String((params["reason"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines).prefix(200))
        precise = params["precise"] as? Bool ?? false
    }

    /// An approximate position is rounded here, so the exact one never leaves the phone.
    public func shared(latitude: Double, longitude: Double, accuracy: Double) -> [String: Any] {
        let scale = precise ? 1_000_000.0 : 100.0
        func round(_ value: Double) -> Double { (value * scale).rounded() / scale }
        let meters = precise ? accuracy : max(accuracy, 1000)
        return ["type": "result", "request_id": id, "success": true, "result": [
            "latitude": round(latitude), "longitude": round(longitude), "accuracy_m": Int(meters.rounded(.down)),
        ]]
    }

    public func refused(_ refusal: LocationRefusal) -> [String: Any] {
        ["type": "result", "request_id": id, "success": false, "error": refusal.rawValue]
    }
}

/// Why no location was shared, worded for the agent.
public enum LocationRefusal: String, Sendable {
    case noReason = "Say why the location is needed in reason; the user sees it."
    case busy = "The phone is already asking the user for a location."
    case declined = "The user chose not to share their location. Do not ask again; ask which place they mean if you need one."
    case denied = "Suzent may not use the location on this phone. Ask the user which place they mean."
    case unavailable = "The phone could not get a location. Ask the user which place they mean."
}
