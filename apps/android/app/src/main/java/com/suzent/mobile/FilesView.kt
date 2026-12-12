package com.suzent.mobile

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.text.format.Formatter
import android.webkit.MimeTypeMap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private enum class FileFilter(val label: Int, val empty: Int) {
    ALL(R.string.files_filter_all, R.string.files_empty_title),
    IMAGES(R.string.files_filter_images, R.string.files_empty_images),
    DOCUMENTS(R.string.files_filter_documents, R.string.files_empty_documents);

    fun admits(item: Artifact): Boolean = when (this) {
        ALL -> true
        IMAGES -> item.isImage
        DOCUMENTS -> !item.isImage
    }
}

/** Everything the agent made or sent, across the conversations this phone may see. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun FilesTabView(model: MobileModel, openChat: (Chat) -> Unit) {
    val scope = rememberCoroutineScope()
    var filter by rememberSaveable { mutableStateOf(FileFilter.ALL) }
    var refreshing by remember { mutableStateOf(false) }
    var previewing by remember { mutableStateOf<Artifact?>(null) }
    LaunchedEffect(model.connected, model.isDemo, model.device) { if (model.connected) model.refreshFiles() }
    val supported = model.filesSupported
    val shown = model.files.filter(filter::admits)
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        TabTitle(stringResource(R.string.tab_files), subtleDivider = true)
        if (supported && model.files.isNotEmpty()) {
            SuzentSegmentedTabs(FileFilter.entries, filter, { filter = it }, { stringResource(it.label) },
                Modifier.padding(horizontal = 16.dp, vertical = 10.dp))
        }
        PullToRefreshBox(isRefreshing = refreshing, modifier = Modifier.weight(1f).fillMaxWidth(), onRefresh = {
            refreshing = true
            scope.launch { try { model.refreshFiles().join() } finally { refreshing = false } }
        }) {
            LazyVerticalGrid(GridCells.Fixed(2), Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 6.dp, bottom = 24.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                model.filesError?.let { error ->
                    item(span = { GridItemSpan(2) }) {
                        Text(error, color = MaterialTheme.colorScheme.error, fontSize = PresentationTokens.typeCaption.sp)
                    }
                }
                // The first frame comes before the first load has even started, so "not loading" alone would
                // flash the empty state on every visit; wait until a load has finished.
                val settled = model.filesLoaded || !model.connected
                if (shown.isEmpty() && settled && !model.filesLoading && model.filesError == null) {
                    item(span = { GridItemSpan(2) }) { FilesEmptyState(filter, supported || !model.filesLoaded) }
                }
                items(shown, key = { it.id }) { item ->
                    FileCard(item, loader = { model.artifactFile(it) }) { previewing = item }
                }
            }
        }
    }
    previewing?.let { item ->
        val chat = item.chatId?.let { model.fileChats[it] }
        val openConversation = chat?.let { { previewing = null; openChat(it) } }
        if (item.isImage) ImagePreview(item, model, openConversation) { previewing = null }
        else DocumentPreview(item, model, openConversation) { previewing = null }
    }
}

@Composable
private fun FilesEmptyState(filter: FileFilter, supported: Boolean) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 96.dp), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Icon(painterResource(if (filter == FileFilter.IMAGES) R.drawable.ic_tool_photo else R.drawable.ic_tool_document_text),
            contentDescription = null, modifier = Modifier.size(36.dp),
            tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.75f))
        Text(stringResource(filter.empty), fontSize = 18.sp, fontWeight = FontWeight.Bold)
        Text(stringResource(if (supported) R.string.files_empty_body else R.string.files_unsupported),
            color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = PresentationTokens.typeCaption.sp, textAlign = TextAlign.Center)
    }
}

/** One file: a thumbnail or type cover above its name, size and the chat that made it. */
@Composable
private fun FileCard(item: Artifact, loader: suspend (Artifact) -> File?, open: () -> Unit) {
    val context = LocalContext.current
    val shape = RoundedCornerShape(PresentationTokens.radiusControl.dp)
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface, shape)
        .border(PresentationTokens.borderWidth.dp, MaterialTheme.colorScheme.outline, shape)
        .clickable(onClickLabel = stringResource(R.string.media_open, item.name), onClick = open)
        .semantics { contentDescription = item.name }) {
        Box(Modifier.fillMaxWidth().aspectRatio(1.2f), contentAlignment = Alignment.Center) {
            if (item.isImage) ImageThumbnail(item, loader) else DocumentCover(item)
        }
        HorizontalDivider(thickness = 1.dp, color = suzentLine)
        Column(Modifier.padding(horizontal = 10.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(item.name, fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.SemiBold,
                maxLines = 1, overflow = TextOverflow.MiddleEllipsis)
            Text(listOfNotNull(Formatter.formatShortFileSize(context, item.size), item.chatTitle).joinToString(" · "),
                fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
    }
}

@Composable
private fun ImageThumbnail(item: Artifact, loader: suspend (Artifact) -> File?) {
    val preview by produceState<Bitmap?>(null, item.id) {
        value = loader(item)?.let { file -> withContext(Dispatchers.IO) { decodeImage(file, 480) } }
    }
    val image = preview
    if (image != null) Image(image.asImageBitmap(), null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
    else Icon(painterResource(R.drawable.ic_tool_photo), null, Modifier.size(28.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun DocumentCover(item: Artifact, badge: Int = 56) {
    val extension = item.media.extension.take(4)
    Box(Modifier.fillMaxSize().background(fileCover(extension)), contentAlignment = Alignment.Center) {
        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Icon(painterResource(documentIcon(item)), null, Modifier.size(badge.dp * 0.5f), tint = MaterialTheme.colorScheme.onSurface)
            Text(if (extension.isEmpty()) "FILE" else ".${extension.uppercase()}", fontSize = 11.sp,
                fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSurface)
        }
    }
}

private fun documentIcon(item: Artifact): Int = when (item.kind) {
    "video", "audio" -> R.drawable.ic_media_play
    else -> R.drawable.ic_tool_document_text
}

@Composable
private fun ImagePreview(item: Artifact, model: MobileModel, openConversation: (() -> Unit)?, close: () -> Unit) {
    val file by produceState<File?>(null, item.id) { value = model.artifactFile(item) }
    val ready = file
    if (ready != null) FileImageViewer(ready, item.name, close, openConversation)
    else DocumentPreview(item, model, openConversation, close)
}

/** Downloads a document with progress, then hands it to a viewer app; Share and the source chat stay at hand. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DocumentPreview(item: Artifact, model: MobileModel, openConversation: (() -> Unit)?, close: () -> Unit) {
    val context = LocalContext.current
    var progress by remember(item.id) { mutableStateOf<Float?>(null) }
    var attempt by remember(item.id) { mutableStateOf(0) }
    var noViewer by remember(item.id) { mutableStateOf(false) }
    var file by remember(item.id) { mutableStateOf<File?>(null) }
    var failed by remember(item.id) { mutableStateOf(false) }
    LaunchedEffect(item.id, attempt) {
        failed = false
        val ready = model.artifactFile(item) { progress = it }
        file = ready
        if (ready == null) failed = true
        else if (!item.isImage) noViewer = !viewFile(context, ready, item.contentType)
    }
    ModalBottomSheet(onDismissRequest = close, shape = suzentSheetShape(), containerColor = MaterialTheme.colorScheme.surface,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp).padding(bottom = PresentationTokens.spacePage.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            val shape = RoundedCornerShape(PresentationTokens.radiusControl.dp)
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Box(Modifier.size(64.dp).border(PresentationTokens.borderWidth.dp, MaterialTheme.colorScheme.outline, shape)
                    .background(fileCover(item.media.extension.take(4)), shape), contentAlignment = Alignment.Center) {
                    Icon(painterResource(documentIcon(item)), null, Modifier.size(28.dp), tint = MaterialTheme.colorScheme.onSurface)
                }
                Column(Modifier.weight(1f)) {
                    Text(item.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold,
                        maxLines = 2, overflow = TextOverflow.MiddleEllipsis)
                    Text(listOfNotNull(Formatter.formatShortFileSize(context, item.size), item.chatTitle).joinToString(" · "),
                        fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
            val ready = file
            when {
                failed -> Text(stringResource(R.string.files_download_failed), color = MaterialTheme.colorScheme.error,
                    fontSize = PresentationTokens.typeCaption.sp)
                ready == null -> Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    val fraction = progress
                    if (fraction == null) LinearProgressIndicator(Modifier.fillMaxWidth().height(4.dp), color = MaterialTheme.colorScheme.onSurface,
                        trackColor = suzentLine)
                    else LinearProgressIndicator({ fraction }, Modifier.fillMaxWidth().height(4.dp), color = MaterialTheme.colorScheme.onSurface,
                        trackColor = suzentLine)
                    Text(if (fraction == null) stringResource(R.string.files_downloading)
                        else stringResource(R.string.files_downloading_percent, (fraction * 100).toInt()),
                        fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                noViewer -> Text(stringResource(R.string.files_no_viewer), fontSize = PresentationTokens.typeCaption.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            if (failed) SuzentAction(stringResource(R.string.files_retry), { attempt++ })
            else SuzentAction(stringResource(R.string.files_open), {
                ready?.let { noViewer = !viewFile(context, it, item.contentType) }
            }, prominent = true, enabled = ready != null, leadingIcon = R.drawable.ic_open_external)
            SuzentAction(stringResource(R.string.files_share), { ready?.let { shareFile(context, it) } },
                enabled = ready != null, leadingIcon = R.drawable.ic_share)
            openConversation?.let {
                SuzentAction(stringResource(R.string.files_open_conversation), it, leadingIcon = R.drawable.ic_tool_chat_bubble_left_right)
            }
        }
    }
}

/** Opens a downloaded file in whichever app views its type; false when none can. */
private fun viewFile(context: Context, file: File, contentType: String): Boolean {
    val uri = FileProvider.getUriForFile(context, "${context.packageName}.attachments", file)
    val type = contentType.takeIf { it != "application/octet-stream" }
        ?: MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase()) ?: "*/*"
    val view = Intent(Intent.ACTION_VIEW).setDataAndType(uri, type).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    return try { context.startActivity(view); true }
    catch (_: ActivityNotFoundException) { false }
}
