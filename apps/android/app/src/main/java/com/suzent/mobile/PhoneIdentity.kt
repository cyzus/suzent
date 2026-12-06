package com.suzent.mobile

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.nio.ByteBuffer
import java.security.KeyStore
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import org.bouncycastle.crypto.params.Ed25519PrivateKeyParameters
import org.bouncycastle.crypto.signers.Ed25519Signer
import org.json.JSONObject

/**
 * This phone's device key in the user's Suzent identity, and the bytes it signs.
 *
 * Keys are Ed25519, written as the computers write them: hex of `08 01 12 20` followed by the
 * 32 key bytes. A proof signs `suzent-phone-key-v1`, a big-endian length, and
 * `<purpose>:<subject>:<key hex>`.
 */
class PhoneKey(private val seed: ByteArray) {
    init { require(seed.size == 32) }

    private val signingKey = Ed25519PrivateKeyParameters(seed, 0)

    val publicHex: String = hex(KEY_PREFIX + signingKey.generatePublicKey().encoded)

    fun sign(message: ByteArray): String = Ed25519Signer().run {
        init(true, signingKey)
        update(message, 0, message.size)
        hex(generateSignature())
    }

    /** Shows the computer this phone holds the key, for one pairing or one join request. */
    fun proof(purpose: String, subject: String): String = sign(proofMessage(purpose, subject, publicHex))

    fun seed(): ByteArray = seed.copyOf()

    companion object {
        private val KEY_PREFIX = byteArrayOf(0x08, 0x01, 0x12, 0x20)
        private val DOMAIN = "suzent-phone-key-v1".toByteArray(Charsets.UTF_8)

        fun generate(): PhoneKey = PhoneKey(ByteArray(32).also { SecureRandom().nextBytes(it) })

        fun proofMessage(purpose: String, subject: String, keyHex: String): ByteArray {
            val payload = "$purpose:$subject:${keyHex.lowercase()}".toByteArray(Charsets.UTF_8)
            return DOMAIN + ByteBuffer.allocate(4).putInt(payload.size).array() + payload
        }

        fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
    }
}

/** Where this phone stands in the identity on one computer, from `GET /mobile/client/identity`. */
data class IdentityStatus(val status: String, val roster: JSONObject? = null) {
    companion object {
        fun parse(json: JSONObject) = IdentityStatus(json.optString("status"), json.optJSONObject("roster"))
    }
}

/** Keeps the device key and the newest roster encrypted under a key in the Android Keystore. */
class PhoneIdentityStore(context: Context) {
    private val preferences = context.getSharedPreferences("phone_identity", Context.MODE_PRIVATE)
    private val alias = "com.suzent.mobile.identity"

    private fun wrapping(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build())
        }.generateKey()
    }

    private fun seal(value: ByteArray): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, wrapping()) }
        return Base64.encodeToString(cipher.iv + cipher.doFinal(value), Base64.NO_WRAP)
    }

    private fun open(value: String): ByteArray {
        val bytes = Base64.decode(value, Base64.NO_WRAP)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply {
            init(Cipher.DECRYPT_MODE, wrapping(), GCMParameterSpec(128, bytes, 0, 12))
        }
        return cipher.doFinal(bytes, 12, bytes.size - 12)
    }

    /** The phone's device key, made the first time it is needed and kept from then on. */
    @Synchronized
    fun key(): PhoneKey {
        preferences.getString("key", null)?.let { return PhoneKey(open(it)) }
        val key = PhoneKey.generate()
        check(preferences.edit().putString("key", seal(key.seed())).commit())
        return key
    }

    /** Keeps a roster only when it is newer than the one already saved. */
    @Synchronized
    fun saveRoster(roster: JSONObject) {
        val version = roster.optJSONObject("body")?.optLong("version") ?: return
        if (version <= (roster()?.optJSONObject("body")?.optLong("version") ?: 0L)) return
        check(preferences.edit().putString("roster", seal(roster.toString().toByteArray(Charsets.UTF_8))).commit())
    }

    fun roster(): JSONObject? = preferences.getString("roster", null)?.let { JSONObject(String(open(it), Charsets.UTF_8)) }

    /**
     * The identity a computer belongs to, as its last answer showed: the user key of the roster it sent, so the
     * desktop list can tell the user's own computers from ones that only share chats.
     */
    fun memberIdentity(desktopId: String): String? = preferences.getString("member:$desktopId", null)

    fun setMemberIdentity(desktopId: String, userKey: String?) {
        preferences.edit().apply { if (userKey == null) remove("member:$desktopId") else putString("member:$desktopId", userKey) }.apply()
    }

    fun desktopKey(desktopId: String): String? = preferences.getString("desktopKey:$desktopId", null)

    fun setDesktopKey(desktopId: String, key: String?) {
        preferences.edit().apply { if (key == null) remove("desktopKey:$desktopId") else putString("desktopKey:$desktopId", key) }.apply()
    }

    /**
     * A computer forgets an unanswered request after a while, so the phone asks again a day later;
     * a computer where the user said no answers "declined" and is not asked again.
     */
    fun shouldAskToJoin(desktopId: String, now: Long = System.currentTimeMillis()): Boolean =
        now - preferences.getLong("asked-at:$desktopId", 0L) > ASK_AGAIN_MS

    fun markAskedToJoin(desktopId: String, now: Long = System.currentTimeMillis()) {
        preferences.edit().putLong("asked-at:$desktopId", now).apply()
    }

    private companion object { const val ASK_AGAIN_MS = 24 * 60 * 60 * 1000L }
}
