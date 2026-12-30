package com.suzent.mobile

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import java.io.IOException
import java.security.cert.CertPathValidatorException
import java.security.cert.CertificateException
import javax.net.ssl.SSLException
import javax.net.ssl.SSLPeerUnverifiedException
import kotlin.math.roundToLong
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.TimeoutCancellationException

object ReconnectTimeouts {
    const val DEBOUNCE_MS = 300L
    const val PROBE_TIMEOUT_MS = 4_500L
    const val SESSION_CHECK_TIMEOUT_MS = 5_000L
    const val ACTIVATE_TIMEOUT_MS = 12_000L
}

enum class PreferredRoute(val wireValue: String) {
    DIRECT("direct"),
    RELAY("relay");

    companion object {
        fun fromWire(value: String?): PreferredRoute? = when (value) {
            "direct" -> DIRECT
            "relay" -> RELAY
            else -> null
        }
    }
}

class ReconnectBackoff(
    val baseMs: Long = 500L,
    val maxMs: Long = 15_000L,
    val jitterFraction: Double = 0.2,
) {
    init {
        require(baseMs >= 1L)
        require(maxMs >= baseMs)
        require(jitterFraction in 0.0..0.5)
    }

    fun delayMillis(attempt: Int, random: () -> Double = { Math.random() }): Long {
        val shift = attempt.coerceIn(0, 10)
        val exponential = minOf(maxMs, baseMs shl shift)
        val unit = random().coerceIn(0.0, 1.0)
        val factor = (1.0 - jitterFraction) + (2.0 * jitterFraction * unit)
        val minFloor = maxOf(1L, (baseMs * (1.0 - jitterFraction)).roundToLong())
        val jittered = (exponential * factor).roundToLong()
        return jittered.coerceIn(minFloor, maxMs)
    }
}

enum class ReconnectFailureDisposition {
    RETRYABLE,
    AUTH_REVOKED,
    AUTH_FORBIDDEN,
    NON_RETRYABLE,
    CANCELLED,
}

fun classifyReconnectError(failure: Throwable): ReconnectFailureDisposition = when (failure) {
    is TimeoutCancellationException -> ReconnectFailureDisposition.RETRYABLE
    is CancellationException -> ReconnectFailureDisposition.CANCELLED
    is BackendClient.HttpFailure -> when (failure.code) {
        401 -> ReconnectFailureDisposition.AUTH_REVOKED
        403 -> ReconnectFailureDisposition.AUTH_FORBIDDEN
        in 400..499 -> ReconnectFailureDisposition.NON_RETRYABLE
        in 500..599 -> ReconnectFailureDisposition.RETRYABLE
        else -> ReconnectFailureDisposition.NON_RETRYABLE
    }
    is PairingFailure -> if (failure.reason == PairingFailure.Reason.UNREACHABLE) {
        ReconnectFailureDisposition.RETRYABLE
    } else {
        ReconnectFailureDisposition.NON_RETRYABLE
    }
    is RelayCryptoFailure -> ReconnectFailureDisposition.NON_RETRYABLE
    is SSLPeerUnverifiedException -> ReconnectFailureDisposition.NON_RETRYABLE
    is SSLException -> if (hasCertificateCause(failure)) {
        ReconnectFailureDisposition.NON_RETRYABLE
    } else {
        ReconnectFailureDisposition.RETRYABLE
    }
    is IOException -> ReconnectFailureDisposition.RETRYABLE
    else -> ReconnectFailureDisposition.NON_RETRYABLE
}

private fun hasCertificateCause(error: Throwable): Boolean {
    var cursor: Throwable? = error
    var depth = 0
    while (cursor != null && depth < 12) {
        if (cursor is CertificateException || cursor is CertPathValidatorException) return true
        cursor = cursor.cause
        depth++
    }
    return false
}

data class NetworkPathSnapshot(val satisfied: Boolean, val fingerprint: String)

/**
 * Detects unavailable -> available transitions and active path switches while ignoring
 * the initial snapshot reported when registering a system network listener.
 */
class NetworkPathTracker(initial: NetworkPathSnapshot? = null) {
    private var previous: NetworkPathSnapshot? = initial

    fun seed(initial: NetworkPathSnapshot) {
        previous = initial
    }

    fun update(next: NetworkPathSnapshot): Boolean {
        val prev = previous
        if (prev == null) {
            previous = next
            return false
        }
        if (next == prev) return false
        val wasSatisfied = prev.satisfied
        previous = next
        if (!next.satisfied) return false
        return !wasSatisfied || next.fingerprint != prev.fingerprint
    }
}

/**
 * Watches the system default network via [ConnectivityManager.registerDefaultNetworkCallback]
 * and notifies [onReconnectTrigger] when connectivity returns or switches path.
 */
class DefaultNetworkMonitor(
    context: Context,
    private val onReconnectTrigger: () -> Unit,
) {
    private val connectivity = context.applicationContext.getSystemService(ConnectivityManager::class.java)
    private val lock = Any()
    private val tracker = NetworkPathTracker()
    private var activeHandle: Long? = null
    private var registered = false

    private val callback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            val handle = network.networkHandle
            val caps = runCatching { connectivity?.getNetworkCapabilities(network) }.getOrNull()
            val snapshot = snapshotFor(handle, caps)
            val trigger = synchronized(lock) {
                activeHandle = handle
                tracker.update(snapshot)
            }
            if (trigger) onReconnectTrigger()
        }

        override fun onCapabilitiesChanged(network: Network, networkCapabilities: NetworkCapabilities) {
            val handle = network.networkHandle
            val snapshot = snapshotFor(handle, networkCapabilities)
            val trigger = synchronized(lock) {
                if (activeHandle != null && activeHandle != handle) {
                    false
                } else {
                    activeHandle = handle
                    tracker.update(snapshot)
                }
            }
            if (trigger) onReconnectTrigger()
        }

        override fun onLost(network: Network) {
            val handle = network.networkHandle
            synchronized(lock) {
                if (activeHandle != handle) return
                activeHandle = null
                tracker.update(NetworkPathSnapshot(satisfied = false, fingerprint = "offline"))
            }
        }

        override fun onUnavailable() {
            synchronized(lock) {
                activeHandle = null
                tracker.update(NetworkPathSnapshot(satisfied = false, fingerprint = "offline"))
            }
        }
    }

    fun start() {
        val cm = connectivity ?: return
        synchronized(lock) {
            if (registered) return
            val initialNetwork = runCatching { cm.activeNetwork }.getOrNull()
            if (initialNetwork != null) {
                val handle = initialNetwork.networkHandle
                val caps = runCatching { cm.getNetworkCapabilities(initialNetwork) }.getOrNull()
                activeHandle = handle
                tracker.seed(snapshotFor(handle, caps))
            } else {
                activeHandle = null
                tracker.seed(NetworkPathSnapshot(satisfied = false, fingerprint = "offline"))
            }
            registered = runCatching { cm.registerDefaultNetworkCallback(callback) }.isSuccess
        }
    }

    fun stop() {
        val cm = connectivity ?: return
        val wasRegistered = synchronized(lock) {
            val current = registered
            registered = false
            activeHandle = null
            current
        }
        if (wasRegistered) {
            runCatching { cm.unregisterNetworkCallback(callback) }
        }
    }

    private fun snapshotFor(handle: Long, caps: NetworkCapabilities?): NetworkPathSnapshot {
        if (caps == null) {
            return NetworkPathSnapshot(satisfied = true, fingerprint = "$handle:unknown")
        }
        val hasInternet = caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
        if (!hasInternet) {
            return NetworkPathSnapshot(satisfied = false, fingerprint = "offline")
        }
        var transports = 0
        if (caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) transports = transports or 1
        if (caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)) transports = transports or 2
        if (caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) transports = transports or 4
        if (caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) transports = transports or 8
        val validated = caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
        return NetworkPathSnapshot(satisfied = true, fingerprint = "$handle:$transports:v=$validated")
    }
}
