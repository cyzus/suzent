package com.suzent.mobile

import androidx.compose.ui.draw.clip
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.text.format.Formatter
import android.webkit.MimeTypeMap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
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
import androidx.compose.material3.CircularProgressIndicator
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
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import java.io.File
import kotlinx.coroutines.launch

/** The same kinds as the desktop's Artifacts page. */
private enum class FileFilter(val label: Int, val empty: Int) {
    ALL(R.string.files_filter_all, R.string.files_empty_title),
    IMAGES(R.string.files_filter_images, R.string.files_empty_images),
    MEDIA(R.string.files_filter_media, R.string.files_empty_media),
    FILES(R.string.files_filter_files, R.string.files_empty_title);

    fun admits(item: Artifact): Boolean = when (this) {
        ALL -> true
        IMAGES -> item.isImage
        MEDIA -> item.kind == "video" || item.kind == "audio"
        FILES -> item.kind == "file"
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
    val firstLoad = model.connected && !model.filesLoaded && model.files.isEmpty() && model.filesError == null
    Column(Modifier.fillMaxSize().statusBarsPadding()) {
        // Left-aligned like the Chats and Inbox tabs.
        Column(Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, top = 10.dp, bottom = 6.dp)) {
            Text(stringResource(R.string.tab_files), fontSize = 24.sp, fontWeight = FontWeight.Bold,
                modifier = Modifier.semantics { heading() })
            ActiveDesktopLabel(model)
        }
        // Shown while loading too, so the list doesn't jump down when the files arrive.
        if (firstLoad || (supported && model.files.isNotEmpty())) {
            SuzentTextTabs(FileFilter.entries, filter, { filter = it }, { stringResource(it.label) },
                Modifier.padding(horizontal = 8.dp))
        }
        PullToRefreshBox(isRefreshing = refreshing, modifier = Modifier.weight(1f).fillMaxWidth(), onRefresh = {
            refreshing = true
            scope.launch { try { model.refreshFiles().join() } finally { refreshing = false } }
        }) {
            LazyVerticalGrid(GridCells.Fixed(2), Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 0.dp, bottom = 24.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp)) {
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
                if (firstLoad) item(key = "loading", span = { GridItemSpan(2) }) { FilesLoading(filter) }
                // Each day shows its pictures and videos as thumbnails first, then its documents as rows.
                fileDayGroups(shown, java.time.ZoneId.systemDefault()).forEach { group ->
                    item(key = "day:${group.day}", span = { GridItemSpan(2) }) {
                        Text(dayHeadingText(group.day), fontSize = 13.sp, fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(start = 4.dp, top = 16.dp, bottom = 8.dp).semantics { heading() })
                    }
                    items(group.visuals, key = { it.id }) { item ->
                        VisualTile(item, coverLoader = {
                            if (it.isVideo) model.artifactVideoCover(it) else model.artifactThumbnail(it, 480)?.let { image -> MediaCover(image) }
                        }) { previewing = item }
                    }
                    group.documents.forEachIndexed { index, item ->
                        item(key = item.id, span = { GridItemSpan(2) }) {
                            DocumentRow(item, divider = index > 0) { previewing = item }
                        }
                    }
                }
            }
        }
    }
    previewing?.let { item ->
        val chat = item.chatId?.let { id -> model.fileChats[id] ?: Chat(id, item.chatTitle.orEmpty(), false, emptyList()) }
        val openConversation = chat?.let { { previewing = null; openChat(it) } }
        if (item.isImage) ImagePreview(item, model, openConversation) { previewing = null }
        else if (item.isVideo) VideoPreview(item, model, openConversation) { previewing = null }
        else DocumentPreview(item, model, openConversation) { previewing = null }
    }
}

/** A placeholder day while the first list loads, shaped like the real one for the chosen filter. */
@Composable
private fun FilesLoading(filter: FileFilter) {
    val label = stringResource(R.string.files_loading)
    val line = RoundedCornerShape(4.dp)
    Column(Modifier.fillMaxWidth().clearAndSetSemantics { contentDescription = label }) {
        SuzentShimmer(Modifier.padding(start = 4.dp, top = 23.dp, bottom = 14.dp).size(64.dp, 12.dp), line)
        if (filter != FileFilter.FILES) repeat(if (filter == FileFilter.IMAGES) 3 else 1) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                repeat(2) {
                    Column(Modifier.weight(1f).padding(bottom = 19.dp)) {
                        SuzentShimmer(Modifier.fillMaxWidth().aspectRatio(1.2f), RoundedCornerShape(MobileRadius.control))
                        SuzentShimmer(Modifier.padding(top = 15.dp).fillMaxWidth(.75f).height(11.dp), line)
                        SuzentShimmer(Modifier.padding(top = 16.dp).fillMaxWidth(.5f).height(9.dp), line)
                    }
                }
            }
        }
        if (filter != FileFilter.IMAGES) repeat(if (filter == FileFilter.FILES) 7 else 4) { index ->
            Row(Modifier.fillMaxWidth().padding(start = 4.dp, top = 17.dp, bottom = 17.dp),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                SuzentShimmer(Modifier.size(22.dp), line)
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(15.dp)) {
                    SuzentShimmer(Modifier.fillMaxWidth(if (index % 2 == 0) .7f else .55f).height(13.dp), line)
                    SuzentShimmer(Modifier.fillMaxWidth(if (index % 2 == 0) .4f else .45f).height(10.dp), line)
                }
            }
        }
    }
}

@Composable
private fun FilesEmptyState(filter: FileFilter, supported: Boolean) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 96.dp), horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Icon(painterResource(when (filter) {
            FileFilter.IMAGES -> R.drawable.ic_tool_photo
            FileFilter.MEDIA -> R.drawable.ic_media_play
            else -> R.drawable.ic_tool_document_text
        }),
            contentDescription = null, modifier = Modifier.size(36.dp),
            tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.75f))
        Text(stringResource(filter.empty), fontSize = 18.sp, fontWeight = FontWeight.Bold)
        Text(stringResource(if (supported) R.string.files_empty_body else R.string.files_unsupported),
            color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = PresentationTokens.typeCaption.sp, textAlign = TextAlign.Center)
    }
}

/** One picture or video: its thumbnail in a hairline frame, then its name and the chat that made it. */
@Composable
private fun VisualTile(item: Artifact, coverLoader: suspend (Artifact) -> MediaCover?, open: () -> Unit) {
    val context = LocalContext.current
    val shape = RoundedCornerShape(MobileRadius.control)
    Column(Modifier.fillMaxWidth().padding(bottom = 12.dp)
        .clickable(onClickLabel = stringResource(R.string.media_open, item.name), onClick = open)
        .semantics { contentDescription = item.name }, verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Box(Modifier.fillMaxWidth().aspectRatio(1.2f).clip(shape).background(MaterialTheme.colorScheme.surface, shape)
            .border(1.dp, suzentHairline, shape), contentAlignment = Alignment.Center) {
            var loading by remember(item.id) { mutableStateOf(true) }
            val cover by produceState<MediaCover?>(null, item.id) {
                value = coverLoader(item)
                loading = false
            }
            androidx.compose.animation.Crossfade(cover to loading, label = "thumbnail") { (shown, waiting) ->
                Box(Modifier.fillMaxSize().background(if (item.isVideo && shown != null) Color.Black else Color.Transparent),
                    contentAlignment = Alignment.Center) { MediaCoverImage(shown, item.isVideo, waiting) }
            }
        }
        Text(item.name, fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.Medium,
            maxLines = 1, overflow = TextOverflow.MiddleEllipsis, modifier = Modifier.padding(top = 6.dp))
        Text(listOfNotNull(Formatter.formatShortFileSize(context, item.size), item.chatTitle).joinToString(" · "),
            fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
            maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** One document: a line icon in its type's colour, its name, then type, size and the chat that made it. */
@Composable
private fun DocumentRow(item: Artifact, divider: Boolean, open: () -> Unit) {
    val context = LocalContext.current
    val extension = item.media.extension.take(4)
    val tint = fileTypeTint(extension)
    val hairline = suzentHairline
    Row(Modifier.fillMaxWidth()
        .drawBehind { if (divider) drawLine(hairline, Offset(38.dp.toPx(), 0f), Offset(size.width, 0f), strokeWidth = 1f) }
        .clickable(onClickLabel = stringResource(R.string.media_open, item.name), onClick = open)
        .semantics(mergeDescendants = true) { contentDescription = item.name }
        .padding(start = 4.dp, top = 11.dp, bottom = 11.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Icon(painterResource(documentIcon(item.media)), null, Modifier.size(22.dp), tint = tint)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(item.name, fontSize = 15.sp, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.MiddleEllipsis)
            Row {
                if (extension.isNotEmpty()) Text("${extension.uppercase()} · ", fontSize = PresentationTokens.typeLabel.sp,
                    fontWeight = FontWeight.SemiBold, color = tint, maxLines = 1)
                Text(listOfNotNull(Formatter.formatShortFileSize(context, item.size), item.chatTitle).joinToString(" · "),
                    fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

/** A type's cover colour as ink: the pale cover itself on dark, deepened to stay readable on light. */
@Composable
internal fun fileTypeTint(extension: String): Color {
    val (light, _) = PresentationTokens.fileCovers[extension] ?: PresentationTokens.fileCovers.getValue("default")
    val cover = Color(light)
    return if (isSystemInDarkTheme()) cover else lerp(cover, Color.Black, .55f)
}

/** A day's files, pictures and videos split from documents so each lays out its own way. */
private data class FileDayGroup(val day: java.time.LocalDate, val visuals: List<Artifact>, val documents: List<Artifact>)

private fun fileDayGroups(items: List<Artifact>, zone: java.time.ZoneId): List<FileDayGroup> =
    items.groupBy { java.time.Instant.ofEpochMilli((it.modified * 1000).toLong()).atZone(zone).toLocalDate() }
        .map { (day, files) -> files.partition { it.isImage || it.isVideo }.let { (visuals, documents) -> FileDayGroup(day, visuals, documents) } }

internal fun documentIcon(item: MediaItem): Int = when {
    item.kind == "video" || item.kind == "audio" -> R.drawable.ic_media_play
    item.extension in setOf("csv", "tsv", "xls", "xlsx") -> R.drawable.ic_tool_clipboard_document_list
    else -> R.drawable.ic_tool_document_text
}

@Composable
private fun ImagePreview(item: Artifact, model: MobileModel, openConversation: (() -> Unit)?, close: () -> Unit) {
    val file by produceState<File?>(null, item.id) { value = model.artifactFile(item) }
    val ready = file
    if (ready != null) FileImageViewer(ready, item.name, close, openConversation)
    else DocumentPreview(item, model, openConversation, close)
}

/** A video full screen: its cover and the download's progress, then the player. */
@Composable
private fun VideoPreview(item: Artifact, model: MobileModel, openConversation: (() -> Unit)?, close: () -> Unit) {
    var attempt by remember(item.id) { mutableStateOf(0) }
    var progress by remember(item.id) { mutableStateOf<Float?>(null) }
    var failed by remember(item.id) { mutableStateOf(false) }
    var file by remember(item.id) { mutableStateOf<File?>(null) }
    val cover by produceState<MediaCover?>(null, item.id) { value = model.artifactVideoCover(item) }
    LaunchedEffect(item.id, attempt) {
        failed = false
        progress = null
        file = model.artifactFile(item) { progress = it }
        failed = file == null
    }
    ImmersiveViewer(close, canDrag = { true },
        toolbar = { ViewerToolbar(item.name, item.name, close, file, openConversation) }) {
        Box(Modifier.fillMaxSize().padding(top = ViewerToolbarHeight), contentAlignment = Alignment.Center) {
            val ready = file
            if (ready != null) VideoPlayer(ready, item.name, cover, autoplay = true, Modifier.fillMaxSize())
            else {
                cover?.let { Image(it.image.asImageBitmap(), item.name, Modifier.fillMaxSize(), contentScale = ContentScale.Fit, alpha = .5f) }
                Column(Modifier.padding(horizontal = 32.dp), horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (failed) {
                        Text(stringResource(R.string.files_download_failed), color = Color.White, fontSize = PresentationTokens.typeCaption.sp)
                        SuzentAction(stringResource(R.string.files_retry), { attempt++ }, compact = true)
                    } else {
                        val fraction = progress
                        if (fraction == null) CircularProgressIndicator(color = Color.White, modifier = Modifier.size(32.dp))
                        else CircularProgressIndicator({ fraction }, Modifier.size(32.dp), color = Color.White, trackColor = Color.White.copy(alpha = .3f))
                        Text(if (fraction == null) stringResource(R.string.files_downloading)
                            else stringResource(R.string.files_downloading_percent, (fraction * 100).toInt()),
                            color = Color.White, fontSize = PresentationTokens.typeMeta.sp)
                    }
                }
            }
        }
    }
}

/** Downloads a document with progress, then shows a PDF here or hands anything else to a viewer app; Share and the source chat stay at hand. */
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
        else if (!item.isImage && !isPdf(item.name)) noViewer = !viewFile(context, ready, item.contentType)
    }
    file?.takeIf { isPdf(item.name) }?.let { pdf ->
        PdfViewer(pdf, item.name, close, openConversation)
        return
    }
    ModalBottomSheet(onDismissRequest = close, shape = suzentSheetShape(), dragHandle = { SuzentSheetHandle() }, containerColor = MaterialTheme.colorScheme.surface,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp).padding(bottom = PresentationTokens.spacePage.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            val shape = RoundedCornerShape(MobileRadius.control)
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Box(Modifier.size(64.dp).clip(shape)
                    .background(fileCover(item.media.extension.take(4)), shape), contentAlignment = Alignment.Center) {
                    Icon(painterResource(documentIcon(item.media)), null, Modifier.size(28.dp), tint = MaterialTheme.colorScheme.onSurface)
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
internal fun viewFile(context: Context, file: File, contentType: String): Boolean {
    val uri = FileProvider.getUriForFile(context, "${context.packageName}.attachments", file)
    val type = contentType.takeIf { it != "application/octet-stream" }
        ?: MimeTypeMap.getSingleton().getMimeTypeFromExtension(file.extension.lowercase()) ?: "*/*"
    val view = Intent(Intent.ACTION_VIEW).setDataAndType(uri, type).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    return try { context.startActivity(view); true }
    catch (_: ActivityNotFoundException) { false }
}
