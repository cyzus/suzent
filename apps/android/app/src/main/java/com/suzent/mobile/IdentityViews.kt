package com.suzent.mobile

import android.annotation.SuppressLint
import android.content.Context
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.viewinterop.AndroidView
import org.json.JSONArray
import org.json.JSONObject
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Fill
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.hypot
import kotlin.math.sin

/** The argument to `window.updateStarChart`: the identity as the desktop's chart reads it. */
internal fun starChartState(identity: IdentityRoster, phoneKey: String?, dark: Boolean, chinese: Boolean): String {
    val mine = phoneKey?.let { identity.device(it) }
    val devices = JSONArray(identity.devices.map { device ->
        JSONObject().put("device_key", device.key).put("name", device.name).put("preset", device.preset.name.lowercase())
            .put("added_at", device.addedAt).put("this_device", device == mine).put("platform", device.platform ?: JSONObject.NULL)
    })
    return JSONObject().put("identity", JSONObject().put("user_key", identity.userKey).put("version", identity.version)
        .put("profile", JSONObject().put("name", identity.name)).put("devices", devices))
        .put("dark", dark).put("locale", if (chinese) "zh-CN" else "en").toString()
}

@SuppressLint("SetJavaScriptEnabled")
private class StarChartWebView(context: Context) : WebView(context) {
    private var ready = false
    private var state = "{}"
    init {
        setBackgroundColor(android.graphics.Color.TRANSPARENT)
        isVerticalScrollBarEnabled = false
        isHorizontalScrollBarEnabled = false
        overScrollMode = OVER_SCROLL_NEVER
        settings.javaScriptEnabled = true
        settings.allowFileAccess = false
        settings.allowContentAccess = false
        settings.blockNetworkLoads = true
        webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String) { ready = true; render() }
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
        }
        val html = context.assets.open("identity-star-chart.html").bufferedReader().use { it.readText() }
        // An https origin makes the page a secure context, which the chart's hashing needs.
        loadDataWithBaseURL("https://identity.suzent.invalid/", html, "text/html", "UTF-8", null)
    }
    fun update(next: String) { state = next; render() }
    private fun render() { if (ready) evaluateJavascript("window.updateStarChart?.($state)", null) }
}

/**
 * The desktop's living star chart, the same code in a web view: the identity's body with the user's devices
 * orbiting it. Taps reach it as pointer events, so a device shows its label.
 */
@Composable
internal fun IdentityStarChartView(identity: IdentityRoster, phoneKey: String?, modifier: Modifier = Modifier) {
    val dark = MaterialTheme.colorScheme.background.luminance() < 0.5f
    val chinese = androidx.compose.ui.platform.LocalConfiguration.current.locales[0].language == "zh"
    val state = remember(identity, phoneKey, dark, chinese) { starChartState(identity, phoneKey, dark, chinese) }
    AndroidView(factory = { StarChartWebView(it) }, modifier = modifier.fillMaxWidth().aspectRatio(524f / 304f),
        update = { it.update(state) }, onRelease = { it.stopLoading(); it.destroy() })
}

/** The identity's generated avatar, drawn as the desktop draws it. */
@Composable
internal fun CelestialAvatarView(userKey: String, size: Dp, modifier: Modifier = Modifier) {
    val ops = remember(userKey) { CelestialAvatar.ops(userKey) }
    // As the desktop's chart does in dark mode: light engraving on the dark card; accents keep their colour.
    val palette = if (MaterialTheme.colorScheme.background.luminance() < 0.5f)
        AvatarPalette(Color(PresentationTokens.text_dark), Color(PresentationTokens.card_dark))
    else AvatarPalette(Color(CelestialAvatar.INK), Color(CelestialAvatar.CARD))
    Canvas(modifier.size(size).clearAndSetSemantics {}) {
        scale(this.size.width / 128f, this.size.height / 128f, pivot = Offset.Zero) {
            ops.forEach { drawOp(it, palette) }
        }
    }
}

private class AvatarPalette(val ink: Color, val card: Color) {
    fun color(value: Long): Color = when (value) {
        CelestialAvatar.INK -> ink
        CelestialAvatar.CARD -> card
        else -> Color(value)
    }
}

private fun DrawScope.drawOp(op: CelestialAvatar.Op, palette: AvatarPalette) {
    when (op) {
        is CelestialAvatar.Op.Draw -> {
            val path = op.shape.path()
            op.style.fill?.let { drawPath(path, palette.color(it), style = Fill) }
            op.style.stroke?.let {
                drawPath(path, palette.color(it), style = Stroke(op.style.width.toFloat(), cap = if (op.style.roundCap) StrokeCap.Round else StrokeCap.Butt,
                    pathEffect = op.style.dash.takeIf { dash -> dash.isNotEmpty() }?.let { dash -> PathEffect.dashPathEffect(dash.map(Double::toFloat).toFloatArray()) }))
            }
        }
        is CelestialAvatar.Op.Hatch -> clipPath(circle(op.cx, op.cy, op.r)) {
            // In the rotated frame the pattern tiles from the origin; a tile shows only the right half of its line.
            rotate(op.angle.toFloat(), pivot = Offset.Zero) {
                val reach = hypot(op.cx, op.cy) + op.r + op.gap
                var x = floor(-reach / op.gap) * op.gap
                while (x <= reach) {
                    drawRect(palette.ink, Offset(x.toFloat(), (-reach).toFloat()), Size((op.width / 2).toFloat(), (2 * reach).toFloat()))
                    x += op.gap
                }
            }
        }
        is CelestialAvatar.Op.Clip -> clipPath(circle(op.cx, op.cy, op.r)) { op.ops.forEach { drawOp(it, palette) } }
        is CelestialAvatar.Op.Rotate -> withTransform({ rotate(op.degrees.toFloat(), pivot = Offset(op.cx.toFloat(), op.cy.toFloat())) }) {
            op.ops.forEach { drawOp(it, palette) }
        }
    }
}

private fun circle(cx: Double, cy: Double, r: Double) = Path().apply {
    addOval(androidx.compose.ui.geometry.Rect(Offset(cx.toFloat(), cy.toFloat()), r.toFloat()))
}

private fun CelestialAvatar.Shape.path(): Path = when (this) {
    is CelestialAvatar.Shape.Circle -> circle(cx, cy, r)
    is CelestialAvatar.Shape.Ellipse -> Path().apply {
        addOval(androidx.compose.ui.geometry.Rect((cx - rx).toFloat(), (cy - ry).toFloat(), (cx + rx).toFloat(), (cy + ry).toFloat()))
    }
    is CelestialAvatar.Shape.HalfEllipse -> Path().apply {
        for (step in 0..48) {
            val t = PI * step / 48
            val x = (cx - rx * cos(t)).toFloat()
            val y = (cy + (if (upper) -1 else 1) * ry * sin(t)).toFloat()
            if (step == 0) moveTo(x, y) else lineTo(x, y)
        }
    }
    is CelestialAvatar.Shape.Line -> Path().apply { moveTo(from.x.toFloat(), from.y.toFloat()); lineTo(to.x.toFloat(), to.y.toFloat()) }
    is CelestialAvatar.Shape.Polyline -> polyline(points, close = false)
    is CelestialAvatar.Shape.Polygon -> polyline(points, close = true)
    is CelestialAvatar.Shape.RoundedRect -> Path().apply {
        addRoundRect(androidx.compose.ui.geometry.RoundRect(x.toFloat(), y.toFloat(), (x + width).toFloat(), (y + height).toFloat(),
            CornerRadius(radius.toFloat())))
    }
}

private fun polyline(points: List<CelestialAvatar.Point>, close: Boolean) = Path().apply {
    points.forEachIndexed { i, p -> if (i == 0) moveTo(p.x.toFloat(), p.y.toFloat()) else lineTo(p.x.toFloat(), p.y.toFloat()) }
    if (close) close()
}

@Composable
private fun presetLabel(preset: IdentityRoster.Preset): String = stringResource(when (preset) {
    IdentityRoster.Preset.FULL -> R.string.preset_full
    IdentityRoster.Preset.CHAT -> R.string.preset_chat
    IdentityRoster.Preset.READ -> R.string.preset_read
})

/** A small spaced-capitals tag, the device list's preset marker. */
@Composable
private fun PresetTag(preset: IdentityRoster.Preset) {
    Text(presetLabel(preset).uppercase(),
        Modifier.background(if (preset == IdentityRoster.Preset.FULL) Color(PresentationTokens.green) else MaterialTheme.colorScheme.surface)
            .border(1.5.dp, if (preset == IdentityRoster.Preset.FULL) Color.Black else MaterialTheme.colorScheme.outline)
            .padding(horizontal = 6.dp, vertical = 2.dp),
        fontSize = PresentationTokens.typeSidebarSection.sp, fontWeight = FontWeight.Black, letterSpacing = 1.sp,
        color = if (preset == IdentityRoster.Preset.FULL) Color.Black else MaterialTheme.colorScheme.onSurface)
}

/** Settings' entry to the identity: avatar, the user's name and what this phone may do. */
@Composable
internal fun IdentityCard(identity: IdentityRoster, phone: IdentityRoster.Device?, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Row(modifier.fillMaxWidth().heightIn(min = 68.dp)
        .background(MaterialTheme.colorScheme.surface)
        .border(1.dp, MaterialTheme.colorScheme.outlineVariant)
        .clickable(role = Role.Button, onClickLabel = stringResource(R.string.identity), onClick = onClick)
        .padding(horizontal = PresentationTokens.spaceMedium.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
        CelestialAvatarView(identity.userKey, 44.dp)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(identity.name, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(if (phone != null) stringResource(R.string.identity_this_phone_preset, presetLabel(phone.preset))
                else stringResource(R.string.identity_phone_not_member),
                fontSize = PresentationTokens.typeLabel.sp, fontFamily = FontFamily.Monospace, color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null, tint = muted, modifier = Modifier.size(16.dp))
    }
}

/** Shown while a computer has yet to answer this phone's request to join the identity. */
@Composable
internal fun IdentityPendingNotice(desktopName: String, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth().background(suzentYellow()).border(PresentationTokens.borderWidth.dp, Color.Black)
        .padding(PresentationTokens.spaceMedium.dp).semantics(mergeDescendants = true) {},
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(stringResource(R.string.identity_pending_title, desktopName), fontSize = PresentationTokens.typeControl.sp,
            fontWeight = FontWeight.SemiBold, color = Color.Black)
        Text(stringResource(R.string.identity_pending_help), fontSize = PresentationTokens.typeCaption.sp, color = Color.Black)
    }
}

/**
 * The identity as this phone sees it: who it belongs to and the user's devices. Read only; the computers keep the
 * recovery phrase and change names and permissions.
 */
/**
 * Heads the devices page: who the devices belong to and how many there are. The star chart is drawn for a wide
 * desktop panel, so on a phone it opens full screen from a row instead of shrinking into the header.
 */
@Composable
internal fun IdentityHeader(identity: IdentityRoster, phoneKey: String?) {
    var chartOpen by remember { mutableStateOf(false) }
    val computers = identity.devices.count { !it.isPhone }
    val phones = identity.devices.count { it.isPhone }
    Row(Modifier.fillMaxWidth().padding(bottom = PresentationTokens.spaceMedium.dp).semantics(mergeDescendants = true) {},
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
        CelestialAvatarView(identity.userKey, 56.dp)
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(identity.name, fontSize = PresentationTokens.typeTitle.sp, fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(pluralStringResource(R.plurals.computer_count, computers, computers) + " · " +
                pluralStringResource(R.plurals.phone_count, phones, phones),
                fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    Row(Modifier.fillMaxWidth().heightIn(min = 52.dp).background(MaterialTheme.colorScheme.surface)
        .border(1.dp, MaterialTheme.colorScheme.outlineVariant)
        .clickable(role = Role.Button) { chartOpen = true }
        .padding(horizontal = PresentationTokens.spaceMedium.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
        Icon(painterResource(R.drawable.ic_identity_star), contentDescription = null, tint = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier.size(20.dp))
        Text(stringResource(R.string.view_star_chart), Modifier.weight(1f), fontSize = PresentationTokens.typeControl.sp,
            fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurface)
        Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.size(16.dp))
    }
    if (chartOpen) StarChartDialog(identity, phoneKey) { chartOpen = false }
}

@Composable
private fun StarChartDialog(identity: IdentityRoster, phoneKey: String?, dismiss: () -> Unit) {
    val chartLabel = stringResource(R.string.identity_star_chart, identity.name)
    Dialog(onDismissRequest = dismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(chartLabel, Modifier.weight(1f).padding(start = 4.dp), style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                SuzentTextButton(onClick = dismiss) { Text(stringResource(R.string.close_star_chart), fontWeight = FontWeight.SemiBold) }
            }
            Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                IdentityStarChartView(identity, phoneKey, Modifier.semantics { contentDescription = chartLabel })
            }
        }
    }
}

/**
 * One of the user's phones in the roster, with what it may do.
 */
@Composable
internal fun IdentityDeviceRow(device: IdentityRoster.Device, mine: Boolean) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Row(Modifier.fillMaxWidth().heightIn(min = 60.dp).background(MaterialTheme.colorScheme.surface)
        .border(1.dp, MaterialTheme.colorScheme.outlineVariant)
        .semantics(mergeDescendants = true) {}
        .padding(horizontal = PresentationTokens.spaceMedium.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
        Box(Modifier.size(24.dp), contentAlignment = Alignment.Center) {
            Icon(painterResource(if (device.isPhone) R.drawable.ic_device_phone else R.drawable.ic_desktop), contentDescription = null,
                tint = MaterialTheme.colorScheme.onSurface, modifier = Modifier.size(20.dp))
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(device.name, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (mine) stringResource(R.string.identity_this_phone).let {
                Text(it, fontSize = PresentationTokens.typeLabel.sp, color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        PresetTag(device.preset)
    }
}
