package com.suzent.mobile

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ToolPreviewTest {
    private fun envelope(message: String, metadata: Map<String, Any?> = emptyMap(), success: Boolean = true) =
        JSONObject().put("success", success).put("message", message).put("metadata", JSONObject(metadata)).toString()

    @Test fun aCommandShowsItsScriptAndOutputWithoutTheWorkingDirectory() {
        val preview = toolPreview("run_command", """{"content":"ls -la","description":"List files"}""",
            envelope("[cwd: /tmp]\na\nb", mapOf("returncode" to 0)))
        assertEquals(ToolInput("ls -la", true, emptyList()), preview.input)
        assertEquals(ToolStatus.Exit(0), preview.status)
        assertEquals(ToolBody.Code("a\nb"), preview.body)
        assertFalse(preview.failed)
    }

    @Test fun aNonZeroExitIsAFailure() {
        val preview = toolPreview("Bash", """{"command":"false"}""", envelope("boom", mapOf("returncode" to 2)))
        assertTrue(preview.failed)
        assertEquals(ToolStatus.Exit(2), preview.status)
        assertEquals("false", preview.input?.main)
    }

    @Test fun aFileReadShowsItsLineRange() {
        val preview = toolPreview("read_file", """{"file_path":"a.txt"}""",
            envelope("[Lines 1-2 of 9]\n1\tone\n2\ttwo", mapOf("start_line" to 1, "end_line" to 2, "total_lines" to 9)))
        assertEquals(ToolStatus.Lines(1, 2, 9), preview.status)
        assertEquals(ToolBody.Code("1\tone\n2\ttwo"), preview.body)
    }

    @Test fun anEditShowsTheChangedLinesWithContext() {
        val preview = toolPreview("edit_file", """{"file_path":"a.py","old_string":"x","new_string":"y"}""",
            envelope("Edited", mapOf("old_content" to "a\nb\nold\nc", "new_content" to "a\nb\nnew\nc", "added_lines" to 1, "removed_lines" to 1)))
        assertEquals(ToolStatus.FileChange(false, 1, 1), preview.status)
        assertEquals(listOf(DiffLine(' ', "a"), DiffLine(' ', "b"), DiffLine('-', "old"), DiffLine('+', "new"), DiffLine(' ', "c")),
            (preview.body as ToolBody.Diff).lines)
        assertEquals("a.py", preview.input?.main)
        assertTrue(preview.input!!.fields.none { it.first.contains("string") })
    }

    @Test fun grepMatchesBecomeAList() {
        val preview = toolPreview("grep_search", """{"pattern":"TODO"}""", envelope("2 matches", mapOf("match_count" to 2, "file_count" to 1,
            "matches" to listOf(mapOf("path" to "a.kt", "line" to 3, "text" to " TODO one", "is_match" to true), mapOf("path" to "a.kt", "line" to 4, "text" to "ctx", "is_match" to false)))))
        assertEquals(ToolStatus.Matches(2, 1), preview.status)
        assertEquals(listOf(ToolItem("a.kt:3", "TODO one")), (preview.body as ToolBody.Items).items)
    }

    @Test fun webResultsBecomeLinks() {
        val preview = toolPreview("web_search", """{"query":"kotlin"}""", envelope("found", mapOf("result_count" to 1,
            "results" to listOf(mapOf("title" to "Kotlin", "url" to "https://www.kotlinlang.org/docs")))))
        assertEquals(ToolItem("Kotlin", "kotlinlang.org", "https://www.kotlinlang.org/docs"), (preview.body as ToolBody.Items).items.single())
    }

    @Test fun anAcpDiffIsShownAsADiff() {
        val preview = toolPreview("Edit", """{"file_path":"a"}""", "--- a\n+++ a\n-old\n+new")
        assertEquals(listOf(DiffLine('-', "old"), DiffLine('+', "new")), (preview.body as ToolBody.Diff).lines)
    }

    @Test fun anUnknownToolShowsItsMainArgumentAndFieldsNotJson() {
        val preview = toolPreview("mcp_tool", """{"query":"q","limit":5,"nested":{"a":1}}""", envelope("Done"))
        assertEquals("q", preview.input?.main)
        assertEquals("limit" to "5", preview.input?.fields?.first())
        assertEquals(ToolBody.Prose("Done"), preview.body)
    }

    @Test fun plainTextOutputStaysText() {
        assertEquals(ToolBody.Code("hello"), toolPreview("Read", "{}", "hello\n").body)
    }

    @Test fun aPendingEditShowsTheChangeItWouldMake() {
        val diff = approvalChange("Edit", """{"file_path":"a.py","old_string":"a\nold","new_string":"a\nnew"}""")!!
        assertEquals(listOf(DiffLine(' ', "a"), DiffLine('-', "old"), DiffLine('+', "new")), diff.lines)
    }

    @Test fun aPendingWriteShowsItsContentAndOtherToolsShowNoChange() {
        assertTrue(approvalChange("write_file", """{"file_path":"b","content":"x\ny"}""")!!.lines.any { it == DiffLine('+', "y") })
        assertEquals(null, approvalChange("run_command", """{"content":"ls"}"""))
    }
}
