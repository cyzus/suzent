package com.suzent.mobile

import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener

/** What an expanded tool step shows: its input, a one-line status, and a typed body instead of raw JSON. */
data class ToolPreview(val input: ToolInput?, val status: ToolStatus?, val failed: Boolean, val body: ToolBody?)

/** [main] is the argument the call is about; [fields] are the rest as label and value. */
data class ToolInput(val main: String, val code: Boolean, val fields: List<Pair<String, String>>)

sealed interface ToolStatus {
    data class Exit(val code: Int) : ToolStatus
    data class Lines(val start: Int, val end: Int, val total: Int) : ToolStatus
    data class Matches(val count: Int, val files: Int?) : ToolStatus
    data class Results(val count: Int) : ToolStatus
    data class FileChange(val created: Boolean, val added: Int, val removed: Int) : ToolStatus
    data class Agent(val status: String) : ToolStatus
    data class Error(val code: String) : ToolStatus
}

sealed interface ToolBody {
    data class Code(val text: String) : ToolBody
    data class Prose(val text: String) : ToolBody
    data class Diff(val lines: List<DiffLine>, val more: Int = 0) : ToolBody
    data class Items(val items: List<ToolItem>, val more: Int = 0) : ToolBody
}

data class DiffLine(val kind: Char, val text: String)
data class ToolItem(val title: String, val detail: String = "", val url: String = "")

private const val MAX_ITEMS = 10
private const val MAX_DIFF_LINES = 160
private val mainArgKeys = listOf("query", "q", "command", "cmd", "url", "path", "file_path", "pattern", "prompt", "content", "text", "description")
private val commandTools = setOf("run_command", "start_command", "check_command", "stop_command")

/** The tool's result envelope (`success`, `message`, `error_code`, `metadata`), or null for plain text such as ACP output. */
private data class Envelope(val success: Boolean?, val message: String?, val errorCode: String?, val metadata: JSONObject?)

private fun decode(raw: String): Any? {
    var value: Any? = raw
    repeat(3) {
        val text = value as? String ?: return value
        val trimmed = text.trim()
        if (!trimmed.startsWith("{") && !trimmed.startsWith("[") && !trimmed.startsWith("\"")) return if (it == 0) null else value
        value = runCatching { JSONTokener(trimmed).nextValue() }.getOrNull() ?: return if (it == 0) null else value
    }
    return value
}

private fun envelope(raw: String): Envelope? {
    val value = decode(raw) as? JSONObject ?: return null
    if (!value.has("success") && !value.has("message") && !value.has("metadata")) return null
    return Envelope(value.opt("success") as? Boolean, value.opt("message") as? String,
        (value.opt("error_code") as? String)?.takeIf { it.isNotEmpty() }, value.optJSONObject("metadata"))
}

private fun JSONObject.int(vararg keys: String): Int? = keys.firstNotNullOfOrNull { key -> (opt(key) as? Number)?.toInt() }
private fun JSONObject.text(vararg keys: String): String? = keys.firstNotNullOfOrNull { key -> (opt(key) as? String)?.takeIf(String::isNotBlank) }
private fun JSONArray.objects(): List<JSONObject> = (0 until length()).mapNotNull { optJSONObject(it) }

private fun scalar(value: Any?): String? = when (value) {
    null, JSONObject.NULL -> null
    is String -> value.takeIf(String::isNotBlank)
    is Number, is Boolean -> value.toString()
    is JSONArray -> (0 until value.length()).mapNotNull { scalar(value.opt(it)) }.joinToString(", ").takeIf(String::isNotEmpty)
    else -> value.toString().take(200)
}

private fun input(tool: String, raw: String): ToolInput? {
    if (raw.isBlank()) return null
    val args = decode(raw) as? JSONObject ?: return ToolInput(raw.trim(), true, emptyList())
    val preferred = when {
        tool in commandTools -> listOf("content", "command", "cmd", "script", "command_id")
        tool == "run_code" -> listOf("code")
        tool in setOf("read_file", "write_file", "edit_file") -> listOf("file_path", "path")
        tool in setOf("glob_search", "grep_search") -> listOf("pattern")
        tool == "agent" -> listOf("description", "prompt")
        tool == "browser_action" -> listOf("command")
        else -> mainArgKeys
    }
    val mainKey = preferred.firstOrNull { scalar(args.opt(it)) != null }
    val code = tool in commandTools || tool == "run_code"
    // Bodies already show what a file write or edit puts in, so the input stays to the path.
    val hidden = setOf("content", "old_string", "new_string").takeIf { tool in setOf("write_file", "edit_file") }.orEmpty() + setOf("description").takeIf { tool in commandTools }.orEmpty()
    val fields = args.keys().asSequence().filter { it != mainKey && it !in hidden }
        .mapNotNull { key -> scalar(args.opt(key))?.let { key.replace('_', ' ') to it.lineSequence().first().take(200) } }.toList()
    return if (mainKey == null) ToolInput("", false, fields).takeIf { fields.isNotEmpty() }
    else ToolInput(scalar(args.opt(mainKey))!!, code, fields)
}

/** A short line diff: the unchanged head and tail are trimmed, the changed middle is shown as removed then added. */
fun lineDiff(old: String, new: String): ToolBody.Diff {
    val before = old.lines()
    val after = new.lines()
    var head = 0
    while (head < before.size && head < after.size && before[head] == after[head]) head++
    var tail = 0
    while (tail < before.size - head && tail < after.size - head && before[before.size - 1 - tail] == after[after.size - 1 - tail]) tail++
    val context = 2
    val lines = before.subList(maxOf(0, head - context), head).map { DiffLine(' ', it) } +
        before.subList(head, before.size - tail).map { DiffLine('-', it) } +
        after.subList(head, after.size - tail).map { DiffLine('+', it) } +
        after.subList(after.size - tail, minOf(after.size, after.size - tail + context)).map { DiffLine(' ', it) }
    return ToolBody.Diff(lines.take(MAX_DIFF_LINES), maxOf(0, lines.size - MAX_DIFF_LINES))
}

private fun unifiedDiff(text: String): ToolBody.Diff? {
    if (!text.trimStart().startsWith("--- ")) return null
    val lines = text.lines().filterNot { it.startsWith("--- ") || it.startsWith("+++ ") || it.startsWith("@@") }
        .map { DiffLine(if (it.startsWith("+") || it.startsWith("-")) it[0] else ' ', if (it.startsWith("+") || it.startsWith("-") || it.startsWith(" ")) it.drop(1) else it) }
    return ToolBody.Diff(lines.take(MAX_DIFF_LINES), maxOf(0, lines.size - MAX_DIFF_LINES))
}

private fun items(list: List<ToolItem>, total: Int? = null) =
    ToolBody.Items(list.take(MAX_ITEMS), maxOf(0, (total ?: list.size) - minOf(list.size, MAX_ITEMS)))

private fun domain(url: String): String = url.substringAfter("://").substringBefore('/').removePrefix("www.")

private fun jsonFields(value: JSONObject): ToolBody.Items = items(value.keys().asSequence().mapNotNull { key ->
    scalar(value.opt(key))?.let { ToolItem(key.replace('_', ' '), it.lineSequence().first().take(200)) }
}.toList())

/** The file change a pending edit or write would make, read from its arguments alone. */
fun approvalChange(name: String, args: String): ToolBody.Diff? {
    if (canonicalActivityTool(name) !in setOf("edit_file", "write_file")) return null
    val values = decode(args) as? JSONObject ?: return null
    val new = (values.opt("new_string") ?: values.opt("content")) as? String ?: return null
    return lineDiff(values.opt("old_string") as? String ?: "", new)
}

/** Builds the preview from the call's name (canonicalised), arguments and output, using only fields the tools actually return. */
fun toolPreview(name: String, args: String, output: String): ToolPreview {
    val tool = canonicalActivityTool(name)
    val argValues = decode(args) as? JSONObject
    val envelope = envelope(output)
    val metadata = envelope?.metadata
    val message = envelope?.message ?: output.takeIf { envelope == null }.orEmpty()
    val exit = metadata?.int("returncode", "exit_code")
    val failed = envelope?.success == false || envelope?.errorCode != null || (exit != null && exit != 0)
    val inputPreview = input(tool, args)
    if (failed) {
        val status = envelope?.errorCode?.let { ToolStatus.Error(it) } ?: exit?.let { ToolStatus.Exit(it) }
        return ToolPreview(inputPreview, status, true, message.takeIf(String::isNotBlank)?.let { ToolBody.Code(it.trim()) })
    }
    if (output.isBlank()) return ToolPreview(inputPreview, null, false, null)
    unifiedDiff(message)?.let { return ToolPreview(inputPreview, null, false, it) }
    return when (tool) {
        in commandTools -> ToolPreview(inputPreview, exit?.let { ToolStatus.Exit(it) }, false,
            message.lines().dropWhile { it.startsWith("[cwd:") }.joinToString("\n").trim().takeIf(String::isNotEmpty)?.let { ToolBody.Code(it) })
        "read_file" -> {
            val header = Regex("""^\[Lines (\d+)-(\d+) of (\d+)]""").find(message.trimStart())
            val status = metadata?.let { m -> m.int("start_line")?.let { ToolStatus.Lines(it, m.int("end_line") ?: it, m.int("total_lines") ?: 0) } }
                ?: header?.let { ToolStatus.Lines(it.groupValues[1].toInt(), it.groupValues[2].toInt(), it.groupValues[3].toInt()) }
            val body = message.lines().dropWhile { it.startsWith("[Lines ") }.joinToString("\n").trimEnd()
            ToolPreview(inputPreview, status, false, body.takeIf(String::isNotEmpty)?.let { ToolBody.Code(it) })
        }
        "edit_file", "write_file" -> {
            val old = metadata?.text("old_content") ?: argValues?.text("old_string")
            val new = metadata?.text("new_content") ?: argValues?.text("new_string", "content")
            val created = metadata?.text("action") == "create" || (tool == "write_file" && old == null)
            val status = metadata?.let { m -> m.int("added_lines")?.let { ToolStatus.FileChange(created, it, m.int("removed_lines") ?: 0) } }
            val body = when {
                new == null -> message.takeIf(String::isNotBlank)?.let { ToolBody.Prose(it) }
                old == null -> lineDiff("", new)
                else -> lineDiff(old, new)
            }
            ToolPreview(inputPreview, status, false, body)
        }
        "glob_search" -> {
            val matches = metadata?.optJSONArray("matches")?.objects().orEmpty()
            if (matches.isEmpty()) ToolPreview(inputPreview, metadata?.int("match_count")?.let { ToolStatus.Matches(it, null) }, false, ToolBody.Code(message.trim()))
            else ToolPreview(inputPreview, ToolStatus.Matches(metadata?.int("match_count") ?: matches.size, null), false,
                items(matches.map { ToolItem(it.optString("path")) }, metadata?.int("match_count")))
        }
        "grep_search" -> {
            val matches = metadata?.optJSONArray("matches")?.objects().orEmpty().filter { it.optBoolean("is_match", true) }
            val status = metadata?.int("match_count")?.let { ToolStatus.Matches(it, metadata.int("file_count")) }
            if (matches.isEmpty()) ToolPreview(inputPreview, status, false, ToolBody.Code(message.trim()))
            else ToolPreview(inputPreview, status, false, items(matches.map {
                ToolItem("${it.optString("path")}:${it.optInt("line")}", it.optString("text").trim())
            }, metadata?.int("match_count")))
        }
        "web_search" -> {
            val results = metadata?.optJSONArray("results")?.objects()
                ?: (decode(message) as? JSONObject)?.optJSONArray("results")?.objects().orEmpty()
            if (results.isEmpty()) ToolPreview(inputPreview, null, false, ToolBody.Prose(message))
            else ToolPreview(inputPreview, ToolStatus.Results(metadata?.int("result_count") ?: results.size), false,
                items(results.map { ToolItem(it.optString("title").ifBlank { it.optString("url") }, domain(it.optString("url")), it.optString("url")) }))
        }
        "agent" -> ToolPreview(inputPreview, metadata?.text("status")?.let { ToolStatus.Agent(it) }, false,
            (metadata?.text("result_summary", "error") ?: message).takeIf(String::isNotBlank)?.let { ToolBody.Prose(it) })
        else -> {
            val body = when {
                envelope != null -> message.takeIf(String::isNotBlank)?.let { ToolBody.Prose(it) }
                    ?: metadata?.let { jsonFields(it) }?.takeIf { it.items.isNotEmpty() }
                else -> (decode(output) as? JSONObject)?.let { jsonFields(it) } ?: ToolBody.Code(output.trim())
            }
            ToolPreview(inputPreview, null, false, body)
        }
    }
}
