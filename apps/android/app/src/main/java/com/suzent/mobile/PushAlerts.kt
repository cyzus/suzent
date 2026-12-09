package com.suzent.mobile

import android.Manifest
import android.app.Application
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Suzent app alerts: one forwarder subscription per desktop, an FCM token shared by all of them.
 * Firebase is set up from build options, never from google-services.json, so builds without them
 * simply have no alerts.
 */
class PushAlerts private constructor(private val context: Context) {
    private val subscriptions = PushSubscriptions(context)
    private val forwarder = PushForwarder()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    val available: Boolean get() = configure()

    fun isOn(desktopId: String): Boolean = runCatching { subscriptions.get(desktopId) != null }.getOrDefault(false)

    fun desktopFor(subscriptionId: String): String? = runCatching { subscriptions.desktopFor(subscriptionId) }.getOrNull()

    /** Registers with the forwarder and hands the desktop its send token; undone if the desktop refuses. */
    suspend fun enable(desktopId: String, client: BackendClient) {
        check(configure())
        val messaging = FirebaseMessaging.getInstance()
        messaging.isAutoInitEnabled = true
        val token = messaging.token.await()
        subscriptions.remove(desktopId)?.let { deleteQuietly(it) }
        val registration = forwarder.register(BuildConfig.APPLICATION_ID, token)
        subscriptions.put(desktopId, PushSubscription(registration.subscriptionId, registration.phoneSecret))
        try { client.setPushSendToken(registration.sendToken) }
        catch (failure: Exception) {
            withContext(NonCancellable) {
                subscriptions.remove(desktopId)
                deleteQuietly(PushSubscription(registration.subscriptionId, registration.phoneSecret))
                stopIfUnused()
            }
            throw failure
        }
    }

    /** Best effort on both sides; the switch is off afterwards either way. */
    suspend fun disable(desktopId: String, client: BackendClient?) {
        try { client?.clearPushSendToken() } catch (failure: CancellationException) { throw failure } catch (_: Exception) { }
        withContext(NonCancellable) { remove(desktopId) }
    }

    /** For a forgotten desktop: the record goes now, the forwarder is told in the background. */
    fun forget(desktopId: String) {
        val record = runCatching { subscriptions.remove(desktopId) }.getOrNull() ?: return
        scope.launch { deleteQuietly(record); stopIfUnused() }
    }

    /**
     * Tells the forwarder each subscription is still in use, with the current token when there is one.
     * Returns the desktops whose subscription the forwarder no longer has.
     */
    suspend fun refresh(token: String? = null): Set<String> {
        val saved = runCatching { subscriptions.load() }.getOrDefault(emptyMap())
        if (saved.isEmpty() || !configure()) return emptySet()
        val current = token ?: withTimeoutOrNull(10_000) {
            try { FirebaseMessaging.getInstance().token.await() } catch (failure: CancellationException) { throw failure } catch (_: Exception) { null }
        }
        val gone = mutableSetOf<String>()
        for ((desktopId, subscription) in saved) {
            try { forwarder.update(subscription.phoneSecret, current) }
            catch (failure: CancellationException) { throw failure }
            catch (failure: PushForwarder.Failure) {
                if (failure.gone) { subscriptions.remove(desktopId); gone += desktopId }
            } catch (_: Exception) { }
        }
        if (gone.isNotEmpty()) stopIfUnused()
        return gone
    }

    private suspend fun remove(desktopId: String) {
        val record = runCatching { subscriptions.remove(desktopId) }.getOrNull() ?: return
        deleteQuietly(record)
        stopIfUnused()
    }

    private suspend fun deleteQuietly(record: PushSubscription) {
        try { forwarder.delete(record.phoneSecret) } catch (failure: CancellationException) { throw failure } catch (_: Exception) { }
    }

    /** With no subscription left, FCM stops fetching tokens for this install. */
    private suspend fun stopIfUnused() {
        if (runCatching { subscriptions.load().isNotEmpty() }.getOrDefault(true) || !configure()) return
        val messaging = FirebaseMessaging.getInstance()
        messaging.isAutoInitEnabled = false
        try { messaging.deleteToken().await() } catch (failure: CancellationException) { throw failure } catch (_: Exception) { }
    }

    @Synchronized
    private fun configure(): Boolean {
        if (BuildConfig.FIREBASE_APP_ID.isEmpty() || BuildConfig.FIREBASE_API_KEY.isEmpty() ||
            BuildConfig.FIREBASE_PROJECT_ID.isEmpty() || BuildConfig.FIREBASE_SENDER_ID.isEmpty()) return false
        if (FirebaseApp.getApps(context).isNotEmpty()) return true
        return runCatching {
            FirebaseApp.initializeApp(context, FirebaseOptions.Builder()
                .setApplicationId(BuildConfig.FIREBASE_APP_ID).setApiKey(BuildConfig.FIREBASE_API_KEY)
                .setProjectId(BuildConfig.FIREBASE_PROJECT_ID).setGcmSenderId(BuildConfig.FIREBASE_SENDER_ID).build())
        }.isSuccess
    }

    companion object {
        @Volatile private var instance: PushAlerts? = null

        fun get(context: Context): PushAlerts = instance ?: synchronized(this) {
            instance ?: PushAlerts(context.applicationContext).also { instance = it }
        }
    }
}

/** Firebase must exist before FCM starts the messaging service in a cold process. */
class SuzentApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        PushAlerts.get(this).available
    }
}

class PushMessagingService : FirebaseMessagingService() {
    override fun onNewToken(token: String) {
        runBlocking { withTimeoutOrNull(20_000) { PushAlerts.get(this@PushMessagingService).refresh(token) } }
    }

    override fun onMessageReceived(message: RemoteMessage) {
        if (message.data["type"] != "attention") return
        AlertNotifications.show(this, message.data["subscription_id"], message.data["notification_id"])
    }
}

object AlertNotifications {
    const val EXTRA_SUBSCRIPTION = "subscription_id"
    private const val CHANNEL = "alerts"
    private val NOTIFICATION_ID = Regex("^[0-9a-f]{24}$")

    fun show(context: Context, subscriptionId: String?, notificationId: String?) {
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        manager.createNotificationChannel(NotificationChannel(CHANNEL, context.getString(R.string.alerts_channel), NotificationManager.IMPORTANCE_HIGH)
            .apply { description = context.getString(R.string.alerts_channel_description) })
        val tag = notificationId?.takeIf { it.matches(NOTIFICATION_ID) }
        val open = Intent(context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .apply { subscriptionId?.takeIf(PushForwarder::isSubscriptionId)?.let { putExtra(EXTRA_SUBSCRIPTION, it) } }
        val pending = PendingIntent.getActivity(context, (tag ?: subscriptionId ?: "").hashCode(), open,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val notification = Notification.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_bell)
            .setContentTitle(context.getString(R.string.alert_title))
            .setContentText(context.getString(R.string.alert_body))
            .setStyle(Notification.BigTextStyle().bigText(context.getString(R.string.alert_body)))
            .setCategory(Notification.CATEGORY_REMINDER)
            .setContentIntent(pending)
            .setAutoCancel(true)
            .build()
        manager.notify(tag, 1, notification)
    }
}
