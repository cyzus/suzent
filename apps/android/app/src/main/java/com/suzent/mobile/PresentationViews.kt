package com.suzent.mobile

import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.animation.core.tween
import androidx.compose.runtime.CompositionLocalProvider
import kotlinx.coroutines.launch
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.ui.draw.alpha
import androidx.compose.foundation.selection.selectable
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import android.widget.TextView
import android.content.Intent
import android.net.Uri
import androidx.compose.animation.core.*
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.ui.draw.shadow
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.res.painterResource
import kotlin.math.sin
import kotlin.math.cos
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.flow.filter
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.foundation.clickable
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.draw.clip
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.layout
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.text.font.FontWeight
import android.os.Build
import android.view.HapticFeedbackConstants
import android.view.View
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInWindow
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.unit.IntOffset
import kotlin.math.roundToInt
import androidx.compose.ui.unit.IntRect
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.window.Popup
import androidx.compose.ui.window.PopupPositionProvider
import androidx.compose.ui.window.PopupProperties
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalAccessibilityManager
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.onLongClick
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.viewinterop.AndroidView
import io.noties.markwon.AbstractMarkwonPlugin
import io.noties.markwon.core.MarkwonTheme
import io.noties.markwon.Markwon
import io.noties.markwon.MarkwonConfiguration
import io.noties.markwon.LinkResolver
import io.noties.markwon.ext.tables.TablePlugin
import io.noties.markwon.ext.strikethrough.StrikethroughPlugin

fun suzentYellow(dark: Boolean): Color = Color(if (dark) PresentationTokens.yellow_dark else PresentationTokens.yellow)

@Composable
fun suzentYellow(): Color = suzentYellow(isSystemInDarkTheme())

@Composable
fun SuzentTheme(content: @Composable () -> Unit) {
    val colors = if (isSystemInDarkTheme()) darkColorScheme(
        // Ink, like desktop's buttons and send: blue is kept for links.
        primary = Color(PresentationTokens.text_dark), onPrimary = Color(PresentationTokens.canvas_dark),
        secondaryContainer = suzentYellow(), onSecondaryContainer = Color.Black,
        surface = Color(PresentationTokens.card_dark), background = Color(PresentationTokens.canvas_dark),
        surfaceVariant = Color(PresentationTokens.card_dark),
        surfaceDim = Color(PresentationTokens.canvas_dark), surfaceBright = Color(PresentationTokens.card_dark),
        surfaceContainerLowest = Color(PresentationTokens.canvas_dark), surfaceContainerLow = Color(PresentationTokens.canvas_dark),
        surfaceContainer = Color(PresentationTokens.card_dark), surfaceContainerHigh = Color(PresentationTokens.code_header_dark),
        surfaceContainerHighest = Color(PresentationTokens.gray), surfaceTint = Color.Transparent,
        outline = Color(PresentationTokens.outline_dark), outlineVariant = Color(PresentationTokens.line_dark),
        onSurface = Color(PresentationTokens.text_dark), onBackground = Color(PresentationTokens.text_dark),
        onSurfaceVariant = Color(PresentationTokens.muted_dark),
        error = Color(PresentationTokens.danger_dark), onError = Color.Black
    ) else lightColorScheme(
        primary = Color.Black, onPrimary = Color(PresentationTokens.canvas_light),
        secondaryContainer = suzentYellow(), onSecondaryContainer = Color.Black,
        surface = Color(PresentationTokens.card_light), background = Color(PresentationTokens.canvas_light),
        surfaceVariant = Color(PresentationTokens.canvas_light), surfaceTint = Color.Transparent,
        outline = Color.Black, outlineVariant = Color(PresentationTokens.line_light),
        onSurface = Color.Black, onBackground = Color.Black, onSurfaceVariant = Color(PresentationTokens.muted_light),
        error = Color(PresentationTokens.danger), onError = Color.White
    )
    val typography = Typography()
    MaterialTheme(colorScheme = colors, typography = typography.copy(
        titleLarge = typography.titleLarge.copy(fontSize = PresentationTokens.typeTitle.sp, fontWeight = FontWeight.Bold),
        titleMedium = typography.titleMedium.copy(fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold),
        labelMedium = typography.labelMedium.copy(fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold),
        bodyMedium = typography.bodyMedium.copy(fontSize = PresentationTokens.typeControl.sp),
        bodyLarge = typography.bodyLarge.copy(fontSize = PresentationTokens.typeBody.sp),
        bodySmall = typography.bodySmall.copy(fontSize = PresentationTokens.typeCaption.sp)
    ), shapes = Shapes(
        extraSmall = RoundedCornerShape(MobileRadius.badge),
        small = RoundedCornerShape(MobileRadius.control),
        medium = RoundedCornerShape(MobileRadius.card),
        large = RoundedCornerShape(MobileRadius.card),
        extraLarge = RoundedCornerShape(MobileRadius.sheet)
    ), content = content)
}

/**
 * Corner radii for the phone. The shared tokens are square for the desktop's brutalist frame; on a touch
 * screen rounded surfaces read as one family with the system's own sheets and keyboards.
 */
object MobileRadius {
    val badge = 6.dp
    val control = 12.dp
    /** Pictures and agent pages in a conversation: their own content carries the shape, so the frame stays quiet. */
    val media = 8.dp
    val card = 16.dp
    val bubble = 20.dp
    val sheet = 28.dp
}

/** A slimmer grabber than Material's, whose 22 dp above and below it push every sheet's title down. */
@Composable
fun SuzentSheetHandle() {
    Box(Modifier.fillMaxWidth().padding(top = 10.dp, bottom = 6.dp), contentAlignment = androidx.compose.ui.Alignment.Center) {
        Box(Modifier.size(width = 36.dp, height = 4.dp)
            .background(MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = .4f), androidx.compose.foundation.shape.CircleShape))
    }
}

/** Top corners for system sheets, so the page underneath stays visible. */
fun suzentSheetShape() = RoundedCornerShape(
    topStart = MobileRadius.sheet,
    topEnd = MobileRadius.sheet,
)

val suzentShadow: Color
    @Composable get() = Color(if (isSystemInDarkTheme()) PresentationTokens.shadow_dark else PresentationTokens.black)

val suzentSelection: Color
    @Composable get() = Color(if (isSystemInDarkTheme()) PresentationTokens.selection_dark else PresentationTokens.selection_light)

val suzentLine: Color
    @Composable get() = Color(if (isSystemInDarkTheme()) PresentationTokens.line_dark else PresentationTokens.line_light)

/** The faint rule between list rows: quieter than [suzentLine], which frames controls. */
val suzentHairline: Color
    @Composable get() = Color(if (isSystemInDarkTheme()) PresentationTokens.hairline_dark else PresentationTokens.hairline_light)

val suzentRowDivider: Color
    @Composable get() = suzentLine

val suzentInfo: Color
    @Composable get() = Color(if (isSystemInDarkTheme()) PresentationTokens.info_dark else PresentationTokens.info)

val suzentWarning: Color
    @Composable get() = Color(if (isSystemInDarkTheme()) PresentationTokens.warning_dark else PresentationTokens.warning)

val suzentLink: Color
    @Composable get() = Color(if (isSystemInDarkTheme()) PresentationTokens.link_dark else PresentationTokens.blue)

val PressedAlpha = PresentationTokens.pressedAlpha.toFloat()
val DisabledAlpha = PresentationTokens.disabledAlpha.toFloat()

enum class SuzentHaptic { Light, Tick, LongPress, Confirm, Reject }

fun View.suzentHaptic(kind: SuzentHaptic) {
    if (!AppPreferences.haptics) return
    performHapticFeedback(when (kind) {
        SuzentHaptic.Light -> HapticFeedbackConstants.VIRTUAL_KEY
        SuzentHaptic.Tick -> HapticFeedbackConstants.CLOCK_TICK
        SuzentHaptic.LongPress -> HapticFeedbackConstants.LONG_PRESS
        SuzentHaptic.Confirm -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.CONFIRM else HapticFeedbackConstants.VIRTUAL_KEY
        SuzentHaptic.Reject -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.REJECT else HapticFeedbackConstants.LONG_PRESS
    })
}

fun shareText(context: android.content.Context, text: String) {
    val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text)
    try { context.startActivity(Intent.createChooser(send, null)) } catch (_: android.content.ActivityNotFoundException) {}
}

/** The clock time alone, in the phone's 12- or 24-hour setting. */
@Composable
fun clockTimestamp(raw: String): String {
    val context = LocalContext.current
    val is24Hour = android.text.format.DateFormat.is24HourFormat(context)
    return remember(raw, is24Hour) {
        val locale = java.util.Locale.getDefault()
        clockTime(raw, java.time.ZoneId.systemDefault(), locale, is24Hour) { android.text.format.DateFormat.getBestDateTimePattern(locale, it) }
    }
}

/** A chat's time as a messaging app shows it; see [chatListStamp]. */
@Composable
fun chatStamp(raw: String): String {
    val context = LocalContext.current
    val is24Hour = android.text.format.DateFormat.is24HourFormat(context)
    val yesterday = stringResource(R.string.mailbox_yesterday)
    return remember(raw, is24Hour, yesterday) {
        val locale = java.util.Locale.getDefault()
        chatListStamp(raw, java.time.ZonedDateTime.now(), locale, is24Hour, yesterday) { android.text.format.DateFormat.getBestDateTimePattern(locale, it) }
    }
}

/** A day heading for list sections: today, yesterday, or the date with its weekday. */
@Composable
fun dayHeadingText(day: java.time.LocalDate): String {
    val today = stringResource(R.string.mailbox_today)
    val yesterday = stringResource(R.string.mailbox_yesterday)
    return remember(day, today, yesterday) {
        val locale = java.util.Locale.getDefault()
        dayHeading(day, java.time.LocalDate.now(), locale, today, yesterday) { android.text.format.DateFormat.getBestDateTimePattern(locale, it) }
    }
}

@Composable
fun formattedTimestamp(raw: String): String {
    val context = LocalContext.current
    val is24Hour = android.text.format.DateFormat.is24HourFormat(context)
    return remember(raw, is24Hour) {
        val locale = java.util.Locale.getDefault()
        formatTimestamp(raw, java.time.ZonedDateTime.now(), locale, is24Hour) { android.text.format.DateFormat.getBestDateTimePattern(locale, it) }
    }
}

@Composable
fun SuzentChevron(expanded: Boolean, modifier: Modifier = Modifier, size: Dp = 16.dp, tint: Color = LocalContentColor.current) {
    Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null, tint = tint,
        modifier = modifier.size(size).rotate(if (expanded) 90f else 0f))
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MarkdownText(text: String, citationSources: List<CitationSource> = emptyList(), textSize: Float = PresentationTokens.typeChat.toFloat(),
                 onLongPress: ((Offset) -> Unit)? = null) {
    val context = LocalContext.current
    var pendingLink by remember { mutableStateOf<String?>(null) }
    val renderedText = remember(text, citationSources) { markdownWithCitationLinks(text, citationSources, badges = true) }
    val dark = isSystemInDarkTheme()
    val iconURLs = remember(citationSources) { citationSources.map { it.favicon }.filter { it.startsWith("https://") }.distinct() }
    val icons by produceState<Map<String, android.graphics.Bitmap>>(emptyMap(), iconURLs) {
        value = emptyMap()
        for (url in iconURLs) {
            val bitmap = withContext(Dispatchers.IO) { CitationIcons.load(url) }
            if (bitmap != null) value = value + (url to bitmap)
        }
    }
    val inlineCodeBg = Color(if (dark) PresentationTokens.inline_code_bg_dark else PresentationTokens.inline_code_bg_light)
    val inlineCodeText = Color(if (dark) PresentationTokens.inline_code_text_dark else PresentationTokens.inline_code_text_light)
    val codeBackground = Color(if (dark) PresentationTokens.code_surface_dark else PresentationTokens.code_surface_light)
    val codeForeground = Color(if (dark) PresentationTokens.code_text_dark else PresentationTokens.code_text)
    val codeHeader = Color(if (dark) PresentationTokens.table_header_dark else PresentationTokens.code_header_light)
    val codeHeaderText = Color(if (dark) PresentationTokens.code_header_text_dark else PresentationTokens.code_header_text_light)
    val codeBorder = Color(if (dark) PresentationTokens.inline_code_border_dark else PresentationTokens.inline_code_border_light)
    val link = suzentLink.toArgb()
    val tableBorder = Color(if (dark) PresentationTokens.table_border_dark else PresentationTokens.table_border_light).toArgb()
    val tableHeaderBg = Color(if (dark) PresentationTokens.table_header_dark else PresentationTokens.table_header_light).toArgb()
    val tableStripeBg = Color(if (dark) PresentationTokens.table_stripe_dark else PresentationTokens.table_stripe_light).toArgb()
    val tablePlugin = remember(context, tableBorder, tableHeaderBg, tableStripeBg) {
        TablePlugin.create { theme ->
            // Desktop's table: zinc header, faint stripes and soft rules, with roomier cells for a phone's touch.
            theme.tableBorderWidth(1)
                .tableCellPadding((7 * context.resources.displayMetrics.density).toInt())
                .tableBorderColor(tableBorder)
                .tableHeaderRowBackgroundColor(tableHeaderBg)
                .tableOddRowBackgroundColor(tableStripeBg)
                .tableEvenRowBackgroundColor(android.graphics.Color.TRANSPARENT)
        }
    }
    val renderer = remember(context, dark) { Markwon.builder(context)
        .usePlugin(object : AbstractMarkwonPlugin() {
            override fun configureConfiguration(builder: MarkwonConfiguration.Builder) {
                builder.linkResolver(LinkResolver { _, link ->
                    if (runCatching { java.net.URI(link).scheme?.lowercase() }.getOrNull() in listOf("http", "https", "suzent-citation")) pendingLink = link
                })
            }
        })
        .usePlugin(object : AbstractMarkwonPlugin() {
            override fun configureTheme(builder: MarkwonTheme.Builder) {
                // Table cells render their own layouts and bypass the bordered prose chips.
                builder.codeBackgroundColor(inlineCodeBg.toArgb())
                    .codeTextColor(inlineCodeText.toArgb())
                    .codeBlockBackgroundColor(codeBackground.toArgb())
                    .codeBlockTextColor(codeForeground.toArgb())
                    .linkColor(link)
                    // Chat-sized headings without rules under them, so a reply reads as a message rather than a document.
                    .headingBreakHeight(0)
                    .headingTextSizeMultipliers(floatArrayOf(1.3f, 1.18f, 1.08f, 1f, 1f, 1f))
            }
        }).usePlugin(tablePlugin).usePlugin(StrikethroughPlugin.create()).build() }
    val foreground = MaterialTheme.colorScheme.onSurface.toArgb()
    val latestText by rememberUpdatedState(renderedText)
    fun renderBlocks(markdown: String) = synchronized(renderer) {
        markdownSections(renderer.parse(markdown)).map { section ->
            when (section) {
                is MarkdownSection.Prose -> MarkdownBlock(renderer.render(section.document))
                is MarkdownSection.Code -> MarkdownBlock(section.text, section.language)
                is MarkdownSection.Table -> MarkdownBlock(renderer.render(section.document), table = true)
            }
        }
    }
    // The first render is synchronous so a message has its real height on the frame it scrolls into view;
    // rendering it a frame later made everything below jump by the height of the text.
    val first = remember(renderer) { renderedText to renderBlocks(renderedText) }
    val blocks by produceState(initialValue = first.second, renderer) {
        // Finish the current parse, then render the newest pending text. Cancelling on
        // every token can starve publication when a long document takes >50 ms to parse.
        snapshotFlow { latestText }.filter { it != first.first }.conflate().collect { markdown ->
            value = withContext(Dispatchers.Default) { renderBlocks(markdown) }
        }
    }
    fun binding(body: CharSequence) =
        MarkdownBinding(body, textSize, foreground, link, dark, pendingLink, icons, citationSources)
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        blocks.forEach { block ->
            if (block.language != null) {
                Column(Modifier.fillMaxWidth().clip(androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control)).border(1.dp, codeBorder, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control))) {
                    Text(block.language, Modifier.fillMaxWidth().background(codeHeader).padding(horizontal = 12.dp, vertical = 8.dp),
                        color = codeHeaderText, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.SemiBold,
                        style = MaterialTheme.typography.bodySmall)
                    HorizontalDivider(thickness = 1.dp, color = codeBorder)
                    // Long lines wrap rather than scroll sideways, so the whole block reads without panning.
                    SelectionContainer(Modifier.fillMaxWidth().background(codeBackground)) {
                        Text(block.body.toString(), Modifier.padding(horizontal = 14.dp, vertical = 12.dp), color = codeForeground,
                            fontFamily = FontFamily.Monospace, fontSize = 13.sp, lineHeight = 19.sp)
                    }
                }
            } else if (block.table) {
                val frame = androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.media)
                MarkdownProse(binding(block.body).copy(textSize = textSize * .9f), renderer, tablePlugin,
                    Modifier.fillMaxWidth().clip(frame).border(1.dp, Color(tableBorder), frame), onLongPress, lineSpacing = 1f)
            } else {
                MarkdownProse(binding(block.body), renderer, tablePlugin, Modifier.fillMaxWidth(), onLongPress)
            }
        }
    }
    pendingLink?.let { link ->
        val ids = Uri.parse(link).path.orEmpty().removePrefix("/").split(',')
        val sources = if (link.startsWith("suzent-citation://")) ids.mapNotNull { id -> citationSources.firstOrNull { it.id == id } }
            else listOf(citationSources.firstOrNull { it.url == link } ?: CitationSource("", "webpage", Uri.parse(link).host.orEmpty(), link))
        CitationSourcesSheet(sources, dismiss = { pendingLink = null }, icons = icons)
    }
}


@Composable
private fun MarkdownProse(binding: MarkdownBinding, renderer: Markwon, tablePlugin: TablePlugin, modifier: Modifier,
                          onLongPress: ((Offset) -> Unit)? = null, lineSpacing: Float = 1.35f) {
    AndroidView(modifier = modifier, factory = { ctx ->
        StableTableTextView(ctx).apply {
            setTextIsSelectable(onLongPress == null); setLineSpacing(0f, lineSpacing)
            // A table's last row is laid out without its bottom cell padding; this gives it back.
            if (lineSpacing == 1f) setPadding(0, 0, 0, (5 * ctx.resources.displayMetrics.density).toInt())
        }
    }, update = update@ { view ->
        // Set on every update so the listener sees the current menu callback; selection stays off when it is set.
        view.setOnLongClickListener(onLongPress?.let { action ->
            android.view.View.OnLongClickListener {
                action(Offset((view as? StableTableTextView)?.pressInWindowX ?: 0f, (view as? StableTableTextView)?.pressInWindowY ?: 0f))
                true
            }
        })
        if (view.tag == binding) return@update
        view.tag = binding
        view.textSize = binding.textSize
        view.tablePlugin = tablePlugin
        view.setTextColor(binding.foreground); view.setLinkTextColor(binding.link)
        val styled = android.text.SpannableString(binding.body)
        styled.getSpans(0, styled.length, android.text.style.ClickableSpan::class.java).forEach { span ->
            val start = styled.getSpanStart(span)
            val end = styled.getSpanEnd(span)
            if (styled.subSequence(start, end).startsWith("↗  ")) {
                val target = (span as? android.text.style.URLSpan)?.url
                val sourceId = target?.let { Uri.parse(it).path?.removePrefix("/")?.split(',')?.firstOrNull() }
                val icon = binding.sources.firstOrNull { it.id == sourceId }?.favicon?.let(binding.icons::get)
                styled.setSpan(CitationBadgeSpan(binding.dark, target == binding.selectedLink, icon), start, end, android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
        }
        renderer.setParsedMarkdown(view, view.prepareMarkdown(styled))
        val inlineBg = Color(if (binding.dark) PresentationTokens.inline_code_bg_dark else PresentationTokens.inline_code_bg_light).toArgb()
        val inlineBorderColor = Color(if (binding.dark) PresentationTokens.inline_code_border_dark else PresentationTokens.inline_code_border_light).toArgb()
        val inlineTextColor = Color(if (binding.dark) PresentationTokens.inline_code_text_dark else PresentationTokens.inline_code_text_light).toArgb()
        view.setInlineCode(view.text, inlineBg, 1f * view.resources.displayMetrics.density, inlineBorderColor, inlineTextColor)
        view.movementMethod = io.noties.markwon.ext.tables.TableAwareMovementMethod.create()
        view.highlightColor = android.graphics.Color.TRANSPARENT
    })
}

private object CitationIcons {
    private val cache = android.util.LruCache<String, android.graphics.Bitmap>(128)
    private val client = okhttp3.OkHttpClient.Builder().callTimeout(8, java.util.concurrent.TimeUnit.SECONDS).build()

    fun load(url: String): android.graphics.Bitmap? {
        cache.get(url)?.let { return it }
        return runCatching {
            client.newCall(okhttp3.Request.Builder().url(url).build()).execute().use { response ->
                if (!response.isSuccessful) return@use null
                val source = response.body?.source() ?: return@use null
                source.request(262145)
                if (source.buffer.size > 262144) return@use null
                val bytes = source.buffer.readByteArray()
                val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
                android.graphics.BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
                val options = android.graphics.BitmapFactory.Options().apply {
                    inSampleSize = (maxOf(bounds.outWidth, bounds.outHeight) / 64).coerceAtLeast(1)
                }
                android.graphics.BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)?.also { cache.put(url, it) }
            }
        }.getOrNull()
    }
}

private class CitationBadgeSpan(private val dark: Boolean, private val selected: Boolean, private val icon: android.graphics.Bitmap?) : android.text.style.ReplacementSpan() {
    private fun badgePaint(paint: android.graphics.Paint) = android.graphics.Paint(paint).apply {
        textSize = paint.textSize * 0.72f
        isUnderlineText = false
        typeface = android.graphics.Typeface.create("sans-serif-medium", android.graphics.Typeface.NORMAL)
    }

    override fun getSize(paint: android.graphics.Paint, text: CharSequence, start: Int, end: Int,
        fm: android.graphics.Paint.FontMetricsInt?): Int {
        val badge = badgePaint(paint)
        return kotlin.math.ceil(badge.measureText(text, start + 3, end) + paint.textSize * 1.85f).toInt()
    }

    override fun draw(canvas: android.graphics.Canvas, text: CharSequence, start: Int, end: Int,
        x: Float, top: Int, y: Int, bottom: Int, paint: android.graphics.Paint) {
        val badge = badgePaint(paint)
        val padding = paint.textSize * 0.3f
        val bounds = android.graphics.RectF(x + 2, y + badge.ascent() - padding * 0.45f,
            x + getSize(paint, text, start, end, null) - 2, y + badge.descent() + padding * 0.45f)
        badge.color = android.graphics.Color.parseColor(if (selected) "#BDD6FF" else if (dark) "#303030" else "#F5F5F5")
        canvas.drawRoundRect(bounds, bounds.height() / 2, bounds.height() / 2, badge)
        badge.style = android.graphics.Paint.Style.STROKE
        badge.strokeWidth = paint.textSize * 0.035f
        badge.color = android.graphics.Color.parseColor(if (dark) "#606060" else "#CCCCCC")
        canvas.drawRoundRect(bounds, bounds.height() / 2, bounds.height() / 2, badge)
        badge.style = android.graphics.Paint.Style.FILL
        badge.color = android.graphics.Color.parseColor(if (dark && !selected) "#EEEEEE" else "#404040")
        val iconSize = paint.textSize * 0.72f
        if (icon != null) {
            val iconTop = bounds.centerY() - iconSize / 2
            canvas.drawBitmap(icon, null, android.graphics.RectF(x + padding, iconTop, x + padding + iconSize, iconTop + iconSize), badge)
        } else canvas.drawText("↗", x + padding, y.toFloat(), badge)
        canvas.drawText(text, start + 3, end, x + padding + paint.textSize, y.toFloat(), badge)
    }
}

private data class MarkdownBlock(val body: CharSequence, val language: String? = null, val table: Boolean = false)

private data class MarkdownBinding(
    val body: CharSequence,
    val textSize: Float,
    val foreground: Int,
    val link: Int,
    val dark: Boolean,
    val selectedLink: String?,
    val icons: Map<String, android.graphics.Bitmap>,
    val sources: List<CitationSource>,
)

/** Desktop's user bubble: zinc-800 on the dark page, a quiet gray on the light one; yellow stays for actions. */
@Composable
private fun userBubbleFill(): Color = if (isSystemInDarkTheme()) Color(PresentationTokens.card_dark) else Color(0xFFEBEBEB)

// The corner nearest the screen edge stays tighter, so the bubble reads as coming from that side.
private val userBubbleShape = RoundedCornerShape(topStart = MobileRadius.bubble, topEnd = MobileRadius.bubble,
    bottomEnd = 6.dp, bottomStart = MobileRadius.bubble)

/**
 * Desktop-aligned Regent reply container: full-width borderless prose with a compact top identity row
 * on the active/latest turn, freeing horizontal reading width on narrow phones.
 */
@Composable
fun RegentReplyRow(live: Boolean = false, showHeader: Boolean = true, content: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        if (showHeader) {
            Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                RegentMark(working = live, size = 18.dp)
                Text(stringResource(R.string.regent_name), fontSize = PresentationTokens.typeLabel.sp,
                    fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurface)
                if (live) RegentTypingIndicator(Modifier.padding(start = 2.dp))
            }
        }
        Box(Modifier.fillMaxWidth()) { content() }
    }
}

/** Clickable outgoing dispatch links under a Regent reply, mirroring desktop's DispatchReference. */
@Composable
fun DispatchReferenceView(chats: List<LinkedChat>, onOpenChat: (String, String) -> Unit) {
    if (chats.isEmpty()) return
    var expanded by remember(chats) { mutableStateOf(false) }
    val surface = MaterialTheme.colorScheme.surface
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    if (chats.size == 1) {
        val single = chats.first()
        val label = single.title ?: single.id
        Row(Modifier.fillMaxWidth().heightIn(min = 36.dp)
            .background(surface, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control)).border(1.dp, suzentLine, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control))
            .clickable(role = Role.Button) { onOpenChat(single.id, label) }
            .padding(horizontal = 10.dp, vertical = 8.dp),
            verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Icon(painterResource(R.drawable.ic_tool_paper_airplane), contentDescription = null, modifier = Modifier.size(13.dp), tint = muted)
            Text(stringResource(R.string.regent_dispatch_sent_to, label), fontSize = PresentationTokens.typeLabel.sp,
                fontWeight = FontWeight.Medium, color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f))
            Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null, modifier = Modifier.size(12.dp), tint = muted)
        }
    } else {
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(Modifier.fillMaxWidth().heightIn(min = 36.dp)
                .background(surface, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control)).border(1.dp, suzentLine, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control))
                .clickable(role = Role.Button) { expanded = !expanded }
                .padding(horizontal = 10.dp, vertical = 8.dp),
                verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Icon(painterResource(R.drawable.ic_tool_paper_airplane), contentDescription = null, modifier = Modifier.size(13.dp), tint = muted)
                Text(stringResource(R.string.regent_dispatch_sent_to_many, chats.size), fontSize = PresentationTokens.typeLabel.sp,
                    fontWeight = FontWeight.Medium, color = muted, modifier = Modifier.weight(1f))
                SuzentChevron(expanded, size = 12.dp, tint = muted)
            }
            if (expanded) {
                Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min).padding(start = 10.dp)) {
                    Box(Modifier.width(2.dp).fillMaxHeight().background(suzentLine))
                    Column(Modifier.weight(1f)) {
                        chats.forEach { chat ->
                            val label = chat.title ?: chat.id
                            Row(Modifier.fillMaxWidth().heightIn(min = 36.dp)
                                .clickable(role = Role.Button) { onOpenChat(chat.id, label) }
                                .padding(horizontal = 10.dp, vertical = 8.dp),
                                verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                Icon(painterResource(R.drawable.ic_tool_chat_bubble_left_right), contentDescription = null,
                                    modifier = Modifier.size(13.dp), tint = muted)
                                Text(label, fontSize = PresentationTokens.typeLabel.sp,
                                    color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.weight(1f))
                                Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null,
                                    modifier = Modifier.size(12.dp), tint = muted)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun MessageView(message: DisplayMessage, regent: Boolean = false, isLatest: Boolean = false, showRegentHeader: Boolean = false, fallbackModel: String? = null,
                canRetry: Boolean = false, canEdit: Boolean = false, canFork: Boolean = false,
                onAction: (String, String?) -> Unit = { _, _ -> },
                onOpenChat: ((String, String) -> Unit)? = null, foldOnAppear: Boolean = false) {
    val view = LocalView.current
    var menu by remember { mutableStateOf(false) }
    var menuAnchor by remember { mutableStateOf<Offset?>(null) }
    var menuBottom by remember { mutableStateOf<Float?>(null) }
    val actionsLabel = stringResource(R.string.message_actions)
    // An older reply that is only work is one line: its time sits beside the work, not alone on a line below.
    val stampBesideWork = !isLatest && !regent && isWorkOnly(message) && message.citationSources.isEmpty()
    // The parts below the message bring their own gap, so one with nothing to show takes no space.
    Column(Modifier.fillMaxWidth()) {
    if (message.role in listOf("system_triggered", "trigger")) {
        val entries = message.triggers.ifEmpty { listOf(TriggerEntry(parseTrigger(message.text), message.timestamp)) }
        if (entries.any { it.trigger.source.isNotEmpty() || it.trigger.body.isNotEmpty() || it.trigger.kind != TriggerKind.Other })
            TriggerRowView(entries, message.citationSources)
    } else if (message.role == "user" && message.files.isEmpty() && canvasActionLabel(message.text) != null) {
        // A surface action reads as what was pressed, like the desktop's canvas pill.
        CanvasActionPill(canvasActionLabel(message.text) ?: "")
    } else if (message.role == "user") Box(Modifier.fillMaxWidth().padding(start = 40.dp), contentAlignment = androidx.compose.ui.Alignment.CenterEnd) {
        val foreground = MaterialTheme.colorScheme.onSurface
        val bubble = Modifier.clip(userBubbleShape).background(userBubbleFill())
        Column(Modifier.widthIn(max = 320.dp), horizontalAlignment = androidx.compose.ui.Alignment.End,
            verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceSmall.dp)) {
            message.sentBy?.let { sender ->
                Text(when {
                        message.forwarded -> stringResource(R.string.forwarded_by_regent)
                        message.sentVia != null -> stringResource(R.string.sent_by_via, sender, message.sentVia)
                        else -> stringResource(R.string.sent_by, sender)
                    },
                    fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            val media = message.files.mapNotNull { it.media }
            if (media.isNotEmpty() && LocalMediaLoader.current != null) MediaGallery(media)
            message.files.filter { it.media == null || LocalMediaLoader.current == null }.forEach { file ->
                AttachmentChip(file.filename, file.mimeType, color = foreground)
            }
            if (message.text.isNotEmpty()) {
                // Text keeps selection; the surrounding padding opens message actions.
                var bubbleCoords by remember { mutableStateOf<LayoutCoordinates?>(null) }
                val bubbleCoordsState = rememberUpdatedState(bubbleCoords)
                Box(bubble
                    .onGloballyPositioned { bubbleCoords = it }
                    .pointerInput(Unit) {
                        detectTapGestures(onLongPress = { local ->
                            val coords = bubbleCoordsState.value
                            val top = coords?.localToWindow(Offset.Zero)
                            menuAnchor = coords?.localToWindow(local)?.let { Offset(it.x, top?.y ?: it.y) }
                            menuBottom = top?.let { it.y + coords.size.height }
                            view.suzentHaptic(SuzentHaptic.LongPress)
                            menu = true
                        })
                    }
                    .semantics { onLongClick(actionsLabel) { menuAnchor = bubbleCoords?.positionInWindow(); menu = true; true } }
                    // The message being acted on darkens a little while its actions are open.
                    .drawWithContent { drawContent(); if (menu) drawRect(Color.Black.copy(alpha = .08f)) }
                    .padding(horizontal = 14.dp, vertical = 9.dp)) {
                    Text(message.text, color = foreground, fontSize = PresentationTokens.typeChat.sp, lineHeight = 21.sp)
                }
            }
            message.regentNote?.let { RegentNote(it) }
            message.context?.let { context -> PromptContext(context) }
        }
    } else Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        if (message.triggers.isNotEmpty()) TriggerReferenceView(message.triggers, message.citationSources)
        // Regent's replies open actions on long press, like the user's own messages.
        val turn = @Composable {
            ActivityTurn(message.parts, regent = regent, compact = !isLatest, workedSeconds = message.workedSeconds, citationSources = message.citationSources,
                timestamp = message.timestamp.takeIf { stampBesideWork }, foldOnAppear = foldOnAppear, onBubbleLongPress = { point -> menuAnchor = point; menuBottom = null; view.suzentHaptic(SuzentHaptic.LongPress); menu = true })
        }
        if (regent) {
            val dispatched = remember(message.parts) { linkedChatsFromParts(message.parts) }
            RegentReplyRow(live = false, showHeader = showRegentHeader, content = turn)
            if (dispatched.isNotEmpty() && onOpenChat != null) {
                DispatchReferenceView(dispatched, onOpenChat)
            }
        } else turn()
    }
    message.reaction?.takeIf { it.isNotEmpty() }?.let { reaction ->
        val label = stringResource(R.string.regent_reaction, reaction)
        val dark = isSystemInDarkTheme()
        // Tucked over the bubble's bottom edge like the desktop tapback, using warm tokens.json paper tones.
        Text(reaction, fontSize = PresentationTokens.typeCaption.sp, textAlign = androidx.compose.ui.text.style.TextAlign.Center,
            modifier = Modifier.align(androidx.compose.ui.Alignment.End).padding(top = 10.dp, end = 12.dp)
            .layout { measurable, constraints ->
                val placeable = measurable.measure(constraints)
                val overlap = 18.dp.roundToPx()
                layout(placeable.width, (placeable.height - overlap).coerceAtLeast(0)) { placeable.place(0, -overlap) }
            }
            .background(Color(if (dark) PresentationTokens.card_dark else PresentationTokens.card_light), RoundedCornerShape(50))
            .border(1.dp, suzentLine, RoundedCornerShape(50))
            .widthIn(min = 28.dp).heightIn(min = 24.dp).padding(horizontal = 6.dp, vertical = 2.dp)
            .semantics { contentDescription = label })
    }
    if (message.role in listOf("user", "assistant")) MessageFooter(message, message.timestamp.takeUnless { stampBesideWork }, fallbackModel, canRetry, canEdit, canFork,
        showActions = isLatest, showBot = message.role == "assistant" && botPlacement(message.parts, false, isLatest, regent) == BotPlacement.Footer, menu = menu, menuAnchor = menuAnchor, menuBottom = menuBottom, onMenu = { menu = it },
        onAnchor = { menuAnchor = it; menuBottom = null }, onAction = onAction)
    }
}

@Composable
private fun triggerAlertLabel(alert: TriggerAlert): String = stringResource(when (alert) {
    TriggerAlert.Blocked -> R.string.trigger_blocked
    TriggerAlert.Waiting -> R.string.trigger_waiting
    TriggerAlert.Failed -> R.string.trigger_failed
})

private fun triggerIcon(kind: TriggerKind): Int = when (kind) {
    TriggerKind.Agent -> R.drawable.ic_tool_chat_bubble_left_right
    TriggerKind.Scheduled -> R.drawable.ic_clock
    TriggerKind.Goal -> R.drawable.ic_tool_flag
    TriggerKind.Other -> R.drawable.ic_tool_bolt
}

@Composable
private fun triggerSource(trigger: ParsedTrigger): String = when {
    trigger.kind == TriggerKind.Goal -> stringResource(R.string.trigger_goal)
    trigger.source.isNotEmpty() -> trigger.source
    else -> stringResource(R.string.trigger_other)
}

@Composable
private fun Modifier.triggerToggle(hasDetails: Boolean, expanded: Boolean, minHeight: androidx.compose.ui.unit.Dp = 44.dp, onToggle: () -> Unit): Modifier {
    if (!hasDetails) return this
    val expandedLabel = stringResource(R.string.reminder_expanded)
    val collapsedLabel = stringResource(R.string.reminder_collapsed)
    return clickable(role = androidx.compose.ui.semantics.Role.Button, onClick = onToggle)
        .semantics { stateDescription = if (expanded) expandedLabel else collapsedLabel }
        .heightIn(min = minHeight)
}

private fun Modifier.triggerOpener(hasDetails: Boolean, minHeight: androidx.compose.ui.unit.Dp = 44.dp, onOpen: () -> Unit): Modifier =
    if (!hasDetails) this.heightIn(min = 28.dp)
    else clickable(role = androidx.compose.ui.semantics.Role.Button, onClick = onOpen).heightIn(min = minHeight)

/** A reminder's full text in a sheet: reports run long, and opening them inline pushed the whole chat around. */
@Composable
private fun TriggerSheet(entries: List<TriggerEntry>, sources: List<CitationSource>, dismiss: () -> Unit) {
    val last = entries.last()
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    SuzentDetailSheet(triggerSource(last.trigger), dismiss) {
        Column(Modifier.fillMaxWidth().weight(1f, fill = false).verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 16.dp), verticalArrangement = Arrangement.spacedBy(20.dp)) {
            entries.asReversed().forEach { entry ->
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Icon(painterResource(triggerIcon(entry.trigger.kind)), contentDescription = null, tint = muted, modifier = Modifier.size(13.dp))
                        Text(entry.timestamp?.let { formattedTimestamp(it) } ?: triggerSource(entry.trigger), color = muted, fontSize = PresentationTokens.typeMeta.sp)
                    }
                    if (entry.trigger.body.isNotEmpty())
                        SelectionContainer { MarkdownText(entry.trigger.body, citationSources = sources) }
                }
            }
        }
    }
}

/**
 * What started a turn without the user: another chat's message, a scheduled task, goal mode
 * or a background result. One quiet line; repeats that got no reply arrive merged.
 */
/** The background an ACP client or chat app gave the agent with this prompt, kept out of the bubble like on desktop. */
@Composable
private fun PromptContext(context: String) {
    var open by remember(context) { mutableStateOf(false) }
    Column(horizontalAlignment = androidx.compose.ui.Alignment.End) {
        SuzentTextButton(onClick = { open = !open }, contentPadding = PaddingValues(vertical = 2.dp)) {
            Text(stringResource(R.string.prompt_context, (context.length + 1023) / 1024), fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            SuzentChevron(open, Modifier.padding(start = 4.dp), size = 12.dp)
        }
        if (open) Box(Modifier.fillMaxWidth().heightIn(max = 240.dp).verticalScroll(rememberScrollState())
            .background(MaterialTheme.colorScheme.onSurface.copy(alpha = .05f)).padding(8.dp)) {
            SelectionContainer { Text(context, fontSize = PresentationTokens.typeMeta.sp, fontFamily = FontFamily.Monospace) }
        }
    }
}

/** A message another agent sent while this turn was running: Regent's relays read as the person's request, the rest as triggers. */
@Composable
private fun IncomingMessageRow(text: String, sources: List<CitationSource>) {
    val relayed = parseRegentRequest(text)
    if (relayed == null) { TriggerRowView(listOf(TriggerEntry(parseTrigger(text), null)), sources); return }
    Column(Modifier.fillMaxWidth(), horizontalAlignment = androidx.compose.ui.Alignment.End, verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(if (relayed.quoted) stringResource(R.string.forwarded_by_regent) else stringResource(R.string.sent_by, REGENT_NAME),
            fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Box(Modifier.widthIn(max = 320.dp).clip(userBubbleShape).background(userBubbleFill()).padding(horizontal = 14.dp, vertical = 9.dp)) {
            SelectionContainer { Text(relayed.text, color = MaterialTheme.colorScheme.onSurface, fontSize = PresentationTokens.typeChat.sp, lineHeight = 21.sp) }
        }
        relayed.note?.let { RegentNote(it) }
    }
}

/** What Regent added under the person's words it passed on, quieter than the words themselves. */
@Composable
private fun RegentNote(note: String) {
    var open by remember(note) { mutableStateOf(false) }
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val title = stringResource(R.string.regent_note)
    Row(Modifier.triggerOpener(true) { open = true }, verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Icon(painterResource(R.drawable.ic_tool_chat_bubble_left_right), contentDescription = null, tint = muted, modifier = Modifier.size(14.dp))
        Text(title, fontSize = PresentationTokens.typeMeta.sp, color = muted)
    }
    if (open) SuzentDetailSheet(title, { open = false }) {
        Column(Modifier.fillMaxWidth().weight(1f, fill = false).verticalScroll(rememberScrollState()).padding(20.dp)) {
            SelectionContainer { MarkdownText(note) }
        }
    }
}

/** Consecutive repeats of one trigger, kept together: a stack lists each source once. */
private fun triggerGroups(entries: List<TriggerEntry>): List<List<TriggerEntry>> =
    entries.fold(mutableListOf<MutableList<TriggerEntry>>()) { groups, entry ->
        if (groups.lastOrNull()?.last()?.trigger?.key == entry.trigger.key) groups.last().add(entry) else groups.add(mutableListOf(entry))
        groups
    }

@Composable
private fun TriggerRowView(entries: List<TriggerEntry>, sources: List<CitationSource>) {
    val groups = remember(entries) { triggerGroups(entries) }
    if (groups.size > 1) TriggerStack(groups, sources) else TriggerLine(entries, sources)
}

/** The stack counts the same source groups that open beneath it. */
@Composable
private fun TriggerStack(groups: List<List<TriggerEntry>>, sources: List<CitationSource>) {
    var expanded by remember(groups) { mutableStateOf(false) }
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val alerts = groups.mapNotNull { it.last().trigger.alert }
    val last = groups.last().last()
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth().triggerToggle(true, expanded) { expanded = !expanded },
            verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(painterResource(R.drawable.ic_bell), contentDescription = null, tint = muted, modifier = Modifier.size(15.dp))
            Text(stringResource(R.string.trigger_stack, groups.size), color = MaterialTheme.colorScheme.onSurface,
                fontWeight = FontWeight.Medium, fontSize = PresentationTokens.typeCaption.sp, maxLines = 1)
            if (!expanded && alerts.isNotEmpty()) {
                val status = alerts.distinct().singleOrNull()?.let { triggerAlertLabel(it) } ?: stringResource(R.string.trigger_attention)
                Text(stringResource(R.string.trigger_alert_count, alerts.size, status), color = muted,
                    fontSize = PresentationTokens.typeMeta.sp, modifier = Modifier.weight(1f))
            } else Spacer(Modifier.weight(1f))
            if (!expanded) last.timestamp?.let { Text(formattedTimestamp(it), color = muted, fontSize = PresentationTokens.typeMeta.sp) }
            SuzentChevron(expanded, size = 12.dp, tint = muted)
        }
        androidx.compose.animation.AnimatedVisibility(expanded,
            enter = androidx.compose.animation.expandVertically() + androidx.compose.animation.fadeIn(),
            exit = androidx.compose.animation.shrinkVertically() + androidx.compose.animation.fadeOut()) {
            Column(Modifier.fillMaxWidth().padding(start = 14.dp)) {
                groups.forEach { group -> TriggerLine(group, sources) }
            }
        }
    }
}

@Composable
private fun TriggerLine(entries: List<TriggerEntry>, sources: List<CitationSource>) {
    val last = entries.last()
    var open by remember(entries) { mutableStateOf(false) }
    val hasDetails = entries.any { it.trigger.body.isNotEmpty() }
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth().triggerOpener(hasDetails) { open = true },
            verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Icon(painterResource(triggerIcon(last.trigger.kind)), contentDescription = null, tint = muted, modifier = Modifier.size(15.dp))
            Text(triggerSource(last.trigger), color = MaterialTheme.colorScheme.onSurface, fontWeight = FontWeight.Medium,
                fontSize = PresentationTokens.typeCaption.sp, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f))
            last.trigger.alert?.let { Text(triggerAlertLabel(it), color = muted, fontSize = PresentationTokens.typeMeta.sp) }
            if (entries.size > 1) Text(stringResource(R.string.trigger_count, entries.size), color = muted,
                fontFamily = FontFamily.Monospace, fontSize = PresentationTokens.typeMeta.sp)
            last.timestamp?.let { Text(formattedTimestamp(it), color = muted, fontSize = PresentationTokens.typeMeta.sp) }
        }
        if (open) TriggerSheet(entries, sources) { open = false }
    }
}

/** The trigger a reply answers, as one line at the top of that reply. */
@Composable
fun TriggerReferenceView(entries: List<TriggerEntry>, sources: List<CitationSource>) {
    val last = entries.last()
    var open by remember(entries) { mutableStateOf(false) }
    val hasDetails = entries.any { it.trigger.body.isNotEmpty() }
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth().triggerOpener(hasDetails) { open = true },
            verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Icon(painterResource(R.drawable.ic_redirect), contentDescription = null, tint = muted, modifier = Modifier.size(13.dp))
            Icon(painterResource(triggerIcon(last.trigger.kind)), contentDescription = null, tint = muted, modifier = Modifier.size(13.dp))
            Text(stringResource(R.string.trigger_replies_to, triggerSource(last.trigger)), color = muted,
                fontSize = PresentationTokens.typeLabel.sp, maxLines = 1,
                overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
            if (entries.size > 1) Text(stringResource(R.string.trigger_count, entries.size), color = muted,
                fontFamily = FontFamily.Monospace, fontSize = PresentationTokens.typeMeta.sp)
            last.trigger.alert?.let { Text(triggerAlertLabel(it), color = muted, fontSize = PresentationTokens.typeMeta.sp) }
        }
        if (open) TriggerSheet(entries, sources) { open = false }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MessageFooter(message: DisplayMessage, timestamp: String?, fallbackModel: String?, canRetry: Boolean, canEdit: Boolean,
                          canFork: Boolean, showActions: Boolean, showBot: Boolean, menu: Boolean, menuAnchor: Offset?, menuBottom: Float?,
                          onMenu: (Boolean) -> Unit, onAnchor: (Offset?) -> Unit,
                          onAction: (String, String?) -> Unit) {
    val context = LocalContext.current
    val view = LocalView.current
    var copied by remember(message.text) { mutableStateOf(false) }
    var action by remember { mutableStateOf<String?>(null) }
    var edited by remember(message.text) { mutableStateOf(message.text) }
    var sourcesOpen by remember { mutableStateOf(false) }
    var selecting by remember { mutableStateOf(false) }
    var modelDetails by remember { mutableStateOf<String?>(null) }
    val user = message.role == "user"
    val ink = MaterialTheme.colorScheme.onSurfaceVariant
    val hasText = message.text.isNotBlank()
    val hasSources = !user && message.citationSources.isNotEmpty()
    val hasMenu = hasText || canEdit || canRetry || canFork || hasSources
    val actionsLabel = stringResource(R.string.message_actions)
    LaunchedEffect(copied) { if (copied) { kotlinx.coroutines.delay(1800); copied = false } }
    fun copy() {
        val clipboard = context.getSystemService(android.content.Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
        clipboard.setPrimaryClip(android.content.ClipData.newPlainText("", message.text)); copied = true
        view.suzentHaptic(SuzentHaptic.Light)
    }
    val visible = timestamp != null || showActions || showBot || hasSources
    Box(Modifier.fillMaxWidth().padding(top = if (visible) 10.dp else 0.dp)) {
        var footerCoords by remember { mutableStateOf<LayoutCoordinates?>(null) }
        val footerCoordsState = rememberUpdatedState(footerCoords)
        Row(Modifier.fillMaxWidth(), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            if (showBot) Box(Modifier.width(48.dp).heightIn(min = 48.dp), contentAlignment = androidx.compose.ui.Alignment.CenterStart) {
                // Pending approvals use the rail. The idle footer doesn't need to
                // parse every tool result again to detect newly arriving errors.
                RobotBadge(emptyList(), streaming = false, size = 40.dp)
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(if (showActions || hasSources) 2.dp else 0.dp),
                horizontalAlignment = androidx.compose.ui.Alignment.End) {
            Row(Modifier.fillMaxWidth()
                .onGloballyPositioned { footerCoords = it }
                .pointerInput(hasMenu) {
                    if (!hasMenu) return@pointerInput
                    detectTapGestures(onLongPress = { local ->
                        onAnchor(footerCoordsState.value?.localToWindow(local))
                        view.suzentHaptic(SuzentHaptic.LongPress)
                        onMenu(true)
                    })
                }
                .semantics { if (hasMenu) onLongClick(actionsLabel) { onAnchor(footerCoords?.positionInWindow()); onMenu(true); true } },
                verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp, androidx.compose.ui.Alignment.End)) {
                if (user) Spacer(Modifier.weight(1f))
                if (showActions) {
                    if (hasText) IconButton(modifier = Modifier.size(32.dp), onClick = { copy() }) {
                        Icon(painterResource(if (copied) R.drawable.ic_message_check else R.drawable.ic_message_copy), stringResource(if (copied) R.string.message_copied else R.string.message_copy), Modifier.size(18.dp), tint = ink)
                    }
                    if (hasText) IconButton(modifier = Modifier.size(32.dp), onClick = { shareText(context, message.text) }) {
                        Icon(painterResource(R.drawable.ic_share), stringResource(R.string.message_share), Modifier.size(18.dp), tint = ink)
                    }
                    if (canEdit) IconButton(modifier = Modifier.size(32.dp), onClick = { edited = message.text; action = "edit" }) { Icon(painterResource(R.drawable.ic_chat_rename), stringResource(R.string.message_edit), Modifier.size(18.dp), tint = ink) }
                    if (canRetry) IconButton(modifier = Modifier.size(32.dp), onClick = { action = "retry" }) { Icon(painterResource(R.drawable.ic_message_retry), stringResource(R.string.message_retry), Modifier.size(18.dp), tint = ink) }
                    if (canFork) IconButton(modifier = Modifier.size(32.dp), onClick = { action = "fork" }) { Icon(painterResource(R.drawable.ic_message_fork), stringResource(R.string.message_fork), Modifier.size(18.dp), tint = ink) }
                }
                if (hasSources) TextButton(onClick = { sourcesOpen = true }, contentPadding = PaddingValues(horizontal = 4.dp), shape = RoundedCornerShape(10.dp),
                    modifier = Modifier.widthIn(min = 32.dp).height(32.dp)
                        .semantics(mergeDescendants = true) { contentDescription = context.getString(R.string.message_sources, message.citationSources.size) }) {
                    Icon(painterResource(R.drawable.ic_globe), contentDescription = null, modifier = Modifier.size(14.dp), tint = ink)
                    Spacer(Modifier.width(4.dp))
                    Text("${message.citationSources.size}", fontSize = PresentationTokens.typeMeta.sp, color = ink, maxLines = 1)
                }
            }
            Row(Modifier.fillMaxWidth(), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp, androidx.compose.ui.Alignment.End)) {
                if (user) Spacer(Modifier.weight(1f))
                if (showActions && !user) (message.model ?: fallbackModel)?.takeIf { it.isNotBlank() }?.let { model ->
                    Row(Modifier.weight(1f, fill = false).heightIn(min = 32.dp)
                        .clickable(onClickLabel = stringResource(R.string.message_model)) { modelDetails = model },
                        verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp, androidx.compose.ui.Alignment.End)) {
                        Icon(painterResource(R.drawable.ic_tool_cpu_chip), contentDescription = null, modifier = Modifier.size(12.dp), tint = ink)
                        Text(model.substringAfter('/'), Modifier.weight(1f, fill = false), fontSize = PresentationTokens.typeMeta.sp,
                            fontWeight = FontWeight.Medium, color = ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
                timestamp?.let { raw ->
                    Text(formattedTimestamp(raw), Modifier.widthIn(max = 120.dp), fontSize = PresentationTokens.typeMeta.sp, color = ink,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
        }
        }
        // Your own message: copy, select, and on the latest one edit or regenerate. A reply: copy, select, share,
        // branch and its sources; regenerating a reply stays in the row of icons under the latest one.
        SuzentActionBar(expanded = menu && hasMenu, onDismissRequest = { onMenu(false) }, anchorInWindow = menuAnchor, belowInWindow = menuBottom) {
            if (hasText) {
                SuzentBarItem(stringResource(R.string.menu_copy), R.drawable.ic_message_copy) { onMenu(false); copy() }
                SuzentBarItem(stringResource(R.string.menu_select), R.drawable.ic_tool_document_text) { onMenu(false); selecting = true }
            }
            if (user) {
                if (canEdit) SuzentBarItem(stringResource(R.string.menu_edit), R.drawable.ic_chat_rename) { onMenu(false); edited = message.text; action = "edit" }
                if (canRetry) SuzentBarItem(stringResource(R.string.menu_retry), R.drawable.ic_message_retry) { onMenu(false); action = "retry" }
            } else {
                if (hasText) SuzentBarItem(stringResource(R.string.menu_share), R.drawable.ic_share) { onMenu(false); shareText(context, message.text) }
                if (canFork) SuzentBarItem(stringResource(R.string.menu_fork), R.drawable.ic_message_fork) { onMenu(false); action = "fork" }
                if (hasSources) SuzentBarItem(stringResource(R.string.menu_sources), R.drawable.ic_globe) { onMenu(false); sourcesOpen = true }
            }
        }
    }
    modelDetails?.let { model ->
        SuzentDetailSheet(stringResource(R.string.message_model), dismiss = { modelDetails = null }) {
            SelectionContainer(Modifier.weight(1f, fill = false)) {
                Text(model, Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 16.dp),
                    fontSize = 15.sp, lineHeight = 22.sp, color = MaterialTheme.colorScheme.onSurface)
            }
        }
    }
    action?.let { selected ->
        if (selected == "edit") SuzentInputSheet(title = stringResource(R.string.message_edit), value = edited, onValueChange = { edited = it },
            placeholder = stringResource(R.string.message), saveLabel = stringResource(R.string.send), saveEnabled = edited.isNotBlank(),
            dismiss = { action = null }, save = { onAction("edit", edited); action = null }, multiline = true)
        else {
            val title = stringResource(if (selected == "fork") R.string.message_fork else R.string.message_retry)
            SuzentConfirmDialog(title, stringResource(if (selected == "fork") R.string.message_fork_help else R.string.message_retry_help),
                confirmLabel = title, onConfirm = { onAction(selected, null) }, dismiss = { action = null })
        }
    }
    if (selecting) SuzentDetailSheet(stringResource(R.string.message_select), dismiss = { selecting = false }) {
        // A reply is shown as rendered, not as its Markdown source; its text is selectable here.
        Column(Modifier.weight(1f, fill = false).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 16.dp)) {
            if (user) SelectionContainer {
                Text(message.text, fontSize = PresentationTokens.typeChat.sp, lineHeight = 22.sp, color = MaterialTheme.colorScheme.onSurface)
            } else MarkdownText(message.text, message.citationSources)
        }
    }
    if (sourcesOpen) CitationSourcesSheet(message.citationSources.distinctBy { it.id }, dismiss = { sourcesOpen = false })
}

/**
 * Keeps a fling that runs past the end of a sheet's list from carrying the sheet itself upward, which made it bounce
 * past its height and over the status bar. Downward scroll still reaches the sheet, so dragging it closed works.
 */
private object KeepSheetInPlace : androidx.compose.ui.input.nestedscroll.NestedScrollConnection {
    override fun onPostScroll(consumed: Offset, available: Offset, source: androidx.compose.ui.input.nestedscroll.NestedScrollSource): Offset =
        if (available.y < 0f) Offset(0f, available.y) else Offset.Zero

    override suspend fun onPostFling(consumed: androidx.compose.ui.unit.Velocity, available: androidx.compose.ui.unit.Velocity): androidx.compose.ui.unit.Velocity =
        if (available.y < 0f) androidx.compose.ui.unit.Velocity(0f, available.y) else androidx.compose.ui.unit.Velocity.Zero
}

@Composable
internal fun SuzentDetailHeader(title: String, dismiss: () -> Unit, trailing: @Composable () -> Unit = {}) {
    Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 8.dp, bottom = 4.dp),
        verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(title, Modifier.weight(1f).semantics { heading() }, fontSize = 18.sp, fontWeight = FontWeight.Bold,
            maxLines = 2, overflow = TextOverflow.Ellipsis)
        trailing()
        SuzentIconButton(onClick = dismiss, label = stringResource(R.string.dismiss)) {
            Icon(painterResource(R.drawable.ic_close), contentDescription = null, modifier = Modifier.size(24.dp),
                tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    HorizontalDivider(color = suzentLine)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SuzentDetailSheet(title: String, dismiss: () -> Unit, fixedHeight: Boolean = false, content: @Composable ColumnScope.() -> Unit) {
    val maxHeight = LocalConfiguration.current.screenHeightDp.dp * .85f
    ModalBottomSheet(onDismissRequest = dismiss, containerColor = MaterialTheme.colorScheme.surface,
        contentColor = MaterialTheme.colorScheme.onSurface, shape = suzentSheetShape(), dragHandle = { SuzentSheetHandle() },
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        // A long list gets a fixed height: wrapping it let a fling resize the sheet, and the resize moved the list again.
        Column(Modifier.fillMaxWidth().then(if (fixedHeight) Modifier.height(maxHeight) else Modifier.heightIn(max = maxHeight))
            .nestedScroll(KeepSheetInPlace).imePadding()) {
            SuzentDetailHeader(title, dismiss)
            content()
        }
    }
}

@Composable
private fun CitationSourcesSheet(sources: List<CitationSource>, dismiss: () -> Unit, icons: Map<String, android.graphics.Bitmap> = emptyMap()) {
    val context = LocalContext.current
    SuzentDetailSheet(stringResource(R.string.citation_sources), dismiss) {
        androidx.compose.foundation.lazy.LazyColumn(Modifier.fillMaxWidth().weight(1f, fill = false),
            contentPadding = PaddingValues(horizontal = 20.dp, vertical = 8.dp)) {
            items(sources.size) { index ->
                if (index > 0) HorizontalDivider(color = suzentLine)
                val source = sources[index]
                val uri = remember(source.url) {
                    Uri.parse(source.url).normalizeScheme().takeIf {
                        it.scheme in listOf("http", "https") && !it.host.isNullOrBlank()
                    }
                }
                val open = if (uri == null) Modifier else Modifier.clickable(
                    role = Role.Button, onClickLabel = stringResource(R.string.citation_read)
                ) {
                    androidx.browser.customtabs.CustomTabsIntent.Builder().setShowTitle(true).build().launchUrl(context, uri)
                }
                Column(Modifier.fillMaxWidth().then(open).padding(top = if (uri == null) 16.dp else 0.dp, bottom = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (uri != null) {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            val icon = icons[source.favicon]
                            val muted = MaterialTheme.colorScheme.onSurfaceVariant
                            if (icon != null) Image(icon.asImageBitmap(), null, Modifier.size(16.dp))
                            else Icon(painterResource(R.drawable.ic_globe), null, Modifier.size(16.dp), tint = muted)
                            Text(uri.host.orEmpty().removePrefix("www."), modifier = Modifier.weight(1f),
                                fontSize = 12.sp, color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            CitationMenu(source, uri)
                        }
                    }
                    SelectionContainer {
                        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text(source.title, fontSize = 16.sp, lineHeight = 23.sp, fontWeight = FontWeight.SemiBold)
                            if (source.snippet.isNotBlank()) Text(source.snippet, fontSize = 14.sp, lineHeight = 21.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 6, overflow = TextOverflow.Ellipsis)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun CitationMenu(source: CitationSource, uri: Uri) {
    val context = LocalContext.current
    var expanded by remember(uri) { mutableStateOf(false) }
    Box {
        SuzentIconButton(onClick = { expanded = true }, label = stringResource(R.string.citation_more)) {
            Icon(painterResource(R.drawable.ic_more), null, Modifier.size(20.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            DropdownMenuItem(
                text = { Text(stringResource(R.string.citation_copy)) },
                leadingIcon = { Icon(painterResource(R.drawable.ic_message_copy), null, Modifier.size(18.dp)) },
                onClick = {
                    expanded = false
                    val clipboard = context.getSystemService(android.content.ClipboardManager::class.java)
                    clipboard?.setPrimaryClip(android.content.ClipData.newPlainText(source.title, source.url))
                }
            )
            DropdownMenuItem(
                text = { Text(stringResource(R.string.citation_external)) },
                leadingIcon = { Icon(painterResource(R.drawable.ic_open_external), null, Modifier.size(18.dp)) },
                onClick = {
                    expanded = false
                    context.startActivity(Intent(Intent.ACTION_VIEW, uri))
                }
            )
        }
    }
}

/**
 * Long-press menu with a lighter rounded panel and Suzent's offset shadow.
 *
 * Material's dropdown anchors to the composable it is called from. On a full-width
 * row that is always the same corner, wherever the finger was. [anchorInWindow] is
 * the press in window pixels; without one (TalkBack) the menu sits on the element
 * that opened it. Either way it is shifted to stay inside the safe area.
 */
@Composable
fun SuzentMenu(expanded: Boolean, onDismissRequest: () -> Unit, anchorInWindow: Offset? = null,
               content: @Composable ColumnScope.() -> Unit) =
    SuzentPopupMenu(expanded, onDismissRequest, anchorInWindow, horizontal = false, column = content)

/** A message's actions as one row of icons with short labels, opened by a long press on the bubble. */
@Composable
fun SuzentActionBar(expanded: Boolean, onDismissRequest: () -> Unit, anchorInWindow: Offset? = null, belowInWindow: Float? = null,
                    content: @Composable RowScope.() -> Unit) =
    SuzentPopupMenu(expanded, onDismissRequest, anchorInWindow, horizontal = true, belowY = belowInWindow, row = content)

@Composable
private fun SuzentPopupMenu(expanded: Boolean, onDismissRequest: () -> Unit, anchorInWindow: Offset?, horizontal: Boolean,
                            belowY: Float? = null, column: @Composable ColumnScope.() -> Unit = {}, row: @Composable RowScope.() -> Unit = {}) {
    val density = LocalDensity.current
    val direction = LocalLayoutDirection.current
    val configuration = LocalConfiguration.current
    val scroll = rememberScrollState()
    LaunchedEffect(expanded) { if (expanded) scroll.scrollTo(0) }
    val safe = WindowInsets.safeDrawing
    val insetLeft = safe.getLeft(density, direction)
    val insetTop = safe.getTop(density)
    val insetRight = safe.getRight(density, direction)
    val insetBottom = safe.getBottom(density)
    val margin = with(density) { 8.dp.roundToPx() }
    val windowWidth = with(density) { configuration.screenWidthDp.dp.roundToPx() }
    val windowHeight = with(density) { configuration.screenHeightDp.dp.roundToPx() }
    val maxWidth = with(density) { (windowWidth - insetLeft - insetRight - margin * 2).coerceAtLeast(0).toDp() }
    val maxHeight = with(density) { (windowHeight - insetTop - insetBottom - margin * 2).coerceAtLeast(0).toDp() }
    val pressX = anchorInWindow?.x?.roundToInt()
    val pressY = anchorInWindow?.y?.roundToInt()
    val gap = with(density) { 12.dp.roundToPx() }
    val below = belowY?.roundToInt()
    val provider = remember(pressX, pressY, insetLeft, insetTop, insetRight, insetBottom, margin, horizontal, below) {
        if (horizontal) BarPositionProvider(pressX, pressY, below ?: pressY, insetTop, insetBottom, margin, gap)
        else PressMenuPositionProvider(pressX, pressY, insetLeft, insetTop, insetRight, insetBottom, margin)
    }
    val visibility = remember { MutableTransitionState(false) }
    visibility.targetState = expanded
    if (visibility.currentState || visibility.targetState) Popup(popupPositionProvider = provider, onDismissRequest = onDismissRequest,
        properties = PopupProperties(focusable = true, dismissOnBackPress = true, dismissOnClickOutside = true)) {
        AnimatedVisibility(visibleState = visibility,
            enter = fadeIn(tween(140)) + scaleIn(tween(180, easing = FastOutSlowInEasing), initialScale = .94f),
            exit = fadeOut(tween(100)) + scaleOut(tween(100), targetScale = .97f)) {
            // A light line and soft corners, no offset shadow: it floats over the chat without shouting.
            val shape = RoundedCornerShape(10.dp)
            val frame = Modifier.background(MaterialTheme.colorScheme.surface, shape).border(1.dp, suzentLine, shape)
            if (horizontal) Row(frame.widthIn(max = maxWidth).horizontalScroll(rememberScrollState()).padding(4.dp), content = row)
            else Column(Modifier.width(minOf(200.dp, maxWidth)).heightIn(max = maxHeight).then(frame)
                .verticalScroll(scroll).padding(4.dp), content = column)
        }
    }
}

private class PressMenuPositionProvider(private val pressX: Int?, private val pressY: Int?,
                                       private val insetLeft: Int, private val insetTop: Int,
                                       private val insetRight: Int, private val insetBottom: Int,
                                       private val margin: Int) : PopupPositionProvider {
    override fun calculatePosition(anchorBounds: IntRect, windowSize: IntSize, layoutDirection: LayoutDirection,
                                   popupContentSize: IntSize): IntOffset {
        val anchorX = pressX ?: if (layoutDirection == LayoutDirection.Ltr) anchorBounds.left else anchorBounds.right - popupContentSize.width
        val anchorY = pressY ?: anchorBounds.top
        val placed = placeMenu(anchorX, anchorY, popupContentSize.width, popupContentSize.height,
            windowSize.width, windowSize.height, insetLeft, insetTop, insetRight, insetBottom, margin,
            touchGap = if (pressY != null) margin else 0)
        return IntOffset(placed.x, placed.y)
    }
}

/**
 * Puts an action bar above [top] (the message's top edge or the finger), so neither the finger nor the bar hides the
 * message; below [bottom] when there is no room above. Centred on the press and kept inside the screen.
 */
private class BarPositionProvider(private val pressX: Int?, private val top: Int?, private val bottom: Int?,
                                  private val insetTop: Int, private val insetBottom: Int, private val margin: Int,
                                  private val gap: Int) : PopupPositionProvider {
    override fun calculatePosition(anchorBounds: IntRect, windowSize: IntSize, layoutDirection: LayoutDirection,
                                   popupContentSize: IntSize): IntOffset {
        val x = ((pressX ?: anchorBounds.center.x) - popupContentSize.width / 2)
            .coerceIn(margin, (windowSize.width - margin - popupContentSize.width).coerceAtLeast(margin))
        val above = (top ?: anchorBounds.top) - gap - popupContentSize.height
        val y = if (above >= insetTop + margin) above
            else ((bottom ?: anchorBounds.bottom) + gap).coerceAtMost(windowSize.height - insetBottom - margin - popupContentSize.height)
        return IntOffset(x, y)
    }
}

/** Remember a press in window pixels without consuming it, so clicks, swipes and scrolling still run. */
@Composable
internal fun Modifier.recordPressInWindow(onPress: (Offset) -> Unit): Modifier {
    val callback = rememberUpdatedState(onPress)
    val coordinates = remember { mutableStateOf<LayoutCoordinates?>(null) }
    val coordinatesState = rememberUpdatedState(coordinates.value)
    return this.onGloballyPositioned { coordinates.value = it }.pointerInput(Unit) {
        awaitEachGesture {
            val down = awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
            val point = coordinatesState.value?.localToWindow(down.position) ?: return@awaitEachGesture
            callback.value(point)
        }
    }
}

@Composable
fun SuzentMenuItem(label: String, icon: Int, enabled: Boolean = true, danger: Boolean = false,
                   selected: Boolean = false, action: () -> Unit) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val foreground = (if (danger) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
        .copy(alpha = if (enabled) 1f else DisabledAlpha)
    Row(Modifier.fillMaxWidth()
        .clickable(interactionSource = interaction, indication = LocalIndication.current, enabled = enabled, onClick = action)
        .heightIn(min = 44.dp).padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
        Icon(painterResource(icon), null, tint = foreground, modifier = Modifier.size(18.dp))
        Spacer(Modifier.width(12.dp))
        Text(label, modifier = Modifier.weight(1f), fontSize = 14.sp, fontWeight = FontWeight.Medium, color = foreground)
        if (selected) Icon(painterResource(R.drawable.ic_message_check), null, tint = foreground,
            modifier = Modifier.padding(start = 12.dp).size(18.dp))
    }
}

/** One action in a [SuzentActionBar]: an icon over a short label. */
@Composable
fun SuzentBarItem(label: String, icon: Int, enabled: Boolean = true, action: () -> Unit) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val foreground = MaterialTheme.colorScheme.onSurface.copy(alpha = if (enabled) 1f else DisabledAlpha)
    Column(Modifier.widthIn(min = 56.dp)
        .clickable(interactionSource = interaction, indication = LocalIndication.current, enabled = enabled, role = androidx.compose.ui.semantics.Role.Button, onClick = action)
        .padding(horizontal = 6.dp, vertical = 8.dp), horizontalAlignment = androidx.compose.ui.Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Icon(painterResource(icon), null, tint = foreground, modifier = Modifier.size(20.dp))
        Text(label, fontSize = 11.sp, color = foreground, maxLines = 1)
    }
}

@Composable
fun SuzentMenuDivider() {
    HorizontalDivider(modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp),
        thickness = 1.dp, color = suzentLine)
}

/**
 * A confirmation in the app's own style instead of Material's stock dialog: a soft card, the question and what it
 * does, then Cancel beside the action. A destructive action is red text, anything else the app's main button.
 */
@Composable
fun SuzentConfirmDialog(title: String, message: String, confirmLabel: String, onConfirm: () -> Unit, dismiss: () -> Unit,
                        destructive: Boolean = false, enabled: Boolean = true) {
    androidx.compose.ui.window.Dialog(onDismissRequest = dismiss) {
        Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface, RoundedCornerShape(14.dp)).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(title, fontSize = PresentationTokens.typeSection.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSurface)
            Text(message, fontSize = PresentationTokens.typeChat.sp, lineHeight = 21.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                Box(Modifier.weight(1f)) { SuzentAction(stringResource(R.string.cancel_link), dismiss, quiet = true) }
                Box(Modifier.weight(1f)) {
                    SuzentAction(confirmLabel, { dismiss(); onConfirm() }, prominent = !destructive, destructive = destructive, enabled = enabled)
                }
            }
        }
    }
}

/** Text-input flow (rename, edit and resend): square sheet with title, field and Cancel/Save. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SuzentInputSheet(title: String, value: String, onValueChange: (String) -> Unit, placeholder: String, saveLabel: String,
                     saveEnabled: Boolean, dismiss: () -> Unit, save: () -> Unit, multiline: Boolean = false,
                     errorMessage: String? = null) {
    val focus = remember { FocusRequester() }
    ModalBottomSheet(onDismissRequest = dismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        shape = suzentSheetShape(), dragHandle = { SuzentSheetHandle() }, containerColor = MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().imePadding().padding(horizontal = PresentationTokens.spacePage.dp).padding(bottom = PresentationTokens.spacePage.dp),
            verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
            LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            SuzentTextInput(value, onValueChange, placeholder, Modifier.focusRequester(focus), multiline = multiline)
            if (errorMessage != null) Text(errorMessage, color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                SuzentTextButton(onClick = dismiss) { Text(stringResource(android.R.string.cancel)) }
                SuzentTextButton(onClick = save, enabled = saveEnabled) { Text(saveLabel, fontWeight = FontWeight.SemiBold) }
            }
        }
    }
}

/**
 * The one toast shape: a rounded, borderless pill with a soft shadow, a leading icon, the message and
 * an optional text action. Errors tint it red; other notices use the inverse surface.
 */
@Composable
fun SuzentToast(message: String, icon: Int, modifier: Modifier = Modifier, error: Boolean = false,
                actionLabel: String? = null, actionColor: Color? = null, onAction: () -> Unit = {}) {
    val dark = isSystemInDarkTheme()
    val shape = RoundedCornerShape(16.dp)
    val fill = when {
        error -> Color(if (dark) PresentationTokens.error_surface_dark else PresentationTokens.error_surface)
        dark -> MaterialTheme.colorScheme.surface
        else -> MaterialTheme.colorScheme.onSurface
    }
    val ink = if (error || dark) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.background
    Row(modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 10.dp)
        .shadow(10.dp, shape, ambientColor = Color.Black.copy(alpha = .25f), spotColor = Color.Black.copy(alpha = .25f))
        .background(fill, shape).heightIn(min = 52.dp).padding(start = 16.dp, end = if (actionLabel != null) 4.dp else 16.dp)
        .semantics(mergeDescendants = true) { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite },
        verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
        Icon(painterResource(icon), contentDescription = null, modifier = Modifier.size(18.dp),
            tint = if (error) MaterialTheme.colorScheme.error else ink)
        Text(message, Modifier.weight(1f).padding(start = 12.dp, top = 14.dp, bottom = 14.dp), color = ink,
            fontSize = 14.sp, lineHeight = 20.sp)
        if (actionLabel != null) SuzentTextButton(onClick = onAction, modifier = Modifier.heightIn(min = 44.dp)) {
            Text(actionLabel, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = actionColor ?: ink)
        }
    }
}

/** Shows [MobileModel.error] as a [SuzentToast] that slides up, then leaves after 6 s (longer if accessibility asks). */
@Composable
fun SuzentErrorHost(model: MobileModel, modifier: Modifier = Modifier) {
    val accessibility = LocalAccessibilityManager.current
    val dismissLabel = stringResource(R.string.dismiss)
    val motion = android.animation.ValueAnimator.areAnimatorsEnabled()
    var shown by remember { mutableStateOf<String?>(null) }
    var visible by remember { mutableStateOf(false) }
    LaunchedEffect(model.error) {
        val message = model.error
        if (message == null) { visible = false; return@LaunchedEffect }
        // A new message while one is up swaps in place; the text stays put while the toast animates out.
        shown = message
        visible = true
        kotlinx.coroutines.delay(accessibility?.calculateRecommendedTimeoutMillis(6000L, false, true, true) ?: 6000L)
        if (model.error == message) model.error = null
    }
    AnimatedVisibility(visible, modifier,
        enter = if (motion) fadeIn(tween(160)) + slideInVertically(spring(dampingRatio = .85f, stiffness = 500f)) { it } else fadeIn(tween(0)),
        exit = if (motion) fadeOut(tween(140)) + slideOutVertically(tween(180)) { it / 2 } else fadeOut(tween(0))) {
        SuzentToast(shown.orEmpty(), R.drawable.ic_alert, error = true, actionLabel = dismissLabel) {
            if (model.error == shown) model.error = null
        }
    }
}


@Composable
fun SuzentTextButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    contentPadding: PaddingValues = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
    content: @Composable RowScope.() -> Unit,
) {
    TextButton(onClick = onClick, modifier = modifier, enabled = enabled, shape = RoundedCornerShape(12.dp), contentPadding = contentPadding,
        colors = ButtonDefaults.textButtonColors(contentColor = MaterialTheme.colorScheme.onSurface,
            disabledContentColor = MaterialTheme.colorScheme.onSurface.copy(alpha = DisabledAlpha)), content = content)
}

@Composable
fun SuzentAction(label: String, onClick: () -> Unit, prominent: Boolean = false, enabled: Boolean = true, compact: Boolean = false, quiet: Boolean = false,
                 destructive: Boolean = false, leadingIcon: Int? = null) {
    // A soft rounded fill, like SuzentSoftAction: the desktop's black frame and offset shadow read as a box on a phone.
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val plate = RoundedCornerShape(MobileRadius.control)
    val fill = when {
        prominent -> MaterialTheme.colorScheme.primary
        quiet -> Color.Transparent
        else -> suzentSelection
    }
    Row((if (compact) Modifier else Modifier.fillMaxWidth())
        .alpha(if (!enabled) DisabledAlpha else if (pressed) .82f else 1f)
        .clip(plate).background(fill)
        .clickable(interactionSource = interaction, indication = null, enabled = enabled, role = androidx.compose.ui.semantics.Role.Button, onClick = onClick)
        .heightIn(min = if (compact) PresentationTokens.controlHeight.dp else 48.dp)
        .padding(horizontal = (if (compact) PresentationTokens.spaceMedium else PresentationTokens.spacePage).dp, vertical = PresentationTokens.spaceSmall.dp),
        horizontalArrangement = Arrangement.Center, verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
        val foreground = if (destructive) MaterialTheme.colorScheme.error else if (prominent) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface
        if (leadingIcon != null) Icon(painterResource(leadingIcon), contentDescription = null, tint = foreground,
            modifier = Modifier.padding(end = 6.dp).size(18.dp))
        Text(label, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold, color = foreground)
    }
}

/** A content placeholder whose soft highlight sweeps across while something loads; still when animations are off. */
@Composable
fun SuzentShimmer(modifier: Modifier = Modifier, shape: androidx.compose.ui.graphics.Shape = RoundedCornerShape(MobileRadius.media)) {
    val motion = remember { android.animation.ValueAnimator.areAnimatorsEnabled() }
    val base = suzentSelection
    val glow = MaterialTheme.colorScheme.onSurface.copy(alpha = .06f).compositeOver(base)
    val sweep = if (motion) androidx.compose.animation.core.rememberInfiniteTransition(label = "shimmer").animateFloat(-1f, 2f,
        androidx.compose.animation.core.infiniteRepeatable(tween(1300, easing = androidx.compose.animation.core.LinearEasing)), label = "sweep").value else -1f
    Box(modifier.clip(shape).drawBehind {
        drawRect(base)
        if (motion) {
            val width = size.width
            drawRect(Brush.linearGradient(listOf(base, glow, base),
                start = Offset(width * sweep - width * .5f, 0f), end = Offset(width * sweep + width * .5f, size.height * .3f)))
        }
    })
}

/** Plain icon control: 44 target, no border or shadow, quiet pressed fill (desktop header icons). */
@Composable
fun SuzentIconButton(onClick: () -> Unit, label: String, modifier: Modifier = Modifier, enabled: Boolean = true,
                     content: @Composable () -> Unit) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    Box(modifier.size(PresentationTokens.controlHeight.dp).alpha(if (enabled) 1f else DisabledAlpha)
        .clickable(interactionSource = interaction, indication = LocalIndication.current, enabled = enabled,
            role = androidx.compose.ui.semantics.Role.Button, onClick = onClick)
        .semantics { contentDescription = label },
        contentAlignment = androidx.compose.ui.Alignment.Center) {
        CompositionLocalProvider(LocalContentColor provides MaterialTheme.colorScheme.onSurface) { content() }
    }
}

/** Plain navigation row, mirroring the desktop sidebar's New chat row: icon, label, hover fill. */
@Composable
fun SuzentRowButton(label: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true,
                    leadingIcon: Int? = null) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    Row(modifier.fillMaxWidth().alpha(if (enabled) 1f else DisabledAlpha)
        .clickable(interactionSource = interaction, indication = LocalIndication.current, enabled = enabled,
            role = androidx.compose.ui.semantics.Role.Button, onClick = onClick)
        .heightIn(min = 40.dp)
        .padding(horizontal = 8.dp, vertical = 6.dp),
        verticalAlignment = androidx.compose.ui.Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        if (leadingIcon != null) Icon(painterResource(leadingIcon), null,
            tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(18.dp))
        Text(label, fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.Medium,
            color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
    }
}

@Composable
fun SuzentTextInput(value: String, onValueChange: (String) -> Unit, placeholder: String, modifier: Modifier = Modifier, multiline: Boolean = false) {
    val interaction = remember { MutableInteractionSource() }
    val focused by interaction.collectIsFocusedAsState()
    androidx.compose.foundation.text.BasicTextField(value, onValueChange, singleLine = !multiline,
        minLines = if (multiline) 3 else 1, maxLines = if (multiline) 6 else 1, interactionSource = interaction,
        textStyle = MaterialTheme.typography.bodyMedium.copy(color = MaterialTheme.colorScheme.onSurface),
        cursorBrush = androidx.compose.ui.graphics.SolidColor(MaterialTheme.colorScheme.onSurface),
        modifier = modifier.fillMaxWidth()
            .background(MaterialTheme.colorScheme.surface, RoundedCornerShape(MobileRadius.control))
            .border(if (focused) 1.5.dp else 1.dp, if (focused) suzentLink else suzentLine,
                RoundedCornerShape(MobileRadius.control))
            .heightIn(min = PresentationTokens.controlHeight.dp).padding(PresentationTokens.spaceMedium.dp),
        decorationBox = { input -> Box { if (value.isEmpty()) Text(placeholder, color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = PresentationTokens.typeControl.sp); input() } })
}

@Composable
fun SuzentEmptyState(message: String, icon: Int, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth().padding(horizontal = 32.dp, vertical = 36.dp),
        horizontalAlignment = androidx.compose.ui.Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Icon(painterResource(icon), contentDescription = null, modifier = Modifier.size(32.dp),
            tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.75f))
        Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = PresentationTokens.typeCaption.sp,
            textAlign = androidx.compose.ui.text.style.TextAlign.Center)
    }
}

@Composable
fun SuzentWordmark(leading: Boolean = false) {
    Row(Modifier.fillMaxWidth().heightIn(min = PresentationTokens.controlHeight.dp).padding(vertical = 6.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp,
            if (leading) androidx.compose.ui.Alignment.Start else androidx.compose.ui.Alignment.CenterHorizontally),
        verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
        Box(Modifier.size(10.dp).background(MaterialTheme.colorScheme.onSurface))
        Text("SUZENT", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Black)
        Box(Modifier.size(10.dp).background(MaterialTheme.colorScheme.onSurface))
    }
}

/**
 * Streamed text as it should read: arrivals come in 50 ms bursts, so the shown prefix glides toward the received
 * text instead, never more than about a quarter second behind it.
 */
@Composable
private fun pacedText(target: String, live: Boolean): String {
    if (!android.animation.ValueAnimator.areAnimatorsEnabled()) return target
    val latest by rememberUpdatedState(target)
    val streaming by rememberUpdatedState(live)
    // Opening a chat mid-reply shows what already arrived rather than typing it out again.
    var shown by remember { mutableIntStateOf(if (live && target.length < 80) 0 else target.length) }
    LaunchedEffect(Unit) {
        var last = 0L
        var pending = 0.0
        var carry = 0.0
        while (streaming || shown < latest.length) withFrameNanos { now ->
            val dt = if (last == 0L) 1.0 / 60 else (now - last) / 1e9
            last = now
            val goal = latest.length
            if (shown > goal) shown = goal
            val backlog = goal - shown
            if (backlog <= 0) return@withFrameNanos
            carry += maxOf(120.0, backlog / .25) * dt
            pending += dt
            // About 30 updates a second: each one lays the markdown out again.
            if (pending < 1.0 / 30 && backlog > 1) return@withFrameNanos
            pending = 0.0
            val step = carry.toInt().coerceAtLeast(1)
            carry -= step
            var next = minOf(goal, shown + step)
            if (next in 1 until goal && Character.isHighSurrogate(latest[next - 1])) next++
            shown = next
        }
    }
    return if (shown >= target.length) target else target.substring(0, shown)
}

@Composable
private fun ActivityText(text: String, citationSources: List<CitationSource>, regent: Boolean,
                         onBubbleLongPress: ((Offset) -> Unit)?, regentItem: Boolean = false) {
    // Desktop-aligned borderless full-width prose for Regent; long press still opens reply actions.
    val bubbleMenu = onBubbleLongPress
    val bubbleMenuState = rememberUpdatedState(bubbleMenu)
    var bubbleCoords by remember { mutableStateOf<LayoutCoordinates?>(null) }
    val bubbleCoordsState = rememberUpdatedState(bubbleCoords)
    Box(Modifier.fillMaxWidth()
        .onGloballyPositioned { bubbleCoords = it }
        .then(if (regent && bubbleMenu != null) Modifier.pointerInput(Unit) {
            detectTapGestures(onLongPress = { local ->
                val menu = bubbleMenuState.value ?: return@detectTapGestures
                menu(bubbleCoordsState.value?.localToWindow(local) ?: return@detectTapGestures)
            })
        } else Modifier)) {
        MarkdownText(text, citationSources, onLongPress = bubbleMenu)
    }
}

@Composable
fun ActivityContent(parts: List<MessagePart>, live: Boolean, citationSources: List<CitationSource> = emptyList(), regent: Boolean = false,
                    onBubbleLongPress: ((Offset) -> Unit)? = null, showBot: Boolean = false) {
    val chunks = remember(parts) { activityChunks(parts) }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        chunks.forEachIndexed { index, chunk ->
            key(index) {
                if (chunk.first().type == "text") {
                    ActivityText(pacedText(chunk.first().text, live), citationSources, regent, onBubbleLongPress, regentItem = chunk.first().regentBubble)
                }
                else if (chunk.first().type == "a2ui") chunk.first().surface?.let { SurfaceBlock(it) }
                else if (chunk.first().type == "incoming-message") IncomingMessageRow(chunk.first().text, citationSources)
                else ActivityRail(chunk, live, index == chunks.lastIndex, expansionKey = railChunkKey(chunk, index), showBot = showBot)
            }
        }
    }
}

@Composable
fun ApprovalCards(model: MobileModel) {
    val canDecide = model.device?.permissions?.approveTools == true
    Column(verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceSmall.dp)) {
        model.pendingApprovals.forEach { request -> key(request.id) { ApprovalCard(model, request, canDecide, Modifier.weight(1f, fill = false)) } }
        val muted = MaterialTheme.colorScheme.onSurfaceVariant
        if (!canDecide) Text(stringResource(R.string.approval_desktop_only), fontSize = PresentationTokens.typeMeta.sp, color = muted)
        else if (model.pendingApprovals.size > 1) Text(stringResource(R.string.approval_batch), fontSize = PresentationTokens.typeMeta.sp, color = muted)
    }
}

/** One pending tool call: what it is, what it will run with, and the choices, laid out like the tool step it becomes. */
@Composable
private fun ApprovalCard(model: MobileModel, request: ApprovalRequest, canDecide: Boolean, modifier: Modifier = Modifier) {
    val view = LocalView.current
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val input = remember(request.toolName, request.args) { toolPreview(request.toolName, request.args, "").input }
    var showAll by remember { mutableStateOf(false) }
    var overflowing by remember { mutableStateOf(false) }
    // Framed like the composer below it: a light line and soft corners, no offset shadow.
    val shape = RoundedCornerShape(8.dp)
    val chosen = model.approvalChoices[request.id]
    Column(modifier.fillMaxWidth().clip(shape).background(MaterialTheme.colorScheme.surface)
        .border(1.dp, suzentLine, shape).padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Box(Modifier.size(28.dp).background(suzentYellow(), RoundedCornerShape(6.dp)), contentAlignment = androidx.compose.ui.Alignment.Center) {
                ToolIconImage(request.toolName, Color.Black)
            }
            Text(approvalToolTitle(request.toolName), fontWeight = FontWeight.SemiBold, fontSize = PresentationTokens.typeControl.sp,
                maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
        }
        // Only the details and the reason scroll, in whatever height is left: the tool's name above and the choices below always stay in view.
        Column(Modifier.fillMaxWidth().weight(1f, fill = false).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        val main = input?.main?.takeIf(String::isNotEmpty) ?: request.args.takeIf { input == null }?.trim().orEmpty()
        if (main.isNotEmpty()) {
            val code = input?.code ?: true
            SelectionContainer {
                Text(main, Modifier.fillMaxWidth().then(if (code) Modifier.background(MaterialTheme.colorScheme.onSurface.copy(alpha = .05f), RoundedCornerShape(6.dp)).padding(8.dp) else Modifier),
                    fontFamily = if (code) FontFamily.Monospace else FontFamily.Default, fontSize = (if (code) PresentationTokens.typeMeta else PresentationTokens.typeLabel).sp,
                    lineHeight = 18.sp, maxLines = if (showAll) Int.MAX_VALUE else 4, overflow = TextOverflow.Ellipsis,
                    onTextLayout = { if (!showAll) overflowing = it.hasVisualOverflow })
            }
        }
        input?.fields?.let { fields ->
            (if (showAll) fields else fields.take(3)).forEach { (label, value) ->
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(label, fontSize = PresentationTokens.typeMeta.sp, color = muted, modifier = Modifier.width(84.dp), maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(value, fontSize = PresentationTokens.typeMeta.sp, maxLines = if (showAll) Int.MAX_VALUE else 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                }
            }
        }
        val change = remember(request.toolName, request.args) { approvalChange(request.toolName, request.args) }
        change?.let { diff ->
            val lines = if (showAll) diff.lines else diff.lines.take(8)
            Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.onSurface.copy(alpha = .05f), RoundedCornerShape(6.dp))
                .horizontalScroll(rememberScrollState()).padding(vertical = 6.dp)) {
                lines.forEach { line ->
                    val tint = when (line.kind) { '+' -> Color(0xFF2E7D32); '-' -> MaterialTheme.colorScheme.error; else -> Color.Transparent }
                    Text("${line.kind} ${line.text}", fontSize = PresentationTokens.typeMeta.sp, lineHeight = 17.sp, fontFamily = FontFamily.Monospace,
                        color = if (line.kind == ' ') muted else MaterialTheme.colorScheme.onSurface,
                        modifier = Modifier.background(tint.copy(alpha = if (line.kind == ' ') 0f else .14f)).padding(horizontal = 8.dp))
                }
                val hidden = diff.lines.size - lines.size + diff.more
                if (hidden > 0) Text(stringResource(R.string.tool_more, hidden), fontSize = PresentationTokens.typeMeta.sp, color = muted, modifier = Modifier.padding(horizontal = 8.dp))
            }
        }
        // The summary above trims long values; everything being authorised stays one tap away, untrimmed.
        if (showAll && input != null) Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(stringResource(R.string.activity_input).uppercase(), fontSize = 10.sp, fontWeight = FontWeight.SemiBold, color = muted)
            SelectionContainer {
                Text(request.args, Modifier.fillMaxWidth()
                    .background(MaterialTheme.colorScheme.onSurface.copy(alpha = .05f), RoundedCornerShape(6.dp)).padding(8.dp),
                    fontFamily = FontFamily.Monospace, fontSize = PresentationTokens.typeMeta.sp, lineHeight = 17.sp)
            }
        }
        // An inline link flush with the details: a TextButton's 40dp minimum height and centred label left it floating off the left edge.
        if (input != null || overflowing || showAll) Text(stringResource(if (showAll) R.string.approval_show_less else R.string.approval_show_all),
            fontSize = PresentationTokens.typeLabel.sp, fontWeight = FontWeight.SemiBold, color = suzentLink,
            modifier = Modifier.clip(RoundedCornerShape(4.dp))
                .clickable(role = androidx.compose.ui.semantics.Role.Button) { showAll = !showAll }.padding(vertical = 2.dp))
        // A long reason scrolls with the details; held outside, it took the height and left the command a clipped sliver.
        if (request.reason.isNotEmpty()) Row(Modifier.height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.width(3.dp).fillMaxHeight().background(suzentYellow()))
            Text(request.reason, fontSize = PresentationTokens.typeMeta.sp, color = muted)
        }
        }
        if (canDecide && request.actions.isNotEmpty()) {
            // Allow sits last, under the thumb; choices with long ACP labels stack instead of squeezing.
            val actions = request.actions.sortedBy { it.behavior == "allow" }
            val row = actions.size <= 2 && actions.all { it.label.length <= 16 }
            val button: @Composable (ApprovalAction, Modifier) -> Unit = { action, modifier ->
                val allow = action.behavior == "allow"
                val buttonShape = RoundedCornerShape(8.dp)
                val ink = if (allow) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface
                Row(modifier.heightIn(min = 40.dp).clip(buttonShape)
                    .background(if (allow) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surface)
                    .then(if (allow) Modifier else Modifier.border(1.dp, suzentLine, buttonShape))
                    // The tapped choice stays lit with a spinner while it is sent; the others step back.
                    .alpha(if (model.checkingApprovals || model.approvalBusy && chosen != action.id) DisabledAlpha else 1f)
                    .clickable(enabled = !model.approvalBusy && !model.checkingApprovals, role = androidx.compose.ui.semantics.Role.Button) {
                        view.suzentHaptic(if (allow) SuzentHaptic.Confirm else SuzentHaptic.Reject)
                        model.chooseApproval(request, action)
                    }.padding(horizontal = 12.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.Center, verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    if (chosen == action.id && model.approvalBusy) CircularProgressIndicator(Modifier.padding(end = 6.dp).size(14.dp), color = ink, strokeWidth = 2.dp)
                    else if (chosen == action.id) Icon(painterResource(R.drawable.ic_message_check), null, Modifier.padding(end = 6.dp).size(16.dp), tint = ink)
                    Text(action.label.ifBlank { stringResource(if (allow) R.string.allow_once else R.string.reject_tool) },
                        color = ink, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
            }
            if (row) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { actions.forEach { button(it, Modifier.weight(1f)) } }
            else Column(verticalArrangement = Arrangement.spacedBy(6.dp)) { actions.forEach { button(it, Modifier.fillMaxWidth()) } }
        }
    }
}

internal fun approvalToolTitle(tool: String): String =
    canonicalActivityTool(tool).replace('_', ' ').trim().replaceFirstChar { it.uppercase() }.ifEmpty { tool }


@Composable
fun GreetingCube(engaged: Boolean, modifier: Modifier = Modifier) {
    val reduced = !android.animation.ValueAnimator.areAnimatorsEnabled()
    val seconds = remember { mutableDoubleStateOf(0.0) }
    val orbits = remember { GreetingOrbitState() }
    val engagedNow by rememberUpdatedState(engaged)
    LaunchedEffect(reduced) {
        if (reduced) return@LaunchedEffect
        var previous = 0L
        while (true) withFrameNanos { now ->
            val dt = if (previous != 0L) minOf((now - previous) / 1_000_000_000.0, .05) else 0.0
            previous = now
            orbits.step(engagedNow, dt)
            seconds.doubleValue += dt
        }
    }
    if (reduced) orbits.settle(engaged)
    val ink = MaterialTheme.colorScheme.onSurface.toArgb().toLong() and 0xFFFFFFFFL
    val dark = MaterialTheme.colorScheme.background.luminance() < 0.5f
    val haloAlpha by animateFloatAsState(if (engaged) 1f else 0.6f, tween(600), label = "greetingHalo")
    Canvas(modifier) {
        // Desktop halo: a faint glow behind the cube that brightens while engaged.
        val haloRadius = size.minDimension * 0.5f
        drawCircle(Brush.radialGradient(listOf((if (dark) Color.White.copy(alpha = .07f) else Color.Black.copy(alpha = .055f)), Color.Transparent),
            center = Offset(size.width / 2, size.height * 0.45f), radius = haloRadius * (if (engaged) 1.08f else 1f)),
            radius = haloRadius * 1.08f, center = Offset(size.width / 2, size.height * 0.45f), alpha = haloAlpha)
        val marks = GreetingCubeScene.frame(seconds.doubleValue, engaged, reduced, ink, dark, orbits)
        scale(size.width / 160f, size.height / 160f, pivot = Offset.Zero) {
            marks.forEach { mark ->
                val path = androidx.compose.ui.graphics.Path().apply {
                    mark.points.forEachIndexed { i, p -> if (i == 0) moveTo(p.x.toFloat(), p.y.toFloat()) else lineTo(p.x.toFloat(), p.y.toFloat()) }
                    if (!mark.open && mark.points.size > 2) close()
                }
                val color = Color(mark.color).copy(alpha = mark.alpha.toFloat())
                val to = mark.gradientTo
                when {
                    mark.stroke -> drawPath(path, color, style = Stroke(mark.width.toFloat(), cap = StrokeCap.Round, join = StrokeJoin.Round))
                    to != null -> {
                        val bounds = path.getBounds()
                        drawPath(path, Brush.linearGradient(listOf(color, Color(to).copy(alpha = mark.alpha.toFloat())),
                            start = bounds.topLeft, end = bounds.bottomRight))
                    }
                    else -> drawPath(path, color)
                }
            }
        }
    }
}

/**
 * A rounded, borderless, shadowless button for onboarding and connection screens, where the framed
 * [SuzentAction] reads as a hard box. Prominent fills with brand blue; otherwise a quiet tint.
 */
@Composable
fun SuzentSoftAction(label: String, onClick: () -> Unit, modifier: Modifier = Modifier, prominent: Boolean = false,
                     enabled: Boolean = true, container: Color? = null, content: Color? = null) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val shape = RoundedCornerShape(14.dp)
    val fill = container ?: if (prominent) MaterialTheme.colorScheme.primary else suzentSelection
    val ink = content ?: if (prominent) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface
    Box(modifier.heightIn(min = 52.dp).alpha(if (!enabled) DisabledAlpha else if (pressed) 0.82f else 1f)
        .background(fill, shape).clip(shape)
        .clickable(interactionSource = interaction, indication = null, enabled = enabled,
            role = androidx.compose.ui.semantics.Role.Button, onClick = onClick)
        .padding(horizontal = 20.dp, vertical = 12.dp), contentAlignment = androidx.compose.ui.Alignment.Center) {
        Text(label, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = ink, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
    }
}

@Composable
fun SuzentSelectionTrigger(value: String, onClick: () -> Unit, enabled: Boolean = true, prefix: String? = null) {
    val outline = MaterialTheme.colorScheme.onSurfaceVariant
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val plate = androidx.compose.foundation.shape.CircleShape
    Row(Modifier.alpha(if (!enabled) DisabledAlpha else if (pressed) .82f else 1f)
        .clip(plate).background(suzentSelection)
        .clickable(interactionSource = interaction, indication = null, enabled = enabled, role = androidx.compose.ui.semantics.Role.Button, onClick = onClick)
        .heightIn(min = 40.dp).padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (prefix != null) Text(prefix, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
        Text(value, Modifier.weight(1f, fill = false), fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.MiddleEllipsis)
        Icon(painterResource(R.drawable.ic_chevron_down), contentDescription = null, tint = outline, modifier = Modifier.size(14.dp))
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SuzentSelectionPanel(title: String, options: List<Pair<String, String>>, selected: String, dismiss: () -> Unit, modelPicker: Boolean = false, defaultModel: String? = null,
    starredModels: Set<String> = emptySet(), canManageModels: Boolean = false, modelsBusy: Boolean = false,
    modelsError: String? = null, refreshModels: () -> Unit = {}, toggleStar: (String) -> Unit = {}, choose: (String) -> Unit) {
    var query by remember { mutableStateOf("") }
    val filtered = options.filter { it.first.isEmpty() || query.isBlank() || it.second.contains(query.trim(), ignoreCase = true) }
    val preferences = LocalContext.current.getSharedPreferences("suzent.modelPicker", android.content.Context.MODE_PRIVATE)
    var collapsedGroups by remember { mutableStateOf(preferences.getStringSet("collapsedGroups", emptySet())?.toSet() ?: emptySet()) }
    val fallbackGroup = stringResource(R.string.models_group)
    val favoritesTitle = stringResource(R.string.favorite_models)
    val groups = if (modelPicker) {
        listOf("" to filtered.filter { it.first.isEmpty() }) +
            filtered.filter { it.first in starredModels }.takeIf { it.isNotEmpty() }?.let { listOf(favoritesTitle to it) }.orEmpty() +
            filtered.filter { it.first.isNotEmpty() }
            .groupBy { if ('/' in it.first) it.first.substringBefore('/') else fallbackGroup }
            .toSortedMap().map { it.key to it.value }
    } else listOf("" to options)
    SuzentDetailSheet(title, dismiss, fixedHeight = modelPicker) {
        if (modelPicker) {
            Column(Modifier.padding(horizontal = 20.dp, vertical = 12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(stringResource(R.string.model_selection_scope), fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (modelsError != null) {
                    Text(modelsError, color = MaterialTheme.colorScheme.error, modifier = Modifier.semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
                    TextButton(onClick = refreshModels, enabled = !modelsBusy) { Text(stringResource(R.string.retry_models)) }
                }
                OutlinedTextField(value = query, onValueChange = { query = it }, singleLine = true,
                    placeholder = { Text(stringResource(R.string.search_models)) }, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(MobileRadius.control))
            }
        }
        androidx.compose.foundation.lazy.LazyColumn(Modifier.fillMaxWidth().weight(1f, fill = modelPicker)) {
            if (modelPicker && filtered.none { it.first.isNotEmpty() }) {
                item { Text(stringResource(R.string.no_matching_models), Modifier.padding(16.dp)) }
            }
            groups.forEach { (group, entries) ->
                val expanded = group.isEmpty() || query.isNotBlank() || group !in collapsedGroups
                if (group.isNotEmpty()) item {
                    val expandedLabel = stringResource(if (expanded) R.string.models_expanded else R.string.models_collapsed)
                    Row(Modifier.fillMaxWidth().clickable(enabled = query.isBlank()) {
                        collapsedGroups = if (group in collapsedGroups) collapsedGroups - group else collapsedGroups + group
                        preferences.edit().putStringSet("collapsedGroups", collapsedGroups).apply()
                    }.semantics { stateDescription = expandedLabel }.heightIn(min = 48.dp).padding(16.dp),
                        verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                        SuzentChevron(expanded, modifier = Modifier.padding(end = 12.dp), size = 14.dp,
                            tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(group, Modifier.weight(1f), fontSize = 13.sp, fontWeight = FontWeight.SemiBold, fontFamily = FontFamily.Monospace)
                        Text(entries.size.toString(), fontSize = 13.sp)
                    }
                }
                if (expanded) items(entries.size) { index ->
                    val (id, label) = entries[index]
                    val active = id == selected
                    Row(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface),
                        verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                        Row(Modifier.weight(1f).selectable(selected = active, onClick = { choose(id) }, role = androidx.compose.ui.semantics.Role.RadioButton)
                            .heightIn(min = 48.dp).padding(16.dp), verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(if (modelPicker && id.isNotEmpty()) label.substringAfter('/') else label,
                                fontSize = 15.sp, fontWeight = if (active) FontWeight.SemiBold else FontWeight.Normal,
                                color = MaterialTheme.colorScheme.onSurface)
                            if (modelPicker && id.isEmpty() && defaultModel != null) {
                                Text(defaultModel, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                        if (active) Icon(painterResource(R.drawable.ic_message_check), contentDescription = null, tint = MaterialTheme.colorScheme.onSurface, modifier = Modifier.size(18.dp).background(suzentYellow(), androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.badge)))
                        }
                        if (modelPicker && id.isNotEmpty() && canManageModels) {
                            val starred = id in starredModels
                            val favoriteAction = stringResource(if (starred) R.string.remove_model_favorite else R.string.add_model_favorite)
                            TextButton(onClick = { toggleStar(id) }, enabled = !modelsBusy,
                                modifier = Modifier.sizeIn(minWidth = 48.dp, minHeight = 48.dp).semantics {
                                    contentDescription = "$favoriteAction: $label"
                                }) {
                                Text(if (starred) "★" else "☆", color = MaterialTheme.colorScheme.onSurface)
                            }
                        }
                    }
                    HorizontalDivider(Modifier.padding(horizontal = 20.dp), color = suzentLine)
                }
            }
        }
    }
}


private fun reconnectSample(phase: Float, vararg frames: Pair<Float, Float>): Float {
    for (index in 1 until frames.size) {
        if (phase <= frames[index].first) {
            val (start, from) = frames[index - 1]
            val (end, to) = frames[index]
            val t = ((phase - start) / (end - start)).coerceIn(0f, 1f)
            return from + (to - from) * t * t * (3f - 2f * t)
        }
    }
    return frames.last().second
}

private class DampedSpring(value: Float, private val k: Float = 130f, private val d: Float = 15f) {
    var x = value
    var target = value
    var v = 0f
    fun step(dt: Float): Float {
        val f = -k * (x - target) - d * v
        v += f * dt
        x += v * dt
        return x
    }
    fun impulse(dv: Float) { v += dv }
}

private fun androidx.compose.ui.graphics.drawscope.DrawScope.drawReconnectNode(
    cx: Float, cy: Float, boxSize: Float, gaze: Float, eyeY: Float, blink: Float,
    tiltDeg: Float, liftPx: Float, scaleX: Float, scaleY: Float, hollow: Boolean,
    ink: Color, surface: Color
) {
    val pivot = Offset(cx, cy + liftPx + boxSize * 0.32f)
    rotate(degrees = tiltDeg, pivot = pivot) {
        scale(scaleX = scaleX, scaleY = scaleY, pivot = pivot) {
            val s = boxSize / 24f
            val x0 = cx - boxSize / 2f
            val y0 = cy + liftPx - boxSize / 2f
            val bodyRadius = androidx.compose.ui.geometry.CornerRadius(4.2f * s)
            drawRoundRect(if (hollow) surface else ink, topLeft = Offset(x0, y0),
                size = androidx.compose.ui.geometry.Size(24f * s, 24f * s), cornerRadius = bodyRadius)
            if (hollow) {
                drawRoundRect(ink, topLeft = Offset(x0, y0),
                    size = androidx.compose.ui.geometry.Size(24f * s, 24f * s),
                    cornerRadius = bodyRadius, style = Stroke(width = 1.6f * s))
            }
            for (index in 1 until SuzentLogoGeometry.rectangles.size) {
                val rect = SuzentLogoGeometry.rectangles[index]
                val eh = maxOf(0.35f, rect[3] * blink)
                val ew = rect[2] * (1f + (1f - blink) * 0.12f)
                val ex = x0 + (rect[0] + gaze - (ew - rect[2]) / 2f) * s
                val ey = y0 + (rect[1] + eyeY + (rect[3] - eh) / 2f) * s
                val er = androidx.compose.ui.geometry.CornerRadius(minOf(rect[4], eh / 2f) * s)
                drawRoundRect(if (hollow) ink else surface, topLeft = Offset(ex, ey),
                    size = androidx.compose.ui.geometry.Size(ew * s, eh * s), cornerRadius = er)
            }
        }
    }
}

@Composable
fun ReconnectIndicator(active: Boolean, stage: Int = 0) {
    val owner = androidx.lifecycle.compose.LocalLifecycleOwner.current
    val lifecycle by owner.lifecycle.currentStateFlow.collectAsState()
    val animated = active && android.animation.ValueAnimator.areAnimatorsEnabled() &&
        lifecycle.isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED)
    val seconds = remember { mutableDoubleStateOf(0.0) }
    val spStage = remember { DampedSpring(0f, 95f, 15f) }
    val spAmp = remember { DampedSpring(10f, 90f, 14f) }
    val spLeftSX = remember { DampedSpring(1f, 220f, 14f) }
    val spLeftSY = remember { DampedSpring(1f, 220f, 14f) }
    val spRightSX = remember { DampedSpring(1f, 220f, 14f) }
    val spRightSY = remember { DampedSpring(1f, 220f, 14f) }
    val spLeftLift = remember { DampedSpring(0f, 130f, 14f) }
    val spRightLift = remember { DampedSpring(0f, 130f, 14f) }
    val spLeftTilt = remember { DampedSpring(0f, 90f, 12f) }
    val spRightTilt = remember { DampedSpring(0f, 90f, 12f) }
    val spEyeY = remember { DampedSpring(0f, 140f, 16f) }

    LaunchedEffect(stage, animated) {
        if (!animated) return@LaunchedEffect
        when (stage) {
            1 -> { spLeftSX.impulse(-1.3f); spLeftSY.impulse(1.5f); spLeftLift.impulse(-40f) }
            2 -> {
                spLeftSX.impulse(1.6f); spLeftSY.impulse(-1.6f)
                spRightSX.impulse(1.8f); spRightSY.impulse(-1.8f); spRightLift.impulse(-45f)
            }
            3 -> { spLeftSX.impulse(-1.8f); spLeftSY.impulse(2.0f); spLeftLift.impulse(-65f) }
        }
    }

    LaunchedEffect(animated) {
        if (!animated) return@LaunchedEffect
        var previous = 0L
        while (true) withFrameNanos { now ->
            val dt = if (previous == 0L) 0f else minOf((now - previous) / 1_000_000_000f, 0.05f)
            previous = now
            seconds.doubleValue += dt.toDouble()
            val t = seconds.doubleValue.toFloat()
            val st = spStage.target.toInt()
            spAmp.target = when (st) { 0 -> 10f; 1 -> 14f; 2 -> 1.4f; else -> 4f }
            spEyeY.target = when (st) { 1 -> -0.9f; 3 -> -0.35f; else -> 0f }
            val floatWave = sin(t * 3.4f)
            spLeftLift.target = if (st == 3) -kotlin.math.abs(sin(t * 6f)) * 7f else floatWave * 2.5f
            spRightLift.target = if (st >= 2) -floatWave * 2.5f else 0f
            spLeftTilt.target = when (st) { 0 -> sin(t * 2.5f) * 4.5f; 1 -> -4f; else -> 0f }
            spRightTilt.target = if (st >= 2) sin(t * 2.5f) * -3f else 0f
            spLeftSX.target = 1f; spLeftSY.target = 1f
            spRightSX.target = 1f; spRightSY.target = 1f
            if (dt > 0f) {
                spStage.step(dt); spAmp.step(dt); spEyeY.step(dt)
                spLeftLift.step(dt); spRightLift.step(dt)
                spLeftTilt.step(dt); spRightTilt.step(dt)
                spLeftSX.step(dt); spLeftSY.step(dt); spRightSX.step(dt); spRightSY.step(dt)
            }
        }
    }
    spStage.target = stage.toFloat()

    val ink = MaterialTheme.colorScheme.onSurface
    val surface = MaterialTheme.colorScheme.surface
    val outlineSubtle = MaterialTheme.colorScheme.outlineVariant
    val yellow = suzentYellow()
    Box(Modifier.size(260.dp, 136.dp).semantics { contentDescription = "Suzent" }, contentAlignment = androidx.compose.ui.Alignment.Center) {
        Canvas(Modifier.fillMaxSize()) {
            val t = if (animated) seconds.doubleValue.toFloat() else 0f
            val stSmooth = if (animated) spStage.x else stage.toFloat()
            val amp = (if (animated) spAmp.x else 6f).dp.toPx()
            val eyeY = if (animated) spEyeY.x else 0f
            val lLift = (if (animated) spLeftLift.x else 0f).dp.toPx()
            val rLift = (if (animated) spRightLift.x else 0f).dp.toPx()
            val lTilt = if (animated) spLeftTilt.x else 0f
            val rTilt = if (animated) spRightTilt.x else 0f
            val lSX = if (animated) spLeftSX.x else 1f
            val lSY = if (animated) spLeftSY.x else 1f
            val rSX = if (animated) spRightSX.x else 1f
            val rSY = if (animated) spRightSY.x else 1f

            val blinkCycle = t % (if (stage == 2) 1.2f else 2.7f)
            val blink = when {
                !animated -> 1f
                blinkCycle < 0.14f -> 1f - 0.88f * sin((blinkCycle / 0.14f) * Math.PI.toFloat())
                stage == 2 && blinkCycle in 0.22f..0.36f -> 1f - 0.88f * sin(((blinkCycle - 0.22f) / 0.14f) * Math.PI.toFloat())
                else -> 1f
            }

            val cy = size.height / 2f - 10.dp.toPx()
            val leftX = 48.dp.toPx()
            val rightX = size.width - 48.dp.toPx()
            val span = rightX - leftX
            val freq = if (stage == 1) 2.5f else 1.5f
            val phaseSpeed = if (stage == 3) -7.5f else 5.2f

            // 1. Dual silk sine waves
            for (w in 0..1) {
                val path = androidx.compose.ui.graphics.Path()
                val steps = 56
                for (i in 0..steps) {
                    val u = i / steps.toFloat()
                    val x = leftX + u * span
                    val env = sin(u * Math.PI.toFloat())
                    val yOff = (1f - u) * lLift * 0.4f + u * rLift * 0.4f
                    val y = cy + yOff + sin(u * Math.PI.toFloat() * 2f * freq - t * phaseSpeed + w * Math.PI.toFloat()) * amp * env
                    if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
                }
                drawPath(path, ink.copy(alpha = if (w == 0) 0.88f else 0.20f),
                    style = Stroke(width = (if (w == 0) 1.8f else 1.2f).dp.toPx()))
            }

            // 2. Flowing energy beads
            if (animated) {
                val beadCount = if (stage >= 2) 3 else 2
                for (b in 0 until beadCount) {
                    var u = ((t * (if (stage == 3) 0.95f else 0.58f)) + b / beadCount.toFloat()) % 1f
                    if (stage == 3) u = 1f - u
                    val x = leftX + u * span
                    val env = sin(u * Math.PI.toFloat())
                    val yOff = (1f - u) * lLift * 0.4f + u * rLift * 0.4f
                    val y = cy + yOff + sin(u * Math.PI.toFloat() * 2f * freq - t * phaseSpeed) * amp * env
                    val r = 3.8.dp.toPx()
                    drawCircle(yellow, radius = r, center = Offset(x, y))
                    drawCircle(ink, radius = r, center = Offset(x, y), style = Stroke(width = 1.4.dp.toPx()))
                }
            }

            // 3. Left Node (Phone) & Right Node (Desktop)
            val nodeSize = 44.dp.toPx()
            drawReconnectNode(leftX, cy, nodeSize, 1.25f, eyeY, blink, lTilt, lLift, lSX, lSY, false, ink, surface)
            drawReconnectNode(rightX, cy, nodeSize, if (stage >= 2) -1.25f else 0f, 0f,
                if (stage >= 2) blink else 1f, rTilt, rLift, rSX, rSY, stage < 2, ink, surface)

            // Direct and relay probes share the connection stage.
            if (active) {
                val pillY = size.height - 10.dp.toPx()
                val gap = 5.dp.toPx()
                val baseW = 8.dp.toPx()
                val activeW = 24.dp.toPx()
                val h = 4.5.dp.toPx()
                val widths = FloatArray(3)
                val factors = FloatArray(3)
                var totalW = gap * 2f
                for (i in 0..2) {
                    val dist = kotlin.math.abs((stSmooth - 1f).coerceAtLeast(0f) - i)
                    val af = (1f - dist).coerceIn(0f, 1f)
                    val s = af * af * (3f - 2f * af)
                    val w = baseW + (activeW - baseW) * s
                    widths[i] = w; factors[i] = s; totalW += w
                }
                var px = (size.width - totalW) / 2f
                val cr = androidx.compose.ui.geometry.CornerRadius(h / 2f)
                for (i in 0..2) {
                    val w = widths[i]
                    val s = factors[i]
                    val done = i < (stSmooth - 1f).coerceAtLeast(0f) - 0.1f
                    val fill = when {
                        s > 0.5f -> yellow
                        done -> ink
                        else -> outlineSubtle
                    }
                    drawRoundRect(fill, topLeft = Offset(px, pillY - h / 2f),
                        size = androidx.compose.ui.geometry.Size(w, h), cornerRadius = cr)
                    drawRoundRect(ink, topLeft = Offset(px, pillY - h / 2f),
                        size = androidx.compose.ui.geometry.Size(w, h), cornerRadius = cr,
                        style = Stroke(width = 1.dp.toPx()))
                    px += w + gap
                }
            }
        }
    }
}

/**
 * A chat's "working now" mark: robot heads ride a belt through a scan line and come out yellow, done.
 * It loops without a seam and holds one frame under reduced motion.
 */
@Composable
fun RunningMark(modifier: Modifier = Modifier) {
    val enabled = android.animation.ValueAnimator.areAnimatorsEnabled()
    val seconds = if (enabled) {
        val period = (Conveyor.PERIOD * 1000).toInt()
        val transition = rememberInfiniteTransition(label = "running mark")
        val value by transition.animateFloat(0f, period / 1000f,
            infiniteRepeatable(tween(period, easing = LinearEasing)), label = "running mark time")
        value.toDouble()
    } else 0.0
    val label = stringResource(R.string.task_running)
    val ink = MaterialTheme.colorScheme.onSurface
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val surface = MaterialTheme.colorScheme.surface
    val yellow = suzentYellow()
    androidx.compose.foundation.Canvas(modifier.size(56.dp, 28.dp).semantics { contentDescription = label }) {
        val frame = conveyorFrame(seconds)
        val unit = size.width / Conveyor.WIDTH.toFloat()
        fun u(value: Double) = value.toFloat() * unit
        fun head(x: Double, done: Boolean) {
            val grid = Conveyor.CUBE / 24
            val corner = androidx.compose.ui.geometry.CornerRadius(u(4.2 * grid))
            val origin = Offset(u(x), u(Conveyor.CUBE_TOP))
            val side = androidx.compose.ui.geometry.Size(u(Conveyor.CUBE), u(Conveyor.CUBE))
            drawRoundRect(if (done) yellow else surface, origin, side, corner)
            if (!done) drawRoundRect(muted, origin, side, corner, style = androidx.compose.ui.graphics.drawscope.Stroke(u(0.6)))
            val height = if (done) 5.0 else 1.25
            SuzentLogoGeometry.rectangles.drop(1).map { rect -> rect.map { it.toDouble() } }.forEach { eye ->
                drawRoundRect(if (done) Color.Black else ink, Offset(u(x + eye[0] * grid), u(Conveyor.CUBE_TOP + (eye[1] + (5 - height) / 2) * grid)),
                    androidx.compose.ui.geometry.Size(u(eye[2] * grid), u(height * grid)),
                    androidx.compose.ui.geometry.CornerRadius(u(minOf(eye[4], height / 2) * grid)))
            }
        }
        clipRect {
            drawRect(yellow.copy(alpha = .28f), Offset(u(Conveyor.SCAN_X - 1.4), u(1.0)),
                androidx.compose.ui.geometry.Size(u(2.8), u(Conveyor.BELT_Y - 1.5)))
            drawLine(yellow, Offset(u(Conveyor.SCAN_X), u(1.0)), Offset(u(Conveyor.SCAN_X), u(Conveyor.BELT_Y)), u(0.9))
            drawLine(muted, Offset(0f, u(Conveyor.BELT_Y)), Offset(size.width, u(Conveyor.BELT_Y)), u(0.9))
            for (index in -1..9) {
                val x = frame.beltOffset + index * Conveyor.TICK_SPACING
                drawLine(muted, Offset(u(x), u(Conveyor.BELT_Y + 0.8)), Offset(u(x - 1.4), u(Conveyor.BELT_Y + 2.3)), u(0.6))
            }
            frame.cubes.forEach { x ->
                head(x, done = false)
                clipRect(left = u(Conveyor.SCAN_X)) { head(x, done = true) }
            }
        }
    }
}
