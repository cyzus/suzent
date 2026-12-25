import Foundation

public let declinedLocation: [String: JSONValue] = ["status": .string("declined")]

/// What the waiting get_location tool receives. An approximate position is rounded here, so the exact one never leaves the phone.
public func locationAnswer(latitude: Double, longitude: Double, accuracy: Double, precise: Bool) -> [String: JSONValue] {
    let scale = precise ? 1_000_000.0 : 100.0
    func round(_ value: Double) -> JSONValue { .number((value * scale).rounded() / scale) }
    return [
        "status": .string("shared"),
        "latitude": round(latitude),
        "longitude": round(longitude),
        "accuracy_m": .number((precise ? accuracy : max(accuracy, 1000)).rounded(.down)),
    ]
}
