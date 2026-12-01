import Foundation
import Testing
@testable import SuzentCore

private func envelope(_ message: String, _ metadata: [String: Any] = [:], success: Bool = true) -> String {
    String(decoding: try! JSONSerialization.data(withJSONObject: ["success": success, "message": message, "metadata": metadata]), as: UTF8.self)
}

@Test func commandShowsScriptAndOutputWithoutWorkingDirectory() {
    let preview = toolPreview(name: "run_command", args: #"{"content":"ls -la","description":"List files"}"#, output: envelope("[cwd: /tmp]\na\nb", ["returncode": 0]))
    #expect(preview.input == ToolInput(main: "ls -la", code: true, fields: []))
    #expect(preview.status == .exit(0))
    #expect(preview.body == .code("a\nb"))
    #expect(!preview.failed)
}

@Test func nonZeroExitIsAFailure() {
    let preview = toolPreview(name: "Bash", args: #"{"command":"false"}"#, output: envelope("boom", ["returncode": 2]))
    #expect(preview.failed)
    #expect(preview.status == .exit(2))
    #expect(preview.input?.main == "false")
}

@Test func fileReadShowsLineRange() {
    let preview = toolPreview(name: "read_file", args: #"{"file_path":"a.txt"}"#,
                              output: envelope("[Lines 1-2 of 9]\n1\tone\n2\ttwo", ["start_line": 1, "end_line": 2, "total_lines": 9]))
    #expect(preview.status == .lines(start: 1, end: 2, total: 9))
    #expect(preview.body == .code("1\tone\n2\ttwo"))
}

@Test func editShowsChangedLinesWithContext() {
    let preview = toolPreview(name: "edit_file", args: #"{"file_path":"a.py","old_string":"x","new_string":"y"}"#,
                              output: envelope("Edited", ["old_content": "a\nb\nold\nc", "new_content": "a\nb\nnew\nc", "added_lines": 1, "removed_lines": 1]))
    #expect(preview.status == .fileChange(created: false, added: 1, removed: 1))
    #expect(preview.body == .diff([DiffLine(kind: " ", text: "a"), DiffLine(kind: " ", text: "b"), DiffLine(kind: "-", text: "old"),
                                   DiffLine(kind: "+", text: "new"), DiffLine(kind: " ", text: "c")], more: 0))
    #expect(preview.input?.fields.contains { $0.label.contains("string") } == false)
}

@Test func grepAndWebResultsBecomeLists() {
    let grep = toolPreview(name: "grep_search", args: #"{"pattern":"TODO"}"#, output: envelope("2", ["match_count": 2, "file_count": 1,
        "matches": [["path": "a.kt", "line": 3, "text": " TODO one", "is_match": true], ["path": "a.kt", "line": 4, "text": "ctx", "is_match": false]]]))
    #expect(grep.status == .matches(count: 2, files: 1))
    #expect(grep.body == .items([ToolItem(title: "a.kt:3", detail: "TODO one")], more: 1))
    let web = toolPreview(name: "web_search", args: #"{"query":"swift"}"#, output: envelope("found", ["result_count": 1,
        "results": [["title": "Swift", "url": "https://www.swift.org/docs"]]]))
    #expect(web.body == .items([ToolItem(title: "Swift", detail: "swift.org", url: "https://www.swift.org/docs")], more: 0))
}

@Test func acpDiffAndPlainTextStayReadable() {
    #expect(toolPreview(name: "Edit", args: #"{"file_path":"a"}"#, output: "--- a\n+++ a\n-old\n+new").body
            == .diff([DiffLine(kind: "-", text: "old"), DiffLine(kind: "+", text: "new")], more: 0))
    #expect(toolPreview(name: "Read", args: "{}", output: "hello\n").body == .code("hello"))
}

@Test func unknownToolShowsMainArgumentAndFields() {
    let preview = toolPreview(name: "mcp_tool", args: #"{"query":"q","limit":5}"#, output: envelope("Done"))
    #expect(preview.input == ToolInput(main: "q", code: false, fields: [ToolField(label: "limit", value: "5")]))
    #expect(preview.body == .prose("Done"))
}

@Test func relayedPromptsNameTheirSender() throws {
    let json = #"{"id":"c","title":"t","runtime":"acp","acpAgentName":"Codex","forkedFromChatId":"src","forkedFromChatTitle":"Plan","messages":[{"role":"user","content":"Fix it","metadata":{"source":"acp","sender":"Zed","channel":"ACP","context":"Open file: a.kt"}},{"role":"system_triggered","content":"[Agent message from Regent (focal-suzent)]\n<!-- suzent-agent-inbox:1 -->\nShip the release"}]}"#
    let chat = try JSONDecoder().decode(Chat.self, from: Data(json.utf8))
    #expect(chat.acpAgent == "Codex")
    #expect(chat.forkedFromChatId == "src")
    let shown = presentMessages(chat.messages ?? [])
    #expect(shown.first?.sentBy == "Zed" && shown.first?.sentVia == "ACP" && shown.first?.context == "Open file: a.kt")
    #expect(shown.last?.role == "user" && shown.last?.text == "Ship the release" && shown.last?.sentBy == regentName)
    #expect(regentRequestText("[Agent message from Builder (chat-2)]\nDone") == nil)
}

@Test func aPendingEditShowsTheChangeItWouldMake() {
    let change = approvalChange(name: "Edit", args: #"{"file_path":"a.py","old_string":"a\nold","new_string":"a\nnew"}"#)
    #expect(change == .diff([DiffLine(kind: " ", text: "a"), DiffLine(kind: "-", text: "old"), DiffLine(kind: "+", text: "new")], more: 0))
}

@Test func aPendingWriteShowsItsContentAndOtherToolsShowNoChange() {
    guard case .diff(let lines, _)? = approvalChange(name: "write_file", args: #"{"file_path":"b","content":"x\ny"}"#) else { Issue.record("no diff"); return }
    #expect(lines.contains(DiffLine(kind: "+", text: "y")))
    #expect(approvalChange(name: "run_command", args: #"{"content":"ls"}"#) == nil)
}

