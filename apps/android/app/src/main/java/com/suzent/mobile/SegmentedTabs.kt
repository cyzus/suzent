package com.suzent.mobile

import android.animation.ValueAnimator
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

@Composable
fun <T> SuzentSegmentedTabs(
    options: List<T>,
    selection: T,
    select: (T) -> Unit,
    label: @Composable (T) -> String,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
) {
    require(options.isNotEmpty() && selection in options)
    val dark = isSystemInDarkTheme()
    val block = if (dark) suzentYellow() else Color(PresentationTokens.black)
    val blockText = if (dark) Color.Black else Color.White
    val shape = RoundedCornerShape(PresentationTokens.radiusControl.dp)
    val motion = ValueAnimator.areAnimatorsEnabled()
    BoxWithConstraints(modifier.fillMaxWidth().alpha(if (enabled) 1f else PresentationTokens.disabledAlpha.toFloat())
        .background(Color(if (dark) PresentationTokens.code_header_dark else PresentationTokens.code_bg), shape)
        .border(1.dp, MaterialTheme.colorScheme.outline, shape).padding(3.dp)) {
        val segment = maxWidth / options.size
        val slider by animateDpAsState(segment * options.indexOf(selection),
            if (motion) tween(300) else snap(), label = "segmented tab selection")
        Box(Modifier.matchParentSize()) {
            Box(Modifier.offset(x = slider).width(segment).fillMaxHeight()
                .background(block, RoundedCornerShape(maxOf(PresentationTokens.radiusControl - 3, 0).dp)))
        }
        Row(Modifier.fillMaxWidth().selectableGroup()) {
            options.forEach { option ->
                val selected = option == selection
                Box(Modifier.weight(1f).heightIn(min = 40.dp)
                    .selectable(selected, enabled = enabled, role = Role.Tab) { select(option) }
                    .padding(horizontal = 4.dp, vertical = 8.dp), contentAlignment = Alignment.Center) {
                    Text(label(option), fontSize = PresentationTokens.typeCaption.sp,
                        fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                        color = if (selected) blockText else MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

/** Light text tabs for filtering a phone list: the chosen one in bold ink, the rest muted, no frame.
 *  The Chats and Inbox tabs share it so their filters read the same way. */
@Composable
fun <T> SuzentTextTabs(
    options: List<T>,
    selection: T,
    select: (T) -> Unit,
    label: @Composable (T) -> String,
    modifier: Modifier = Modifier,
) {
    Row(modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        options.forEach { option ->
            val selected = option == selection
            Text(label(option),
                fontSize = 14.sp,
                fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                color = if (selected) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.selectable(selected = selected, role = Role.Tab, onClick = { select(option) })
                    .heightIn(min = 48.dp).wrapContentHeight(Alignment.CenterVertically).padding(horizontal = 12.dp))
        }
    }
}
