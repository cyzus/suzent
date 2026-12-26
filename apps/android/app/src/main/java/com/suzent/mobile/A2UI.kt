package com.suzent.mobile

import org.json.JSONArray
import org.json.JSONObject

/** An agent-rendered surface (desktop A2UI): a component tree shown in the chat. */
data class A2UISurface(
    val id: String, val title: String?, val component: A2UIComponent, val target: String?,
    val rev: Double?, val deferred: Boolean,
) {
    /** The title worth showing: older desktops sent a question form's internal id as its title. */
    val displayTitle: String? get() = title?.takeIf { it.isNotBlank() && it != id }

    /** One asking of a question form; the id alone repeats when the same form is asked again. */
    val asking: Pair<String, Double?> get() = id to rev

    companion object {
        /** A malformed surface degrades to an empty one instead of failing the message that carries it. */
        fun parse(json: JSONObject): A2UISurface = A2UISurface(
            json.optString("id"), json.opt("title") as? String,
            json.optJSONObject("component")?.let(A2UIComponent::parse) ?: A2UIComponent.Unknown(""),
            json.opt("target") as? String, (json.opt("rev") as? Number)?.toDouble(), json.optBoolean("deferred"),
        )
    }
}

data class A2UITableColumn(val key: String, val label: String)

data class A2UIFormField(
    val name: String, val label: String, val kind: String, val options: List<String>, val allowFreeText: Boolean,
    val required: Boolean, val default: Any?, val placeholder: String?,
)

data class A2UITabItem(val id: String?, val label: String, val children: List<A2UIComponent>)

data class A2UIChartSeries(val name: String, val values: List<Double>, val color: String?)

data class A2UITimelineItem(val title: String, val time: String?, val description: String?, val status: String?)

data class A2UIKeyValueItem(val label: String, val value: String, val hint: String?, val copyable: Boolean = false)

sealed interface A2UIComponent {
    val typeName: String

    data class Text(val content: String, val variant: String?, val markdown: Boolean) : A2UIComponent { override val typeName = "text" }
    data class Badge(val label: String, val color: String?) : A2UIComponent { override val typeName = "badge" }
    data class Button(val label: String, val action: String, val context: Map<String, Any?>, val variant: String?, val disabled: Boolean) : A2UIComponent { override val typeName = "button" }
    data class Table(
        val columns: List<A2UITableColumn>,
        val rows: List<Map<String, Any?>>,
        val sortable: Boolean = false,
        val searchable: Boolean = false,
    ) : A2UIComponent { override val typeName = "table" }
    data class Form(val fields: List<A2UIFormField>, val submitLabel: String?, val action: String, val paged: Boolean = false) : A2UIComponent { override val typeName = "form" }
    data class ListItems(val items: List<String>, val ordered: Boolean) : A2UIComponent { override val typeName = "list" }
    data class Progress(val value: Double, val label: String?) : A2UIComponent { override val typeName = "progress" }
    data object Divider : A2UIComponent { override val typeName = "divider" }
    data class Metric(
        val label: String,
        val value: String,
        val delta: String?,
        val trend: String?,
        val caption: String?,
        val sparkline: List<Double>,
    ) : A2UIComponent { override val typeName = "metric" }
    data class Chart(
        val chartType: String,
        val title: String?,
        val labels: List<String>,
        val series: List<A2UIChartSeries>,
        val unit: String?,
        val height: Double?,
    ) : A2UIComponent { override val typeName = "chart" }
    data class Callout(val title: String?, val content: String, val tone: String?, val markdown: Boolean) : A2UIComponent { override val typeName = "callout" }
    data class Timeline(val events: List<A2UITimelineItem>) : A2UIComponent { override val typeName = "timeline" }
    data class KeyValue(val entries: List<A2UIKeyValueItem>, val layout: String?) : A2UIComponent { override val typeName = "kv" }
    data class Image(val src: String, val alt: String, val caption: String?, val subtitle: String?, val aspect: String?) : A2UIComponent { override val typeName = "image" }
    data class Html(val html: String, val height: Double?) : A2UIComponent { override val typeName = "html" }
    data class Card(val title: String?, val children: List<A2UIComponent>) : A2UIComponent { override val typeName = "card" }
    data class Columns(val children: List<A2UIComponent>, val ratios: List<Double>) : A2UIComponent { override val typeName = "columns" }
    data class Stack(val children: List<A2UIComponent>, val gap: String?) : A2UIComponent { override val typeName = "stack" }
    data class Tabs(val tabs: List<A2UITabItem>, val defaultTab: String?) : A2UIComponent { override val typeName = "tabs" }
    data class Collapsible(val title: String, val summary: String?, val defaultOpen: Boolean, val children: List<A2UIComponent>) : A2UIComponent { override val typeName = "collapsible" }
    /** A component this app version does not know; it renders nothing rather than failing the whole surface. */
    data class Unknown(val type: String) : A2UIComponent { override val typeName = "unknown" }

    /** Every component in the tree, depth first, this one included. */
    val flattened: List<A2UIComponent>
        get() = when (this) {
            is Card -> listOf(this) + children.flatMap { it.flattened }
            is Columns -> listOf(this) + children.flatMap { it.flattened }
            is Stack -> listOf(this) + children.flatMap { it.flattened }
            is Tabs -> listOf(this) + tabs.flatMap { tab -> tab.children.flatMap { it.flattened } }
            is Collapsible -> listOf(this) + children.flatMap { it.flattened }
            else -> listOf(this)
        }

    companion object {
        fun parse(json: JSONObject): A2UIComponent = runCatching { parseStrict(json) }.getOrDefault(Unknown(""))

        private fun children(json: JSONObject): List<A2UIComponent> {
            val array = json.optJSONArray("children") ?: return emptyList()
            return (0 until array.length()).map { array.optJSONObject(it)?.let(::parse) ?: Unknown("") }
        }

        private fun strings(array: JSONArray?): List<String> =
            if (array == null) emptyList() else (0 until array.length()).map { jsonDisplay(array.opt(it)) }

        private fun parseStrict(json: JSONObject): A2UIComponent = when (val type = json.getString("type")) {
            "text" -> Text(json.optString("content"), json.opt("variant") as? String, json.optBoolean("markdown"))
            "badge" -> Badge(json.getString("label"), json.opt("color") as? String)
            "button" -> Button(json.getString("label"), json.getString("action"), jsonMap(json.optJSONObject("context")),
                json.opt("variant") as? String, json.optBoolean("disabled"))
            "table" -> {
                val columns = json.optJSONArray("columns") ?: JSONArray()
                val rows = json.optJSONArray("rows") ?: JSONArray()
                Table(
                    (0 until columns.length()).map { columns.getJSONObject(it).let { c -> A2UITableColumn(c.getString("key"), c.getString("label")) } },
                    (0 until rows.length()).map { jsonMap(rows.optJSONObject(it)) },
                    json.optBoolean("sortable"),
                    json.optBoolean("searchable"),
                )
            }
            "form" -> {
                val fields = json.optJSONArray("fields") ?: JSONArray()
                Form((0 until fields.length()).map { index ->
                    val field = fields.getJSONObject(index)
                    A2UIFormField(field.getString("name"), field.getString("label"), field.optString("type", "text"),
                        strings(field.optJSONArray("options")), field.optBoolean("allow_free_text"), field.optBoolean("required"),
                        field.opt("default")?.let(::jsonValue), field.opt("placeholder") as? String)
                }, json.opt("submit_label") as? String, json.optString("action", "submit"), json.optBoolean("paged"))
            }
            "list" -> ListItems(strings(json.optJSONArray("items")), json.optBoolean("ordered"))
            "progress" -> Progress(json.optDouble("value", 0.0), json.opt("label") as? String)
            "divider" -> Divider
            "metric" -> {
                val spark = json.optJSONArray("sparkline")?.let { a -> (0 until a.length()).map { a.optDouble(it, 0.0) } } ?: emptyList()
                Metric(
                    json.optString("label"),
                    jsonDisplay(json.opt("value")),
                    json.opt("delta") as? String,
                    json.opt("trend") as? String,
                    json.opt("caption") as? String,
                    spark,
                )
            }
            "chart" -> {
                val seriesArr = json.optJSONArray("series") ?: JSONArray()
                Chart(
                    json.optString("chart_type", "bar"),
                    json.opt("title") as? String,
                    strings(json.optJSONArray("labels")),
                    (0 until seriesArr.length()).mapNotNull { i ->
                        val s = seriesArr.optJSONObject(i) ?: return@mapNotNull null
                        val vals = s.optJSONArray("values")?.let { a -> (0 until a.length()).map { a.optDouble(it, 0.0) } } ?: emptyList()
                        A2UIChartSeries(s.optString("name"), vals, s.opt("color") as? String)
                    },
                    json.opt("unit") as? String,
                    (json.opt("height") as? Number)?.toDouble(),
                )
            }
            "callout" -> Callout(
                json.opt("title") as? String,
                json.optString("content"),
                json.opt("tone") as? String,
                json.optBoolean("markdown", true),
            )
            "timeline" -> {
                val arr = json.optJSONArray("events") ?: JSONArray()
                Timeline((0 until arr.length()).mapNotNull { i ->
                    val item = arr.optJSONObject(i) ?: return@mapNotNull null
                    A2UITimelineItem(
                        item.optString("title"),
                        item.opt("time") as? String,
                        item.opt("description") as? String,
                        item.opt("status") as? String,
                    )
                })
            }
            "kv" -> {
                val arr = json.optJSONArray("entries") ?: JSONArray()
                KeyValue(
                    (0 until arr.length()).mapNotNull { i ->
                        val item = arr.optJSONObject(i) ?: return@mapNotNull null
                        A2UIKeyValueItem(
                            item.optString("label"),
                            jsonDisplay(item.opt("value")),
                            item.opt("hint") as? String,
                            item.optBoolean("copyable"),
                        )
                    },
                    json.opt("layout") as? String,
                )
            }
            "image" -> Image(
                json.optString("src"),
                json.optString("alt"),
                json.opt("caption") as? String,
                json.opt("subtitle") as? String,
                json.opt("aspect") as? String,
            )
            "html" -> Html(json.optString("html"), (json.opt("height") as? Number)?.toDouble())
            "card" -> Card(json.opt("title") as? String, children(json))
            "columns" -> Columns(children(json), json.optJSONArray("ratios")?.let { r -> (0 until r.length()).map { r.optDouble(it, 1.0) } } ?: emptyList())
            "stack" -> Stack(children(json), json.opt("gap") as? String)
            "tabs" -> {
                val tabs = json.optJSONArray("tabs") ?: JSONArray()
                Tabs(
                    (0 until tabs.length()).mapNotNull { index ->
                        val tab = tabs.optJSONObject(index) ?: return@mapNotNull null
                        A2UITabItem(tab.opt("id") as? String, tab.getString("label"), children(tab))
                    },
                    json.opt("default_tab") as? String,
                )
            }
            "collapsible" -> Collapsible(
                json.optString("title"),
                json.opt("summary") as? String,
                json.optBoolean("default_open"),
                children(json),
            )
            else -> Unknown(type)
        }
    }
}

/** JSON as plain Kotlin values: maps, lists, strings, numbers, booleans and null. */
fun jsonValue(value: Any?): Any? = when (value) {
    null, JSONObject.NULL -> null
    is JSONObject -> jsonMap(value)
    is JSONArray -> (0 until value.length()).map { jsonValue(value.opt(it)) }
    else -> value
}

fun jsonMap(json: JSONObject?): Map<String, Any?> =
    json?.keys()?.asSequence()?.associateWith { jsonValue(json.opt(it)) } ?: emptyMap()

/** How a value reads in a table cell or a question answer. */
fun jsonDisplay(value: Any?): String = when (val plain = jsonValue(value)) {
    null -> ""
    is Double -> if (plain % 1.0 == 0.0 && kotlin.math.abs(plain) < 1e15) plain.toLong().toString() else plain.toString()
    is Float -> jsonDisplay(plain.toDouble())
    is List<*> -> plain.joinToString(", ") { jsonDisplay(it) }
    is Map<*, *> -> compactJson(plain)
    else -> plain.toString()
}

/** Sorted-key JSON without escaped slashes, so both apps and the fixtures agree byte for byte. */
fun compactJson(value: Any?): String = when (val plain = jsonValue(value)) {
    null -> "null"
    is String -> quoteJson(plain)
    is Boolean -> plain.toString()
    is Number -> jsonDisplay(plain.toDouble())
    is Map<*, *> -> plain.entries.sortedBy { it.key.toString() }.joinToString(",", "{", "}") { quoteJson(it.key.toString()) + ":" + compactJson(it.value) }
    is List<*> -> plain.joinToString(",", "[", "]") { compactJson(it) }
    else -> quoteJson(plain.toString())
}

private fun quoteJson(text: String): String = buildString {
    append('"')
    for (char in text) when {
        char == '"' -> append("\\\"")
        char == '\\' -> append("\\\\")
        char == '\n' -> append("\\n")
        char == '\r' -> append("\\r")
        char == '\t' -> append("\\t")
        char < ' ' -> append("\\u%04x".format(char.code))
        else -> append(char)
    }
    append('"')
}

/** What the agent reads when a button or form on an ordinary surface is used: the desktop's canvas message. */
fun canvasActionMessage(action: String, context: Map<String, Any?>, surfaceId: String): String {
    val rest = context.toMutableMap()
    val label = rest.remove("button_label")?.let(::jsonDisplay)
    if (surfaceId.isNotEmpty() && "surface_id" !in rest) rest["surface_id"] = surfaceId
    return buildString {
        append("[canvas: $action]")
        if (!label.isNullOrEmpty()) append(" \"$label\"")
        if (rest.isNotEmpty()) append(" ").append(compactJson(rest))
    }
}

/** Askings of question forms the user has written since, which are not offered again (desktop `isAnsweredQuestion`). */
fun answeredQuestions(messages: List<ChatMessage>): Set<Pair<String, Double?>> {
    val lastUser = messages.indexOfLast { it.role == "user" }
    if (lastUser < 0) return emptySet()
    return messages.take(lastUser).flatMap { it.parts }.mapNotNull { part ->
        part.surface?.takeIf { (it.component as? A2UIComponent.Form)?.action == "submit_question" }?.asking
    }.toSet()
}

/**
 * A question form that did not hold the turn open is answered as the user's next message. A question left
 * blank says so with [skipped], so it cannot be mistaken for a lost answer.
 */
fun questionAnswerText(context: Map<String, Any?>, skipped: String): String {
    context["button_label"]?.let(::jsonDisplay)?.trim()?.takeIf { it.isNotEmpty() }?.let { return it }
    return context.filterKeys { it != "button_label" && it != "surface_id" }.toSortedMap()
        .entries.joinToString("\n") { "${it.key}: ${jsonDisplay(it.value).trim().ifEmpty { skipped }}" }
}

/** What a blocked ask_question receives: the form values, or the pressed button's label as `answer`. */
fun deferredAnswer(context: Map<String, Any?>): Map<String, Any?> {
    val answer = context.toMutableMap()
    answer.remove("button_label")?.let { answer["answer"] = it }
    return answer
}

private val canvasActionPattern = Regex("""^\[canvas: ([^\]]+)\](?: "([^"]*)")?""")

/** The label of a user message that came from a surface action, or null for an ordinary message. */
fun canvasActionLabel(text: String): String? {
    val match = canvasActionPattern.find(text) ?: return null
    return match.groupValues[2].ifEmpty { match.groupValues[1] }
}

const val surfaceHtmlCsp = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'; object-src 'none'"

/**
 * Agent HTML written for a desktop iframe, made to fit a phone reply: strict CSP blocking silent network
 * exfiltration, Suzent design tokens, a phone viewport, standards mode, and the desktop's auto-size shim.
 * It reports `{kind: "height"}` as content grows (fonts, images, script output) and forwards
 * `postMessage({type: "a2ui:action"})` as `{kind: "action"}`. Phones always size to content: a fixed
 * height would need scrolling inside the page, which the chat's own scroll takes over.
 */
fun surfaceHtmlDocument(html: String): String {
    val doctype = Regex("""^\s*<!doctype[^>]*>""", RegexOption.IGNORE_CASE).find(html)
    var head = "<meta http-equiv=\"Content-Security-Policy\" content=\"$surfaceHtmlCsp\">"
    if (!Regex("""<meta[^>]+name=["']?viewport""", RegexOption.IGNORE_CASE).containsMatchIn(html))
        head += "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
    // Phone defaults come before the agent's markup and match nothing more specific than a bare tag, so any style
    // the agent wrote wins. They go after the agent's doctype, which has to stay first.
    head += surfaceHtmlBaseStyle
    if (!Regex("""<style|<link[^>]+stylesheet""", RegexOption.IGNORE_CASE).containsMatchIn(html)) head += surfaceHtmlControlStyle
    val document = if (doctype != null) html.substring(0, doctype.range.last + 1) + head + html.substring(doctype.range.last + 1)
        else "<!DOCTYPE html>\n$head$html"
    return document + "\n" + surfaceHtmlShim
}

/** Every page on a phone: Suzent design tokens, the system font, and pictures that fit. */
private const val surfaceHtmlBaseStyle = "<style>:root{color-scheme:light dark;--suzent-bg:#fafafa;--suzent-surface:#ffffff;--suzent-surface-subtle:#f5f5f5;--suzent-fg:#18181b;--suzent-fg-muted:#52525b;--suzent-border:#d4d4d8;--suzent-border-subtle:#e5e5e5;--suzent-accent:#18181b;--suzent-accent-fg:#ffffff;--suzent-success:#15803d;--suzent-warning:#a16207;--suzent-error:#b91c1c;--suzent-info:#1d4ed8;--suzent-font-sans:-apple-system,system-ui,Roboto,sans-serif;--suzent-font-mono:ui-monospace,SFMono-Regular,Menlo,monospace;--suzent-radius:6px}@media (prefers-color-scheme:dark){:root{--suzent-bg:#18181b;--suzent-surface:#27272a;--suzent-surface-subtle:#1f1f23;--suzent-fg:#f4f4f5;--suzent-fg-muted:#a1a1aa;--suzent-border:#3f3f46;--suzent-border-subtle:#27272a;--suzent-accent:#f4f4f5;--suzent-accent-fg:#18181b;--suzent-success:#86efac;--suzent-warning:#fde047;--suzent-error:#fca5a5;--suzent-info:#93c5fd}}:where(body){margin:0;font:15px/1.45 var(--suzent-font-sans);color:var(--suzent-fg);-webkit-text-size-adjust:100%}:where(img,svg,video,canvas){max-width:100%;height:auto}:where(body){accent-color:var(--suzent-accent)}</style>"

/**
 * What unstyled controls look like on a phone: soft gray controls and a dark submit button, as the native cards draw
 * them. Only for a page with no styles of its own: it would otherwise round corners the page drew square, and only
 * where the page filled them in.
 */
private const val surfaceHtmlControlStyle = "<style>:where(button,input,select,textarea){font:inherit;color:inherit}:where(button){min-height:44px;padding:0 16px;border:0;border-radius:10px;background:rgba(127,127,127,.14);font-weight:600}:where(button[type=submit],button.primary){background:#18181b;color:#fff}@media (prefers-color-scheme:dark){:where(button[type=submit],button.primary){background:#f4f4f5;color:#18181b}}:where(button:active){opacity:.75}:where(input,select,textarea){padding:10px 12px;border:0;border-radius:10px;background:rgba(127,127,127,.1)}:where(table){border-collapse:collapse}:where(th,td){padding:6px 8px;border-bottom:1px solid rgba(127,127,127,.2);text-align:left}:where(th){font-weight:600}:where(a){color:#0066ff}@media (prefers-color-scheme:dark){:where(a){color:#5c9dff}}</style>"

private val surfaceHtmlShim = """
<style>html, body { height: auto !important; min-height: 0 !important; }</style>
<script>
(function () {
  function post(body) {
    var text = JSON.stringify(body);
    if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.surface) window.webkit.messageHandlers.surface.postMessage(text);
    else if (window.SuzentSurface) window.SuzentSurface.post(text);
  }
  window.addEventListener('message', function (event) {
    var data = event.data;
    if (data && data.type === 'a2ui:action' && typeof data.action === 'string') post({ kind: 'action', action: data.action, context: data.context || {} });
  });
  var pending = false;
  var previous = 0;
  function measure() {
    pending = false;
    var body = document.body;
    if (!body || !document.documentElement.clientWidth) return;
    var style = getComputedStyle(body);
    var height = Math.ceil(Math.max(body.scrollHeight, body.getBoundingClientRect().height) + (parseFloat(style.marginTop) || 0) + (parseFloat(style.marginBottom) || 0));
    if (height > 0 && height !== previous) { previous = height; post({ kind: 'height', height: height }); }
  }
  function schedule() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(measure);
  }
  window.addEventListener('load', schedule);
  window.addEventListener('resize', schedule);
  document.addEventListener('load', schedule, true);
  if (window.ResizeObserver) {
    var observer = new ResizeObserver(schedule);
    observer.observe(document.documentElement);
    observer.observe(document.body);
  }
  new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true, attributes: true, characterData: true });
  if (document.fonts) document.fonts.ready.then(schedule);
  schedule();
})();
</script>
""".trimIndent()
