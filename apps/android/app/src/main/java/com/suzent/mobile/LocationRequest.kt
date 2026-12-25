package com.suzent.mobile

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.net.Uri
import android.os.Build
import android.os.CancellationSignal
import android.os.SystemClock
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.location.LocationManagerCompat
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import java.math.BigDecimal
import java.math.RoundingMode
import kotlin.coroutines.resume

private const val FIX_TIMEOUT_MS = 15_000L
private const val RECENT_FIX_NANOS = 10 * 60 * 1_000_000_000L

val declinedLocation: Map<String, Any?> = mapOf("status" to "declined")

/** What the waiting tool receives. An approximate position is rounded here, so the exact one never leaves the phone. */
fun locationAnswer(latitude: Double, longitude: Double, accuracy: Double, precise: Boolean): Map<String, Any?> {
    fun round(value: Double) = BigDecimal.valueOf(value).setScale(if (precise) 6 else 2, RoundingMode.HALF_UP).toDouble()
    return mapOf("status" to "shared", "latitude" to round(latitude), "longitude" to round(longitude),
        "accuracy_m" to (if (precise) accuracy else maxOf(accuracy, 1000.0)).toInt())
}

private enum class LocationStep { Asking, Finding, Denied, Unavailable, Answered }

/** get_location's card: nothing is read until the user taps Share, and each request asks again. */
@Composable
fun LocationRequestCard(request: A2UIComponent.LocationRequest, interactive: Boolean, act: SurfaceAct) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var step by remember(request) { mutableStateOf(LocationStep.Asking) }

    fun answer(value: Map<String, Any?>) {
        step = LocationStep.Answered
        act("location", value) { delivered -> if (!delivered) step = LocationStep.Asking }
    }
    fun find() {
        step = LocationStep.Finding
        scope.launch {
            val fix = currentLocation(context, request.precise)
            if (fix == null) step = LocationStep.Unavailable
            else answer(locationAnswer(fix.latitude, fix.longitude, fix.accuracy.toDouble(), request.precise))
        }
    }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted.values.any { it }) find() else step = LocationStep.Denied
    }
    fun share() {
        val wanted = if (request.precise) Manifest.permission.ACCESS_FINE_LOCATION else Manifest.permission.ACCESS_COARSE_LOCATION
        if (context.allows(wanted)) find()
        // Android only offers the exact position beside the approximate one.
        else permission.launch(if (request.precise) arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION, wanted) else arrayOf(wanted))
    }

    val busy = step == LocationStep.Finding || step == LocationStep.Answered
    val muted = MaterialTheme.colorScheme.onSurfaceVariant
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(stringResource(R.string.location_title), fontSize = PresentationTokens.typeControl.sp, fontWeight = FontWeight.SemiBold)
        if (request.reason.isNotBlank()) Text(request.reason, fontSize = PresentationTokens.typeChat.sp)
        Text(stringResource(if (request.precise) R.string.location_precise else R.string.location_approximate) + "\n" +
            stringResource(R.string.location_privacy), fontSize = PresentationTokens.typeLabel.sp, color = muted)
        when (step) {
            LocationStep.Denied -> Text(stringResource(R.string.location_denied), fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.error)
            LocationStep.Unavailable -> Text(stringResource(R.string.location_unavailable), fontSize = PresentationTokens.typeLabel.sp, color = MaterialTheme.colorScheme.error)
            else -> Unit
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.weight(1f)) {
                SurfaceButton(stringResource(R.string.location_decline), { answer(declinedLocation) }, prominent = false, enabled = interactive && !busy)
            }
            Box(Modifier.weight(1f)) {
                SurfaceButton(stringResource(if (step == LocationStep.Finding) R.string.location_finding else R.string.location_share),
                    ::share, prominent = true, enabled = interactive && !busy)
            }
        }
        if (step == LocationStep.Denied) SurfaceButton(stringResource(R.string.location_settings), {
            context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)))
        }, prominent = false, quiet = true)
    }
}

private fun Context.allows(permission: String) = checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED

/** One fix from the platform's own providers, which also work on phones without Google services. */
@SuppressLint("MissingPermission")
private suspend fun currentLocation(context: Context, precise: Boolean): Location? {
    val manager = context.getSystemService(LocationManager::class.java) ?: return null
    val fine = context.allows(Manifest.permission.ACCESS_FINE_LOCATION)
    val providers = buildList {
        if (Build.VERSION.SDK_INT >= 31) add(LocationManager.FUSED_PROVIDER)
        // Before Android 12 the satellite provider needs the exact permission.
        val satellite = LocationManager.GPS_PROVIDER.takeIf { fine || Build.VERSION.SDK_INT >= 31 }
        addAll(if (precise) listOfNotNull(satellite, LocationManager.NETWORK_PROVIDER) else listOfNotNull(LocationManager.NETWORK_PROVIDER, satellite))
    }.filter { provider -> runCatching { manager.isProviderEnabled(provider) }.getOrDefault(false) }
    for (provider in providers) {
        val fix = withTimeoutOrNull(FIX_TIMEOUT_MS) {
            suspendCancellableCoroutine<Location?> { waiting ->
                val signal = CancellationSignal()
                waiting.invokeOnCancellation { signal.cancel() }
                runCatching {
                    LocationManagerCompat.getCurrentLocation(manager, provider, signal, context.mainExecutorCompat()) { if (waiting.isActive) waiting.resume(it) }
                }.onFailure { if (waiting.isActive) waiting.resume(null) }
            }
        }
        if (fix != null) return fix
    }
    return providers.mapNotNull { runCatching { manager.getLastKnownLocation(it) }.getOrNull() }
        .filter { SystemClock.elapsedRealtimeNanos() - it.elapsedRealtimeNanos < RECENT_FIX_NANOS }
        .maxByOrNull { it.elapsedRealtimeNanos }
}

private fun Context.mainExecutorCompat() = androidx.core.content.ContextCompat.getMainExecutor(this)
