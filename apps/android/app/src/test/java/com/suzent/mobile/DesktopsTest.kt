package com.suzent.mobile

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class DesktopsTest {
    private fun connection(origin: String, origins: List<String> = emptyList(), tls: DeviceTrust? = null) =
        Connection(origin, "token-$origin", clientProtocol = 1, origins = origins, tls = tls)

    private fun invitation(origin: String, origins: List<String> = listOf(origin), tls: DeviceTrust? = null) =
        PairingInvitation(origin, "a".repeat(32), "b".repeat(43), 2000.0, origins, tls = tls)

    private fun trust(fingerprint: String) = DeviceTrust(1, "", fingerprint)

    @Test fun legacySingleConnectionBecomesOneActiveDesktop() {
        val legacy = connection("https://desk.example:25314/", listOf("https://10.0.0.2:25314/")).json()
        val desktops = SavedDesktops.parse(legacy)
        assertEquals(1, desktops.desktops.size)
        assertEquals(desktops.desktops[0].id, desktops.activeId)
        assertEquals("desk.example", desktops.active?.name)
        assertEquals(parseConnection(legacy), desktops.active?.connection)
    }

    @Test fun roundTripsThroughJson() {
        val first = SavedDesktop.create("Home", connection("https://home.example/").copy(lastRoute = PreferredRoute.DIRECT))
        val second = SavedDesktop.create("Work", connection("https://work.example/", listOf("https://10.0.0.3/")).copy(lastRoute = PreferredRoute.RELAY))
        val saved = SavedDesktops(second.id, listOf(first, second))
        assertEquals(saved, SavedDesktops.parse(JSONObject(saved.json().toString())))
    }

    @Test fun unknownActiveIdFallsBackToFirstDesktop() {
        val desktop = SavedDesktop.create("Home", connection("https://home.example/"))
        val json = SavedDesktops("gone", listOf(desktop)).json()
        assertEquals(desktop.id, SavedDesktops.parse(json).activeId)
    }

    @Test fun matchesByDeviceTrustBeforeAddress() {
        val desktop = SavedDesktop.create("Home", connection("https://192.168.1.4:25314/", tls = trust("aa")))
        assertTrue(desktop.matches(invitation("https://10.0.0.9:25314", tls = trust("aa"))))
        // Same address, different identity: a different machine took over the IP.
        assertFalse(desktop.matches(invitation("https://192.168.1.4:25314", tls = trust("bb"))))
    }

    @Test fun matchesByAnySharedAddressWithoutDeviceTrust() {
        val desktop = SavedDesktop.create("Home", connection("http://192.168.1.4:25314/", listOf("http://home.tail.ts.net:25314/")))
        assertTrue(desktop.matches(invitation("http://10.0.0.9:25314", listOf("http://10.0.0.9:25314", "http://home.tail.ts.net:25314"))))
        assertFalse(desktop.matches(invitation("http://10.0.0.9:25314")))
    }

    @Test fun removingActiveHandsOverToFirstRemaining() {
        val a = SavedDesktop.create("A", connection("https://a.example/"))
        val b = SavedDesktop.create("B", connection("https://b.example/"))
        val c = SavedDesktop.create("C", connection("https://c.example/"))
        val saved = SavedDesktops(b.id, listOf(a, b, c))
        assertEquals(a.id, saved.removing(b.id).activeId)
        assertEquals(b.id, saved.removing(c.id).activeId)
        assertNull(SavedDesktops(a.id, listOf(a)).removing(a.id).activeId)
    }

    @Test fun upsertReplacesInPlaceOrAppends() {
        val a = SavedDesktop.create("A", connection("https://a.example/"))
        val b = SavedDesktop.create("B", connection("https://b.example/"))
        val saved = SavedDesktops(a.id, listOf(a, b))
        val renamed = saved.upserting(a.copy(name = "A2"))
        assertEquals(listOf("A2", "B"), renamed.desktops.map { it.name })
        val c = SavedDesktop.create("C", connection("https://c.example/"))
        assertEquals(listOf("A", "B", "C"), saved.upserting(c).desktops.map { it.name })
        assertEquals(a.id, saved.upserting(c).activeId)
    }

    @Test fun followsThePinnedDesktopToItsCurrentAddresses() {
        val saved = connection("https://192.168.1.4:25314/", listOf("https://192.168.1.4:25314", "https://100.64.0.1:25314"), trust("aa"))
        val moved = DirectRoute(listOf("https://10.0.0.9:25314", "https://100.64.0.1:25314"), trust("aa"))
        val followed = saved.following(moved, viaRelay = false)
        assertEquals(listOf("https://10.0.0.9:25314", "https://100.64.0.1:25314", "https://192.168.1.4:25314"), followed.origins)
        assertEquals(saved.origin, followed.origin)
        assertEquals(followed, followed.following(moved, viaRelay = true))

        val many = DirectRoute((1..6).map { "https://10.0.0.$it:25314" }, trust("aa"))
        assertEquals(many.origins, saved.following(many, viaRelay = false).origins)
        // Another computer's addresses never replace the paired one's.
        assertEquals(saved, saved.following(moved.copy(tls = trust("bb")), viaRelay = true))
    }

    @Test fun adoptsTheDesktopCertificateOnlyOverTheRelay() {
        val route = DirectRoute(listOf("https://10.0.0.9:25314"), trust("aa"))
        val local = connection("https://192.168.1.4:25314/", listOf("https://desk.local:25314"))
        assertEquals(trust("aa"), local.following(route, viaRelay = true).tls)
        assertEquals("https://10.0.0.9:25314", local.following(route, viaRelay = true).origins.first())
        assertEquals(local, local.following(route, viaRelay = false))
        val public = connection("https://desk.example/", listOf("https://192.168.1.4:25314"))
        assertEquals(public, public.following(route, viaRelay = true))
    }

    @Test fun directRouteKeepsOnlyHttpsAndToleratesMalformedInput() {
        val trust = JSONObject(javaClass.classLoader!!.getResource("tls-fixture.json")!!.readText()).getJSONObject("trust")
        val route = JSONObject().put("tls", trust).put("origins", org.json.JSONArray()
            .put("http://10.0.0.9:25314").put("https://10.0.0.9:25314").put("https://user@10.0.0.9"))
        assertEquals(listOf("https://10.0.0.9:25314"), DirectRoute.parse(route)?.origins)
        assertNull(DirectRoute.parse(null))
        assertNull(DirectRoute.parse(JSONObject().put("origins", org.json.JSONArray())))
        trust.put("fingerprint", "0".repeat(64))
        assertNull(DirectRoute.parse(route))
    }
}
