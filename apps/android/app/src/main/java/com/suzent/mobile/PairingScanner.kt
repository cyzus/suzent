package com.suzent.mobile

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import android.Manifest
import android.content.pm.PackageManager
import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.zxing.BarcodeFormat
import com.journeyapps.barcodescanner.BarcodeCallback
import com.journeyapps.barcodescanner.BarcodeResult
import com.journeyapps.barcodescanner.BarcodeView
import com.journeyapps.barcodescanner.DefaultDecoderFactory
import androidx.compose.foundation.clickable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.text.style.TextAlign

/**
 * Scans with the embedded ZXing camera, so pairing works without Google Play services and no scanner
 * SDK sends data off the device. The result goes through [MobileModel.stageInvitation], and the
 * dialog shows progress and the confirmation step.
 */
@Composable
fun PairingScanner(model: MobileModel, close: () -> Unit) {
    val context = LocalContext.current
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    var paste by remember { mutableStateOf(false) }
    var torch by remember { mutableStateOf(false) }
    var cameraFailed by remember { mutableStateOf(false) }
    var foreground by remember { mutableStateOf(lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) }
    val preview = remember { BarcodeView(context).apply {
        decoderFactory = DefaultDecoderFactory(listOf(BarcodeFormat.QR_CODE))
    } }
    var allowed by remember { mutableStateOf(context.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed = it }
    LaunchedEffect(Unit) { if (!allowed) permission.launch(Manifest.permission.CAMERA) }
    val found = model.pairingInvitation != null || model.awaitingDesktop
    val active = !found && !model.busy && model.error == null && !paste && foreground
    val latestActive by rememberUpdatedState(active)
    val reset = { model.cancelPairing(); model.error = null }
    DisposableEffect(preview, lifecycle, allowed) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                foreground = true
                if (allowed) try { preview.resume() } catch (_: Exception) { cameraFailed = true }
            }
            if (event == Lifecycle.Event.ON_PAUSE) { foreground = false; torch = false; preview.pause() }
        }
        preview.addStateListener(object : com.journeyapps.barcodescanner.CameraPreview.StateListener {
            override fun previewSized() {}
            override fun previewStarted() {}
            override fun previewStopped() {}
            override fun cameraClosed() {}
            override fun cameraError(error: Exception) { cameraFailed = true }
        })
        lifecycle.addObserver(observer)
        if (allowed && foreground) try { preview.resume() } catch (_: Exception) { cameraFailed = true }
        onDispose { lifecycle.removeObserver(observer); preview.setTorch(false); preview.pause() }
    }
    LaunchedEffect(active) {
        if (active) preview.decodeSingle(object : BarcodeCallback {
            override fun barcodeResult(result: BarcodeResult) {
                if (latestActive) result.text?.let(model::stageInvitation)
            }
        }) else preview.stopDecoding()
    }
    LaunchedEffect(torch) { preview.setTorch(torch) }
    val initialPairingVersion = remember { model.pairingVersion }
    LaunchedEffect(model.pairingVersion) { if (model.pairingVersion != initialPairingVersion) close() }
    Dialog(onDismissRequest = { reset(); close() }, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        BoxWithConstraints(Modifier.fillMaxSize().background(Color.Black)) {
            val frameSize = minOf(maxWidth * 0.72f, maxHeight * 0.36f)
            val cameraLive = allowed && !cameraFailed
            val offset by animateDpAsState(if (found) (-110).dp else (-24).dp, spring(dampingRatio = .9f), label = "scan frame")
            if (cameraLive) AndroidView(factory = { preview }, modifier = Modifier.fillMaxSize())
            ScanOverlay(frameSize, offset, active && cameraLive, found, Modifier.fillMaxSize())
            Column(Modifier.fillMaxWidth().windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal))
                .statusBarsPadding().padding(horizontal = 20.dp, vertical = 8.dp)) {
                val cancelLabel = stringResource(R.string.cancel_pairing)
                Box(Modifier.align(Alignment.End).size(40.dp).clip(CircleShape).background(Color.White.copy(alpha = .16f))
                    .clickable(role = Role.Button, onClickLabel = cancelLabel) { reset(); close() }
                    .semantics { contentDescription = cancelLabel }, contentAlignment = Alignment.Center) {
                    Icon(painterResource(R.drawable.ic_close), contentDescription = null, tint = Color.White, modifier = Modifier.size(20.dp))
                }
                AnimatedVisibility(!found, Modifier.align(Alignment.CenterHorizontally), enter = fadeIn(), exit = fadeOut(tween(120))) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(stringResource(R.string.scan_heading), Modifier.padding(top = 12.dp).semantics { heading() },
                            color = Color.White, fontSize = 24.sp, lineHeight = 30.sp, fontWeight = FontWeight.Bold)
                        Text(stringResource(R.string.scan_hint), Modifier.padding(top = 6.dp), color = Color.White.copy(alpha = .72f),
                            fontSize = 15.sp, textAlign = TextAlign.Center)
                    }
                }
            }
            if (!cameraLive) Text(stringResource(R.string.camera_unavailable), color = Color.White.copy(alpha = .8f),
                textAlign = TextAlign.Center, modifier = Modifier.align(Alignment.Center).padding(32.dp))
            Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal)).navigationBarsPadding()) {
                AnimatedVisibility(visible = !found, modifier = Modifier.align(Alignment.BottomCenter), exit = fadeOut(tween(120))) {
                    Column(Modifier.padding(horizontal = 20.dp, vertical = 20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                        AnimatedVisibility(model.error != null, enter = fadeIn() + slideInVertically { it / 4 }) {
                            ScanCard {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Text(model.error.orEmpty(), Modifier.weight(1f), color = MaterialTheme.colorScheme.onSurface, fontSize = 14.sp, lineHeight = 20.sp)
                                    SuzentTextButton(onClick = reset) { Text(stringResource(R.string.scan_again), fontWeight = FontWeight.SemiBold) }
                                }
                            }
                        }
                        if (model.busy) ScanCard {
                            PairingProgress(model.pairingStatus ?: stringResource(R.string.checking_addresses))
                            Text(stringResource(R.string.pairing_network_help), Modifier.padding(top = 8.dp),
                                color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.5.sp, lineHeight = 19.sp)
                            SuzentTextButton(onClick = model::cancelPairing, contentPadding = PaddingValues(0.dp, 8.dp)) {
                                Text(stringResource(R.string.cancel_pairing), fontWeight = FontWeight.SemiBold)
                            }
                        }
                        Text(stringResource(R.string.pairing_steps), Modifier.fillMaxWidth(), color = Color.White.copy(alpha = .72f),
                            fontSize = 13.5.sp, lineHeight = 19.sp, textAlign = TextAlign.Center)
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                            // Translucent over the camera, so the controls sit on the picture instead of boxing it in.
                            if (cameraLive) SuzentSoftAction(stringResource(R.string.flashlight), { torch = !torch },
                                container = if (torch) suzentYellow() else Color.White.copy(alpha = .16f),
                                content = if (torch) Color.Black else Color.White)
                            SuzentSoftAction(stringResource(R.string.paste_invitation), { paste = true }, Modifier.weight(1f),
                                container = Color.White.copy(alpha = .16f), content = Color.White)
                        }
                    }
                }
                AnimatedVisibility(found, modifier = Modifier.align(Alignment.BottomCenter), enter = slideInVertically(spring(dampingRatio = .9f)) { it } + fadeIn(), exit = slideOutVertically { it } + fadeOut()) {
                    ScanFoundSheet(model, reset)
                }
            }
        }
        if (paste) SuzentInputSheet(title = stringResource(R.string.paste_invitation), value = model.invitationText,
            onValueChange = { model.invitationText = it }, placeholder = stringResource(R.string.pairing_invitation),
            saveLabel = stringResource(R.string.review_invitation), saveEnabled = !model.busy && model.invitationText.isNotBlank(),
            dismiss = { paste = false }, save = { paste = false; model.stageInvitation(model.invitationText) }, multiline = true)
    }
}

@Composable
private fun ScanCard(content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface, RoundedCornerShape(18.dp)).padding(16.dp), content = content)
}

@Composable
private fun ScanFoundSheet(model: MobileModel, rescan: () -> Unit) {
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Column(Modifier.fillMaxWidth().heightIn(max = 480.dp)
        .background(MaterialTheme.colorScheme.surface, RoundedCornerShape(topStart = 24.dp, topEnd = 24.dp))
        .verticalScroll(rememberScrollState()).padding(horizontal = 20.dp).padding(top = 20.dp, bottom = 16.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.desktop_recognized), Modifier.weight(1f), color = muted, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            SuzentTextButton(onClick = rescan, contentPadding = PaddingValues(horizontal = 8.dp, vertical = 6.dp)) {
                Text(stringResource(R.string.scan_again), fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
            }
        }
        Text(model.pairingPreview?.desktopName ?: stringResource(R.string.confirm_desktop), Modifier.padding(top = 2.dp).semantics { heading() },
            fontSize = 26.sp, lineHeight = 32.sp, fontWeight = FontWeight.Bold)
        Text(model.pairingInvitation?.origin.orEmpty(), Modifier.padding(top = 4.dp), color = muted, fontSize = 13.sp)
        if (model.awaitingDesktop) {
            Box(Modifier.padding(top = 24.dp)) { PairingProgress(stringResource(R.string.waiting_approval), muted) }
            Text(stringResource(R.string.allow_on_desktop), Modifier.padding(top = 8.dp), color = muted, fontSize = 13.5.sp, lineHeight = 19.sp)
        } else model.pairingInvitation?.let { invitation ->
            model.pairingPreview?.let { PairingPermissions(it.permissions, Modifier.padding(top = 20.dp)) }
            Text(stringResource(if (invitation.phoneConfirmation) R.string.confirm_connection_help else R.string.confirm_desktop_help),
                Modifier.padding(top = 16.dp), color = muted, fontSize = 13.5.sp, lineHeight = 19.sp)
            model.error?.let { Text(it, Modifier.padding(top = 12.dp), color = MaterialTheme.colorScheme.error, fontSize = 13.5.sp) }
            if (model.busy) Box(Modifier.padding(top = 16.dp)) { PairingProgress(model.pairingStatus ?: stringResource(R.string.pairing_finishing), muted) }
            Spacer(Modifier.height(20.dp))
            SuzentSoftAction(stringResource(if (invitation.phoneConfirmation) R.string.confirm_connection else R.string.request_pairing),
                model::approveDestination, Modifier.fillMaxWidth(), prominent = true, enabled = !model.busy)
        }
    }
}

/**
 * Dims the camera everywhere but a rounded window, marks that window's corners, and sweeps a soft
 * band of light down it while scanning. The window turns green once a code is read.
 */
@Composable
private fun ScanOverlay(frame: androidx.compose.ui.unit.Dp, offsetY: androidx.compose.ui.unit.Dp, scanning: Boolean, found: Boolean, modifier: Modifier) {
    val motion = android.animation.ValueAnimator.areAnimatorsEnabled()
    val sweep = if (scanning && motion) {
        val transition = rememberInfiniteTransition(label = "scanner")
        val value by transition.animateFloat(0f, 1f, infiniteRepeatable(tween(2400, easing = FastOutSlowInEasing)), label = "scan sweep")
        value
    } else -1f
    val corner by animateColorAsState(if (found) Color(0xFFB5E4C3) else Color.White, label = "scan corners")
    val scrim by animateFloatAsState(if (found) .72f else .55f, label = "scan scrim")
    Canvas(modifier) {
        val side = frame.toPx()
        val left = (size.width - side) / 2
        val top = (size.height - side) / 2 + offsetY.toPx()
        val radius = 28.dp.toPx()
        val window = androidx.compose.ui.geometry.RoundRect(left, top, left + side, top + side,
            androidx.compose.ui.geometry.CornerRadius(radius, radius))
        val dim = Path().apply {
            fillType = PathFillType.EvenOdd
            addRect(androidx.compose.ui.geometry.Rect(0f, 0f, size.width, size.height))
            addRoundRect(window)
        }
        drawPath(dim, Color.Black.copy(alpha = scrim))

        if (sweep >= 0f) clipPath(Path().apply { addRoundRect(window) }) {
            // A soft elliptical glow with no hard edge, fading evenly toward every side.
            val band = 120.dp.toPx()
            val centre = Offset(left + side / 2, top - band / 2 + sweep * (side + band))
            scale(1f, band / side, pivot = centre) {
                drawCircle(Brush.radialGradient(listOf(Color.White.copy(alpha = .16f), Color.Transparent), centre, side / 2),
                    radius = side / 2, center = centre)
            }
        }

        // Each corner: a quarter arc on the window's rounding with short straight runs either side.
        val stroke = Stroke(4.dp.toPx(), cap = StrokeCap.Round)
        val run = (if (found) 30 else 22).dp.toPx()
        listOf(0f to 0f, 1f to 0f, 0f to 1f, 1f to 1f).forEach { (fx, fy) ->
            val x = left + fx * side; val y = top + fy * side
            val sx = if (fx == 0f) 1f else -1f; val sy = if (fy == 0f) 1f else -1f
            val path = Path().apply {
                moveTo(x, y + sy * (radius + run))
                lineTo(x, y + sy * radius)
                quadraticTo(x, y, x + sx * radius, y)
                lineTo(x + sx * (radius + run), y)
            }
            drawPath(path, corner, style = stroke)
        }
    }
}
