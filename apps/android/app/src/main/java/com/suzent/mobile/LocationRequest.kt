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
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.window.DialogProperties
import androidx.core.location.LocationManagerCompat
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import java.math.BigDecimal
import java.math.RoundingMode
import kotlin.coroutines.resume

private const val FIX_TIMEOUT_MS = 15_000L
private const val RECENT_FIX_NANOS = 10 * 60 * 1_000_000_000L

/** The agent asks where the phone is. The user answers every request on the phone. */
data class LocationRequest(val id: String, val reason: String, val precise: Boolean) {
    /** An approximate position is rounded here, so the exact one never leaves the phone. */
    fun shared(latitude: Double, longitude: Double, accuracy: Double): JSONObject {
        fun round(value: Double) = BigDecimal.valueOf(value).setScale(if (precise) 6 else 2, RoundingMode.HALF_UP).toDouble()
        return result(true).put("result", JSONObject().put("latitude", round(latitude)).put("longitude", round(longitude))
            .put("accuracy_m", (if (precise) accuracy else maxOf(accuracy, 1000.0)).toInt()))
    }

    fun refused(refusal: LocationRefusal): JSONObject = result(false).put("error", refusal.message)

    private fun result(success: Boolean) = JSONObject().put("type", "result").put("request_id", id).put("success", success)

    companion object {
        /** Declared with the capability; after it nobody waits for the answer. */
        const val TIMEOUT_SECONDS = 90

        /** Null when the message is not a `location.get` invocation. */
        fun parse(message: JSONObject): LocationRequest? {
            if (message.optString("type") != "invoke" || message.optString("command") != "location.get" || !message.has("request_id")) return null
            val params = message.optJSONObject("params") ?: JSONObject()
            return LocationRequest(message.getString("request_id"), params.optString("reason").trim().take(200), params.optBoolean("precise"))
        }
    }
}

/** Why no location was shared, worded for the agent. */
enum class LocationRefusal(val message: String) {
    NO_REASON("Say why the location is needed in reason; the user sees it."),
    BUSY("The phone is already asking the user for a location."),
    DECLINED("The user chose not to share their location. Do not ask again; ask which place they mean if you need one."),
    DENIED("Suzent may not use the location on this phone. Ask the user which place they mean."),
    UNAVAILABLE("The phone could not get a location. Ask the user which place they mean."),
}

private enum class LocationStep { Asking, Finding, Denied }

/** Asks before each `location.get` request; nothing is read until the user taps Share. */
@Composable
fun LocationPrompt(request: LocationRequest, reply: (JSONObject) -> Unit, close: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var step by remember(request) { mutableStateOf(LocationStep.Asking) }
    LaunchedEffect(request) { delay(LocationRequest.TIMEOUT_SECONDS * 1000L); close() }

    fun finish(answer: JSONObject) { reply(answer); close() }
    fun find() {
        step = LocationStep.Finding
        scope.launch {
            val fix = currentLocation(context, request.precise)
            finish(if (fix == null) request.refused(LocationRefusal.UNAVAILABLE)
                else request.shared(fix.latitude, fix.longitude, fix.accuracy.toDouble()))
        }
    }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted.values.any { it }) find()
        else { reply(request.refused(LocationRefusal.DENIED)); step = LocationStep.Denied }
    }
    fun share() {
        val wanted = if (request.precise) Manifest.permission.ACCESS_FINE_LOCATION else Manifest.permission.ACCESS_COARSE_LOCATION
        if (context.allows(wanted)) find()
        // Android only offers the exact position beside the approximate one.
        else permission.launch(if (request.precise) arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION, wanted) else arrayOf(wanted))
    }
    fun decline() { if (step == LocationStep.Denied) close() else finish(request.refused(LocationRefusal.DECLINED)) }

    AlertDialog(
        onDismissRequest = ::decline,
        // A stray tap beside the question is not an answer.
        properties = DialogProperties(dismissOnClickOutside = false),
        title = { Text(stringResource(R.string.location_title)) },
        text = {
            if (step == LocationStep.Denied) Text(stringResource(R.string.location_denied))
            else Text(request.reason + "\n\n" + stringResource(if (request.precise) R.string.location_precise else R.string.location_approximate) +
                "\n" + stringResource(R.string.location_privacy))
        },
        dismissButton = { TextButton(onClick = ::decline, enabled = step != LocationStep.Finding) { Text(stringResource(R.string.location_decline)) } },
        confirmButton = {
            if (step == LocationStep.Denied) TextButton(onClick = {
                close()
                context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)))
            }) { Text(stringResource(R.string.location_settings)) }
            else TextButton(onClick = ::share, enabled = step == LocationStep.Asking) {
                Text(stringResource(if (step == LocationStep.Finding) R.string.location_finding else R.string.location_share))
            }
        },
    )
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
