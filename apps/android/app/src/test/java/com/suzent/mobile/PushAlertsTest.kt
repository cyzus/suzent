package com.suzent.mobile

import java.io.IOException
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class PushAlertsTest {
    private val sendToken = "szp_" + "a".repeat(43)
    private val phoneSecret = "szr_" + "b".repeat(43)

    private fun registration() = JSONObject().put("subscription_id", "sub_0123456789abcdefABCDEF")
        .put("send_token", sendToken).put("phone_secret", phoneSecret).toString()

    @Test(timeout = 5000) fun registerSendsAndroidProductionWithoutCredentials() = runBlocking {
        val server = MockWebServer()
        server.enqueue(MockResponse().setResponseCode(201).setBody(registration()))
        server.start()
        try {
            val result = PushForwarder(server.url("/")).register("com.suzent.mobile.dev", "fcm-token")
            assertEquals(PushForwarder.Registration("sub_0123456789abcdefABCDEF", sendToken, phoneSecret), result)
            val request = server.takeRequest()
            assertEquals("POST", request.method)
            assertEquals("/v1/subscriptions", request.path)
            assertNull(request.getHeader("Authorization"))
            val body = JSONObject(request.body.readUtf8())
            assertEquals(setOf("platform", "env", "app", "push_token"), body.keys().asSequence().toSet())
            assertEquals("android", body.getString("platform"))
            assertEquals("production", body.getString("env"))
            assertEquals("com.suzent.mobile.dev", body.getString("app"))
            assertEquals("fcm-token", body.getString("push_token"))
        } finally { server.shutdown() }
    }

    @Test(timeout = 5000) fun malformedRegistrationIsRejected() = runBlocking {
        val server = MockWebServer()
        server.enqueue(MockResponse().setResponseCode(201).setBody(JSONObject(registration()).put("send_token", "szp_short").toString()))
        server.start()
        try {
            val failure = runCatching { PushForwarder(server.url("/")).register("com.suzent.mobile", "fcm-token") }.exceptionOrNull()
            assertTrue(failure is IOException)
        } finally { server.shutdown() }
    }

    @Test(timeout = 5000) fun updateAndDeleteCarryPhoneSecret() = runBlocking {
        val server = MockWebServer()
        repeat(3) { server.enqueue(MockResponse().setResponseCode(204)) }
        server.start()
        try {
            val forwarder = PushForwarder(server.url("/"))
            forwarder.update(phoneSecret, "new-token")
            forwarder.update(phoneSecret)
            forwarder.delete(phoneSecret)
            val rotate = server.takeRequest()
            assertEquals("PATCH", rotate.method)
            assertEquals("/v1/subscriptions/self", rotate.path)
            assertEquals("Bearer $phoneSecret", rotate.getHeader("Authorization"))
            assertEquals("new-token", JSONObject(rotate.body.readUtf8()).getString("push_token"))
            val seen = server.takeRequest()
            assertEquals("PATCH", seen.method)
            assertEquals("{}", seen.body.readUtf8())
            val delete = server.takeRequest()
            assertEquals("DELETE", delete.method)
            assertEquals("/v1/subscriptions/self", delete.path)
            assertEquals("Bearer $phoneSecret", delete.getHeader("Authorization"))
        } finally { server.shutdown() }
    }

    @Test(timeout = 5000) fun missingSubscriptionIsGone() = runBlocking {
        val server = MockWebServer()
        server.enqueue(MockResponse().setResponseCode(404))
        server.enqueue(MockResponse().setResponseCode(401))
        server.enqueue(MockResponse().setResponseCode(503))
        server.enqueue(MockResponse().setResponseCode(404))
        server.enqueue(MockResponse().setResponseCode(500))
        server.start()
        try {
            val forwarder = PushForwarder(server.url("/"))
            for (expected in listOf(true, true, false)) {
                val failure = runCatching { forwarder.update(phoneSecret) }.exceptionOrNull() as PushForwarder.Failure
                assertEquals(expected, failure.gone)
            }
            forwarder.delete(phoneSecret)
            assertEquals(500, (runCatching { forwarder.delete(phoneSecret) }.exceptionOrNull() as PushForwarder.Failure).code)
        } finally { server.shutdown() }
    }

    @Test fun subscriptionsRoundTripAndSkipMalformedEntries() {
        val saved = mapOf("desktop-1" to PushSubscription("sub_one", phoneSecret), "desktop-2" to PushSubscription("sub_two", phoneSecret))
        assertEquals(saved, PushSubscription.decode(JSONObject(PushSubscription.encode(saved).toString())))
        val partial = PushSubscription.encode(saved).put("desktop-3", JSONObject().put("subscription_id", "sub_three")).put("desktop-4", "text")
        assertEquals(saved, PushSubscription.decode(partial))
    }

    @Test(timeout = 5000) fun desktopReceivesAndForgetsSendToken() = runBlocking {
        val server = MockWebServer()
        repeat(2) { server.enqueue(MockResponse().setBody("""{"ok":true}""")) }
        server.start()
        val client = BackendClient(Backend.parse(server.url("/").toString(), true), "paired-token")
        try {
            client.setPushSendToken(sendToken)
            client.clearPushSendToken()
            val put = server.takeRequest()
            assertEquals("PUT", put.method)
            assertEquals("/mobile/client/push", put.path)
            assertEquals("Bearer paired-token", put.getHeader("Authorization"))
            assertEquals(sendToken, JSONObject(put.body.readUtf8()).getString("send_token"))
            val delete = server.takeRequest()
            assertEquals("DELETE", delete.method)
            assertEquals("/mobile/client/push", delete.path)
            assertEquals("Bearer paired-token", delete.getHeader("Authorization"))
        } finally { client.close(); server.shutdown() }
    }

    @Test(timeout = 5000) fun capabilitiesAdvertisePushAlerts() = runBlocking {
        val server = MockWebServer()
        val base = JSONObject().put("client_protocol", 1).put("pairing_protocol", 1).put("stream_protocols", org.json.JSONArray().put(1))
        server.enqueue(MockResponse().setBody(base.toString()))
        server.enqueue(MockResponse().setBody(JSONObject(base.toString()).put("push_alerts", 1).toString()))
        server.start()
        val client = BackendClient(Backend.parse(server.url("/").toString(), true), "")
        try {
            client.capabilities()
            assertFalse(client.supportsPushAlerts)
            client.capabilities()
            assertTrue(client.supportsPushAlerts)
        } finally { client.close(); server.shutdown() }
    }
}
