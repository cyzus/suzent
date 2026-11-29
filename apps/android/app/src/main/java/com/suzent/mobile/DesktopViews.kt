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
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** A desktop's identity mark: its colour as an ink-bordered tile carrying the computer glyph. */
@Composable
internal fun DesktopBadge(id: String, size: Dp = 36.dp) {
    Box(Modifier.size(size).background(Color(desktopColor(id))).border(1.5.dp, Color.Black), contentAlignment = Alignment.Center) {
        Icon(painterResource(R.drawable.ic_desktop), contentDescription = null, tint = Color.Black, modifier = Modifier.size(size / 2))
    }
}

/** Section label for desktop lists, in the sidebar's spaced capitals. */
@Composable
internal fun DesktopListLabel(text: String, modifier: Modifier = Modifier) {
    Text(text.uppercase(), modifier, fontSize = PresentationTokens.typeSidebarSection.sp, fontWeight = FontWeight.Bold,
        letterSpacing = 1.6.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

/** The connection line: a green square while this phone is linked to the desktop, then its address. */
@Composable
internal fun DesktopStatusLine(origin: String, connected: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Box(Modifier.size(7.dp).background(if (connected) Color(PresentationTokens.green) else MaterialTheme.colorScheme.outlineVariant)
            .border(1.dp, Color.Black))
        Text(if (connected) stringResource(R.string.desktop_connected, origin) else origin,
            fontSize = PresentationTokens.typeLabel.sp, fontFamily = FontFamily.Monospace,
            color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/**
 * One saved desktop as a switcher card. The current one carries a yellow tag; a desktop being checked shows a spinner;
 * the rest point onward, since tapping switches to them. [origin] is the address actually reached when it differs from
 * the saved one; [trailing] replaces the end slot.
 */
@Composable
internal fun DesktopCard(desktop: SavedDesktop, active: Boolean, checking: Boolean, enabled: Boolean,
                         onClick: () -> Unit, modifier: Modifier = Modifier, onClickLabel: String? = null,
                         connected: Boolean = false, origin: String? = null, trailing: (@Composable () -> Unit)? = null) {
    val ink = MaterialTheme.colorScheme.onSurface
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Row(modifier.fillMaxWidth().heightIn(min = 68.dp)
        .background(MaterialTheme.colorScheme.surface)
        .border(1.dp, MaterialTheme.colorScheme.outlineVariant)
        .semantics { selected = active }
        .clickable(enabled = enabled, role = Role.Button, onClickLabel = onClickLabel, onClick = onClick)
        .padding(horizontal = PresentationTokens.spaceMedium.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(PresentationTokens.spaceMedium.dp)) {
        DesktopBadge(desktop.id)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(desktop.name, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold, color = ink,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (checking) Text(stringResource(R.string.desktop_checking), fontSize = PresentationTokens.typeLabel.sp,
                fontFamily = FontFamily.Monospace, color = muted, maxLines = 1)
            else DesktopStatusLine(displayOrigin(origin ?: desktop.connection.origin), connected)
        }
        when {
            trailing != null -> trailing()
            checking -> CircularProgressIndicator(Modifier.size(18.dp), color = ink, strokeWidth = 2.dp)
            active -> Text(stringResource(R.string.desktop_current_tag).uppercase(),
                Modifier.background(suzentYellow()).border(1.5.dp, Color.Black).padding(horizontal = 6.dp, vertical = 2.dp),
                fontSize = PresentationTokens.typeSidebarSection.sp, fontWeight = FontWeight.Black, letterSpacing = 1.sp, color = Color.Black)
            else -> Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null, tint = muted, modifier = Modifier.size(16.dp))
        }
    }
}
