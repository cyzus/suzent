package com.suzent.mobile

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import kotlin.math.sin
import kotlin.math.cos
import kotlin.math.PI
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.Path
import androidx.compose.runtime.setValue
import androidx.compose.runtime.getValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.foundation.Canvas
import androidx.compose.ui.semantics.contentDescription

const val PRIVACY_POLICY_URL = "https://suzent.com/mobile-privacy"

@Composable
fun PairingView(model: MobileModel) {
    var scanning by remember { mutableStateOf(false) }
    if (scanning) PairingScanner(model) { scanning = false }
    if (!model.awaitingDesktop && model.pairingInvitation == null && (!model.busy || model.startingDemo)) PairingWelcome(model) { scanning = true }
    else PairingProgressView(model)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PairingWelcome(model: MobileModel, scan: () -> Unit) {
    var paste by remember { mutableStateOf(false) }
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    BoxWithConstraints(Modifier.fillMaxSize(), contentAlignment = Alignment.TopCenter) {
        // Only what pairing needs: who this is, where to pair on the desktop, and the scan.
        Column(Modifier.widthIn(max = 480.dp).fillMaxWidth().verticalScroll(rememberScrollState()).heightIn(min = maxHeight)
            .padding(horizontal = 4.dp).padding(bottom = PresentationTokens.spaceSmall.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Spacer(Modifier.weight(1f).heightIn(min = PresentationTokens.spaceLarge.dp))
            StartupCube(Modifier.size(168.dp))
            Text(stringResource(R.string.pairing_heading), Modifier.padding(top = PresentationTokens.spaceLarge.dp).semantics { heading() },
                fontSize = 28.sp, lineHeight = 34.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
            Text(stringResource(R.string.pairing_hint), Modifier.padding(top = 10.dp),
                color = muted, fontSize = 15.sp, lineHeight = 21.sp, textAlign = TextAlign.Center)
            Spacer(Modifier.weight(1f).heightIn(min = PresentationTokens.spaceLarge.dp))
            SuzentSoftAction(stringResource(R.string.scan_desktop), scan, Modifier.fillMaxWidth(), prominent = true)
            val uriHandler = LocalUriHandler.current
            val demoLabel = stringResource(R.string.demo_enter)
            val privacyLabel = stringResource(R.string.privacy_policy)
            Row(Modifier.padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                SuzentTextButton(onClick = { paste = true }) {
                    Text(stringResource(R.string.paste_invitation_short), color = muted, fontSize = PresentationTokens.typeCaption.sp)
                }
                Text("·", color = muted, modifier = Modifier.clearAndSetSemantics {})
                SuzentTextButton(onClick = model::startDemo, modifier = Modifier.semantics { contentDescription = demoLabel }) {
                    Text(stringResource(R.string.demo_short), color = muted, fontSize = PresentationTokens.typeCaption.sp)
                }
                Text("·", color = muted, modifier = Modifier.clearAndSetSemantics {})
                SuzentTextButton(onClick = { uriHandler.openUri(PRIVACY_POLICY_URL) }, modifier = Modifier.semantics { contentDescription = privacyLabel }) {
                    Text(stringResource(R.string.privacy_short), color = muted, fontSize = PresentationTokens.typeCaption.sp)
                }
            }
        }
    }
    if (paste) ModalBottomSheet(onDismissRequest = { paste = false }, shape = suzentSheetShape(), dragHandle = { SuzentSheetHandle() },
        containerColor = MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().padding(horizontal = PresentationTokens.spacePage.dp).padding(bottom = PresentationTokens.spaceLarge.dp),
            verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
            Text(stringResource(R.string.pairing_invitation), fontSize = PresentationTokens.typeSection.sp, fontWeight = FontWeight.Bold)
            SuzentTextInput(model.invitationText, { model.invitationText = it }, stringResource(R.string.pairing_invitation), multiline = true)
            SuzentSoftAction(stringResource(R.string.review_invitation), { paste = false; model.stageInvitation(model.invitationText) },
                Modifier.fillMaxWidth(), prominent = true, enabled = model.invitationText.isNotBlank())
        }
    }
}

/** The desktop's startup mark: a dark cube turning in 3D inside two counter-rotating orbits. */
@Composable
private fun StartupCube(modifier: Modifier = Modifier) {
    val reduced = !android.animation.ValueAnimator.areAnimatorsEnabled()
    var seconds by remember { mutableDoubleStateOf(0.0) }
    LaunchedEffect(reduced) {
        if (reduced) return@LaunchedEffect
        val start = withFrameNanos { it }
        while (true) withFrameNanos { seconds = (it - start) / 1_000_000_000.0 }
    }
    val line = suzentLine
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val ink = MaterialTheme.colorScheme.onSurface
    val ease = remember { CubicBezierEasing(.45f, 0f, .25f, 1f) }
    Canvas(modifier.clearAndSetSemantics {}) {
        val t = seconds
        // Leave room for the orbit dot, which rides on the outer ring.
        val unit = (size.minDimension - 10.dp.toPx()) / 160f
        val c = center
        drawCircle(line, radius = 80 * unit, center = c, style = Stroke(1.dp.toPx()))
        rotate((-t / 18 * 360).toFloat(), c) {
            drawCircle(muted.copy(alpha = .45f), radius = 62 * unit, center = c,
                style = Stroke(1.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(3.dp.toPx(), 3.dp.toPx()))))
        }
        val phase = (t % 7) / 3.5
        val second = phase >= 1
        val k = ease.transform((if (second) phase - 1 else phase).toFloat()).toDouble()
        val pitch = Math.toRadians(if (second) -12 + (-8) * k else -20 + 8 * k)
        val yaw = Math.toRadians(if (second) 212 + 180 * k else 32 + 180 * k)
        // A little smaller than desktop's, so no corner ever reaches the outer orbit and its dot.
        val half = 34.0 * unit
        val perspective = 520.0 * unit
        val turned = STARTUP_CORNERS.map { (x0, y0, z0) ->
            val x = x0 * cos(yaw) + z0 * sin(yaw)
            val z = -x0 * sin(yaw) + z0 * cos(yaw)
            doubleArrayOf(x * half, (y0 * cos(pitch) - z * sin(pitch)) * half, (y0 * sin(pitch) + z * cos(pitch)) * half)
        }
        STARTUP_SIDES.sortedBy { (indices, _) -> indices.sumOf { turned[it][2] } }.forEach { (indices, opacity) ->
            val path = Path().apply {
                indices.forEachIndexed { n, i ->
                    val scale = perspective / (perspective - turned[i][2])
                    val x = (c.x + turned[i][0] * scale).toFloat()
                    val y = (c.y + turned[i][1] * scale).toFloat()
                    if (n == 0) moveTo(x, y) else lineTo(x, y)
                }
                close()
            }
            drawPath(path, Color(0xFF0C0C0C).copy(alpha = .96f * opacity))
            drawPath(path, Color.White.copy(alpha = .22f * opacity), style = Stroke(1.dp.toPx()))
        }
        val turn = t / 12 * 2 * PI
        drawCircle(ink, radius = 4.dp.toPx(), center = Offset(c.x + (cos(turn) * 80 * unit).toFloat(), c.y + (sin(turn) * 80 * unit).toFloat()))
    }
}

private val STARTUP_CORNERS = listOf(
    Triple(-1.0, -1.0, 1.0), Triple(1.0, -1.0, 1.0), Triple(1.0, 1.0, 1.0), Triple(-1.0, 1.0, 1.0),
    Triple(-1.0, -1.0, -1.0), Triple(1.0, -1.0, -1.0), Triple(1.0, 1.0, -1.0), Triple(-1.0, 1.0, -1.0),
)
private val STARTUP_SIDES = listOf(
    listOf(0, 1, 2, 3) to 1f, listOf(5, 4, 7, 6) to .72f, listOf(1, 5, 6, 2) to .86f,
    listOf(4, 0, 3, 7) to .58f, listOf(4, 5, 1, 0) to .92f, listOf(3, 2, 6, 7) to .5f,
)

@Composable
private fun PairingProgressView(model: MobileModel) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Column(Modifier.fillMaxSize().padding(horizontal = 4.dp).verticalScroll(rememberScrollState())) {
        val invitation = model.pairingInvitation
        GreetingCube(engaged = model.busy || model.awaitingDesktop, modifier = Modifier.padding(top = 32.dp).size(88.dp).offset(x = (-6).dp))
        if (model.awaitingDesktop) {
            Text(stringResource(R.string.waiting_approval), Modifier.padding(top = 16.dp).semantics { heading() },
                fontSize = 26.sp, lineHeight = 32.sp, fontWeight = FontWeight.Bold)
            Text(stringResource(R.string.allow_on_desktop), Modifier.padding(top = 8.dp), color = muted, fontSize = 15.5.sp, lineHeight = 22.sp)
            Box(Modifier.padding(top = 28.dp)) { PairingProgress(stringResource(R.string.waiting_approval), muted) }
            Spacer(Modifier.height(32.dp))
            SuzentSoftAction(stringResource(R.string.cancel_pairing), model::cancelPairing, Modifier.fillMaxWidth())
        } else if (invitation != null) {
            Text(stringResource(R.string.confirm_desktop), Modifier.padding(top = 16.dp), color = muted, fontSize = 15.sp, fontWeight = FontWeight.Medium)
            Text(model.pairingPreview?.desktopName ?: invitation.origin, Modifier.padding(top = 4.dp).semantics { heading() },
                fontSize = 26.sp, lineHeight = 32.sp, fontWeight = FontWeight.Bold)
            Text(invitation.origin, Modifier.padding(top = 4.dp), color = muted, fontSize = 13.sp)
            model.pairingPreview?.let { preview -> PairingPermissions(preview.permissions, Modifier.padding(top = 28.dp)) }
            Text(stringResource(if (invitation.phoneConfirmation) R.string.confirm_connection_help else R.string.confirm_desktop_help),
                Modifier.padding(top = 20.dp), color = muted, fontSize = 13.5.sp, lineHeight = 19.sp)
            if (model.busy) Box(Modifier.padding(top = 20.dp)) { PairingProgress(model.pairingStatus ?: stringResource(R.string.pairing_finishing), muted) }
            Spacer(Modifier.height(28.dp))
            SuzentSoftAction(stringResource(if (invitation.phoneConfirmation) R.string.confirm_connection else R.string.request_pairing),
                model::approveDestination, Modifier.fillMaxWidth(), prominent = true, enabled = !model.busy)
            SuzentTextButton(onClick = model::cancelPairing, enabled = !model.busy,
                modifier = Modifier.align(Alignment.CenterHorizontally).padding(top = 6.dp)) {
                Text(stringResource(R.string.cancel_pairing), fontSize = 15.sp, fontWeight = FontWeight.Medium)
            }
        } else if (model.busy) {
            Text(stringResource(R.string.pairing_heading), Modifier.padding(top = 16.dp).semantics { heading() },
                fontSize = 26.sp, lineHeight = 32.sp, fontWeight = FontWeight.Bold)
            Box(Modifier.padding(top = 20.dp)) { PairingProgress(model.pairingStatus ?: stringResource(R.string.checking_addresses), muted) }
            Spacer(Modifier.height(32.dp))
            SuzentSoftAction(stringResource(R.string.cancel_pairing), model::cancelPairing, Modifier.fillMaxWidth())
        }
        Spacer(Modifier.height(PresentationTokens.spaceLarge.dp))
    }
}

@Composable
internal fun PairingPermissions(permissions: ClientPermissions, modifier: Modifier = Modifier) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val hairline = suzentHairline
    val full = permissions.allChats && permissions.createChats && permissions.manageChats && permissions.send &&
        permissions.stop && permissions.approveTools
    val rows: List<Pair<String, String>> = if (full) listOf(stringResource(R.string.full_access) to stringResource(R.string.full_access_summary))
    else listOf((if (permissions.allChats) stringResource(R.string.all_conversations)
        else stringResource(R.string.shared_conversations, permissions.chatIds.size)) to "") + listOf(R.string.manage_conversations to permissions.manageChats, R.string.create_conversations to permissions.createChats,
        R.string.send_messages to permissions.send, R.string.stop_responses to permissions.stop,
        R.string.approve_tools to permissions.approveTools).map { (label, allowed) ->
        stringResource(label) to stringResource(if (allowed) R.string.allowed else R.string.not_allowed)
    }
    Column(modifier.fillMaxWidth()) {
        rows.forEachIndexed { index, (label, value) ->
            Row(Modifier.fillMaxWidth().heightIn(min = 48.dp)
                .drawBehind { drawLine(hairline, Offset(0f, 0f), Offset(size.width, 0f), strokeWidth = 1f) }
                .padding(vertical = 12.dp).semantics(mergeDescendants = true) {},
                verticalAlignment = Alignment.CenterVertically) {
                Text(label, Modifier.weight(1f), fontSize = 15.5.sp, fontWeight = if (full && index == 0) FontWeight.SemiBold else FontWeight.Normal)
                if (value.isNotEmpty()) Text(value, Modifier.padding(start = 12.dp).weight(1f, fill = false), color = muted, fontSize = 14.sp,
                    textAlign = TextAlign.End)
            }
        }
        if (permissions.allChats) Text(stringResource(R.string.regent_permission), Modifier.fillMaxWidth()
            .drawBehind { drawLine(hairline, Offset(0f, 0f), Offset(size.width, 0f), strokeWidth = 1f) }
            .padding(top = 12.dp), color = muted, fontSize = 13.5.sp, lineHeight = 19.sp)
    }
}

@Composable
fun PairingProgress(status: String, color: Color = MaterialTheme.colorScheme.onSurface) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp),
        modifier = Modifier.semantics(mergeDescendants = true) {}) {
        CircularProgressIndicator(Modifier.size(20.dp), color = color, strokeWidth = 2.dp)
        Text(status, color = color)
    }
}

@Composable
fun ClientPermissionsView(device: ClientDevice, origin: String) {
    Column(Modifier.fillMaxWidth().border(PresentationTokens.borderWidth.dp, MaterialTheme.colorScheme.outline,
        androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.card))
        .padding(PresentationTokens.spacePage.dp), verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceSmall.dp)) {
        Text(stringResource(R.string.desktop_access), style = MaterialTheme.typography.titleLarge)
        Text(device.name, style = MaterialTheme.typography.titleMedium)
        Text(origin, style = MaterialTheme.typography.bodySmall)
        Text(if (device.permissions.allChats) stringResource(R.string.all_conversations)
            else stringResource(R.string.shared_conversations, device.permissions.chatIds.size))
        if (device.permissions.allChats) Text(stringResource(R.string.regent_permission), style = MaterialTheme.typography.bodySmall)
        listOf(R.string.manage_conversations to device.permissions.manageChats, R.string.create_conversations to device.permissions.createChats,
            R.string.send_messages to device.permissions.send, R.string.stop_responses to device.permissions.stop, R.string.approve_tools to device.permissions.approveTools).forEach { (label, enabled) ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text(stringResource(label))
                Text(stringResource(if (enabled) R.string.allowed else R.string.not_allowed), color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Text(stringResource(R.string.manage_access), style = MaterialTheme.typography.bodySmall)
        Text(stringResource(R.string.tool_approval_desktop), style = MaterialTheme.typography.bodySmall)
    }
}
