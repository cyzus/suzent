package com.suzent.mobile

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import org.json.JSONObject

/**
 * One forwarder subscription, made for one paired desktop, with the optional alert categories chosen for it.
 * Records saved before categories existed have no [sendToken], so their categories stay fixed until Alerts is turned off and on.
 */
data class PushSubscription(
    val subscriptionId: String,
    val phoneSecret: String,
    val sendToken: String? = null,
    val replies: Boolean = true,
    val inbox: Boolean = false,
) {
    /** The `events` the desktop gets in `PUT /mobile/client/push`. */
    val events: List<String> get() = buildList { if (replies) add("reply"); if (inbox) add("inbox") }

    companion object {
        /** Desktop id → subscription; a malformed entry is dropped rather than failing the rest. */
        fun decode(json: JSONObject): Map<String, PushSubscription> = json.keys().asSequence().mapNotNull { desktopId ->
            val entry = json.optJSONObject(desktopId) ?: return@mapNotNull null
            val id = entry.optString("subscription_id")
            val secret = entry.optString("phone_secret")
            if (id.isEmpty() || secret.isEmpty()) return@mapNotNull null
            desktopId to PushSubscription(id, secret, entry.optString("send_token").ifEmpty { null },
                entry.optBoolean("replies", true), entry.optBoolean("inbox", false))
        }.toMap()

        fun encode(value: Map<String, PushSubscription>): JSONObject = JSONObject().apply {
            value.forEach { (desktopId, subscription) ->
                put(desktopId, JSONObject().put("subscription_id", subscription.subscriptionId).put("phone_secret", subscription.phoneSecret)
                    .put("send_token", subscription.sendToken).put("replies", subscription.replies).put("inbox", subscription.inbox))
            }
        }
    }
}

/** The phone's forwarder subscriptions, encrypted with a Keystore key like [CredentialStore]. */
class PushSubscriptions(context: Context) {
    private val preferences = context.getSharedPreferences("secure_push", Context.MODE_PRIVATE)
    private val alias = "com.suzent.mobile.push"

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build())
        }.generateKey()
    }

    fun load(): Map<String, PushSubscription> {
        synchronized(lock) {
            val encoded = preferences.getString("data", null) ?: return emptyMap()
            val iv = preferences.getString("iv", null) ?: return emptyMap()
            val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply {
                init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, Base64.decode(iv, Base64.NO_WRAP)))
            }
            return PushSubscription.decode(JSONObject(String(cipher.doFinal(Base64.decode(encoded, Base64.NO_WRAP)), Charsets.UTF_8)))
        }
    }

    fun get(desktopId: String): PushSubscription? = load()[desktopId]

    fun desktopFor(subscriptionId: String): String? = load().entries.firstOrNull { it.value.subscriptionId == subscriptionId }?.key

    fun put(desktopId: String, subscription: PushSubscription) { synchronized(lock) { save(load() + (desktopId to subscription)) } }

    /** Removes and returns the desktop's subscription, if it had one. */
    fun remove(desktopId: String): PushSubscription? = synchronized(lock) {
        val current = load()
        current[desktopId]?.also { save(current - desktopId) }
    }

    private fun save(value: Map<String, PushSubscription>) {
        if (value.isEmpty()) { check(preferences.edit().clear().commit()); return }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }
        val encrypted = cipher.doFinal(PushSubscription.encode(value).toString().toByteArray(Charsets.UTF_8))
        check(preferences.edit().putString("iv", Base64.encodeToString(cipher.iv, Base64.NO_WRAP))
            .putString("data", Base64.encodeToString(encrypted, Base64.NO_WRAP)).commit())
    }

    private companion object { val lock = Any() }
}
