package com.suzent.mobile

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class IdentityRosterTest {
    private val userKey = "0801122011223344556677889900aabbccddeeff00112233445566778899aabbccdd"
    private val laptop = "08011220" + "a1".repeat(32)
    private val mini = "08011220" + "b2".repeat(32)
    private val phone = "08011220" + "c3".repeat(32)
    private val restored = "08011220" + "d4".repeat(32)
    private val gone = "e5".repeat(32)

    private fun link(signer: String, subject: String) = JSONObject().put("signer_pubkey_hex", signer).put("subject_pubkey_hex", subject).put("sig", "00")

    private fun device(key: String, name: String, preset: String, chain: List<JSONObject>, addedAt: Double, platform: String? = null) =
        JSONObject().put("device_key", key).put("name", name).put("preset", preset).put("chain", JSONArray(chain)).put("added_at", addedAt)
            .apply { platform?.let { put("platform", it) } }

    private fun roster(devices: List<JSONObject>) = JSONObject().put("body", JSONObject().put("user_key", userKey).put("version", 3)
        .put("issued_at", 1.0).put("profile", JSONObject().put("name", "Mira")).put("devices", JSONArray(devices)).put("revoked", JSONArray()))
        .put("signer_pubkey_hex", laptop).put("sig", "00")

    @Test fun rosterNamesWhoAddedEachDevice() {
        val identity = IdentityRoster.parse(roster(listOf(
            device(phone, "Mira's Pixel", "chat", listOf(link(userKey, laptop), link(laptop, phone)), 30.0, "android"),
            device(laptop, "MacBook Pro", "full", listOf(link(userKey, laptop)), 10.0).put("platform", JSONObject.NULL),
            device(mini, "Mac mini", "read", listOf(link(userKey, gone), link(gone, mini)), 20.0),
            device(restored, "Workstation", "full", listOf(link(userKey, restored)), 40.0),
        )))
        assertNotNull(identity)
        identity!!
        assertEquals("Mira", identity.name)
        assertEquals(listOf("MacBook Pro", "Mac mini", "Mira's Pixel", "Workstation"), identity.devices.map { it.name })
        assertEquals(listOf(IdentityRoster.Origin.First, IdentityRoster.Origin.AddedByRemoved, IdentityRoster.Origin.AddedBy("MacBook Pro"),
            IdentityRoster.Origin.RecoveryPhrase), identity.devices.map { it.origin })
        assertEquals(listOf(IdentityRoster.Preset.FULL, IdentityRoster.Preset.READ, IdentityRoster.Preset.CHAT, IdentityRoster.Preset.FULL),
            identity.devices.map { it.preset })
        assertEquals(listOf(false, false, true, false), identity.devices.map { it.isPhone })
        assertEquals("Mira's Pixel", identity.device(phone.drop(8).uppercase())?.name)
    }

    @Test fun rosterWithoutAProfileIsNotRead() {
        assertNull(IdentityRoster.parse(JSONObject().put("body", JSONObject().put("user_key", userKey).put("version", 1).put("devices", JSONArray()))))
    }

    // Worked out with Node from the desktop's rule, so the phone draws the same avatar the computers show.
    @Test fun avatarPicksTheSameBodyAsTheDesktop() {
        val digest = CelestialAvatar.digest(userKey)
        assertEquals("f9b8119c", digest.take(4).joinToString("") { "%02x".format(it) })
        assertEquals(4, digest[0] % 5)
        assertEquals(7, digest[31] % 8)
        val body = (CelestialAvatar.ops(userKey)[1] as CelestialAvatar.Op.Clip).ops
        assertTrue(body.any { it is CelestialAvatar.Op.Rotate })
        for (kind in 0 until 8) assertTrue((CelestialAvatar.ops(digest, kind)[1] as CelestialAvatar.Op.Clip).ops.isNotEmpty())
    }

    @Test fun starChartSelectionReadsTheChartsMessages() {
        assertEquals("abc", StarChartSelection.parse("""{"type":"select","device_key":"abc"}""")?.deviceKey)
        val cleared = StarChartSelection.parse("""{"type":"select","device_key":null}""")
        assertNotNull(cleared)
        assertNull(cleared?.deviceKey)
        assertNull(StarChartSelection.parse("""{"type":"other"}"""))
        assertNull(StarChartSelection.parse("nope"))
    }

    @Test fun demoHasASampleIdentityWithThisPhone() {
        val fixture = requireNotNull(javaClass.classLoader?.getResource("demo.json")).readText()
        val sample = requireNotNull(DemoClient(fixture, language = "en").identity)
        assertTrue(sample.roster.devices.size >= 4)
        assertEquals("android", sample.phoneKey?.let { sample.roster.device(it) }?.platform)
        assertEquals(false, sample.desktopKey?.let { sample.roster.device(it) }?.isPhone)
        assertTrue(DevicePresence.ONLINE in sample.status.values && DevicePresence.OFFLINE in sample.status.values)
    }

    @Test fun starChartStateMarksThisPhone() {
        val identity = IdentityRoster.parse(roster(listOf(
            device(laptop, "MacBook Pro", "full", listOf(link(userKey, laptop)), 10.0),
            device(phone, "Phone", "read", listOf(link(userKey, laptop), link(laptop, phone)), 20.0, "android"),
        )))!!
        val state = JSONObject(starChartState(identity, phone, dark = false, chinese = false, selected = phone, status = mapOf(phone to DevicePresence.ONLINE)))
        assertEquals("en", state.getString("locale"))
        val devices = state.getJSONObject("identity").getJSONArray("devices")
        assertEquals(listOf(false, true), (0 until devices.length()).map { devices.getJSONObject(it).getBoolean("this_device") })
        assertEquals("read", devices.getJSONObject(1).getString("preset"))
        assertEquals(phone, state.getString("selected"))
        assertEquals("online", state.getJSONObject("status").getString(phone))
    }
}
