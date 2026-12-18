import Foundation
import Security
import SuzentCore

enum CredentialStore {
    private static let desktopsAccount = "desktops"
    /// Written by single-desktop versions; migrated into the list on first load.
    private static let legacyAccount = "primary"

    private static func query(_ account: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "com.suzent.mobile.connection",
         kSecAttrAccount as String: account]
    }

    private static func read(_ account: String) throws -> Data? {
        var request = query(account)
        request[kSecReturnData as String] = true
        request[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        let status = SecItemCopyMatching(request as CFDictionary, &result)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = result as? Data else { throw StoreError.failed(status) }
        return data
    }

    static func load() throws -> SavedDesktops {
        if let data = try read(desktopsAccount) { return try SavedDesktops.decode(data) }
        guard let legacy = try read(legacyAccount) else { return SavedDesktops() }
        let migrated = try SavedDesktops.decode(legacy)
        try save(migrated)
        try delete(legacyAccount)
        return migrated
    }

    static func save(_ desktops: SavedDesktops) throws {
        guard !desktops.desktops.isEmpty else { try clear(); return }
        let data = try JSONEncoder().encode(desktops)
        let update = [kSecValueData as String: data]
        let status = SecItemUpdate(query(desktopsAccount) as CFDictionary, update as CFDictionary)
        if status == errSecItemNotFound {
            var item = query(desktopsAccount)
            item[kSecValueData as String] = data
            item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
            let added = SecItemAdd(item as CFDictionary, nil)
            guard added == errSecSuccess else { throw StoreError.failed(added) }
        } else if status != errSecSuccess { throw StoreError.failed(status) }
    }

    /// Keychain items outlive app deletion. A reinstall gets a new container, so a credential older
    /// than the container was left by a previous installation; updates keep the container.
    static func clearIfFromPreviousInstall() throws {
        let container = URL(fileURLWithPath: NSHomeDirectory(), isDirectory: true)
        guard let installed = try container.resourceValues(forKeys: [.creationDateKey]).creationDate else { return }
        for account in [desktopsAccount, legacyAccount, PushStore.account] {
            var request = query(account)
            request[kSecReturnAttributes as String] = true
            request[kSecMatchLimit as String] = kSecMatchLimitOne
            var result: CFTypeRef?
            let status = SecItemCopyMatching(request as CFDictionary, &result)
            if status == errSecItemNotFound { continue }
            guard status == errSecSuccess, let attributes = result as? [String: Any],
                  let saved = attributes[kSecAttrCreationDate as String] as? Date else {
                throw StoreError.failed(status)
            }
            if saved < installed { try delete(account) }
        }
    }

    /// Survives forgetting the connection, and stays on this device, so the desktop can retire
    /// this phone's stale grant when it pairs again.
    static func installationID() throws -> String {
        let installation: [String: Any] = [kSecClass as String: kSecClassGenericPassword,
                                           kSecAttrService as String: "com.suzent.mobile.connection",
                                           kSecAttrAccount as String: "installation"]
        var request = installation
        request[kSecReturnData as String] = true
        request[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        let status = SecItemCopyMatching(request as CFDictionary, &result)
        if status == errSecSuccess, let data = result as? Data { return String(decoding: data, as: UTF8.self) }
        guard status == errSecItemNotFound else { throw StoreError.failed(status) }
        var bytes = [UInt8](repeating: 0, count: 16)
        guard SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes) == errSecSuccess else { throw StoreError.failed(errSecParam) }
        let id = bytes.map { String(format: "%02x", $0) }.joined()
        var item = installation
        item[kSecValueData as String] = Data(id.utf8)
        item[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        let added = SecItemAdd(item as CFDictionary, nil)
        guard added == errSecSuccess else { throw StoreError.failed(added) }
        return id
    }

    static func clear() throws {
        try delete(desktopsAccount)
        try delete(legacyAccount)
    }

    private static func delete(_ account: String) throws {
        let status = SecItemDelete(query(account) as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw StoreError.failed(status) }
    }

    enum StoreError: Error, LocalizedError {
        case failed(OSStatus)
        var errorDescription: String? { String(localized: "Could not access secure credentials.") }
    }
}

/// Each desktop's alert subscription at the forwarder, by desktop id.
enum PushStore {
    static let account = "push"

    private static var query: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "com.suzent.mobile.connection",
         kSecAttrAccount as String: account]
    }

    static func load() -> [String: PushSubscriptionRecord] {
        var request = query
        request[kSecReturnData as String] = true
        request[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        guard SecItemCopyMatching(request as CFDictionary, &result) == errSecSuccess, let data = result as? Data else { return [:] }
        return (try? PushSubscriptionRecord.decodeMap(data)) ?? [:]
    }

    static func save(_ records: [String: PushSubscriptionRecord]) throws {
        guard !records.isEmpty else {
            let status = SecItemDelete(query as CFDictionary)
            guard status == errSecSuccess || status == errSecItemNotFound else { throw CredentialStore.StoreError.failed(status) }
            return
        }
        let data = try PushSubscriptionRecord.encodeMap(records)
        let status = SecItemUpdate(query as CFDictionary, [kSecValueData as String: data] as CFDictionary)
        if status == errSecItemNotFound {
            var item = query
            item[kSecValueData as String] = data
            item[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
            let added = SecItemAdd(item as CFDictionary, nil)
            guard added == errSecSuccess else { throw CredentialStore.StoreError.failed(added) }
        } else if status != errSecSuccess { throw CredentialStore.StoreError.failed(status) }
    }

    static func set(_ desktopID: String, _ record: PushSubscriptionRecord?) throws {
        var records = load()
        records[desktopID] = record
        try save(records)
    }
}

/// This phone's identity key and the newest roster it has seen, kept in the Keychain on this device.
enum PhoneIdentityStore {
    private static let service = "com.suzent.mobile.identity"

    private static func query(_ account: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: service,
         kSecAttrAccount as String: account]
    }

    private static func read(_ account: String) throws -> Data? {
        var request = query(account)
        request[kSecReturnData as String] = true
        request[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        let status = SecItemCopyMatching(request as CFDictionary, &result)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = result as? Data else { throw CredentialStore.StoreError.failed(status) }
        return data
    }

    private static func write(_ account: String, _ data: Data) throws {
        let status = SecItemUpdate(query(account) as CFDictionary, [kSecValueData as String: data] as CFDictionary)
        if status == errSecItemNotFound {
            var item = query(account)
            item[kSecValueData as String] = data
            item[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
            let added = SecItemAdd(item as CFDictionary, nil)
            guard added == errSecSuccess else { throw CredentialStore.StoreError.failed(added) }
        } else if status != errSecSuccess { throw CredentialStore.StoreError.failed(status) }
    }

    /// The phone's device key, made the first time it is needed and kept from then on.
    static func key() throws -> PhoneKey {
        if let seed = try read("key") { return try PhoneKey(seed: seed) }
        let key = PhoneKey.generate()
        try write("key", key.seed)
        return key
    }

    /// A fresh device key, for a phone whose old one the identity removed: a removed key can never be
    /// listed again. What the old key was told or announced goes with it.
    static func renewKey() throws -> PhoneKey {
        let key = PhoneKey.generate()
        try write("key", key.seed)
        let status = SecItemDelete(query("roster") as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw CredentialStore.StoreError.failed(status) }
        let defaults = UserDefaults.standard
        defaults.dictionaryRepresentation().keys.filter { $0.hasPrefix("identity.pqAnnounced.") }.forEach(defaults.removeObject)
        return key
    }

    /// Whether a computer other than `desktopID` last said this phone is in its identity.
    static func memberElsewhere(_ desktopID: String) -> Bool {
        UserDefaults.standard.dictionaryRepresentation().keys.contains {
            $0.hasPrefix("identity.member.") && $0 != "identity.member.\(desktopID)"
        }
    }

    /// Keeps a roster only when it is newer than the one already saved.
    static func saveRoster(_ roster: Data) throws {
        guard let version = IdentityStatus.version(of: roster) else { return }
        if let saved = try read("roster"), let current = IdentityStatus.version(of: saved), current >= version { return }
        try write("roster", roster)
    }

    static func roster() -> Data? { try? read("roster") }

    /// The identity a computer belongs to, as its last answer showed: the user key of the roster it
    /// sent, so the desktop list can tell the user's own computers from ones that only share chats.
    static func memberIdentity(_ desktopID: String) -> String? {
        UserDefaults.standard.string(forKey: "identity.member.\(desktopID)")
    }

    static func setMemberIdentity(_ desktopID: String, userKey: String?) {
        UserDefaults.standard.set(userKey, forKey: "identity.member.\(desktopID)")
    }

    static func desktopKey(_ desktopID: String) -> String? {
        UserDefaults.standard.string(forKey: "identity.desktopKey.\(desktopID)")
    }

    static func setDesktopKey(_ desktopID: String, key: String?) {
        UserDefaults.standard.set(key, forKey: "identity.desktopKey.\(desktopID)")
    }

    /// Whether this computer has this phone's ML-DSA key; each computer is told once.
    static func pqKeyAnnounced(_ desktopID: String) -> Bool {
        UserDefaults.standard.bool(forKey: "identity.pqAnnounced.\(desktopID)")
    }

    static func markPqKeyAnnounced(_ desktopID: String) {
        UserDefaults.standard.set(true, forKey: "identity.pqAnnounced.\(desktopID)")
    }

    /// A computer forgets an unanswered request after a while, so the phone asks again a day later;
    /// a computer where the user said no answers "declined" and is not asked again.
    static func shouldAskToJoin(_ desktopID: String, now: Date = Date()) -> Bool {
        now.timeIntervalSince1970 - UserDefaults.standard.double(forKey: "identity.askedAt.\(desktopID)") > 24 * 60 * 60
    }

    static func markAskedToJoin(_ desktopID: String, now: Date = Date()) {
        UserDefaults.standard.set(now.timeIntervalSince1970, forKey: "identity.askedAt.\(desktopID)")
    }
}
