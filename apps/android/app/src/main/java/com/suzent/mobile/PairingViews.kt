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
        Column(Modifier.widthIn(max = 480.dp).fillMaxWidth().verticalScroll(rememberScrollState()).heightIn(min = maxHeight)
            .padding(horizontal = 4.dp).padding(bottom = PresentationTokens.spaceSmall.dp)) {
            Spacer(Modifier.weight(0.6f).heightIn(min = PresentationTokens.spaceLarge.dp))
            GreetingCube(engaged = false, modifier = Modifier.size(112.dp).offset(x = (-8).dp))
            Text(stringResource(R.string.pairing_heading), Modifier.padding(top = PresentationTokens.spaceMedium.dp).semantics { heading() },
                fontSize = 28.sp, lineHeight = 34.sp, fontWeight = FontWeight.Bold)
            Text(stringResource(R.string.pairing_intro), Modifier.padding(top = 8.dp),
                color = muted, fontSize = 15.5.sp, lineHeight = 22.sp)
            PairingSteps(Modifier.padding(top = 36.dp))
            Spacer(Modifier.weight(1f).heightIn(min = PresentationTokens.spaceLarge.dp))
            SuzentSoftAction(stringResource(R.string.scan_desktop), scan, Modifier.fillMaxWidth(), prominent = true)
            SuzentTextButton(onClick = { paste = true }, modifier = Modifier.align(Alignment.CenterHorizontally).padding(top = 6.dp)) {
                Text(stringResource(R.string.paste_invitation), fontSize = 15.sp, fontWeight = FontWeight.Medium)
            }
            val uriHandler = LocalUriHandler.current
            Row(Modifier.align(Alignment.CenterHorizontally).padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                SuzentTextButton(onClick = model::startDemo) {
                    Text(stringResource(R.string.demo_enter), color = muted, fontSize = PresentationTokens.typeCaption.sp)
                }
                Text("·", color = muted, modifier = Modifier.clearAndSetSemantics {})
                SuzentTextButton(onClick = { uriHandler.openUri(PRIVACY_POLICY_URL) }) {
                    Text(stringResource(R.string.privacy_policy), color = muted, fontSize = PresentationTokens.typeCaption.sp)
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

@Composable
private fun PairingSteps(modifier: Modifier = Modifier) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val hairline = suzentHairline
    val steps = listOf(R.string.pairing_step_open, R.string.pairing_step_generate, R.string.pairing_step_scan)
    Column(modifier.fillMaxWidth()) {
        Text(stringResource(R.string.pairing_steps_heading), fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = muted,
            modifier = Modifier.padding(bottom = 4.dp).semantics { heading() })
        steps.forEachIndexed { index, step ->
            Row(Modifier.fillMaxWidth().heightIn(min = 52.dp)
                .drawBehind { if (index > 0) drawLine(hairline, Offset(0f, 0f), Offset(size.width, 0f), strokeWidth = 1f) }
                .padding(vertical = 12.dp).semantics(mergeDescendants = true) {},
                verticalAlignment = Alignment.CenterVertically) {
                Text("${index + 1}", Modifier.width(28.dp), fontSize = 15.sp, fontWeight = FontWeight.Bold, color = muted)
                Text(stringResource(step), fontSize = 15.5.sp, lineHeight = 22.sp)
            }
        }
    }
}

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
