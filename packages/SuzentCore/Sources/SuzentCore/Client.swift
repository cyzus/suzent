import Foundation
import Security

private final class RedirectBlocker: NSObject, URLSessionTaskDelegate, Sendable {
    let deviceTrust: DeviceTrust?
    init(deviceTrust: DeviceTrust?) { self.deviceTrust = deviceTrust }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping @Sendable (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard let deviceTrust,
              challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        guard let trust = challenge.protectionSpace.serverTrust else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        guard deviceTrust.evaluate(trust, host: challenge.protectionSpace.host) else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        completionHandler(.useCredential, URLCredential(trust: trust))
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

private actor NavigationCapability {
    var enabled = false
    var messagePagination = false
    func update(_ value: Bool, messagePagination: Bool = false) {
        enabled = value
        self.messagePagination = messagePagination
    }
}

private final class ResourceRouting: @unchecked Sendable {
    private let lock = NSLock()
    private var shared = false
    private var zone = false
    var enabled: Bool { lock.withLock { shared } }
    /// Sends may name the phone's time zone; an older desktop rejects the field.
    var timeZone: Bool { lock.withLock { zone } }
    func update(_ enabled: Bool, timeZone: Bool = false) {
        lock.withLock { shared = enabled; zone = timeZone }
    }
}

/// A desktop WebSocket: a URLSessionWebSocketTask, or one carried through a relay tunnel.
public protocol MobileSocket: AnyObject, Sendable {
    func resume()
    func send(_ message: URLSessionWebSocketTask.Message) async throws
    func receive() async throws -> URLSessionWebSocketTask.Message
    func cancel(with closeCode: URLSessionWebSocketTask.CloseCode, reason: Data?)
}

extension URLSessionWebSocketTask: MobileSocket {}

/// URLSessionWebSocketTask rejects messages over 1 MiB by default with "Message too long";
/// a long chat or an image easily exceeds that.
let maxWebSocketMessageSize = 64 * 1024 * 1024

public final class SuzentClient: Sendable {
    private let navigationCapability = NavigationCapability()
    private let resourceRouting = ResourceRouting()
    private var timeZone: String? { resourceRouting.timeZone ? String(TimeZone.current.identifier.prefix(64)) : nil }
    public let backend: Backend
    private let token: String
    private let session: URLSession
    private let tunnel: RelayTunnel?

    /// The relay this client reaches the desktop through, if it isn't a direct connection.
    public var relay: RelayRoute? { tunnel?.route }

    public convenience init(backend: Backend, token: String, probeOnly: Bool = false, deviceTrust: DeviceTrust? = nil) throws {
        try self.init(backend: backend, token: token, probeOnly: probeOnly, deviceTrust: deviceTrust, tunnel: nil)
    }

    /// Reaches the desktop through its owner's relay. The relay's TLS ends at the relay, so the
    /// desktop is authenticated by the end-to-end handshake against the key from pairing instead.
    public convenience init(relay: RelayRoute, token: String, probeOnly: Bool = false) throws {
        let tunnel = try RelayTunnel(route: relay, handshakeTimeout: probeOnly ? ReconnectTimeouts.probe : .seconds(15))
        try self.init(backend: tunnel.backend, token: token, probeOnly: probeOnly, deviceTrust: nil, tunnel: tunnel)
    }

    private init(backend: Backend, token: String, probeOnly: Bool, deviceTrust: DeviceTrust?, tunnel: RelayTunnel?) throws {
        guard deviceTrust == nil || backend.url.scheme == "https" else { throw ClientError.invalidAddress }
        if let deviceTrust { _ = try deviceTrust.certificate() }
        self.backend = backend
        self.token = token
        self.tunnel = tunnel
        let config = URLSessionConfiguration.ephemeral
        let probe: TimeInterval = 4.5
        config.timeoutIntervalForRequest = probeOnly ? probe : 90
        config.timeoutIntervalForResource = probeOnly ? probe : 3600
        config.urlCache = nil
        if tunnel != nil { config.protocolClasses = [RelayURLProtocol.self] }
        session = URLSession(configuration: config, delegate: RedirectBlocker(deviceTrust: deviceTrust), delegateQueue: nil)
    }

    public func close() {
        session.invalidateAndCancel()
        tunnel?.close()
    }

    public func dropIdleConnections() {
        session.flush {}
        tunnel?.dropIdleLink()
    }

    public var resourceAPI: ResourceClient {
        ResourceClient { call in try await self.data(call) }
    }

    public func approvals(_ id: String) async throws -> ApprovalState {
        guard !id.contains("/"), id != ".", id != ".." else { throw ClientError.invalidResponse }
        return try mobileDecode(ApprovalState.self, await data(ResourceRequests.approvals(chatId: id)))
    }
    public func decideApprovals(_ id: String, pending: [ApprovalRequest], choices: [String: String]) async throws {
        let decisions = try pending.map { item -> WireApprovalChoice in
            guard let action = choices[item.id] else { throw ClientError.invalidResponse }
            return .init(chatId: id, requestId: item.id, actionId: action, kind: item.kind)
        }
        _ = try await data(ResourceRequests.decideApprovals(body: .init(chatId: id, decisions: decisions)))
    }

    /// An empty `chatID` lets the desktop create the call's chat (in `projectID`) and name it in `ready`.
    public func voiceSocket(chatID: String, projectID: String? = nil) throws -> any MobileSocket {
        var request = try request(ResourceRequests.voice())
        var url = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)!
        url.scheme = url.scheme == "https" ? "wss" : "ws"
        if !chatID.isEmpty {
            url.queryItems = [URLQueryItem(name: "chat_id", value: chatID)]
        } else if let projectID, !projectID.isEmpty {
            url.queryItems = [URLQueryItem(name: "project_id", value: projectID)]
        }
        request.url = url.url
        return webSocket(request)
    }

    public func nodeSocket() -> any MobileSocket {
        webSocket(URLRequest(url: backend.webSocketURL))
    }

    private func webSocket(_ request: URLRequest) -> any MobileSocket {
        if let tunnel { return tunnel.webSocket(for: request) }
        let task = session.webSocketTask(with: request)
        task.maximumMessageSize = maxWebSocketMessageSize
        return task
    }

    private func request(_ path: String, method: String? = nil, body: [String: String]? = nil) throws -> URLRequest {
        var request = URLRequest(url: backend.endpoint(path))
        if !token.isEmpty { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        if let method { request.httpMethod = method }
        if let body {
            request.httpMethod = method ?? "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONEncoder().encode(body)
        }
        return request
    }

    private func validate(_ response: URLResponse) throws {
        guard let http = response as? HTTPURLResponse else { throw ClientError.invalidResponse }
        guard (200..<300).contains(http.statusCode) else { throw ClientError.http(http.statusCode) }
    }

    private func data(_ path: String, method: String? = nil, body: [String: String]? = nil) async throws -> Data {
        let (data, response) = try await session.data(for: request(path, method: method, body: body))
        try validate(response)
        return data
    }

    private func request(_ call: ResourceRequest) throws -> URLRequest {
        var value = try request(call.path(shared: resourceRouting.enabled))
        if !call.query.isEmpty {
            guard let endpoint = value.url, var components = URLComponents(url: endpoint, resolvingAgainstBaseURL: false) else { throw ClientError.invalidAddress }
            components.queryItems = call.query.sorted { $0.key < $1.key }.map { URLQueryItem(name: $0.key, value: $0.value) }
            guard let url = components.url else { throw ClientError.invalidAddress }
            value.url = url
        }
        value.httpMethod = call.method
        value.httpBody = call.body
        if call.body != nil { value.setValue("application/json", forHTTPHeaderField: "Content-Type") }
        return value
    }

    private func data(_ call: ResourceRequest) async throws -> Data {
        let (data, response) = try await session.data(for: request(call))
        try validate(response)
        return data
    }

    private func mobileDecode<T: Decodable>(_ type: T.Type, _ data: Data) throws -> T {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(type, from: data)
    }

    public func capabilities() async throws -> MobileCapabilities {
        do {
            let result = try mobileDecode(MobileCapabilities.self, await data("mobile/capabilities"))
            try result.validate()
            return result
        } catch ClientError.http(let code) where code == 404 || code == 405 {
            throw PairingError.incompatible
        } catch is DecodingError { throw PairingError.incompatible }
    }

    public func clientSession() async throws -> ClientSession {
        let result = try mobileDecode(ClientSession.self, await data(ResourceRequests.session()))
        try result.validate()
        await navigationCapability.update(result.chatPagination == 1, messagePagination: result.supportsMessagePagination)
        resourceRouting.update(result.resourceApi == 1, timeZone: result.timeZone == 1)
        return result
    }

    public func pairingPreview(_ invitation: PairingInvitation) async throws -> PairingPreview {
        let result = try mobileDecode(PairingPreview.self, await data("mobile/pairing/preview", body: ["pairing_id": invitation.pairingId]))
        try result.validate(invitation)
        return result
    }

    public func claim(_ invitation: PairingInvitation, name: String, confirmPermissions: Bool = false, repairProof: String? = nil, rotate: Bool = false, installationID: String? = nil, identityKey: PhoneKey? = nil) async throws -> PairingClaim {
        var request = try request("mobile/pairing/claim")
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        var body: [String: Any] = [
            "pairing_id": invitation.pairingId, "invitation": invitation.invitation,
            "display_name": name, "platform": "ios"
        ]
        if confirmPermissions { body["confirm_permissions"] = true }
        if let repairProof { body["repair_proof"] = repairProof; body["rotate"] = rotate }
        if let installationID { body["installation_id"] = installationID }
        if let identityKey {
            body["device_key"] = identityKey.publicHex
            body["key_proof"] = try identityKey.proof(purpose: "claim", subject: invitation.pairingId)
        }
        request.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (data, response) = try await session.data(for: request)
        try validate(response)
        return try mobileDecode(PairingClaim.self, data)
    }

    public func collect(pairingID: String, pickupSecret: String) async throws -> PairingResult {
        let response = try await data("mobile/pairing/collect", body: [
            "pairing_id": pairingID, "pickup_secret": pickupSecret
        ])
        var result = try mobileDecode(PairingResult.self, response)
        if let object = try? JSONSerialization.jsonObject(with: response) as? [String: Any] {
            result.identityRoster = try? IdentityStatus.roster(in: object)
        }
        return result
    }

    /// Where this phone stands in the user's identity on this computer.
    /// The user's other computers this phone can connect to directly; empty when it can't.
    public func computers() async throws -> [OtherComputer] {
        guard resourceRouting.enabled else { return [] }
        do {
            return try mobileDecode(OtherComputerList.self, await data("api/v1/computers")).computers
        } catch ClientError.http(let code) where [403, 404, 405].contains(code) {
            return []
        }
    }

    /// An invitation to pair with one of the user's other computers, in the form its QR code takes.
    public func computerInvitation(id: String) async throws -> String {
        guard let segment = id.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed.subtracting(CharacterSet(charactersIn: "/"))) else {
            throw ClientError.invalidAddress
        }
        return try mobileDecode(ComputerInvitation.self, await data("api/v1/computers/\(segment)/invitation", body: [:])).payload
    }

    public func identity() async throws -> IdentityStatus {
        try IdentityStatus(json: await data("mobile/client/identity"))
    }

    /// Asks this computer to add the phone to the user's identity; the user approves there.
    public func joinIdentity(key: PhoneKey, deviceID: String) async throws -> IdentityStatus {
        try IdentityStatus(json: await data("mobile/client/identity/join", body: [
            "device_key": key.publicHex,
            "key_proof": try key.proof(purpose: "join", subject: deviceID),
        ]))
    }

    /// Tells this computer the phone's ML-DSA key, so the identity can sign the phone in with both keys.
    @available(iOS 26, macOS 26, *)
    public func announcePqKey(key: PhoneKey) async throws {
        var request = try request("mobile/client/identity/pq-key")
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONSerialization.data(withJSONObject: ["pq": try key.pqAnnouncement()])
        let (_, response) = try await session.data(for: request)
        try validate(response)
    }

    public func confirmPairing() async throws {
        _ = try await data("mobile/client/pairing/confirm", body: [:])
    }

    public func forgetPairing() async throws {
        _ = try await data("mobile/client/pairing/forget", body: [:])
    }

    /// Lets this desktop alert the phone through the forwarder subscription `sendToken` names.
    /// `events` is `nil` for a desktop with `push_alerts: 1`, which does not accept it.
    public func setPushSendToken(_ sendToken: String, events: [String]?) async throws {
        var request = try request("mobile/client/push", method: "PUT")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try Self.pushSendTokenBody(sendToken, events: events)
        let (_, response) = try await session.data(for: request)
        try validate(response)
    }

    static func pushSendTokenBody(_ sendToken: String, events: [String]?) throws -> Data {
        struct Body: Encodable {
            let sendToken: String
            let events: [String]?
        }
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.outputFormatting = .sortedKeys
        return try encoder.encode(Body(sendToken: sendToken, events: events))
    }

    public func clearPushSendToken() async throws {
        _ = try await data("mobile/client/push", method: "DELETE")
    }

    public func chatPage(_ query: ChatPageQuery, offset: Int = 0, limit: Int = 30) async throws -> ChatPage {
        guard await navigationCapability.enabled else {
            return localChatPage(try await chats(), query: query, offset: offset, limit: limit)
        }
        return try JSONDecoder().decode(ChatPage.self, from: await data(ResourceRequests.chatPage(body: .init(kind: query.kind, value: query.value, offset: offset, limit: limit))))
    }

    public func navigationMetadata() async throws -> NavigationMetadata {
        guard await navigationCapability.enabled else {
            let rows = try await chats()
            let projects = try await projects().map { project in
                let members = rows.filter { $0.projectId == project.id && !$0.isRegent }
                return Project(id: project.id, name: project.name,
                               chatCount: members.filter { !$0.isScheduled && $0.pinned != true }.count,
                               running: members.contains { $0.isRunning == true },
                               unread: members.contains { ($0.unreadCount ?? 0) > 0 })
            }
            return NavigationMetadata(regent: rows.first { $0.isRegent }, projects: projects)
        }
        return try JSONDecoder().decode(NavigationMetadata.self, from: await data(ResourceRequests.navigation()))
    }

    public func chatStatuses(_ ids: [String]) async throws -> [Chat] {
        guard !ids.isEmpty else { return [] }
        guard await navigationCapability.enabled else {
            let wanted = Set(ids)
            return try await chats().filter { wanted.contains($0.id) }
        }
        struct Listing: Decodable { let chats: [Chat] }
        var result: [Chat] = []
        for start in stride(from: 0, to: ids.count, by: 100) {
            let call = try ResourceRequests.chatStatuses(body: .init(ids: Array(ids.dropFirst(start).prefix(100))))
            result += try JSONDecoder().decode(Listing.self, from: await data(call)).chats
        }
        return result
    }

    public func chats() async throws -> [Chat] {
        struct Listing: Decodable { let chats: [Chat] }
        return try JSONDecoder().decode(Listing.self, from: await data(ResourceRequests.chats())).chats
    }

    public func answerSurface(_ chatID: String, surfaceID: String, answer: [String: JSONValue]) async throws {
        _ = try await data(ResourceRequests.answerSurface(body: .init(chatId: chatID, surfaceId: surfaceID, answer: answer)))
    }

    public func overview(_ id: String) async throws -> ChatOverview {
        try JSONDecoder().decode(ChatOverview.self, from: await data(ResourceRequests.overview(chatId: id)))
    }

    public func answerRegentTodo(_ id: Int, option: Int) async throws {
        _ = try await data(ResourceRequests.answerRegentTodo(body: .init(todoId: id, option: option)))
    }

    public func startRegentStep(_ id: Int) async throws {
        _ = try await data(ResourceRequests.startRegentStep(body: .init(stepId: id)))
    }

    public func dismissRegentStep(_ id: Int) async throws {
        _ = try await data(ResourceRequests.dismissRegentStep(body: .init(stepId: id)))
    }

    public func setRegentHeartbeat(_ enabled: Bool) async throws {
        _ = try await data(ResourceRequests.setRegentHeartbeat(body: .init(enabled: enabled)))
    }

    public func cancelRegentWakeup(_ jobID: Int) async throws {
        _ = try await data(ResourceRequests.cancelRegentWakeup(body: .init(jobId: jobID)))
    }

    public func chatBoard() async throws -> [ChatBoardRow] {
        try await regentBoard().chats
    }

    public func regentBoard() async throws -> RegentBoard {
        try JSONDecoder().decode(RegentBoard.self, from: await data(ResourceRequests.chatStates()))
    }

    public func mailboxPage(category: String, offset: Int) async throws -> MailboxPage {
        let raw = try await data(ResourceRequests.mailboxPage(body: .init(offset: offset, limit: 50, category: category)))
        return try await Task.detached(priority: .userInitiated) {
            try JSONDecoder().decode(MailboxPage.self, from: raw)
        }.value
    }

    public func mailboxItemPayload(_ id: Int) async throws -> String {
        let raw = try await data(ResourceRequests.mailboxItem(itemId: String(id)))
        return try JSONDecoder().decode(WireApiMailboxItem.self, from: raw).payload
    }

    @discardableResult
    public func readMailbox(ids: [Int]?, all: Bool) async throws -> Int? {
        let raw = try await data(ResourceRequests.readMailbox(body: .init(ids: ids ?? [], all: all)))
        return (try? JSONDecoder().decode(WireApiMailboxRead.self, from: raw))?.unread
    }

    @discardableResult
    public func unreadMailbox(ids: [Int]) async throws -> Int? {
        let raw = try await data(ResourceRequests.unreadMailbox(body: .init(ids: ids)))
        return (try? JSONDecoder().decode(WireApiMailboxRead.self, from: raw))?.unread
    }

    public func scheduledTasks() async throws -> [ScheduledTask] {
        struct Listing: Decodable { let tasks: [ScheduledTask] }
        return try JSONDecoder().decode(Listing.self, from: await data(ResourceRequests.scheduledTasks())).tasks
    }

    public func manageChat(_ id: String, action: String, value: String? = nil) async throws {
        _ = try await data(ResourceRequests.manageChat(body: .init(chatId: id, action: action, value: value)))
    }

    public func messageAction(_ id: String, index: Int, action: String, text: String? = nil, model: String? = nil) async throws -> String {
        struct Result: Decodable { let chat_id: String }
        return try JSONDecoder().decode(Result.self, from: await data(ResourceRequests.messageAction(body: .init(chatId: id, timeZone: timeZone, action: action, messageIndex: index, text: text, model: model)))).chat_id
    }

    public func projects() async throws -> [Project] {
        struct Listing: Decodable { let projects: [Project] }
        return try JSONDecoder().decode(Listing.self, from: await data(ResourceRequests.projects())).projects
    }

    public func modelCatalog(refresh: Bool = false) async throws -> ModelCatalog {
        let call = try refresh ? ResourceRequests.refreshModels(body: .init()) : ResourceRequests.models()
        return try JSONDecoder().decode(ModelCatalog.self, from: await data(call))
    }

    public func starModel(_ model: String, starred: Bool) async throws -> ModelCatalog {
        try JSONDecoder().decode(ModelCatalog.self, from: await data(ResourceRequests.starModel(body: .init(model: model, starred: starred))))
    }

    public func composer() async throws -> Chat {
        try JSONDecoder().decode(Chat.self, from: await data(ResourceRequests.composer()))
    }

    public func createChat(title: String, projectID: String? = nil) async throws -> Chat {
        try JSONDecoder().decode(Chat.self, from: await data(ResourceRequests.createChat(body: .init(title: title, projectId: projectID))))
    }

    public func markRead(_ id: String) async throws {
        guard !id.contains("/"), id != ".", id != ".." else { throw ClientError.invalidResponse }
        _ = try await data(ResourceRequests.markRead(chatId: id, body: .init()))
    }

    public func chat(_ id: String) async throws -> Chat {
        try await chat(id, includeModels: true)
    }

    public func chat(_ id: String, includeModels: Bool) async throws -> Chat {
        switch try await fetchChat(id, includeModels: includeModels, limit: nil, before: nil, ifNoneMatch: nil) {
        case .updated(let chat, _, _): return chat
        case .notModified: throw ClientError.invalidResponse
        }
    }

    public func fetchChat(_ id: String, includeModels: Bool = true, limit: Int? = nil, before: Int? = nil, ifNoneMatch: String? = nil) async throws -> ChatFetch {
        let supportsWindow = await navigationCapability.messagePagination
        let call = try ResourceRequests.chat(
            chatId: id,
            query: .init(
                includeModels: includeModels ? nil : false,
                limit: supportsWindow ? limit : nil,
                before: supportsWindow ? before : nil
            )
        )
        var req = try request(call)
        if let ifNoneMatch { req.setValue(ifNoneMatch, forHTTPHeaderField: "If-None-Match") }
        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else { throw ClientError.invalidResponse }
        if ifNoneMatch != nil && http.statusCode == 304 { return .notModified }
        try validate(response)
        let etag = http.value(forHTTPHeaderField: "ETag")
        let chat = try await Task.detached(priority: .userInitiated) {
            try JSONDecoder().decode(Chat.self, from: data)
        }.value
        return .updated(chat, etag: etag, rawData: data)
    }

    public func toolDetail(_ chatID: String, toolCallID: String) async throws -> ToolDetail {
        let detail = try JSONDecoder().decode(WireApiToolDetail.self, from: await data(ResourceRequests.toolDetail(chatId: chatID, toolCallId: toolCallID)))
        return ToolDetail(args: detail.args, output: detail.output, truncated: detail.truncated == true)
    }

    public func media(_ chatID: String, mediaID: String, to destination: URL) async throws {
        guard !chatID.contains("/"), chatID != ".", chatID != "..",
              MediaItem(id: mediaID, kind: "image", name: "").isValid else { throw ClientError.invalidResponse }
        let request = try request(ResourceRequests.media(chatId: chatID, mediaId: mediaID))
        let fileManager = FileManager.default
        try? fileManager.removeItem(at: destination)
        if tunnel == nil {
            let (location, response) = try await session.download(for: request)
            try validate(response)
            try fileManager.moveItem(at: location, to: destination)
        } else {
            // The relay's URLProtocol answers data tasks, as uploads do.
            let (data, response) = try await session.data(for: request)
            try validate(response)
            try data.write(to: destination, options: .atomic)
        }
    }

    public func desktopFiles() async throws -> [DesktopFile] {
        switch try await fetchDesktopFiles(ifNoneMatch: nil) {
        case .updated(let files, _): return files
        case .notModified: throw ClientError.invalidResponse
        }
    }

    public func fetchDesktopFiles(ifNoneMatch: String? = nil) async throws -> ArtifactsFetch {
        var req = try request(ResourceRequests.artifacts())
        if let ifNoneMatch { req.setValue(ifNoneMatch, forHTTPHeaderField: "If-None-Match") }
        let (data, response) = try await session.data(for: req)
        guard let http = response as? HTTPURLResponse else { throw ClientError.invalidResponse }
        if ifNoneMatch != nil && http.statusCode == 304 { return .notModified }
        try validate(response)
        let etag = http.value(forHTTPHeaderField: "ETag")
        let files = try await Task.detached(priority: .userInitiated) {
            try JSONDecoder().decode(WireApiArtifacts.self, from: data)
                .items.map(DesktopFile.init).filter(\.media.isValid)
        }.value
        return .updated(files, etag: etag)
    }

    public func desktopFile(_ id: String, to destination: URL, maxWidth: Int? = nil, progress: @escaping @Sendable (Double) -> Void) async throws {
        guard MediaItem(id: id, kind: "file", name: "").isValid else { throw ClientError.invalidResponse }
        let request = try request(ResourceRequests.artifactFile(artifactId: id, query: .init(w: maxWidth)))
        let fileManager = FileManager.default
        try? fileManager.removeItem(at: destination)
        if tunnel != nil {
            // The relay's URLProtocol answers data tasks whole, so there is no partial progress to show.
            let (data, response) = try await session.data(for: request)
            try validate(response)
            try data.write(to: destination, options: .atomic)
            progress(1)
            return
        }
        let (bytes, response) = try await session.bytes(for: request)
        try validate(response)
        let expected = response.expectedContentLength
        let partial = destination.appendingPathExtension("part")
        fileManager.createFile(atPath: partial.path, contents: nil)
        let handle = try FileHandle(forWritingTo: partial)
        do {
            var buffer = Data(capacity: 1 << 16)
            var received: Int64 = 0
            for try await byte in bytes {
                buffer.append(byte)
                if buffer.count >= 1 << 16 {
                    try handle.write(contentsOf: buffer)
                    received += Int64(buffer.count)
                    buffer.removeAll(keepingCapacity: true)
                    if expected > 0 { progress(min(Double(received) / Double(expected), 1)) }
                }
            }
            try handle.write(contentsOf: buffer)
            try handle.close()
        } catch {
            try? handle.close()
            try? fileManager.removeItem(at: partial)
            throw error
        }
        try fileManager.moveItem(at: partial, to: destination)
        progress(1)
    }

    public func desktopFileRange(_ id: String, offset: Int, length: Int) async throws -> FilePart {
        guard MediaItem(id: id, kind: "file", name: "").isValid else { throw ClientError.invalidResponse }
        return try await range(ResourceRequests.artifactFile(artifactId: id), offset: offset, length: length)
    }

    public func mediaRange(_ chatID: String, mediaID: String, offset: Int, length: Int) async throws -> FilePart {
        guard !chatID.contains("/"), chatID != ".", chatID != "..",
              MediaItem(id: mediaID, kind: "video", name: "").isValid else { throw ClientError.invalidResponse }
        return try await range(ResourceRequests.media(chatId: chatID, mediaId: mediaID), offset: offset, length: length)
    }

    private func range(_ resource: ResourceRequest, offset: Int, length: Int) async throws -> FilePart {
        var request = try request(resource)
        request.setValue("bytes=\(offset)-\(offset + length - 1)", forHTTPHeaderField: "Range")
        let (data, response) = try await session.data(for: request)
        try validate(response)
        // A plain 200 would be the whole file, which is what asking for a range avoids.
        guard let http = response as? HTTPURLResponse, http.statusCode == 206,
              let total = http.value(forHTTPHeaderField: "Content-Range")?.split(separator: "/").last.flatMap({ Int($0) })
        else { throw ClientError.invalidResponse }
        return FilePart(data: data, total: total)
    }

    /// Uploads files for one conversation and returns the ids the backend issued for them.
    public func upload(_ attachments: [PendingAttachment], chatID: String) async throws -> [String] {
        guard !chatID.contains("/"), chatID != ".", chatID != ".." else { throw ClientError.invalidResponse }
        var components = URLComponents(url: backend.endpoint(try ResourceRequests.upload().path(shared: resourceRouting.enabled)), resolvingAgainstBaseURL: false)
        components?.queryItems = [URLQueryItem(name: "chat_id", value: chatID)]
        guard let url = components?.url else { throw ClientError.invalidAddress }
        let boundary = "suzent-\(UUID().uuidString)"
        let form = try MultipartForm.write(attachments, boundary: boundary)
        defer { try? FileManager.default.removeItem(at: form) }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        if !token.isEmpty { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        let (data, response): (Data, URLResponse)
        if tunnel == nil {
            (data, response) = try await session.upload(for: request, fromFile: form)
        } else {
            // A custom URLProtocol never sees an upload task's file, so the body goes inline.
            request.httpBody = try Data(contentsOf: form)
            (data, response) = try await session.data(for: request)
        }
        try validate(response)
        struct Issued: Decodable { struct Item: Decodable { let id: String }; let attachments: [Item] }
        return try JSONDecoder().decode(Issued.self, from: data).attachments.map(\.id)
    }

    public func send(_ text: String, chatID: String, model: String? = nil, attachments: [String] = []) async throws {
        let call = try ResourceRequests.send(body: .init(chatId: chatID, timeZone: timeZone, message: text, model: model, clientMessageId: UUID().uuidString, attachments: attachments))
        do { _ = try await data(call) }
        catch let error as URLError {
            guard error.code != .cancelled else { throw error }
            _ = try await data(call)
        }
    }

    public func stop(_ chatID: String) async throws {
        _ = try await data(ResourceRequests.stop(body: .init(chatId: chatID)))
    }

    public func steer(_ text: String, chatID: String, model: String? = nil) async throws {
        _ = try await data(ResourceRequests.steer(body: .init(chatId: chatID, timeZone: timeZone, message: text, model: model)))
    }

    public func observe(_ chatID: String, onEvent: @Sendable (StreamEvent) async -> Void) async throws {
        try await observe(chatID, activity: nil, onEvent: onEvent)
    }

    public func observe(_ chatID: String, activity: LiveActivityAccumulator?, onEvent: @Sendable (StreamEvent) async -> Void) async throws {
        var recovery = await activity?.recovery() ?? StreamRecovery()
        for attempt in 0..<5 {
            try Task.checkCancellation()
            var request = try request(ResourceRequests.observe(body: .init(chatId: chatID)))
            request.httpBody = try recovery.request(chatID: chatID)
            do {
                let (bytes, response) = try await session.bytes(for: request)
                try validate(response)
                if (response as? HTTPURLResponse)?.statusCode == 204 { return }
                guard (response as? HTTPURLResponse)?.mimeType == "text/event-stream" else {
                    throw ClientError.invalidResponse
                }
                var decoder = SSEByteDecoder()
                for try await byte in bytes {
                    try Task.checkCancellation()
                    guard let payload = decoder.consume(byte) else { continue }
                    let frame = try JSONDecoder().decode(StreamFrame.self, from: Data(payload.utf8))
                    let events = try recovery.consume(frame)
                    await activity?.applyFrame(events, recovery: recovery)
                    for event in events { await onEvent(event) }
                    if recovery.ended { break }
                }
                if recovery.ended {
                    if recovery.superseded { recovery = StreamRecovery() }
                    else if recovery.persisted { return }
                    else { throw ClientError.saveFailed }
                } else { throw ClientError.interrupted }
            } catch {
                try Task.checkCancellation()
                if case ClientError.saveFailed = error { throw error }
                if case ClientError.http(let code) = error, code < 500 { throw error }
                if attempt == 4 { throw error }
            }
            try await Task.sleep(for: .milliseconds(250 * (1 << attempt)))
        }
        throw ClientError.interrupted
    }
}

public struct ApprovalAction: Decodable, Sendable, Equatable, Identifiable {
    public let id: String
    public let behavior: String
    /// The agent's own wording for the choice; nil or empty when it gave none.
    public var label: String? = nil
}
public struct ApprovalRequest: Decodable, Sendable, Equatable, Identifiable {
    public let id: String
    public let kind: String
    public let toolName: String
    public let args: String
    public let reason: String
    public let actions: [ApprovalAction]
}
public struct ApprovalState: Decodable, Sendable {
    public let pending: [ApprovalRequest]
    public let isRunning: Bool
}
