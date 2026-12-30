package com.suzent.mobile

import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

data class SavedDesktop(val id: String, val name: String, val connection: Connection) {
    /** Same desktop as the invitation: its device CA when both have one, otherwise a shared address. */
    fun matches(invitation: PairingInvitation): Boolean {
        val trust = connection.tls
        if (trust != null && invitation.tls != null) return trust.fingerprint == invitation.tls.fingerprint
        val known = (listOf(connection.origin) + connection.origins).mapNotNull(::normalizedOrigin).toSet()
        return (listOf(invitation.origin) + invitation.origins).mapNotNull(::normalizedOrigin).any { it in known }
    }

    fun json(): JSONObject = JSONObject().put("id", id).put("name", name).put("connection", connection.json())

    companion object {
        fun create(name: String, connection: Connection) = SavedDesktop(UUID.randomUUID().toString(), name, connection)
        fun parse(json: JSONObject) = SavedDesktop(json.getString("id"), json.getString("name"), parseConnection(json.getJSONObject("connection")))
    }
}

data class SavedDesktops(val activeId: String? = null, val desktops: List<SavedDesktop> = emptyList()) {
    val active: SavedDesktop? get() = desktops.firstOrNull { it.id == activeId }

    fun desktop(id: String): SavedDesktop? = desktops.firstOrNull { it.id == id }
    fun matching(invitation: PairingInvitation): SavedDesktop? = desktops.firstOrNull { it.matches(invitation) }

    /** Replaces the desktop with the same id in place, or appends a new one. */
    fun upserting(desktop: SavedDesktop): SavedDesktops =
        if (desktops.any { it.id == desktop.id }) copy(desktops = desktops.map { if (it.id == desktop.id) desktop else it })
        else copy(desktops = desktops + desktop)

    fun updating(id: String, connection: Connection): SavedDesktops =
        copy(desktops = desktops.map { if (it.id == id) it.copy(connection = connection) else it })

    fun renaming(id: String, name: String): SavedDesktops =
        copy(desktops = desktops.map { if (it.id == id) it.copy(name = name) else it })

    /** Removing the active desktop hands activity to the first one left. */
    fun removing(id: String): SavedDesktops {
        val remaining = desktops.filterNot { it.id == id }
        return SavedDesktops(if (activeId == id || activeId == null) remaining.firstOrNull()?.id else activeId, remaining)
    }

    fun json(): JSONObject = JSONObject().put("version", 1).put("activeId", activeId ?: JSONObject.NULL)
        .put("desktops", JSONArray(desktops.map { it.json() }))

    companion object {
        /** Reads the multi-desktop record, or the single connection saved before there could be several. */
        fun parse(json: JSONObject): SavedDesktops {
            if (!json.has("desktops")) {
                val legacy = parseConnection(json)
                val desktop = SavedDesktop.create(defaultDesktopName(legacy.origin), legacy)
                return SavedDesktops(desktop.id, listOf(desktop))
            }
            val array = json.getJSONArray("desktops")
            val desktops = (0 until array.length()).map { SavedDesktop.parse(array.getJSONObject(it)) }
            val active = json.optString("activeId").takeIf { id -> desktops.any { it.id == id } }
            return SavedDesktops(active ?: desktops.firstOrNull()?.id, desktops)
        }
    }
}

fun defaultDesktopName(origin: String): String = runCatching { Backend.parse(origin, allowHttp = true).origin.host }.getOrDefault(origin)

private fun normalizedOrigin(raw: String): String? = runCatching { Backend.parse(raw, allowHttp = true).origin.toString() }.getOrNull()

private fun strings(array: JSONArray?): List<String> = array?.let { (0 until it.length()).map(it::getString) }.orEmpty()

fun Connection.json(): JSONObject = JSONObject().put("origin", origin).put("hostToken", hostToken)
    .put("previousOrigins", JSONArray(previousOrigins))
    .put("origins", JSONArray(origins)).put("tls", tls?.json()).put("previousTLS", previousTLS?.json())
    .put("previousOrigin", previousOrigin).put("previousToken", previousToken).put("clientProtocol", clientProtocol).put("nodeToken", nodeToken)
    .put("relay", relay?.json())
    .apply { lastRoute?.let { put("lastRoute", it.wireValue) } }

fun parseConnection(json: JSONObject) = Connection(json.getString("origin"), json.getString("hostToken"), json.optString("nodeToken"),
    json.optInt("clientProtocol"), json.optString("previousToken"), json.optString("previousOrigin"), strings(json.optJSONArray("origins")),
    json.optJSONObject("tls")?.let { DeviceTrust.parse(it) }, json.optJSONObject("previousTLS")?.let { DeviceTrust.parse(it) },
    strings(json.optJSONArray("previousOrigins")), RelayRoute.parse(json.optJSONObject("relay"), allowHttp = true),
    PreferredRoute.fromWire(json.optString("lastRoute").takeIf { it.isNotBlank() }))

/** The addresses a desktop answers on now, and the CA that signs its certificate for them. */
data class DirectRoute(val origins: List<String>, val tls: DeviceTrust) {
    companion object {
        /** Null when absent or malformed: the phone then keeps the addresses it has. */
        fun parse(json: JSONObject?): DirectRoute? = json?.let {
            runCatching {
                val origins = strings(it.getJSONArray("origins"))
                    .filter { origin -> runCatching { Backend.parse(origin, allowHttp = false) }.isSuccess }
                DirectRoute(origins, DeviceTrust.parse(it.getJSONObject("tls")))
            }.getOrNull()
        }
    }
}

private const val MAX_ORIGINS = 6

/**
 * Takes over the desktop's current addresses, ahead of the ones already known. They only count under
 * the CA this phone pinned. Pairing through the relay never sees that CA, so a phone without one
 * accepts it over the relay, whose end-to-end key the QR code pinned.
 */
fun Connection.following(route: DirectRoute, viaRelay: Boolean): Connection {
    val trust = tls ?: route.tls.takeIf { viaRelay && (listOf(origin) + origins).all(::isLocalOrigin) }
    if (trust?.fingerprint != route.tls.fingerprint) return this
    return copy(tls = trust, origins = (route.origins + origins).distinct().take(MAX_ORIGINS))
}

/** No public CA vouches for an IP address or a .local name, so pinning the device CA loses nothing. */
private fun isLocalOrigin(raw: String): Boolean = runCatching {
    val host = Backend.parse(raw, allowHttp = true).origin.host
    host.endsWith(".local") || ':' in host || host.matches(Regex("[0-9.]+"))
}.getOrDefault(false)

/** The scheme is noise in a narrow row and pushes the host and port out of view. */
fun displayOrigin(origin: String): String = origin.removePrefix("https://").removePrefix("http://").removeSuffix("/")

/** One of the user's other computers, as the computer this phone paired with lists it. */
data class OtherComputer(val id: String, val name: String, val deviceKey: String?, val online: Boolean) {
    companion object {
        fun parseList(json: JSONObject): List<OtherComputer> {
            val array = json.optJSONArray("computers") ?: return emptyList()
            return (0 until array.length()).map { array.getJSONObject(it) }.map {
                OtherComputer(it.getString("id"), it.optString("name").take(100).ifBlank { it.getString("id") },
                    it.optString("device_key").ifBlank { null }, it.optBoolean("online"))
            }
        }
    }
}
