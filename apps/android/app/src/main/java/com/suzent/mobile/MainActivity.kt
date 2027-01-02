package com.suzent.mobile

import androidx.compose.animation.core.LinearOutSlowInEasing
import androidx.compose.animation.core.FastOutLinearInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.ui.input.pointer.changedToDown
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.foundation.LocalIndication
import android.Manifest
import android.animation.ValueAnimator
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.compose.PredictiveBackHandler
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.EnterExitState
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.EnterTransition
import androidx.compose.animation.ExitTransition
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.expandVertically
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.tween
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.ui.geometry.Offset
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.customActions
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.layout
import kotlin.math.roundToInt
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

internal object SwitchTest {
    var enabled = false
    var start = 0L
    var target = ""
    var round = 0
    fun frame(id: String, live: Boolean) {
        if (id != target || live != (target == "bench-live") || start == 0L) return
        val ms = (System.nanoTime() - start) / 1_000_000.0
        start = 0L
        android.util.Log.i("SwitchBench", "BENCH $id $round $ms")
    }
}

class MainActivity : ComponentActivity() {
    private val model: MobileModel by viewModels()
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        SwitchTest.enabled = BuildConfig.DEBUG && intent.getBooleanExtra("switchbench", false)
        AppPreferences.load(this)
        enableEdgeToEdge()
        setContent {
            AppPreferencesProvider {
                // System bar icons follow the in-app appearance, not only the system one.
                val dark = isSystemInDarkTheme()
                LaunchedEffect(dark) {
                    val style = SystemBarStyle.auto(android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT) { dark }
                    enableEdgeToEdge(style, style)
                }
                SuzentTheme { MobileScreen(model) }
            }
        }
        if (savedInstanceState == null) openAlert(intent)
        lifecycle.addObserver(LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_START -> model.setForeground(true)
                Lifecycle.Event.ON_STOP -> model.setForeground(false)
                else -> Unit
            }
        })
    }
    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); openAlert(intent) }
    private fun openAlert(intent: Intent?) {
        val subscription = intent?.getStringExtra(AlertNotifications.EXTRA_SUBSCRIPTION) ?: return
        intent.removeExtra(AlertNotifications.EXTRA_SUBSCRIPTION)
        model.openAlert(subscription)
    }
}

/** Window width at which the chat list and the conversation sit side by side. */
private val WideLayoutWidth = 840.dp

private enum class SettingsSubpage { DESKTOPS, DEMO, DESKTOP, PREFERENCES, ABOUT }

@Composable
private fun MobileScreen(model: MobileModel) {
    val dictation = remember(model.selected?.id) { HoldDictation() }
    var showSettings by rememberSaveable { mutableStateOf(false) }
    var repairScanner by remember { mutableStateOf(false) }
    if (repairScanner) PairingScanner(model) { repairScanner = false }
    model.locationRequest?.let { LocationPrompt(it, model::replyLocation, model::closeLocation) }
    var showHome by rememberSaveable { mutableStateOf(true) }
    var returnToRegent by rememberSaveable { mutableStateOf(false) }
    var mailboxWide by rememberSaveable { mutableStateOf(false) }
    var tab by rememberSaveable { mutableStateOf(HomeTab.CHATS) }
    var settingsSubpage by rememberSaveable { mutableStateOf<SettingsSubpage?>(null) }
    var searching by rememberSaveable { mutableStateOf(false) }
    val pageState = rememberSaveableStateHolder()
    val focus = LocalFocusManager.current
    LaunchedEffect(Unit) {
        if (SwitchTest.enabled) {
            kotlinx.coroutines.delay(1500)
            model.startDemo()
            while (!model.connected || model.busy) kotlinx.coroutines.delay(100)
            kotlinx.coroutines.delay(1500)
            showHome = false
            val rows = List(22) { n -> ChatMessage(if (n % 2 == 0) "user" else "assistant",
                if (n % 2 == 0) "Question $n" else "### Result $n\n" + "Some **formatted** output and `code`. ".repeat(36)) }
            val tools = List(149) { n -> MessagePart("tool", toolName = "read", toolCallId = "tool$n", output = "data".repeat(1024), state = "completed") }
            val control = Chat("bench-control", "Control", false, rows.take(2))
            model.seedTest(control)
            val targets = listOf("history", "live").map { kind ->
                val target = Chat("bench-$kind", kind, false, if (kind == "live") rows.dropLast(1) else rows.dropLast(1) + rows.last().copy(parts = tools + MessagePart("text", rows.last().content)))
                model.seedTest(target)
                model.open(target)
                if (kind == "live") model.liveParts = tools + MessagePart("text", rows.last().content)
                kotlinx.coroutines.delay(2000)
                target
            }
            repeat(10) { n ->
                for (target in targets) {
                    model.open(control)
                    kotlinx.coroutines.delay(800)
                    SwitchTest.target = target.id
                    SwitchTest.round = n
                    SwitchTest.start = System.nanoTime()
                    model.open(target.copy(messages = emptyList()))
                    kotlinx.coroutines.delay(1200)
                }
            }
            android.util.Log.i("SwitchBench", "BENCH done")
        } else if (model.canReconnect && !model.connected) model.connect()
    }
    LaunchedEffect(model.connected, model.isDemo, model.desktops.activeId) {
        showSettings = false
        showHome = true
        settingsSubpage = null
        searching = false
        tab = HomeTab.CHATS
        if (model.connected) model.watchNavigation()
    }
    BoxWithConstraints(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)
        .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal))) {
        val wide = maxWidth >= WideLayoutWidth
        LaunchedEffect(showHome, showSettings, model.selected?.id, wide) {
            model.regentVisible = (wide || !showHome) && !showSettings && model.selected?.isRegent == true
            model.chatVisible = (wide || !showHome) && !showSettings
        }
        val openChat: (Chat) -> Unit = { chat -> focus.clearFocus(); returnToRegent = false; model.open(chat); showSettings = false; settingsSubpage = null; showHome = false }
        val openFromRegent: (String, String) -> Unit = { id, title ->
            focus.clearFocus()
            val fromRegent = model.selected?.isRegent == true
            val target = model.chats.firstOrNull { it.id == id } ?: Chat(id, title, false, emptyList())
            if (fromRegent && !target.isRegent) returnToRegent = true
            else if (target.isRegent) returnToRegent = false
            model.open(target)
            showSettings = false
            settingsSubpage = null
            showHome = false
        }
        val returnBackToRegent: () -> Unit = {
            returnToRegent = false
            model.chats.firstOrNull { it.isRegent }?.let { regent ->
                focus.clearFocus()
                model.open(regent)
            }
        }
        val sidebar: @Composable () -> Unit = {
            // On a phone the list is only visible after leaving the chat, so the last-opened row must not stay filled.
            Sidebar(model, showSettings || !wide, tabs = !wide, open = openChat,
                openSearch = if (wide) null else ({ focus.clearFocus(); searching = true }),
                create = { projectId -> focus.clearFocus(); model.create(projectId); showSettings = false; settingsSubpage = null; showHome = false },
                settings = { focus.clearFocus(); showSettings = true; showHome = false; settingsSubpage = null })
        }
        val home: @Composable () -> Unit = {
            pageState.SaveableStateProvider("home") {
                Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
                    if (wide) Column {
                        val inboxLabel = stringResource(R.string.mailbox_title)
                        SuzentSegmentedTabs(listOf(false, true), mailboxWide, { mailboxWide = it },
                            { if (!it) stringResource(R.string.tab_chats) else if (model.mailboxUnreadCount > 0) "$inboxLabel · ${model.mailboxUnreadCount}" else inboxLabel },
                            Modifier.statusBarsPadding().padding(horizontal = 16.dp, vertical = 8.dp))
                        Box(Modifier.weight(1f).consumeWindowInsets(WindowInsets.statusBars)) { if (mailboxWide) MailboxView(model, openChat) else sidebar() }
                    }
                    else if (searching) SearchPage(model, openChat, close = { focus.clearFocus(); searching = false })
                    else if (tab == HomeTab.SETTINGS && settingsSubpage != null) {
                        Box(Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
                            SettingsSubpageView(model, settingsSubpage!!, back = { settingsSubpage = null }, open = { settingsSubpage = it })
                        }
                    }
                    else TabHome(tab, { focus.clearFocus(); tab = it; settingsSubpage = null }, model.mailboxUnreadCount) {
                        when (it) {
                            HomeTab.CHATS -> sidebar()
                            HomeTab.INBOX -> MailboxView(model, openChat)
                            HomeTab.FILES -> FilesTabView(model, openChat)
                            HomeTab.SETTINGS -> Column(Modifier.fillMaxSize().statusBarsPadding()) {
                                TabTitle(stringResource(R.string.tab_me), subtleDivider = true)
                                SettingsView(model, open = { page -> settingsSubpage = page })
                            }
                        }
                    }
                }
            }
        }
        val detail: @Composable (Boolean) -> Unit = { compact ->
            DetailPane(model, dictation, showSettings, settingsSubpage, { settingsSubpage = it },
                back = if (compact) ({ focus.clearFocus(); returnToRegent = false; showHome = true }) else null,
                newChat = { focus.clearFocus(); returnToRegent = false; model.create(); showSettings = false; settingsSubpage = null },
                repair = { model.error = null; model.beginPairing(repairActive = true); repairScanner = true },
                returnToRegent = returnToRegent,
                onReturnToRegent = returnBackToRegent,
                onOpenFromRegent = openFromRegent)
        }
        // Back from the results closes search; back from a chat opened there returns to the results.
        androidx.activity.compose.BackHandler(enabled = !wide && searching && showHome) { focus.clearFocus(); searching = false }
        androidx.activity.compose.BackHandler(enabled = ((!wide && showHome && tab == HomeTab.SETTINGS) || (wide && showSettings)) && settingsSubpage != null) {
            settingsSubpage = null
        }
        when {
            !model.connected -> detail(false)
            wide -> Row(Modifier.fillMaxSize()) {
                Box(Modifier.width(PresentationTokens.sidebarWidth.dp).fillMaxHeight()) { home() }
                VerticalDivider(thickness = PresentationTokens.borderWidthHeavy.dp, color = MaterialTheme.colorScheme.outline)
                Box(Modifier.weight(1f).fillMaxHeight()) { detail(false) }
            }
            else -> CompactStack(showHome, back = { focus.clearFocus(); showHome = true }, home = home) { detail(true) }
        }
        // A visible conversation hosts the toast above its composer instead, matching iOS.
        val conversationVisible = model.connected && (wide || !showHome) && !showSettings && model.selected != null
        if (conversationVisible) DictationOverlay(dictation)
        if (!conversationVisible) SuzentErrorHost(model, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().imePadding())
    }
}

/**
 * List → detail for compact windows. Opening fades the chat in over the still list while it drifts a short way in from
 * the right. Closing fades through instead, so the two screens never show through each other: the chat drifts right and
 * dims into the background, then the list comes up out of it. Only opacity, position and a flat overlay change, so no
 * frame redraws the chat's text. The back gesture carries the chat right with the finger; releasing commits,
 * cancelling springs back.
 */
@Composable
private fun CompactStack(showHome: Boolean, back: () -> Unit, home: @Composable () -> Unit, detail: @Composable () -> Unit) {
    val motion = remember { ValueAnimator.areAnimatorsEnabled() }
    // 0: detail in front; 1: list in front.
    val reveal = remember { Animatable(if (showHome) 1f else 0f) }
    // How far the back gesture has carried the chat, as a fraction of the width.
    val drag = remember { Animatable(0f) }
    // Closing (by the back gesture or a tap) fades through; opening crossfades.
    var closing by remember { mutableStateOf(showHome) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(showHome) {
        val target = if (showHome) 1f else 0f
        closing = showHome
        if (!motion) { reveal.snapTo(target); drag.snapTo(0f); return@LaunchedEffect }
        if (!showHome) {
            drag.snapTo(0f)
            // Opening builds the chat over a slow frame or two; the fade waits for two steady frames (at most a third
            // of a second) so that stall does not swallow its start.
            var last = androidx.compose.runtime.withFrameNanos { it }
            val start = last
            var steady = 0
            while (steady < 2 && last - start < 330_000_000L) {
                val now = androidx.compose.runtime.withFrameNanos { it }
                steady = if (now - last < 24_000_000L) steady + 1 else 0
                last = now
            }
            reveal.animateTo(0f, tween(260, easing = androidx.compose.animation.core.CubicBezierEasing(.2f, 0f, 0f, 1f)))
        } else {
            reveal.animateTo(1f, tween(((1f - reveal.value) * 300).toInt().coerceAtLeast(120), easing = LinearEasing))
            drag.snapTo(0f)
        }
    }
    PredictiveBackHandler(enabled = !showHome) { progress ->
        try {
            progress.collect { event -> if (motion) drag.snapTo(event.progress * .18f) }
            back()
        } catch (cancelled: CancellationException) {
            scope.launch { drag.animateTo(0f, tween(180)) }
            throw cancelled
        }
    }
    BoxWithConstraints(Modifier.fillMaxSize().clipToBounds()) {
        val width = constraints.maxWidth.toFloat()
        val rise = with(LocalDensity.current) { 28.dp.toPx() }
        val background = MaterialTheme.colorScheme.background
        val homeVisible by remember(showHome) { derivedStateOf { showHome || reveal.value > 0f } }
        val detailVisible by remember(showHome) { derivedStateOf { !showHome || reveal.value < 1f } }
        // When closing, the chat owns the first half and the list the second, each eased within its half. The list
        // stays composed underneath the opaque chat so it is not built mid-animation.
        if (homeVisible) Box(Modifier.fillMaxSize().drawWithContent {
            drawContent()
            if (closing) drawRect(background.copy(alpha = 1f - LinearOutSlowInEasing.transform(((reveal.value - .5f) * 2f).coerceIn(0f, 1f))))
        }) { home() }
        if (detailVisible) Box(Modifier.fillMaxSize().graphicsLayer {
            val carried = drag.value * width
            if (closing) {
                translationX = carried + FastOutLinearInEasing.transform((reveal.value * 2f).coerceIn(0f, 1f)) * rise * 1.4f
                alpha = if (reveal.value < .5f) 1f else 0f
            } else {
                alpha = 1f - reveal.value
                translationX = reveal.value * rise
            }
            // Fading each draw instead of an offscreen copy of the whole chat keeps the fade nearly free.
            compositingStrategy = androidx.compose.ui.graphics.CompositingStrategy.ModulateAlpha
        }.background(background).drawWithContent {
            drawContent()
            if (closing) drawRect(background.copy(alpha = FastOutLinearInEasing.transform((reveal.value * 2f).coerceIn(0f, 1f))))
        }) { detail() }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DetailPane(model: MobileModel, dictation: HoldDictation, showSettings: Boolean, settingsSubpage: SettingsSubpage?, openSettingsSubpage: (SettingsSubpage?) -> Unit,
                       back: (() -> Unit)?, newChat: () -> Unit, repair: () -> Unit,
                       returnToRegent: Boolean = false,
                       onReturnToRegent: () -> Unit = {},
                       onOpenFromRegent: (String, String) -> Unit = { _, _ -> }) {
    val selected = model.selected
    val infoAvailable = model.connected && !showSettings && model.overviewSupported &&
        selected != null && selected.id.isNotEmpty()
    var infoOpen by rememberSaveable { mutableStateOf(false) }
    var tasksOpen by rememberSaveable { mutableStateOf(false) }
    val wide = back == null
    val backToRegent = returnToRegent && model.connected && !showSettings && model.selected?.let { !it.isRegent && it.id.isNotEmpty() } == true
    androidx.activity.compose.BackHandler(enabled = backToRegent) { onReturnToRegent() }
    // A row in Regent's work queue opens that chat in place of Regent's while preserving one-tap return.
    val openQueued: (String, String) -> Unit = { id, title ->
        infoOpen = false
        onOpenFromRegent(id, title)
    }
    if (infoOpen && infoAvailable && !wide && selected != null) ModalBottomSheet(onDismissRequest = { infoOpen = false },
        shape = suzentSheetShape(), dragHandle = { SuzentSheetHandle() }, containerColor = MaterialTheme.colorScheme.surface) {
        ChatInfoPanel(model, selected.id, Modifier.fillMaxWidth(), openQueued)
    }
    Box(Modifier.fillMaxSize()) {
    Scaffold(containerColor = MaterialTheme.colorScheme.background, topBar = {
        // Inside a chat the bar is chrome, not content: tight and ruled by a hairline so the messages get the room.
        val inChat = back != null && model.connected && !showSettings && model.selected?.id?.isNotEmpty() == true
        Column(Modifier.statusBarsPadding()) {
            Row(Modifier.fillMaxWidth().padding(horizontal = if (inChat) 4.dp else 12.dp, vertical = if (inChat) 0.dp else 6.dp),
                verticalAlignment = Alignment.CenterVertically) {
                // Opened from Regent: the one back button leads to Regent, and says so with its mark.
                if (backToRegent) {
                    SuzentIconButton(onClick = onReturnToRegent, label = stringResource(R.string.back_to_regent)) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                            Icon(painterResource(R.drawable.ic_chat_back), contentDescription = null, modifier = Modifier.size(22.dp))
                            RegentMark(size = 16.dp)
                        }
                    }
                } else if (model.connected && back != null) {
                    SuzentIconButton(onClick = back, label = stringResource(R.string.back_to_chats)) {
                        Icon(painterResource(R.drawable.ic_chat_back), contentDescription = null, modifier = Modifier.size(24.dp))
                    }
                }
                Box(Modifier.weight(1f), contentAlignment = Alignment.Center) {
                    val chat = model.selected
                    if (model.connected && showSettings) {
                        Text(stringResource(R.string.settings), style = MaterialTheme.typography.titleMedium, maxLines = 1)
                    } else if (model.connected && chat != null && chat.id.isNotEmpty()) {
                        if (chat.isRegent) RegentIdentity(
                            working = model.streaming || chat.running,
                            waiting = chat.regent?.waiting ?: 0,
                            running = chat.regent?.running ?: 0,
                            hasBlockingWait = chat.regent?.hasBlockingWait == true,
                        )
                        else Column(Modifier.padding(horizontal = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                            Text(chat.title, fontSize = 15.5.sp, lineHeight = 19.sp, fontWeight = FontWeight.SemiBold,
                                maxLines = 1, overflow = TextOverflow.Ellipsis, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
                            chat.projectName?.let { Text(it, fontSize = 11.5.sp, lineHeight = 14.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis) }
                        }
                    } else if (!model.connected && model.canReconnect) {
                        Text("SUZENT", modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp),
                            fontSize = 13.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 2.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    } else SuzentWordmark()
                }
                val regentChat = model.selected?.takeIf { it.isRegent && it.id.isNotEmpty() && !showSettings }
                if (infoAvailable) SuzentIconButton(onClick = { infoOpen = !infoOpen }, label = stringResource(R.string.chat_info),
                    modifier = Modifier.semantics { this.selected = infoOpen }) {
                    PanelToggleIcon(infoOpen, bottom = !wide, Modifier.size(26.dp))
                }
                // Regent is one standing conversation: its chat trades the new-chat button for its tasks.
                if (regentChat != null && model.supportsBoard) {
                    val waiting = regentChat.regent?.waiting ?: 0
                    SuzentIconButton(onClick = { infoOpen = false; tasksOpen = true },
                        label = if (waiting > 0) stringResource(R.string.regent_tasks_waiting, waiting) else stringResource(R.string.regent_tasks)) {
                        Box {
                            Icon(painterResource(R.drawable.ic_tool_clipboard_document_list), contentDescription = null, modifier = Modifier.size(25.dp))
                            if (waiting > 0) SuzentCountBadge(waiting, Modifier.align(Alignment.TopEnd).offset(x = 7.dp, y = (-5).dp),
                                minSize = 15.dp, ring = MaterialTheme.colorScheme.background)
                        }
                    }
                }
                if (model.connected && regentChat == null) SuzentIconButton(onClick = newChat, label = stringResource(R.string.new_chat),
                    enabled = !model.busy && model.device?.permissions?.createChats == true) {
                    Icon(painterResource(R.drawable.ic_new_chat), contentDescription = null, modifier = Modifier.size(24.dp))
                }
            }
            if (inChat) HorizontalDivider(thickness = 1.dp, color = suzentHairline)
            else if (model.connected) HorizontalDivider(thickness = PresentationTokens.borderWidth.dp, color = MaterialTheme.colorScheme.outline)
        }
    }) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).imePadding()) {
            when {
                !model.connected && model.canReconnect -> ReconnectView(model, repair)
                !model.connected -> Box(Modifier.padding(horizontal = 16.dp)) { PairingView(model) }
                showSettings && settingsSubpage != null -> SettingsSubpageView(model, settingsSubpage, back = { openSettingsSubpage(null) }, open = { openSettingsSubpage(it) })
                showSettings -> SettingsView(model, open = { openSettingsSubpage(it) })
                selected != null && wide && infoOpen && infoAvailable -> Row(Modifier.weight(1f)) {
                    Column(Modifier.weight(1f).fillMaxHeight()) {
                        ProvideSurfaceHandler(surfaceHandler(model, selected)) {
                            Conversation(model, dictation, tasksOpen = tasksOpen, returnToRegent = returnToRegent, onReturnToRegent = onReturnToRegent, onOpenFromRegent = onOpenFromRegent)
                        }
                    }
                    ChatInfoColumn(model, selected.id, openQueued)
                }
                selected != null -> ProvideSurfaceHandler(surfaceHandler(model, selected)) {
                    Conversation(model, dictation, tasksOpen = tasksOpen, returnToRegent = returnToRegent, onReturnToRegent = onReturnToRegent, onOpenFromRegent = onOpenFromRegent)
                }
                else -> Box(Modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.Center) {
                    if (model.busy) CircularProgressIndicator() else Text(stringResource(R.string.select_conversation), color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
    // Over the chat rather than in its place, so coming back finds the conversation where it was left.
    androidx.compose.animation.AnimatedVisibility(tasksOpen && model.selected?.isRegent == true,
        enter = androidx.compose.animation.fadeIn(tween(200)) + androidx.compose.animation.slideInHorizontally(tween(260)) { it / 8 },
        exit = androidx.compose.animation.fadeOut(tween(160)) + androidx.compose.animation.slideOutHorizontally(tween(200)) { it / 8 }) {
        RegentBoardPage(model, close = { tasksOpen = false }, open = { id, title -> tasksOpen = false; openQueued(id, title) })
    }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ReconnectView(model: MobileModel, repair: () -> Unit) {
    var helpOpen by remember { mutableStateOf(false) }
    var forgetting by remember { mutableStateOf(false) }
    var scanner by remember { mutableStateOf(false) }
    var picking by remember { mutableStateOf(false) }
    val startPairing = { model.cancelReconnect(); model.error = null; model.beginPairing(repairActive = false); scanner = true }
    if (scanner) PairingScanner(model) { scanner = false }
    Column(Modifier.fillMaxSize().padding(horizontal = 24.dp).padding(bottom = 20.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Spacer(Modifier.weight(1f))
        Column(verticalArrangement = Arrangement.spacedBy(21.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            ReconnectIndicator(active = model.busy, stage = model.reconnectStage)
            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(stringResource(if (model.busy) R.string.connecting_suzent else R.string.reconnect),
                    fontSize = 21.sp, fontWeight = FontWeight.Medium, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
                ActiveDesktopLabel(model)
                val status = model.reconnectStatus
                Box(Modifier.fillMaxWidth().heightIn(min = 16.dp), contentAlignment = Alignment.Center) {
                    Text(if (model.busy) status.orEmpty() else "", fontSize = PresentationTokens.typeCaption.sp, fontFamily = FontFamily.Monospace,
                        fontWeight = FontWeight.SemiBold, letterSpacing = 0.8.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
                }
            }
            Box(Modifier.heightIn(min = 44.dp)) {
                if (model.busy) {
                    if (model.reconnecting) SuzentTextButton(onClick = model::cancelReconnect) {
                        Text(stringResource(R.string.cancel_reconnect), fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                } else SuzentTextButton(onClick = model::connect) {
                    Text(stringResource(R.string.reconnect), fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        Spacer(Modifier.weight(1f))
        val canSwitch = model.desktops.desktops.size > 1
        Row(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically) {
            // Switching and pairing share one picker, so the connecting screen keeps to the one desktop it is trying.
            SuzentTextButton(onClick = { if (canSwitch) picking = true else startPairing() },
                enabled = model.reconnecting || !model.busy) {
                Text(stringResource(if (canSwitch) R.string.switch_desktop else R.string.pair_another_desktop),
                    fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            SuzentTextButton(onClick = { helpOpen = true }) {
                Text(stringResource(R.string.connection_help), fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
    if (picking) DesktopPickerSheet(model, dismiss = { picking = false },
        pair = { picking = false; startPairing() })
    if (helpOpen) ModalBottomSheet(onDismissRequest = { helpOpen = false }, shape = suzentSheetShape(), dragHandle = { SuzentSheetHandle() },
        containerColor = MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().padding(bottom = PresentationTokens.spacePage.dp)) {
            Text(stringResource(R.string.connection_help), Modifier.padding(horizontal = 16.dp),
                style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text(stringResource(R.string.connection_help_detail), Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            SettingsRow(stringResource(R.string.pair_again), { helpOpen = false; repair() }, enabled = !model.busy && !model.streaming)
            SettingsRow(stringResource(R.string.forget), { helpOpen = false; forgetting = true }, enabled = !model.busy, danger = true)
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            SettingsRow(stringResource(R.string.cancel_reconnect), { helpOpen = false })
        }
    }
    if (forgetting) ForgetConnectionDialog(model) { forgetting = false }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DesktopPickerSheet(model: MobileModel, dismiss: () -> Unit, pair: () -> Unit) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val hairline = suzentHairline
    ModalBottomSheet(onDismissRequest = dismiss, shape = suzentSheetShape(), dragHandle = { SuzentSheetHandle() }, containerColor = MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp).padding(bottom = 16.dp)) {
            Text(stringResource(R.string.switch_desktop), Modifier.padding(bottom = 8.dp).semantics { heading() },
                fontSize = 20.sp, fontWeight = FontWeight.Bold)
            Column(Modifier.fillMaxWidth().heightIn(max = 420.dp).verticalScroll(rememberScrollState())) {
                model.desktops.desktops.forEachIndexed { index, desktop ->
                    key(desktop.id) {
                        val active = desktop.id == model.desktops.activeId
                        val checking = model.checkingDesktop == desktop.id
                        // Picking one abandons the attempt in progress, so rows stay tappable while it runs.
                        DesktopCard(desktop, active = active, checking = checking,
                            enabled = !active && !model.streaming && (model.reconnecting || !model.busy),
                            onClick = { dismiss(); model.switchDesktop(desktop.id) },
                            onClickLabel = if (active) null else stringResource(R.string.switch_to_desktop, desktop.name),
                            framed = false,
                            modifier = Modifier.drawBehind {
                                if (index > 0) drawLine(hairline, Offset(0f, 0f), Offset(size.width, 0f), strokeWidth = 1f)
                            },
                            trailing = if (active && !checking) {
                                { Text(stringResource(R.string.desktop_current_tag), fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = muted) }
                            } else null)
                    }
                }
            }
            Row(Modifier.fillMaxWidth().heightIn(min = 56.dp)
                .drawBehind { drawLine(hairline, Offset(0f, 0f), Offset(size.width, 0f), strokeWidth = 1f) }
                .clickable(enabled = !model.streaming && (model.reconnecting || !model.busy), role = Role.Button, onClick = pair), verticalAlignment = Alignment.CenterVertically) {
                Icon(painterResource(R.drawable.ic_attach), contentDescription = null, tint = MaterialTheme.colorScheme.onSurface,
                    modifier = Modifier.padding(end = 12.dp).size(18.dp))
                Text(stringResource(R.string.pair_another_desktop), fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}

@Composable
private fun ForgetConnectionDialog(model: MobileModel, dismiss: () -> Unit) {
    SuzentConfirmDialog(stringResource(R.string.forget), stringResource(R.string.forget_warning), stringResource(R.string.forget),
        onConfirm = { model.forget() }, dismiss = dismiss, destructive = true, enabled = !model.busy)
}

@Composable
private fun SearchPage(model: MobileModel, open: (Chat) -> Unit, close: () -> Unit) {
    var search by rememberSaveable { mutableStateOf("") }
    val term = search.trim()
    val query = ChatPageQuery("search", term)
    var expandedAgents by remember { mutableStateOf(setOf<String>()) }
    var collapsedAgents by remember { mutableStateOf(setOf<String>()) }
    fun toggleSearchAgents(id: String, currentlyExpanded: Boolean) {
        if (currentlyExpanded) {
            expandedAgents = expandedAgents - id
            collapsedAgents = collapsedAgents + id
        } else {
            collapsedAgents = collapsedAgents - id
            expandedAgents = expandedAgents + id
        }
    }
    val listState = rememberLazyListState()
    val loaded = query in model.chatPages
    var shownTop by rememberSaveable(term) { mutableStateOf(false) }
    val focusRequester = remember { androidx.compose.ui.focus.FocusRequester() }
    // Only on the way in: coming back from a result should not raise the keyboard again.
    LaunchedEffect(Unit) { if (search.isEmpty()) focusRequester.requestFocus() }
    // Results arrive above the footer, and the list would otherwise stay anchored on it at the bottom.
    // Once per term, so coming back from a result keeps its scroll position.
    LaunchedEffect(term, loaded) {
        if (loaded && !shownTop) { listState.scrollToItem(0); shownTop = true }
    }
    LaunchedEffect(term, model.navigationVersion) {
        if (term.isNotEmpty()) { kotlinx.coroutines.delay(300); model.loadPage(query) }
    }
    val focus = LocalFocusManager.current
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).statusBarsPadding().navigationBarsPadding().imePadding()) {
        Row(Modifier.padding(start = 16.dp, end = 8.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(value = search, onValueChange = { search = it },
                placeholder = { Text(stringResource(R.string.search_chats)) },
                leadingIcon = { Icon(painterResource(R.drawable.ic_search), contentDescription = null, modifier = Modifier.size(20.dp)) },
                trailingIcon = if (search.isEmpty()) null else ({
                    IconButton(onClick = { search = ""; focusRequester.requestFocus() }) {
                        Icon(painterResource(R.drawable.ic_close), contentDescription = stringResource(R.string.clear_search), modifier = Modifier.size(18.dp))
                    }
                }),
                singleLine = true, shape = androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                keyboardActions = androidx.compose.foundation.text.KeyboardActions(onSearch = { focus.clearFocus() }),
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = Color.Transparent, unfocusedBorderColor = Color.Transparent,
                    focusedContainerColor = MaterialTheme.colorScheme.onSurface.copy(alpha = .04f),
                    unfocusedContainerColor = MaterialTheme.colorScheme.onSurface.copy(alpha = .04f)),
                modifier = Modifier.weight(1f).focusRequester(focusRequester))
            TextButton(onClick = close) { Text(stringResource(android.R.string.cancel), color = MaterialTheme.colorScheme.onSurface) }
        }
        LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), state = listState, contentPadding = PaddingValues(vertical = 12.dp)) {
            if (term.isEmpty()) item(key = "search-hint") {
                Text(stringResource(R.string.search_hint), Modifier.padding(vertical = 24.dp),
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            } else {
                val boardStatuses = sidebarBoardStatuses(model.board)
                val results = sidebarChats(model.pageChats(query), term, expandedAgents, collapsedAgents, boardStatuses)
                items(results, key = { "search:${it.chat.id}" }) {
                    SidebarEntry(it, false, model, { chat -> focus.clearFocus(); open(chat) }, it.isExpanded, isSearching = true) {
                        toggleSearchAgents(it.chat.id, it.isExpanded)
                    }
                }
                item(key = "search-more") { ChatPageFooter(model, query) }
                if (results.isEmpty() && query in model.chatPages) item(key = "search-empty") {
                    SuzentEmptyState(stringResource(R.string.sidebar_no_results), R.drawable.ic_tool_magnifying_glass)
                }
            }
        }
    }
}

@Composable
private fun Sidebar(model: MobileModel, hideSelection: Boolean, tabs: Boolean, open: (Chat) -> Unit, create: (String?) -> Unit, settings: () -> Unit,
                    openSearch: (() -> Unit)? = null) {
    var search by rememberSaveable { mutableStateOf("") }
    val listState = rememberLazyListState()
    var observedPinVersion by remember { mutableIntStateOf(model.pinnedVersion) }
    LaunchedEffect(model.pinnedVersion) {
        if (observedPinVersion != model.pinnedVersion) {
            observedPinVersion = model.pinnedVersion
            listState.animateScrollToItem(0)
        }
    }
    var expandedProject by rememberSaveable { mutableStateOf<String?>(null) }
    var showAllScheduled by rememberSaveable { mutableStateOf(false) }
    var scheduledExpanded by rememberSaveable { mutableStateOf(false) }
    var listMode by rememberSaveable { mutableStateOf(HomeListMode.RECENT) }
    var boardWaitingExpanded by rememberSaveable { mutableStateOf(false) }
    var boardResolvedOpen by rememberSaveable { mutableStateOf(false) }
    var expandedAgents by remember { mutableStateOf(setOf<String>()) }
    var collapsedAgents by remember { mutableStateOf(setOf<String>()) }
    LaunchedEffect(model.selected?.id, model.chats.map { it.id }) {
        val selectedId = model.selected?.id ?: return@LaunchedEffect
        val parents = sidebarAncestorIds(selectedId, model.chats)
        if (parents.isNotEmpty()) {
            expandedAgents = expandedAgents + parents
            collapsedAgents = collapsedAgents - parents
        }
    }
    fun toggleAgents(id: String, currentlyExpanded: Boolean) {
        if (currentlyExpanded) {
            expandedAgents = expandedAgents - id
            collapsedAgents = collapsedAgents + id
        } else {
            collapsedAgents = collapsedAgents - id
            expandedAgents = expandedAgents + id
        }
    }
    val searchQuery = ChatPageQuery("search", search.trim())
    val boardStatuses = sidebarBoardStatuses(model.board)
    // The board lifts waiting, running and resolved chats out of Recent, like the desktop's left board.
    val boardIds = model.board.filter { it.state != ChatBoardRow.State.IDLE }.map { it.chatId }.toSet()
    val boardWaiting = model.board.withIndex().filter { it.value.state == ChatBoardRow.State.WAITING }
        .sortedWith(compareBy({ if (it.value.blocksChat) 0 else 1 }, { it.index })).map { it.value }
    val waitingIds = boardWaiting.map { it.chatId }.toSet()
    // A pinned chat shows once: under Waiting while it needs you, otherwise in its pinned place.
    val pinnedPage = model.pageChats(ChatPageQuery("pinned"))
    val pinnedRows = sidebarChats(pinnedPage, "", expandedAgents, collapsedAgents, boardStatuses, hidden = waitingIds)
    val pinnedOwnedIds = pinnedPage.map { it.id }.toSet() - waitingIds
    val recentRows = sidebarChats(model.pageChats(ChatPageQuery()), "", expandedAgents, collapsedAgents, boardStatuses, hidden = boardIds + pinnedOwnedIds)
    val pinnedIds = pinnedRows.map { it.chat.id }.toSet()
    val boardRunning = model.board.filter { it.state == ChatBoardRow.State.RUNNING && it.chatId !in pinnedIds }
    val boardResolved = model.board.filter { it.state == ChatBoardRow.State.RESOLVED && it.chatId !in pinnedIds }
    val boardPreview = 4
    val canManage = model.device?.permissions?.manageChats == true
    LaunchedEffect(search, model.navigationVersion) {
        if (search.isNotEmpty()) { kotlinx.coroutines.delay(300); model.loadPage(searchQuery) }
    }
    LaunchedEffect(expandedProject, model.navigationVersion) { expandedProject?.let { model.loadPage(ChatPageQuery("project", it)) } }
    // The recent page is newest-first (updated_at desc), so a project's earliest chat index there
    // is its latest activity. Mirrors the desktop sidebar's sortedProjects ordering without adding
    // a timestamp to the mobile payload. model.chats is not ranked: opening a project appends its
    // page there, which would reorder the projects on every expand.
    val recentChats = model.pageChats(ChatPageQuery())
    val projects = remember(model.projects, model.chats, recentChats) {
        val merged = (model.projects + model.chats.filterNot { it.isRegent }.mapNotNull { chat -> chat.projectId?.let { Project(it, chat.projectName ?: it) } }).distinctBy { it.id }
        val serverOrder = merged.withIndex().associate { (index, project) -> project.id to index }
        val activity = mutableMapOf<String, Int>()
        recentChats.forEachIndexed { index, chat ->
            val id = chat.projectId ?: return@forEachIndexed
            if (id in serverOrder && id !in activity) activity[id] = index
        }
        merged.sortedWith(compareBy({ activity[it.id] ?: Int.MAX_VALUE }, { serverOrder.getValue(it.id) }))
    }
    val visibleProjects = if (search.isEmpty() && listMode == HomeListMode.PROJECTS) projects else emptyList()
    val scheduledGroups = scheduledSidebarGroups(model.chats, model.scheduledTasks, search, expandedAgents, collapsedAgents, boardStatuses)
    // Matches the desktop automation preview: five rows, then View all.
    val scheduledPreview = 5
    val visibleScheduledGroups = if (showAllScheduled || search.isNotEmpty()) scheduledGroups else scheduledGroups.take(scheduledPreview)
    val scope = rememberCoroutineScope()
    var refreshing by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxHeight().statusBarsPadding().imePadding()) {
        // The wordmark fills the row to stay centred, so the settings button is layered over its end.
        Box(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp), contentAlignment = Alignment.CenterEnd) {
            // Left-aligned beside the phone's search icon so it never crowds it.
            SuzentWordmark(leading = openSearch != null)
            if (!tabs) IconButton(onClick = settings) { Icon(painterResource(R.drawable.ic_settings), contentDescription = stringResource(R.string.settings), modifier = Modifier.size(24.dp)) }
            // Phones search on their own page, so results never share the screen with the home list.
            if (openSearch != null) Row(verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = openSearch) {
                    Icon(painterResource(R.drawable.ic_search), contentDescription = stringResource(R.string.search_chats), modifier = Modifier.size(24.dp))
                }
            }
        }
        // Under the phone's left-aligned wordmark; centred under the tablet's centred one.
        DesktopSwitcher(model, if (openSearch != null) Modifier.padding(horizontal = 16.dp) else Modifier.align(Alignment.CenterHorizontally))
        // The phone scrolls Regent and the list picker away with the chats, so the rows get the screen.
        val phone = openSearch != null
        if (!phone) {
            RegentEntry(model, hideSelection, open, Modifier.padding(horizontal = 16.dp))
            HorizontalDivider(Modifier.padding(horizontal = 16.dp), color = MaterialTheme.colorScheme.onSurface.copy(alpha = .08f))
        }
        if (openSearch == null) Button(onClick = { create(null) },
            enabled = !model.busy && model.device?.permissions?.createChats == true,
            shape = androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control),
            colors = ButtonDefaults.buttonColors(containerColor = suzentYellow(), contentColor = Color.Black),
            modifier = Modifier.padding(horizontal = 16.dp).padding(top = 12.dp).fillMaxWidth().heightIn(min = 48.dp)) {
            Icon(painterResource(R.drawable.ic_new_chat), contentDescription = null, modifier = Modifier.size(20.dp))
            Spacer(Modifier.width(10.dp))
            Text(stringResource(R.string.new_chat), fontSize = 16.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
        }
        if (openSearch == null) OutlinedTextField(value = search, onValueChange = { search = it },
            placeholder = { Text(stringResource(R.string.search_chats)) },
            singleLine = true, shape = androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control),
            colors = OutlinedTextFieldDefaults.colors(
                focusedBorderColor = Color.Transparent, unfocusedBorderColor = Color.Transparent,
                focusedContainerColor = MaterialTheme.colorScheme.onSurface.copy(alpha = .04f),
                unfocusedContainerColor = MaterialTheme.colorScheme.onSurface.copy(alpha = .04f)),
            modifier = Modifier.padding(horizontal = 16.dp).padding(top = 12.dp).fillMaxWidth())
        if (search.isEmpty() && !phone) HomeListPicker(listMode, { listMode = it }, Modifier.padding(horizontal = 16.dp).padding(top = 4.dp))
        PullToRefreshBox(isRefreshing = refreshing, modifier = Modifier.weight(1f).fillMaxWidth(), onRefresh = {
            refreshing = true
            scope.launch { try { model.refresh().join() } finally { refreshing = false } }
        }) {
        LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), state = listState, contentPadding = PaddingValues(top = 4.dp, bottom = if (phone) 88.dp else 12.dp)) {
            if (phone) {
                item(key = "regent") {
                    Column {
                        RegentEntry(model, hideSelection, open)
                        HorizontalDivider(color = MaterialTheme.colorScheme.onSurface.copy(alpha = .08f))
                    }
                }
                if (search.isEmpty()) item(key = "list-picker") { HomeListPicker(listMode, { listMode = it }, Modifier.padding(top = 4.dp)) }
            }
            if (search.isNotEmpty()) {
                item(key = "search-heading") { ChatListHeading(stringResource(R.string.search_results)) }
                val results = sidebarChats(model.pageChats(searchQuery), search, expandedAgents, collapsedAgents, boardStatuses)
                items(results, key = { "search:${it.chat.id}" }) {
                    SidebarEntry(it, model.selected?.id == it.chat.id && !hideSelection, model, open, it.isExpanded, isSearching = true) { toggleAgents(it.chat.id, it.isExpanded) }
                }
                item(key = "search-more") { ChatPageFooter(model, searchQuery) }
                if (results.isEmpty() && searchQuery in model.chatPages) item(key = "search-empty") {
                    SuzentEmptyState(stringResource(R.string.sidebar_no_results), R.drawable.ic_tool_magnifying_glass)
                }
            } else if (listMode == HomeListMode.RECENT) {
                // Pinned chats are the user's own picks, so they stay on top, marked by their pin. Then what waits
                // on you and what is running, in the desktop Regent board's order. Resolved chats fold away at the end.
                if (pinnedRows.isNotEmpty()) {
                    itemsIndexed(pinnedRows, key = { _, it -> "pinned:${it.chat.id}" }) { index, it ->
                        SidebarEntry(it, model.selected?.id == it.chat.id && !hideSelection, model, open, it.isExpanded,
                            ) { toggleAgents(it.chat.id, it.isExpanded) }
                    }
                    item(key = "pinned-more") { ChatPageFooter(model, ChatPageQuery("pinned")) }
                }
                if (boardWaiting.isNotEmpty()) {
                    item(key = "board-waiting-heading") { ChatListHeading(stringResource(R.string.board_waiting), boardWaiting.size) }
                    items(if (boardWaitingExpanded) boardWaiting else boardWaiting.take(boardPreview), key = { "board-waiting:${it.chatId}" }) { row ->
                        BoardEntry(row, model, open, hideSelection, canManage)
                    }
                    if (boardWaiting.size > boardPreview) item(key = "board-waiting-more") {
                        SuzentTextButton(onClick = { boardWaitingExpanded = !boardWaitingExpanded }, modifier = Modifier.fillMaxWidth().padding(start = ChatRowEdge - 12.dp)) {
                            Text(if (boardWaitingExpanded) stringResource(R.string.board_show_less)
                                else stringResource(R.string.board_more, boardWaiting.size - boardPreview),
                                fontSize = PresentationTokens.typeSidebarSection.sp, fontWeight = FontWeight.Bold,
                                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
                            SuzentChevron(boardWaitingExpanded, size = 12.dp, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
                if (boardRunning.isNotEmpty()) {
                    item(key = "board-running-heading") { ChatListHeading(stringResource(R.string.board_running), boardRunning.size) }
                    items(boardRunning, key = { "board-running:${it.chatId}" }) { row -> BoardEntry(row, model, open, hideSelection, canManage) }
                }
                // One unbroken run, as in a messaging app; a hairline only parts it from the board above.
                if (recentRows.isNotEmpty() && (boardWaiting.isNotEmpty() || boardRunning.isNotEmpty())) {
                    item(key = "recent-divider") {
                        HorizontalDivider(Modifier.padding(vertical = 10.dp), color = MaterialTheme.colorScheme.onSurface.copy(alpha = .08f))
                    }
                }
                items(recentRows, key = { "recent:${it.chat.id}" }) {
                    SidebarEntry(it, model.selected?.id == it.chat.id && !hideSelection, model, open, it.isExpanded) {
                        toggleAgents(it.chat.id, it.isExpanded)
                    }
                }
                item(key = "recent-more") { ChatPageFooter(model, ChatPageQuery()) }
                if (boardResolved.isNotEmpty()) {
                    item(key = "board-resolved-heading") {
                        Row(Modifier.fillMaxWidth().heightIn(min = 44.dp).clickable(role = Role.Button) { boardResolvedOpen = !boardResolvedOpen }
                            .padding(start = ChatRowEdge), verticalAlignment = Alignment.CenterVertically) {
                            Text("${stringResource(R.string.board_resolved)} · ${boardResolved.size}", fontWeight = FontWeight.SemiBold,
                                fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            SuzentChevron(boardResolvedOpen, Modifier.padding(start = 6.dp), size = 12.dp,
                                tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                    if (boardResolvedOpen) items(boardResolved, key = { "board-resolved:${it.chatId}" }) { row ->
                        BoardEntry(row, model, open, hideSelection, canManage)
                    }
                }
            } else if (projects.isEmpty()) item(key = "projects-empty") {
                SuzentEmptyState(stringResource(R.string.sidebar_no_projects), R.drawable.ic_tool_folder)
            }
            visibleProjects.forEach { project ->
                val projectRows = sidebarChats(model.pageChats(ChatPageQuery("project", project.id)), "", expandedAgents, collapsedAgents, boardStatuses)
                val projectStatus = sidebarProjectStatus(project.id, project.name, project.running, projectRows, model.board)
                val projectOpen = expandedProject == project.id
                val isOpen = projectOpen || search.isNotEmpty()
                item(key = "project:${project.id}") {
                    val projectInteraction = remember { MutableInteractionSource() }
                    val projectPressed by projectInteraction.collectIsPressedAsState()
                    val hairline = suzentHairline
                    val first = project.id == visibleProjects.firstOrNull()?.id
                    Row(Modifier.fillMaxWidth()
                        .drawBehind { if (!first) drawLine(hairline, Offset(20.dp.toPx(), 0f), Offset(size.width - 20.dp.toPx(), 0f), strokeWidth = 1f) }
                        .clickable(interactionSource = projectInteraction, indication = LocalIndication.current,
                            role = Role.Button) { expandedProject = if (projectOpen) null else project.id }
                        .heightIn(min = 48.dp)
                        // ChatRowEdge: the project's name and count line up with its chats' titles and times.
                        .padding(horizontal = ChatRowEdge),
                        verticalAlignment = Alignment.CenterVertically) {
                        Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically) {
                            // A group label like the day headings, so a project never reads as one more chat; unread lifts it to ink.
                            val labelColor = if (!isOpen && project.unread) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant
                            Text(project.name, fontWeight = FontWeight.SemiBold,
                                fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.weight(1f, fill = false), color = labelColor)
                            SuzentChevron(isOpen, Modifier.padding(start = 4.dp), size = 12.dp, tint = labelColor)
                        }
                        if (projectStatus != null) Box(Modifier.padding(end = 8.dp)) { ChatStatusMark(projectStatus.kind) }
                        Text("${project.chatCount ?: projectRows.size}", fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                if (isOpen) itemsIndexed(projectRows, key = { _, it -> "project:${project.id}:${it.chat.id}" }) { index, it ->
                    SidebarEntry(it, model.selected?.id == it.chat.id && !hideSelection, model, open, it.isExpanded,
                        showProject = false) { toggleAgents(it.chat.id, it.isExpanded) }
                }
                if (isOpen) item(key = "project-more:${project.id}") { ChatPageFooter(model, ChatPageQuery("project", project.id)) }
            }
            if (search.isEmpty() && listMode == HomeListMode.RECENT && recentRows.isEmpty() && pinnedRows.isEmpty()) item(key = "empty") {
                SuzentEmptyState(stringResource(R.string.sidebar_empty), R.drawable.ic_tool_chat_bubble_left_right)
            }
            if (scheduledGroups.isNotEmpty() && !tabs && search.isNotEmpty()) {
                item(key = "scheduled-heading") {
                    SuzentTextButton(onClick = { scheduledExpanded = !scheduledExpanded }, modifier = Modifier.fillMaxWidth()) {
                        Icon(painterResource(R.drawable.ic_clock), contentDescription = null, modifier = Modifier.padding(end = 10.dp).size(18.dp))
                        Text(stringResource(R.string.scheduled_tasks), modifier = Modifier.weight(1f), fontWeight = FontWeight.Medium)
                        Text("${scheduledGroups.size}", color = MaterialTheme.colorScheme.onSurfaceVariant)
                        SuzentChevron(scheduledExpanded || search.isNotEmpty(), Modifier.padding(start = 12.dp))
                    }
                }
                items(if (scheduledExpanded || search.isNotEmpty()) visibleScheduledGroups else emptyList(), key = { it.id }) { group ->
                    Column {
                        val task = group.task
                        val root = group.root
                        val rootExpanded = root?.isExpanded ?: (task?.chatId in expandedAgents)
                        if (task != null) ScheduledTaskRow(task, model, !hideSelection && model.selected?.id == task.chatId,
                            root?.childCount ?: 0, root?.hasForkDescendant ?: false, rootExpanded, { task.chatId?.let { toggleAgents(it, rootExpanded) } }) {
                            task.chatId?.let { id -> open(model.chats.firstOrNull { it.id == id } ?: Chat(id, task.name, task.running, emptyList())) }
                        }
                        else if (root != null) SidebarEntry(root, model.selected?.id == root.chat.id && !hideSelection,
                            model, open, root.isExpanded) { toggleAgents(root.chat.id, root.isExpanded) }
                        group.children.forEach { entry ->
                            SidebarEntry(entry, model.selected?.id == entry.chat.id && !hideSelection, model, open, entry.isExpanded) {
                                toggleAgents(entry.chat.id, entry.isExpanded)
                            }
                        }
                    }
                }
                if (scheduledExpanded && search.isEmpty() && scheduledGroups.size > scheduledPreview) {
                    item(key = "scheduled-view-all") {
                        SuzentTextButton(onClick = { showAllScheduled = !showAllScheduled }, modifier = Modifier.fillMaxWidth()) {
                            Text(stringResource(if (showAllScheduled) R.string.task_show_fewer else R.string.task_view_all, scheduledGroups.size),
                                fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.Bold)
                        }
                    }
                }
            }
        }
        // New chat sits where the thumb rests on a phone; the tablet keeps its full-width button above the list.
        if (phone && model.device?.permissions?.createChats == true) FloatingActionButton(
            onClick = { if (!model.busy) create(null) },
            shape = androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.card),
            containerColor = suzentYellow(), contentColor = Color.Black,
            modifier = Modifier.align(Alignment.BottomEnd).padding(end = 16.dp, bottom = 16.dp)) {
            Icon(painterResource(R.drawable.ic_new_chat), contentDescription = stringResource(R.string.new_chat), modifier = Modifier.size(24.dp))
        }
        }
        if (!tabs) Spacer(Modifier.navigationBarsPadding())
    }
}

/** Only a chat stopped on a question or an approval gets a card; the rest stay plain rows, resolved by swipe. */
@Composable
private fun BoardEntry(row: ChatBoardRow, model: MobileModel, open: (Chat) -> Unit, hideSelection: Boolean, canManage: Boolean) {
    val selected = model.selected?.id == row.chatId && !hideSelection
    val openRow = {
        open(model.chats.firstOrNull { it.id == row.chatId } ?: Chat(row.chatId, row.title, row.state == ChatBoardRow.State.RUNNING, emptyList()))
    }
    if (row.state == ChatBoardRow.State.WAITING && row.blocksChat) ChatBoardWaitingCard(row, selected, enabled = !model.busy, open = openRow)
    else ChatBoardRowView(row, selected, enabled = !model.busy, canManage = canManage,
        resolve = { model.resolveBoardChat(row.chatId, it) }, open = openRow)
}

@Composable
private fun ChatPageFooter(model: MobileModel, query: ChatPageQuery) {
    val scope = rememberCoroutineScope()
    if (query in model.loadingPages) {
        Box(Modifier.fillMaxWidth().height(44.dp), contentAlignment = Alignment.Center) {
            CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
        }
    } else if (model.chatPages[query]?.nextOffset != null || query !in model.chatPages) {
        SuzentTextButton(onClick = { scope.launch { model.loadPage(query, more = query in model.chatPages) } }, modifier = Modifier.fillMaxWidth()) {
            Text(stringResource(R.string.load_more_chats), fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun RegentEntry(model: MobileModel, hideSelection: Boolean, open: (Chat) -> Unit, modifier: Modifier = Modifier) {
    val regent = model.chats.firstOrNull { it.isRegent } ?: return
    val selected = model.selected?.isRegent == true && !hideSelection
    val regentInteraction = remember { MutableInteractionSource() }
    val regentPressed by regentInteraction.collectIsPressedAsState()
    RegentHero(
        working = regent.running || (model.selected?.isRegent == true && model.streaming),
        waiting = regent.regent?.waiting ?: 0,
        unread = if (selected) 0 else regent.regent?.unread ?: 0,
        lastMessageAt = regent.regent?.lastMessageAt,
        coronation = regentPressed,
        modifier = modifier.fillMaxWidth()
            .clickable(interactionSource = regentInteraction, indication = null,
                enabled = !model.busy, role = Role.Button) { open(regent) }.padding(vertical = 18.dp),
        running = regent.regent?.running ?: 0,
        hasBlockingWait = regent.regent?.hasBlockingWait == true,
        lastMessage = regent.regent?.lastMessage,
    )
}

@Composable
private fun SidebarEntry(
    entry: SidebarChatEntry,
    selected: Boolean,
    model: MobileModel,
    open: (Chat) -> Unit,
    expanded: Boolean,
    isSearching: Boolean = false,
    divider: Boolean = false,
    showProject: Boolean = true,
    toggle: () -> Unit,
) {
    SidebarChat(entry, selected, model, open, expanded, isSearching, divider, showProject, toggle)
}

@Composable
private fun SidebarFoldControl(
    childCount: Int,
    hasForkDescendant: Boolean = false,
    expanded: Boolean,
    toggle: () -> Unit,
    color: Color = MaterialTheme.colorScheme.onSurfaceVariant,
    expandedColor: Color = MaterialTheme.colorScheme.onSurface,
    compact: Boolean = false,
) {
    val label = stringResource(
        if (hasForkDescendant) {
            if (expanded) R.string.collapse_nested else R.string.expand_nested
        } else {
            if (expanded) R.string.collapse_subagents else R.string.expand_subagents
        },
        childCount,
    )
    // Beside a title only the number fits; the full wording stays in the accessibility label.
    val countText = if (compact) childCount.toString()
        else stringResource(if (hasForkDescendant) R.string.nested_count else R.string.subagent_count, childCount)
    val tint = if (expanded) expandedColor else color
    // Turn-arrow, tabular count and chevron; the press area reaches past the glyphs so a thumb finds it.
    Row(Modifier.heightIn(min = 20.dp)
        .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null,
            role = Role.Button, onClick = toggle)
        .padding(horizontal = if (compact) 6.dp else 0.dp, vertical = 2.dp)
        .semantics(mergeDescendants = true) { contentDescription = label },
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
        Icon(painterResource(R.drawable.ic_arrow_turn), contentDescription = null,
            modifier = Modifier.size(10.dp), tint = tint.copy(alpha = 0.8f))
        Text(countText, fontSize = PresentationTokens.typeSidebarSection.sp,
            lineHeight = 14.sp, fontWeight = FontWeight.Medium,
            style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"),
            color = tint, maxLines = 1)
        SuzentChevron(expanded, size = 12.dp, tint = tint)
    }
}

@Composable
private fun ScheduledTaskRow(task: ScheduledTask, model: MobileModel, selected: Boolean,
                             childCount: Int, hasForkDescendant: Boolean, expanded: Boolean, toggle: () -> Unit, open: () -> Unit) {
    val selection = suzentSelection
    Row(Modifier.fillMaxWidth().background(if (selected) selection else Color.Transparent,
        androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control))
        .padding(horizontal = 8.dp)
        .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null,
            enabled = !model.busy && task.chatId != null, onClick = open)
        .heightIn(min = 44.dp).padding(horizontal = 12.dp, vertical = PresentationTokens.spaceRow.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(task.name, fontSize = PresentationTokens.typeCaption.sp, fontWeight = FontWeight.Medium,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
            val status = when {
                !task.active -> if (task.unresolvedError) stringResource(R.string.task_paused_failed) else stringResource(R.string.task_paused)
                task.unresolvedError -> stringResource(R.string.task_failed)
                task.nextRunAt != null -> stringResource(R.string.task_next_run, formattedTimestamp(task.nextRunAt))
                else -> stringResource(R.string.task_active)
            }
            Row(verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (task.running) Box(Modifier.size(8.dp).background(suzentLink, androidx.compose.foundation.shape.CircleShape))
                Text(status, fontSize = PresentationTokens.typeSidebarSection.sp, fontWeight = FontWeight.Medium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1,
                    overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
                if (childCount > 0) {
                    Text("·", fontSize = PresentationTokens.typeSidebarSection.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    SidebarFoldControl(childCount, hasForkDescendant, expanded, toggle)
                }
            }
            if (task.chatId == null) Text(stringResource(R.string.task_no_conversation), fontSize = PresentationTokens.typeCaption.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        val activity = (if (task.failureHandled()) task.chatUpdatedAt else task.lastRunAt)?.let { formattedTimestamp(it) }
            ?: stringResource(R.string.task_not_yet)
        Text(activity,
            fontSize = PresentationTokens.typeSidebarSection.sp, fontWeight = FontWeight.Medium,
            style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"),
            color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, modifier = Modifier.padding(start = 8.dp))
    }
}

@Composable
private fun SidebarChat(
    entry: SidebarChatEntry,
    selected: Boolean,
    model: MobileModel,
    open: (Chat) -> Unit,
    expanded: Boolean,
    isSearching: Boolean = false,
    divider: Boolean = false,
    showProject: Boolean = true,
    toggle: () -> Unit,
) {
    val chat = entry.chat
    val visualDepth = entry.visualDepth
    val logicalDepth = entry.depth
    val childCount = entry.childCount
    val nested = visualDepth > 0
    val clamped = entry.clamped
    val isSubagentChild = nested && entry.relation == SidebarTreeRelation.SUBAGENT
    val showFoldControl = childCount > 0 && !isSearching
    val effectiveStatus = entry.status
    var menu by remember { mutableStateOf(false) }
    var menuAnchor by remember { mutableStateOf<Offset?>(null) }
    var pressAt by remember { mutableLongStateOf(0L) }
    var moving by remember { mutableStateOf(false) }
    var renaming by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    var title by remember { mutableStateOf("") }
    val interaction = remember(chat.id) { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val foreground = MaterialTheme.colorScheme.onSurface
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val connectorColor = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.38f)
    val hairline = suzentHairline
    val selection = suzentSelection
    val view = LocalView.current
    val canManage = model.device?.permissions?.manageChats == true
    val swipeable = canManage && !chat.running && !model.busy
    fun togglePin() = model.manageChat(chat, if (chat.pinned) "unpin" else "pin")
    val resolvedParentTitle = entry.parentTitle?.takeIf { it.isNotBlank() }
        ?: when {
            chat.isSubagent -> model.chats.firstOrNull { it.id == chat.parentChatId }?.title?.takeIf { it.isNotBlank() }
            chat.isFork -> (model.chats.firstOrNull { it.id == chat.forkedFromId }?.title ?: chat.forkedFromTitle)?.takeIf { it.isNotBlank() }
            else -> null
        }
    Box {
    // Swipes never remove the row: they trigger the action, then the row springs back.
    SuzentSwipeRow(enableLeading = swipeable, enableTrailing = swipeable,
        leadingColor = if (chat.pinned) selection else suzentYellow(),
        trailingColor = MaterialTheme.colorScheme.error,
        onLeading = { view.suzentHaptic(SuzentHaptic.Confirm); togglePin() },
        onTrailing = { view.suzentHaptic(SuzentHaptic.Reject); deleting = true },
        leading = {
            Icon(painterResource(if (chat.pinned) R.drawable.ic_chat_unpin else R.drawable.ic_chat_pin),
                contentDescription = null, modifier = Modifier.size(20.dp),
                tint = if (chat.pinned) MaterialTheme.colorScheme.onSurface else Color.Black)
        },
        trailing = {
            Icon(painterResource(R.drawable.ic_chat_delete), contentDescription = null, modifier = Modifier.size(20.dp),
                tint = MaterialTheme.colorScheme.onError)
        }) {
    val continuesTree = expanded || (nested && (!entry.isLastSibling || entry.ancestorHasNext.any { it }))
    Row(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.background)
        .drawBehind {
            if (divider) {
                val inset = 20.dp.toPx()
                drawLine(hairline, Offset(inset, 0f), Offset(size.width - inset, 0f), strokeWidth = 1f)
            }
        }
        .padding(
            start = 8.dp,
            end = 8.dp,
            top = if (nested) 0.dp else 2.dp,
            bottom = if (continuesTree) 0.dp else 2.dp,
        )) {
    Row(Modifier.fillMaxWidth().background(
        // While its menu is open the row stays tinted, so it is clear which chat the actions are for.
        if (menu) MaterialTheme.colorScheme.onSurface.copy(alpha = .07f) else if (selected) selection else Color.Transparent,
        androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control))
        .drawBehind {
            if (expanded && childCount > 0 && !isSearching) {
                val stemX = (12 + visualDepth * 16 + 6).dp.toPx()
                val stemTop = if (nested) size.height / 2f + 9.dp.toPx() else size.height - 10.dp.toPx()
                drawLine(connectorColor, Offset(stemX, stemTop), Offset(stemX, size.height), strokeWidth = 1.dp.toPx())
            }
            if (visualDepth > 0) {
                val strokePx = 1.dp.toPx()
                val baseLeading = 12.dp.toPx()
                val step = 16.dp.toPx()
                val guideOffset = 6.dp.toPx()
                val armLength = 6.dp.toPx()
                val guideCount = maxOf(0, visualDepth - 1)
                for (level in 0 until guideCount) {
                    if (level < entry.ancestorHasNext.size && entry.ancestorHasNext[level]) {
                        val x = baseLeading + level * step + guideOffset
                        drawLine(connectorColor, Offset(x, 0f), Offset(x, size.height), strokeWidth = strokePx)
                    }
                }
                val branchX = baseLeading + (visualDepth - 1) * step + guideOffset
                val midY = size.height / 2f
                if (entry.isLastSibling) {
                    drawLine(connectorColor, Offset(branchX, 0f), Offset(branchX, midY), strokeWidth = strokePx)
                    drawLine(connectorColor, Offset(branchX, midY), Offset(branchX + armLength, midY), strokeWidth = strokePx)
                } else {
                    drawLine(connectorColor, Offset(branchX, 0f), Offset(branchX, size.height), strokeWidth = strokePx)
                    drawLine(connectorColor, Offset(branchX, midY), Offset(branchX + armLength, midY), strokeWidth = strokePx)
                }
            }
        }
        .recordPressInWindow {
            menuAnchor = it
            pressAt = android.os.SystemClock.uptimeMillis()
        }
        .combinedClickable(interactionSource = interaction, indication = LocalIndication.current, enabled = !model.busy,
            onLongClickLabel = stringResource(R.string.conversation_actions),
            onLongClick = {
                // TalkBack has no finger. A press older than the long-press window anchors to the row.
                if (android.os.SystemClock.uptimeMillis() - pressAt > 1_500L) menuAnchor = null
                view.suzentHaptic(SuzentHaptic.LongPress)
                moving = false
                menu = true
            }, onClick = { open(chat) })
        .heightIn(min = if (nested) 42.dp else 58.dp)
        .padding(
            start = (12 + visualDepth * 16).dp,
            end = 12.dp,
            top = if (nested) 8.dp else 12.dp,
            bottom = if (nested) 8.dp else 12.dp,
        ),
        verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            val unread = chat.unread > 0 && !(model.chatVisible && chat.id == model.selected?.id)
            // The latest message under the title, as in a messaging app; sub-chats inside a tree stay one line.
            val preview = if (nested) null else chatListPreview(chat.lastMessage)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (chat.isFork) {
                    Icon(painterResource(R.drawable.ic_event_branch), contentDescription = null,
                        modifier = Modifier.size(13.dp), tint = muted)
                }
                if (clamped) {
                    Text(
                        "L${logicalDepth + 1}",
                        fontSize = PresentationTokens.typeSidebarSection.sp,
                        lineHeight = 12.sp,
                        fontWeight = FontWeight.Bold,
                        style = androidx.compose.ui.text.TextStyle(fontFeatureSettings = "tnum"),
                        color = muted,
                        maxLines = 1,
                        modifier = Modifier
                            .border(
                                1.dp,
                                muted.copy(alpha = 0.45f),
                                androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.badge),
                            )
                            .padding(horizontal = 4.dp, vertical = 1.dp),
                    )
                }
                Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                    Text(chat.title, color = if (isSubagentChild && !selected) MaterialTheme.colorScheme.onSurfaceVariant else foreground,
                        fontSize = if (isSubagentChild) 14.5.sp else if (nested) 15.sp else 16.5.sp, lineHeight = if (nested) 20.sp else 22.sp,
                        fontWeight = if (unread) FontWeight.ExtraBold else FontWeight.Medium, maxLines = 1,
                        overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
                    if (chat.pinned && !nested) Icon(painterResource(R.drawable.ic_chat_pin), stringResource(R.string.pinned_chats),
                        modifier = Modifier.size(12.dp), tint = muted)
                    // On the title line, so a chat with children is no taller than one without.
                    if (showFoldControl) SidebarFoldControl(childCount, entry.hasForkDescendant, expanded, toggle, muted, foreground, compact = true)
                }
                // Desktop parity: active/rolled-up status mark replaces the age stamp.
                if (unread && preview == null) SuzentCountBadge(chat.unread, Modifier.padding(start = 4.dp))
                if (effectiveStatus != null) {
                    Box(Modifier.padding(start = 4.dp)) { ChatStatusMark(effectiveStatus.kind) }
                } else chat.updatedAt?.let {
                    Text(chatStamp(it), fontSize = 12.5.sp, fontWeight = FontWeight.Medium, maxLines = 1,
                        color = muted, modifier = Modifier.padding(start = 4.dp))
                }
            }
            val meta = when {
                nested -> if (clamped && resolvedParentTitle != null) {
                    stringResource(
                        if (entry.relation == SidebarTreeRelation.FORK) R.string.branched_from else R.string.subagent_of,
                        resolvedParentTitle,
                    )
                } else null
                chat.isSubagent -> resolvedParentTitle?.let { stringResource(R.string.subagent_of, it) } ?: stringResource(R.string.subagent)
                chat.isFork -> resolvedParentTitle?.let { stringResource(R.string.branched_from, it) }
                chat.isScheduled -> stringResource(R.string.scheduled_task)
                else -> null
            }
            // The project goes with a folder, as on the board rows; a branch keeps its own label beside it.
            val project = chat.projectName?.takeIf { showProject && it.isNotBlank() && !nested && !chat.isSubagent && !chat.isScheduled }
            // Weight alone barely shows in dark mode, so an unread chat also shows its count.
            if (preview != null) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(preview, fontSize = 14.5.sp, lineHeight = 20.sp, color = muted,
                    maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                if (unread) SuzentCountBadge(chat.unread)
            }
            if (meta != null || project != null) Row(Modifier.padding(top = 2.dp), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                project?.let {
                    Row(Modifier.weight(1f, fill = false), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        Icon(painterResource(R.drawable.ic_chat_folder), null, Modifier.size(12.dp), tint = muted)
                        Text(it, fontSize = 12.5.sp, lineHeight = 16.sp, fontWeight = FontWeight.Medium, color = muted,
                            maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
                if (meta != null) Text(meta, fontSize = 12.5.sp, lineHeight = 16.sp, fontWeight = FontWeight.Medium, color = muted,
                    maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
            }
        }
    }
    }
    }
    SuzentMenu(expanded = menu, onDismissRequest = { menu = false }, anchorInWindow = menuAnchor) {
        if (!canManage) {
            Text(stringResource(R.string.manage_permission_hint), modifier = Modifier.padding(16.dp), fontSize = 13.sp)
        } else {
            SuzentMenuItem(stringResource(if (chat.pinned) R.string.unpin_chat else R.string.pin_chat), R.drawable.ic_chat_pin) { menu = false; togglePin() }
            SuzentMenuItem(stringResource(R.string.rename_chat), R.drawable.ic_chat_rename) { menu = false; title = chat.title; renaming = true }
            SuzentMenuItem(stringResource(R.string.move_to_project), R.drawable.ic_chat_folder, enabled = !chat.running && model.projects.isNotEmpty()) { menu = false; moving = true }
            SuzentMenuDivider()
            SuzentMenuItem(stringResource(R.string.delete_chat), R.drawable.ic_chat_delete, enabled = !chat.running, danger = true) { menu = false; deleting = true }
        }
    }
    // Projects open in a sheet that scrolls, instead of replacing the menu in place.
    if (moving) SuzentSelectionPanel(stringResource(R.string.move_to_project), model.projects.map { it.id to it.name }, chat.projectId.orEmpty(),
        dismiss = { moving = false }) { id -> moving = false; if (id != chat.projectId) model.manageChat(chat, "move", id) }
    }
    if (renaming) SuzentInputSheet(title = stringResource(R.string.rename_chat), value = title, onValueChange = { title = it },
        placeholder = stringResource(R.string.conversation_title), saveLabel = stringResource(R.string.save_chat),
        saveEnabled = title.trim().isNotEmpty() && title.length <= 200 && !model.busy,
        dismiss = { renaming = false }, save = { renaming = false; model.manageChat(chat, "rename", title.trim()) })
    if (deleting) SuzentConfirmDialog(stringResource(R.string.delete_chat), stringResource(R.string.delete_chat_warning),
        stringResource(R.string.delete_chat), onConfirm = { model.manageChat(chat, "delete") }, dismiss = { deleting = false },
        destructive = true, enabled = !model.busy)
}

@Composable
private fun SettingsView(model: MobileModel, open: (SettingsSubpage) -> Unit) {
    val appearanceLabel = stringResource(when (AppPreferences.appearance) {
        AppearancePreference.SYSTEM -> R.string.match_system
        AppearancePreference.LIGHT -> R.string.appearance_light
        AppearancePreference.DARK -> R.string.appearance_dark
    })
    val context = LocalContext.current
    val version = remember { runCatching { context.packageManager.getPackageInfo(context.packageName, 0).versionName }.getOrNull() }
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).verticalScroll(rememberScrollState()).padding(bottom = PresentationTokens.spaceLarge.dp)) {
        val profile = if (model.isDemo) model.demoIdentity?.let { it.roster to it.phoneKey?.let { key -> it.roster.device(key) } }
            else model.identity?.let { it to model.identityPhone }
        profile?.let { (identity, phone) ->
            IdentityProfileHeader(identity, phone, onClick = { open(SettingsSubpage.DESKTOPS) })
        }
        if (!model.isDemo) {
            model.desktops.active?.takeIf { model.identityStatus == "pending" }?.let { desktop ->
                IdentityPendingNotice(desktop.name, Modifier.padding(horizontal = PresentationTokens.spacePage.dp).padding(top = 4.dp, bottom = PresentationTokens.spaceMedium.dp))
            }
        }
        SettingsSection(stringResource(R.string.connection_section), divider = profile != null)
        if (model.isDemo) {
            SettingsDirectoryRow(R.drawable.ic_tool_play, stringResource(R.string.demo_section), onClick = { open(SettingsSubpage.DEMO) })
        } else {
            model.desktops.active?.takeIf { model.identity == null }?.let { desktop ->
                // Without an identity, the saved desktops have no other entry, so the switcher card stays here.
                Box(Modifier.padding(horizontal = PresentationTokens.spacePage.dp).padding(top = 4.dp, bottom = PresentationTokens.spaceSmall.dp)) {
                    DesktopCard(desktop, active = true, checking = false, enabled = true, onClick = { open(SettingsSubpage.DESKTOPS) },
                        onClickLabel = stringResource(R.string.desktops), connected = model.connected, origin = model.origin) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            val count = model.desktops.desktops.size
                            if (count > 1) Text(pluralStringResource(R.plurals.desktop_count, count, count),
                                fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null, modifier = Modifier.size(16.dp),
                                tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
            }
            val desktopName = model.desktops.active?.name
            SettingsDirectoryRow(R.drawable.ic_desktop, desktopName ?: stringResource(R.string.this_desktop),
                clickLabel = stringResource(R.string.this_desktop),
                supporting = desktopName?.let { { DesktopStateLine(model.connected) } },
                onClick = { open(SettingsSubpage.DESKTOP) })
        }
        SettingsSection(stringResource(R.string.app_section))
        SettingsDirectoryRow(R.drawable.ic_settings, stringResource(R.string.preferences), value = appearanceLabel,
            onClick = { open(SettingsSubpage.PREFERENCES) })
        SettingsRowDivider()
        SettingsDirectoryRow(R.drawable.ic_info, stringResource(R.string.about), value = version,
            onClick = { open(SettingsSubpage.ABOUT) })
    }
}

/** A green square and "Connected", or a grey one and "Not connected". */
@Composable
private fun DesktopStateLine(connected: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Box(Modifier.size(7.dp).background(if (connected) Color(PresentationTokens.green) else MaterialTheme.colorScheme.outlineVariant, androidx.compose.foundation.shape.CircleShape))
        Text(stringResource(if (connected) R.string.desktop_state_connected else R.string.desktop_state_offline),
            fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
    }
}

private const val SETTINGS_ICON_SIZE = 20
private const val SETTINGS_ICON_GAP = 14

/** A hairline between rows of one group, starting under the row titles. */
@Composable
private fun SettingsRowDivider() {
    HorizontalDivider(Modifier.padding(start = (PresentationTokens.spacePage + SETTINGS_ICON_SIZE + SETTINGS_ICON_GAP).dp),
        thickness = 1.dp, color = suzentLine)
}

@Composable
private fun SettingsDirectoryRow(icon: Int, label: String, value: String? = null, clickLabel: String = label,
                                 supporting: (@Composable () -> Unit)? = null, onClick: () -> Unit) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Row(Modifier.fillMaxWidth().heightIn(min = 56.dp)
        .clickable(role = Role.Button, onClickLabel = clickLabel, onClick = onClick)
        .padding(horizontal = PresentationTokens.spacePage.dp, vertical = PresentationTokens.spaceRow.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(SETTINGS_ICON_GAP.dp)) {
        Icon(painterResource(icon), contentDescription = null, modifier = Modifier.size(SETTINGS_ICON_SIZE.dp),
            tint = MaterialTheme.colorScheme.onSurface)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(label, fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.Medium,
                color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
            supporting?.invoke()
        }
        if (value != null) Text(value, fontSize = PresentationTokens.typeCaption.sp, color = muted, maxLines = 1)
        Icon(painterResource(R.drawable.ic_chevron_right), contentDescription = null, modifier = Modifier.size(16.dp), tint = muted)
    }
}

@Composable
internal fun SettingsSubpageHeader(title: String, back: () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        SuzentIconButton(onClick = back, label = stringResource(R.string.back)) {
            Icon(painterResource(R.drawable.ic_chat_back), contentDescription = null, modifier = Modifier.size(20.dp))
        }
        Text(title, Modifier.weight(1f), style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.SemiBold, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        Spacer(Modifier.size(PresentationTokens.controlHeight.dp))
    }
    HorizontalDivider(thickness = PresentationTokens.borderWidth.dp, color = MaterialTheme.colorScheme.outline)
}

@Composable
private fun SettingsSubpageView(model: MobileModel, page: SettingsSubpage, back: () -> Unit, open: (SettingsSubpage) -> Unit) {
    when (page) {
        SettingsSubpage.DESKTOPS -> model.demoIdentity?.takeIf { model.isDemo }
            ?.let { sample -> DemoIdentityView(sample, openDemoSettings = { open(SettingsSubpage.DEMO) }, back = back) }
            ?: DesktopsView(model, back, openDesktopSettings = { open(SettingsSubpage.DESKTOP) })
        SettingsSubpage.DEMO -> DemoSettingsView(model, back)
        SettingsSubpage.DESKTOP -> DesktopSettingsView(model, back)
        SettingsSubpage.PREFERENCES -> PreferencesSettingsView(model, back)
        SettingsSubpage.ABOUT -> AboutSettingsView(model, back)
    }
}

@Composable
private fun DemoSettingsView(model: MobileModel, back: () -> Unit) {
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        SettingsSubpageHeader(stringResource(R.string.demo_section), back)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(bottom = PresentationTokens.spaceLarge.dp)) {
            SettingsRow(stringResource(R.string.demo_reset), model::resetDemo, enabled = !model.busy)
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            SettingsRow(stringResource(R.string.demo_exit), model::exitDemo, enabled = !model.busy)
            SettingsFooter(stringResource(R.string.demo_intro))
            SettingsFooter(stringResource(R.string.demo_limits))
        }
    }
}

@Composable
private fun DesktopSettingsView(model: MobileModel, back: () -> Unit) {
    var repairScanner by remember { mutableStateOf(false) }
    if (repairScanner) PairingScanner(model) { repairScanner = false }
    var accessExpanded by rememberSaveable { mutableStateOf(false) }
    var forgetting by remember { mutableStateOf(false) }
    if (forgetting) ForgetConnectionDialog(model) { forgetting = false }
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        SettingsSubpageHeader(stringResource(R.string.this_desktop), back)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(bottom = PresentationTokens.spaceLarge.dp)) {
            // Everything here applies to the connected desktop only, so it lives in one page.
            model.desktops.active?.let { desktop ->
                ListItem(headlineContent = { Text(desktop.name, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                    supportingContent = { DesktopStatusLine(displayOrigin(model.origin), model.connected) })
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            }
            ListItem(headlineContent = { Text(stringResource(R.string.permissions), fontWeight = FontWeight.SemiBold) },
                trailingContent = { SuzentChevron(accessExpanded, tint = MaterialTheme.colorScheme.onSurfaceVariant) },
                modifier = Modifier.clickable(role = Role.Button, onClickLabel = stringResource(R.string.permissions)) { accessExpanded = !accessExpanded })
            if (accessExpanded) model.device?.let {
                Box(Modifier.padding(horizontal = PresentationTokens.spacePage.dp, vertical = PresentationTokens.spaceSmall.dp)) { ClientPermissionsView(it, model.origin) }
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            if (!model.nodeAutomatic) {
                ListItem(headlineContent = { Text(stringResource(R.string.enable_node), fontWeight = FontWeight.SemiBold) },
                    supportingContent = if (model.nodeEnabled) { { Text(model.nodeStatus) } } else null,
                    trailingContent = { Switch(checked = model.nodeEnabled, onCheckedChange = null, colors = SwitchDefaults.colors(
                        checkedTrackColor = suzentYellow(), checkedThumbColor = Color.Black, checkedBorderColor = Color.Transparent,
                        uncheckedTrackColor = suzentLine, uncheckedThumbColor = MaterialTheme.colorScheme.onSurfaceVariant,
                        uncheckedBorderColor = Color.Transparent)) },
                    modifier = Modifier.toggleable(value = model.nodeEnabled, role = Role.Switch, onValueChange = model::toggleNode))
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            }
            if (model.pushAlertsSupported) {
                PushAlertsRow(model)
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                if (model.pushAlertsOn && model.pushCategoriesSupported) {
                    val enabled = !model.pushAlertsBusy && model.pushCategoriesEditable
                    PushCategoryRow(stringResource(R.string.push_alerts_replies), stringResource(R.string.push_alerts_replies_help),
                        model.pushRepliesOn, enabled, model::setPushReplies)
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                    PushCategoryRow(stringResource(R.string.push_alerts_inbox), stringResource(R.string.push_alerts_inbox_help),
                        model.pushInboxOn, enabled, model::setPushInbox)
                    if (!model.pushCategoriesEditable) SettingsFooter(stringResource(R.string.push_alerts_categories_reenable))
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                }
            }
            SettingsRow(stringResource(R.string.pair_again), { model.error = null; model.beginPairing(repairActive = true); repairScanner = true }, enabled = !model.busy && !model.streaming)
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            SettingsRow(stringResource(R.string.forget_this_desktop), { forgetting = true }, enabled = !model.busy, danger = true)
            SettingsFooter(stringResource(R.string.revoke_help))
        }
    }
}

@Composable
private fun PreferencesSettingsView(model: MobileModel, back: () -> Unit) {
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        SettingsSubpageHeader(stringResource(R.string.preferences), back)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(bottom = PresentationTokens.spaceLarge.dp)) {
            PreferencesSection(model, showHeader = false)
            SettingsSection(stringResource(R.string.dictate_packs))
            var choosing by remember { mutableStateOf(false) }
            val modes = mapOf(RecognitionMode.AUTO to stringResource(R.string.dictate_auto),
                RecognitionMode.SYSTEM to stringResource(R.string.dictate_system), RecognitionMode.TINYASR to "TinyASR")
            val label = stringResource(R.string.dictate_method)
            PreferenceRow(label, modes.getValue(AppPreferences.recognition)) { choosing = true }
            if (choosing) SuzentSelectionPanel(label, modes.map { it.key.name to it.value },
                AppPreferences.recognition.name, dismiss = { choosing = false }) { picked ->
                AppPreferences.recognition = RecognitionMode.valueOf(picked)
                choosing = false
            }
            when (AppPreferences.recognition) {
                RecognitionMode.AUTO -> SettingsFooter(stringResource(R.string.dictate_auto_hint))
                RecognitionMode.TINYASR -> DictationPacks()
                RecognitionMode.SYSTEM -> Unit
            }
        }
    }
}

@Composable
private fun AboutSettingsView(model: MobileModel, back: () -> Unit) {
    val uriHandler = LocalUriHandler.current
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        SettingsSubpageHeader(stringResource(R.string.about), back)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(bottom = PresentationTokens.spaceLarge.dp)) {
            if (!model.isDemo) {
                SettingsRow(stringResource(R.string.demo_enter), model::startDemo, enabled = !model.busy && !model.streaming)
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            }
            SettingsRow(stringResource(R.string.privacy_policy), { uriHandler.openUri(PRIVACY_POLICY_URL) })
        }
    }
}

@Composable
private fun PushAlertsRow(model: MobileModel) {
    val context = LocalContext.current
    var blocked by remember { mutableStateOf(false) }
    val notificationsAllowed = { context.getSystemService(android.app.NotificationManager::class.java)?.areNotificationsEnabled() != false }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        blocked = !granted
        if (granted) model.setPushAlerts(true)
    }
    ListItem(headlineContent = { Text(stringResource(R.string.push_alerts), fontWeight = FontWeight.SemiBold) },
        supportingContent = { Text(stringResource(if (blocked) R.string.push_alerts_blocked else R.string.push_alerts_help)) },
        trailingContent = { Switch(checked = model.pushAlertsOn, onCheckedChange = null, enabled = !model.pushAlertsBusy, colors = SwitchDefaults.colors(
            checkedTrackColor = suzentYellow(), checkedThumbColor = Color.Black, checkedBorderColor = Color.Transparent,
            uncheckedTrackColor = suzentLine, uncheckedThumbColor = MaterialTheme.colorScheme.onSurfaceVariant,
            uncheckedBorderColor = Color.Transparent)) },
        modifier = Modifier.toggleable(value = model.pushAlertsOn, enabled = !model.pushAlertsBusy, role = Role.Switch) { on ->
            when {
                !on -> { blocked = false; model.setPushAlerts(false) }
                Build.VERSION.SDK_INT >= 33 && context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED ->
                    permission.launch(Manifest.permission.POST_NOTIFICATIONS)
                !notificationsAllowed() -> blocked = true
                else -> { blocked = false; model.setPushAlerts(true) }
            }
        })
    if (blocked) {
        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
        SettingsRow(stringResource(R.string.push_alerts_open_settings), {
            context.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName))
        })
    }
}

@Composable
private fun PushCategoryRow(title: String, help: String, checked: Boolean, enabled: Boolean, onChange: (Boolean) -> Unit) {
    ListItem(headlineContent = { Text(title) },
        supportingContent = { Text(help) },
        trailingContent = { Switch(checked = checked, onCheckedChange = null, enabled = enabled, colors = SwitchDefaults.colors(
            checkedTrackColor = suzentYellow(), checkedThumbColor = Color.Black, checkedBorderColor = Color.Transparent,
            uncheckedTrackColor = suzentLine, uncheckedThumbColor = MaterialTheme.colorScheme.onSurfaceVariant,
            uncheckedBorderColor = Color.Transparent)) },
        modifier = Modifier.toggleable(value = checked, enabled = enabled, role = Role.Switch, onValueChange = onChange)
            .padding(start = PresentationTokens.spacePage.dp))
}

@Composable
private fun PreferencesSection(model: MobileModel, showHeader: Boolean = true) {
    val context = LocalContext.current
    var picking by remember { mutableStateOf<String?>(null) }
    var language by remember { mutableStateOf(AppPreferences.language(context)) }
    val appearanceLabels = mapOf(AppearancePreference.SYSTEM to R.string.match_system, AppearancePreference.LIGHT to R.string.appearance_light,
        AppearancePreference.DARK to R.string.appearance_dark).mapValues { stringResource(it.value) }
    val textSizeLabels = mapOf(TextSizePreference.SYSTEM to R.string.match_system, TextSizePreference.SMALL to R.string.text_size_small,
        TextSizePreference.LARGE to R.string.text_size_large, TextSizePreference.EXTRA_LARGE to R.string.text_size_extra_large)
        .mapValues { stringResource(it.value) }
    // Language names stay in their own language so they can be found from either one.
    val languageLabels = mapOf(LanguagePreference.SYSTEM to stringResource(R.string.match_system),
        LanguagePreference.ENGLISH to "English", LanguagePreference.CHINESE to "简体中文")
    if (showHeader) SettingsSection(stringResource(R.string.preferences))
    PreferenceRow(stringResource(R.string.appearance), appearanceLabels.getValue(AppPreferences.appearance)) { picking = "appearance" }
    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
    PreferenceRow(stringResource(R.string.text_size), textSizeLabels.getValue(AppPreferences.textSize)) { picking = "text" }
    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
    ListItem(headlineContent = { Text(stringResource(R.string.haptics), fontWeight = FontWeight.SemiBold) },
        trailingContent = { Switch(checked = AppPreferences.haptics, onCheckedChange = null, colors = SwitchDefaults.colors(
            checkedTrackColor = suzentYellow(), checkedThumbColor = Color.Black, checkedBorderColor = Color.Transparent,
            uncheckedTrackColor = suzentLine, uncheckedThumbColor = MaterialTheme.colorScheme.onSurfaceVariant,
            uncheckedBorderColor = Color.Transparent)) },
        modifier = Modifier.toggleable(value = AppPreferences.haptics, role = Role.Switch, onValueChange = { AppPreferences.haptics = it }))
    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
    ListItem(headlineContent = { Text(stringResource(R.string.autoplay_speech), fontWeight = FontWeight.SemiBold) },
        trailingContent = { Switch(checked = AppPreferences.autoplaySpeech, onCheckedChange = null, colors = SwitchDefaults.colors(
            checkedTrackColor = suzentYellow(), checkedThumbColor = Color.Black, checkedBorderColor = Color.Transparent,
            uncheckedTrackColor = suzentLine, uncheckedThumbColor = MaterialTheme.colorScheme.onSurfaceVariant,
            uncheckedBorderColor = Color.Transparent)) },
        modifier = Modifier.toggleable(value = AppPreferences.autoplaySpeech, role = Role.Switch, onValueChange = model::setAutoplaySpeech))
    if (AppPreferences.supportsLanguage) {
        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
        PreferenceRow(stringResource(R.string.language), languageLabels.getValue(language)) { picking = "language" }
    }
    SettingsFooter(stringResource(R.string.preferences_footer))
    when (picking) {
        "appearance" -> SuzentSelectionPanel(stringResource(R.string.appearance), appearanceLabels.map { it.key.name to it.value },
            AppPreferences.appearance.name, dismiss = { picking = null }) { picked ->
            AppPreferences.appearance = AppearancePreference.valueOf(picked); picking = null
        }
        "text" -> SuzentSelectionPanel(stringResource(R.string.text_size), textSizeLabels.map { it.key.name to it.value },
            AppPreferences.textSize.name, dismiss = { picking = null }) { picked ->
            AppPreferences.textSize = TextSizePreference.valueOf(picked); picking = null
        }
        "language" -> SuzentSelectionPanel(stringResource(R.string.language), languageLabels.map { it.key.name to it.value },
            language.name, dismiss = { picking = null }) { picked ->
            // The platform recreates the activity in the new language.
            picking = null; language = LanguagePreference.valueOf(picked); AppPreferences.setLanguage(context, language)
        }
    }
}

@Composable
private fun PreferenceRow(label: String, value: String, onClick: () -> Unit) {
    ListItem(headlineContent = { Text(label, fontWeight = FontWeight.SemiBold) },
        trailingContent = { Text(value, color = MaterialTheme.colorScheme.onSurfaceVariant) },
        modifier = Modifier.clickable(role = Role.Button, onClickLabel = label, onClick = onClick))
}

@Composable
private fun SettingsSection(label: String, divider: Boolean = true) {
    if (divider) HorizontalDivider(Modifier.padding(top = PresentationTokens.spaceMedium.dp), thickness = 1.dp,
        color = suzentLine)
    SidebarSectionHeading(label, start = PresentationTokens.spacePage.dp)
}

@Composable
private fun SettingsRow(label: String, onClick: () -> Unit, enabled: Boolean = true, danger: Boolean = false) {
    val color = if (danger) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface
    ListItem(headlineContent = { Text(label, color = color.copy(alpha = if (enabled) 1f else DisabledAlpha), fontWeight = FontWeight.SemiBold) },
        modifier = Modifier.clickable(enabled = enabled, role = Role.Button, onClick = onClick))
}

@Composable
private fun SettingsFooter(text: String) {
    Text(text, Modifier.padding(horizontal = PresentationTokens.spacePage.dp, vertical = PresentationTokens.spaceSmall.dp),
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

private fun surfaceHandler(model: MobileModel, chat: Chat): SurfaceHandler {
    val answered = answeredQuestions(chat.messages)
    val idle = !model.busy && !model.streaming && !chat.running
    val canSend = model.device?.permissions?.send == true && chat.id.isNotEmpty()
    // A blocked question is answered while the run waits; anything else starts a new turn.
    return SurfaceHandler(
        interactive = { surface -> canSend && if (surface.deferred) model.surfacesSupported else idle && surface.asking !in answered },
        answered = { surface -> surface.asking in answered },
        act = { surface, action, context, done -> model.act(surface, action, context, done) })
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ColumnScope.Conversation(
    model: MobileModel,
    dictation: HoldDictation,
    tasksOpen: Boolean,
    returnToRegent: Boolean = false,
    onReturnToRegent: () -> Unit = {},
    onOpenFromRegent: (String, String) -> Unit = { _, _ -> },
) {
    DisposableEffect(model) { onDispose { model.voice.stop() } }
    val chat = model.selected ?: return
    var regentEdit by remember(chat.id) { mutableStateOf<RegentEdit?>(null) }
    regentEdit?.let { RegentEditSheet(model, it) { regentEdit = null } }
    val railChoices = remember(chat.id) { RailChoices() }
    var streamGeneration by remember(chat.id) { mutableIntStateOf(0) }
    var sawStreaming by remember(chat.id) { mutableStateOf(false) }
    val streamStep = nextStreamGeneration(streamGeneration, sawStreaming, model.streaming)
    if (streamStep.first != streamGeneration || streamStep.second != sawStreaming) {
        streamGeneration = streamStep.first
        sawStreaming = streamStep.second
    }
    var attachmentsExpanded by remember(chat.id) { mutableStateOf(false) }
    // The keyboard's target state, so the second row starts growing with the keyboard instead of after it.
    @OptIn(ExperimentalLayoutApi::class) val keyboardVisible = WindowInsets.isImeVisible
    val expanded = keyboardVisible && !attachmentsExpanded
    val liveTools = model.liveParts.filter { it.type == "tool" }.map { it.toolCallId }.toSet()
    val liveShown = model.liveParts.isNotEmpty()
    val cachedPrepared = model.cachedPrepared(chat, liveTools, liveShown)
    val prepared by produceState<PreparedMessages?>(cachedPrepared, chat.id, chat.messages, chat.messageOffset, liveTools, liveShown) {
        val source = chat.messages
        val id = chat.id
        val offset = chat.messageOffset
        cachedPrepared?.let { hit ->
            value = hit
            return@produceState
        }
        val computed = withContext(Dispatchers.Default) {
            val started = System.nanoTime()
            val rows = presentMessages(source, liveTools, offset, hideDrafts = liveShown)
            if (BuildConfig.DEBUG) android.util.Log.d("SuzentPerformance",
                "chat prepare_ms=${(System.nanoTime() - started) / 1_000_000} messages=${source.size} offset=$offset")
            PreparedMessages(id, source, rows, offset, liveTools, liveShown)
        }
        model.rememberPrepared(computed)
        value = computed
    }
    val activePrepared = cachedPrepared ?: prepared?.takeIf { it.chatId == chat.id }
    val savedMessages = activePrepared?.rows.orEmpty()
    val preparingHistory = chat.messages.isNotEmpty() && savedMessages.isEmpty() && (activePrepared?.source !== chat.messages || activePrepared?.indexOffset != chat.messageOffset)
    val loadingHistory = (model.openingChatId == chat.id && chat.messages.isEmpty()) || preparingHistory
    val historyAlpha = animateFloatAsState(if (loadingHistory) 0f else 1f,
        animationSpec = tween(160, easing = FastOutSlowInEasing), label = "history reveal")
    LaunchedEffect(keyboardVisible) { if (keyboardVisible) attachmentsExpanded = false }
    val keyboard = LocalSoftwareKeyboardController.current
    val focus = LocalFocusManager.current
    val context = androidx.compose.ui.platform.LocalContext.current
    // Keep the permission callback alive when hiding the keyboard moves the action button.
    val microphonePermission = androidx.activity.compose.rememberLauncherForActivityResult(
        androidx.activity.result.contract.ActivityResultContracts.RequestPermission()
    ) { granted -> if (granted) model.startVoice() else model.error = context.getString(R.string.voice_permission) }
    val startVoice: () -> Unit = {
        val reason = model.voiceUnavailableReason
        if (reason != null) model.error = context.getString(reason)
        else {
            focus.clearFocus(); keyboard?.hide()
            microphonePermission.launch(android.Manifest.permission.RECORD_AUDIO)
        }
    }
    // Top-down like iOS, so a disclosure grows and shrinks below its header; a bottom-up (reversed) list held
    // each message's bottom edge instead and dragged the header along. Sticking to the end is done here.
    val scroll = remember(chat.id) { androidx.compose.foundation.lazy.LazyListState() }
    // Only the reader's own scrolling changes this, so content growing below never switches it off.
    var following by remember(chat.id) { mutableStateOf(true) }
    // Set during composition: effects run before the list lays out new items, so its layoutInfo is a pass behind.
    var lastItem by remember(chat.id) { mutableIntStateOf(-1) }
    suspend fun toEnd() {
        val layout = scroll.layoutInfo
        if (lastItem < 0 || layout.totalItemsCount <= lastItem || !scroll.canScrollForward) return
        // Several effects can follow the same layout. Jumping back to the top
        // of a tall reply rebuilds its Markdown even if the end is already visible.
        if (layout.visibleItemsInfo.lastOrNull()?.index != lastItem) scroll.scrollToItem(lastItem)
        if (scroll.canScrollForward) scroll.scrollBy(1_000_000f)
    }
    // Programmatic scrolls must not decide this: messages can arrive after the first scroll to the end.
    var dragged by remember(chat.id) { mutableStateOf(false) }
    LaunchedEffect(scroll) {
        scroll.interactionSource.interactions.collect { if (it is androidx.compose.foundation.interaction.DragInteraction.Start) { dragged = true; following = false } }
    }
    LaunchedEffect(scroll) {
        snapshotFlow { scroll.isScrollInProgress }.collect { moving -> if (!moving && dragged) { dragged = false; following = !scroll.canScrollForward } }
    }
    // The keyboard resizes the list every frame while it slides. Scroll by exactly the change so the end stays put:
    // jumping to the last item and back each frame dropped and rebuilt every message on screen, Markdown and all.
    LaunchedEffect(scroll) {
        var previous = -1
        snapshotFlow { scroll.layoutInfo.viewportSize.height }.collect { height ->
            if (following && previous > 0) scroll.scrollBy((previous - height).toFloat())
            previous = height
        }
    }
    // Messages render their Markdown views after the first layout and grow, so keep following growth for a moment
    // after opening or sending, and while a reply streams; otherwise a disclosure the reader opens stays put.
    var settleUntil by remember(chat.id) { mutableLongStateOf(0L) }
    val streaming by rememberUpdatedState(model.streaming || model.liveParts.isNotEmpty())
    LaunchedEffect(scroll) {
        snapshotFlow { scroll.canScrollForward }.collect { more ->
            if (more && following && !dragged && (streaming || System.nanoTime() < settleUntil)) toEnd()
        }
    }
    LaunchedEffect(model.openedVersion) {
        following = true
        settleUntil = System.nanoTime() + 1_500_000_000L
        toEnd()
    }
    var modelsExpanded by remember(chat.id) { mutableStateOf(false) }
    LaunchedEffect(chat.id, model.openedVersion) { model.watchApprovals(chat.id) }
    LaunchedEffect(model.sentVersion) {
        if (model.sentVersion > 0) {
            attachmentsExpanded = false; keyboard?.hide(); focus.clearFocus()
            following = true; settleUntil = System.nanoTime() + 1_500_000_000L; toEnd()
        }
    }
    val mediaLoader: suspend (MediaItem) -> java.io.File? = remember(chat.id) { { item -> model.mediaFile(chat.id, item) } }
    val videoSources: (MediaItem) -> VideoSource? = remember(chat.id) { { item -> model.mediaVideo(chat.id, item) } }
    val speechPlayer = remember(chat.id) {
        InlineSpeechActions(
            state = { item -> model.speech.state(item.id) },
            toggle = { item -> model.speech.toggle(chat.id, item) },
        )
    }
    val railSheet = remember(chat.id) { RailSheetState() }
    val toolDetails: suspend (String) -> ToolDetail? = remember(chat.id) { { id -> model.toolDetail(chat.id, id) } }
    CompositionLocalProvider(LocalRailChoices provides railChoices, LocalMediaLoader provides mediaLoader, LocalVideoSources provides videoSources,
        LocalSpeechPlayer provides speechPlayer, LocalRailSheet provides railSheet, LocalToolDetails provides toolDetails) {
    RailSheet(railSheet)
    // A plain Box: BoxWithConstraints recomposed the whole conversation on every frame of the keyboard
    // animation, because the keyboard changes this area's height each frame.
    Box(Modifier.weight(1f).fillMaxWidth().clipToBounds()) {
    Column(Modifier.fillMaxSize()) {
    // A finished turn stays on screen until the saved transcript is laid out: clearing it first left a blank
    // frame or two, then the reply popped back in. The saved reply then folds its work away from there.
    val handoff = remember(chat.id) { LiveHandoff() }
    var handoffTick by remember(chat.id) { mutableIntStateOf(0) }
    val liveParts = withoutStoredTriggers(handoff.parts(model.liveParts, chat.messages, activePrepared?.source, handoffTick), chat.messages)
    val handoffHolding = handoff.holding
    LaunchedEffect(handoffHolding) {
        if (!handoffHolding) return@LaunchedEffect
        kotlinx.coroutines.delay(1500)
        handoff.giveUp(); handoffTick++
    }
    LaunchedEffect(handoff.foldIndex) {
        if (handoff.foldIndex < 0) return@LaunchedEffect
        kotlinx.coroutines.delay(1200)
        handoff.foldIndex = -1
    }
    val continued = remember(savedMessages, chat.isRegent, liveParts) { if (chat.isRegent) null else continuedReply(savedMessages, liveParts) }
    val messages = remember(savedMessages, chat.isRegent, liveParts) {
        if (chat.isRegent) regentMessages(savedMessages, liveParts) else if (continued != null) savedMessages.dropLast(1) else savedMessages
    }
    val turnParts = remember(continued, liveParts) { if (continued != null) normalizeParts(continued.parts + liveParts) else liveParts }
    val live = model.streaming && !model.attaching || liveParts.isNotEmpty()
    val brief = if (chat.isRegent && !loadingHistory && !live && !model.streaming)
        rememberRegentBrief(chat.messages, model.board)?.takeUnless { it.talkedToday } else null
    val suggested = if (!chat.isRegent && !live && !model.streaming && !chat.running && !loadingHistory &&
        messages.lastOrNull()?.role != "user" && model.device?.permissions?.send == true)
        model.board.firstOrNull { it.chatId == chat.id && !it.todo?.options.isNullOrEmpty() } else null
    lastItem = (if (chat.id.isEmpty()) 1 else 0) + (if (chat.hasOlderMessages && !loadingHistory) 1 else 0) +
        (if (!loadingHistory && chat.isRegent && messages.isEmpty() && !model.streaming) 1 else 0) +
        (if (chat.forkedFromId != null) 1 else 0) +
        messages.size + (if (live || suggested != null || brief != null) 1 else 0) - 1
    var positionedVersion by remember(chat.id) { mutableIntStateOf(-1) }
    if (!loadingHistory && positionedVersion != model.openedVersion && lastItem >= 0) {
        SideEffect {
            scroll.requestScrollToItem(lastItem)
            positionedVersion = model.openedVersion
        }
    }
    val preparedOffset = activePrepared?.indexOffset ?: chat.messageOffset
    var previousMessageOffset by remember(chat.id) { mutableIntStateOf(preparedOffset) }
    var previousRowCount by remember(chat.id) { mutableIntStateOf(messages.size) }
    if (!loadingHistory && preparedOffset < previousMessageOffset && messages.size > previousRowCount) {
        val addedRows = messages.size - previousRowCount
        val removedHeader = if (!chat.hasOlderMessages) 1 else 0
        val anchorIndex = (scroll.firstVisibleItemIndex + addedRows - removedHeader).coerceAtLeast(0)
        val anchorOffset = scroll.firstVisibleItemScrollOffset
        SideEffect {
            scroll.requestScrollToItem(anchorIndex, anchorOffset)
            previousMessageOffset = preparedOffset
            previousRowCount = messages.size
        }
    } else if (previousMessageOffset != preparedOffset || previousRowCount != messages.size) {
        SideEffect {
            previousMessageOffset = preparedOffset
            previousRowCount = messages.size
        }
    }
    LaunchedEffect(scroll, chat.id, chat.hasOlderMessages, positionedVersion, model.openedVersion) {
        if (!chat.hasOlderMessages || positionedVersion != model.openedVersion) return@LaunchedEffect
        snapshotFlow { scroll.firstVisibleItemIndex }.collect { topIndex ->
            if (topIndex <= 2 && !following && !loadingHistory && !model.loadingOlderMessages && chat.hasOlderMessages) {
                model.loadOlderMessages()
            }
        }
    }
    // Follow a streaming reply, and the hand-off from the live turn to the saved message, while at the end.
    LaunchedEffect(liveParts, messages.size, suggested?.todo?.id, brief?.since) { if (following && chat.id.isNotEmpty()) toEnd() }
    // While a reply grows, hold the end every frame: following only when parts arrive jumped a line at a time.
    LaunchedEffect(live, following, chat.id) {
        if (!live || !following || chat.id.isEmpty()) return@LaunchedEffect
        while (true) withFrameNanos { if (scroll.canScrollForward) scroll.dispatchRawDelta(100_000f) }
    }
    val idle = !model.busy && !model.streaming && !chat.running
    val lastUserLocal = remember(chat.messages) { chat.messages.indexOfLast { it.role == "user" } }
    val lastUser = if (lastUserLocal >= 0) chat.messageOffset + lastUserLocal else -1
    val canReplay = !chat.isRegent && idle && (chat.model != null || chat.models.isNotEmpty()) && lastUser >= 0 && model.device?.permissions?.send == true && model.device?.permissions?.manageChats == true
    LazyColumn(Modifier.weight(1f).fillMaxWidth().graphicsLayer {
        alpha = if (loadingHistory) 1f else historyAlpha.value
    }.pointerInput(Unit) {
        detectTapGestures(onTap = { keyboard?.hide(); focus.clearFocus() })
    }, state = scroll, contentPadding = PaddingValues(16.dp),
        // Short conversations sit at the bottom, as they did when the list was reversed.
        verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceLarge.dp, if (chat.id.isEmpty()) Alignment.Top else Alignment.Bottom)) {
        if (chat.id.isEmpty()) item { StartPage(model, chat, expanded) }
        if (loadingHistory) item(key = "loading-history") {
            HistoryLoadingIndicator()
        }
        if (chat.hasOlderMessages && !loadingHistory) item(key = "older-messages") {
            Box(Modifier.fillMaxWidth().padding(vertical = 4.dp), contentAlignment = Alignment.Center) {
                if (model.loadingOlderMessages) {
                    CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                } else {
                    SuzentTextButton(onClick = model::loadOlderMessages) {
                        Text(stringResource(R.string.load_earlier_messages), fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
        if (!loadingHistory && chat.isRegent && messages.isEmpty() && !model.streaming) item {
            RegentGreeting(onQuickPrompt = if (model.device?.permissions?.send == true) ({ prompt -> model.sendPrompt(prompt) }) else null)
        }
        chat.forkedFromId?.let { source -> item(key = "fork-origin") { ForkOrigin(chat.forkedFromTitle.orEmpty()) {
            model.open(model.chats.firstOrNull { it.id == source } ?: Chat(source, chat.forkedFromTitle.orEmpty(), false, emptyList()))
        } } }
        val lastAssistantIndex = messages.indexOfLast { it.role == "assistant" }
        itemsIndexed(messages, key = { _, message -> "m-${message.messageIndex}" }) { index, message ->
            val newest = index == messages.lastIndex
            CompositionLocalProvider(LocalRailScope provides railScope(chat.id, "m${message.messageIndex}")) {
            // Its own layer: when the keyboard slides the list, a message moves without re-recording its content.
            Box(Modifier.graphicsLayer().drawWithContent { drawContent(); if (newest) SwitchTest.frame(chat.id, false) }) {
            MessageView(message, regent = chat.isRegent, isLatest = newest && !model.streaming && model.liveParts.isEmpty(),
                showRegentHeader = chat.isRegent && !live && index == lastAssistantIndex,
                fallbackModel = chat.model,
                canRetry = canReplay && (message.messageIndex == lastUser || (newest && message.role == "assistant")),
                canEdit = canReplay && message.role == "user" && message.messageIndex == lastUser,
                canFork = !chat.isRegent && idle && message.role == "assistant" && model.device?.permissions?.createChats == true,
                onAction = { action, text -> model.messageAction(message, action, text) },
                onOpenChat = if (chat.isRegent) onOpenFromRegent else null,
                foldOnAppear = handoff.foldIndex >= 0 && index == lastAssistantIndex)
            }
            }
        }
        if (brief != null) item(key = "regent-brief") {
            RegentDailyBrief(brief, folded = false, enabled = !model.busy, open = onOpenFromRegent)
        }
        suggested?.todo?.let { todo ->
            item(key = "todo:${todo.id}") {
                RegentTodoCard(model, suggested, Modifier.padding(bottom = 8.dp), edit = { regentEdit = it })
            }
        }
        if (live) item(key = "live") {
            // Each new line grows the turn over a moment instead of in one frame, so the bot under the text
            // glides down (and the followed end glides up) rather than dropping a line at a time.
            Column(Modifier.drawWithContent { drawContent(); SwitchTest.frame(chat.id, true) }.then(if (android.animation.ValueAnimator.areAnimatorsEnabled())
                Modifier.animateContentSize(tween(220, easing = FastOutSlowInEasing)) else Modifier),
                verticalArrangement = Arrangement.spacedBy(10.dp)) {
                CompositionLocalProvider(LocalRailScope provides railScope(chat.id, "live$streamGeneration")) {
                val isUserTurn = messages.lastOrNull()?.role == "user"
                val turnSources = (continued?.citationSources.orEmpty() + model.liveCitationSources).distinctBy { it.id }
                val liveTurn = @Composable {
                    ActivityTurn(if (chat.isRegent) regentDisplayParts(liveParts, model.streaming || handoffHolding, suppressQuietPrefix = !isUserTurn) else turnParts,
                        live = model.streaming || handoffHolding, regent = chat.isRegent, citationSources = turnSources)
                }
                continued?.triggers?.takeIf { it.isNotEmpty() }?.let { TriggerReferenceView(it, turnSources) }
                if (chat.isRegent) RegentReplyRow(live = model.streaming || handoffHolding, showHeader = true, content = liveTurn) else liveTurn()
                }
            }
        }
    }
    // Not scrolled as a whole: each card scrolls its own details so its choices never leave the screen.
    if (model.pendingApprovals.isNotEmpty()) Box(Modifier.fillMaxWidth().maxHeightFraction(.5f)
        .padding(horizontal = 12.dp).padding(top = 8.dp)) { ApprovalCards(model) }
    if (!tasksOpen || !chat.isRegent) SuzentErrorHost(model)
    // A light pill, so the conversation above stays the focus; the round send button sits concentric in its end.
    // A new chat's box is roomier, still one line: the page has nothing else to read. Its contents sit a
    // uniform inset from the edge, so the plus and the send button are concentric with its rounded ends.
    val inset = if (chat.id.isEmpty()) 10.dp else 4.dp
    val canDictate = !model.voice.active && !model.busy && model.device?.permissions?.send == true
    val fieldFocus = remember { androidx.compose.ui.focus.FocusRequester() }
    val holdField = canDictate && (dictation.current?.field ?: (!expanded && model.draft.isEmpty() && !attachmentsExpanded))
    var focusAfterDictation by remember(chat.id) { mutableStateOf(false) }
    LaunchedEffect(focusAfterDictation) {
        if (focusAfterDictation) {
            fieldFocus.requestFocus()
            keyboard?.show()
            focusAfterDictation = false
        }
    }
    val finishDictation: (String, Boolean) -> Unit = { text, send ->
        if (model.selected?.id == chat.id) {
            if (send && !model.streaming && !chat.running && (chat.id.isNotEmpty() || model.device?.permissions?.createChats == true)) {
                model.sendPrompt(text)
            } else {
                model.draft = appendDictation(model.draft, text)
                focusAfterDictation = true
            }
        }
    }
    val actionWidth = (if (composerAction(model, chat) == ComposerAction.REDIRECT) 88.dp else 44.dp) +
        (if (canDictate && !holdField) 44.dp else 0.dp)
    val composerShape = androidx.compose.foundation.shape.RoundedCornerShape(22.dp + inset)
    Box(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp)) {
    // Each part that comes and goes animates its own height; sizing the whole panel as well chased the
    // keyboard frame by frame and stuttered.
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface, composerShape)
        .border(1.dp, suzentLine, composerShape)
        .padding(inset), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        QueuedMessages(model)
        AnimatedVisibility(model.voice.active, enter = expandVertically(composerMotion()) + fadeIn(), exit = shrinkVertically(composerMotion()) + fadeOut()) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            VoiceCubeView(model.voice.animationState, model.voice.working, model.voice.micLevel, Modifier.fillMaxWidth().height(112.dp))
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(stringResource(model.voice.status), fontSize = 14.sp)
                if (model.voice.transcript.isNotEmpty()) Text(model.voice.transcript, fontSize = 14.sp, maxLines = 3, overflow = TextOverflow.Ellipsis)
            }

            }
        }
        }
        PendingAttachmentStrip(model)
        if (canDictate) DictationHint(dictation)
        // The two rows share a column with no spacing: the gap above the second row is inside it and closes with it,
        // so a closed composer is exactly one 44dp row and the send button sits centred on it.
        Column {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        if (model.attachmentsSupported && model.device?.permissions?.send == true)
            SuzentIconButton(onClick = {
                attachmentsExpanded = !attachmentsExpanded
                if (attachmentsExpanded) { focus.clearFocus(); keyboard?.hide() }
            }, label = stringResource(R.string.attach), enabled = !model.busy && !dictation.active && model.attachments.size < MAX_ATTACHMENTS) {
                // The plus turns into a close mark while the tray is open.
                val turn by animateFloatAsState(if (attachmentsExpanded) 45f else 0f, composerMotion(), label = "attach turn")
                Icon(painterResource(R.drawable.ic_attach), null, Modifier.graphicsLayer { rotationZ = turn },
                    tint = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        Box(Modifier.weight(1f), contentAlignment = Alignment.CenterStart) {
            BasicTextField(value = model.draft, onValueChange = { if (!dictation.active) model.draft = it },
                readOnly = dictation.active, enabled = !model.busy,
                // One line is exactly 44dp, the height of the buttons beside it, so the send button lines up with it.
                modifier = Modifier.fillMaxWidth().focusRequester(fieldFocus).padding(horizontal = 4.dp, vertical = 10.dp).heightIn(min = 24.dp), minLines = 1, maxLines = if (expanded || dictation.active) 6 else 1,
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Default),
                textStyle = MaterialTheme.typography.bodyMedium.copy(fontSize = PresentationTokens.typeChat.sp, color = MaterialTheme.colorScheme.onSurface),
                cursorBrush = androidx.compose.ui.graphics.SolidColor(MaterialTheme.colorScheme.onSurface),
                decorationBox = { inner -> Box(Modifier.heightIn(min = 24.dp), contentAlignment = Alignment.CenterStart) { if (!holdField && model.draft.isEmpty()) Text(stringResource(R.string.message), fontSize = PresentationTokens.typeChat.sp, color = MaterialTheme.colorScheme.onSurfaceVariant); inner() } })
            if (holdField) DictationButton(dictation, onTap = {
                fieldFocus.requestFocus()
                keyboard?.show()
            }, onResult = finishDictation)
        }
        if (!expanded) Spacer(Modifier.width(actionWidth))
        }
        // Opens exactly as far as the keyboard has: one motion with the keyboard instead of a second animation of its own.
        Row(Modifier.fillMaxWidth().keyboardReveal().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            // Inset so the label clears the pill's rounded corner.
            Box(Modifier.weight(1f).padding(start = 6.dp)) {
                SuzentTextButton(onClick = { modelsExpanded = true; focus.clearFocus(); keyboard?.hide() },
                    enabled = !model.busy && !model.streaming && (chat.model != null || chat.models.isNotEmpty()) && model.device?.permissions?.send == true) {
                    Text(model.selectedModel ?: chat.model ?: chat.acpAgent ?: stringResource(R.string.desktop_model),
                        modifier = Modifier.weight(1f, fill = false), maxLines = 1, overflow = TextOverflow.MiddleEllipsis,
                        fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Icon(painterResource(R.drawable.ic_chevron_down), contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(start = 4.dp).size(14.dp))
                }

            }
            Spacer(Modifier.width(actionWidth).height(44.dp))
        }
        }
    }
    // Keep the mic mounted as the keyboard moves so an active press isn't interrupted.
    Row(Modifier.align(Alignment.BottomEnd).padding(inset).width(actionWidth),
        verticalAlignment = Alignment.CenterVertically) {
        if (canDictate && !holdField) DictationButton(dictation, onResult = finishDictation)
        if (!dictation.active) SendAction(model, chat, startVoice)
    }
    }
    }
    // A bottom sheet like the chat info: it covers the conversation instead of pushing it up.
    AttachmentPanel(model, open = attachmentsExpanded, close = { attachmentsExpanded = false })
    }
    LaunchedEffect(modelsExpanded) {
        if (modelsExpanded) model.loadModelCatalog()
    }
    if (modelsExpanded) SuzentSelectionPanel(
        title = stringResource(R.string.choose_model),
        options = listOf("" to stringResource(R.string.conversation_default)) + (model.modelCatalog?.models ?: chat.models).distinct().sorted().map { it to it },
        selected = model.selectedModel.orEmpty(), dismiss = { modelsExpanded = false },
        modelPicker = true, defaultModel = chat.model,
        starredModels = model.modelCatalog?.starredModels ?: emptySet(), canManageModels = model.modelCatalog?.canManage ?: false,
        modelsBusy = model.modelCatalogBusy, modelsError = model.modelCatalogError,
        refreshModels = { model.loadModelCatalog(refresh = model.modelCatalog != null) },
        toggleStar = { model.loadModelCatalog(toggling = it) }
    ) { model.selectModel(it.ifEmpty { null }); modelsExpanded = false }

}
}

/** Desktop's "Continued from" marker: this conversation was branched from another one. */
@Composable
private fun ForkOrigin(title: String, open: () -> Unit) {
    SuzentTextButton(onClick = open, contentPadding = PaddingValues(vertical = 6.dp)) {
        Icon(painterResource(R.drawable.ic_tool_arrow_down_on_square), contentDescription = null, modifier = Modifier.size(14.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.width(6.dp))
        Text(if (title.isBlank()) stringResource(R.string.forked_from_untitled) else stringResource(R.string.forked_from, title),
            fontSize = PresentationTokens.typeMeta.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
private fun HistoryLoadingIndicator() {
    var visible by remember { mutableStateOf(false) }
    val motion = android.animation.ValueAnimator.areAnimatorsEnabled()
    LaunchedEffect(Unit) {
        kotlinx.coroutines.delay(180)
        visible = true
    }
    AnimatedVisibility(visible, enter = if (motion) fadeIn(tween(180)) else fadeIn(snap()), exit = fadeOut(snap())) {
        Column(Modifier.fillMaxWidth().heightIn(min = 68.dp).padding(vertical = 4.dp).semantics {
            progressBarRangeInfo = ProgressBarRangeInfo.Indeterminate
        }, verticalArrangement = Arrangement.spacedBy(10.dp)) {
            listOf(0.72f, 0.94f, 0.48f).forEach { fraction ->
                Box(Modifier.fillMaxWidth(fraction).height(12.dp).background(suzentLine,
                    androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.badge)))
            }
        }
    }
}

/**
 * Shows the child as far as the keyboard has risen toward where it is heading (0 hidden, 1 fully open), so the
 * child grows and fades with the keyboard frame by frame. The insets are read during layout and placement, so the
 * keyboard's motion relayouts this row without recomposing anything.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Modifier.keyboardReveal(): Modifier {
    val ime = WindowInsets.ime
    val target = WindowInsets.imeAnimationTarget
    val source = WindowInsets.imeAnimationSource
    return clipToBounds().layout { measurable, constraints ->
        val full = maxOf(target.getBottom(this), source.getBottom(this))
        val shown = if (full > 0) (ime.getBottom(this).toFloat() / full).coerceIn(0f, 1f) else 0f
        val placeable = measurable.measure(constraints)
        layout(placeable.width, (placeable.height * shown).roundToInt()) {
            placeable.placeWithLayer(0, 0) { alpha = shown }
        }
    }
}

/** Caps a child at a fraction of the height it is offered, read at layout time so it never recomposes on resize. */
private fun Modifier.maxHeightFraction(fraction: Float) = this.layout { measurable, constraints ->
    val cap = if (constraints.hasBoundedHeight) (constraints.maxHeight * fraction).toInt() else constraints.maxHeight
    val placeable = measurable.measure(constraints.copy(maxHeight = cap.coerceAtLeast(constraints.minHeight)))
    layout(placeable.width, placeable.height) { placeable.place(0, 0) }
}

/** The keyboard's own pace (about 250ms, decelerating), so the composer grows and shrinks alongside it. */
private fun <T> composerMotion() = tween<T>(250, easing = androidx.compose.animation.core.FastOutSlowInEasing)

private fun composerAction(model: MobileModel, chat: Chat) = ComposerAction.resolve(model.draft.isNotBlank() || model.attachments.isNotEmpty(),
    model.busy, model.streaming || chat.running, model.voice.active, model.voice.animationState == "connecting",
    canRedirect = model.draft.isNotBlank() && model.redirectSupported)

@Composable
private fun SendAction(model: MobileModel, chat: Chat, startVoice: () -> Unit) {
    val action = composerAction(model, chat)
    val queued = model.queued
    LaunchedEffect(chat.id, queued, model.busy, model.streaming, chat.running, model.pendingApprovals.isEmpty(), model.approvalBusy) {
        model.releaseQueued()
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        // Redirect is the main action mid-turn, as Enter is on desktop; waiting for the turn to end sits beside it.
        if (action == ComposerAction.REDIRECT) ComposerButton(ComposerAction.QUEUE, model, chat, startVoice)
        ComposerButton(action, model, chat, startVoice)
    }
}

@Composable
private fun ComposerButton(action: ComposerAction, model: MobileModel, chat: Chat, startVoice: () -> Unit) {
    val view = LocalView.current
    val context = androidx.compose.ui.platform.LocalContext.current
    val loading = action == ComposerAction.LOADING || (action == ComposerAction.STOP && model.stopInFlight)
    val label = stringResource(when (action) {
        ComposerAction.VOICE -> R.string.voice_start
        ComposerAction.SEND -> R.string.send
        ComposerAction.CONNECTING -> R.string.voice_cancel_connection
        ComposerAction.HANG_UP -> R.string.voice_end
        ComposerAction.STOP -> if (model.stopInFlight) R.string.composer_stopping else R.string.stop
        ComposerAction.LOADING -> R.string.composer_processing
        ComposerAction.QUEUE -> R.string.composer_queue
        ComposerAction.REDIRECT -> R.string.composer_redirect
    })
    Box(Modifier.size(44.dp).clickable(enabled = !loading, role = Role.Button, onClickLabel = label) {
        when (action) {
            ComposerAction.STOP -> if (model.device?.permissions?.stop == true) model.stop()
                else model.error = context.getString(R.string.composer_grant_required)
            ComposerAction.HANG_UP, ComposerAction.CONNECTING -> model.voice.stop()
            ComposerAction.VOICE -> startVoice()
            ComposerAction.SEND -> when {
                model.device?.permissions?.send != true -> model.error = context.getString(R.string.composer_grant_required)
                chat.id.isEmpty() && model.device?.permissions?.createChats != true -> model.error = context.getString(R.string.composer_create_required)
                else -> { view.suzentHaptic(SuzentHaptic.Light); model.send() }
            }
            ComposerAction.QUEUE, ComposerAction.REDIRECT -> when {
                model.device?.permissions?.send != true -> model.error = context.getString(R.string.composer_grant_required)
                else -> { view.suzentHaptic(SuzentHaptic.Light); if (action == ComposerAction.QUEUE) model.queue() else model.redirect() }
            }
            ComposerAction.LOADING -> Unit
        }
    }.semantics { contentDescription = label }, contentAlignment = Alignment.Center) {
        val fill = when (action) {
            ComposerAction.STOP, ComposerAction.HANG_UP -> Color(PresentationTokens.danger)
            ComposerAction.REDIRECT -> Color(PresentationTokens.yellow)
            ComposerAction.QUEUE -> MaterialTheme.colorScheme.surface
            else -> MaterialTheme.colorScheme.primary
        }
        val tint = when (action) {
            ComposerAction.REDIRECT -> Color.Black
            ComposerAction.QUEUE -> MaterialTheme.colorScheme.onSurface
            else -> MaterialTheme.colorScheme.onPrimary
        }
        // Round, concentric with the pill around it; only the pale queue button needs a line to stand out.
        val shape = androidx.compose.foundation.shape.CircleShape
        Box(Modifier.size(36.dp).background(fill, shape)
            .then(if (action == ComposerAction.QUEUE) Modifier.border(1.dp, suzentLine, shape) else Modifier), contentAlignment = Alignment.Center) {
            if (loading || action == ComposerAction.CONNECTING) CircularProgressIndicator(Modifier.size(18.dp), color = tint, strokeWidth = 2.dp)
            else Icon(painterResource(when (action) {
                ComposerAction.STOP -> R.drawable.ic_stop
                ComposerAction.HANG_UP -> R.drawable.ic_hang_up
                ComposerAction.VOICE -> R.drawable.ic_voice
                ComposerAction.QUEUE -> R.drawable.ic_queue_add
                ComposerAction.REDIRECT -> R.drawable.ic_redirect
                else -> R.drawable.ic_send
            }), contentDescription = null, tint = tint, modifier = Modifier.size(20.dp))
        }
    }
}

@Composable
private fun StartPage(model: MobileModel, chat: Chat, keyboardVisible: Boolean) {
    var projectsExpanded by remember { mutableStateOf(false) }
    var hour by remember { mutableIntStateOf(java.time.LocalTime.now().hour) }
    LaunchedEffect(Unit) { while (true) { hour = java.time.LocalTime.now().hour; kotlinx.coroutines.delay(60000) } }
    val greeting = when { hour < 5 -> R.string.greeting_night; hour < 12 -> R.string.greeting_morning; hour < 17 -> R.string.greeting_build; hour < 21 -> R.string.greeting_evening; else -> R.string.greeting_bed }
    // One size whether or not the keyboard is up: engaging lifts the cube and brings in its orbits, as on desktop.
    // With the keyboard up only the gaps tighten, leaving room above for the orbits.
    val gap by animateDpAsState(if (keyboardVisible) 10.dp else 20.dp, tween(300), label = "startGap")
    val top by animateDpAsState(if (keyboardVisible) 20.dp else 32.dp, tween(300), label = "startTop")
    Column(Modifier.fillMaxWidth().padding(horizontal = 8.dp).padding(top = top, bottom = 12.dp),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(gap)) {
        GreetingCube(engaged = keyboardVisible, modifier = Modifier.size(160.dp))
        Text(stringResource(greeting).uppercase(java.util.Locale.getDefault()), fontSize = 30.sp, lineHeight = 36.sp, fontWeight = FontWeight.Black,
            textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        Box {
            SuzentSelectionTrigger(chat.projectName ?: stringResource(R.string.default_project),
                { projectsExpanded = true }, enabled = !model.busy && model.projects.isNotEmpty(), prefix = stringResource(R.string.creating_in))
            if (projectsExpanded) SuzentSelectionPanel(
                title = stringResource(R.string.creating_in), options = model.projects.map { it.id to it.name },
                selected = chat.projectId.orEmpty(), dismiss = { projectsExpanded = false }
            ) { id ->
                model.selected = model.selected?.copy(projectId = id, projectName = model.projects.first { it.id == id }.name)
                projectsExpanded = false
            }
        }
        if (model.isDemo) model.demoPrompts.forEach { prompt ->
            SuzentAction(prompt, { model.draft = prompt; model.send() }, enabled = !model.busy && !model.streaming)
        }
    }
}

@Composable
private fun SidebarSectionHeading(label: String, count: Int? = null, start: Dp = 12.dp) {
    // Desktop section headings: 10px extrabold uppercase, 0.16em tracking, muted.
    Row(Modifier.fillMaxWidth().padding(start = start, top = 12.dp, bottom = 6.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Text(label.uppercase(java.util.Locale.getDefault()), fontWeight = FontWeight.ExtraBold,
            fontSize = 11.5.sp, letterSpacing = 1.6.sp,
            color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
        if (count != null) Text(count.toString(), fontWeight = FontWeight.Bold,
            fontSize = 11.5.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

private enum class HomeListMode(val label: Int) {
    RECENT(R.string.recent_chats),
    PROJECTS(R.string.sidebar_projects)
}

@Composable
private fun HomeListPicker(selection: HomeListMode, select: (HomeListMode) -> Unit, modifier: Modifier = Modifier) =
    SuzentTextTabs(HomeListMode.entries, selection, select, { stringResource(it.label) }, modifier)

/** Phone home: one page per tab above a bottom bar. A pushed conversation covers the bar entirely. */
@Composable
private fun TabHome(tab: HomeTab, select: (HomeTab) -> Unit, unread: Int = 0, page: @Composable (HomeTab) -> Unit) {
    // The keyboard covers the bar anyway; dropping it keeps the page's own ime padding exact. The target state,
    // not the animated height, so this recomposes once per keyboard change rather than every frame.
    @OptIn(ExperimentalLayoutApi::class) val keyboardVisible = WindowInsets.isImeVisible
    Column(Modifier.fillMaxSize()) {
        // The new page slides a short way in from the side of the tab you tapped. With animations off in
        // system settings, the switch is instant.
        val motion = ValueAnimator.areAnimatorsEnabled()
        val shift = with(LocalDensity.current) { 24.dp.roundToPx() }
        AnimatedContent(tab, Modifier.weight(1f).fillMaxWidth().clipToBounds(), transitionSpec = {
            val forward = targetState.ordinal >= initialState.ordinal
            if (motion) slideInHorizontally(tween(200, easing = FastOutSlowInEasing)) { if (forward) shift else -shift } togetherWith
                ExitTransition.None
            else EnterTransition.None togetherWith ExitTransition.None
        }, label = "home tab") {
            // An exit spec still leaves the old page drawn for the length of the slide, under the new one,
            // so hide it as soon as it starts leaving.
            Box(Modifier.fillMaxSize().graphicsLayer { alpha = if (transition.targetState == EnterExitState.PostExit) 0f else 1f }) { page(it) }
        }
        if (!keyboardVisible) HomeTabBar(tab, select, unread)
    }
}

@Composable
internal fun TabTitle(title: String, model: MobileModel? = null, subtleDivider: Boolean = false, actions: @Composable BoxScope.() -> Unit = {}) {
    Box(Modifier.fillMaxWidth().heightIn(min = 52.dp)) {
        Column(Modifier.align(Alignment.Center).padding(horizontal = 56.dp, vertical = 8.dp), horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center) {
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, maxLines = 1)
            model?.let { ActiveDesktopLabel(it) }
        }
        actions()
    }
    HorizontalDivider(thickness = if (subtleDivider) 1.dp else PresentationTokens.borderWidth.dp,
        color = if (subtleDivider) suzentLine else MaterialTheme.colorScheme.outline)
}

/** The chat list's desktop button: names the computer in use, and opens the picker to move to another one. */
@Composable
private fun DesktopSwitcher(model: MobileModel, modifier: Modifier = Modifier) {
    if (model.isDemo) return
    var picking by remember { mutableStateOf(false) }
    var scanner by remember { mutableStateOf(false) }
    val desktop = model.desktops.active ?: return
    val target = model.checkingDesktop?.let(model.desktops::desktop)
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    val shape = androidx.compose.foundation.shape.RoundedCornerShape(MobileRadius.control)
    Row(modifier.padding(vertical = 4.dp).clip(shape).background(MaterialTheme.colorScheme.surface)
        .border(1.dp, MaterialTheme.colorScheme.outlineVariant, shape)
        .clickable(enabled = target == null, role = Role.Button, onClickLabel = stringResource(R.string.switch_desktop)) { picking = true }
        .heightIn(min = 44.dp).padding(horizontal = 14.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (target != null) CircularProgressIndicator(Modifier.size(18.dp), color = muted, strokeWidth = 2.dp)
        else Icon(painterResource(R.drawable.ic_desktop), contentDescription = null, tint = muted, modifier = Modifier.size(18.dp))
        Text(if (target != null) stringResource(R.string.switching_to_desktop, target.name) else desktop.name,
            Modifier.weight(1f, fill = false), fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.Medium,
            color = MaterialTheme.colorScheme.onSurface, maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (target == null) {
            if (model.connectionStalled) Text("· " + stringResource(R.string.connection_retrying),
                fontSize = PresentationTokens.typeLabel.sp, color = muted, maxLines = 1)
            Icon(painterResource(R.drawable.ic_chevron_down), contentDescription = null, tint = muted, modifier = Modifier.size(16.dp))
        }
    }
    if (picking) DesktopPickerSheet(model, dismiss = { picking = false },
        pair = { picking = false; model.error = null; model.beginPairing(repairActive = false); scanner = true })
    if (scanner) PairingScanner(model) { scanner = false }
}

@Composable
internal fun ActiveDesktopLabel(model: MobileModel, modifier: Modifier = Modifier) {
    val desktop = model.desktops.active ?: return
    if (model.isDemo) return
    Row(modifier.semantics(mergeDescendants = true) {}, verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Icon(painterResource(R.drawable.ic_desktop), contentDescription = null, modifier = Modifier.size(14.dp),
            tint = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(desktop.name, Modifier.weight(1f, fill = false), fontSize = PresentationTokens.typeLabel.sp,
            color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (model.connectionStalled) {
            Text("· " + stringResource(R.string.connection_retrying), fontSize = PresentationTokens.typeLabel.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun InboxTasks(model: MobileModel, open: (Chat) -> Unit) {
    var expandedAgents by remember { mutableStateOf(setOf<String>()) }
    fun toggleAgents(id: String) { expandedAgents = if (id in expandedAgents) expandedAgents - id else expandedAgents + id }
    val groups = scheduledSidebarGroups(model.chats, model.scheduledTasks, "", expandedAgents, boardStatuses = sidebarBoardStatuses(model.board))
    val scope = rememberCoroutineScope()
    var refreshing by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize()) {
        PullToRefreshBox(isRefreshing = refreshing, modifier = Modifier.weight(1f).fillMaxWidth(), onRefresh = {
            refreshing = true
            scope.launch { try { model.refresh().join() } finally { refreshing = false } }
        }) {
            LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), contentPadding = PaddingValues(vertical = 12.dp)) {
                if (groups.isEmpty()) item(key = "empty") {
                    SuzentEmptyState(stringResource(R.string.tasks_empty), R.drawable.ic_clock)
                }
                items(groups, key = { it.id }) { group ->
                    Column {
                        val task = group.task
                        val root = group.root
                        val rootExpanded = root?.isExpanded ?: (task?.chatId in expandedAgents)
                        if (task != null) ScheduledTaskRow(task, model, false, root?.childCount ?: 0, root?.hasForkDescendant ?: false, rootExpanded,
                            { task.chatId?.let(::toggleAgents) }) {
                            task.chatId?.let { id -> open(model.chats.firstOrNull { it.id == id } ?: Chat(id, task.name, task.running, emptyList())) }
                        }
                        else if (root != null) SidebarEntry(root, false, model, open, root.isExpanded) { toggleAgents(root.chat.id) }
                        group.children.forEach { entry -> SidebarEntry(entry, false, model, open, entry.isExpanded) { toggleAgents(entry.chat.id) } }
                    }
                }
            }
        }
    }
}

@Composable
private fun DesktopsView(model: MobileModel, back: () -> Unit, openDesktopSettings: () -> Unit) {
    var selectedDevice by rememberSaveable { mutableStateOf<String?>(null) }
    var scanner by remember { mutableStateOf(false) }
    if (scanner) PairingScanner(model) { scanner = false }
    var forgetting by remember { mutableStateOf<SavedDesktop?>(null) }
    forgetting?.let { desktop ->
        SuzentConfirmDialog(stringResource(R.string.forget_desktop_title, desktop.name), stringResource(R.string.forget_warning),
            stringResource(R.string.forget_desktop), onConfirm = { model.forgetDesktop(desktop.id) }, dismiss = { forgetting = null },
            destructive = true, enabled = !model.busy)
    }
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        SettingsSubpageHeader(stringResource(if (model.identity == null) R.string.desktops else R.string.identity), back)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            Column(Modifier.padding(PresentationTokens.spacePage.dp), verticalArrangement = Arrangement.spacedBy(PresentationTokens.spaceSmall.dp)) {
                val identity = model.identity
                if (identity == null) {
                    DesktopListLabel(stringResource(R.string.paired_desktops), Modifier.padding(bottom = 4.dp))
                    model.desktops.desktops.forEach { desktop -> key(desktop.id) { DesktopRow(model, desktop) { forgetting = desktop } } }
                } else {
                    // With an identity this is the identity page: the user's computers, their phones,
                    // then desktops this phone reaches through someone else's setup.
                    val activeKey = model.desktops.active?.takeIf { model.connected }?.let { model.desktopKey(it.id) }
                    // The paired computer reports whether it can reach the computers this phone hasn't paired with.
                    val presence = identity.devices.mapNotNull { device ->
                        model.computerFor(device)?.let { device.key to if (it.online) DevicePresence.ONLINE else DevicePresence.OFFLINE }
                    }.toMap() + activeKey?.let { identity.device(it) }?.let { mapOf(it.key to DevicePresence.ONLINE) }.orEmpty()
                    val select: (String?) -> Unit = { selectedDevice = it }
                    val tap: (IdentityRoster.Device) -> Unit = { device -> selectedDevice = if (selectedDevice == device.key) null else device.key }
                    val thisDesktop = stringResource(R.string.this_desktop)
                    val connecting = stringResource(R.string.computer_connecting)
                    IdentityHeader(identity, model.phoneKey, selectedDevice, select, presence) { device ->
                        val desktop = model.desktops.desktops.firstOrNull { saved -> model.desktopKey(saved.id)?.let { identity.device(it) } == device }
                        val computer = model.computerFor(device)
                        when {
                            desktop == null && computer != null && model.connectingComputer == device.key ->
                                DeviceCardAction(connecting, R.drawable.ic_desktop, enabled = false) {}
                            desktop == null && computer != null && computer.online ->
                                DeviceCardAction(stringResource(R.string.connect_to_computer, computer.name), R.drawable.ic_desktop) { model.connectComputer(device) }
                            desktop == null -> null
                            desktop.id == model.desktops.activeId -> DeviceCardAction(thisDesktop, R.drawable.ic_desktop, perform = openDesktopSettings)
                            else -> DeviceCardAction(stringResource(R.string.switch_to_desktop, desktop.name), R.drawable.ic_desktop) { model.switchDesktop(desktop.id) }
                        }
                    }
                    val (mine, others) = model.desktops.desktops.partition(model::isInIdentity)
                    val elsewhere = model.identityComputersElsewhere
                    val phones = identity.devices.filter { it.isPhone }
                    if (mine.isNotEmpty() || elsewhere.isNotEmpty()) {
                        DesktopListLabel(stringResource(R.string.identity_computers), Modifier.padding(bottom = 4.dp))
                        mine.forEach { desktop ->
                            val selected = selectedDevice != null && model.desktopKey(desktop.id)?.let { identity.device(it) }?.key == selectedDevice
                            key(desktop.id) {
                                Box(if (selected) Modifier.identitySelectionOutline(true) else Modifier) { DesktopRow(model, desktop) { forgetting = desktop } }
                            }
                        }
                        elsewhere.forEach { device ->
                            val computer = model.computerFor(device)
                            val detail = stringResource(when {
                                computer == null -> R.string.identity_not_paired_here
                                model.connectingComputer == device.key -> R.string.computer_connecting
                                computer.online -> R.string.computer_can_connect
                                else -> R.string.computer_offline_unpaired
                            })
                            key(device.key) {
                                IdentityDeviceRow(device, mine = false, detail = detail, dimmed = computer?.online != true,
                                    selected = selectedDevice == device.key) { tap(device) }
                            }
                        }
                    }
                    if (phones.isNotEmpty()) {
                        DesktopListLabel(stringResource(R.string.identity_phones), Modifier.padding(top = PresentationTokens.spaceMedium.dp, bottom = 4.dp))
                        phones.forEach { device ->
                            key(device.key) { IdentityDeviceRow(device, mine = device == model.identityPhone, selected = selectedDevice == device.key) { tap(device) } }
                        }
                    }
                    if (others.isNotEmpty()) {
                        DesktopListLabel(stringResource(R.string.other_desktops), Modifier.padding(top = PresentationTokens.spaceMedium.dp, bottom = 4.dp))
                        others.forEach { desktop -> key(desktop.id) { DesktopRow(model, desktop) { forgetting = desktop } } }
                    }
                }
                Box(Modifier.padding(top = PresentationTokens.spaceSmall.dp)) {
                    SuzentAction(stringResource(R.string.pair_another_desktop), { model.error = null; model.beginPairing(repairActive = false); scanner = true },
                        enabled = !model.busy && !model.streaming)
                }
            }
            SettingsFooter(stringResource(if (model.identity == null) R.string.desktops_footer else R.string.identity_desktops_footer))
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DesktopRow(model: MobileModel, desktop: SavedDesktop, forget: () -> Unit) {
    val view = LocalView.current
    val active = desktop.id == model.desktops.activeId
    val checking = model.checkingDesktop == desktop.id
    val forgetLabel = stringResource(R.string.forget_desktop)
    val latestForget by rememberUpdatedState(forget)
    // The swipe only asks; the dialog does the forgetting, so the row always springs back.
    SuzentSwipeRow(enableLeading = false, enableTrailing = !model.streaming,
        leadingColor = Color.Transparent, trailingColor = MaterialTheme.colorScheme.error,
        onLeading = {}, onTrailing = { view.suzentHaptic(SuzentHaptic.Reject); latestForget() },
        leading = {},
        trailing = {
            Text(forgetLabel, color = MaterialTheme.colorScheme.onError, fontWeight = FontWeight.SemiBold)
        }) {
        DesktopCard(desktop, active, checking, enabled = !active && model.checkingDesktop == null && !model.streaming,
            connected = active && model.connected,
            onClick = { model.switchDesktop(desktop.id) },
            modifier = Modifier.semantics { customActions = listOf(CustomAccessibilityAction(forgetLabel) { latestForget(); true }) },
            onClickLabel = if (active) null else stringResource(R.string.switch_to_desktop, desktop.name))
    }
}
