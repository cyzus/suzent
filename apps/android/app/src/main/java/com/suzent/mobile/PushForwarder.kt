package com.suzent.mobile

import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject

/**
 * The Suzent push forwarder (`packages/mobile-contract/push.md`). It is a public HTTPS service, so
 * it uses the system trust store rather than a desktop's pinned certificate.
 */
class PushForwarder(
    private val base: HttpUrl = DEFAULT_URL.toHttpUrl(),
    private val http: OkHttpClient = OkHttpClient.Builder().followRedirects(false).followSslRedirects(false)
        .connectTimeout(15, TimeUnit.SECONDS).callTimeout(30, TimeUnit.SECONDS).build(),
) {
    data class Registration(val subscriptionId: String, val sendToken: String, val phoneSecret: String)

    class Failure(val code: Int) : IOException("HTTP $code") {
        /** The forwarder no longer knows the subscription. */
        val gone: Boolean get() = code == 401 || code == 404
    }

    suspend fun register(app: String, pushToken: String): Registration {
        val body = JSONObject().put("platform", "android").put("env", "production").put("app", app).put("push_token", pushToken)
        val reply = JSONObject(call("POST", "v1/subscriptions", body, null).ifEmpty { throw IOException("Empty response") })
        return Registration(reply.getString("subscription_id"), reply.getString("send_token"), reply.getString("phone_secret")).also {
            if (!it.subscriptionId.matches(SUBSCRIPTION) || !it.sendToken.matches(SEND_TOKEN) || !it.phoneSecret.matches(PHONE_SECRET)) {
                throw IOException("Unexpected registration")
            }
        }
    }

    /** A null [pushToken] only marks the subscription as seen. */
    suspend fun update(phoneSecret: String, pushToken: String? = null) {
        call("PATCH", "v1/subscriptions/self", JSONObject().apply { pushToken?.let { put("push_token", it) } }, phoneSecret)
    }

    /** A subscription that is already gone counts as deleted. */
    suspend fun delete(phoneSecret: String) {
        try { call("DELETE", "v1/subscriptions/self", null, phoneSecret) }
        catch (failure: Failure) { if (failure.code != 404) throw failure }
    }

    private suspend fun call(method: String, path: String, body: JSONObject?, bearer: String?): String = withContext(Dispatchers.IO) {
        val request = Request.Builder().url(base.newBuilder().addPathSegments(path).build())
            .method(method, body?.toString()?.toRequestBody("application/json".toMediaType()))
            .apply { bearer?.let { header("Authorization", "Bearer $it") } }
            .build()
        http.newCall(request).execute().use { response ->
            if (!response.isSuccessful) throw Failure(response.code)
            response.body?.string().orEmpty()
        }
    }

    companion object {
        const val DEFAULT_URL = "https://push.suzent.com"
        private val SUBSCRIPTION = Regex("^sub_[A-Za-z0-9_-]{1,128}$")
        private val SEND_TOKEN = Regex("^szp_[A-Za-z0-9_-]{43}$")
        private val PHONE_SECRET = Regex("^szr_[A-Za-z0-9_-]{43}$")

        fun isSubscriptionId(value: String): Boolean = value.matches(SUBSCRIPTION)
    }
}
