package com.suzent.mobile

import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class PairingTest {
    @Test fun managementRequiresExplicitOptIn() {
        val payload = JSONObject().put("chat_ids", JSONArray()).put("all_chats", true)
            .put("create_chats", true).put("send", true).put("stop", true)
        assertFalse(ClientPermissions.parse(payload).manageChats)
        payload.put("manage_chats", true)
        assertTrue(ClientPermissions.parse(payload).manageChats)
        assertFalse(Chat.parse(JSONObject().put("id", "chat")).pinned)
        assertTrue(Chat.parse(JSONObject().put("id", "chat").put("pinned", true)).pinned)
    }

    private fun invitation() = JSONObject().put("type", "suzent.mobile").put("pairing_protocol", 1)
        .put("origin", "https://desktop.example").put("pairing_id", "a".repeat(32))
        .put("invitation", "b".repeat(43)).put("expires_at", 2000)

    @Test fun repairProofMatchesSharedVector() {
        val value = PairingInvitation.parse(invitation().toString(), now = 1000.0)
        assertEquals("9e02aadf5f8ce4580dbaab7080c9630d4b87e87aee6622f061023b59523b01be", pairingRepairProof("old-token", value, "phone"))
        assertNotEquals("9e02aadf5f8ce4580dbaab7080c9630d4b87e87aee6622f061023b59523b01be", pairingRepairProof("old-token", value, "desktop"))
    }

    @Test fun validatesOriginProtocolAndExpiryBeforeConnection() {
        assertEquals("https://desktop.example", PairingInvitation.parse(invitation().toString(), now = 1000.0).origin)
        listOf("type" to "other", "pairing_protocol" to 1.5, "pairing_protocol" to "1", "expires_at" to 999,
            "pairing_id" to "../admin", "origin" to "https://user:secret@desktop.example",
            "origin" to "http://desktop.example").forEach { (key, value) ->
            assertTrue(runCatching { PairingInvitation.parse(invitation().put(key, value).toString(), now = 1000.0) }.isFailure)
        }
        assertEquals("http://desktop.example", PairingInvitation.parse(invitation().put("origin", "http://desktop.example").toString(),
            allowHttp = true, now = 1000.0).origin)
    }

    @Test fun rejectsUnsupportedCapabilities() {
        val data = JSONObject().put("client_protocol", 1).put("pairing_protocol", 1).put("stream_protocols", JSONArray().put(1))
        validateMobileCapabilities(data, pairing = true)
        assertTrue(runCatching { validateMobileCapabilities(data.put("stream_protocols", JSONArray().put(2)), pairing = true) }.isFailure)
    }

    @Test fun validatesAllCandidatesAndKeepsHttpsForRelease() {
        val value = invitation().put("origin", "http://192.168.1.2")
            .put("origins", JSONArray().put("http://192.168.1.2").put("https://desktop.example"))
        assertEquals(listOf("https://desktop.example"), PairingInvitation.parse(value.toString(), now = 1000.0).origins)
        assertEquals(2, PairingInvitation.parse(value.toString(), allowHttp = true, now = 1000.0).origins.size)
        value.put("origins", JSONArray().put("https://user:secret@other.example"))
        assertTrue(runCatching { PairingInvitation.parse(value.toString(), allowHttp = true, now = 1000.0) }.isFailure)
    }

    @Test fun resolvesReachableCandidateWithoutClaimingOrRetryingMutation() = kotlinx.coroutines.runBlocking {
        val value = invitation().put("expires_at", System.currentTimeMillis() / 1000.0 + 300)
            .put("origins", JSONArray().put("https://desktop.example").put("https://tailnet.example"))
        val calls = mutableListOf<String>()
        val selected = resolvePairingInvitation(PairingInvitation.parse(value.toString())) { origin ->
            calls.add(origin)
            if (origin == "https://desktop.example") throw java.io.IOException()
        }
        assertEquals("https://tailnet.example", selected.first.origin)
        assertEquals(listOf("https://desktop.example", "https://tailnet.example"), calls)
        val failure = runCatching {
            resolvePairingInvitation<Unit>(selected.first) { throw java.io.IOException() }
        }.exceptionOrNull() as PairingFailure
        assertEquals(PairingFailure.Reason.UNREACHABLE, failure.reason)
    }
    @Test fun reachableAddressDoesNotWaitForSlowFirstAddress() = kotlinx.coroutines.runBlocking {
        val value = invitation().put("expires_at", System.currentTimeMillis() / 1000.0 + 300)
            .put("origins", JSONArray().put("https://desktop.example").put("https://tailnet.example"))
        val selected = kotlinx.coroutines.withTimeout(2000) {
            resolvePairingInvitation(PairingInvitation.parse(value.toString())) { origin ->
                if (origin == "https://desktop.example") kotlinx.coroutines.delay(30000)
                origin
            }
        }
        assertEquals("https://tailnet.example", selected.first.origin)
        assertEquals("https://tailnet.example", selected.second)
    }

    @Test fun reconnectRacesAddressesAndCancelsLosers() = kotlinx.coroutines.runBlocking {
        val cancelled = kotlinx.coroutines.CompletableDeferred<Unit>()
        val route = kotlinx.coroutines.withTimeout(2000) {
            resolveConnectionRoute(listOf("slow", "fast"), true) { route ->
                if (route == ConnectionRoute.Direct("slow")) {
                    try { kotlinx.coroutines.delay(30000) } finally { cancelled.complete(Unit) }
                }
            }
        }
        assertEquals(ConnectionRoute.Direct("fast"), route)
        assertTrue(cancelled.isCompleted)
    }

    @Test fun reconnectRelayDoesNotWaitForDirectTimeout() = kotlinx.coroutines.runBlocking {
        val route = kotlinx.coroutines.withTimeout(2000) {
            resolveConnectionRoute(listOf("slow"), true) { route ->
                if (route != ConnectionRoute.Relay) kotlinx.coroutines.delay(30000)
            }
        }
        assertEquals(ConnectionRoute.Relay, route)
    }

    @Test fun reconnectFailsWhenAllRoutesFail() = kotlinx.coroutines.runBlocking {
        val failure = runCatching {
            resolveConnectionRoute(listOf("one", "two"), true) { throw java.io.IOException() }
        }.exceptionOrNull() as PairingFailure
        assertEquals(PairingFailure.Reason.UNREACHABLE, failure.reason)
    }

    @Test fun reconnectPreservesCancellation() = kotlinx.coroutines.runBlocking {
        val attempt = launch {
            resolveConnectionRoute(listOf("slow"), true) { kotlinx.coroutines.delay(30000) }
        }
        attempt.cancel()
        attempt.join()
        assertTrue(attempt.isCancelled)
    }

    @Test fun preferredRelayProbesRelayFirstAndFallsBackToDirectOnTimeout() = kotlinx.coroutines.runBlocking {
        val probed = mutableListOf<ConnectionRoute>()
        val wonRelay = resolveConnectionRoute(listOf("https://lan.example"), true, preferred = PreferredRoute.RELAY) { route ->
            probed += route
        }
        assertEquals(ConnectionRoute.Relay, wonRelay)
        assertEquals(listOf(ConnectionRoute.Relay), probed)

        val fallbackProbed = mutableListOf<ConnectionRoute>()
        val fellBack = resolveConnectionRoute(
            listOf("https://lan.example"),
            true,
            preferred = PreferredRoute.RELAY,
            probeTimeoutMs = 80L,
        ) { route ->
            fallbackProbed += route
            if (route == ConnectionRoute.Relay) kotlinx.coroutines.delay(5_000)
        }
        assertEquals(ConnectionRoute.Direct("https://lan.example"), fellBack)
        assertEquals(listOf(ConnectionRoute.Relay, ConnectionRoute.Direct("https://lan.example")), fallbackProbed)
    }

    @Test fun preferredDirectProbesDirectFirstAndFallsBackToRelayOnTimeout() = kotlinx.coroutines.runBlocking {
        val probed = mutableListOf<ConnectionRoute>()
        val wonDirect = resolveConnectionRoute(listOf("https://lan.example"), true, preferred = PreferredRoute.DIRECT) { route ->
            probed += route
        }
        assertEquals(ConnectionRoute.Direct("https://lan.example"), wonDirect)
        assertEquals(listOf(ConnectionRoute.Direct("https://lan.example")), probed)

        val fallbackProbed = mutableListOf<ConnectionRoute>()
        val fellBack = resolveConnectionRoute(
            listOf("https://lan.example"),
            true,
            preferred = PreferredRoute.DIRECT,
            probeTimeoutMs = 80L,
        ) { route ->
            fallbackProbed += route
            if (route != ConnectionRoute.Relay) kotlinx.coroutines.delay(5_000)
        }
        assertEquals(ConnectionRoute.Relay, fellBack)
        assertEquals(listOf(ConnectionRoute.Direct("https://lan.example"), ConnectionRoute.Relay), fallbackProbed)
    }
}
