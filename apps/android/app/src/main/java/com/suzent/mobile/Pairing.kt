package com.suzent.mobile

import org.json.JSONObject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.withTimeout

class PairingFailure(val reason: Reason) : Exception() {
    enum class Reason { INVALID, INCOMPATIBLE, EXPIRED, DENIED, UNREACHABLE, SECURE_CONNECTION }
}

data class ClientPermissions(val chatIds: List<String>, val allChats: Boolean,
    val createChats: Boolean, val send: Boolean, val stop: Boolean, val approveTools: Boolean = false, val manageChats: Boolean = false) {
    companion object {
        fun parse(json: JSONObject): ClientPermissions {
            val ids = json.getJSONArray("chat_ids")
            return ClientPermissions((0 until ids.length()).map { ids.getString(it) },
                json.getBoolean("all_chats"), json.getBoolean("create_chats"),
                json.getBoolean("send"), json.getBoolean("stop"), json.optBoolean("approve_tools"), json.optBoolean("manage_chats"))
        }
    }
}

/**
 * [desktopName] is the paired desktop's own name and [desktopKey] its identity device key, sent by
 * backends new enough to have them.
 */
data class ClientDevice(val id: String, val name: String, val permissions: ClientPermissions, val desktopName: String? = null, val desktopKey: String? = null) {
    companion object {
        fun parse(json: JSONObject) = ClientDevice(json.getString("device_id"),
            json.getString("display_name"), ClientPermissions.parse(json.getJSONObject("permissions")))
    }
}

fun validateMobileCapabilities(json: JSONObject, pairing: Boolean = false) {
    val streams = json.getJSONArray("stream_protocols")
    if (json.opt("client_protocol") != 1 || (pairing && json.opt("pairing_protocol") != 1) ||
        !(0 until streams.length()).any { streams.opt(it) == 1 }) {
        throw PairingFailure(PairingFailure.Reason.INCOMPATIBLE)
    }
}

data class PairingInvitation(val origin: String, val id: String, val secret: String, val expiresAt: Double, val origins: List<String> = listOf(origin), val phoneConfirmation: Boolean = false, val tls: DeviceTrust? = null, val tlsFingerprint: String? = null, val relay: RelayRoute? = null, val viaRelay: Boolean = false) {
    val secure: Boolean get() = tls != null || tlsFingerprint != null

    companion object {
        fun parse(text: String, allowHttp: Boolean = false, now: Double = System.currentTimeMillis() / 1000.0): PairingInvitation {
            try {
                require(text.toByteArray().size <= 4096)
                val json = JSONObject(text)
                val protocol = json.opt("pairing_protocol")
                if (json.getString("type") != "suzent.mobile" || protocol !in listOf(1, 2, 3))
                    throw PairingFailure(PairingFailure.Reason.INCOMPATIBLE)
                if (json.has("approval") && json.getString("approval") != "phone")
                    throw PairingFailure(PairingFailure.Reason.INCOMPATIBLE)
                val tls = json.optJSONObject("tls")?.let { DeviceTrust.parse(it) }
                require((protocol == 2) == (tls != null))
                val fingerprint = if (json.has("tls_fingerprint")) json.getString("tls_fingerprint") else null
                require((protocol == 3) == (fingerprint != null) && (fingerprint == null || fingerprint.matches(Regex("[a-f0-9]{64}"))))
                val expiry = json.getDouble("expires_at")
                require(expiry.isFinite())
                if (expiry <= now) throw PairingFailure(PairingFailure.Reason.EXPIRED)
                val origin = json.getString("origin")
                val additional = if (json.has("origins")) json.getJSONArray("origins") else org.json.JSONArray()
                require(additional.length() <= 6)
                val candidates = (listOf(origin) + (0 until additional.length()).map { additional.getString(it) }).distinct()
                require(candidates.size <= 6)
                candidates.forEach { Backend.parse(it, allowHttp = true) }
                require(protocol == 1 || candidates.all { Backend.parse(it, allowHttp = true).origin.isHttps })
                val usable = candidates.filter { allowHttp || Backend.parse(it, allowHttp = true).origin.isHttps }
                require(usable.isNotEmpty())
                val id = json.getString("pairing_id")
                val secret = json.getString("invitation")
                require(id.matches(Regex("[a-f0-9]{32}")) && secret.matches(Regex("[A-Za-z0-9_-]{40,64}")))
                return PairingInvitation(usable.first(), id, secret, expiry, usable, json.optString("approval") == "phone", tls, fingerprint,
                    RelayRoute.parse(json.optJSONObject("relay"), allowHttp))
            } catch (failure: PairingFailure) { throw failure }
            catch (_: Exception) { throw PairingFailure(PairingFailure.Reason.INVALID) }
        }
    }
}


suspend fun <T> resolvePairingInvitation(invitation: PairingInvitation, probe: suspend (String) -> T): Pair<PairingInvitation, T> = coroutineScope {
    ensureActive()
    if (invitation.expiresAt <= System.currentTimeMillis() / 1000.0) throw PairingFailure(PairingFailure.Reason.EXPIRED)
    val results = Channel<Pair<PairingInvitation, T>?>(Channel.UNLIMITED)
    val jobs = invitation.origins.map { origin ->
        launch {
            val result = try { invitation.copy(origin = origin) to probe(origin) }
            catch (failure: kotlinx.coroutines.CancellationException) { throw failure }
            catch (_: Exception) { null }
            results.send(result)
        }
    }
    try {
        repeat(jobs.size) {
            val result = results.receive()
            if (result != null) {
                ensureActive()
                if (invitation.expiresAt <= System.currentTimeMillis() / 1000.0) throw PairingFailure(PairingFailure.Reason.EXPIRED)
                return@coroutineScope result
            }
        }
        throw PairingFailure(if (!invitation.secure) PairingFailure.Reason.UNREACHABLE else PairingFailure.Reason.SECURE_CONNECTION)
    } finally {
        jobs.forEach { it.cancel() }
        results.close()
    }
}


data class PairingPreview(val desktopName: String, val permissions: ClientPermissions) {
    companion object {
        fun parse(json: JSONObject, invitation: PairingInvitation): PairingPreview {
            require(json.getString("pairing_id") == invitation.id && json.getString("approval") == "phone")
            require(json.getDouble("expires_at") > System.currentTimeMillis() / 1000.0)
            return PairingPreview(json.getString("desktop_name"), ClientPermissions.parse(json.getJSONObject("permissions")))
        }
    }
}


fun pairingRepairProof(token: String, invitation: PairingInvitation, side: String): String {
    val key = java.security.MessageDigest.getInstance("SHA-256").digest(token.toByteArray(Charsets.UTF_8))
    val mac = javax.crypto.Mac.getInstance("HmacSHA256")
    mac.init(javax.crypto.spec.SecretKeySpec(key, "HmacSHA256"))
    return mac.doFinal("suzent-mobile-repair-v1:$side:${invitation.id}:${invitation.secret}".toByteArray(Charsets.UTF_8))
        .joinToString("") { "%02x".format(it.toInt() and 0xff) }
}

sealed interface ConnectionRoute {
    data class Direct(val origin: String) : ConnectionRoute
    data object Relay : ConnectionRoute
}

private suspend fun probeDirectRoutes(
    origins: List<String>,
    probeTimeoutMs: Long,
    probe: suspend (ConnectionRoute) -> Unit,
): ConnectionRoute.Direct? {
    if (origins.isEmpty()) return null
    return try {
        withTimeout(probeTimeoutMs) {
            coroutineScope {
                val results = Channel<ConnectionRoute.Direct?>(Channel.UNLIMITED)
                val jobs = origins.map { origin ->
                    launch {
                        val route = ConnectionRoute.Direct(origin)
                        val result = try {
                            ensureActive()
                            probe(route)
                            route
                        } catch (_: TimeoutCancellationException) {
                            null
                        } catch (failure: CancellationException) {
                            throw failure
                        } catch (_: Exception) {
                            null
                        }
                        results.send(result)
                    }
                }
                try {
                    repeat(jobs.size) {
                        results.receive()?.let { ensureActive(); return@coroutineScope it }
                    }
                    null
                } finally {
                    jobs.forEach { it.cancel() }
                    results.close()
                }
            }
        }
    } catch (_: TimeoutCancellationException) {
        currentCoroutineContext().ensureActive()
        null
    }
}

private suspend fun probeRelayRoute(
    probeTimeoutMs: Long,
    probe: suspend (ConnectionRoute) -> Unit,
): ConnectionRoute.Relay? = try {
    withTimeout(probeTimeoutMs) {
        ensureActive()
        probe(ConnectionRoute.Relay)
        ConnectionRoute.Relay
    }
} catch (_: TimeoutCancellationException) {
    currentCoroutineContext().ensureActive()
    null
} catch (failure: CancellationException) {
    throw failure
} catch (_: Exception) {
    null
}

suspend fun resolveConnectionRoute(
    origins: List<String>,
    hasRelay: Boolean,
    preferred: PreferredRoute? = null,
    probeTimeoutMs: Long = ReconnectTimeouts.PROBE_TIMEOUT_MS,
    probe: suspend (ConnectionRoute) -> Unit,
): ConnectionRoute {
    currentCoroutineContext().ensureActive()
    val uniqueOrigins = origins.distinct()
    when (preferred) {
        PreferredRoute.RELAY -> {
            if (hasRelay) {
                probeRelayRoute(probeTimeoutMs, probe)?.let { return it }
            }
            probeDirectRoutes(uniqueOrigins, probeTimeoutMs, probe)?.let { return it }
            throw PairingFailure(PairingFailure.Reason.UNREACHABLE)
        }
        PreferredRoute.DIRECT -> {
            probeDirectRoutes(uniqueOrigins, probeTimeoutMs, probe)?.let { return it }
            if (hasRelay) {
                probeRelayRoute(probeTimeoutMs, probe)?.let { return it }
            }
            throw PairingFailure(PairingFailure.Reason.UNREACHABLE)
        }
        null -> return coroutineScope {
            ensureActive()
            val routes = uniqueOrigins.map { ConnectionRoute.Direct(it) } +
                if (hasRelay) listOf(ConnectionRoute.Relay) else emptyList()
            val results = Channel<ConnectionRoute?>(Channel.UNLIMITED)
            val jobs = routes.map { route ->
                launch {
                    val result = try {
                        if (route == ConnectionRoute.Relay && uniqueOrigins.isNotEmpty()) kotlinx.coroutines.delay(300)
                        ensureActive()
                        withTimeout(probeTimeoutMs) { probe(route) }
                        route
                    } catch (_: TimeoutCancellationException) {
                        null
                    } catch (failure: CancellationException) {
                        throw failure
                    } catch (_: Exception) {
                        null
                    }
                    results.send(result)
                }
            }
            try {
                repeat(jobs.size) {
                    results.receive()?.let { ensureActive(); return@coroutineScope it }
                }
                throw PairingFailure(PairingFailure.Reason.UNREACHABLE)
            } finally {
                jobs.forEach { it.cancel() }
                results.close()
            }
        }
    }
}
