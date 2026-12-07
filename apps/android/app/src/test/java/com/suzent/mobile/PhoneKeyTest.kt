package com.suzent.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Test

class PhoneKeyTest {
    // Made by the desktop's own code (suzent.identity.keys and suzent.mobile.identity), so the
    // phone and the computer agree on the key encoding, the proof bytes and the signature.
    private val seed = ByteArray(32) { it.toByte() }
    private val keyHex = "0801122003a107bff3ce10be1d70dd18e74bc09967e4d6309ba50d5f1ddc8664125531b8"
    private val messageHex = "73757a656e742d70686f6e652d6b65792d76310000006f636c61696d3a3030303030303030303030303030303030303030303030303030303030303030" +
        "3a303830313132323030336131303762666633636531306265316437306464313865373462633039393637653464363330396261353064356631646463383636343132353533316238"
    private val proofHex = "e129d1906b79d53bd4764cba879f81abf5d06a752235e08a9e26f586a1e11e83709883495bd0b1514778f95406e61c12753fa22f8f896be459bbe6d6c91ebe09"

    @Test
    fun keyAndProofMatchTheComputer() {
        val key = PhoneKey(seed)
        assertEquals(keyHex, key.publicHex)
        assertEquals(messageHex, PhoneKey.hex(PhoneKey.proofMessage("claim", "0".repeat(32), key.publicHex)))
        assertEquals(proofHex, key.proof("claim", "0".repeat(32)))
    }

    @Test
    fun aProofIsBoundToItsPurposeAndSubject() {
        val key = PhoneKey(seed)
        assertNotEquals(key.proof("claim", "a"), key.proof("join", "a"))
        assertNotEquals(key.proof("join", "a"), key.proof("join", "b"))
    }

    @Test
    fun generatedKeysDiffer() {
        assertNotEquals(PhoneKey.generate().publicHex, PhoneKey.generate().publicHex)
    }

    @Test
    fun identityStatusReadsTheRoster() {
        val status = IdentityStatus.parse(org.json.JSONObject("""{"status":"joined","roster":{"body":{"version":3}}}"""))
        assertEquals("joined", status.status)
        assertEquals(3, status.roster!!.getJSONObject("body").getInt("version"))
    }

    @Test
    fun pqKeyAnnouncementMatchesTheComputer() {
        val vectors = org.json.JSONObject(requireNotNull(javaClass.classLoader?.getResourceAsStream("phone-pq-key-vectors.json"))
            .bufferedReader().readText())
        val announced = vectors.getJSONObject("announcement")
        val key = PhoneKey(PhoneKey.unhex(vectors.getString("ed25519_seed")))
        assertEquals(vectors.getString("ml_dsa_seed"), PhoneKey.hex(PhoneKey.pqSeed(key.seed())))
        assertEquals(announced.getString("pq_key"), key.pqPublic)
        val pqPublic = java.util.Base64.getUrlDecoder().decode(key.pqPublic)
        val message = PhoneKey.pqKeyMessage(key.publicHex, pqPublic)
        assertEquals(vectors.getString("message"), PhoneKey.hex(message))

        val ours = key.pqAnnouncement()
        assertEquals(key.pqPublic, ours.getString("pq_key"))
        assertEquals(announced.getString("sig"), ours.getString("sig"))
        val verify = { sig: String ->
            org.bouncycastle.pqc.crypto.mldsa.MLDSASigner().run {
                init(false, org.bouncycastle.pqc.crypto.mldsa.MLDSAPublicKeyParameters(
                    org.bouncycastle.pqc.crypto.mldsa.MLDSAParameters.ml_dsa_65, pqPublic))
                update(message, 0, message.size)
                verifySignature(java.util.Base64.getUrlDecoder().decode(sig))
            }
        }
        assertEquals(true, verify(ours.getString("pq_sig")))
        assertEquals(true, verify(announced.getString("pq_sig")))
    }
}
