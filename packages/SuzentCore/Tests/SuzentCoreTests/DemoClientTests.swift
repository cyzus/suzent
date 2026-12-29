import Foundation
import Testing
@testable import SuzentCore

@MainActor private final class DemoEvents: Sendable {
    var buffer = LiveActivityBuffer()
    func receive(_ event: StreamEvent) { buffer.consume(event) }
}

@Test @MainActor func demoStreamsAndPersistsWithoutAConnection() async throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: directory) }
    let storage = directory.appendingPathComponent("demo.json")
    let client = try DemoClient(storageURL: storage, language: "en", streamDuration: 0.01)
    let chat = try await client.createChat(title: "Test", projectID: "demo-travel")
    let events = DemoEvents()
    try await client.send("Plan a trip", chatID: chat.id, model: nil, attachments: [])
    try await client.observe(chat.id) { await events.receive($0) }
    let saved = try await client.chat(chat.id)
    #expect(saved.isRunning == false)
    #expect(saved.messages?.count == 2)
    #expect(saved.messages?.last?.content.contains("Lisbon") == true)
    #expect(events.buffer.drain()?.contains { $0.type == "text" } == true)
    let restored = try DemoClient(storageURL: storage, language: "en")
    #expect(try await restored.chat(chat.id).messages?.last?.content == saved.messages?.last?.content)
}

@Test @MainActor func demoApprovalAllowsRejectsAndStops() async throws {
    let client = try DemoClient(language: "en", streamDuration: 0.01)
    let chat = try await client.createChat(title: "Tools")
    for allowed in [true, false] {
        try await client.send("tool approval", chatID: chat.id, model: nil, attachments: [])
        let state = try await client.approvals(chat.id)
        let request = try #require(state.pending.first)
        #expect(request.actions.first?.behavior == "allow")
        try await client.decideApprovals(chat.id, pending: state.pending, choices: [request.id: allowed ? "allow" : "reject"])
        try await client.observe(chat.id) { _ in }
        let saved = try await client.chat(chat.id)
        #expect(saved.messages?.last?.content.contains(allowed ? "Done" : "Nothing moved") == true)
        #expect(try await client.approvals(chat.id).pending.isEmpty)
    }
    try await client.send("tool", chatID: chat.id, model: nil, attachments: [])
    try await client.stop(chat.id)
    #expect(try await client.chat(chat.id).messages?.last?.content.contains("stopped") == true)
    #expect(try await client.approvals(chat.id).pending.isEmpty)
}

@Test @MainActor func demoManagementReplayAndResetStayLocal() async throws {
    let client = try DemoClient(language: "en", streamDuration: 0.01)
    let chat = try await client.createChat(title: "Original")
    try await client.manageChat(chat.id, action: "pin")
    try await client.manageChat(chat.id, action: "rename", value: "Renamed")
    try await client.manageChat(chat.id, action: "move", value: "demo-travel")
    let managed = try await client.chat(chat.id)
    #expect(managed.title == "Renamed" && managed.pinned == true && managed.projectId == "demo-travel")
    try await client.send("hello", chatID: chat.id, model: nil, attachments: [])
    try await client.observe(chat.id) { _ in }
    let fork = try await client.messageAction(chat.id, index: 1, action: "fork")
    #expect(try await client.chat(fork).messages?.count == 2)
    _ = try await client.messageAction(chat.id, index: 0, action: "edit", text: "trip")
    try await client.observe(chat.id) { _ in }
    #expect(try await client.chat(chat.id).messages?.first?.content == "trip")
    _ = try await client.messageAction(chat.id, index: 1, action: "retry")
    try await client.observe(chat.id) { _ in }
    #expect(try await client.chat(chat.id).messages?.count == 2)
    try await client.manageChat(chat.id, action: "delete")
    #expect(try await !client.chats().contains { $0.id == chat.id })
    try client.reset()
    #expect(try await client.chats().count == 7)
}

@Test @MainActor func demoAttachmentsUseOnlyMetadataAndAreScoped() async throws {
    let client = try DemoClient(language: "en", streamDuration: 0.01)
    let chat = try await client.createChat(title: "Attachments")
    // A nonexistent path proves that demo upload neither opens nor transmits file bytes.
    let attachment = PendingAttachment(url: URL(fileURLWithPath: "/nonexistent/demo-photo.png"), name: "photo.png", mimeType: "image/png")
    let ids = try await client.upload([attachment], chatID: chat.id)
    do {
        try await client.send("", chatID: "demo-welcome", model: nil, attachments: ids)
        Issue.record("Cross-chat upload accepted")
    } catch ClientError.http(400) {}
    try await client.send("", chatID: chat.id, model: nil, attachments: ids)
    try await client.observe(chat.id) { _ in }
    let saved = try await client.chat(chat.id)
    #expect(saved.messages?.first?.files.first?.filename == "photo.png")
    #expect(saved.messages?.last?.content.contains("not analysed") == true)
}

@Test @MainActor func demoObserverDetachesWithoutResendingAndRecovers() async throws {
    let client = try DemoClient(language: "en", streamDuration: 0.08)
    let chat = try await client.createChat(title: "Background")
    try await client.send("hello", chatID: chat.id, model: nil, attachments: [])
    let observer = Task { try await client.observe(chat.id) { _ in } }
    try await Task.sleep(for: .milliseconds(10))
    observer.cancel()
    _ = await observer.result
    let composer = try await client.composer()
    #expect(composer.id.isEmpty)
    let independent = try await client.createChat(title: "Independent")
    try await client.send("New work", chatID: independent.id, model: nil, attachments: [])
    try await client.observe(independent.id) { _ in }
    #expect(try await client.chat(independent.id).messages?.first?.content == "New work")
    try await Task.sleep(for: .milliseconds(100))
    let saved = try await client.chat(chat.id)
    #expect(saved.isRunning == false && saved.messages?.count == 2)
    #expect(try await client.approvals(chat.id).pending.isEmpty)
}

@Test @MainActor func demoReopenMarksUnfinishedTurnsAndUsesChineseSamples() async throws {
    let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: directory) }
    let storage = directory.appendingPathComponent("demo.json")
    let client = try DemoClient(storageURL: storage, language: "zh-Hans")
    #expect(client.prompts.first?.contains("里斯本") == true)
    let chat = try await client.createChat(title: "测试")
    try await client.send("工具审批", chatID: chat.id, model: nil, attachments: [])
    let restored = try DemoClient(storageURL: storage, language: "zh-Hans")
    #expect(try await restored.chat(chat.id).isRunning == false)
    #expect(try await restored.chat(chat.id).messages?.last?.content.contains("中断") == true)
    try restored.reset()
    #expect(try await restored.chats().count == 7)
}

@Test @MainActor func demoRetryAfterApprovalRequestsAFreshDecision() async throws {
    let client = try DemoClient(language: "en", streamDuration: 0.01)
    let chat = try await client.createChat(title: "Approval retry")
    try await client.send("tool", chatID: chat.id, model: nil, attachments: [])
    var previous = ""
    for (index, decision) in ["allow", "reject", "allow"].enumerated() {
        let state = try await client.approvals(chat.id)
        let request = try #require(state.pending.first)
        #expect(request.id != previous)
        previous = request.id
        try await client.decideApprovals(chat.id, pending: state.pending, choices: [request.id: decision])
        try await client.observe(chat.id) { _ in }
        #expect(try await client.chat(chat.id).isRunning == false)
        #expect(try await client.approvals(chat.id).pending.isEmpty)
        if index < 2 { _ = try await client.messageAction(chat.id, index: 1, action: "retry") }
    }
}

@Test @MainActor func demoExamplesIncludeSuccessfulAndFailedActivities() async throws {
    for language in ["en", "zh"] {
        let client = try DemoClient(language: language)
        let success = try await client.chat("demo-ui")
        let failure = try await client.chat("demo-failure")
        #expect(success.messages?.last?.parts.filter { $0.type == "tool" }.count == 2)
        #expect(failure.messages?.last?.parts.contains(where: activityFailed) == true)
        #expect(try await client.chat("demo-note").messages?.last?.content.isEmpty == false)
    }
}

@Test @MainActor func demoOverviewHasSamplePlanOnlyForTrip() async throws {
    for language in ["en", "zh"] {
        let client = try DemoClient(language: language)
        #expect(try await client.clientSession().supportsChatOverview)
        let trip = try await client.overview("demo-trip")
        #expect(trip.goal != nil)
        #expect(trip.completedCount == 2)
        #expect(trip.currentTask?.id == "3")
        #expect(trip.context.percent != nil)
        let other = try await client.overview("demo-note")
        #expect(other.goal == nil && other.tasks.isEmpty && other.context.usedTokens == nil)
    }
}

@Test func overviewDecodesWithoutUsage() throws {
    let json = #"{"goal":null,"tasks":[{"id":"1","title":"A","activeForm":null,"status":"cancelled"}],"context":{"usedTokens":null,"limit":100000,"percent":null,"reserveTokens":null,"categories":[]}}"#
    let overview = try JSONDecoder().decode(ChatOverview.self, from: Data(json.utf8))
    #expect(overview.tasks.first?.isDone == true)
    #expect(overview.completedCount == 0)
    #expect(overview.context.limit == 100_000)
}

@Test @MainActor func demoTripReplyCarriesASurfaceAndAQuestion() async throws {
    let client = try DemoClient(language: "en")
    let rows = presentMessages(try await client.chat("demo-trip").messages ?? [])
    let reply = try #require(rows.last)
    #expect(reply.parts.map(\.type) == ["text", "a2ui", "a2ui"])
    #expect(reply.parts.map { $0.surface?.id } == [nil, "demo-fado", "demo-question"])
    guard case .form(let fields, _, "submit_question", true) = reply.parts.last?.surface?.component else {
        Issue.record("the question should be a paged ask_question form"); return
    }
    #expect(fields.count == 2 && fields.allSatisfy { $0.allowFreeText == true })
    #expect(activityFinalStart(reply.parts) == 0)
}

@Test @MainActor func demoListsSampleFilesThatDownloadOffline() async throws {
    let client = try DemoClient(storageURL: nil, language: "en", streamDuration: 0.01)
    let files = try await client.desktopFiles()
    #expect(files.count == 5)
    #expect(files.allSatisfy { $0.media.isValid && $0.chatTitle != nil })
    #expect(files.filter { DesktopFileFilter.images.includes($0) }.count == 2)
    #expect(files.filter { DesktopFileFilter.files.includes($0) }.map(\.name).contains("lisbon-itinerary.pdf"))
    let pdf = try #require(files.first { $0.name.hasSuffix(".pdf") })
    let destination = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".pdf")
    defer { try? FileManager.default.removeItem(at: destination) }
    try await client.desktopFile(pdf.id, to: destination) { _ in }
    #expect(try Data(contentsOf: destination).starts(with: Data("%PDF".utf8)))
    await #expect(throws: ClientError.self) { try await client.desktopFile(String(repeating: "0", count: 32), to: destination) { _ in } }
}

@Test func fileFiltersMatchTheDesktopsKinds() {
    let files = ["image", "video", "audio", "file"].map {
        DesktopFile(id: $0, name: $0, kind: $0, contentType: "", size: 0, modified: .now)
    }
    func kinds(_ filter: DesktopFileFilter) -> [String] { files.filter(filter.includes).map(\.kind) }
    #expect(kinds(.all).count == 4)
    #expect(kinds(.images) == ["image"])
    #expect(kinds(.media) == ["video", "audio"])
    #expect(kinds(.files) == ["file"])
}

@Test @MainActor func demoBoardShowsWaitsAndMovesResolvedChats() async throws {
    let client = try DemoClient(language: "en", streamDuration: 0.01)
    #expect(try await client.clientSession().supportsChatStates)
    let board = try await client.chatBoard()
    #expect(board.filter { $0.state == .waiting }.map(\.chatId) == ["demo-trip", "demo-failure"])
    #expect(board.allSatisfy { $0.lastActiveAt.flatMap { ISO8601DateFormatter().date(from: $0) } != nil })
    try await client.manageChat("demo-trip", action: "resolve", value: nil)
    let resolved = try #require(try await client.chatBoard().first { $0.chatId == "demo-trip" })
    #expect(resolved.state == .resolved && resolved.waitingReason == nil)
    try await client.manageChat("demo-tools", action: "reopen", value: nil)
    #expect(try await client.chatBoard().first { $0.chatId == "demo-tools" }?.state == .idle)
    let chinese = try DemoClient(language: "zh", streamDuration: 0.01)
    #expect(try await chinese.chatBoard().first?.title == "里斯本周末")
}

@Test @MainActor func demoListsChatsNewestFirst() async throws {
    let client = try DemoClient(language: "en", streamDuration: 0.01)
    let older = try await client.chats().last { $0.updatedAt != nil }!
    try await client.send("Hello again", chatID: older.id)
    let listed = try await client.chats()
    #expect(listed.first?.id == older.id)
    let parser = ISO8601DateFormatter()
    parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    let times = listed.compactMap(\.updatedAt).compactMap { parser.date(from: $0) ?? ISO8601DateFormatter().date(from: $0) }
    #expect(times == times.sorted(by: >))
}

@Test func regentBoardRoutesOneChoiceByIndex() throws {
    let data = Data(#"{"todoActions":true,"chats":[{"chatId":"c","title":"Work","state":"idle","openTasks":0,"doneTasks":1,"todo":{"kind":"review","id":2,"title":"Which?","options":["Plan A","Plan B"]}}],"nextSteps":[{"id":3,"title":"Ship","why":"Done"}]}"#.utf8)
    let board = try JSONDecoder().decode(RegentBoard.self, from: data)
    let todo = try #require(board.chats.first?.todo)
    #expect(board.todoActions == true)
    let request = try ResourceRequests.answerRegentTodo(body: .init(todoId: todo.id, option: 1))
    let body = try #require(request.body)
    #expect(try JSONDecoder().decode([String: Int].self, from: body) == ["todo_id": 2, "option": 1])
    var row = board.chats[0]
    row.clearTodo(3)
    #expect(row.todo?.options[1] == "Plan B")
    row.clearTodo(2)
    #expect(row.todo == nil)
    #expect(try JSONDecoder().decode(RegentBoard.self, from: Data(#"{"chats":[]}"#.utf8)).todoActions == nil)
    #expect(board.nextSteps?.first?.title == "Ship")
    #expect(try JSONDecoder().decode(RegentBoard.self, from: Data(#"{"chats":[]}"#.utf8)).nextSteps == nil)
}
