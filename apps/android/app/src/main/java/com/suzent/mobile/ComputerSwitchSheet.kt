package com.suzent.mobile

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * Opened from the computer name on the home screen: every computer this phone can show, with whether it can be
 * reached right now. Closes by itself once a switch has gone through.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun ComputerSwitchSheet(model: MobileModel, manage: () -> Unit, dismiss: () -> Unit) {
    var switching by remember { mutableStateOf(false) }
    LaunchedEffect(model.checkingDesktop) {
        if (model.checkingDesktop != null) switching = true
        else if (switching) { switching = false; if (model.error == null) dismiss() }
    }
    ModalBottomSheet(onDismissRequest = dismiss, shape = suzentSheetShape(), containerColor = MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState())
            .padding(horizontal = PresentationTokens.spacePage.dp).padding(bottom = PresentationTokens.spacePage.dp),
            verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceSmall.dp)) {
            Text(stringResource(R.string.switch_computer), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text(stringResource(R.string.switch_computer_hint), fontSize = PresentationTokens.typeLabel.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(bottom = 4.dp))
            val identity = model.identity
            val (mine, others) = if (identity == null) model.desktops.desktops to emptyList()
                else model.desktops.desktops.partition(model::isInIdentity)
            mine.forEach { desktop -> key(desktop.id) { SavedDesktopChoice(model, desktop) } }
            if (identity != null) model.identityComputersElsewhere.forEach { device -> key(device.key) { RosterComputerChoice(model, device) } }
            if (others.isNotEmpty()) {
                DesktopListLabel(stringResource(R.string.other_desktops), Modifier.padding(top = PresentationTokens.spaceSmall.dp))
                others.forEach { desktop -> key(desktop.id) { SavedDesktopChoice(model, desktop) } }
            }
            model.error?.let { Text(it, fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.error) }
            Text(stringResource(R.string.manage_my_devices), Modifier.padding(top = PresentationTokens.spaceSmall.dp)
                .clickable(role = Role.Button) { dismiss(); manage() }.padding(vertical = 8.dp),
                fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.Bold, textDecoration = TextDecoration.Underline)
        }
    }
}

@Composable
internal fun SavedDesktopChoice(model: MobileModel, desktop: SavedDesktop) {
    val active = desktop.id == model.desktops.activeId
    // While another computer is shown through this one, tapping this one goes back to it.
    val showingOther = active && model.shownComputer != null
    val status = when {
        showingOther -> stringResource(R.string.computer_paired_here)
        active -> stringResource(R.string.computer_in_use)
        else -> stringResource(R.string.computer_paired)
    }
    ComputerChoiceRow(desktop.name, status, online = if (active) model.connected else null,
        current = active && !showingOther,
        checking = model.checkingDesktop == desktop.id && model.checkingComputer.isNullOrEmpty(),
        onClick = when {
            showingOther -> { { model.switchComputer(null) } }
            active -> null
            else -> { { model.switchDesktop(desktop.id) } }
        }?.takeIf { model.checkingDesktop == null && !model.streaming })
}

@Composable
internal fun RosterComputerChoice(model: MobileModel, device: IdentityRoster.Device) {
    val computer = model.computerFor(device)
    val through = model.desktops.active?.name.orEmpty()
    if (computer == null) {
        val reason = if (model.identityPhone?.preset != IdentityRoster.Preset.FULL) R.string.computer_needs_full
            else R.string.identity_not_paired_here
        ComputerChoiceRow(device.name, stringResource(reason), online = null, dimmed = true)
        return
    }
    val current = model.shownComputer?.id == computer.id
    ComputerChoiceRow(computer.name,
        if (current) stringResource(R.string.computer_in_use)
        else stringResource(if (computer.online) R.string.computer_through else R.string.computer_through_offline, through),
        online = computer.online, current = current, dimmed = !computer.online,
        checking = model.checkingComputer == computer.id,
        onClick = { model.switchComputer(computer) }.takeIf { computer.online && !current && model.checkingDesktop == null && !model.streaming })
}

/** One computer to pick: its name, a status line with a dot when its reachability is known, and what tapping does. */
@Composable
internal fun ComputerChoiceRow(name: String, status: String, online: Boolean?, current: Boolean = false, checking: Boolean = false,
                               dimmed: Boolean = false, onClick: (() -> Unit)? = null) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Row(Modifier.fillMaxWidth().heightIn(min = 64.dp).alpha(if (dimmed) 0.55f else 1f)
        .background(MaterialTheme.colorScheme.surface)
        .border(if (current) 2.dp else 1.dp, if (current) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.outlineVariant)
        .semantics(mergeDescendants = true) { selected = current }
        .then(if (onClick != null) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier)
        .padding(horizontal = PresentationTokens.spaceMedium.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
        Icon(painterResource(R.drawable.ic_desktop), contentDescription = null, tint = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier.size(20.dp))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(name, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (online != null) Box(Modifier.size(7.dp)
                    .background(if (online) Color(PresentationTokens.green) else MaterialTheme.colorScheme.outlineVariant)
                    .border(1.dp, Color.Black))
                Text(status, fontSize = PresentationTokens.typeLabel.sp, color = muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        when {
            checking -> CircularProgressIndicator(Modifier.size(18.dp), color = MaterialTheme.colorScheme.onSurface, strokeWidth = 2.dp)
            current -> Text(stringResource(R.string.desktop_current_tag).uppercase(),
                Modifier.background(suzentYellow()).border(1.5.dp, Color.Black).padding(horizontal = 6.dp, vertical = 2.dp),
                fontSize = PresentationTokens.typeSidebarSection.sp, fontWeight = FontWeight.Black, letterSpacing = 1.sp, color = Color.Black)
            onClick != null -> Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null, tint = muted,
                modifier = Modifier.size(16.dp))
        }
    }
}
