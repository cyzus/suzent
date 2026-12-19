package com.suzent.mobile

import androidx.compose.ui.draw.clip
import android.annotation.SuppressLint
import android.content.Context
import android.webkit.JavascriptInterface
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.layout.offset
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.selected
import kotlinx.coroutines.launch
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
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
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

/**
 * The argument to `window.updateStarChart`: the identity as the desktop's chart reads it, the device selected in
 * the app, and which devices are online when the app knows.
 */
internal fun starChartState(identity: IdentityRoster, phoneKey: String?, dark: Boolean, chinese: Boolean,
                            selected: String? = null, status: Map<String, DevicePresence> = emptyMap()): String {
    val mine = phoneKey?.let { identity.device(it) }
    val devices = JSONArray(identity.devices.map { device ->
        JSONObject().put("device_key", device.key).put("name", device.name).put("preset", device.preset.name.lowercase())
            .put("added_at", device.addedAt).put("this_device", device == mine).put("platform", device.platform ?: JSONObject.NULL)
    })
    val presence = JSONObject().apply { status.forEach { (key, value) -> put(key, value.name.lowercase()) } }
    return JSONObject().put("identity", JSONObject().put("user_key", identity.userKey).put("version", identity.version)
        .put("profile", JSONObject().put("name", identity.name)).put("devices", devices))
        .put("dark", dark).put("locale", if (chinese) "zh-CN" else "en")
        .put("selected", selected ?: JSONObject.NULL).put("status", presence).toString()
}

@SuppressLint("SetJavaScriptEnabled")
private class StarChartWebView(context: Context) : WebView(context) {
    private var ready = false
    private var state = "{}"
    private var sent = ""
    var onSelect: (String?) -> Unit = {}
    init {
        setBackgroundColor(android.graphics.Color.TRANSPARENT)
        isVerticalScrollBarEnabled = false
        isHorizontalScrollBarEnabled = false
        overScrollMode = OVER_SCROLL_NEVER
        settings.javaScriptEnabled = true
        settings.allowFileAccess = false
        settings.allowContentAccess = false
        settings.blockNetworkLoads = true
        // The page only reports taps: a device key, or null when the selection is cleared.
        addJavascriptInterface(object {
            @JavascriptInterface
            fun postMessage(message: String) {
                val selection = StarChartSelection.parse(message) ?: return
                post { onSelect(selection.deviceKey) }
            }
        }, "SuzentStarChart")
        webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String) { ready = true; render() }
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true
        }
        val html = context.assets.open("identity-star-chart.html").bufferedReader().use { it.readText() }
        // An https origin makes the page a secure context, which the chart's hashing needs.
        loadDataWithBaseURL("https://identity.suzent.invalid/", html, "text/html", "UTF-8", null)
    }
    fun update(next: String) { state = next; render() }
    private fun render() {
        if (!ready || state == sent) return
        sent = state
        evaluateJavascript("window.updateStarChart?.($state)", null)
    }
}

/**
 * The desktop's living star chart, the same code in a web view: the identity's body with the user's devices
 * orbiting it. A tap on a moon selects its device and reports it through [onSelect].
 */
@Composable
internal fun IdentityStarChartView(identity: IdentityRoster, phoneKey: String?, modifier: Modifier = Modifier,
                                   selected: String? = null, status: Map<String, DevicePresence> = emptyMap(),
                                   onSelect: (String?) -> Unit = {}) {
    val dark = MaterialTheme.colorScheme.background.luminance() < 0.5f
    val chinese = androidx.compose.ui.platform.LocalConfiguration.current.locales[0].language == "zh"
    val state = remember(identity, phoneKey, dark, chinese, selected, status) {
        starChartState(identity, phoneKey, dark, chinese, selected, status)
    }
    val latestSelect by rememberUpdatedState(onSelect)
    AndroidView(factory = { StarChartWebView(it).apply { this.onSelect = { key -> latestSelect(key) } } },
        modifier = modifier.fillMaxWidth().aspectRatio(524f / 304f),
        update = { it.update(state) }, onRelease = { it.stopLoading(); it.destroy() })
}

/** What a selected device's card offers: its settings, switching to it, or connecting to it. */
internal class DeviceCardAction(val label: String, val icon: Int, val enabled: Boolean = true, val perform: () -> Unit)

@Composable
private fun presetHint(preset: IdentityRoster.Preset): String = stringResource(when (preset) {
    IdentityRoster.Preset.FULL -> R.string.preset_full_hint
    IdentityRoster.Preset.CHAT -> R.string.preset_chat_hint
    IdentityRoster.Preset.READ -> R.string.preset_read_hint
})

/**
 * The device selected in the star chart, at a size a phone can read: what it is, whether it is reachable, and
 * what it may do.
 */
@Composable
internal fun IdentityDeviceCard(device: IdentityRoster.Device, thisPhone: Boolean, presence: DevicePresence?,
                                action: DeviceCardAction?, close: () -> Unit) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val kind = stringResource(when (device.platform) {
        null -> R.string.device_kind_computer
        "ios" -> R.string.device_kind_iphone
        "android" -> R.string.device_kind_android
        else -> R.string.device_kind_phone
    })
    val state = when {
        thisPhone -> stringResource(R.string.identity_this_phone)
        presence == DevicePresence.ONLINE -> stringResource(R.string.device_online)
        presence == DevicePresence.OFFLINE -> stringResource(R.string.device_offline)
        else -> null
    }
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.card))
        .border(1.dp, suzentLine, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.card))
        .padding(PresentationTokens.spaceMedium.dp), verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceSmall.dp)) {
        Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
            Box(Modifier.size(28.dp), contentAlignment = Alignment.Center) {
                Icon(painterResource(if (device.isPhone) R.drawable.ic_device_phone else R.drawable.ic_desktop), contentDescription = null,
                    tint = MaterialTheme.colorScheme.onSurface, modifier = Modifier.size(22.dp))
            }
            Column(Modifier.weight(1f).semantics(mergeDescendants = true) {}, verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(device.name, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.Bold,
                    color = MaterialTheme.colorScheme.onSurface, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (state != null) Box(Modifier.size(8.dp)
                        .background(if (presence == DevicePresence.OFFLINE) muted else Color(PresentationTokens.green), androidx.compose.foundation.shape.CircleShape))
                    Text(if (state != null) "$kind · $state" else kind, fontSize = PresentationTokens.typeLabel.sp,
                        fontFamily = FontFamily.Monospace, color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            SuzentIconButton(close, stringResource(R.string.dismiss), Modifier.offset(x = 10.dp, y = (-10).dp)) {
                Icon(painterResource(R.drawable.ic_close), contentDescription = null, modifier = Modifier.size(18.dp))
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(PresentationTokens.spaceSmall.dp)) {
            PresetTag(device.preset)
            Text(presetHint(device.preset), fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurface)
        }
        if (action != null) Box(Modifier.padding(top = 4.dp)) { SuzentAction(action.label, action.perform, enabled = action.enabled, leadingIcon = action.icon) }
    }
}

/** The star chart with the card of the device selected in it or in the list below. */
@Composable
internal fun IdentityChartSection(identity: IdentityRoster, phoneKey: String?, selection: String?, onSelect: (String?) -> Unit,
                                  status: Map<String, DevicePresence> = emptyMap(),
                                  action: @Composable (IdentityRoster.Device) -> DeviceCardAction? = { null }) {
    val chartLabel = stringResource(R.string.identity_star_chart, identity.name)
    Column(verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceSmall.dp)) {
        IdentityStarChartView(identity, phoneKey, Modifier.semantics { contentDescription = chartLabel }, selection, status, onSelect)
        val device = selection?.let { identity.device(it) }
        AnimatedVisibility(device != null, enter = fadeIn(), exit = fadeOut()) {
            if (device != null) IdentityDeviceCard(device, thisPhone = phoneKey?.let { identity.device(it) } == device,
                presence = status[device.key], action = action(device)) { onSelect(null) }
        }
    }
}

/** The identity's generated avatar, drawn as the desktop draws it. */
@Composable
internal fun CelestialAvatarView(userKey: String, size: Dp, modifier: Modifier = Modifier) {
    val ops = remember(userKey) { CelestialAvatar.ops(userKey) }
    // As the desktop's chart does in dark mode: light engraving on the dark card; accents keep their colour.
    val palette = if (MaterialTheme.colorScheme.background.luminance() < 0.5f)
        AvatarPalette(Color(PresentationTokens.text_dark), Color(PresentationTokens.card_dark))
    else AvatarPalette(Color(CelestialAvatar.INK), Color(CelestialAvatar.CARD))
    Canvas(modifier.size(size).clip(androidx.compose.foundation.shape.RoundedCornerShape(22)).clearAndSetSemantics {}) {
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
        Modifier.background(if (preset == IdentityRoster.Preset.FULL) Color(PresentationTokens.green) else MaterialTheme.colorScheme.surface, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.badge))
            .border(1.dp, if (preset == IdentityRoster.Preset.FULL) Color.Transparent else suzentLine, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.badge))
            .padding(horizontal = 6.dp, vertical = 2.dp),
        fontSize = PresentationTokens.typeSidebarSection.sp, fontWeight = FontWeight.Black, letterSpacing = 1.sp,
        color = if (preset == IdentityRoster.Preset.FULL) Color.Black else MaterialTheme.colorScheme.onSurface)
}

/** Settings' entry to the identity, heading the page: a large avatar, the user's name and what this phone may do. */
@Composable
internal fun IdentityProfileHeader(identity: IdentityRoster, phone: IdentityRoster.Device?, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Row(modifier.fillMaxWidth()
        .clickable(role = Role.Button, onClickLabel = stringResource(R.string.identity), onClick = onClick)
        .padding(horizontal = PresentationTokens.spacePage.dp, vertical = 20.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(PresentationTokens.spacePage.dp)) {
        CelestialAvatarView(identity.userKey, 60.dp)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(identity.name, fontSize = PresentationTokens.typeSection.sp, fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (phone != null) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(stringResource(R.string.identity_this_phone), fontSize = PresentationTokens.typeCaption.sp, color = muted, maxLines = 1)
                PresetTag(phone.preset)
            } else Text(stringResource(R.string.identity_phone_not_member), fontSize = PresentationTokens.typeCaption.sp,
                color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null, tint = muted, modifier = Modifier.size(16.dp))
    }
}

/** Shown while a computer has yet to answer this phone's request to join the identity. */
@Composable
internal fun IdentityPendingNotice(desktopName: String, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth().background(suzentYellow(), androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.card))
        .padding(PresentationTokens.spaceMedium.dp).semantics(mergeDescendants = true) {},
        verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(stringResource(R.string.identity_pending_title, desktopName), fontSize = PresentationTokens.typeControl.sp,
            fontWeight = FontWeight.SemiBold, color = Color.Black)
        Text(stringResource(R.string.identity_pending_help), fontSize = PresentationTokens.typeCaption.sp, color = Color.Black)
    }
}

/** The star chart, the card of the selected device and the user's name, heading the identity page. */
@Composable
internal fun IdentityHeader(identity: IdentityRoster, phoneKey: String?, selection: String?, onSelect: (String?) -> Unit,
                            status: Map<String, DevicePresence> = emptyMap(),
                            action: @Composable (IdentityRoster.Device) -> DeviceCardAction? = { null }) {
    IdentityChartSection(identity, phoneKey, selection, onSelect, status, action)
    Text(identity.name, Modifier.padding(top = PresentationTokens.spaceSmall.dp, bottom = PresentationTokens.spaceMedium.dp),
        fontSize = PresentationTokens.typeTitle.sp, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSurface)
}

/**
 * A device from the roster that this phone does not connect to: one of the user's phones, or a
 * computer this phone has not paired with ([detail] then says so and the row is dimmed).
 */
@Composable
internal fun IdentityDeviceRow(device: IdentityRoster.Device, mine: Boolean, detail: String? = null, dimmed: Boolean = false,
                               selected: Boolean = false, onClick: (() -> Unit)? = null) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Row(Modifier.fillMaxWidth().heightIn(min = 60.dp).clip(androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.card))
        .background(MaterialTheme.colorScheme.surface).identitySelectionOutline(selected)
        .then(if (onClick != null) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier)
        .alpha(if (dimmed) 0.55f else 1f)
        .semantics(mergeDescendants = true) { this.selected = selected }
        .padding(horizontal = PresentationTokens.spaceMedium.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
        Box(Modifier.size(24.dp), contentAlignment = Alignment.Center) {
            Icon(painterResource(if (device.isPhone) R.drawable.ic_device_phone else R.drawable.ic_desktop), contentDescription = null,
                tint = MaterialTheme.colorScheme.onSurface, modifier = Modifier.size(20.dp))
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(device.name, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(when {
                detail != null -> detail
                mine -> stringResource(R.string.identity_this_phone)
                else -> when (val origin = device.origin) {
                    IdentityRoster.Origin.First -> stringResource(R.string.identity_origin_first)
                    IdentityRoster.Origin.RecoveryPhrase -> stringResource(R.string.identity_origin_phrase)
                    is IdentityRoster.Origin.AddedBy -> stringResource(R.string.identity_origin_by, origin.name)
                    IdentityRoster.Origin.AddedByRemoved -> stringResource(R.string.identity_origin_removed)
                }
            }, fontSize = PresentationTokens.typeLabel.sp, fontFamily = FontFamily.Monospace, color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        PresetTag(device.preset)
    }
}

/** A row's hairline, or a solid outline while its device is selected in the star chart. */
@Composable
internal fun Modifier.identitySelectionOutline(selected: Boolean): Modifier =
    if (selected) border(1.5.dp, MaterialTheme.colorScheme.onSurface, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.card))
    else border(1.dp, suzentLine, androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.card))

/** The offline demo's identity page: a sample identity's star chart and devices, to try the chart without a computer. */
@Composable
internal fun DemoIdentityView(sample: DemoIdentity, openDemoSettings: () -> Unit, back: () -> Unit) {
    var selection by rememberSaveable { mutableStateOf<String?>(null) }
    val scroll = rememberScrollState()
    val scope = rememberCoroutineScope()
    val identity = sample.roster
    val demoLabel = stringResource(R.string.demo_section)
    val select: (String?) -> Unit = { key -> selection = key }
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        SettingsSubpageHeader(stringResource(R.string.identity), back)
        Column(Modifier.weight(1f).verticalScroll(scroll).padding(PresentationTokens.spacePage.dp),
            verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceSmall.dp)) {
            IdentityHeader(identity, sample.phoneKey, selection, select, sample.status) { device ->
                if (device.key == sample.desktopKey) DeviceCardAction(demoLabel, R.drawable.ic_tool_play, perform = openDemoSettings) else null
            }
            val rowDetail: @Composable (IdentityRoster.Device) -> String? = { device ->
                when (sample.status[device.key]) {
                    DevicePresence.ONLINE -> stringResource(R.string.device_online)
                    DevicePresence.OFFLINE -> stringResource(R.string.device_offline)
                    null -> null
                }
            }
            val tap: (IdentityRoster.Device) -> Unit = { device ->
                selection = if (selection == device.key) null else device.key
                if (selection != null) scope.launch { scroll.animateScrollTo(0) }
            }
            DesktopListLabel(stringResource(R.string.identity_computers), Modifier.padding(bottom = 4.dp))
            identity.devices.filter { !it.isPhone }.forEach { device ->
                key(device.key) { IdentityDeviceRow(device, mine = false, detail = rowDetail(device), selected = selection == device.key) { tap(device) } }
            }
            DesktopListLabel(stringResource(R.string.identity_phones), Modifier.padding(top = PresentationTokens.spaceMedium.dp, bottom = 4.dp))
            identity.devices.filter { it.isPhone }.forEach { device ->
                val mine = device.key == sample.phoneKey
                key(device.key) {
                    IdentityDeviceRow(device, mine = mine, detail = if (mine) null else rowDetail(device), selected = selection == device.key) { tap(device) }
                }
            }
            Text(stringResource(R.string.demo_identity_footer), Modifier.padding(top = PresentationTokens.spaceSmall.dp),
                fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
