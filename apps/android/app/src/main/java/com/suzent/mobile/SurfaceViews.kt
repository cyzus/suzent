package com.suzent.mobile

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.ui.graphics.graphicsLayer
import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import java.io.ByteArrayInputStream
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.offset
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.clickable
import androidx.compose.material3.Icon
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import org.json.JSONObject
import java.util.Locale

/** How surfaces in the transcript act; provided once by the conversation so every reply shares it. */
/** [act] reports through its last argument whether the action was delivered. */
class SurfaceHandler(val interactive: (A2UISurface) -> Boolean, val answered: (A2UISurface) -> Boolean,
                     val act: (A2UISurface, String, Map<String, Any?>, (Boolean) -> Unit) -> Unit)

val LocalSurfaceHandler = compositionLocalOf<SurfaceHandler?> { null }

@Composable
fun ProvideSurfaceHandler(handler: SurfaceHandler, content: @Composable () -> Unit) =
    CompositionLocalProvider(LocalSurfaceHandler provides handler, content = content)

/** Runs a surface action; the callback says whether it was delivered. */
typealias SurfaceAct = (String, Map<String, Any?>, (Boolean) -> Unit) -> Unit

/** Corners shared by every framed part of a canvas, matching the composer. */
private val surfaceShape = RoundedCornerShape(8.dp)
private val fieldShape = RoundedCornerShape(10.dp)

/** An agent-rendered surface inside a reply: a card on its own fill with a hairline frame, like a rich message. */
@Composable
fun SurfaceBlock(surface: A2UISurface) {
    val handler = LocalSurfaceHandler.current
    val interactive = handler?.interactive?.invoke(surface) ?: false
    val act: SurfaceAct = { action, context, done -> handler?.act?.invoke(surface, action, context, done) ?: done(false) }
    val frame = RoundedCornerShape(MobileRadius.media)
    val title = surface.displayTitle
    val form = surface.component as? A2UIComponent.Form
    if (form != null && handler?.answered?.invoke(surface) == true) return AnsweredQuestion(title, form)
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface, frame).border(1.dp, suzentLine, frame).padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        title?.let {
            Text(it, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
        }
        SurfaceComponent(surface.component, interactive, act, root = true, titled = title != null)
    }
}

/** A question form the user has replied to: one line saying so, opening to what it asked. The reply itself follows in the chat. */
@Composable
private fun AnsweredQuestion(title: String?, form: A2UIComponent.Form) {
    var open by rememberSaveable { mutableStateOf(false) }
    val frame = RoundedCornerShape(MobileRadius.media)
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Column(Modifier.fillMaxWidth().clip(frame).background(MaterialTheme.colorScheme.surface).border(1.dp, suzentLine, frame)) {
        Row(Modifier.fillMaxWidth().clickable(role = Role.Button) { open = !open }.heightIn(min = 44.dp).padding(horizontal = 14.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(title ?: form.fields.firstOrNull()?.label.orEmpty(), Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium,
                maxLines = if (open) Int.MAX_VALUE else 1, overflow = TextOverflow.Ellipsis)
            Text(stringResource(R.string.surface_answered), fontSize = PresentationTokens.typeLabel.sp, color = muted)
            Icon(painterResource(R.drawable.ic_chevron_down), contentDescription = null, tint = muted,
                modifier = Modifier.size(14.dp).rotate(if (open) 180f else 0f))
        }
        if (open) Column(Modifier.fillMaxWidth().padding(start = 14.dp, end = 14.dp, bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            form.fields.forEach { field ->
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(field.label, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
                    field.options.forEach { Text("• $it", fontSize = PresentationTokens.typeLabel.sp, color = muted) }
                }
            }
        }
    }
}

@Composable
private fun SurfaceComponent(component: A2UIComponent, interactive: Boolean, act: SurfaceAct, root: Boolean = false, titled: Boolean = false) {
    when (component) {
        is A2UIComponent.Text -> if (component.markdown) MarkdownText(component.content) else SurfaceText(component)
        is A2UIComponent.Badge -> SurfaceBadge(component)
        is A2UIComponent.Button -> SurfaceButton(component.label, onClick = { act(component.action, component.context + ("button_label" to component.label)) {} },
            prominent = component.variant == null || component.variant == "primary", destructive = component.variant == "danger",
            enabled = interactive && !component.disabled)
        is A2UIComponent.Table -> SurfaceTable(component)
        is A2UIComponent.Form -> if (component.paged && component.fields.isNotEmpty())
            SurfaceQuestion(component, interactive) { payload, done -> act(component.action, payload, done) }
        else SurfaceForm(component, interactive) { payload, done -> act(component.action, payload, done) }
        is A2UIComponent.ListItems -> Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            component.items.forEachIndexed { index, item ->
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(if (component.ordered) "${index + 1}." else "•", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(item, fontSize = PresentationTokens.typeChat.sp)
                }
            }
        }
        is A2UIComponent.Progress -> SurfaceProgress(component)
        A2UIComponent.Divider -> HorizontalDivider(color = suzentRowDivider)
        is A2UIComponent.Metric -> SurfaceMetric(component)
        is A2UIComponent.Chart -> SurfaceChart(component)
        is A2UIComponent.Callout -> SurfaceCallout(component)
        is A2UIComponent.Timeline -> SurfaceTimeline(component)
        is A2UIComponent.KeyValue -> SurfaceKeyValue(component)
        is A2UIComponent.Image -> SurfaceImage(component)
        is A2UIComponent.Html -> SurfaceHtml(component, interactive, act)
        is A2UIComponent.Card -> Column(Modifier.fillMaxWidth()
            .then(if (root) Modifier else Modifier.border(1.dp, suzentLine, surfaceShape).padding(PresentationTokens.spaceMedium.dp)),
            verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
            // Under the surface's own title, a top-level card's title reads as its subtitle.
            component.title?.takeIf { it.isNotBlank() }?.let {
                if (root && titled) Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                else Text(it, fontWeight = FontWeight.Bold, fontSize = PresentationTokens.typeControl.sp)
            }
            component.children.forEach { SurfaceComponent(it, interactive, act) }
        }
        is A2UIComponent.Columns -> SurfaceColumns(component, interactive, act)
        is A2UIComponent.Stack -> Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(when (component.gap) {
            "sm" -> 6.dp; "lg" -> 20.dp; else -> PresentationTokens.spaceMedium.dp
        })) { component.children.forEach { SurfaceComponent(it, interactive, act) } }
        is A2UIComponent.Tabs -> SurfaceTabs(component, interactive, act)
        is A2UIComponent.Collapsible -> SurfaceCollapsible(component, interactive, act)
        is A2UIComponent.Unknown -> Unit
    }
}

@Composable
private fun SurfaceText(text: A2UIComponent.Text) = when (text.variant) {
    "heading" -> Text(text.content, fontSize = PresentationTokens.typeSection.sp, fontWeight = FontWeight.Bold)
    "subheading" -> Text(text.content, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    "caption" -> Text(text.content, fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    "code" -> Box(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.onSurface.copy(alpha = .05f), RoundedCornerShape(6.dp)).horizontalScroll(rememberScrollState()).padding(10.dp)) {
        Text(text.content, fontFamily = FontFamily.Monospace, fontSize = PresentationTokens.typeCaption.sp)
    }
    else -> Text(text.content, fontSize = PresentationTokens.typeChat.sp)
}

@Composable
private fun SurfaceBadge(badge: A2UIComponent.Badge) {
    // A soft tint with the same hue's dark ink, so a status reads without shouting over the card.
    val dark = androidx.compose.foundation.isSystemInDarkTheme()
    fun tone(light: Long, night: Long) = Color(if (dark) night else light)
    val (fill, ink) = when (badge.color) {
        "success" -> tone(0xFFEAF3DE, 0xFF1F3310) to tone(0xFF3B6D11, 0xFFA6D46E)
        "warning" -> tone(0xFFFAEEDA, 0xFF3A2A0A) to tone(0xFF854F0B, 0xFFF2C46D)
        "error" -> tone(0xFFFCEBEB, 0xFF3D1515) to tone(0xFFA32D2D, 0xFFF09595)
        "info" -> tone(0xFFE6F1FB, 0xFF0E2A45) to tone(0xFF185FA5, 0xFF85B7EB)
        else -> suzentSelection to MaterialTheme.colorScheme.onSurface
    }
    Text(badge.label, Modifier.background(fill, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.badge)).padding(horizontal = 6.dp, vertical = 1.dp),
        color = ink, fontSize = PresentationTokens.typeLabel.sp, fontWeight = FontWeight.SemiBold)
}

@Composable
private fun SurfaceProgress(progress: A2UIComponent.Progress) {
    val clamped = progress.value.coerceIn(0.0, 100.0)
    val percent = "${Math.round(clamped)}%"
    Column(Modifier.fillMaxWidth().clearAndSetSemantics { contentDescription = listOfNotNull(progress.label, percent).joinToString(", ") },
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row {
            Text(progress.label ?: "", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
            Text(percent, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Row(Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)).background(suzentSelection)) {
            if (clamped > 0) Box(Modifier.weight(clamped.toFloat()).fillMaxHeight().background(MaterialTheme.colorScheme.onSurface))
            if (clamped < 100) Box(Modifier.weight((100 - clamped).toFloat()).fillMaxHeight())
        }
    }
}

private fun parseSortableNumber(raw: String): Double? {
    val cleaned = raw.trim().replace(",", "").trim('$', '€', '£', '¥', '+', '%', ' ')
    return cleaned.toDoubleOrNull()?.takeIf { it.isFinite() }
}

private fun compareTableCells(a: String, b: String): Int {
    val na = parseSortableNumber(a)
    val nb = parseSortableNumber(b)
    if (na != null && nb != null) return na.compareTo(nb)
    return a.lowercase(Locale.getDefault()).compareTo(b.lowercase(Locale.getDefault()))
}

/** Tables scroll sideways rather than squeezing columns to a phone's width; optional local search and sort. */
@Composable
private fun SurfaceTable(table: A2UIComponent.Table) {
    var query by remember(table) { mutableStateOf("") }
    var sortKey by remember(table) { mutableStateOf<String?>(null) }
    var sortAsc by remember(table) { mutableStateOf(true) }

    fun toggleSort(key: String) {
        if (!table.sortable) return
        when {
            sortKey != key -> { sortKey = key; sortAsc = true }
            sortAsc -> sortAsc = false
            else -> sortKey = null
        }
    }

    val trimmed = query.trim().lowercase(Locale.getDefault())
    val filteredRows = remember(table.rows, table.columns, table.searchable, trimmed) {
        if (table.searchable && trimmed.isNotEmpty()) {
            table.rows.filter { row -> table.columns.any { jsonDisplay(row[it.key]).lowercase(Locale.getDefault()).contains(trimmed) } }
        } else table.rows
    }
    val displayRows = remember(filteredRows, table.sortable, sortKey, sortAsc) {
        val key = sortKey
        if (!table.sortable || key == null) filteredRows
        else filteredRows.withIndex().sortedWith { lhs, rhs ->
            val a = jsonDisplay(lhs.value[key]).trim()
            val b = jsonDisplay(rhs.value[key]).trim()
            when {
                a.isEmpty() && b.isEmpty() -> lhs.index.compareTo(rhs.index)
                a.isEmpty() -> 1
                b.isEmpty() -> -1
                else -> {
                    val cmp = compareTableCells(a, b)
                    if (cmp != 0) (if (sortAsc) cmp else -cmp) else lhs.index.compareTo(rhs.index)
                }
            }
        }.map { it.value }
    }

    val measurer = androidx.compose.ui.text.rememberTextMeasurer()
    val density = androidx.compose.ui.platform.LocalDensity.current
    val body = MaterialTheme.typography.bodyMedium
    val header = body.copy(fontWeight = FontWeight.Bold)
    val cells = displayRows.map { row -> table.columns.map { jsonDisplay(row[it.key]) } }
    val widths = table.columns.mapIndexed { index, column ->
        val widest = (listOf(measurer.measure(column.label + if (table.sortable) " ↑" else "", header).size.width) +
            cells.map { measurer.measure(it[index], body).size.width }).max()
        (with(density) { widest.toDp() } + 20.dp).coerceIn(72.dp, 260.dp)
    }

    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (table.searchable) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Box(Modifier.weight(1f)) {
                    SurfaceInput(query, { query = it }, "Filter rows…", enabled = true)
                }
                Text("${displayRows.size}/${table.rows.size}", fontFamily = FontFamily.Monospace,
                    fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        if (table.sortable && table.columns.size in 2..3) {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                table.columns.forEach { col ->
                    val active = sortKey == col.key
                    val suffix = if (!active) "" else if (sortAsc) " ↑" else " ↓"
                    Text(col.label + suffix,
                        Modifier.clip(RoundedCornerShape(999.dp))
                            .background(if (active) MaterialTheme.colorScheme.onSurface else suzentSelection)
                            .clickable { toggleSort(col.key) }
                            .padding(horizontal = 10.dp, vertical = 4.dp),
                        color = if (active) MaterialTheme.colorScheme.surface else MaterialTheme.colorScheme.onSurface,
                        fontSize = PresentationTokens.typeCaption.sp,
                        fontWeight = if (active) FontWeight.SemiBold else FontWeight.Normal)
                }
            }
        }
        if (cells.isEmpty()) {
            Text(if (table.rows.isEmpty()) "No data" else "No matching rows",
                fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(vertical = 8.dp))
            return@Column
        }
        // Up to three columns read better on a phone as one line per row: lead value, main text, a muted detail.
        if (table.columns.size in 2..3) {
            val muted = MaterialTheme.colorScheme.onSurfaceVariant
            Column(Modifier.fillMaxWidth()) {
                Text(table.columns.joinToString(" · ") { it.label }, fontSize = PresentationTokens.typeLabel.sp, color = muted, modifier = Modifier.padding(bottom = 4.dp))
                cells.forEach { row ->
                    HorizontalDivider(color = suzentRowDivider)
                    Row(Modifier.fillMaxWidth().heightIn(min = 40.dp).padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        // Every cell gets a share of the width, so a long outer value wraps instead of hiding the middle one.
                        Text(row[0], Modifier.weight(.35f, fill = false), fontFamily = FontFamily.Monospace, fontSize = PresentationTokens.typeLabel.sp)
                        Text(row[1], Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                        row.getOrNull(2)?.let { Text(it, Modifier.weight(.3f, fill = false), fontSize = PresentationTokens.typeLabel.sp, color = muted) }
                    }
                }
            }
            return@Column
        }
        Column(Modifier.horizontalScroll(rememberScrollState())) {
            HorizontalDivider(Modifier.width(widths.fold(0.dp) { sum, width -> sum + width }), thickness = 2.dp, color = MaterialTheme.colorScheme.outline)
            Row {
                table.columns.forEachIndexed { index, column ->
                    val suffix = if (!table.sortable || sortKey != column.key) "" else if (sortAsc) " ↑" else " ↓"
                    val mod = if (table.sortable) Modifier.clickable { toggleSort(column.key) } else Modifier
                    Box(mod) { TableCell(column.label + suffix, widths[index], bold = true) }
                }
            }
            cells.forEach { row ->
                HorizontalDivider(Modifier.width(widths.fold(0.dp) { sum, width -> sum + width }), color = suzentRowDivider)
                Row { row.forEachIndexed { index, text -> TableCell(text, widths[index]) } }
            }
        }
    }
}

/** Client-side tabbed panel that switches locally without triggering a new model turn. */
@Composable
private fun SurfaceTabs(tabsComponent: A2UIComponent.Tabs, interactive: Boolean, act: SurfaceAct) {
    val tabs = tabsComponent.tabs
    if (tabs.isEmpty()) return
    val initialIndex = remember(tabsComponent) {
        val target = tabsComponent.defaultTab?.trim().orEmpty()
        when {
            target.isEmpty() -> 0
            else -> tabs.indexOfFirst { it.id == target }
                .takeIf { it >= 0 }
                ?: tabs.indexOfFirst { it.label.equals(target, ignoreCase = true) }.takeIf { it >= 0 }
                ?: 0
        }
    }
    var selectedIndex by rememberSaveable(tabsComponent.hashCode()) { mutableStateOf(initialIndex) }
    val safeIndex = selectedIndex.coerceIn(0, tabs.lastIndex)

    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
        Row(Modifier.horizontalScroll(rememberScrollState())
            .clip(surfaceShape).background(suzentSelection).padding(3.dp),
            horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            tabs.forEachIndexed { index, tab ->
                val selected = index == safeIndex
                Text(tab.label,
                    Modifier.clip(RoundedCornerShape(6.dp))
                        .background(if (selected) MaterialTheme.colorScheme.surface else Color.Transparent)
                        .clickable { selectedIndex = index }
                        .padding(horizontal = 12.dp, vertical = 6.dp),
                    color = if (selected) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant,
                    fontSize = PresentationTokens.typeLabel.sp,
                    fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium)
            }
        }
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
            tabs[safeIndex].children.forEach { SurfaceComponent(it, interactive, act) }
        }
    }
}

/** Expandable disclosure section for progressive detail without leaving the surface. */
@Composable
private fun SurfaceCollapsible(collapsible: A2UIComponent.Collapsible, interactive: Boolean, act: SurfaceAct) {
    var open by rememberSaveable(collapsible.title, collapsible.defaultOpen) { mutableStateOf(collapsible.defaultOpen) }
    Column(Modifier.fillMaxWidth().border(1.dp, suzentLine, surfaceShape).clip(surfaceShape)) {
        Row(Modifier.fillMaxWidth().clickable { open = !open }.padding(horizontal = 12.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(if (open) "▾" else "▸", color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = PresentationTokens.typeLabel.sp)
            Text(collapsible.title, fontWeight = FontWeight.SemiBold, fontSize = PresentationTokens.typeControl.sp,
                modifier = Modifier.weight(1f), maxLines = 2, overflow = TextOverflow.Ellipsis)
            collapsible.summary?.takeIf { it.isNotBlank() }?.let {
                Text(it, fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        if (open) {
            HorizontalDivider(color = suzentRowDivider)
            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
                collapsible.children.forEach { SurfaceComponent(it, interactive, act) }
            }
        }
    }
}

@Composable
private fun TableCell(text: String, width: androidx.compose.ui.unit.Dp, bold: Boolean = false) {
    Text(text, Modifier.width(width).padding(horizontal = 10.dp, vertical = 8.dp),
        fontWeight = if (bold) FontWeight.Bold else FontWeight.Normal, style = MaterialTheme.typography.bodyMedium)
}

/** Side by side when each column gets a usable width, stacked on narrow phones. */
@Composable
private fun SurfaceColumns(columns: A2UIComponent.Columns, interactive: Boolean, act: SurfaceAct) {
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val count = columns.children.size.coerceAtLeast(1)
        val weights = columns.children.indices.map { columns.ratios.getOrNull(it)?.takeIf { r -> r > 0 }?.toFloat() ?: 1f }
        val spacing = PresentationTokens.spaceMedium.dp
        val narrowest = (maxWidth - spacing * (count - 1)) * (weights.minOrNull() ?: 1f) / weights.sum().coerceAtLeast(1f)
        val actions = columns.children.all { it is A2UIComponent.Button }
        fun primary(child: A2UIComponent) = (child as A2UIComponent.Button).let { it.variant == null || it.variant == "primary" }
        // Two actions share a row, the main one last, where the thumb lands; more stack, main action first.
        if (actions && columns.children.size == 2) Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            columns.children.sortedBy { primary(it) }.forEach { Box(Modifier.weight(1f)) { SurfaceComponent(it, interactive, act) } }
        } else if (actions) Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            columns.children.sortedBy { (it as A2UIComponent.Button).let { b -> b.variant != null && b.variant != "primary" } }
                .forEach { SurfaceComponent(it, interactive, act) }
        } else if (narrowest >= 140.dp) Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(spacing)) {
            columns.children.forEachIndexed { index, child -> Box(Modifier.weight(weights[index])) { SurfaceComponent(child, interactive, act) } }
        } else Column(verticalArrangement = Arrangement.spacedBy(spacing)) {
            columns.children.forEach { SurfaceComponent(it, interactive, act) }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SurfaceForm(form: A2UIComponent.Form, interactive: Boolean, submit: (Map<String, Any?>, (Boolean) -> Unit) -> Unit) {
    val values = remember(form) { mutableStateMapOf<String, Any?>().apply { form.fields.forEach { f -> f.default?.let { put(f.name, it) } } } }
    val otherText = remember(form) { mutableStateMapOf<String, String>() }
    var submitted by rememberSaveable(form) { mutableStateOf(false) }
    var picking by remember { mutableStateOf<A2UIFormField?>(null) }
    val enabled = interactive && !submitted

    fun payload(): Map<String, Any?> = formPayload(form.fields, values, otherText)
    val complete = form.fields.filter { it.required }.all { field ->
        when (val value = payload()[field.name]) {
            is String -> value.isNotBlank()
            is List<*> -> value.isNotEmpty()
            null -> false
            else -> true
        }
    }

    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
        form.fields.forEach { field ->
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                // A checkbox carries its label on the switch row itself.
                if (field.kind != "checkbox") Row {
                    Text(field.label, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyMedium)
                    if (field.required) Text("*", color = MaterialTheme.colorScheme.error, modifier = Modifier.clearAndSetSemantics {})
                }
                when (field.kind) {
                    "checkbox" -> {
                        val checked = values[field.name] == true
                        Row(Modifier.fillMaxWidth().toggleable(checked, enabled, Role.Switch) { values[field.name] = it }.heightIn(min = 44.dp),
                            verticalAlignment = Alignment.CenterVertically) {
                            Text(field.label, Modifier.weight(1f), fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyMedium)
                            Switch(checked = checked, onCheckedChange = null, enabled = enabled)
                        }
                    }
                    "select" -> {
                        SurfaceSelect(jsonDisplay(values[field.name]).ifEmpty { field.placeholder ?: stringResource(R.string.surface_choose) },
                            onClick = { picking = field }, enabled = enabled)
                        if (field.allowFreeText) SurfaceInput(otherText[field.name] ?: "", { otherText[field.name] = it },
                            stringResource(R.string.surface_free_text), enabled)
                    }
                    "multiselect" -> {
                        val chosen = (values[field.name] as? List<*>)?.map { jsonDisplay(it) }?.toSet() ?: emptySet()
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            field.options.forEach { option ->
                                val on = option in chosen
                                Text(option, Modifier.clip(surfaceShape).background(if (on) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.background)
                                    .toggleable(on, enabled, Role.Checkbox) {
                                        val next = if (on) chosen - option else chosen + option
                                        values[field.name] = field.options.filter { it in next }
                                    }.padding(horizontal = 10.dp, vertical = 8.dp),
                                    color = if (on) MaterialTheme.colorScheme.background else MaterialTheme.colorScheme.onSurface,
                                    fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal, style = MaterialTheme.typography.bodyMedium)
                            }
                        }
                        if (field.allowFreeText) SurfaceInput(otherText[field.name] ?: "", { otherText[field.name] = it },
                            stringResource(R.string.surface_free_text), enabled)
                    }
                    "number" -> SurfaceInput(jsonDisplay(values[field.name]), { values[field.name] = it }, field.placeholder ?: "", enabled,
                        KeyboardOptions(keyboardType = KeyboardType.Decimal))
                    "textarea" -> SurfaceInput(jsonDisplay(values[field.name]), { values[field.name] = it }, field.placeholder ?: "", enabled, multiline = true)
                    else -> SurfaceInput(jsonDisplay(values[field.name]), { values[field.name] = it }, field.placeholder ?: "", enabled)
                }
            }
        }
        // Locked while sending so a double tap cannot answer twice; a failed send unlocks it to retry.
        SurfaceButton(form.submitLabel ?: stringResource(R.string.surface_submit), onClick = { submitted = true; submit(payload()) { ok -> if (!ok) submitted = false } },
            prominent = true, enabled = enabled && complete)
    }
    picking?.let { field ->
        SuzentSelectionPanel(field.label, field.options.map { it to it }, jsonDisplay(values[field.name]), dismiss = { picking = null }) {
            values[field.name] = it; otherText.remove(field.name); picking = null
        }
    }
}

@Composable
private fun SurfaceInput(value: String, onValueChange: (String) -> Unit, placeholder: String, enabled: Boolean,
                         keyboard: KeyboardOptions = KeyboardOptions.Default, multiline: Boolean = false) {
    androidx.compose.foundation.text.BasicTextField(value, onValueChange, enabled = enabled, singleLine = !multiline,
        minLines = if (multiline) 3 else 1, maxLines = if (multiline) 6 else 1, keyboardOptions = keyboard,
        textStyle = MaterialTheme.typography.bodyMedium.copy(color = MaterialTheme.colorScheme.onSurface),
        cursorBrush = androidx.compose.ui.graphics.SolidColor(MaterialTheme.colorScheme.onSurface),
        modifier = Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background, fieldShape).heightIn(min = 44.dp)
            .padding(horizontal = 12.dp, vertical = 11.dp),
        decorationBox = { input -> Box { if (value.isEmpty()) Text(placeholder, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium); input() } })
}

/**
 * What the agent receives: each field by name. Typed free text replaces a select's choice and joins a
 * multiselect's choices, as on the desktop; number fields are converted only now, so editing keeps "1.".
 */
private fun formPayload(fields: List<A2UIFormField>, values: Map<String, Any?>, otherText: Map<String, String>): Map<String, Any?> =
    fields.associate { field ->
        val typed = otherText[field.name]?.trim().orEmpty()
        val value = values[field.name]
        field.name to when {
            field.kind == "number" && value is String -> value.replace(',', '.').toDoubleOrNull() ?: value
            field.kind == "multiselect" && typed.isNotEmpty() -> ((value as? List<*>) ?: emptyList<Any?>()) + typed
            field.kind == "select" && typed.isNotEmpty() -> typed
            value != null -> value
            field.kind == "checkbox" -> false
            field.kind == "multiselect" -> emptyList<String>()
            else -> ""
        }
    }

/** One dark main action per card; other actions sit on a soft gray fill, and [quiet] ones are plain text. */
@Composable
private fun SurfaceButton(label: String, onClick: () -> Unit, prominent: Boolean, destructive: Boolean = false, enabled: Boolean = true,
                          quiet: Boolean = false) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val main = prominent && !destructive
    val fill = when {
        main -> MaterialTheme.colorScheme.onSurface
        quiet -> Color.Transparent
        else -> suzentSelection
    }
    val ink = when {
        main -> MaterialTheme.colorScheme.background
        destructive -> MaterialTheme.colorScheme.error
        quiet -> MaterialTheme.colorScheme.onSurfaceVariant
        else -> MaterialTheme.colorScheme.onSurface
    }
    Box(Modifier.fillMaxWidth().heightIn(min = 44.dp).alpha(if (!enabled) DisabledAlpha else if (pressed) .75f else 1f)
        .clip(fieldShape).background(fill)
        .clickable(interaction, null, enabled = enabled, role = Role.Button, onClick = onClick).padding(horizontal = 12.dp, vertical = 8.dp),
        contentAlignment = Alignment.Center) {
        Text(label, color = ink, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold,
            maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/**
 * ask_question's form, as on the desktop: one question at a time, its choices as rows to tap, with a row
 * that opens for an answer of the user's own.
 */
@Composable
private fun SurfaceQuestion(form: A2UIComponent.Form, interactive: Boolean, submit: (Map<String, Any?>, (Boolean) -> Unit) -> Unit) {
    val values = remember(form) { mutableStateMapOf<String, Any?>().apply { form.fields.forEach { f -> f.default?.let { put(f.name, it) } } } }
    val otherText = remember(form) { mutableStateMapOf<String, String>() }
    var page by rememberSaveable(form) { mutableStateOf(0) }
    var writing by remember(form) { mutableStateOf<String?>(null) }
    var submitted by rememberSaveable(form) { mutableStateOf(false) }
    val enabled = interactive && !submitted
    val field = form.fields[page.coerceAtMost(form.fields.lastIndex)]
    val last = page >= form.fields.lastIndex
    val focus = remember { androidx.compose.ui.focus.FocusRequester() }

    fun answered(field: A2UIFormField): Boolean = otherText[field.name].orEmpty().isNotBlank() || when (val value = values[field.name]) {
        is String -> value.isNotBlank()
        is List<*> -> value.isNotEmpty()
        null -> false
        else -> true
    }
    fun move(to: Int) { writing = null; page = to }
    fun advance() {
        if (!last) return move(page + 1)
        // Locked while sending so a double tap cannot answer twice; a failed send unlocks it to retry.
        submitted = true
        submit(formPayload(form.fields, values, otherText)) { ok -> if (!ok) submitted = false }
    }

    Column(Modifier.fillMaxWidth().alpha(if (enabled) 1f else DisabledAlpha), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (form.fields.size > 1) Row(verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.surface_question_progress, page + 1, form.fields.size), Modifier.weight(1f),
                fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Row(Modifier.clearAndSetSemantics {}, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                form.fields.indices.forEach { index ->
                    Box(Modifier.width(16.dp).height(3.dp).clip(RoundedCornerShape(2.dp))
                        .background(if (index <= page) MaterialTheme.colorScheme.onSurface else suzentLine))
                }
            }
        }
        Row {
            Text(field.label, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold)
            if (field.required) Text("*", color = MaterialTheme.colorScheme.error, modifier = Modifier.clearAndSetSemantics {})
        }
        key(field.name) {
            when (field.kind) {
                "select", "multiselect" -> Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    val multi = field.kind == "multiselect"
                    val chosen = if (multi) (values[field.name] as? List<*>)?.map { jsonDisplay(it) }?.toSet() ?: emptySet()
                        else setOfNotNull(values[field.name]?.let { jsonDisplay(it) })
                    field.options.forEach { option ->
                        val on = option in chosen
                        OptionRow(option, on, multi, enabled) {
                            if (multi) {
                                val next = if (on) chosen - option else chosen + option
                                values[field.name] = field.options.filter { it in next }
                            } else {
                                values[field.name] = option; otherText.remove(field.name); writing = null
                            }
                        }
                    }
                    if (field.allowFreeText) {
                        val typed = otherText[field.name].orEmpty()
                        if (writing == field.name || typed.isNotEmpty()) {
                            Row(Modifier.fillMaxWidth().clip(fieldShape).background(suzentSelection).heightIn(min = 44.dp)
                                .padding(horizontal = 12.dp, vertical = 11.dp), verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                OptionMark(on = true, multi = multi)
                                androidx.compose.foundation.text.BasicTextField(typed, { otherText[field.name] = it }, enabled = enabled, maxLines = 4,
                                    textStyle = MaterialTheme.typography.bodyMedium.copy(color = MaterialTheme.colorScheme.onSurface),
                                    cursorBrush = androidx.compose.ui.graphics.SolidColor(MaterialTheme.colorScheme.onSurface),
                                    modifier = Modifier.weight(1f).focusRequester(focus),
                                    decorationBox = { input -> Box { if (typed.isEmpty()) Text(stringResource(R.string.surface_own_answer),
                                        color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium); input() } })
                            }
                            androidx.compose.runtime.LaunchedEffect(Unit) { if (writing == field.name) runCatching { focus.requestFocus() } }
                        } else OptionRow(stringResource(R.string.surface_something_else), on = false, multi = multi, enabled = enabled, placeholder = true) {
                            if (!multi) values.remove(field.name)
                            writing = field.name
                        }
                    }
                }
                "checkbox" -> {
                    val checked = values[field.name] == true
                    Row(Modifier.fillMaxWidth().toggleable(checked, enabled, Role.Switch) { values[field.name] = it }.heightIn(min = 44.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Text(field.label, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                        Switch(checked = checked, onCheckedChange = null, enabled = enabled)
                    }
                }
                "number" -> SurfaceInput(jsonDisplay(values[field.name]), { values[field.name] = it }, field.placeholder ?: "", enabled,
                    KeyboardOptions(keyboardType = KeyboardType.Decimal))
                else -> SurfaceInput(jsonDisplay(values[field.name]), { values[field.name] = it }, field.placeholder ?: "", enabled,
                    multiline = field.kind == "textarea")
            }
        }
        Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (page > 0) Box(Modifier.weight(1f)) {
                SurfaceButton(stringResource(R.string.surface_back), onClick = { move(page - 1) }, prominent = false, enabled = enabled)
            }
            Box(Modifier.weight(1f)) {
                SurfaceButton(stringResource(R.string.surface_skip), onClick = ::advance, prominent = false, enabled = enabled, quiet = true)
            }
            Box(Modifier.weight(1f)) {
                SurfaceButton(if (last) form.submitLabel ?: stringResource(R.string.surface_submit) else stringResource(R.string.surface_next),
                    onClick = ::advance, prominent = true, enabled = enabled && answered(field))
            }
        }
    }
}

@Composable
private fun OptionRow(label: String, on: Boolean, multi: Boolean, enabled: Boolean, placeholder: Boolean = false, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 44.dp).clip(fieldShape).background(if (on) suzentSelection else Color.Transparent)
        .then(if (placeholder) Modifier.clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            else Modifier.toggleable(on, enabled, if (multi) Role.Checkbox else Role.RadioButton) { onClick() })
        .padding(horizontal = 12.dp, vertical = 11.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        OptionMark(on, multi, dashed = placeholder)
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium,
            fontWeight = if (on) FontWeight.Medium else FontWeight.Normal,
            color = if (placeholder) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface)
    }
}

/** A radio for one answer, a check box for several. */
@Composable
private fun OptionMark(on: Boolean, multi: Boolean, dashed: Boolean = false) {
    val ink = MaterialTheme.colorScheme.onSurface
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val paper = MaterialTheme.colorScheme.background
    androidx.compose.foundation.Canvas(Modifier.size(18.dp)) {
        val line = 1.5.dp.toPx()
        val effect = if (dashed) androidx.compose.ui.graphics.PathEffect.dashPathEffect(floatArrayOf(2.5.dp.toPx(), 2.5.dp.toPx())) else null
        val outline = androidx.compose.ui.graphics.drawscope.Stroke(line, pathEffect = effect)
        if (multi) {
            val corner = CornerRadius(5.dp.toPx())
            if (on) {
                drawRoundRect(ink, cornerRadius = corner)
                val path = androidx.compose.ui.graphics.Path().apply {
                    moveTo(size.width * .27f, size.height * .52f); lineTo(size.width * .43f, size.height * .68f); lineTo(size.width * .74f, size.height * .34f)
                }
                drawPath(path, paper, style = androidx.compose.ui.graphics.drawscope.Stroke(2.dp.toPx(),
                    cap = androidx.compose.ui.graphics.StrokeCap.Round, join = androidx.compose.ui.graphics.StrokeJoin.Round))
            } else drawRoundRect(muted, topLeft = Offset(line / 2, line / 2),
                size = androidx.compose.ui.geometry.Size(size.width - line, size.height - line), cornerRadius = corner, style = outline)
        } else if (on) {
            drawCircle(ink, radius = size.minDimension / 2 - 2.75.dp.toPx(), style = androidx.compose.ui.graphics.drawscope.Stroke(5.5.dp.toPx()))
        } else drawCircle(muted, radius = size.minDimension / 2 - line / 2, style = outline)
    }
}

/** A choice field: the current value and a chevron on a soft fill, opening the options sheet. */
@Composable
private fun SurfaceSelect(value: String, onClick: () -> Unit, enabled: Boolean) {
    Row(Modifier.fillMaxWidth().heightIn(min = 44.dp).clip(fieldShape).background(MaterialTheme.colorScheme.background).alpha(if (enabled) 1f else DisabledAlpha)
        .clickable(enabled = enabled, role = Role.Button, onClick = onClick).padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(value, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Icon(painterResource(R.drawable.ic_chevron_down), contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(14.dp))
    }
}

/** Connects a cached page to whichever composition is showing it now. */
private class SurfaceBridge {
    var onHeight: (Float) -> Unit = {}
    var onAction: (String, Map<String, Any?>) -> Unit = { _, _ -> }
}

/**
 * Loaded pages and their content heights, kept while their reply scrolls off screen. The chat list disposes
 * off-screen rows, so without this every return reloaded the page (a blank flash) and re-measured it (a jump).
 */
private object SurfacePages {
    private const val LIMIT = 4
    private val views = LinkedHashMap<String, Pair<WebView, SurfaceBridge>>(LIMIT, .75f, true)
    private val heights = object : LinkedHashMap<String, Float>(32, .75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Float>) = size > 32
    }

    fun height(html: String): Float? = heights[html]
    fun remember(html: String, height: Float) { heights[html] = height }

    fun obtain(context: android.content.Context, html: String, dark: Boolean): Pair<WebView, SurfaceBridge> {
        val key = if (dark) "dark\u0000$html" else html
        views[key]?.let { cached ->
            // A page from an earlier activity (rotation, language change) cannot move into this one.
            if ((cached.first.context as? android.content.ContextWrapper)?.baseContext === context) {
                (cached.first.parent as? android.view.ViewGroup)?.removeView(cached.first)
                return cached
            }
            views.remove(key)?.first?.destroy()
        }
        val bridge = SurfaceBridge()
        // WebView answers prefers-color-scheme from its context's theme, and the app's own theme is always light.
        val themed = android.view.ContextThemeWrapper(context,
            if (dark) android.R.style.Theme_Material_NoActionBar else android.R.style.Theme_Material_Light_NoActionBar)
        val view = createPage(themed, html, bridge)
        views[key] = view to bridge
        while (views.size > LIMIT) {
            // Pages on screen stay; the cache may run over its limit until one scrolls away.
            val eldest = views.entries.firstOrNull { it.value.first.parent == null && it.key != key } ?: break
            views.remove(eldest.key)?.first?.destroy()
        }
        return view to bridge
    }

    /** Destroys a page only when it is no longer cached; cached ones wait to be shown again. */
    fun release(view: WebView) {
        if (views.values.none { it.first === view }) view.destroy()
    }
}

/**
 * Agent HTML in an isolated web view: no file or content access, no shared storage, links open outside the app,
 * and `postMessage({type: 'a2ui:action'})` reaches the agent like a button.
 */
@SuppressLint("SetJavaScriptEnabled")
private fun createPage(context: android.content.Context, html: String, bridge: SurfaceBridge): WebView = WebView(context).apply {
    settings.javaScriptEnabled = true
    settings.allowFileAccess = false
    settings.allowContentAccess = false
    settings.domStorageEnabled = false
    settings.setGeolocationEnabled(false)
    isVerticalScrollBarEnabled = false
    setBackgroundColor(android.graphics.Color.TRANSPARENT)
    addJavascriptInterface(object {
        @JavascriptInterface fun post(message: String) {
            val body = runCatching { JSONObject(message) }.getOrNull() ?: return
            when (body.optString("kind")) {
                "height" -> {
                    val height = body.optDouble("height", 0.0).toFloat().coerceIn(40f, 5000f)
                    this@apply.post { SurfacePages.remember(html, height); bridge.onHeight(height) }
                }
                "action" -> {
                    val name = body.optString("action")
                    val context = jsonMap(body.optJSONObject("context"))
                    this@apply.post { if (name.isNotBlank()) bridge.onAction(name, context) }
                }
            }
        }
    }, "SuzentSurface")
    webViewClient = object : WebViewClient() {
        // Block silent network subresource requests (fetch, images, scripts) in addition to CSP.
        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
            val scheme = request.url.scheme?.lowercase()
            if (scheme in setOf("http", "https", "ws", "wss")) {
                return WebResourceResponse("text/plain", "utf-8", 403, "Blocked", emptyMap(), ByteArrayInputStream(ByteArray(0)))
            }
            return null
        }

        // The surface's own document loads in place; anything the user follows opens in the browser.
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            val scheme = request.url.scheme?.lowercase()
            if (request.hasGesture() && scheme in setOf("http", "https", "mailto"))
                runCatching { view.context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(request.url.toString()))) }
            return true
        }
    }
    loadDataWithBaseURL(null, surfaceHtmlDocument(html), "text/html", "UTF-8", null)
}

@Composable
private fun SurfaceHtml(html: A2UIComponent.Html, interactive: Boolean, act: SurfaceAct) {
    var measured by remember(html.html) { mutableStateOf(SurfacePages.height(html.html)) }
    val canAct by rememberUpdatedState(interactive)
    val currentAct by rememberUpdatedState(act)
    // The agent's height is only a first guess until the page reports its content height.
    val height = measured ?: html.height?.toFloat() ?: 120f
    // A page already measured was shown before and is cached, so only a first load gets the placeholder.
    val loaded = measured != null
    val reveal by androidx.compose.animation.core.animateFloatAsState(if (loaded) 1f else 0f,
        androidx.compose.animation.core.tween(220), label = "page")
    val firstLoad = remember(html.html) { SurfacePages.height(html.html) == null }
    Box(Modifier.fillMaxWidth().height(height.dp)) {
        val dark = androidx.compose.foundation.isSystemInDarkTheme()
        key(html.html, dark) {
            AndroidView(factory = { context ->
                val (view, bridge) = SurfacePages.obtain(context, html.html, dark)
                bridge.onHeight = { measured = it }
                bridge.onAction = { name, context -> if (canAct) currentAct(name, context) {} }
                view
            }, onRelease = SurfacePages::release,
                modifier = Modifier.fillMaxSize().graphicsLayer { alpha = if (firstLoad) reveal else 1f })
        }
        if (firstLoad && reveal < 1f) SuzentShimmer(Modifier.fillMaxSize().graphicsLayer { alpha = 1f - reveal })
    }
}

@Composable
private fun SurfaceMetric(metric: A2UIComponent.Metric) {
    val trendColor = when (metric.trend) {
        "up" -> Color(0xFF15803D)
        "down" -> Color(0xFFB91C1C)
        else -> MaterialTheme.colorScheme.onSurfaceVariant
    }
    Column(Modifier.fillMaxWidth().border(1.dp, suzentLine, surfaceShape).padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(metric.label.uppercase(Locale.getDefault()), fontSize = PresentationTokens.typeCaption.sp,
                fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
            metric.delta?.takeIf { it.isNotBlank() }?.let { delta ->
                val prefix = when (metric.trend) { "up" -> "↗ "; "down" -> "↘ "; else -> "" }
                Text(prefix + delta, fontFamily = FontFamily.Monospace, fontSize = PresentationTokens.typeCaption.sp,
                    fontWeight = FontWeight.SemiBold, color = trendColor)
            }
        }
        Text(metric.value, fontSize = 22.sp, fontWeight = FontWeight.Bold)
        metric.caption?.takeIf { it.isNotBlank() }?.let {
            Text(it, fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

private val surfaceChartPalette = listOf(
    Color(0xFF2563EB),
    Color(0xFF10B981),
    Color(0xFFD97706),
    Color(0xFFE11D48),
    Color(0xFF7C3AED),
    Color(0xFF64748B),
)

@Composable
private fun SurfaceChart(chart: A2UIComponent.Chart) {
    val maxAbs = chart.series.flatMap { it.values }.maxOfOrNull { kotlin.math.abs(it) }?.coerceAtLeast(1e-6) ?: 1.0
    val defaultInk = MaterialTheme.colorScheme.onSurface
    val mutedInk = MaterialTheme.colorScheme.onSurfaceVariant
    fun seriesColor(series: A2UIChartSeries, idx: Int): Color = when (series.color) {
        "info" -> Color(0xFF2563EB)
        "success" -> Color(0xFF10B981)
        "warning" -> Color(0xFFD97706)
        "error" -> Color(0xFFE11D48)
        "muted" -> mutedInk
        "accent" -> defaultInk
        else -> surfaceChartPalette[idx % surfaceChartPalette.size]
    }
    fun fmt(v: Double): String {
        val sign = if (v < 0) "-" else ""
        val absV = kotlin.math.abs(v)
        val base = if (absV % 1.0 == 0.0) absV.toLong().toString() else String.format(Locale.getDefault(), "%.1f", absV)
        val u = chart.unit?.trim().orEmpty()
        return when {
            u.isEmpty() -> "$sign$base"
            u in setOf("$", "€", "£", "¥") -> "$sign$u$base"
            u == "%" -> "$sign$base%"
            else -> "$sign$base $u"
        }
    }
    Column(Modifier.fillMaxWidth().border(1.dp, suzentLine, surfaceShape).padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        chart.title?.takeIf { it.isNotBlank() }?.let {
            Text(it, fontWeight = FontWeight.SemiBold, fontSize = PresentationTokens.typeControl.sp)
        }
        if (chart.series.size > 1) {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                chart.series.forEachIndexed { sIdx, s ->
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                        Box(Modifier.size(8.dp).clip(RoundedCornerShape(2.dp)).background(seriesColor(s, sIdx)))
                        Text(s.name, fontSize = PresentationTokens.typeCaption.sp, color = mutedInk)
                    }
                }
            }
        }
        chart.labels.forEachIndexed { idx, label ->
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(label, fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.SemiBold, color = mutedInk)
                chart.series.forEachIndexed { sIdx, s ->
                    val value = s.values.getOrNull(idx) ?: 0.0
                    val fraction = (kotlin.math.abs(value) / maxAbs).toFloat().coerceIn(0f, 1f)
                    val color = if (chart.series.size > 1) seriesColor(s, sIdx) else defaultInk
                    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            if (chart.series.size > 1) {
                                Text(s.name, fontSize = 11.sp, color = mutedInk, modifier = Modifier.weight(1f))
                            } else {
                                Box(Modifier.weight(1f))
                            }
                            Text(fmt(value), fontFamily = FontFamily.Monospace, fontSize = PresentationTokens.typeCaption.sp,
                                fontWeight = FontWeight.SemiBold)
                        }
                        Row(Modifier.fillMaxWidth().height(if (chart.series.size > 1) 5.dp else 6.dp).clip(RoundedCornerShape(3.dp)).background(suzentSelection)) {
                            if (fraction > 0f) Box(Modifier.weight(fraction).fillMaxHeight().background(color))
                            if (fraction < 1f) Box(Modifier.weight(1f - fraction).fillMaxHeight())
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SurfaceCallout(callout: A2UIComponent.Callout) {
    val accent = when (callout.tone) {
        "success" -> Color(0xFF15803D)
        "warning" -> Color(0xFFB45309)
        "error" -> Color(0xFFB91C1C)
        "neutral" -> MaterialTheme.colorScheme.onSurfaceVariant
        else -> Color(0xFF1D4ED8)
    }
    Row(Modifier.fillMaxWidth().clip(surfaceShape).background(accent.copy(alpha = 0.08f))
        .drawBehind { drawRect(accent, size = androidx.compose.ui.geometry.Size(3.dp.toPx(), size.height)) }
        .padding(start = 13.dp, top = 10.dp, end = 12.dp, bottom = 10.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            callout.title?.takeIf { it.isNotBlank() }?.let {
                Text(it, fontWeight = FontWeight.SemiBold, fontSize = PresentationTokens.typeControl.sp)
            }
            if (callout.markdown) MarkdownText(callout.content) else Text(callout.content, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
private fun SurfaceTimeline(timeline: A2UIComponent.Timeline) {
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        timeline.events.forEach { event ->
            val dotColor = when (event.status) {
                "active" -> Color(0xFF1D4ED8)
                "error" -> Color(0xFFB91C1C)
                "pending" -> MaterialTheme.colorScheme.onSurfaceVariant
                else -> Color(0xFF15803D)
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.Top) {
                Box(Modifier.padding(top = 5.dp).size(10.dp).clip(RoundedCornerShape(5.dp))
                    .background(if (event.status == "pending") Color.Transparent else dotColor)
                    .border(1.5.dp, dotColor, RoundedCornerShape(5.dp)))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text(event.title, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyMedium,
                            modifier = Modifier.weight(1f))
                        event.time?.takeIf { it.isNotBlank() }?.let {
                            Text(it, fontFamily = FontFamily.Monospace, fontSize = PresentationTokens.typeCaption.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                    event.description?.takeIf { it.isNotBlank() }?.let {
                        Text(it, fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
    }
}

private fun isCompactKvValue(value: String): Boolean {
    val trimmed = value.trim()
    val ascii = trimmed.all { it.code in 0x20..0x7E }
    return if (ascii) trimmed.length <= 20 else trimmed.length <= 8
}

@Composable
private fun SurfaceKeyValue(kv: A2UIComponent.KeyValue) {
    Column(Modifier.fillMaxWidth()) {
        kv.entries.forEachIndexed { idx, entry ->
            if (idx > 0) HorizontalDivider(color = suzentRowDivider)
            if (isCompactKvValue(entry.value)) {
                Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(12.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(entry.label, fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        entry.hint?.takeIf { it.isNotBlank() }?.let {
                            Text(it, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                    Text(entry.value, fontFamily = FontFamily.Monospace, fontSize = PresentationTokens.typeLabel.sp,
                        fontWeight = FontWeight.SemiBold)
                }
            } else {
                Column(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text(entry.label, fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(entry.value, style = MaterialTheme.typography.bodyMedium)
                    entry.hint?.takeIf { it.isNotBlank() }?.let {
                        Text(it, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
    }
}

private object SurfaceImages {
    private val cache = android.util.LruCache<String, android.graphics.Bitmap>(32)
    private val client = okhttp3.OkHttpClient.Builder().callTimeout(10, java.util.concurrent.TimeUnit.SECONDS).build()
    private const val MAX_BYTES = 4 * 1024 * 1024L

    fun load(src: String): android.graphics.Bitmap? {
        val trimmed = src.trim()
        if (trimmed.isEmpty()) return null
        cache.get(trimmed)?.let { return it }
        val bytes = when {
            trimmed.startsWith("data:image/", ignoreCase = true) -> {
                val marker = ";base64,"
                val idx = trimmed.indexOf(marker, ignoreCase = true)
                if (idx < 0) null
                else runCatching { android.util.Base64.decode(trimmed.substring(idx + marker.length), android.util.Base64.DEFAULT) }.getOrNull()
            }
            trimmed.startsWith("https://", ignoreCase = true) || trimmed.startsWith("http://", ignoreCase = true) -> {
                runCatching {
                    client.newCall(okhttp3.Request.Builder().url(trimmed).build()).execute().use { response ->
                        if (!response.isSuccessful) return@use null
                        val source = response.body?.source() ?: return@use null
                        source.request(MAX_BYTES + 1)
                        if (source.buffer.size > MAX_BYTES) return@use null
                        source.buffer.readByteArray()
                    }
                }.getOrNull()
            }
            else -> null
        } ?: return null

        return runCatching {
            val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
            android.graphics.BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            val maxDim = maxOf(bounds.outWidth, bounds.outHeight)
            val sample = if (maxDim > 1080) (maxDim / 1080).coerceAtLeast(1) else 1
            val options = android.graphics.BitmapFactory.Options().apply { inSampleSize = sample }
            android.graphics.BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)?.also { cache.put(trimmed, it) }
        }.getOrNull()
    }
}

@Composable
private fun SurfaceImage(image: A2UIComponent.Image) {
    val src = image.src.trim()
    val validSrc = src.startsWith("https://", ignoreCase = true) ||
        src.startsWith("http://", ignoreCase = true) ||
        src.startsWith("data:image/", ignoreCase = true)
    if (!validSrc) return

    val bitmap by produceState<android.graphics.Bitmap?>(null, src) {
        value = withContext(Dispatchers.IO) { SurfaceImages.load(src) }
    }
    val ratio = when (image.aspect) {
        "square" -> 1f
        "video", "wide" -> 16f / 9f
        "portrait" -> 3f / 4f
        else -> null
    }

    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
        val frameMod = Modifier.fillMaxWidth()
            .then(if (ratio != null) Modifier.aspectRatio(ratio) else Modifier.heightIn(min = 120.dp, max = 320.dp))
            .clip(surfaceShape)
            .background(suzentSelection)
            .border(1.dp, suzentLine, surfaceShape)
        Box(frameMod, contentAlignment = Alignment.Center) {
            bitmap?.let { loaded ->
                Image(
                    bitmap = loaded.asImageBitmap(),
                    contentDescription = image.alt.ifBlank { image.caption ?: "" },
                    contentScale = if (ratio != null) ContentScale.Crop else ContentScale.Fit,
                    modifier = Modifier.fillMaxSize(),
                )
            } ?: SuzentShimmer(Modifier.fillMaxSize())
        }
        image.caption?.takeIf { it.isNotBlank() }?.let {
            Text(it, fontWeight = FontWeight.SemiBold, fontSize = PresentationTokens.typeControl.sp)
        }
        image.subtitle?.takeIf { it.isNotBlank() }?.let {
            Text(it, fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** The user's side of a surface action: what was pressed, like the desktop's canvas pill. */
@Composable
fun CanvasActionPill(label: String) {
    val description = stringResource(R.string.surface_chose, label)
    Row(Modifier.fillMaxWidth().semantics(mergeDescendants = true) { contentDescription = description; stateDescription = "" },
        horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
        Text("↳", color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(end = 6.dp).clearAndSetSemantics {})
        Text(label, color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = PresentationTokens.typeCaption.sp,
            fontWeight = FontWeight.SemiBold, maxLines = 2)
    }
}
