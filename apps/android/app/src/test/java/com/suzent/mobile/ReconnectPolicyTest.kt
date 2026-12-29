package com.suzent.mobile

import java.io.IOException
import java.net.SocketTimeoutException
import java.security.cert.CertificateException
import javax.net.ssl.SSLException
import javax.net.ssl.SSLPeerUnverifiedException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.*
import org.junit.Test

class ReconnectPolicyTest {
    @Test fun backoffGrowsExponentiallyCapsAtFifteenSecondsAndJitters() {
        val backoff = ReconnectBackoff()
        assertEquals(500L, backoff.delayMillis(0) { 0.5 })
        assertEquals(1_000L, backoff.delayMillis(1) { 0.5 })
        assertEquals(2_000L, backoff.delayMillis(2) { 0.5 })
        assertEquals(4_000L, backoff.delayMillis(3) { 0.5 })
        assertEquals(8_000L, backoff.delayMillis(4) { 0.5 })
        assertEquals(15_000L, backoff.delayMillis(5) { 0.5 })
        assertEquals(15_000L, backoff.delayMillis(12) { 0.5 })

        assertEquals(400L, backoff.delayMillis(0) { 0.0 })
        assertEquals(600L, backoff.delayMillis(0) { 1.0 })
        assertEquals(12_000L, backoff.delayMillis(8) { 0.0 })
        assertEquals(15_000L, backoff.delayMillis(8) { 1.0 })
    }

    @Test fun errorClassificationSeparatesAuthClientAndTransientErrors() = runBlocking {
        assertEquals(ReconnectFailureDisposition.AUTH_REVOKED, classifyReconnectError(BackendClient.HttpFailure(401)))
        assertEquals(ReconnectFailureDisposition.AUTH_FORBIDDEN, classifyReconnectError(BackendClient.HttpFailure(403)))
        assertEquals(ReconnectFailureDisposition.NON_RETRYABLE, classifyReconnectError(BackendClient.HttpFailure(400)))
        assertEquals(ReconnectFailureDisposition.NON_RETRYABLE, classifyReconnectError(BackendClient.HttpFailure(404)))
        assertEquals(ReconnectFailureDisposition.NON_RETRYABLE, classifyReconnectError(BackendClient.HttpFailure(408)))
        assertEquals(ReconnectFailureDisposition.NON_RETRYABLE, classifyReconnectError(BackendClient.HttpFailure(429)))
        assertEquals(ReconnectFailureDisposition.RETRYABLE, classifyReconnectError(BackendClient.HttpFailure(500)))
        assertEquals(ReconnectFailureDisposition.RETRYABLE, classifyReconnectError(BackendClient.HttpFailure(503)))

        assertEquals(ReconnectFailureDisposition.RETRYABLE, classifyReconnectError(IOException("offline")))
        assertEquals(ReconnectFailureDisposition.RETRYABLE, classifyReconnectError(SocketTimeoutException("timeout")))
        assertEquals(ReconnectFailureDisposition.RETRYABLE, classifyReconnectError(PairingFailure(PairingFailure.Reason.UNREACHABLE)))
        assertEquals(ReconnectFailureDisposition.NON_RETRYABLE, classifyReconnectError(PairingFailure(PairingFailure.Reason.INCOMPATIBLE)))
        assertEquals(ReconnectFailureDisposition.NON_RETRYABLE, classifyReconnectError(RelayCryptoFailure("bad key")))
        assertEquals(ReconnectFailureDisposition.NON_RETRYABLE, classifyReconnectError(SSLPeerUnverifiedException("pin mismatch")))
        assertEquals(ReconnectFailureDisposition.NON_RETRYABLE, classifyReconnectError(SSLException("cert", CertificateException("expired"))))
        assertEquals(ReconnectFailureDisposition.RETRYABLE, classifyReconnectError(SSLException("reset", IOException("EOF"))))
        assertEquals(ReconnectFailureDisposition.CANCELLED, classifyReconnectError(CancellationException("cancelled")))

        val timeout = runCatching { withTimeout(1) { kotlinx.coroutines.delay(5_000) } }.exceptionOrNull()!!
        assertEquals(ReconnectFailureDisposition.RETRYABLE, classifyReconnectError(timeout))
    }

    @Test fun networkPathTrackerTriggersOnRecoveryAndPathSwitchOnly() {
        val tracker = NetworkPathTracker()
        val wifi = NetworkPathSnapshot(satisfied = true, fingerprint = "1:1:v=true")
        val offline = NetworkPathSnapshot(satisfied = false, fingerprint = "offline")
        val cellular = NetworkPathSnapshot(satisfied = true, fingerprint = "2:2:v=true")
        val wifiVpn = NetworkPathSnapshot(satisfied = true, fingerprint = "1:9:v=true")

        assertFalse(tracker.update(wifi))
        assertFalse(tracker.update(wifi))
        assertFalse(tracker.update(offline))
        assertTrue(tracker.update(wifi))
        assertTrue(tracker.update(cellular))
        assertFalse(tracker.update(cellular))
        assertTrue(tracker.update(wifiVpn))
    }
}
